<p align="center">
  <img src="./assets/banner.png" alt="Antigravity Codex Subagent 项目横幅" width="960">
</p>

<h1 align="center">Antigravity Codex Subagent</h1>

<p align="center">Antigravity 把需求编译成规格，Codex 静音执行，最后用 Git Diff 验收。</p>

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
  <a href="#快速安装">快速安装</a> · <a href="#架构与工作流">架构与工作流</a> · <a href="#模型路由与-astra-门禁">模型路由</a>
</p>

## 痛点与核心价值

主 Agent 的额度珍贵，优先用来理解业务意图、做工程决策和验收。额度更充裕的 Codex 承担编码、检索、测试和独立复核。

要破除 GPT 的「叠甲大师」习气，Antigravity 先消化模糊需求，把目标目录、改动边界和验收标准编译成确定性规格。Codex 按规格静音执行，Antigravity 用最终结论和真实的 `git diff --stat` 铁证对照验收。

## 架构与工作流

![Antigravity 从需求拆解到 Codex 执行与 Git 验收的工作流](./assets/workflow.png)

```mermaid
flowchart LR
    Request["用户需求"] --> Plan["Antigravity<br/>理解意图 · 编译规格"]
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

| 能力 | 裸跑 `codex exec` | 本插件静音封装 |
| --- | --- | --- |
| 主 Agent 上下文 | 输出过程日志和最终回复 | 过程日志写入临时文件，主 Agent 收到执行摘要与最终结论，上下文噪声减少 **95%+** |
| Git 验收 | 手动补查工作区改动 | 写任务自动附 `git diff --stat`，覆盖已暂存与未暂存改动，并列出新增文件 |
| 并行调度 | 手动启动多路执行并汇总 | 支持独立任务并行派发，**4 并发实测提速 3.3x** |

执行失败时保留原始日志，并回传末尾 40 行，便于定位失败原因。

## 多 Agent 编排

- **单路执行**适合范围明确的修复或检索。
- **并行执行**适合从不同角度独立复核。只读任务用 `--sandbox read-only`，同仓库并行修改时用 `--worktree` 隔离。
- **分阶段执行**适合复杂改动。先实现，再并行跑测试和独立复核，发现问题就续接原开发会话返修。

## 模型路由与 Astra 门禁

| 档位 | `--tier` | 模型与推理强度 | 适合的任务 |
| --- | --- | --- | --- |
| 高档（默认） | `sol-max` | `gpt-6.2-sol` · `max` | 跨文件功能开发、复杂重构、深度复核 |
| 中档 | `sol-high` | `gpt-6.2-sol` · `high` | 边界清晰的单模块修改、测试与验证 |
| 低档 | `terra-max` | `gpt-6.1-terra` · `max` | 小改动、资料检索、配图和简单网页操作 |
| 人工确认 | `astra-*` | `gpt-6.2-astra` · `max` / `ultra` | `astra-max` 和 `astra-ultra` 均须传入 `--confirm-astra` |

用户当轮明确批准后才传 `--confirm-astra`。脚本在启动 Codex 前校验该参数，遇到未确认的 Astra 请求会以退出码 `2` 终止。

## 热 / 温 / 冷三层会话

| 层级 | 何时使用 | 会话如何流转 |
| --- | --- | --- |
| **热** | 正在开发或返修 | 一个需求保留一个开发会话。初次执行用 `--keep-session`，返修用 `--resume <UUID> --keep-session`，延续原上下文并充分复用 Prompt Cache。 |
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

Antigravity 只需处理执行摘要、最终结论和 Git 改动证据。完整过程日志写入临时文件，成功后默认清理，需要保留时可加 `--keep-log`。

### 怎样减少 Codex 的反复确认和保留措辞？

在派发前写清目标目录、允许改动的范围和验收标准。Codex 按明确的规格执行，完成后回报产物、验证结果和实际阻塞项。[调度手册](./skills/codex-orchestration/SKILL.md)

### 自动回收会影响我在 Codex Desktop 手动开的会话吗？

Auto-GC 只处理插件台账记录的会话 UUID。一次性复核默认使用临时会话，需要续接的开发任务可以用 `--keep-session` 保留。

### 为什么 Astra 请求返回退出码 2？

`astra-max` 和 `astra-ultra` 需要用户明确批准。本轮取得批准后，派发时加上 `--confirm-astra`。
