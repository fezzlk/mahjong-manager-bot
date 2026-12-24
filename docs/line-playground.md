# 代理送信プラグイン(line-bot-playground)

LINEアカウントが1つしかなくても、複数人の流れを実際のLINEアプリで確かめるための仕組み。
[line-bot-playground](https://github.com/fezzlk/line-bot-playground) の画面から架空の参加者として操作すると、
その操作とBotの返信がテスト用グループに届く。約束事は
[docs/protocol.md](https://github.com/fezzlk/line-bot-playground/blob/main/docs/protocol.md)、実装は `src/playground/`。

**テスト環境(`verification`)だけで使う。** 本番の `cloudbuild.yaml` には、次の環境変数を設定しない。

| 環境変数 | 内容 |
|---|---|
| `PLAYGROUND_ENABLED` | `true` のときだけ有効。`PLAYGROUND_TOKEN` も必要 |
| `PLAYGROUND_TOKEN` | 接続用トークン。Secret Manager に置く |
| `PLAYGROUND_ALLOWED_GROUPS` | 操作を許可するグループID(カンマ区切り) |

無効のときは `/playground/*` が404になり、LINEへの送信の動きも変わらない。

## 注意

- 架空の参加者の操作1回につき、グループの人数分のpushを使う(無料枠は月200通)。自分とBotだけのグループで使う
- 許可したグループでは、会話の内容をDB(`playground_log`)に記録する
- 画像の送信は、届いたことだけをBotに伝える(このBotは画像の中身を使わない)
- メンションは送れない
