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
  <a href="#quick-install">Quick Install</a> · <a href="#architecture-and-workflow">Architecture</a> · <a href="#model-tier-routing">Model Routing</a> · <a href="#customize-model-tiers--gc-settings">Customize Model Tiers</a>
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
    Dispatch -.-> Sessions["Hot session pool<br/>Reuse · Auto-GC"]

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

## Model Tier Routing

| Tier | Model | Reasoning effort | AA Index (v5.1) | Approx. cost | Avg. time | Best for |
| --- | --- | --- | ---: | ---: | ---: | --- |
| `astra-max` | `gpt-6.3-astra` | `max` | 61 | ~$8.06 | 15.7m | Extreme tasks (**requires user confirmation** via `--confirm-astra-max`) |
| `astra-high` | `gpt-6.3-astra` | `high` | 58 | ~$2.39 | 4.9m | Complex coding, deep reasoning, and analysis |
| `astra-medium` | `gpt-6.3-astra` | `medium` | 54 | ~$1.20 | 2.8m | Fast high-capability coding and architecture work |
| `sol-high` | `gpt-6.2-sol` | `high` | 51 | ~$0.65 | 5.8m | **Default** balanced workhorse |
| `sol-low` | `gpt-6.2-sol` | `low` | 36 | ~$0.22 | 2.1m | Simple, batch, or mechanical tasks |
| `terra-low` | `gpt-6.1-terra` | `low` | 25 | ~$0.08 | 1.6m | Minimal extraction, conversion, or checks |

Antigravity routes the five standard tiers (`astra-high` down to `terra-low`) automatically without manual confirmation. Because `astra-max` is expensive and slow (~$8.06 / 15.7m per task), `run_codex.py` blocks it until the user confirms and `--confirm-astra-max` (or legacy `--confirm-astra`) is passed. Optional and legacy aliases remain supported (`astra-xhigh`, `astra-ultra`, `sol-max`, `sol-xhigh`, `sol-medium`, `terra-max`).

## Customize Model Tiers & GC Settings

Edit `TIERS` in [`skills/codex-orchestration/scripts/run_codex.py`](./skills/codex-orchestration/scripts/run_codex.py). Each key is a `--tier` value, and each tuple sets the model ID and reasoning effort. Replace either value as needed with settings supported by your Codex CLI, using model IDs such as `o3`, `gpt-5.4-codex`, or `gpt-6.2-sol`.

```python
TIERS = {
    "astra-max": ("gpt-6.3-astra", "max"),
    "astra-high": ("gpt-6.3-astra", "high"),
    "astra-medium": ("gpt-6.3-astra", "medium"),
    "sol-high": ("gpt-6.2-sol", "high"),
    "sol-low": ("gpt-6.2-sol", "low"),
    "terra-low": ("gpt-6.1-terra", "low"),
}
```

Update the routing table in [`rules/AGENTS.md`](./rules/AGENTS.md) to tell Antigravity when to choose each tier. See [`skills/codex-orchestration/SKILL.md`](./skills/codex-orchestration/SKILL.md) for command examples.

Adjust the hot session pool defaults in [`skills/codex-orchestration/scripts/cleanup_codex_run.py`](./skills/codex-orchestration/scripts/cleanup_codex_run.py).

```python
DEFAULT_HOT_TTL_MIN = 45
DEFAULT_MAX_CONTEXT_TOKENS = 120_000
DEFAULT_MAX_TURNS = 5
```

## Hot-Cache-Only Session Pool

For iterative coding, debugging, experiments, or repeated code inspection on the same repo, project, or server within one Antigravity conversation, start with `--keep-session --label <target>`. Follow up with `--resume <UUID> --keep-session` to carry over context and reuse the prompt cache when available. Independent code reviews, parallel research, one-off image generation, and quick lookups use ephemeral sessions.

Before starting work on a repo, run `cleanup_codex_run.py --suggest --cwd <dir>` to list eligible sessions, with matches for the working directory first.

Auto-GC runs after each Codex execution and before each suggestion. It permanently deletes a managed session once it has been idle for **more than 45 minutes**, its input context **exceeds 120K tokens**, it **completes its fifth turn**, or its parent Antigravity conversation directory is deleted. The pool holds up to **20 sessions** and evicts the oldest by last use when full. The wrapper reads the conversation ID from `ANTIGRAVITY_CONVERSATION_ID` or an explicit `--conv-id <ID>`.

## Codex Live Sidecar Panel

New in v2.4.0, Codex Live ([`sidecars/codex_monitor/`](./sidecars/codex_monitor/)) is a read-only web UI in the Antigravity Aux Pane. It automatically discovers active `run_codex.py` processes and streams their `/tmp/codex-raw-<pid>-*.log` logs with a 1.5-second refresh interval. The panel provides Follow auto-scroll, a keyword filter, a Copy button, and a 45-minute Hot Pool countdown. Operators can monitor runs in real time with zero additional model tokens because the panel keeps logs out of the model context.

## Quick Install

**Get started in 30 seconds.** Have Antigravity, Git, Python 3.9+, and an authenticated Codex CLI ready.

```bash
git clone https://github.com/luojin666/antigravity-codex-subagent.git ~/.gemini/config/plugins/codex-subagent
```

Set `CODEX_BIN` to an executable path or command name to choose a specific CLI. Otherwise, the wrapper checks the CLI bundled with ChatGPT Desktop on macOS, then Codex Desktop, then looks for a standalone `codex` on `PATH`.

You can now ask Antigravity to run Codex in plain language.

- “Have Codex fix the duplicate requests during list pagination, run the relevant tests, and show me the Git diff summary.”
- “Run two read-only Codex reviews in parallel. Have one check input edge cases and the other check test coverage.”
- “Resume the hot session for this repo, fix the review findings, and rerun the affected tests.”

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
├── sidecars/
│   └── codex_monitor/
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

Auto-GC only processes session UUIDs in the plugin's `.state/managed_sessions.json` registry.
