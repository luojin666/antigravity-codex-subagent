/**
 * Codex Live — Read-only Sidecar backend for Antigravity.
 *
 * Strictly read-only: inspects running `run_codex.py` processes, live
 * `/tmp/codex-raw-<pid>-*.log` files, and the plugin's
 * `.state/managed_sessions.json` hot-cache pool. Never modifies files,
 * never signals processes, and adds zero tokens to model context.
 */
import { execFileSync } from 'node:child_process';
import { existsSync, openSync, readFileSync, readSync, closeSync, readdirSync, statSync } from 'node:fs';
import { homedir } from 'node:os';
import { basename, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { SidecarApp, Response } from 'sidecar_sdk';

const __dirname = dirname(fileURLToPath(import.meta.url));
const PLUGIN_ROOT = join(__dirname, '..', '..');
const REGISTRY_PATH = join(PLUGIN_ROOT, '.state', 'managed_sessions.json');
const TMP_DIR = '/tmp';
const RAW_LOG_RE = /^codex-raw-(\d+)-([0-9a-fA-F]+)\.log$/;
const SAFE_LOG_NAME_RE = /^codex-raw-[0-9a-zA-Z_-]+\.log$/;
const DEFAULT_TTL_MIN = 45;
const DEFAULT_MAX_CTX = 120000;
const DEFAULT_MAX_TURNS = 5;

function extractArg(cmd, flag) {
  const re = new RegExp(`(?:^|\\s)${flag}\\s+(?:"([^"]+)"|'([^']+)'|(\\S+))`);
  const m = re.exec(cmd);
  return m ? (m[1] || m[2] || m[3] || '') : '';
}

function listRunningCodexProcesses() {
  const byPid = new Map();
  let out = '';
  try {
    out = execFileSync('ps', ['-eo', 'pid=,etime=,command='], {
      encoding: 'utf-8',
      timeout: 2000,
      maxBuffer: 4 * 1024 * 1024,
    });
  } catch {
    return byPid;
  }

  for (const rawLine of out.split('\n')) {
    const line = rawLine.trim();
    if (!line || !line.includes('run_codex.py')) continue;
    const m = /^(\d+)\s+(\S+)\s+(.+)$/.exec(line);
    if (!m) continue;
    const pid = m[1];
    const etime = m[2];
    const cmd = m[3];
    if (cmd.includes('codex_monitor')) continue;
    const cwd = extractArg(cmd, '--cwd');
    byPid.set(pid, {
      pid,
      etime,
      tier: extractArg(cmd, '--tier') || 'sol-xhigh',
      sandbox: extractArg(cmd, '--sandbox') || 'workspace-write',
      label: extractArg(cmd, '--label') || '',
      cwd,
      cwdName: cwd ? basename(cwd) : '',
      resume: extractArg(cmd, '--resume') || '',
      keepSession: cmd.includes('--keep-session'),
      search: cmd.includes('--search'),
      worktree: cmd.includes('--worktree'),
    });
  }
  return byPid;
}

function readHeadAndTail(filePath, headBytes = 4096, tailBytes = 65536) {
  let fd;
  try {
    const st = statSync(filePath);
    const size = st.size;
    fd = openSync(filePath, 'r');
    const hLen = Math.min(size, headBytes);
    const hBuf = Buffer.alloc(hLen);
    if (hLen > 0) readSync(fd, hBuf, 0, hLen, 0);

    const tLen = Math.min(size, tailBytes);
    const tOffset = Math.max(0, size - tLen);
    const tBuf = Buffer.alloc(tLen);
    if (tLen > 0) readSync(fd, tBuf, 0, tLen, tOffset);

    return {
      size,
      mtimeMs: st.mtimeMs,
      birthtimeMs: st.birthtimeMs || st.ctimeMs,
      head: hBuf.toString('utf-8'),
      tail: tBuf.toString('utf-8'),
      truncated: tOffset > 0,
    };
  } catch {
    return null;
  } finally {
    if (fd !== undefined) {
      try { closeSync(fd); } catch {}
    }
  }
}

function parseLogMeta(head, tail) {
  const meta = { model: '', effort: '', sessionId: '', workdir: '', lastLines: [] };
  const mm = /^model:\s*(.+)$/m.exec(head);
  if (mm) meta.model = mm[1].trim();
  const em = /^reasoning effort:\s*(.+)$/m.exec(head);
  if (em) meta.effort = em[1].trim();
  const sm = /^session id:\s*([0-9a-fA-F-]{36})$/m.exec(head);
  if (sm) meta.sessionId = sm[1].trim();
  const wm = /^workdir:\s*(.+)$/m.exec(head);
  if (wm) meta.workdir = wm[1].trim();

  const lines = tail.split('\n').map((l) => l.trimEnd()).filter((l) => l.trim().length > 0);
  meta.lastLines = lines.slice(-3);
  return meta;
}

function scanTasks() {
  const runningByPid = listRunningCodexProcesses();
  const seenPids = new Set();
  const tasks = [];

  let entries = [];
  try {
    entries = readdirSync(TMP_DIR);
  } catch {
    entries = [];
  }

  for (const name of entries) {
    const m = RAW_LOG_RE.exec(name);
    if (!m) continue;
    const pid = m[1];
    const fullPath = join(TMP_DIR, name);
    const ht = readHeadAndTail(fullPath, 4096, 8192);
    if (!ht) continue;
    const proc = runningByPid.get(pid) || null;
    if (proc) seenPids.add(pid);
    const meta = parseLogMeta(ht.head, ht.tail);
    const isRunning = Boolean(proc);
    tasks.push({
      id: name,
      file: name,
      pid,
      status: isRunning ? 'running' : 'retained',
      etime: proc?.etime || '',
      tier: proc?.tier || '',
      sandbox: proc?.sandbox || '',
      label: proc?.label || (meta.workdir ? basename(meta.workdir) : name),
      cwd: proc?.cwd || meta.workdir || '',
      cwdName: proc?.cwdName || (meta.workdir ? basename(meta.workdir) : ''),
      model: meta.model,
      effort: meta.effort,
      sessionId: meta.sessionId || proc?.resume || '',
      keepSession: Boolean(proc?.keepSession),
      size: ht.size,
      mtimeMs: ht.mtimeMs,
      lastLines: meta.lastLines,
    });
  }

  // Also include any running run_codex.py that hasn't flushed a log yet
  for (const [pid, proc] of runningByPid.entries()) {
    if (seenPids.has(pid)) continue;
    tasks.push({
      id: `pid-${pid}`,
      file: '',
      pid,
      status: 'starting',
      etime: proc.etime,
      tier: proc.tier,
      sandbox: proc.sandbox,
      label: proc.label || proc.cwdName || `pid-${pid}`,
      cwd: proc.cwd,
      cwdName: proc.cwdName,
      model: '',
      effort: '',
      sessionId: proc.resume || '',
      keepSession: proc.keepSession,
      size: 0,
      mtimeMs: Date.now(),
      lastLines: ['Starting Codex process...'],
    });
  }

  tasks.sort((a, b) => {
    const rank = (s) => (s === 'running' ? 0 : s === 'starting' ? 1 : 2);
    const d = rank(a.status) - rank(b.status);
    return d !== 0 ? d : b.mtimeMs - a.mtimeMs;
  });

  return tasks;
}

function readHotPool() {
  const nowSec = Date.now() / 1000;
  if (!existsSync(REGISTRY_PATH)) return [];
  try {
    const reg = JSON.parse(readFileSync(REGISTRY_PATH, 'utf-8'));
    const sessions = reg && typeof reg.sessions === 'object' ? Object.values(reg.sessions) : [];
    return sessions
      .map((s) => {
        const lastUsed = Number(s.last_used_at || s.created_at || 0);
        const ageMin = lastUsed > 0 ? Math.max(0, (nowSec - lastUsed) / 60) : 999;
        const remainMin = Math.max(0, DEFAULT_TTL_MIN - ageMin);
        const ctx = Number(s.last_context_tokens || 0);
        const turns = Number(s.turns || 0);
        const hot = remainMin > 0 && ctx <= DEFAULT_MAX_CTX && turns < DEFAULT_MAX_TURNS;
        return {
          sessionId: s.session_id || '',
          label: s.label || '(unlabeled)',
          cwd: s.cwd || '',
          cwdName: s.cwd ? basename(s.cwd) : '',
          turns,
          maxTurns: DEFAULT_MAX_TURNS,
          ctxTokens: ctx,
          maxCtxTokens: DEFAULT_MAX_CTX,
          ageMin: Number(ageMin.toFixed(1)),
          remainMin: Number(remainMin.toFixed(1)),
          hot,
        };
      })
      .sort((a, b) => a.ageMin - b.ageMin);
  } catch {
    return [];
  }
}

const app = new SidecarApp();

app.page('/', () => readFileSync(join(__dirname, 'index.html'), 'utf-8'));

app.api('/api/status', () => {
  const tasks = scanTasks();
  const hotPool = readHotPool();
  const runningCount = tasks.filter((t) => t.status === 'running' || t.status === 'starting').length;
  return {
    nowMs: Date.now(),
    runningCount,
    totalLogs: tasks.length,
    tasks,
    hotPool,
  };
}, 'GET');

app.api('/api/log', (data) => {
  const file = typeof data.file === 'string' ? data.file : '';
  if (!SAFE_LOG_NAME_RE.test(file)) {
    return new Response(JSON.stringify({ error: 'invalid file' }), {
      status: 400,
      contentType: 'application/json',
    });
  }
  const fullPath = join(TMP_DIR, file);
  if (!existsSync(fullPath)) {
    return { file, exists: false, content: '', size: 0, truncated: false };
  }
  const maxKb = Math.min(512, Math.max(16, Number(data.kb) || 128));
  const ht = readHeadAndTail(fullPath, 0, maxKb * 1024);
  if (!ht) {
    return { file, exists: false, content: '', size: 0, truncated: false };
  }
  return {
    file,
    exists: true,
    size: ht.size,
    mtimeMs: ht.mtimeMs,
    truncated: ht.truncated,
    content: ht.tail,
  };
}, 'GET');

app.run();
