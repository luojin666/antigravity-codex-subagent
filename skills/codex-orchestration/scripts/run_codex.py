#!/usr/bin/env python3
"""Quiet, verifiable wrapper for local Codex CLI execution.

Features:
1. Redirects verbose Codex logs to /tmp; returns concise structured summary + real git evidence.
2. Enforces explicit 6-tier model routing (astra-max [confirm-gated], astra-high, astra-medium, sol-high default, sol-low, terra-low).
3. Supports hot-cache context reuse (--keep-session / --resume <UUID>) with bounded auto-GC.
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
    # Canonical 6-tier routing table (AA Intelligence Index v5.1)
    "astra-max": ("gpt-6.3-astra", "max"),       # 🔴 极限攻坚 (智能 61, TB 66.2%, ~$8.06, 15.7m, 需确认)
    "astra-high": ("gpt-6.3-astra", "high"),     # 🟠 攻坚     (智能 58, TB 64.1%, ~$2.39, 4.9m)
    "astra-medium": ("gpt-6.3-astra", "medium"), # 🟣 进阶快枪 (智能 54, TB 60.6%, ~$1.20, 2.8m)
    "sol-high": ("gpt-6.2-sol", "high"),         # 🟡 普通默认 (智能 51, TB 58.1%, ~$0.65, 5.8m)
    "sol-low": ("gpt-6.2-sol", "low"),           # 🔵 节约     (智能 36, TB 37.9%, ~$0.22, 2.1m)
    "terra-low": ("gpt-6.1-terra", "low"),       # ⚪ 极致节约 (智能 25, TB 15.2%, ~$0.08, 1.6m)
    # Optional & backward-compatible aliases
    "astra-xhigh": ("gpt-6.3-astra", "xhigh"),
    "astra-ultra": ("gpt-6.3-astra", "ultra"),
    "sol-max": ("gpt-6.2-sol", "max"),
    "sol-xhigh": ("gpt-6.2-sol", "xhigh"),
    "sol-medium": ("gpt-6.2-sol", "medium"),
    "terra-max": ("gpt-6.1-terra", "max"),
}

CONFIRM_REQUIRED_TIERS = {"astra-max", "astra-ultra"}


def parse_raw_log(log_text: str) -> dict:
    info = {
        "session_id": "",
        "model": "",
        "effort": "",
        "tokens_used": "",
    }
    m = re.search(r"^session id:\s*([0-9a-fA-F-]{36})\s*$", log_text, re.MULTILINE)
    if m and cleanup_codex_run.UUID_RE.fullmatch(m.group(1)):
        info["session_id"] = m.group(1).lower()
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
        default="sol-high",
        help="Model tier (default: sol-high).",
    )
    parser.add_argument(
        "--confirm-astra-max",
        "--confirm-astra",
        dest="confirm_astra_max",
        action="store_true",
        help="Required confirmation flag before running expensive astra-max / astra-ultra tiers.",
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
        help="Keep an eligible session in the hot pool for --resume follow-ups.",
    )
    parser.add_argument(
        "--label",
        default="",
        help="Short repo, project, or server label stored with a kept session.",
    )
    parser.add_argument(
        "--resume",
        default="",
        help="Resume an existing session UUID.",
    )
    parser.add_argument(
        "--conv-id",
        default=os.environ.get("ANTIGRAVITY_CONVERSATION_ID", ""),
        help="Owner conversation ID (defaults to ANTIGRAVITY_CONVERSATION_ID).",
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

    if args.tier in CONFIRM_REQUIRED_TIERS and not args.confirm_astra_max:
        parser.error(
            f"tier '{args.tier}' (~$8.06/task) requires explicit user confirmation; "
            "ask the user first and pass --confirm-astra-max."
        )

    if args.prompt_file:
        with open(args.prompt_file, "r", encoding="utf-8") as f:
            prompt_text = f.read()
    else:
        prompt_text = args.prompt

    resume_sid = args.resume.strip().lower()
    if resume_sid:
        if not cleanup_codex_run.UUID_RE.fullmatch(resume_sid):
            parser.error("--resume requires a session UUID")
        with cleanup_codex_run.registry_lock():
            prior = cleanup_codex_run.load_registry()["sessions"].get(resume_sid)
            if prior is not None and not cleanup_codex_run.is_hot_session(
                resume_sid, prior, time.time()
            ):
                cleanup_codex_run.cleanup_session(resume_sid, [], [])
                parser.error(f"managed session {resume_sid} is no longer hot")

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
        if not args.keep_session:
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

    removed_files = []
    deleted_sessions = []
    sid = meta["session_id"] or resume_sid
    kept_hot = False
    lifecycle_note = "no-session-id"

    if sid:
        lifecycle_note = ""
        ctx_tokens = cleanup_codex_run.read_last_context_tokens(sid)
        if not ctx_tokens:
            ctx_tokens = int(meta["tokens_used"].replace(",", "") or 0)

        with cleanup_codex_run.registry_lock():
            if args.keep_session and proc.returncode == 0:
                prior = cleanup_codex_run.load_registry()["sessions"].get(resume_sid, {})
                turns = prior.get("turns", 0) + 1
                max_ctx = cleanup_codex_run.DEFAULT_MAX_CONTEXT_TOKENS
                max_turns = cleanup_codex_run.DEFAULT_MAX_TURNS
                ttl = cleanup_codex_run.DEFAULT_HOT_TTL_MIN
                if ctx_tokens > max_ctx:
                    lifecycle_note = f"retired(ctx>{max_ctx // 1000}k)"
                elif turns >= max_turns:
                    lifecycle_note = f"retired(turns>={max_turns})"
                else:
                    cleanup_codex_run.record_managed_session(
                        sid,
                        label=args.label,
                        cwd=args.cwd,
                        owner_conv_id=args.conv_id,
                        turns=turns,
                        last_context_tokens=ctx_tokens,
                    )
                    kept_hot = True
                    lifecycle_note = (
                        f"kept(hot, turns={turns}/{max_turns}, "
                        f"ctx={ctx_tokens // 1000}k/{max_ctx // 1000}k, ttl={ttl}m)"
                    )
            if not kept_hot:
                try:
                    cleanup_codex_run.cleanup_session(sid, removed_files, deleted_sessions)
                    lifecycle_note = lifecycle_note or f"cleaned(sessions={len(deleted_sessions)})"
                except (OSError, ValueError) as exc:
                    note = f"cleanup-warn({exc})"
                    lifecycle_note = f"{lifecycle_note}, {note}" if lifecycle_note else note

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

    gc_stats = cleanup_codex_run.gc_managed_sessions(exclude_sid=sid if kept_hot else "")

    git_evidence = ""
    if args.sandbox != "read-only" and not args.no_git_diff:
        git_evidence = collect_git_evidence(args.cwd, start_time)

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
        f"managed_kept={gc_stats['remaining_managed']}/{cleanup_codex_run.DEFAULT_SAFETY_CAP})"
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
