# Kumichou Orchestrator

中央オーケストレータ（親分→若頭→若衆）を、各リポジトリから起動できるようにするための仕組み。


## 必要なパッケージ

- `tmux`
- `claude` CLI / `codex` CLI / `gemini` CLI / `copilot` CLI のうち、`.yamibaito/config.yaml` の `agents:` で指定した CLI
- `agents:` 未指定時（デフォルト）は `claude` + `codex` CLI が必要（`config.yaml` で切替可能）
- `python3`
- `python3 -m pip install pyyaml`（推奨。`yb plan-review` の静的バリデーションで使用。未インストール時は一部チェックがスキップされる）
- `git`
- `git-gtr`（[git-worktree-runner](https://github.com/coderabbitai/git-worktree-runner)）— worktree 連動に必要


## 環境ごとに修正が必要な箇所

### 1) オーケストレータのパス

このREADMEの例は `<path-to-orchestrator>` を使っています。環境に合わせてパスを置き換えてください。

例:
- `/Users/<you>/path/to/dark-part-time-job/bin/yb`

### 2) `yb` をパス or エイリアス登録（推奨）

毎回フルパスで呼ぶのが面倒なら、`~/.zshrc` などに追加してください。

```bash
# どちらか片方でOK
export PATH="/Users/<you>/path/to/dark-part-time-job/bin:$PATH"
alias yb="/Users/<you>/path/to/dark-part-time-job/bin/yb"
```

### 3) リポジトリが別パスにある場合

`yb` コマンドは `--repo <path>` で対象リポジトリを指定できます。
複数セッションを立てたい場合は `--session <id>` を指定します（任意）。

例:
```
yb init --repo /path/to/your/repo
yb start --repo /path/to/your/repo
yb start --repo /path/to/your/repo --session feature-x
```


## 使い方（各リポジトリ側）

1) 初期化
```
<path-to-orchestrator>/bin/yb init
```

2) 起動（tmuxセッション作成）
```
<path-to-orchestrator>/bin/yb start
```

3) 参加
```
tmux attach -t yamibaito_<repo>
```


## リポジトリに作られるもの

### 共通ファイル

- `dashboard.md`
- `.yamibaito/config.yaml`
- `.yamibaito/queue/`
  - `director_to_planner.yaml`
  - `tasks/worker_XXX.yaml`
  - `reports/worker_XXX_report.yaml`
  - `reports/_index.json`
- `.yamibaito/queue_<id>/`（`yb start --session <id>` 時に作成）
- `.yamibaito/prompts/`（`oyabun.md`、`waka.md`、`wakashu.md`、`plan.md`）
- `.yamibaito/skills/`
- `.yamibaito/plan/`（計画書の保存先。テンプレート `PRD.md`、`SPEC.md`、`tasks.yaml` を初期配置）
- `.gitignore`（`.yamibaito/` と `dashboard.md` を自動追記）

### v1 / v2 モード別ファイル

- `.yamibaito/runtime/` — orchestrator 実行時データ（mode: hybrid または v2 時に生成）
  - `orchestrator-state.json` — タスク状態・処理済みシグナル・タイムスタンプ
  - `orchestrator-events.jsonl` — 全イベントログ
- `.yamibaito/prompts/v2/` — v2 用プロンプト
  - `planner.md` — v2 プランナー用プロンプト

## サブコマンド一覧

| コマンド | 概要 |
| --- | --- |
| `yb init` | 初期ファイル生成 |
| `yb start` | tmuxセッション生成 + 親分/若頭起動 |
| `yb restart` | 既存セッションを破棄して再起動 |
| `yb stop` | セッション終了 + worktree削除 |
| `yb worktree list` | セッションとworktreeの対応一覧を表示 |
| `yb dispatch` | 若衆へ割当済みタスクを起動（手動用、v2 ロール別 dispatch 対応） |
| `yb dispatch --role <role> --task-id <id>` | v2: ロール別ディスパッチ（reviewer / quality-gate） |
| `yb dispatch --planner --cmd-id <id>` | v2: プランナーモードディスパッチ |
| `yb collect` | `dashboard.md` を再生成 |
| `yb plan` | 計画作成セッション（PRD+SPEC+tasks.yaml 3点セット）を新規起動 |
| `yb plan-review` | 静的バリデーション + LLM レビュー |
| `yb run-worker` | 若衆（ワーカー）のタスクを実行（内部用） |


## 設定

`.yamibaito/config.yaml` で主に以下を設定する。

- `workers.count`: 若衆（worker）人数の新キー（優先）
- `workers.codex_count`: 旧キー（`workers.count` 未指定時のフォールバック）
- `agents`: ロールごとのCLI設定。`oyabun` / `waka` / `worker` / `plan` / `plan_review` の各 `cli` に `claude` / `gemini` / `codex` / `copilot` / `custom` を指定可能
- `orchestrator`: オーケストレーターモードとポーリング間隔を設定


### Orchestrator モード

`config.yaml` の `orchestrator` セクションでオーケストレーションモードを選択する。

| モード | 説明 |
|--------|------|
| `legacy` | 従来の oyabun→waka→workers フロー（デフォルト） |
| `hybrid` | legacy レイアウト + orchestrator による自動シグナル監視 |
| `v2` | 専用 3 カラムペインレイアウト + 完全自動オーケストレーション |

設定例:
```yaml
orchestrator:
  mode: v2            # legacy | hybrid | v2
  poll_interval_sec: 5  # シグナルポーリング間隔（秒）
```

---

## v1 モード（Legacy / Hybrid）

### 概要

以下の構成例は legacy / hybrid モード用です。
oyabun → waka → workers の指示ベースフロー。
waka がタスク分割・ディスパッチ・レポート収集を担当する。
orchestrator.mode 未設定または legacy がデフォルト。

### ペインレイアウト

2. 左右 50:50 の2カラムレイアウトでペインを配置（左カラム内は oyabun 60% / waka 40% で縦分割、右カラムはワーカーを等分割）
2.5. `--session` 指定時（かつ `--no-worktree` 未指定）、`git gtr new` で worktree を作成し、各ペインの作業ディレクトリを worktree に切り替え

```text
┌───────────────────┬────────────────┐
│                   │  worker_001    │
│  oyabun (60%)     ├────────────────┤
│                   │  worker_002    │
├───────────────────┤────────────────┤
│                   │  worker_003    │
│  waka   (40%)     │  ...           │
└───────────────────┴────────────────┘
```

### ロール一覧

#### legacy / hybrid モードのロール

| ロール | 説明 | モード |
|--------|------|--------|
| oyabun | 親分 | interactive |
| waka | 若頭 | interactive |
| worker | 若衆（stdin でタスクを受け取る） | batch_stdin |
| review | レビュー（未設定時は worker と同一設定にフォールバック） | batch_stdin |
| plan | 計画作成 | interactive |
| plan_review | 計画レビュー | batch_stdin |

### 設定例

設定例:

```yaml
workers:
  count: 3
agents:
  oyabun:
    cli: claude
  waka:
    cli: claude
  worker:
    cli: codex
    sandbox: workspace-write
  plan:
    cli: claude
  plan_review:
    cli: codex
```

### おすすめ構成

### 構成1: 最高品質（Claude Opus + Codex クロスレビュー）

```yaml
agents:
  oyabun:
    cli: claude
    model: opus
  waka:
    cli: claude
    model: sonnet
  worker:
    cli: claude
    model: opus
  review:
    cli: codex
    model: gpt-5.3-codex
  plan:
    cli: claude
    model: opus
  plan_review:
    cli: codex
    model: gpt-5.3-codex
```

特徴: 全実装を Opus が担当し、Codex がクロスレビュー。最高品質だがコスト高。
worker に claude を指定しても batch_command に -p が自動付与されるため問題なし。

### 構成2: バランス型（Claude + Codex 分業）

```yaml
agents:
  oyabun:
    cli: claude
    model: opus
  waka:
    cli: claude
    model: sonnet
  worker:
    cli: codex
    model: gpt-5.3-codex
  review:
    cli: claude
    model: sonnet
  plan:
    cli: claude
    model: opus
  plan_review:
    cli: codex
    model: gpt-5.2-codex
```

特徴: 実装は Codex、レビューは Claude でクロスレビュー。コストと品質のバランスが良い。

### 構成3: コスト効率型（Claude Sonnet 統一）

```yaml
agents:
  oyabun:
    cli: claude
    model: sonnet
  waka:
    cli: claude
    model: sonnet
  worker:
    cli: codex
  plan:
    cli: claude
    model: sonnet
  plan_review:
    cli: codex
```

特徴: Sonnet ベースで低コスト。worker/plan_review は codex のデフォルトモデルを使用。
review 未設定のため worker と同じ codex がフォールバックで適用される。

### 構成4: Copilot 統一型（マルチモデルゲートウェイ）

```yaml
agents:
  oyabun:
    cli: copilot
    model: claude-sonnet-4
  waka:
    cli: copilot
    model: claude-sonnet-4
  worker:
    cli: copilot
    model: gpt-4o
  review:
    cli: copilot
    model: claude-sonnet-4
  plan:
    cli: copilot
    model: claude-sonnet-4
  plan_review:
    cli: copilot
    model: gpt-4o
```

特徴: Copilot CLI 経由で複数モデルを使い分け。1つの CLI で完結。
ただし Copilot の interactive モード対応は要検証。


---

## v2 モード（Orchestrator）

### 概要

`orchestrator.mode: v2` では、オーケストレーターが各ペインの JSON 完了シグナルを監視し、
自動的に次フェーズへの遷移・ディスパッチを行う。

### 有効化

config.yaml:
```yaml
orchestrator:
  mode: v2
  poll_interval_sec: 5
```

### ペインレイアウト

`orchestrator.mode: v2` 時のレイアウト:

```text
Window 0 (main):
┌────────────┬────────────┬──────────────┐
│            │ impl_001   │ architect    │
│ oyabun     ├────────────┤──────────────┤
│ (60%)      │ impl_002   │ reviewer     │
├────────────┤────────────┤──────────────┤
│ planner    │ impl_003   │ quality-gate │
│ (40%)      │            │              │
└────────────┴────────────┴──────────────┘

Window 1 (orchestrator):
┌──────────────────────────────────────────┐
│ orchestrator（自動起動・シグナル監視）     │
└──────────────────────────────────────────┘
```

- 左カラム: oyabun (60%) + planner (40%)
- 中央カラム: implementer x3（等分割、最大3）
- 右カラム: architect + reviewer + quality-gate（等分割）
- orchestrator は別ウィンドウ (window 1) で yb_orchestrator.py が自動起動
- 左カラムは oyabun / planner の固定2ペイン構成

### 自動フロー

フロー概要:
```text
Planner → Implementer → Reviewer → Quality Gate → Done
              ↑              │            │
              └──── rework ──┘            │
              ↑                           │
              └──────── rework ───────────┘
```

1. **Planner** (pane 0.1): `director_to_planner.yaml` の command を読み `plan/tasks.yaml` を生成
2. **Dispatch**: orchestrator が `tasks.yaml` を implementer タスク YAML に展開し implementer ペインへ送信
3. **Implementer** (pane 0.2-0.4): タスクを実行し、完了シグナルを出力
4. **Reviewer** (pane 0.6): orchestrator が自動 dispatch → コードレビュー → approve/rework
5. **Quality Gate** (pane 0.7): reviewer approve 後に自動 dispatch → 最終判定
6. rework 判定時は implementer に差し戻し（`loop_count++`）


### 完了シグナルフォーマット

完了シグナルフォーマット:

Implementer:
```json
{"mission":"completed","ts_ms":...,"task_id":"...","role":"implementer","status":"done","worker_id":"implementer_001"}
```

Reviewer:
```json
{"mission":"completed","ts_ms":...,"task_id":"...","role":"reviewer","status":"done","findings":[],"recommendation":"approve"}
```

Quality Gate:
```json
{"mission":"completed","ts_ms":...,"task_id":"...","role":"quality-gate","result":"approve","reason":"gate passed"}
```

### ロール一覧

#### v2 モードのロール

v2 では planner が起動し、
reviewer / quality_gate は orchestrator が自動 dispatch する。
config.yaml の agents セクションで設定可能なロール:

| ロール | 説明 | モード |
|--------|------|--------|
| oyabun | 親分 | interactive |
| planner | プランナー | interactive |
| implementer | 実装者 | batch_stdin |
| reviewer | レビュアー（orchestrator が自動 dispatch） | batch_stdin |
| quality_gate | 品質ゲート（reviewer approve 後に自動 dispatch） | batch_stdin |
| plan | 計画作成 | interactive |
| plan_review | 計画レビュー | batch_stdin |

注意:
- `reviewer` / `quality_gate` は agents で CLI/model を個別指定可能

### Quality Gate 設定

Quality Gate 設定:
```yaml
quality_gate:
  max_rework_loops: 3
  checklist_template_path: ".yamibaito/templates/review-checklist.yaml"
  reviewer_persona: "qa_engineer"
```

### おすすめ構成

### v2 モードの構成例

#### 構成5: v2 フルオート（推奨）

```yaml
orchestrator:
  mode: v2
  poll_interval_sec: 5
agents:
  oyabun:
    cli: claude
    model: opus
  planner:
    cli: claude
    model: sonnet
  implementer:
    cli: codex
    model: gpt-5.3-codex
  reviewer:
    cli: claude
    model: sonnet
  quality_gate:
    cli: claude
    model: opus
  plan:
    cli: claude
    model: opus
  plan_review:
    cli: codex
quality_gate:
  max_rework_loops: 3
  reviewer_persona: "qa_engineer"
```

特徴: orchestrator が自動で Implementer→Reviewer→Quality Gate のフローを回す。
oyabun はフロー全体の監督に専念。planner が計画フェーズを担当。

#### 構成6: v2 コスト効率型

```yaml
orchestrator:
  mode: v2
  poll_interval_sec: 5
agents:
  oyabun:
    cli: claude
    model: sonnet
  planner:
    cli: claude
    model: sonnet
  implementer:
    cli: codex
  reviewer:
    cli: codex
  quality_gate:
    cli: claude
    model: sonnet
quality_gate:
  max_rework_loops: 2
```

特徴: 実装・レビューは Codex、判断系（oyabun/planner/quality_gate）は Sonnet で低コスト。

### v2 固有のファイル

- `.yamibaito/runtime/orchestrator-state.json`
- `.yamibaito/runtime/orchestrator-events.jsonl`
- `.yamibaito/prompts/v2/planner.md`

- `.yamibaito/runtime/` — orchestrator 実行時データ（mode: hybrid または v2 時に生成）
  - `orchestrator-state.json` — タスク状態・処理済みシグナル・タイムスタンプ
  - `orchestrator-events.jsonl` — 全イベントログ
- `.yamibaito/prompts/v2/` — v2 用プロンプト
  - `planner.md` — v2 プランナー用プロンプト

---

## 共通リファレンス

### 既存リポジトリのアップグレード

既に `yb init` 済みのリポジトリで新機能（CLI切替）を使うには:

1. `yb init` を再実行（プロンプトファイルは最新版に更新される。config.yaml は既存を保持）
2. `.yamibaito/config.yaml` に `agents:` セクションを手動追加:
   ```yaml
   agents:
     oyabun:
       cli: claude    # claude | gemini | codex | copilot | custom
     waka:
       cli: claude
     worker:
       cli: codex
       sandbox: workspace-write
     plan:
       cli: claude
     plan_review:
       cli: codex
   ```
3. `workers.codex_count` → `workers.count` への移行は任意（旧キーもフォールバックで動作）

`agents:` セクションを追加しなくても既存動作は維持される（後方互換）。


### v1 から v2 への移行メモ

v1 から v2 へ移行する際の対応関係:

- v2 では waka ペインは存在しない（planner が代替）
- v2 では waka の代わりに planner が起動する
- planner は v1 の waka に相当する役割
- implementer は v1 の worker に相当する役割
- v2 では `worker` キーを指定しても `implementer` として扱われる（後方互換）
- `waka` は v2 で自動的に `planner` に置き換わる
- 構成5では oyabun がフロー全体の監督に専念し、waka 不要（planner が代替）


### yb init の詳細

リポジトリにオーケストレータの基盤ファイルを生成する。**最初に1回だけ実行する。**

```bash
yb init                        # カレントディレクトリを対象
yb init --repo /path/to/repo   # 別リポジトリを対象
```

**実行されること:**

1. `.yamibaito/` 配下にディレクトリ構造を作成
   - `queue/tasks/` / `queue/reports/` — タスク・レポート格納先
   - `prompts/` — 親分・若頭・若衆・計画のプロンプト
   - `skills/` — スキル定義
   - `plan/` — 計画書の保存先
2. テンプレートから設定ファイルをコピー（既存ファイルはスキップ）
   - `config.yaml`、`director_to_planner.yaml`、`dashboard.md`
3. Plan テンプレートをコピー（既存ファイルはスキップ）
   - `plan/PRD.md`、`plan/SPEC.md`、`plan/tasks.yaml`
4. オーケストレータからプロンプトファイルをコピー（常に最新版で上書き）
   - `oyabun.md`、`waka.md`、`wakashu.md`、`plan.md`
5. `config.yaml` の `workers.count`（未設定時は `workers.codex_count`、どちらも未設定時は 3）に応じてワーカーファイルを生成
   - `tasks/worker_001.yaml` 〜 `tasks/worker_XXX.yaml`
   - `reports/worker_001_report.yaml` 〜 `reports/worker_XXX_report.yaml`
   - `reports/_index.json`
6. `.gitignore` に `.yamibaito/` と `dashboard.md` を自動追記（既存エントリはスキップ）

**注意:** 設定ファイル（`config.yaml`、`director_to_planner.yaml`、`dashboard.md` 等）、Plan テンプレート、ワーカーファイルは、既に存在する場合スキップされる。ただし **プロンプトファイル（`oyabun.md`、`waka.md`、`wakashu.md`、`plan.md`）は毎回オーケストレータの最新版で上書きされる。**

---

### yb start の詳細

tmux セッションを作成し、親分・若頭の `agents:` 指定に応じた CLI / LLM インスタンスを起動する。

```bash
yb start                        # カレントディレクトリを対象
yb start --repo /path/to/repo   # 別リポジトリを対象
yb start --repo /path/to/repo --session feature-x   # セッションIDを指定
yb start --repo /path/to/repo --session feature-x --from main     # main ブランチベースの worktree
yb start --repo /path/to/repo --session feature-x --no-worktree   # worktree なし（従来動作）
```

**前提条件:**

- `yb init` が実行済みであること（`.yamibaito/config.yaml` が存在する必要がある）
- 同名の tmux セッションが存在しないこと

**実行されること:**

1. `yamibaito_<リポジトリ名>`（`--session` 指定時は `yamibaito_<リポジトリ名>_<id>`）という tmux セッションを作成
2. 左右 50:50 の2カラムレイアウトでペインを配置（左カラム内は oyabun 60% / waka 40% で縦分割、右カラムはワーカーを等分割）
2.5. `--session` 指定時（かつ `--no-worktree` 未指定）、`git gtr new` で worktree を作成し、各ペインの作業ディレクトリを worktree に切り替え


- legacy / hybrid のレイアウト図は「v1 モード（Legacy / Hybrid）」の「ペインレイアウト」を参照
- v2 のレイアウト図は「v2 モード（Orchestrator）」の「ペインレイアウト」を参照

3. 各ペインに背景色・タイトルを設定
   - 親分ペイン: 暗い赤系 (`#2f1b1b`)
   - 若頭ペイン: 暗い緑系 (`#1b2f2a`)
   - 若衆ペイン: 各若衆に和名（銀次、龍、影、蓮 など）を割り当て
4. `.yamibaito/panes.json`（`--session` 指定時は `panes_<id>.json`）にペインマッピングを保存
5. 全ペインの環境を初期化（`PATH` にオーケストレータの `bin` を追加、リポジトリルートへ `cd`、画面クリア）
6. 親分 → 若頭の順に `config.yaml` の `agents:` で指定された CLI を起動し、それぞれのプロンプトファイルを読み込ませる
7. tmux 外から実行した場合、自動的にセッションにアタッチ

**新オプション:**

| オプション | 説明 |
| --- | --- |
| `--from <ref>` | worktree の base ブランチを明示指定 |
| `--no-worktree` | worktree を作成せず従来動作 |

**worktree 連動の概要:**

- `--session <id>` ごとに独立した worktree を持てるため、並行作業時の衝突を減らせる
- `yb restart` / `yb stop` から同じ `session id` を指定して、セッションと worktree を一体で操作できる

**起動後の参加方法:**

```bash
tmux attach -t yamibaito_<repo>
tmux attach -t yamibaito_<repo>_feature-x
```

### yb plan の詳細

計画作成セッションを新規起動し、`.yamibaito/plan/<name>/` に PRD+SPEC+tasks.yaml の3点セットを生成する。
`.yamibaito` が無い場合は自動で初期化される。

```bash
yb plan
yb plan --repo /path/to/repo
yb plan --repo /path/to/repo --title auth-session
```

**実行されること:**

1. `.yamibaito/plan/<name>/` を作成
2. テンプレートから以下のファイルをコピー
   - `PRD.md` — プロダクト要件（目的/背景、スコープ、FR、NFR、AC、Open Questions）
   - `SPEC.md` — 実装設計（アーキテクチャ、インターフェース、タスク分解、テスト計画、ロールアウト/互換性、リスク）
   - `tasks.yaml` — 機械可読なタスク定義（owner, depends_on, requirement_ids, deliverables, definition_of_done）
   - `review_prompt.md` — LLM レビュー用プロンプト
3. 新規 tmux セッションを作成（上: plan ペイン 80%、下: codex ペイン 20%）
4. plan ペインで Claude Code を起動し、`plan.md` プロンプトを読み込ませる
5. `.yamibaito/plan/<name>/panes.json` にペインマッピングを保存

**運用ルール:**

- Claude Code 内で `plan-review` を入力したら、plan ペインの Claude が `yb plan-review` を実行する（静的バリデーション → LLM レビュー）
- 不明点や曖昧な点は推測せず、必ず質問する
- 計画の完了条件: PRD.md + SPEC.md + tasks.yaml の3点が全て埋まり、`plan-review` で Pass していること

**命名規則:**

- `YYYY-MM-DD--<short-title>`
- `<short-title>` は 2〜4語の英単語・小文字・`-` 区切り
- 同名ディレクトリが既に存在する場合は `-1`、`-2` ... のサフィックスが付与される

---

### yb plan-review の詳細

計画書の静的バリデーションと LLM レビューを実行する。

```bash
yb plan-review --repo /path/to/repo --plan-dir /path/to/plan
```

通常は `yb plan` セッション内から `plan-review` で呼び出す。環境変数 `YB_PLAN_REPO` / `YB_PLAN_DIR` が設定されていれば `--repo` / `--plan-dir` は省略可能。

**実行されること:**

1. **静的バリデーション**（`yb_plan_validate.py`）を実行
   - PRD.md: 必須セクション（目的/背景、スコープ、FR、NFR、AC、Open Questions）の存在と本文確認
   - PRD.md: スコープ配下の `In scope` / `Out of scope` サブセクション確認
   - SPEC.md: 必須セクション（アーキテクチャ、インターフェース、タスク分解、テスト、ロールアウト、リスク）の存在と本文確認
   - tasks.yaml: YAML パース、ルート必須キー（`version`、`epic`、`objective`、`requirements`、`tasks`）の存在確認
   - tasks.yaml: requirement 必須フィールド（`id`、`title`、`acceptance`）と task 必須フィールド（`id`、`owner`、`depends_on`、`requirement_ids`、`deliverables`、`definition_of_done`）の確認
   - tasks.yaml: 依存関係の DAG 検証（循環検出、重複ID検出）
   - tasks.yaml: 未知の依存先（`depends_on` の未定義 ID）を WARN として検出
2. 静的バリデーションが FAIL の場合、`plan_review_report.md` にエラーを書き出して終了（LLM レビューはスキップ）
3. 静的バリデーションが PASS の場合、`review_prompt.md` をもとに `review_prompt_runtime.md` を生成し、レビュー対象ファイルの絶対パスを付加して plan-review 用ペインで LLM レビューを実行
4. 結果を `plan_review_report.md` に追記（`review_prompt.md` 本体は変更しない）

---

### yb restart の詳細

既存の tmux セッションを破棄し、`yb start` と同じ手順でゼロから再構築する。

```bash
yb restart                        # カレントディレクトリを対象
yb restart --repo /path/to/repo   # 別リポジトリを対象
yb restart --repo /path/to/repo --session feature-x
yb restart --repo /path/to/repo --session feature-x --delete-worktree  # worktree も削除して再作成
yb restart --repo /path/to/repo --session feature-x --from develop     # --from を yb start に転送
```

**実行されること:**

1. `yamibaito_<リポジトリ名>`（`--session` 指定時は `yamibaito_<リポジトリ名>_<id>`）セッションが存在すれば `tmux kill-session` で終了
2. `yb start` を呼び出して新しいセッションを構築

**新オプション:**

| オプション | 説明 |
| --- | --- |
| `--delete-worktree` | 既存 worktree を削除して再作成 |
| `--from <ref>` | yb start に転送。worktree 再作成時の base 指定 |

**注意:** セッション内の全プロセス（`agents:` 指定の CLI / LLM インスタンス含む）が強制終了される。キュー（`.yamibaito/queue/` または `.yamibaito/queue_<id>/`）やレポート等のファイルは保持される。

---

### yb stop の詳細

セッションを完全終了し、worktree を削除する。

```bash
yb stop --session feature-x                        # tmux kill + worktree 削除
yb stop --session feature-x --keep-worktree        # tmux kill のみ。worktree は残す
yb stop --session feature-x --delete-branch        # worktree 削除時にブランチも削除
```

**実行されること:**

1. tmux セッションを kill-session で終了
2. `--keep-worktree` 未指定時、`git gtr rm` で worktree を削除
3. `--delete-branch` 指定時、worktree のブランチも削除

**`yb restart` との違い:**

- `yb restart`: セッションを壊して再起動する（worktree はデフォルトで保持）
- `yb stop`: セッションを完全に終了する（worktree はデフォルトで削除）

---

### yb worktree list

セッションと worktree の対応一覧を表示する。

```bash
yb worktree list
yb worktree list --repo /path/to/repo
```

**出力例:**
```
SESSION                        BRANCH                         WORKTREE PATH                                      STATUS
------------------------------------------------------------------------------------------------------------------------
yamibaito_myrepo_feature-x     yamibaito/feature-x            /path/to/yamibaito-feature-x                       active
yamibaito_myrepo_bugfix-y      yamibaito/bugfix-y             /path/to/yamibaito-bugfix-y                        stopped
```

---

### yb restart を使うべきケース

| ケース | 説明 |
| --- | --- |
| **LLM がハングした** | 親分・若頭の `agents:` 指定 CLI / LLM インスタンスが応答しなくなった場合。ペインが固まっているときはリスタートが手っ取り早い |
| **ペイン構成が壊れた** | 手動でペインを閉じたり分割したりして、レイアウトが崩れた場合 |
| **config.yaml を変更した** | ワーカー数（`workers.count`（旧: `codex_count`））を変更した後、新しい構成を反映したい場合 |
| **プロンプトを更新した** | `prompts/oyabun.md` や `prompts/waka.md` を編集した後、新しいプロンプトで起動し直したい場合 |
| **セッション内のエラーを一掃したい** | 若衆の状態がおかしくなった、キューの処理が詰まった等、クリーンな状態から再開したい場合 |
| **長時間稼働後のリフレッシュ** | CLI / LLM インスタンスのコンテキストが膨らみすぎてパフォーマンスが落ちた場合 |

**`yb restart` と `yb start` の違い:**

- `yb start` は既存セッションがあるとエラーで終了する
- `yb restart` は既存セッションがあれば自動的に破棄してから起動する

つまり「今のセッションを一旦壊してやり直したい」ときは `yb restart`、「まだセッションがない状態から新規に立ち上げる」ときは `yb start` を使う。


### エージェント CLI / model 設定

#### cli に指定可能な値

| cli | 説明 |
|-----|------|
| claude | Claude Code CLI（interactive / batch 両対応） |
| codex | OpenAI Codex CLI（interactive / batch_stdin 両対応） |
| copilot | GitHub Copilot CLI（interactive 対応。--model で複数モデル利用可能） |
| custom | 独自 CLI（command, mode を自分で指定） |

※ gemini は現状非推奨（安定性に課題あり）


#### model フィールドの説明

- 各ロールに `model:` を指定すると `--model <value>` が CLI コマンドに自動注入される
- 未指定 or `model: default` → CLI のデフォルトモデルを使用（--model フラグなし）
- claude の場合: `opus`, `sonnet` 等のエイリアスまたはフルネーム（`claude-opus-4-6`）
- codex の場合: `gpt-5.3-codex`, `gpt-5.2-codex`, `o3` 等
- copilot の場合: `claude-sonnet-4`, `gpt-4o` 等（copilot が対応するモデル）


#### worker/review で claude を使う場合

- batch_command に `-p` フラグ（print mode）が自動付与されるため、
  `cli: claude` をそのまま指定するだけでよい
- `-p` モードは1回のレスポンスを stdout に出力して終了するバッチ実行
  （codex exec と同等の動作）
- **`cli: custom` は不要**。`cli: claude` で worker/review が正しく動作する
v2 モードでは `implementer` / `reviewer` / `quality_gate` にも同様に
`cli: claude` を指定できる。batch_command に `-p` が自動付与される。


### スキル化とペルソナ

- 若衆が `skill_candidate_found` を true にした場合、`dashboard.md` の「仕組み化のタネ」に候補が出る。
- 親分が承認したら、若頭に `SKILL.md` の作成を指示する（`.yamibaito/skills/<name>/SKILL.md`）。
- ペルソナは若頭がタスクに付与する（固定セットから選ぶ）。

固定ペルソナセット:
- development: senior_software_engineer, qa_engineer, sre_devops, senior_ui_designer, database_engineer
- documentation: technical_writer, business_writer, presentation_designer
- analysis: data_analyst, market_researcher, strategy_analyst, business_analyst
- other: professional_translator, professional_editor, ops_coordinator


### 複数セッション時の参照先

#### 環境変数による参照先の決定

`yb start` で各ペインに以下の環境変数が自動 export される。

| 環境変数 | 説明 | 例（デフォルト） | 例（session_id=dev） |
| --- | --- | --- | --- |
| `YB_SESSION_ID` | セッションID（空ならデフォルト） | `""` | `"dev"` |
| `YB_PANES_PATH` | panes.json の絶対パス | `<repo>/.yamibaito/panes.json` | `<repo>/.yamibaito/panes_dev.json` |
| `YB_QUEUE_DIR` | queue ディレクトリの絶対パス | `<repo>/.yamibaito/queue` | `<repo>/.yamibaito/queue_dev` |

- これらの環境変数が設定されている場合、tmux セッション名からの推論より優先される
- `yb start` で自動 export されるため、通常はユーザーが手動で設定する必要はない
- セッション再起動（`yb restart`）で最新値が反映される
- 環境変数が未設定の場合（手動でターミナルを開いた場合等）は、従来の tmux セッション名ベースの推論にフォールバックする

環境変数が未設定の場合、親分/若頭は **tmux セッション名**から `session id` を判定し、`queue` と `panes` を切り替える。

```bash
session_name="$(tmux display-message -p '#S')"
repo_name="$(basename "$PWD")"

if [ "$session_name" = "yamibaito_${repo_name}" ]; then
  session_id=""
elif [[ "$session_name" == "yamibaito_${repo_name}_"* ]]; then
  session_id="${session_name#yamibaito_${repo_name}_}"
else
  session_id=""
fi
```

- `session_id` が空なら `.yamibaito/queue/` と `.yamibaito/panes.json`
- `session_id` があれば `.yamibaito/queue_<id>/` と `.yamibaito/panes_<id>.json`
- `yb run-worker` / `yb collect` / `yb dispatch` は `--session <id>` を揃える
