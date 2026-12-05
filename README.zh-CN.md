<p align="center">
  <img src="./assets/banner.png" alt="Antigravity Codex Subagent 项目横幅" width="960">
</p>

<h1 align="center">Antigravity Codex Subagent</h1>

<p align="center"><strong>在 Antigravity 中调度本地 OpenAI Codex CLI。</strong> Antigravity 定义任务并验证结果。</p>

<p align="center">
  <img src="https://img.shields.io/badge/Antigravity-Plugin-7357D8?style=flat-square" alt="Antigravity Plugin">
  <img src="https://img.shields.io/badge/Codex-CLI-242B3D?style=flat-square" alt="Codex CLI">
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/Zero%20Dependencies-0F766E?style=flat-square" alt="Zero Dependencies">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-238636?style=flat-square" alt="License: MIT"></a>
</p>

<p align="center">
  <a href="./README.md">English</a> · <strong>简体中文</strong> · <a href="./README.ja.md">日本語</a> · <a href="./README.ko.md">한국어</a>
</p>

<p align="center">
  <a href="#快速安装">快速安装</a> · <a href="#架构与工作流">架构与工作流</a> · <a href="#模型路由与-astra-审批">模型路由</a> · <a href="#自定义模型档位与自动回收">自定义模型档位</a>
</p>

## 职责分工与并行执行

Antigravity 理解用户意图，将需求拆解为明确的工程任务，并依据验收标准核对执行结果和 Git 差异。它将编码、资料调研、图像生成和浏览器自动化交给一个或多个本地 OpenAI Codex CLI 实例。独立任务可以通过静音封装脚本并行执行，脚本负责收集日志和自动清理托管会话。

Antigravity 将开放式需求整理成可直接执行的规格，明确工作目录、改动范围和验收标准。Codex 可以按规格直接执行，减少围绕范围或预期结果的反复确认和不必要的保留措辞。

## 架构与工作流

![Antigravity 从需求拆解到 Codex 执行与 Git 验收的工作流](./assets/workflow.png)

```mermaid
flowchart LR
    Request["用户需求"] --> Plan["Antigravity<br/>理解意图 · 明确规格"]
    Plan --> Dispatch["run_codex.py<br/>模型路由 · 静音调度"]
    Dispatch --> Execute["Codex CLI<br/>执行 · 并行复核"]
    Execute --> Evidence["最终结论 · Git Diff"]
    Evidence --> Verify["Antigravity<br/>对照规格验收"]
    Verify -. 返修时续接会话 .-> Dispatch
    Dispatch -.-> Sessions["会话台账<br/>保活 · 归档 · GC"]

    classDef agent fill:#F0EBFF,stroke:#7954C5,color:#331E60
    classDef runner fill:#E6F0FF,stroke:#4275BD,color:#1A3E6E
    classDef result fill:#E4F6EF,stroke:#36876F,color:#164F3D
    class Plan,Verify agent
    class Dispatch,Execute runner
    class Evidence,Sessions result
```

## 核心特性对比

| 能力 | 直接运行 `codex exec` | 静音封装脚本 |
| --- | --- | --- |
| 执行输出 | 输出过程日志和最终回复 | 将过程日志写入临时文件，返回简明的执行摘要和最终回复 |
| Git 验收 | 手动补查工作区改动 | 写任务自动附 `git diff --stat`，覆盖已暂存与未暂存改动，并列出新增文件 |
| 并行调度 | 分别启动各次执行并手动汇总 | Antigravity 可以并行派发独立任务，并收集各实例的执行摘要 |

执行失败时保留原始日志，并回传末尾 40 行，便于定位失败原因。

## 多 Agent 编排

- **单路执行**适合范围明确的修复或检索。
- **并行执行**适合从不同角度独立复核。只读任务用 `--sandbox read-only`，同仓库并行修改时用 `--worktree` 隔离。
- **分阶段执行**适合复杂改动。先实现，再并行跑测试和独立复核，发现问题就续接原开发会话返修。

## 模型路由与 Astra 审批

| 档位 | `--tier` | 模型与推理强度 | 适合的任务 |
| --- | --- | --- | --- |
| 高档（默认） | `sol-max` | `gpt-6.2-sol` · `max` | 跨文件功能开发、复杂重构、深度复核 |
| 中档 | `sol-high` | `gpt-6.2-sol` · `high` | 边界清晰的单模块修改、测试与验证 |
| 低档 | `terra-max` | `gpt-6.1-terra` · `max` | 小改动、资料检索、配图和简单网页操作 |
| 人工确认 | `astra-*` | `gpt-6.2-astra` · `max` / `ultra` | `astra-max` 和 `astra-ultra` 均须传入 `--confirm-astra` |

用户当轮明确批准后才传 `--confirm-astra`。脚本在启动 Codex 前校验该参数，遇到未确认的 Astra 请求会以退出码 `2` 终止。

## 自定义模型档位与自动回收

修改 [`skills/codex-orchestration/scripts/run_codex.py`](./skills/codex-orchestration/scripts/run_codex.py) 中的 `TIERS` 字典。键名对应 `--tier` 的取值，每个元组依次指定模型 ID 和推理强度。可以按需替换任意一项，使用当前 Codex CLI 支持的设置，例如模型 ID `o3`、`gpt-5.4-codex` 或 `gpt-6.2-sol`。

```python
TIERS = {
    "sol-max": ("gpt-6.2-sol", "max"),
    "sol-high": ("gpt-6.2-sol", "high"),
    "terra-max": ("gpt-6.1-terra", "max"),
    "astra-max": ("gpt-6.2-astra", "max"),
    "astra-ultra": ("gpt-6.2-astra", "ultra"),
}
```

同步更新 [`rules/AGENTS.md`](./rules/AGENTS.md) 中的路由表，指定 Antigravity 在哪些情况下选择各档位。命令示例见 [`skills/codex-orchestration/SKILL.md`](./skills/codex-orchestration/SKILL.md)。

如需调整自动回收，可修改 [`skills/codex-orchestration/scripts/cleanup_codex_run.py`](./skills/codex-orchestration/scripts/cleanup_codex_run.py) 中的 `DEFAULT_MAX_KEPT = 5`（托管会话数量上限）和 `DEFAULT_MAX_AGE_DAYS = 14`（允许闲置的最长天数）。

## 热 / 温 / 冷三层会话

| 层级 | 何时使用 | 会话如何流转 |
| --- | --- | --- |
| **热** | 正在开发或返修 | 一个需求保留一个开发会话。初次执行用 `--keep-session`，返修用 `--resume <UUID> --keep-session`，复用原有上下文和提示词缓存。 |
| **温** | 重要功能已验收，近期可能迭代 | 用 `cleanup_codex_run.py --archive-session <UUID>` 归档，随后用 `--resume <UUID>` 时自动解档。 |
| **冷** | 跨周、跨月升级 | 把交接要点写进项目文档，下次开新会话读取交接和当前代码。 |

检索、复核等一次性任务默认用临时会话，结束后自动清理。保活与归档会话进入插件独立台账 `.state/managed_sessions.json`，每次运行触发 GC，**合计最多保留 5 个**，**14 天未使用自动回收**。自动 GC 只按台账中的 UUID 执行，Codex Desktop 自建的未托管会话由用户自行管理。

## 快速安装

**30 秒上手**。准备 Antigravity、Git、Python 3.9+ 和已登录的 Codex CLI。

```bash
git clone https://github.com/luojin666/antigravity-codex-subagent.git ~/.gemini/config/plugins/codex-subagent
```

脚本优先读取 `CODEX_BIN` 环境变量，可指定可执行文件路径或命令名。未设置时，依次探测 macOS 上的 ChatGPT Desktop、Codex Desktop 内置 CLI，再查找 `PATH` 中的独立 `codex`。

在 Antigravity 中用自然语言派发任务即可。

- 「让 Codex 修复列表翻页时的重复请求，跑相关测试，再用 Git Diff 摘要帮我验收。」
- 「用两个只读 Codex 并行检查这个模块，分别核对输入边界和测试覆盖。」
- 「延续上次的开发会话修复复核发现的问题，验收通过后归档。」

## 目录结构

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

## 常见问题

### 为什么要用静音封装？

Antigravity 收到执行摘要、最终回复和 Git 改动信息。完整过程日志写入临时文件，成功后默认清理，需要保留时可加 `--keep-log`。

### 怎样减少 Codex 的反复确认和保留措辞？

在派发前写清目标目录、允许改动的范围和验收标准。Codex 按明确的规格执行，完成后回报产物、验证结果和实际阻塞项。[调度手册](./skills/codex-orchestration/SKILL.md)

### 自动回收会影响我在 Codex Desktop 手动开的会话吗？

Auto-GC 只处理插件台账记录的会话 UUID。一次性复核默认使用临时会话，需要续接的开发任务可以用 `--keep-session` 保留。

### 为什么 Astra 请求返回退出码 2？

`astra-max` 和 `astra-ultra` 需要用户明确批准。本轮取得批准后，派发时加上 `--confirm-astra`。
