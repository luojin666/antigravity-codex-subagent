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
  <a href="#クイックインストール">クイックインストール</a> · <a href="#アーキテクチャとワークフロー">ワークフロー</a> · <a href="#モデルの振り分けと-astra-の承認">モデルの振り分け</a> · <a href="#モデル階層と自動-gc-のカスタマイズ">モデル階層のカスタマイズ</a>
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
    Dispatch -.-> Sessions["セッション台帳<br/>保持 · アーカイブ · 自動 GC"]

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

## モデルの振り分けと Astra の承認

| レベル | `--tier` | モデルと推論の強度 | 主な用途 |
| --- | --- | --- | --- |
| 高（既定） | `sol-max` | `gpt-6.2-sol` · `max` | 複数ファイルにまたがる機能開発、複雑なリファクタリング、詳細なレビュー |
| 中 | `sol-high` | `gpt-6.2-sol` · `high` | 範囲が明確なモジュールの変更、テスト、検証 |
| 低 | `terra-max` | `gpt-6.1-terra` · `max` | 小規模な修正、情報収集、画像作成、簡単なブラウザー操作 |
| 承認が必要 | `astra-*` | `gpt-6.2-astra` · `max` / `ultra` | `astra-max` と `astra-ultra` はどちらも `--confirm-astra` が必須 |

そのターンでユーザーから明示的な承認を得てから `--confirm-astra` を指定します。ラッパーは Codex の起動前にフラグを確認し、未指定の場合は終了コード `2` を返します。

## モデル階層と自動 GC のカスタマイズ

[`skills/codex-orchestration/scripts/run_codex.py`](./skills/codex-orchestration/scripts/run_codex.py) の `TIERS` 辞書を編集します。キーは `--tier` に指定する値で、各タプルはモデル ID と推論の強度を指定します。利用中の Codex CLI が対応する範囲で、どちらの値も変更できます。モデル ID の例は `o3`、`gpt-5.4-codex`、`gpt-6.2-sol` です。

```python
TIERS = {
    "sol-max": ("gpt-6.2-sol", "max"),
    "sol-high": ("gpt-6.2-sol", "high"),
    "terra-max": ("gpt-6.1-terra", "max"),
    "astra-max": ("gpt-6.2-astra", "max"),
    "astra-ultra": ("gpt-6.2-astra", "ultra"),
}
```

[`rules/AGENTS.md`](./rules/AGENTS.md) の振り分け表も更新し、Antigravity が各階層を選ぶ条件を指定します。コマンド例は [`skills/codex-orchestration/SKILL.md`](./skills/codex-orchestration/SKILL.md) にあります。

自動 GC を調整するには、[`skills/codex-orchestration/scripts/cleanup_codex_run.py`](./skills/codex-orchestration/scripts/cleanup_codex_run.py) の `DEFAULT_MAX_KEPT = 5`（管理対象セッション数の上限）と `DEFAULT_MAX_AGE_DAYS = 14`（未使用のまま保持する最長日数）を変更します。

## ホット・ウォーム・コールドのセッション管理と自動 GC

| 段階 | 使う場面 | セッションの扱い |
| --- | --- | --- |
| **ホット** | 開発中、またはレビュー後の修正中 | 1 タスクにつき 1 つの開発セッションを `--keep-session` で保持します。修正時は `--resume <UUID> --keep-session` で再開し、コンテキストとプロンプトキャッシュを再利用します。 |
| **ウォーム** | レビュー済みで、近いうちに追加修正がありそうなとき | `cleanup_codex_run.py --archive-session <UUID>` でアーカイブします。次に `--resume <UUID>` を使うと、自動でアーカイブが解除されます。 |
| **コールド** | 数週間後や数か月後に作業を再開するとき | プロジェクトのドキュメントに引き継ぎ事項を記録します。次回はそのメモと最新のコードを読んで新しいセッションを始めます。 |

単発の調査やレビューには、既定で一時セッションを使います。保持中とアーカイブ済みのセッションは、プラグイン専用の台帳 `.state/managed_sessions.json` で管理されます。Codex の実行後に自動 GC が走り、管理対象は**合計 5 件まで**保持され、**14 日間使われていないセッション**は削除されます。対象は台帳に登録された UUID に限られます。

## クイックインストール

**30 秒でセットアップ。** Antigravity、Git、Python 3.9 以上、認証済みの Codex CLI を用意してください。

```bash
git clone https://github.com/luojin666/antigravity-codex-subagent.git ~/.gemini/config/plugins/codex-subagent
```

使用する CLI を指定するには、`CODEX_BIN` に実行ファイルのパスまたはコマンド名を設定します。未設定の場合、macOS では ChatGPT Desktop、Codex Desktop に同梱の CLI を順番に確認し、最後に `PATH` 上の `codex` を探します。

Antigravity には自然な言葉で依頼できます。

- 「一覧のページ切り替えでリクエストが重複する問題を Codex に修正させて、関連テストと Git の差分サマリーを見せて。」
- 「読み取り専用の Codex を 2 つ並列で動かして、入力の境界条件とテストのカバレッジを別々に確認して。」
- 「前回の開発セッションを再開してレビューの指摘を直し、検証が通ったらアーカイブして。」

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

自動 GC の対象は、プラグインの台帳に登録されたセッション UUID だけです。単発のレビューには既定で一時セッションを使い、再開する予定の開発には `--keep-session` を使います。

### Astra の実行が終了コード 2 で止まるのはなぜですか？

`astra-max` と `astra-ultra` にはユーザーの明示的な承認が必要です。そのターンで承認を得てから `--confirm-astra` を指定して実行します。
