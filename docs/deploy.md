# デプロイ手順

画面（`web/`）を Cloudflare Pages へ載せる手順を定める。閲覧は Cloudflare Access で本人のメールアドレスだけに制限する。

**#8（利用許諾の確認）が閉じるまで、一般公開しない。** それまでは、本番・プレビューのどちらのホスト名も Access で本人だけに制限した状態でのみデプロイする。
`bun run deploy` は、その状態を Cloudflare API で確かめられないとき、Pages へ何も送らずに失敗する。

## 用意するもの

次の作業は Cloudflare のアカウントを持つオーナーが行う。コードで済む部分は `bun run deploy` が行う。

### 1. Pages プロジェクトを作る

Cloudflare のダッシュボードの Workers & Pages で、Direct Upload の Pages プロジェクトを作る。
コマンドで作るなら、`web/` で `bun x wrangler pages project create <プロジェクト名>` を実行する。
作ったプロジェクト名を、環境変数 `SLW_PAGES_PROJECT` に渡す。

プロジェクトには 2 種類のホスト名ができる。

- 本番: `<プロジェクト名>.pages.dev`
- プレビュー: `*.<プロジェクト名>.pages.dev`（ブランチやデプロイごとのホスト名）

### 2. API トークンを作る

ダッシュボードの「API トークン」でカスタムトークンを作り、次の権限だけを付ける。

| 範囲         | 権限                              |
| ------------ | --------------------------------- |
| アカウント   | Cloudflare Pages: 編集（Edit）    |
| アカウント   | Access: Apps and Policies: 読み取り（Read） |

作ったトークンは `CLOUDFLARE_API_TOKEN` に渡す。トークンはリポジトリへコミットせず、ログにも出さない。
アカウント ID は `CLOUDFLARE_ACCOUNT_ID` に渡す。

### 3. Access のアプリケーションを作る

Cloudflare One の Access で、self-hosted のアプリケーションを作り、次の 2 つのホスト名の両方を保護する。
1 つのアプリケーションに 2 つのホスト名を入れても、ホスト名ごとに 2 つのアプリケーションを作ってもよい。

- `<プロジェクト名>.pages.dev`
- `*.<プロジェクト名>.pages.dev`

片方だけを保護した状態や、パスを限った保護（`<プロジェクト名>.pages.dev/private` など）では、ホスト名全体が保護されたとは見なされない。
同じホスト名を保護するアプリケーションが複数あるときは、そのすべてが次のポリシーを満たす必要がある。

### 4. Access のポリシーを作る

上のアプリケーションのポリシーは、次のとおりにする。

- 判定（Action）は `allow` にする。`bypass`・`deny`・`non_identity` は使わない。
- 許可する対象（Include）は、メールアドレス 1 つだけにする。
  そのアドレスを環境変数 `SLW_ACCESS_EMAIL` に渡す。アドレスは大文字小文字も含めて、ポリシーの記載と一致させる。
- `Everyone`、メールのドメイン、ほかのメールアドレス、IP、国、グループなど、ほかの種類の対象は Include に入れない。

アプリケーションにポリシーが複数あるときは、そのすべてが上の条件を満たす必要がある。

## 環境変数

| 環境変数                  | 内容                                                                                             |
| ------------------------- | ------------------------------------------------------------------------------------------------ |
| `CLOUDFLARE_API_TOKEN`    | 手順 2 の API トークン                                                                           |
| `CLOUDFLARE_ACCOUNT_ID`   | アカウント ID                                                                                    |
| `SLW_PAGES_PROJECT`       | 手順 1 の Pages のプロジェクト名                                                                 |
| `SLW_ACCESS_EMAIL`        | 手順 4 で許可した、ただ 1 つのメールアドレス                                                     |
| `CLOUDFLARE_API_BASE_URL` | 任意。Cloudflare API の基底 URL。既定は `https://api.cloudflare.com/client/v4`                   |
| `SLW_SITE_INPUT_DIR`      | 任意。`bun run build` が読む解析の出力。既定はリポジトリのルートの `out`                         |

最初の 4 つのどれかが未設定（空文字を含む）のとき、`bun run deploy` は Cloudflare へ何も要求せず、`error:` で始まる行を標準エラーに出して 0 以外で終わる。

## デプロイする

リポジトリのルートで、解析の出力（`out/`）を読んで画面をビルドし、デプロイする。

```sh
bun install
bun run build
bun run deploy
```

`bun run deploy` は、wrangler を呼ぶ前に Cloudflare API の `GET /accounts/<アカウント ID>/access/apps` で Access の設定を読む。
次をすべて満たすときだけ `wrangler pages deploy web/dist --project-name <プロジェクト名>` を実行する。

- 本番とプレビューのホスト名のそれぞれを、Access のアプリケーションが保護している。
- それらのアプリケーションのポリシーがすべて `allow` で、許可する対象が `SLW_ACCESS_EMAIL` のメールアドレス 1 つだけである。

API が 2xx 以外を返したとき、応答が JSON として読めないとき、`success` が `true` でないとき、上の条件に合わないときは、デプロイせずに失敗する。
公開ゲートの既定は「閉じている」である。失敗の理由は `error:` で始まる行に出る。トークンは出力しない。

## 一般公開について

頻度 JSON・PNG・収録率 JSON は、利用許諾の確認が済むまで公開物として扱い、リポジトリへコミットしない。
**一般公開は #8 が閉じるまで行わない。** 公開ゲートを開ける変更は、#8 に記録された範囲と条件の内側でだけ行う。
