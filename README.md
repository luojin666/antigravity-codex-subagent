<p align="center">
  <img src="./assets/banner.png" alt="Antigravity Codex Subagent project banner" width="960">
</p>

<h1 align="center">Antigravity Codex Subagent</h1>

<p align="center"><strong>Run local OpenAI Codex CLI workers from Antigravity.</strong> Antigravity defines the work and verifies the results.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Antigravity-Plugin-7357D8?style=flat-square" alt="Antigravity Plugin">
  <img src="https://img.shields.io/badge/Codex-CLI-242B3D?style=flat-square" alt="Codex CLI">
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/Zero%20Dependencies-0F766E?style=flat-square" alt="Zero Dependencies">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-238636?style=flat-square" alt="License: MIT"></a>
</p>

<p align="center">
  <strong>English</strong> · <a href="./README.zh-CN.md">简体中文</a> · <a href="./README.ja.md">日本語</a> · <a href="./README.ko.md">한국어</a>
</p>

<p align="center">
  <a href="#quick-install">Quick Install</a> · <a href="#architecture-and-workflow">Architecture</a> · <a href="#model-routing-and-astra-approval">Model Routing</a> · <a href="#customize-model-tiers--gc-settings">Customize Model Tiers</a>
</p>

## Role Separation and Parallel Execution

Antigravity interprets user intent, breaks the work into clear engineering tasks, and checks the results and Git diffs against the acceptance criteria. It dispatches coding, research, image generation, and browser automation to one or more local OpenAI Codex CLI workers. Independent tasks can run in parallel through a quiet wrapper that captures logs and automatically cleans up managed sessions.

Antigravity turns open-ended requests into actionable specs with a working directory, explicit scope, and acceptance criteria. Codex can proceed directly, with fewer clarifying exchanges and less need to hedge about scope or expected results.

## Architecture and Workflow

![Antigravity workflow from task planning through Codex execution and Git verification](./assets/workflow.png)

```mermaid
flowchart LR
    Request["User request"] --> Plan["Antigravity<br/>Clarify intent · Define scope"]
    Plan --> Dispatch["run_codex.py<br/>Route models · Dispatch quietly"]
    Dispatch --> Execute["Codex CLI<br/>Execute · Review in parallel"]
    Execute --> Evidence["Final result · Git diff"]
    Evidence --> Verify["Antigravity<br/>Check against the brief"]
    Verify -. Resume for follow-up fixes .-> Dispatch
    Dispatch -.-> Sessions["Session registry<br/>Keep · Archive · Auto-GC"]

    classDef agent fill:#F0EBFF,stroke:#7954C5,color:#331E60
    classDef runner fill:#E6F0FF,stroke:#4275BD,color:#1A3E6E
    classDef result fill:#E4F6EF,stroke:#36876F,color:#164F3D
    class Plan,Verify agent
    class Dispatch,Execute runner
    class Evidence,Sessions result
```

## Quiet Wrapper vs. Direct Codex CLI

| Capability | Direct `codex exec` | Quiet Wrapper |
| --- | --- | --- |
| Execution output | Streams execution logs and the final reply | Writes logs to a temporary file and returns a concise run summary and the final reply. |
| Git verification | Check workspace changes separately | Write runs include staged and unstaged `git diff --stat` output and list new untracked files. |
| Parallel execution | Start each run and collect the results yourself | Antigravity can dispatch independent runs concurrently and collect a summary from each worker. |

If a run fails, the wrapper keeps the full log and returns its last 40 lines for troubleshooting.

## Multi-Agent Orchestration

- **Single run** for a focused fix or lookup.
- **Parallel runs** for independent reviews. Use `--sandbox read-only` for inspection and `--worktree` to isolate concurrent edits in the same repository.
- **Staged runs** for complex changes. Implement first, then run tests and an independent review in parallel. Resume the original development session for fixes.

## Model Routing and Astra Approval

| Level | `--tier` | Model and reasoning effort | Best for |
| --- | --- | --- | --- |
| High (default) | `sol-max` | `gpt-6.2-sol` · `max` | Cross-file features, complex refactors, and in-depth reviews |
| Medium | `sol-high` | `gpt-6.2-sol` · `high` | Scoped module changes, testing, and verification |
| Low | `terra-max` | `gpt-6.1-terra` · `max` | Small edits, research, images, and simple browser tasks |
| Approval required | `astra-*` | `gpt-6.2-astra` · `max` / `ultra` | `astra-max` and `astra-ultra` require `--confirm-astra` |

Pass `--confirm-astra` after the user explicitly approves the request in the current turn. The wrapper checks the flag before starting Codex and exits with code `2` if it is missing.

## Customize Model Tiers & GC Settings

Edit `TIERS` in [`skills/codex-orchestration/scripts/run_codex.py`](./skills/codex-orchestration/scripts/run_codex.py). Each key is a `--tier` value, and each tuple sets the model ID and reasoning effort. Replace either value as needed with settings supported by your Codex CLI, using model IDs such as `o3`, `gpt-5.4-codex`, or `gpt-6.2-sol`.

```python
TIERS = {
    "sol-max": ("gpt-6.2-sol", "max"),
    "sol-high": ("gpt-6.2-sol", "high"),
    "terra-max": ("gpt-6.1-terra", "max"),
    "astra-max": ("gpt-6.2-astra", "max"),
    "astra-ultra": ("gpt-6.2-astra", "ultra"),
}
```

Update the routing table in [`rules/AGENTS.md`](./rules/AGENTS.md) to tell Antigravity when to choose each tier. See [`skills/codex-orchestration/SKILL.md`](./skills/codex-orchestration/SKILL.md) for command examples.

To adjust automatic cleanup, edit `DEFAULT_MAX_KEPT = 5` (maximum managed sessions) and `DEFAULT_MAX_AGE_DAYS = 14` (maximum days of inactivity) in [`skills/codex-orchestration/scripts/cleanup_codex_run.py`](./skills/codex-orchestration/scripts/cleanup_codex_run.py).

## Hot / Warm / Cold Sessions and Auto-GC

| Stage | When to use it | How it works |
| --- | --- | --- |
| **Hot** | Active development or follow-up fixes | Keep one development session per task with `--keep-session`. For fixes, use `--resume <UUID> --keep-session` to carry over context and reuse the prompt cache. |
| **Warm** | A feature has passed review and may need another update soon | Archive it with `cleanup_codex_run.py --archive-session <UUID>`. The wrapper unarchives it when you next pass `--resume <UUID>`. |
| **Cold** | Work may pick up weeks or months later | Leave a short handoff in the project docs. Start a fresh session with the notes and the current code. |

One-off searches and reviews use ephemeral sessions by default. Kept and archived sessions share the plugin's `.state/managed_sessions.json` registry. Auto-GC runs after each Codex execution, keeps **up to five managed sessions total**, and removes entries after **14 days of inactivity**. It acts on UUIDs in the registry, leaving manually created, unmanaged Codex Desktop sessions alone.

## Quick Install

**Get started in 30 seconds.** Have Antigravity, Git, Python 3.9+, and an authenticated Codex CLI ready.

```bash
git clone https://github.com/luojin666/antigravity-codex-subagent.git ~/.gemini/config/plugins/codex-subagent
```

Set `CODEX_BIN` to an executable path or command name to choose a specific CLI. Otherwise, the wrapper checks the CLI bundled with ChatGPT Desktop on macOS, then Codex Desktop, then looks for a standalone `codex` on `PATH`.

You can now ask Antigravity to run Codex in plain language.

- “Have Codex fix the duplicate requests during list pagination, run the relevant tests, and show me the Git diff summary.”
- “Run two read-only Codex reviews in parallel. Have one check input edge cases and the other check test coverage.”
- “Resume the development session to fix the review findings, then archive it once the changes pass verification.”

## Repository Layout

```text
antigravity-codex-subagent/
├── .gitignore
├── LICENSE
├── README.md
├── README.zh-CN.md
├── README.ja.md
├── README.ko.md
├── plugin.json
├── assets/
│   ├── banner.png
│   ├── logo.svg
│   └── workflow.png
├── rules/
│   └── AGENTS.md
└── skills/
    └── codex-orchestration/
        ├── SKILL.md
        └── scripts/
            ├── cleanup_codex_run.py
            └── run_codex.py
```

## FAQ

### Why use the Quiet Wrapper?

Antigravity receives the run summary, final reply, and Git change evidence. The wrapper stores the full execution log in a temporary file and removes it after a successful run by default. Pass `--keep-log` to retain it.

### How do I write a task Codex can execute directly?

Give Codex the working directory, scope, and acceptance criteria up front so it can act on a clear brief and report the outputs, verification, and any real blockers. [Orchestration guide](./skills/codex-orchestration/SKILL.md)

### Does Auto-GC touch sessions I started in Codex Desktop?

Auto-GC only processes session UUIDs tracked by the plugin. One-off reviews use ephemeral sessions by default. Use `--keep-session` for development work you plan to resume.

### Why did an Astra request exit with code 2?

Both `astra-max` and `astra-ultra` require explicit user approval. Once the user approves in the current turn, dispatch the request with `--confirm-astra`.
