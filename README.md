# slope-lyrics-wordcloud
楽曲の歌詞をワードクラウドで可視化するWebアプリ

## Available Commands

解析側の Python は [uv](https://docs.astral.sh/uv/) で管理し、すべての検証を poethepoet のタスクとして実行する。
初回は `uv sync` で開発用の依存関係を入れる。

| コマンド | 内容 |
| -------- | ---- |
| `uv run poe format-check` | `ruff format` で整形済みかを検査する。未整形のファイルがあれば失敗する |
| `uv run poe lint` | `ruff check`（`select = ["ALL"]`）と、抑制コメントの理由の検査を行う |
| `uv run poe typecheck` | `pyright` を strict で実行する |
| `uv run poe test-small` | pytest のマーカー `small` のテストだけを実行する |
| `uv run poe test-medium` | pytest のマーカー `medium` のテストだけを実行する |
| `uv run poe coverage` | `small` と `medium` のテストでカバレッジを取り、行カバレッジと分岐カバレッジのどちらかが 80% 未満なら失敗する |
| `uv run poe test-acceptance` | pytest のマーカー `acceptance` のテスト（`acceptance/` 配下）だけを実行する。`test-small`・`test-medium`・`coverage` はこれを実行しない |
| `uv run poe acceptance-lock <base>` | `<base>` との merge base から HEAD までの `acceptance/` 配下の差分を検査する |
| `uv run poe analyze --songs <CSV> [--output <dir>]` | 楽曲一覧から集計単位ごとの頻度 JSON とワードクラウド PNG を作る（「解析」を参照） |

### 画面（`web/`）

画面は [Bun](https://bun.sh/) のワークスペースで、コマンドはリポジトリのルートで `bun run <スクリプト>` として実行する。
初回は `bun install` で依存関係を入れ、`bunx playwright install chromium` で e2e とストーリーのテストに使うブラウザを入れる。

| コマンド | 内容 |
| -------- | ---- |
| `bun run format:check` | Prettier で整形済みかを検査する |
| `bun run lint` | oxlint の後に ESLint（Zipnami の規則と typescript-eslint の `strictTypeChecked`・`stylisticTypeChecked`）を実行する |
| `bun run lint:markup` | markuplint で JSX のマークアップを検査する |
| `bun run typecheck` | TypeScript（strict）で型を検査する |
| `bun run test:eslint` | `web/eslint-rules/` の 9 規則を RuleTester で検査し、規則が対象ファイルに効く設定かを確かめる |
| `bun run test:small` | Vitest の Small のテスト（`*.small.test.ts(x)`）を実行する |
| `bun run test:medium` | Vitest の Medium のテスト（`*.medium.test.ts(x)`）を実行する |
| `bun run test:storybook` | Storybook のストーリーを Vitest で検査する |
| `bun run test:coverage` | Small と Medium のカバレッジを測り、行と分岐のどちらかが 80% 未満なら失敗する |
| `bun run e2e` | Playwright でビルドした画面を検査する |
| `bun run build` | 解析の出力（`SLW_SITE_INPUT_DIR`、既定は `out`）から `web/dist/` に静的サイトを作る。入力が空または形に合わないときは何も書かずに失敗する |
| `bun run deploy` | Access が本番・プレビューの両方を本人だけに制限していることを確かめてから、`web/dist/` を Cloudflare Pages へデプロイする（`docs/deploy.md`） |

`bun run deploy` は、公開ゲートが閉じていない限り何もデプロイしない。**一般公開は #8（利用許諾の確認）が閉じるまで行わない。**
`web/dist/` と `out/` はコミットしない。

### 抑制コメントの理由

`# noqa`、`# type: ignore`、`# pyright: ignore` は、同じ行でその後に `# ` で始まる空でない理由を書く。
理由の無い抑制コメントがあると `uv run poe lint` が失敗する。

```python
value = compute()  # noqa: PLR0913  # 引数の数は外部 API の仕様で決まっている
```

### acceptance-lock

`acceptance/` 配下の既存ファイルの変更は、環境変数 `ATDD_UNLOCK_APPROVED` が `true` のときだけ通り、変更したファイルを一覧表示する。
PR では `atdd-unlock-approved` ラベルの有無からこの値を設定する。
既存ファイルの削除とリネームは、ラベルがあっても失敗する。新規ファイルの追加は失敗しない。

## 歌詞の置き場所

歌詞のローカルキャッシュは `.cache/lyrics/`、解析結果の出力先は `out/` に置く。どちらも `.gitignore` 済みで、コミットしない。

## 歌詞の取得

`uv run poe lyrics fetch` で歌詞をキャッシュへ取得する。曲は次の 2 つの形で渡せ、どちらも繰り返せて、併用もできる。

- `--song <曲名> <名義>`: 曲を 1 つ指定する
- `--songs <楽曲一覧の CSV>`: 楽曲一覧の全行の曲を取得する。形と誤りの扱いは `survey` と `analyze` と同じで、誤りがあれば何も取得せず、何もキャッシュへ書かずに、`error:` で始まる 1 行を出して終了コード 2 で終える

標準出力は `found=<N> not-found=<M>` の 1 行だけで、`N + M` は渡した曲の数である。歌詞は標準出力にも標準エラーにも出さない。
`uv run poe lyrics clear-cache` はキャッシュを空にする。環境変数は `docs/design.md` の「取得のコマンドと設定」に従う。

## 週次の実行

`.github/workflows/weekly-pipeline.yml` が、毎週月曜 3:00 JST（`schedule`）と手動（`workflow_dispatch`）で、取得、解析、画面のビルド、デプロイを 1 つのジョブで順に行う。
歌詞のキャッシュと解析の出力はランナーの一時領域（`$RUNNER_TEMP`）だけに置き、ジョブの終了とともに消える。アーティファクト、キャッシュ、コミット、Release へは渡さない。
権限は `contents: read` だけである。

デプロイのステップは、リポジトリの Secrets に `CLOUDFLARE_API_TOKEN`・`CLOUDFLARE_ACCOUNT_ID`・`SLW_PAGES_PROJECT`・`SLW_ACCESS_EMAIL` の 4 つが設定され、Cloudflare Access が本番・プレビューの両方を本人だけに制限しているときだけ通る。
どちらかが満たされなければ公開ゲートがデプロイのステップを失敗させ、ジョブも失敗する。4 つの Secrets と Access の設定は、リポジトリのオーナーが `docs/deploy.md` の手順で行う。

## 解析

`uv run poe analyze --songs <楽曲一覧の CSV> [--output <ディレクトリ>]` で、集計単位ごとの頻度 JSON とワードクラウド PNG を作る。`--songs` は繰り返せる。`--output` を省略すると作業ディレクトリの `out` に書く。
歌詞はキャッシュからだけ読み、取得元へは接続しない。標準出力は `units=<N> missing=<K>` の 1 行だけで、歌詞は標準出力にも標準エラーにも出さない。

| ファイル | 内容 |
| -------- | ---- |
| `<出力先>/frequencies/<kind>/<id>.json` | 頻度 JSON（語と頻度の上位 100 語、統計値） |
| `<出力先>/wordclouds/<kind>/<id>.png` | ワードクラウド PNG（1280×720、白背景）。語が 1 つも無い単位には作らない |

ストップワードは `data/stopwords.txt` から読み、環境変数 `SLW_STOPWORDS_FILE` で別のファイルに差し替えられる。
入出力の形と終了コードは `docs/design.md` の「解析のコマンド」に従う。

### 移植元

解析と画像の生成は、blog-wordcloud の `services/analysis/analyze.py`（コミット `7587ff9`）を移植元とする。
移植元から変えた点は次のとおりである。

- 語を表層形ではなく辞書形で数える。
- ストップワードをコードの定数ではなくファイルで管理する。
- PNG の乱数（`random_state`）を固定する。
- PNG を歌詞のテキストではなく語の頻度から作る。

移植元にあるブログ向けの処理（HTML タグ・URL の除去、人名の保護）は、歌詞には無いため移植していない。

### フォントのライセンス

ワードクラウドの文字は IPAex ゴシック（`assets/fonts/ipaexg.ttf`）で描く。移植元と同じファイルである。
このフォントは IPA フォントライセンスv1.0 のもとで配布されており、ライセンス文を `assets/fonts/IPA_Font_License_Agreement_v1.0.txt` に同梱している。
