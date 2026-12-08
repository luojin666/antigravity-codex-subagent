#!/usr/bin/env python3
"""Clean up and discover reusable, agent-managed Codex CLI sessions.

Explicit cleanup accepts exact UUIDs. Automatic cleanup uses the plugin's
managed_sessions.json registry.
"""

import argparse
import fcntl
import glob
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import contextmanager

UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
CODEX_HOME = os.path.expanduser("~/.codex")
WORKTREES_ROOT = os.path.realpath(os.path.join(CODEX_HOME, "worktrees"))
ANTIGRAVITY_BRAIN = os.path.expanduser("~/.gemini/antigravity/brain")

PLUGIN_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..")
)
STATE_DIR = os.path.join(PLUGIN_ROOT, ".state")
REGISTRY_PATH = os.path.join(STATE_DIR, "managed_sessions.json")

DEFAULT_HOT_TTL_MIN = 45
DEFAULT_MAX_CONTEXT_TOKENS = 120_000
DEFAULT_MAX_TURNS = 5
DEFAULT_SAFETY_CAP = 20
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


@contextmanager
def registry_lock():
    # Serialize registry updates and eviction decisions across wrapper processes.
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(REGISTRY_PATH + ".lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def load_registry() -> dict:
    if not os.path.exists(REGISTRY_PATH):
        return {"sessions": {}}
    try:
        with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("sessions"), dict):
            data["sessions"] = {
                sid: entry
                for sid, entry in data["sessions"].items()
                if UUID_RE.fullmatch(sid) and isinstance(entry, dict)
            }
            return data
    except (OSError, ValueError):
        pass
    return {"sessions": {}}


def save_registry(data: dict) -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = REGISTRY_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, REGISTRY_PATH)


def record_managed_session(
    sid: str,
    label: str = "",
    cwd: str = "",
    owner_conv_id: str = "",
    turns: int = 1,
    last_context_tokens: int = 0,
) -> None:
    if not UUID_RE.fullmatch(sid):
        return
    now = time.time()
    reg = load_registry()
    entry = reg["sessions"].get(sid, {})
    reg["sessions"][sid] = {
        "session_id": sid,
        "label": label or entry.get("label", ""),
        "cwd": os.path.realpath(cwd) if cwd else entry.get("cwd", ""),
        "owner_conv_id": owner_conv_id or entry.get("owner_conv_id", ""),
        "turns": turns,
        "last_context_tokens": last_context_tokens,
        "created_at": entry.get("created_at", now),
        "last_used_at": now,
    }
    save_registry(reg)


def remove_from_registry(sid: str) -> None:
    reg = load_registry()
    if sid in reg["sessions"]:
        del reg["sessions"][sid]
        save_registry(reg)


def rollout_pattern(sid: str) -> str:
    return os.path.join(CODEX_HOME, "sessions", "**", f"*{sid}*.jsonl")


def read_last_context_tokens(sid: str) -> int:
    """Read input tokens from the latest token-count event in the session rollout."""
    if not UUID_RE.fullmatch(sid):
        return 0

    latest_event = {}
    latest_mtime = float("-inf")
    for path in glob.iglob(rollout_pattern(sid), recursive=True):
        try:
            mtime = os.path.getmtime(path)
            if mtime < latest_mtime:
                continue
            event = {}
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if '"token_count"' not in line:
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    payload = record.get("payload")
                    if record.get("type") == "token_count":
                        event = record
                    elif isinstance(payload, dict) and payload.get("type") == "token_count":
                        event = payload
            if event:
                latest_event = event
                latest_mtime = mtime
        except OSError:
            continue

    info = latest_event.get("info")
    for usage_key in ("last_token_usage", "total_token_usage"):
        for source in (latest_event, info):
            usage = source.get(usage_key) if isinstance(source, dict) else None
            if not isinstance(usage, dict):
                continue
            tokens = usage.get("input_tokens")
            if not tokens and usage_key == "total_token_usage":
                tokens = usage.get("total_tokens")
            if isinstance(tokens, int) and tokens > 0:
                return tokens
    return 0


def session_persisted(sid: str) -> bool:
    idx_path = os.path.join(CODEX_HOME, "session_index.jsonl")
    if os.path.exists(idx_path):
        try:
            with open(idx_path, "r", encoding="utf-8", errors="ignore") as f:
                if sid in f.read():
                    return True
        except OSError:
            pass

    if glob.glob(rollout_pattern(sid), recursive=True):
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


def cleanup_session(sid: str, removed: list, deleted_sessions: list) -> None:
    if not UUID_RE.fullmatch(sid):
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
        rollout_pattern(sid),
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


def last_used_at(entry: dict) -> float:
    return float(entry.get("last_used_at", entry.get("created_at", 0)))


def context_tokens(sid: str, entry: dict) -> int:
    if "last_context_tokens" in entry:
        return entry["last_context_tokens"]
    # Registries from before v2.3 recorded neither context size nor turns.
    return read_last_context_tokens(sid)


def is_hot_session(
    sid: str,
    entry: dict,
    now: float,
    max_idle_min: float = DEFAULT_HOT_TTL_MIN,
    max_context_tokens: int = DEFAULT_MAX_CONTEXT_TOKENS,
    max_turns: int = DEFAULT_MAX_TURNS,
) -> bool:
    owner = entry.get("owner_conv_id", "")
    return (
        now - last_used_at(entry) <= max_idle_min * 60
        and entry.get("turns", 0) < max_turns
        and entry.get("status") != "archived"
        and (not owner or os.path.exists(os.path.join(ANTIGRAVITY_BRAIN, owner)))
        and context_tokens(sid, entry) <= max_context_tokens
    )


def gc_managed_sessions(
    max_idle_min: float = DEFAULT_HOT_TTL_MIN,
    max_context_tokens: int = DEFAULT_MAX_CONTEXT_TOKENS,
    max_turns: int = DEFAULT_MAX_TURNS,
    safety_cap: int = DEFAULT_SAFETY_CAP,
    exclude_sid: str = "",
) -> dict:
    """Delete sessions outside the hot pool and prune stale /tmp/codex-* files."""
    evicted = 0
    removed_files = []
    deleted_sessions = []

    with registry_lock():
        now = time.time()
        survivors = []
        for sid, entry in load_registry()["sessions"].items():
            if sid != exclude_sid and not is_hot_session(
                sid, entry, now, max_idle_min, max_context_tokens, max_turns
            ):
                cleanup_session(sid, removed_files, deleted_sessions)
                evicted += 1
            else:
                survivors.append((last_used_at(entry), sid))

        excess = max(0, len(survivors) - safety_cap)
        candidates = sorted(item for item in survivors if item[1] != exclude_sid)
        for _, sid in candidates[:excess]:
            cleanup_session(sid, removed_files, deleted_sessions)
            evicted += 1
        remaining = len(load_registry()["sessions"])

    pruned_tmp = []
    for p in glob.glob("/tmp/codex-*"):
        try:
            if not os.path.isdir(p) and (now - os.path.getmtime(p)) > STALE_TMP_AGE_SEC:
                remove_if_exists(p, pruned_tmp)
        except OSError:
            pass

    return {
        "evicted_sessions": evicted,
        "pruned_tmp": len(pruned_tmp),
        "remaining_managed": remaining,
    }


def print_suggestions(cwd: str) -> None:
    target = os.path.realpath(os.path.expanduser(cwd)) if cwd else ""
    sessions = load_registry()["sessions"]
    if not sessions:
        print("(no hot reusable sessions)")
        return

    def rank(item):
        _, entry = item
        session_cwd = entry.get("cwd", "")
        matches = target and session_cwd and os.path.realpath(session_cwd) == target
        return (not matches, -last_used_at(entry))

    now = time.time()
    for sid, entry in sorted(sessions.items(), key=rank):
        label = " ".join(entry.get("label", "").splitlines())
        session_cwd = " ".join(entry.get("cwd", "").splitlines())
        age = int(max(0, now - last_used_at(entry)) / 60)
        ctx = context_tokens(sid, entry)
        print(
            f"{sid} | label={label} | age={age}m | "
            f"turns={entry.get('turns', 0)}/{DEFAULT_MAX_TURNS} | "
            f"ctx={ctx // 1000}k/{DEFAULT_MAX_CONTEXT_TOKENS // 1000}k | cwd={session_cwd}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Clean up agent-managed Codex runs and discover hot sessions."
    )
    parser.add_argument(
        "--session-id",
        action="append",
        default=[],
        help="Exact 36-char UUID of the Codex session to permanently delete (repeatable).",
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
        help="Garbage-collect ineligible managed sessions and stale /tmp files.",
    )
    parser.add_argument(
        "--list-managed",
        action="store_true",
        help="List currently tracked agent-managed sessions.",
    )
    parser.add_argument(
        "--suggest",
        action="store_true",
        help="Run GC and list reusable hot sessions.",
    )
    parser.add_argument("--cwd", default="", help="List hot sessions for this directory first.")
    args = parser.parse_args()

    removed = []
    deleted_sessions = []
    removed_worktrees = []

    if args.session_id:
        with registry_lock():
            for sid in args.session_id:
                cleanup_session(sid.strip().lower(), removed, deleted_sessions)

    for out_file in args.output_file:
        real = os.path.abspath(out_file)
        if real.startswith("/tmp/") or real.startswith("/private/tmp/"):
            remove_if_exists(out_file, removed)
        else:
            print(f"warn: skipping non-/tmp output file {out_file}", file=sys.stderr)

    for wt in args.worktree_path:
        cleanup_worktree(wt.strip(), removed_worktrees)

    gc_stats = gc_managed_sessions() if args.gc or args.suggest else None
    if args.suggest:
        print_suggestions(args.cwd)
        return 0
    if args.list_managed:
        print(json.dumps(load_registry(), indent=2, ensure_ascii=False))
        return 0

    summary = (
        f"cleanup complete: deleted_sessions={len(deleted_sessions)} "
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
