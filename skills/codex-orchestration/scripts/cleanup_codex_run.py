#!/usr/bin/env python3
"""Clean up, archive, and garbage-collect agent-managed Codex CLI runs.

Strictly scoped to exact UUIDs passed on the CLI or tracked in the plugin's own
managed_sessions.json registry so it NEVER touches sessions opened manually by
the user in Codex Desktop.
"""

import argparse
import glob
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time

UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
CODEX_HOME = os.path.expanduser("~/.codex")
WORKTREES_ROOT = os.path.realpath(os.path.join(CODEX_HOME, "worktrees"))

PLUGIN_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..")
)
STATE_DIR = os.path.join(PLUGIN_ROOT, ".state")
REGISTRY_PATH = os.path.join(STATE_DIR, "managed_sessions.json")

DEFAULT_MAX_KEPT = 5
DEFAULT_MAX_AGE_DAYS = 14
STALE_TMP_AGE_SEC = 24 * 3600


def resolve_codex_bin() -> str:
    override = os.environ.get("CODEX_BIN")
    if override:
        return os.path.expanduser(override)

    for bundled in (
        "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex",
        "/Applications/Codex.app/Contents/Resources/codex-cli/bin/codex",
    ):
        if os.path.isfile(bundled) and os.access(bundled, os.X_OK):
            return bundled

    return shutil.which("codex") or "codex"


def load_registry() -> dict:
    if not os.path.exists(REGISTRY_PATH):
        return {"sessions": {}}
    try:
        with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("sessions"), dict):
            return data
    except Exception:
        pass
    return {"sessions": {}}


def save_registry(data: dict) -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = REGISTRY_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, REGISTRY_PATH)


def record_managed_session(
    sid: str, label: str = "", cwd: str = "", status: str = "active"
) -> None:
    if not UUID_RE.match(sid):
        return
    now = time.time()
    reg = load_registry()
    entry = reg["sessions"].get(sid, {})
    entry["session_id"] = sid
    if label:
        entry["label"] = label
    elif "label" not in entry:
        entry["label"] = ""
    if cwd:
        entry["cwd"] = cwd
    elif "cwd" not in entry:
        entry["cwd"] = ""
    entry["status"] = status
    entry.setdefault("created_at", now)
    entry["last_used_at"] = now
    reg["sessions"][sid] = entry
    save_registry(reg)


def remove_from_registry(sid: str) -> None:
    reg = load_registry()
    if sid in reg["sessions"]:
        del reg["sessions"][sid]
        save_registry(reg)


def get_managed_status(sid: str) -> str:
    reg = load_registry()
    entry = reg["sessions"].get(sid)
    return entry.get("status", "") if isinstance(entry, dict) else ""


def session_persisted(sid: str) -> bool:
    idx_path = os.path.join(CODEX_HOME, "session_index.jsonl")
    if os.path.exists(idx_path):
        try:
            with open(idx_path, "r", encoding="utf-8", errors="ignore") as f:
                if sid in f.read():
                    return True
        except OSError:
            pass

    rollouts = glob.glob(
        os.path.join(CODEX_HOME, "sessions", "**", f"*{sid}*.jsonl"), recursive=True
    )
    if rollouts:
        return True

    arch = glob.glob(os.path.join(CODEX_HOME, "archived_sessions", f"*{sid}*.jsonl"))
    if arch:
        return True

    db_path = os.path.join(CODEX_HOME, "state_5.sqlite")
    if os.path.exists(db_path):
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            cur = conn.cursor()
            row = cur.execute(
                "SELECT COUNT(*) FROM threads WHERE id = ?", (sid,)
            ).fetchone()
            conn.close()
            if row and row[0] > 0:
                return True
        except Exception:
            pass

    return False


def remove_if_exists(path: str, removed: list) -> None:
    try:
        if os.path.lexists(path) and not os.path.isdir(path):
            os.remove(path)
            removed.append(path)
    except OSError as exc:
        print(f"warn: could not remove {path}: {exc}", file=sys.stderr)


def archive_session(sid: str, label: str = "") -> bool:
    if not UUID_RE.match(sid):
        raise ValueError(f"Refusing invalid session UUID: {sid!r}")
    codex_bin = shutil.which(resolve_codex_bin())
    if not codex_bin:
        return False
    res = subprocess.run(
        [codex_bin, "archive", sid],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0:
        record_managed_session(sid, label=label, status="archived")
        return True
    print(f"warn: codex archive {sid} failed: {res.stderr.strip()}", file=sys.stderr)
    return False


def unarchive_session(sid: str) -> bool:
    if not UUID_RE.match(sid):
        raise ValueError(f"Refusing invalid session UUID: {sid!r}")
    codex_bin = shutil.which(resolve_codex_bin())
    if not codex_bin:
        return False
    res = subprocess.run(
        [codex_bin, "unarchive", sid],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0:
        record_managed_session(sid, status="active")
        return True
    return False


def cleanup_session(sid: str, removed: list, deleted_sessions: list) -> None:
    if not UUID_RE.match(sid):
        raise ValueError(f"Refusing invalid session UUID: {sid!r}")

    codex_bin = shutil.which(resolve_codex_bin())
    if codex_bin and session_persisted(sid):
        res = subprocess.run(
            [codex_bin, "delete", "--force", sid],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            deleted_sessions.append(sid)

    patterns = [
        os.path.join(CODEX_HOME, "shell_snapshots", f"{sid}*.sh"),
        os.path.join(CODEX_HOME, "thread-writer-locks", f"{sid}.lock"),
        os.path.join(CODEX_HOME, "browser", "sessions", f"{sid}.toml"),
        os.path.join(CODEX_HOME, "sessions", "**", f"*{sid}*.jsonl"),
        os.path.join(CODEX_HOME, "archived_sessions", f"*{sid}*.jsonl"),
    ]
    for pat in patterns:
        for match in glob.glob(pat, recursive=True):
            remove_if_exists(match, removed)

    remove_from_registry(sid)


def cleanup_worktree(wt_path: str, removed_worktrees: list) -> None:
    real_wt = os.path.realpath(wt_path)
    if not real_wt.startswith(WORKTREES_ROOT + os.sep):
        print(
            f"warn: refusing to remove worktree outside {WORKTREES_ROOT}: {wt_path}",
            file=sys.stderr,
        )
        return
    if not os.path.exists(real_wt):
        return
    res = subprocess.run(
        ["git", "-C", real_wt, "worktree", "remove", "--force", real_wt],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0 or not os.path.exists(real_wt):
        removed_worktrees.append(real_wt)
        return
    try:
        shutil.rmtree(real_wt)
        removed_worktrees.append(real_wt)
    except OSError as exc:
        print(f"warn: could not remove worktree {real_wt}: {exc}", file=sys.stderr)


def gc_managed_sessions(
    max_kept: int = DEFAULT_MAX_KEPT,
    max_age_days: float = DEFAULT_MAX_AGE_DAYS,
    exclude_sid: str = "",
) -> dict:
    """Enforce TTL and hard cap on agent-managed sessions + prune stale /tmp/codex-* files."""
    now = time.time()
    cutoff = now - max_age_days * 86400.0
    reg = load_registry()
    entries = list(reg["sessions"].values())

    evicted_sids = []
    removed_files = []
    deleted_sessions = []

    # 1. Evict sessions older than TTL
    survivors = []
    for e in entries:
        sid = e.get("session_id", "")
        last_used = float(e.get("last_used_at", e.get("created_at", 0)))
        if sid and sid != exclude_sid and last_used < cutoff:
            cleanup_session(sid, removed_files, deleted_sessions)
            evicted_sids.append(sid)
        else:
            survivors.append(e)

    # 2. Enforce hard cap (evict oldest first, preferring archived over active)
    if len(survivors) > max_kept:
        survivors.sort(
            key=lambda x: (
                0 if x.get("status") == "archived" else 1,
                float(x.get("last_used_at", x.get("created_at", 0))),
            )
        )
        excess = len(survivors) - max_kept
        for e in survivors:
            if excess <= 0:
                break
            sid = e.get("session_id", "")
            if sid and sid != exclude_sid:
                cleanup_session(sid, removed_files, deleted_sessions)
                evicted_sids.append(sid)
                excess -= 1

    # 3. Prune stale /tmp/codex-* files older than 24h
    pruned_tmp = []
    for p in glob.glob("/tmp/codex-*"):
        try:
            if not os.path.isdir(p) and (now - os.path.getmtime(p)) > STALE_TMP_AGE_SEC:
                remove_if_exists(p, pruned_tmp)
        except OSError:
            pass

    return {
        "evicted_sessions": len(evicted_sids),
        "pruned_tmp": len(pruned_tmp),
        "remaining_managed": len(load_registry()["sessions"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Clean up, archive, or GC agent-managed Codex subagent runs."
    )
    parser.add_argument(
        "--session-id",
        action="append",
        default=[],
        help="Exact 36-char UUID of the Codex session to permanently delete (repeatable).",
    )
    parser.add_argument(
        "--archive-session",
        action="append",
        default=[],
        help="Exact 36-char UUID of the Codex session to archive (hide from active list).",
    )
    parser.add_argument(
        "--label",
        default="",
        help="Optional label when archiving a session.",
    )
    parser.add_argument(
        "--output-file",
        action="append",
        default=[],
        help="Temporary output file path under /tmp to delete (repeatable).",
    )
    parser.add_argument(
        "--worktree-path",
        action="append",
        default=[],
        help="Temporary Codex worktree path under ~/.codex/worktrees/ to remove (repeatable).",
    )
    parser.add_argument(
        "--gc",
        action="store_true",
        help="Run TTL + max-kept garbage collection on agent-managed sessions and stale /tmp files.",
    )
    parser.add_argument(
        "--list-managed",
        action="store_true",
        help="List currently tracked agent-managed sessions.",
    )
    parser.add_argument("--max-kept", type=int, default=DEFAULT_MAX_KEPT)
    parser.add_argument("--max-age-days", type=float, default=DEFAULT_MAX_AGE_DAYS)
    args = parser.parse_args()

    if args.list_managed:
        reg = load_registry()
        print(json.dumps(reg, indent=2, ensure_ascii=False))
        return 0

    removed = []
    deleted_sessions = []
    archived_sessions = []
    removed_worktrees = []

    for sid in args.session_id:
        cleanup_session(sid.strip(), removed, deleted_sessions)

    for sid in args.archive_session:
        if archive_session(sid.strip(), label=args.label):
            archived_sessions.append(sid.strip())

    for out_file in args.output_file:
        real = os.path.abspath(out_file)
        if real.startswith("/tmp/") or real.startswith("/private/tmp/"):
            remove_if_exists(out_file, removed)
        else:
            print(f"warn: skipping non-/tmp output file {out_file}", file=sys.stderr)

    for wt in args.worktree_path:
        cleanup_worktree(wt.strip(), removed_worktrees)

    gc_stats = None
    if args.gc or archived_sessions:
        gc_stats = gc_managed_sessions(
            max_kept=args.max_kept, max_age_days=args.max_age_days
        )

    summary = (
        f"cleanup complete: deleted_sessions={len(deleted_sessions)} "
        f"archived_sessions={len(archived_sessions)} "
        f"removed_files={len(removed)} removed_worktrees={len(removed_worktrees)}"
    )
    if gc_stats:
        summary += (
            f" gc_evicted={gc_stats['evicted_sessions']} "
            f"gc_pruned_tmp={gc_stats['pruned_tmp']} "
            f"managed_remaining={gc_stats['remaining_managed']}"
        )
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
