<p align="center">
  <img src="./assets/banner.png" alt="Antigravity Codex Subagent のプロジェクトバナー" width="960">
</p>

<h1 align="center">Antigravity Codex Subagent</h1>

<p align="center"><strong>Antigravity からローカルの OpenAI Codex CLI を実行できます。</strong> Antigravity が作業内容を定め、結果を検証します。</p>

<p align="center">
  <img src="https://img.shields.io/badge/Antigravity-Plugin-7357D8?style=flat-square" alt="Antigravity プラグイン">
  <img src="https://img.shields.io/badge/Codex-CLI-242B3D?style=flat-square" alt="Codex CLI">
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776AB?style=flat-square" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/Zero%20Dependencies-0F766E?style=flat-square" alt="追加の依存パッケージなし">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-238636?style=flat-square" alt="MIT ライセンス"></a>
</p>

<p align="center">
  <a href="./README.md">English</a> · <a href="./README.zh-CN.md">简体中文</a> · <strong>日本語</strong> · <a href="./README.ko.md">한국어</a>
</p>

<p align="center">
  <a href="#クイックインストール">クイックインストール</a> · <a href="#アーキテクチャとワークフロー">ワークフロー</a> · <a href="#モデル階層の振り分け">モデルの振り分け</a> · <a href="#モデル階層と自動-gc-のカスタマイズ">モデル階層のカスタマイズ</a>
</p>

## 役割分担と並列実行

Antigravity はユーザーの意図を把握し、依頼を明確なタスクに分け、実行結果と Git の差分を完了条件に照らして確認します。コードの実装、調査、画像生成、ブラウザー操作の自動化は、ローカルの OpenAI Codex CLI に任せます。独立したタスクは複数の CLI プロセスで並列実行でき、ラッパーがログを一時ファイルに保存し、管理対象のセッションを自動で整理します。

Antigravity は大まかな依頼を、作業ディレクトリ、変更範囲、完了条件が明確な仕様に落とし込みます。Codex はそのまま作業に着手でき、範囲や期待する結果についての確認のやり取りや、余分な但し書きを減らせます。

## アーキテクチャとワークフロー

![Antigravity で依頼を整理し、Codex で実行して Git の差分で確認する流れ](./assets/workflow.png)

```mermaid
flowchart LR
    Request["ユーザーの依頼"] --> Plan["Antigravity<br/>意図の把握 · 仕様の明確化"]
    Plan --> Dispatch["run_codex.py<br/>モデル選択 · ログを抑えて実行"]
    Dispatch --> Execute["Codex CLI<br/>作業の実行 · 並列レビュー"]
    Execute --> Evidence["実行結果 · Git の差分"]
    Evidence --> Verify["Antigravity<br/>仕様との照合"]
    Verify -. 修正時はセッションを再開 .-> Dispatch
    Dispatch -.-> Sessions["ホットセッションプール<br/>再利用 · 自動 GC"]

    classDef agent fill:#F0EBFF,stroke:#7954C5,color:#331E60
    classDef runner fill:#E6F0FF,stroke:#4275BD,color:#1A3E6E
    classDef result fill:#E4F6EF,stroke:#36876F,color:#164F3D
    class Plan,Verify agent
    class Dispatch,Execute runner
    class Evidence,Sessions result
```

## Quiet Wrapper と CLI 直接実行の比較

| 機能 | `codex exec` の直接実行 | Quiet Wrapper |
| --- | --- | --- |
| 実行時の出力 | 実行中のログと最終応答を出力する | ログを一時ファイルに保存し、簡潔な実行サマリーと最終応答を返す。 |
| Git による確認 | 作業ツリーの変更を別途確認する | 書き込みを伴う実行では、ステージ済みと未ステージの `git diff --stat` と、新規の未追跡ファイルの一覧が付く。 |
| 並列実行 | 個別に起動し、結果を手動で集める | Antigravity が独立したタスクを並列で実行し、それぞれの実行サマリーを集められる。 |

失敗時はログ全体を保存し、原因を調べられるよう末尾 40 行を返します。

## マルチエージェントのオーケストレーション

- **単独実行**は、範囲が明確な修正や調査に向いています。
- **並列実行**は、異なる観点からの独立レビューに向いています。調査やレビューには `--sandbox read-only`、同じリポジトリで同時に変更する場合は `--worktree` を使います。
- **段階的な実行**は、複雑な変更に向いています。実装後にテストと独立レビューを並列で進め、指摘があれば元の開発セッションを再開して修正します。

## モデル階層の振り分け

| 階層 | モデル | 推論強度 | AA 知能 (v5.1) | 概算コスト | 平均所要時間 | 主な用途 |
| --- | --- | --- | ---: | ---: | ---: | --- |
| `astra-max` | `gpt-6.3-astra` | `max` | 61 | ~$8.06 | 15.7m | 極難タスク（**ユーザー確認が必要**：`--confirm-astra-max`） |
| `astra-high` | `gpt-6.3-astra` | `high` | 58 | ~$2.39 | 4.9m | 複雑な開発、高度な推論、深い分析 |
| `astra-medium` | `gpt-6.3-astra` | `medium` | 54 | ~$1.20 | 2.8m | 高速・高性能なコーディングや設計 |
| `sol-high` | `gpt-6.2-sol` | `high` | 51 | ~$0.65 | 5.8m | バランス重視の**既定**階層 |
| `sol-low` | `gpt-6.2-sol` | `low` | 36 | ~$0.22 | 2.1m | 単純作業、一括処理、定型作業 |
| `terra-low` | `gpt-6.1-terra` | `low` | 25 | ~$0.08 | 1.6m | 最小限の抽出、変換、確認 |

`astra-max` を除く 5 階層は手動確認なしで自動振り分けされます。`astra-max` はコストと所要時間が大きいため（~$8.06 / 15.7m）、`run_codex.py` は既定で実行をブロックし、ユーザー確認のうえ `--confirm-astra-max`（互換フラグ `--confirm-astra` も可）を指定した場合のみ許可します。オプションおよび旧エイリアス（`astra-xhigh`、`astra-ultra`、`sol-max`、`sol-xhigh`、`sol-medium`、`terra-max`）も引き続き利用できます。

## モデル階層と自動 GC のカスタマイズ

[`skills/codex-orchestration/scripts/run_codex.py`](./skills/codex-orchestration/scripts/run_codex.py) の `TIERS` 辞書を編集します。キーは `--tier` に指定する値で、各タプルはモデル ID と推論の強度を指定します。利用中の Codex CLI が対応する範囲で、どちらの値も変更できます。モデル ID の例は `o3`、`gpt-5.4-codex`、`gpt-6.2-sol` です。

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

[`rules/AGENTS.md`](./rules/AGENTS.md) の振り分け表も更新し、Antigravity が各階層を選ぶ条件を指定します。コマンド例は [`skills/codex-orchestration/SKILL.md`](./skills/codex-orchestration/SKILL.md) にあります。

ホットセッションプールの既定値は [`skills/codex-orchestration/scripts/cleanup_codex_run.py`](./skills/codex-orchestration/scripts/cleanup_codex_run.py) で変更できます。

```python
DEFAULT_HOT_TTL_MIN = 45
DEFAULT_MAX_CONTEXT_TOKENS = 120_000
DEFAULT_MAX_TURNS = 5
```

## ホットセッションプールと自動 GC

同じ Antigravity の会話で、同じリポジトリ、プロジェクト、サーバーを対象に、実装やデバッグ、実験、コードの調査を繰り返す場合は、初回に `--keep-session --label <target>` を指定します。続きは `--resume <UUID> --keep-session` でコンテキストを引き継ぎ、利用可能なプロンプトキャッシュを再利用します。独立したコードレビュー、並列調査、単発の画像生成、簡単な検索には一時セッションを使います。

リポジトリで作業を始める前に `cleanup_codex_run.py --suggest --cwd <dir>` を実行すると、再利用できるセッションが表示されます。指定した作業ディレクトリに一致するものが先に表示されます。

自動 GC は Codex の実行後と候補の表示前に動きます。**45 分を超えて未使用**、**入力コンテキストが 120K トークンを超過**、**5 ターン目を完了**、または親の Antigravity 会話のディレクトリが削除された場合、管理対象セッションは完全に削除されます。プールの上限は **20 件**で、超過分は最終使用時刻が古い順に削除されます。親の会話 ID は `ANTIGRAVITY_CONVERSATION_ID` から読み取るか、`--conv-id <ID>` で指定します。

## Codex Live サイドカーパネル

Codex Live（[`sidecars/codex_monitor/`](./sidecars/codex_monitor/)）は、v2.4.0 で追加された Antigravity Aux Pane の読み取り専用 Web UI です。実行中の `run_codex.py` プロセスを自動検出し、対応する `/tmp/codex-raw-<pid>-*.log` を 1.5 秒間隔で更新してリアルタイムに表示します。Follow による自動スクロール、キーワードフィルター、Copy ボタン、ホットセッションプール（Hot Pool）の 45 分カウントダウンを備えています。ログはモデルのコンテキストに追加されないため、利用者は追加のモデルトークンを消費せずに実行状況を確認できます。

## クイックインストール

**30 秒でセットアップ。** Antigravity、Git、Python 3.9 以上、認証済みの Codex CLI を用意してください。

```bash
git clone https://github.com/luojin666/antigravity-codex-subagent.git ~/.gemini/config/plugins/codex-subagent
```

使用する CLI を指定するには、`CODEX_BIN` に実行ファイルのパスまたはコマンド名を設定します。未設定の場合、macOS では ChatGPT Desktop、Codex Desktop に同梱の CLI を順番に確認し、最後に `PATH` 上の `codex` を探します。

Antigravity には自然な言葉で依頼できます。

- 「一覧のページ切り替えでリクエストが重複する問題を Codex に修正させて、関連テストと Git の差分サマリーを見せて。」
- 「読み取り専用の Codex を 2 つ並列で動かして、入力の境界条件とテストのカバレッジを別々に確認して。」
- 「このリポジトリのホットセッションを再開して、レビューの指摘を直し、関連テストをもう一度実行して。」

## ディレクトリ構成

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

## よくある質問

### Quiet Wrapper を使うメリットは何ですか？

Antigravity は、実行サマリー、最終応答、Git の変更情報を受け取ります。実行ログは一時ファイルに保存され、成功時は既定で削除されます。成功時もログを残すには `--keep-log` を指定します。

### Codex がすぐに着手できる依頼はどう書きますか？

Codex に作業を渡す前に、作業ディレクトリ、変更範囲、完了条件を明示します。作業後は、成果物と検証結果に加え、作業を妨げた問題があればその内容を返します。[オーケストレーションガイド](./skills/codex-orchestration/SKILL.md)

### Codex Desktop で自分が開始したセッションも自動 GC の対象ですか？

自動 GC の対象は、プラグインの台帳 `.state/managed_sessions.json` に登録されたセッション UUID だけです。
