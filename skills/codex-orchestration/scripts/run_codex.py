#!/usr/bin/env python3
"""Quiet, verifiable wrapper for local Codex CLI execution.

Features:
1. Redirects verbose Codex logs to /tmp; returns concise structured summary + real git evidence.
2. Enforces explicit model tiers (sol-max, sol-high, terra-max; astra-* gated by --confirm-astra).
3. Supports hot-layer context reuse (--keep-session / --resume <UUID>) with fixed CLI arg ordering,
   auto-unarchive if resuming an archived managed session, and bounded auto-GC (max 5 kept / 14d TTL).
4. Cleans up ephemeral session artifacts and temporary files immediately after each run.
"""

import argparse
import os
import re
import subprocess
import sys
import time
import uuid

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import cleanup_codex_run  # noqa: E402

TIERS = {
    "sol-max": ("gpt-6.2-sol", "max"),
    "sol-high": ("gpt-6.2-sol", "high"),
    "terra-max": ("gpt-6.1-terra", "max"),
    "astra-max": ("gpt-6.2-astra", "max"),
    "astra-ultra": ("gpt-6.2-astra", "ultra"),
}


def parse_raw_log(log_text: str) -> dict:
    info = {
        "session_id": "",
        "model": "",
        "effort": "",
        "tokens_used": "",
    }
    m = re.search(r"^session id:\s*([0-9a-fA-F-]{36})\s*$", log_text, re.MULTILINE)
    if m:
        info["session_id"] = m.group(1)
    m = re.search(r"^model:\s*(.+?)\s*$", log_text, re.MULTILINE)
    if m:
        info["model"] = m.group(1)
    m = re.search(r"^reasoning effort:\s*(.+?)\s*$", log_text, re.MULTILINE)
    if m:
        info["effort"] = m.group(1)
    matches = re.findall(r"^tokens used\s*\n\s*([0-9,]+)\s*$", log_text, re.MULTILINE)
    if matches:
        info["tokens_used"] = matches[-1]
    return info


def collect_git_evidence(cwd: str, start_time: float) -> str:
    check = subprocess.run(
        ["git", "-C", cwd, "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
        check=False,
    )
    if check.returncode != 0 or check.stdout.strip() != "true":
        return "(not a git repository)"

    sections = []
    diff_stat = subprocess.run(
        ["git", "-C", cwd, "diff", "--stat"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if diff_stat:
        sections.append("[unstaged diff --stat]\n" + diff_stat)

    cached_stat = subprocess.run(
        ["git", "-C", cwd, "diff", "--cached", "--stat"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if cached_stat:
        sections.append("[staged diff --stat]\n" + cached_stat)

    untracked_raw = subprocess.run(
        ["git", "-C", cwd, "ls-files", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.splitlines()
    new_untracked = []
    for rel in untracked_raw:
        full = os.path.join(cwd, rel)
        try:
            if os.path.getmtime(full) >= start_time - 1.0:
                new_untracked.append(rel)
        except OSError:
            pass
    if new_untracked:
        shown = new_untracked[:30]
        extra = f"\n... (+{len(new_untracked) - 30} more)" if len(new_untracked) > 30 else ""
        sections.append("[new untracked files during run]\n" + "\n".join(shown) + extra)

    return "\n\n".join(sections) if sections else "(no tracked diff or new untracked files)"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run local Codex CLI quietly with structured summary, session reuse, and auto-GC."
    )
    parser.add_argument(
        "--tier",
        choices=list(TIERS.keys()),
        default="sol-max",
        help="Model tier (default: sol-max). Astra tiers require --confirm-astra.",
    )
    parser.add_argument(
        "--confirm-astra",
        action="store_true",
        help="Explicit guardrail required to run astra-* tiers after human approval.",
    )
    parser.add_argument(
        "--sandbox",
        choices=["read-only", "workspace-write", "danger-full-access"],
        default="workspace-write",
        help="Codex sandbox policy (default: workspace-write).",
    )
    parser.add_argument(
        "--cwd",
        default=os.getcwd(),
        help="Working root directory for Codex (-C).",
    )
    prompt_group = parser.add_mutually_exclusive_group(required=True)
    prompt_group.add_argument("--prompt", help="Inline task prompt.")
    prompt_group.add_argument("--prompt-file", help="Path to file containing task prompt.")
    parser.add_argument("--worktree", action="store_true", help="Run in a managed Git worktree.")
    parser.add_argument(
        "--skip-git-repo-check",
        action="store_true",
        help="Allow running outside a Git repository.",
    )
    parser.add_argument(
        "--add-dir",
        action="append",
        default=[],
        help="Additional writable directory (repeatable).",
    )
    parser.add_argument(
        "--keep-session",
        action="store_true",
        help="Keep session persisted and tracked in managed_sessions.json for --resume follow-ups.",
    )
    parser.add_argument(
        "--label",
        default="",
        help="Short feature/task label stored with a kept session (e.g. 'care-modal-fix').",
    )
    parser.add_argument(
        "--resume",
        default="",
        help="Resume an existing session UUID (auto-unarchives if previously archived).",
    )
    parser.add_argument(
        "--archive-after",
        action="store_true",
        help="Archive the session after this turn finishes (hides from active list; keeps resumable within GC cap).",
    )
    parser.add_argument(
        "--keep-log",
        action="store_true",
        help="Keep raw execution log in /tmp even on success.",
    )
    parser.add_argument(
        "--search",
        action="store_true",
        help="Enable Codex native live web_search tool.",
    )
    parser.add_argument(
        "--no-git-diff",
        action="store_true",
        help="Skip git diff/status evidence collection.",
    )
    args = parser.parse_args()

    if args.tier.startswith("astra-") and not args.confirm_astra:
        print(
            "ERROR: Astra tier is gated. Obtain explicit user approval first, then pass --confirm-astra.",
            file=sys.stderr,
        )
        return 2

    if args.prompt_file:
        with open(args.prompt_file, "r", encoding="utf-8") as f:
            prompt_text = f.read()
    else:
        prompt_text = args.prompt

    # Auto-unarchive if resuming an archived managed session
    resume_sid = args.resume.strip()
    if resume_sid:
        if cleanup_codex_run.get_managed_status(resume_sid) == "archived":
            cleanup_codex_run.unarchive_session(resume_sid)

    model_id, effort = TIERS[args.tier]
    run_tag = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"
    out_file = f"/tmp/codex-out-{run_tag}.txt"
    raw_log = f"/tmp/codex-raw-{run_tag}.log"

    # Build command respecting Codex CLI 0.173+ arg placement:
    # -s and -C MUST precede `resume`!
    cmd = [cleanup_codex_run.resolve_codex_bin()]
    if args.search:
        cmd.append("--search")
    cmd.extend([
        "exec",
        "-s", args.sandbox,
        "-C", args.cwd,
    ])
    if args.skip_git_repo_check:
        cmd.append("--skip-git-repo-check")
    for extra_dir in args.add_dir:
        cmd.extend(["--add-dir", extra_dir])

    persist_session = args.keep_session or args.archive_after

    if resume_sid:
        cmd.extend([
            "resume",
            "-m", model_id,
            "-c", f'model_reasoning_effort="{effort}"',
            "-o", out_file,
            resume_sid,
            prompt_text,
        ])
    else:
        if not persist_session:
            cmd.append("--ephemeral")
        if args.worktree:
            cmd.append("--worktree")
        cmd.extend([
            "-m", model_id,
            "-c", f'model_reasoning_effort="{effort}"',
            "-o", out_file,
            prompt_text,
        ])

    start_time = time.time()
    with open(raw_log, "w", encoding="utf-8") as log_fh:
        proc = subprocess.run(
            cmd,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
    elapsed = time.time() - start_time

    raw_text = ""
    try:
        with open(raw_log, "r", encoding="utf-8", errors="replace") as f:
            raw_text = f.read()
    except OSError:
        pass

    meta = parse_raw_log(raw_text)
    final_msg = ""
    if os.path.exists(out_file):
        try:
            with open(out_file, "r", encoding="utf-8", errors="replace") as f:
                final_msg = f.read().strip()
        except OSError:
            pass

    git_evidence = ""
    if args.sandbox != "read-only" and not args.no_git_diff:
        git_evidence = collect_git_evidence(args.cwd, start_time)

    # Lifecycle handling: keep, archive, or immediately clean up
    removed_files = []
    deleted_sessions = []
    sid = meta["session_id"] or resume_sid
    lifecycle_note = ""

    if sid:
        if args.archive_after and proc.returncode == 0:
            archived_ok = cleanup_codex_run.archive_session(sid, label=args.label)
            lifecycle_note = "archived" if archived_ok else "kept(archive-failed)"
        elif args.keep_session:
            cleanup_codex_run.record_managed_session(
                sid, label=args.label, cwd=args.cwd, status="active"
            )
            lifecycle_note = "kept(active)"
        else:
            try:
                cleanup_codex_run.cleanup_session(sid, removed_files, deleted_sessions)
                lifecycle_note = f"cleaned(sessions={len(deleted_sessions)})"
            except Exception as exc:
                lifecycle_note = f"cleanup-warn({exc})"
    else:
        lifecycle_note = "no-session-id"

    cleanup_codex_run.remove_if_exists(out_file, removed_files)
    keep_raw = args.keep_log or proc.returncode != 0
    if not keep_raw:
        cleanup_codex_run.remove_if_exists(raw_log, removed_files)

    if args.prompt_file and proc.returncode == 0:
        real_pf = os.path.abspath(args.prompt_file)
        if os.path.basename(real_pf).startswith("codex-prompt-") and (
            real_pf.startswith("/tmp/") or real_pf.startswith("/private/tmp/")
        ):
            cleanup_codex_run.remove_if_exists(args.prompt_file, removed_files)

    # Always run bounded GC on agent-managed sessions (max 5 kept, 14d TTL) + stale /tmp files
    gc_stats = cleanup_codex_run.gc_managed_sessions(exclude_sid=sid if persist_session else "")

    # Print concise, high-signal report
    status_str = "ok" if proc.returncode == 0 else "failed"
    print("=== CODEX RUN SUMMARY ===")
    print(f"status: {status_str} (exit={proc.returncode}, elapsed={elapsed:.1f}s)")
    print(
        f"model: {meta['model'] or model_id} "
        f"(effort={meta['effort'] or effort}, tier={args.tier}, sandbox={args.sandbox})"
    )
    print(
        f"session_id: {sid or '(unknown)'} "
        f"({lifecycle_note}, files_cleaned={len(removed_files)}, "
        f"managed_kept={gc_stats['remaining_managed']}/{cleanup_codex_run.DEFAULT_MAX_KEPT})"
    )
    if meta["tokens_used"]:
        print(f"tokens_used: {meta['tokens_used']}")
    if keep_raw:
        print(f"raw_log: {raw_log}")

    print("\n--- FINAL RESPONSE ---")
    print(final_msg if final_msg else "(empty)")

    if git_evidence:
        print("\n--- GIT EVIDENCE ---")
        print(git_evidence)

    if proc.returncode != 0 and raw_text:
        tail_lines = raw_text.splitlines()[-40:]
        print("\n--- ERROR TAIL (last 40 lines) ---")
        print("\n".join(tail_lines))

    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
