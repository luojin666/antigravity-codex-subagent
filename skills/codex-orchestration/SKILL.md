---
name: codex-orchestration
description: >-
  Quiet auto-cleaning wrapper (`run_codex.py`), hot/warm/cold session reuse
  with bounded auto-GC (`--keep-session`, `--resume`, `--archive-session`),
  adaptive multi-Codex orchestration patterns, and anti-hedging prompt
  templates for the local Codex CLI (`gpt-6.2-sol` / `gpt-6.1-terra`).
---

# Codex 全能执行器调度手册（v2.2 静音 + 复用 + 硬上限回收）

静音包装脚本调用本机 Codex CLI，优先使用 `CODEX_BIN`，然后依次探测 ChatGPT Desktop、Codex Desktop 内置 CLI 和 `PATH` 中的 `codex`。

`python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/run_codex.py`

收尾/归档/查询管理脚本：

`python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/cleanup_codex_run.py`

## 1. 通用调用规范（保持前缀可自动放行）

- 使用 `run_command` 并设 `BypassSandbox: true`、`WaitMsBeforeAsync: 5000`（多路并发用 `500`）、`NotificationTimeoutSeconds: 300`。
- **禁止拼接 Shell 语法**（不用 `&&`、`;`、`|`、`$VAR`、`$(...)`），保证命令前缀可被「始终允许」匹配。
- **长 Prompt 写文件传参**：先在沙盒内用 `write_file` 写 `/tmp/codex-prompt-<slug>.txt`，再传 `--prompt-file /tmp/codex-prompt-<slug>.txt`（执行成功后脚本自动删掉该临时文件）。

## 2. 会话生命周期模板（热复用 / 温归档 / 硬上限 GC）

### A. 一次性任务（默认无痕即毁：检索、独立复核、跑测、联网调研、生图）
```bash
python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/run_codex.py --tier sol-max --sandbox read-only --cwd /path/to/repo --prompt-file /tmp/codex-prompt-review.txt
```
*(需要联网搜索时追加 `--search`，如调研任务常用 `--tier terra-max --sandbox read-only --search --no-git-diff`。)*

### B. 主开发任务（热层保活：1 个需求最多保留 1 个开发会话）
```bash
python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/run_codex.py --tier sol-max --sandbox workspace-write --keep-session --label feature-slug --cwd /path/to/repo --prompt-file /tmp/codex-prompt-impl.txt
```
从输出摘要里记下 `session_id: <UUID>`。

### C. 返修 / 追改（原会话 `--resume` 复用上下文与 Prompt Cache）
```bash
python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/run_codex.py --tier sol-max --sandbox workspace-write --resume <UUID> --keep-session --cwd /path/to/repo --prompt-file /tmp/codex-prompt-fix.txt
```
*(若该会话之前已被归档，`--resume` 会自动先执行 `codex unarchive` 复活它；若确认这是最后一轮修复，去掉 `--keep-session` 即可在跑完后自动销毁，或改加 `--archive-after` 跑完自动归档。)*

### D. 验收收尾（删除或归档，绝不堆积）
- **常规需求（验收完彻底删除）**：
  ```bash
  python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/cleanup_codex_run.py --session-id <UUID>
  ```
- **重要大功能（短期内可能升级，归档隐藏，受 5 个上限 + 14 天 TTL 自动回收保护）**：
  ```bash
  python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/cleanup_codex_run.py --archive-session <UUID> --label feature-slug
  ```
- **查看当前由我管理的保活/归档会话**：
  ```bash
  python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/cleanup_codex_run.py --list-managed
  ```

## 3. 生图、浏览器与 Worktree 模板

- **生成/编辑图片（低档 `terra-max`，内置 `image_gen`）**：
  ```bash
  python3 ~/.gemini/config/plugins/codex-subagent/skills/codex-orchestration/scripts/run_codex.py --tier terra-max --sandbox workspace-write --skip-git-repo-check --no-git-diff --cwd /path/to/target_dir --prompt "Use your built-in image_gen tool to generate <画面、尺寸、透明背景要求>, save/copy the final image to </path/to/target_dir/filename.png>, and report only the saved absolute file path."
  ```
- **操作浏览器 / 桌面交互（中档 `sol-high` 或低档 `terra-max`）**：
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
