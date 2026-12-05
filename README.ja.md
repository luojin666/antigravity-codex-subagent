<p align="center">
  <img src="./assets/banner.png" alt="Antigravity Codex Subagent のプロジェクトバナー" width="960">
</p>

<h1 align="center">Antigravity Codex Subagent</h1>

<p align="center"><strong>OpenAI Codex CLI を Antigravity のサブエージェントに。</strong> Antigravity が作業を組み立て、Codex がログ出力を抑えて実行し、Git の差分で変更を確認します。</p>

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
  <a href="#クイックインストール">クイックインストール</a> · <a href="#アーキテクチャとワークフロー">ワークフロー</a> · <a href="#モデルの振り分けと-astra-の承認">モデルの振り分け</a>
</p>

## Antigravity / Gemini の利用枠を節約

実装、リポジトリの検索、テスト、独立レビューをローカルの Codex CLI に任せます。Antigravity の利用枠は、依頼の意図をくみ取り、設計を判断し、成果を確認するために使えます。

**Anti-Hedging（曖昧さを残さないタスク設計）**の要点は、依頼を渡す前に仕様を固めることです。Antigravity が作業ディレクトリ、変更範囲、完了条件を決め、Codex が実行します。最後に Antigravity が実行結果と Git の差分サマリーを仕様と照らし合わせます。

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
| 親エージェントのコンテキスト | 実行中のログと最終応答が流れる | ログを一時ファイルに書き出し、実行サマリーと最終応答を返す。プロジェクトの計測では**コンテキストのノイズを 95% 以上削減**。 |
| Git による確認 | 作業ツリーの変更を別途確認する | 書き込みを伴う実行では、ステージ済みと未ステージの `git diff --stat` と、新規の未追跡ファイルの一覧が付く。 |
| 並列実行 | 個別に起動し、結果を手動で集める | 独立したタスクを並列で実行できる。プロジェクトの計測では **4 並列で 3.3 倍の高速化**。 |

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

### Anti-Hedging とは何ですか？

Codex に作業を任せる前に、作業ディレクトリ、変更範囲、完了条件を明確にすることです。作業後は、成果物、検証結果、作業を続けられなかった箇所があればその理由を返します。[オーケストレーションガイド](./skills/codex-orchestration/SKILL.md)

### Codex Desktop で自分が開始したセッションも自動 GC の対象ですか？

自動 GC の対象は、プラグインの台帳に登録されたセッション UUID だけです。単発のレビューには既定で一時セッションを使い、再開する予定の開発には `--keep-session` を使います。

### Astra の実行が終了コード 2 で止まるのはなぜですか？

`astra-max` と `astra-ultra` にはユーザーの明示的な承認が必要です。そのターンで承認を得てから `--confirm-astra` を指定して実行します。
