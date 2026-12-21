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
  <a href="#快速安装">快速安装</a> · <a href="#架构与工作流">架构与工作流</a> · <a href="#模型档位路由">模型路由</a> · <a href="#自定义模型档位与自动回收">自定义模型档位</a>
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
    Dispatch -.-> Sessions["热会话池<br/>复用 · 自动回收"]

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

## 模型档位路由

| 档位 | 模型 | 推理强度 | AA 智力 (v5.1) | 估算成本 | 平均耗时 | 说明 |
| --- | --- | --- | ---: | ---: | ---: | --- |
| `astra-max` | `gpt-6.3-astra` | `max` | 61 | ~$8.06 | 15.7m | 极限攻坚（**需先请求用户确认**，加 `--confirm-astra-max`） |
| `astra-high` | `gpt-6.3-astra` | `high` | 58 | ~$2.39 | 4.9m | 复杂开发、深度推理与分析 |
| `astra-medium` | `gpt-6.3-astra` | `medium` | 54 | ~$1.20 | 2.8m | 快速高能，代码强且耗时短 |
| `sol-high` | `gpt-6.2-sol` | `high` | 51 | ~$0.65 | 5.8m | **默认**均衡主力 |
| `sol-low` | `gpt-6.2-sol` | `low` | 36 | ~$0.22 | 2.1m | 简单、批量或机械性任务 |
| `terra-low` | `gpt-6.1-terra` | `low` | 25 | ~$0.08 | 1.6m | 极简提取、转换或检查 |

除 `astra-max` 外其余五个档位均由 Antigravity 自动路由，无需人工确认。由于 `astra-max` 单任务成本高且耗时长（~$8.06 / 15.7m），`run_codex.py` 默认拦截该档位，需先获得用户确认并传入 `--confirm-astra-max`（兼容旧参数 `--confirm-astra`）后才可执行。可选与旧档位别名（`astra-xhigh`、`astra-ultra`、`sol-max`、`sol-xhigh`、`sol-medium`、`terra-max`）仍受支持。

## 自定义模型档位与自动回收

修改 [`skills/codex-orchestration/scripts/run_codex.py`](./skills/codex-orchestration/scripts/run_codex.py) 中的 `TIERS` 字典。键名对应 `--tier` 的取值，每个元组依次指定模型 ID 和推理强度。可以按需替换任意一项，使用当前 Codex CLI 支持的设置，例如模型 ID `o3`、`gpt-5.4-codex` 或 `gpt-6.2-sol`。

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

同步更新 [`rules/AGENTS.md`](./rules/AGENTS.md) 中的路由表，指定 Antigravity 在哪些情况下选择各档位。命令示例见 [`skills/codex-orchestration/SKILL.md`](./skills/codex-orchestration/SKILL.md)。

在 [`skills/codex-orchestration/scripts/cleanup_codex_run.py`](./skills/codex-orchestration/scripts/cleanup_codex_run.py) 中可调整热会话池的默认值。

```python
DEFAULT_HOT_TTL_MIN = 45
DEFAULT_MAX_CONTEXT_TOKENS = 120_000
DEFAULT_MAX_TURNS = 5
```

## 热会话池与自动回收

在同一个 Antigravity 对话内，针对同一仓库、项目或服务器迭代编码、调试、做实验或反复检查代码时，首轮使用 `--keep-session --label <target>`，后续用 `--resume <UUID> --keep-session` 续接上下文，并在提示词缓存可用时复用缓存。独立代码复核、并行调研、一次性生图和快速查询使用临时会话。

开始处理仓库前，用 `cleanup_codex_run.py --suggest --cwd <dir>` 查询符合条件的会话。与指定工作目录匹配的会话排在前面。

每次 Codex 执行后及查询建议前都会运行 GC。托管会话在**空闲超过 45 分钟**、**输入上下文超过 120K token**、**完成第 5 轮**或父 Antigravity 对话目录被删除时会被永久删除。池内最多保留 **20 个会话**，超额时优先回收最久未使用的会话。父对话 ID 取自 `ANTIGRAVITY_CONVERSATION_ID`，也可通过 `--conv-id <ID>` 指定。

## Codex Live 侧车面板

Codex Live（[`sidecars/codex_monitor/`](./sidecars/codex_monitor/)）是 v2.4.0 新增的只读网页面板，位于 Antigravity Aux Pane 中。它自动发现正在运行的 `run_codex.py` 进程，每 1.5 秒刷新一次，实时显示对应的 `/tmp/codex-raw-<pid>-*.log` 日志。面板提供 Follow 自动滚动、关键词筛选和 Copy 复制按钮，并显示 45 分钟的热会话池（Hot Pool）倒计时。用户可以实时查看运行情况，面板日志不进入模型上下文，额外消耗的模型 token 为 0。

## 快速安装

**30 秒上手**。准备 Antigravity、Git、Python 3.9+ 和已登录的 Codex CLI。

```bash
git clone https://github.com/luojin666/antigravity-codex-subagent.git ~/.gemini/config/plugins/codex-subagent
```

脚本优先读取 `CODEX_BIN` 环境变量，可指定可执行文件路径或命令名。未设置时，依次探测 macOS 上的 ChatGPT Desktop、Codex Desktop 内置 CLI，再查找 `PATH` 中的独立 `codex`。

在 Antigravity 中用自然语言派发任务即可。

- 「让 Codex 修复列表翻页时的重复请求，跑相关测试，再用 Git Diff 摘要帮我验收。」
- 「用两个只读 Codex 并行检查这个模块，分别核对输入边界和测试覆盖。」
- 「续接这个仓库的热会话，修复复核发现的问题，再跑一遍相关测试。」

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
├── sidecars/
│   └── codex_monitor/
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

Auto-GC 只处理插件台账 `.state/managed_sessions.json` 中的会话 UUID。
