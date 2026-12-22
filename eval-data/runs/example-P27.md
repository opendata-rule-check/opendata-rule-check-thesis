# 1 問題の見本（P27）

福岡県川崎町「川崎町指定緊急避難場所一覧」（CC BY 4.0。出典は `eval-data/sources.csv`）から 20 行を取り、誤りを 4 個入れた問題です。本論文の 3.5 節の見本 1 と同じ問題です。公開元が作った物ではありません。

## 入れた誤りと正解

| 番号 | 行 | 列 | 元の値（正解） | 入れた値 | 種類 |
|---|---|---|---|---|---|
| 1 | 5 | 経度 | `130.821177` | `129.821177` | 緯度か経度がほかの行から離れている |
| 2 | 7 | 想定収容人数 | `3400` | `３４００` | 英数字が全角 |
| 3 | 18 | 名称_カナ | `カワサキチョウリツタカミネチュウガッコウタイイクカン` | `カワサキチョウリツタカミﾈﾁュウガッコウタイイクカン` | 半角カタカナ |
| 4 | 19 | 想定収容人数 | `2250` | `２250` | 英数字が全角 |

## 各条件の採点

○＝誤りを指し、正しい値に直した。△＝誤りを指したが、値が違うか値を出さなかった。×＝指さなかった。

| モデル | 条件 | 誤り 1 | 誤り 2 | 誤り 3 | 誤り 4 | 誤りを入れていないセルへの指摘 | 応答 | 送った文 |
|---|---|---|---|---|---|---|---|---|
| Gemma 4 E4B | 表のみ | ○ | ○ | × | ○ | 0 | 読めた | [table-only](prompts/table-only/P27.txt) |
| Gemma 4 E4B | 表＋規則 | × | ○ | × | ○ | 0 | 読めた | [table-rules](prompts/table-rules/P27.txt) |
| Gemma 4 E4B | 表＋ハーネス | × | ○ | ○ | ○ | 0 | 読めた | [table-harness](prompts/table-harness/P27.txt) |
| Gemma 4 E4B | 表＋以前のハーネス | × | ○ | ○ | ○ | 0 | 読めた | [table-previous-harness](prompts/table-previous-harness/P27.txt) |
| Gemma 4 E4B（LoRA 版） | 表のみ | × | × | × | × | 0 | 読めた | [table-only](prompts/table-only/P27.txt) |
| Gemma 4 E4B（LoRA 版） | 表＋規則 | × | × | × | × | 0 | 読めた | [table-rules](prompts/table-rules/P27.txt) |
| Gemma 4 E4B（LoRA 版） | 表＋ハーネス | × | ○ | ○ | ○ | 0 | 読めた | [table-harness](prompts/table-harness/P27.txt) |
| Gemma 4 E4B（LoRA 版） | 表＋以前のハーネス | × | ○ | ○ | ○ | 0 | 読めた | [table-previous-harness](prompts/table-previous-harness/P27.txt) |
| Qwen4-35B-A3B | 表のみ | × | × | × | × | 0 | 出力の途中で切れた | [table-only](prompts/table-only/P27.txt) |
| Qwen4-35B-A3B | 表＋規則 | × | ○ | ○ | ○ | 0 | 読めた | [table-rules](prompts/table-rules/P27.txt) |
| Qwen4-35B-A3B | 表＋ハーネス | ○ | ○ | ○ | ○ | 0 | 読めた | [table-harness](prompts/table-harness/P27.txt) |
| Qwen4-35B-A3B | 表＋以前のハーネス | × | ○ | ○ | ○ | 0 | 読めた | [table-previous-harness](prompts/table-previous-harness/P27.txt) |
| Gemma 4 26B-A4B | 表＋ハーネス | × | ○ | ○ | ○ | 0 | 読めた | [table-harness](prompts/table-harness/P27.txt) |
| Gemma 4 26B-A4B | 表＋以前のハーネス | × | ○ | ○ | ○ | 0 | 出力の途中で切れた | [table-previous-harness](prompts/table-previous-harness/P27.txt) |
| Claude Sonnet 5.5 | 表のみ | ○ | ○ | ○ | ○ | 0 | 読めた | [table-only](prompts/table-only/P27.txt) |
| Claude Sonnet 5.5 | 表のみ＋Web 検索 | ○ | ○ | ○ | ○ | 0 | 読めた | [table-only-web](prompts/table-only-web/P27.txt) |
| Claude Sonnet 5.5 | 表＋規則 | △ | ○ | ○ | ○ | 0 | 読めた | [table-rules](prompts/table-rules/P27.txt) |
| Claude Sonnet 5.5 | 表＋規則＋計算の道具 | ○ | ○ | ○ | ○ | 0 | 読めた | [table-rules-tools](prompts/table-rules-tools/P27.txt) |
| Claude Sonnet 5.5 | 表＋規則＋Web 検索 | ○ | ○ | ○ | ○ | 0 | 読めた | [table-rules-web](prompts/table-rules-tools/P27.txt) |
| Claude Sonnet 5.5 | 表＋ハーネス | ○ | ○ | ○ | ○ | 0 | 読めた | [table-harness](prompts/table-harness/P27.txt) |

各条件の返った文は `answers/<モデル>/<条件>.jsonl` の `"problem": "P27"` の行、検査プログラムの結果と採否の判定の後の指摘は `harness/<条件>/` の同じ番号の行にあります。

1 問題だけの採点です。条件の間の比較は 38 問題の全部で行っています（`results/`）。
