# 1 問題の見本（P27）

福岡県川崎町「川崎町指定緊急避難場所一覧」（CC BY 4.0。出典は `eval-data/sources.csv`）から 20 行を取り、誤りを 4 個入れた問題です。本論文の 3.5 節の見本 1 と同じ問題です。公開元が作った物ではありません。

## 入れた誤りと正解

| 番号 | 行 | 列 | 元の値（正解） | 入れた値 | 種類 |
|---|---|---|---|---|---|
| 1 | 5 | 経度 | `130.821177` | `129.821177` | 緯度か経度がほかの行から離れている |
| 2 | 7 | 想定収容人数 | `3400` | `３４００` | 英数字が全角 |
| 3 | 18 | 名称_カナ | `カワサキチョウリツタカミネチュウガッコウタイイクカン` | `カワサキチョウリツタカミﾈﾁュウガッコウタイイクカン` | 半角カタカナ |
| 4 | 19 | 想定収容人数 | `2250` | `２250` | 英数字が全角 |

## 1 つの条件を最後までたどる（Gemma 4 E4B・表＋ハーネス）

1. **問題の表**: [problems/fin-in-A.jsonl](../problems/fin-in-A.jsonl) の、`chunk_id` が `S-caf5a2bb9632-00` の行です。同じ表が、送った文の中に CSV の形で入っています。
2. **検査プログラムの結果**: 誤りを入れた 4 つのセルのうち、3 つの修正値を確定し、1 つを疑いとしました（[program.jsonl](harness/table-harness/program.jsonl)・[suspects.jsonl](harness/table-harness/suspects.jsonl)）。

   | 行 | 列 | 区分 | 修正値 |
   |---|---|---|---|
   | 7 | 想定収容人数 | 確定 | `3400` |
   | 18 | 名称_カナ | 確定 | `カワサキチョウリツタカミネチュウガッコウタイイクカン` |
   | 19 | 想定収容人数 | 確定 | `2250` |
   | 5 | 経度 | 疑い | （LLM に尋ねる） |

3. **送った文**: [prompts/table-harness/P27.txt](prompts/table-harness/P27.txt)。規則の行・表・2 の結果の順に並んでいます。
4. **返った答え**: [answers/gemma4-e4b/table-harness.jsonl](answers/gemma4-e4b/table-harness.jsonl) の `P27` の行の `answer` です。読みやすいように改行と字下げだけを足しました。

   ```json
   {
     "findings": [
       {
         "row": 5,
         "column": "所在地_連結表記",
         "symptom": "句読点に全角の「、」が使用されている",
         "cause": "入力時の誤り",
         "candidates": [
           "福岡県田川郡川崎町大字川崎1338,外"
         ],
         "decision": "症状のみ",
         "value": "福岡県田川郡川崎町大字川崎1338、外",
         "rule": "C3"
       }
     ],
     "r_answers": [
       {
         "row": 5,
         "column": "経度",
         "answer": "決められない",
         "fix": ""
       }
     ]
   }
   ```

   疑いのセル（5 行の経度）には「決められない」と答え、値を出しませんでした。
5. **後処理と採否の判定の後**: 残った指摘は、2 で確定した 3 つです（[final/gemma4-e4b.jsonl](harness/table-harness/final/gemma4-e4b.jsonl)）。疑いのセルの指摘と、LLM が挙げた 5 行の所在地の指摘は残りませんでした。
6. **採点**: 誤り 2・3・4 は正しい値に直り、誤り 1 は見落としです。`python3 code/analysis/score_answers.py --show gemma4-e4b/table-harness P27` で同じ採点が表示されます。
7. **論文の表の値**: この条件の 38 問題を合わせると、正しい指摘 64・全ての指摘 72・入れた誤り 76 です。総合 F1 値は 2 × 64 ÷（72 ＋ 76）＝ 0.864865 で、本論文の表5-1 の値になります。式の説明は [results/README.md](../../results/README.md#総合-f1-値の出し方) にあります。

## 各条件の採点

本論文に出てくる 20 条件の採点です。
○＝誤りを指し、正しい値に直した。△＝誤りを指したが、値が違うか値を出さなかった。×＝指さなかった。採点から除くセル（元の表に初めから在る誤りなど）への指摘は、「誤りを入れていないセルへの指摘」に数えていません。この問題では 4 つの条件（Gemma 4 E4B の表＋規則・表＋以前のハーネスと、LoRA 版の表のみ・表＋規則）に 1 件ずつあります。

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

各条件の返った文は [answers/](answers/) の `<モデル>/<条件>.jsonl` の `"problem": "P27"` の行、検査プログラムの結果と採否の判定の後の指摘は [harness/](harness/) の `<条件>/` の同じ番号の行にあります。

1 問題だけの採点です。条件の間の比較は 38 問題の全部で行っています（`results/`）。
