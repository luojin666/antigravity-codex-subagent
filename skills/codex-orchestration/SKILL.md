---
name: codex-orchestration
description: >-
  Quiet auto-cleaning wrapper (`run_codex.py`), target-based hot session reuse
  with bounded auto-GC (`--keep-session`, `--resume`, `--suggest`),
  adaptive multi-Codex orchestration patterns, and anti-hedging prompt
  templates for the local Codex CLI (`gpt-6.3-astra` / `gpt-6.2-sol` / `gpt-6.1-terra`).
---

# Codex 调度手册（v2.5.0）

静音包装脚本调用本机 Codex CLI，优先使用 `CODEX_BIN`，然后依次探测 ChatGPT Desktop、Codex Desktop 内置 CLI 和 `PATH` 中的 `codex`。

`python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/run_codex.py`

清理与热会话查询脚本

`python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/cleanup_codex_run.py`

## 1. 通用调用规范（保持前缀可自动放行）

- 使用 `run_command` 并设 `BypassSandbox: true`、`WaitMsBeforeAsync: 5000`（多路并发用 `500`）、`NotificationTimeoutSeconds: 300`。
- **禁止拼接 Shell 语法**（不用 `&&`、`;`、`|`、`$VAR`、`$(...)`），保证命令前缀可被「始终允许」匹配。
- **长 Prompt 写文件传参**：先在沙盒内用 `write_file` 写 `/tmp/codex-prompt-<slug>.txt`，再传 `--prompt-file /tmp/codex-prompt-<slug>.txt`（执行成功后脚本自动删掉该临时文件）。
- 除 `astra-max` 外其余五档均已放开（无需人工确认），结合 AA v5.1 智力、成本与耗时按难度灵活选档：常规默认 `sol-high`（51 / $0.65 / 5.8m），快速进阶选 `astra-medium`（54 / $1.20 / 2.8m），高难攻坚选 `astra-high`（58 / $2.39 / 4.9m），轻量任务向下选 `sol-low`（36 / $0.22 / 2.1m）、`terra-low`（25 / $0.08 / 1.6m）。**`astra-max`（61 / $8.06 / 15.7m）必须先获得用户明确确认后，加 `--confirm-astra-max` 才可调用。**

## 2. 按目标复用热会话

### 发现可复用会话

开始处理仓库前查询热会话。结果优先显示匹配工作目录的会话。选择本对话中对应目标的 UUID，或为该目标新建会话。

```bash
python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/cleanup_codex_run.py --suggest --cwd /path/to/repo
```

### 一次性任务

独立代码复核、并行调研、一次性生图和快速查询使用临时会话，省略 `--keep-session`。

```bash
python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/run_codex.py --tier sol-high --sandbox read-only --cwd /path/to/repo --prompt-file /tmp/codex-prompt-review.txt
```

联网调研可用 `--tier sol-low --sandbox read-only --search --no-git-diff` 或 `--tier sol-high`（极简信息提取可用 `--tier terra-low`）。

### 首轮执行与续接

在同一个 Antigravity 对话内，针对同一仓库、项目或服务器迭代编码、调试、做实验或反复检查代码时，首轮用 `--keep-session --label <target>`，后续用 `--resume <UUID> --keep-session` 续接同一目标的热会话。

```bash
python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/run_codex.py --tier sol-high --sandbox workspace-write --keep-session --label target-slug --cwd /path/to/repo --prompt-file /tmp/codex-prompt-impl.txt
```

从输出摘要中记录目标及其 `session_id`，用实际 UUID 替换 `SESSION_UUID`。

```bash
python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/run_codex.py --tier sol-high --sandbox workspace-write --resume SESSION_UUID --keep-session --cwd /path/to/repo --prompt-file /tmp/codex-prompt-fix.txt
```

### 自动回收

脚本从 `ANTIGRAVITY_CONVERSATION_ID` 获取父对话 ID，也可传入 `--conv-id <ID>`。每次运行后和 `--suggest` 查询时会永久删除空闲超过 **45 分钟**、输入上下文超过 **120K token**、已完成 **5 轮**或父对话目录 `~/.gemini/antigravity/brain/<ID>` 已删除的托管会话。池内超过 **20 个**时按最后使用时间从旧到新回收。

用 `--gc` 手动运行回收，`--list-managed` 查看台账，或用 `--session-id <UUID>` 删除指定会话。

## 3. 生图、浏览器与 Worktree 模板

- **生成/编辑图片（日常/节约档，内置 `image_gen`）**：
  ```bash
  python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/run_codex.py --tier sol-low --sandbox workspace-write --skip-git-repo-check --no-git-diff --cwd /path/to/target_dir --prompt "Use your built-in image_gen tool to generate <画面、尺寸、透明背景要求>, save/copy the final image to </path/to/target_dir/filename.png>, and report only the saved absolute file path."
  ```
- **操作浏览器 / 桌面交互（节约档 `sol-low` 或普通档 `sol-high`）**：
  ```bash
  python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/run_codex.py --tier sol-high --sandbox danger-full-access --skip-git-repo-check --no-git-diff --cwd /path/to/workspace --prompt-file /tmp/codex-prompt-browser.txt
  ```
- **同仓库并发写（`--worktree`）合并后清理**：
  ```bash
  python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/cleanup_codex_run.py --worktree-path ~/.codex/worktrees/<name>
  ```

## 4. 反「叠甲大师」Prompt 模板

```text
[Task]
<一句话明确要产出的最终结果>

[Scope & Context]
- Working root: <目录绝对路径>
- Target files / URLs / Output paths: <精确路径或地址>
- Concrete requirements:
  1. <确定性规则 1（提前拍板设计决策，不留开放式反问）>
  2. <确定性规则 2>
- Safety constraints: <当前项目 AGENTS.md 的红线>

[Execution & Output Discipline]
Execute end-to-end directly without asking confirmation questions. Do NOT include disclaimers, hedging caveats, boilerplate preambles, or line-by-line code tutorials. Verify your work locally, then reply ONLY with: (1) files/artifacts created or modified, (2) verification result, (3) any hard blocker encountered.
```
