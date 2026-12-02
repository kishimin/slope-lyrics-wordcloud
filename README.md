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
