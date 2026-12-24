# eval-data/runs/ — 各条件の実行の記録（送った文・返った文・検査プログラムの結果）

確証用データの実行の記録です。表を再配布できる 37 問題について、21 の条件（モデル × 渡した物）の全部を載せています。まず 1 問題の見本（[example-P27.md](example-P27.md)）を見ると、形が分かります。

| 置き場 | 中身 |
|---|---|
| `prompts/<渡した物>/<問題>.txt` | 送ったプロンプトの全文。1 file が 1 問題 |
| `answers/<モデル>/<条件>.jsonl` | 返った文。1 行が 1 回の実行 |
| `harness/<条件>/program.jsonl` | ハーネスの検査プログラムが見つけた誤り。`undecided` が `true` の行は、値を決められず LLM に尋ねた誤り |
| `harness/<条件>/suspects.jsonl` | 検査プログラムが「疑い」として LLM に尋ねたセル |
| `harness/<条件>/final/<モデル>.jsonl` | 後処理と採否の判定の後に残った指摘。採点に使った物です（一部は採点に入れていません。下の「採点に入れない指摘」） |
| [prompt-md5.csv](prompt-md5.csv) | 実行 888 回のそれぞれで送った文の file と、実行の時に記録した md5 |
| [settings.csv](settings.csv) | 条件ごとの生成の設定（本論文の表4-5） |
| [example-P27.md](example-P27.md) | 1 問題の、検査プログラムの結果・返った答え・採点と、本論文の 20 条件の採点 |

問題の番号（P01〜P38）と `eval-data/problems/` の `chunk_id` の対応は `results/scores/problems.csv` にあります。

## 送った文

同じ条件では、どのモデルにも同じ文を送りました。そのため `prompts/` は渡した物ごとに 1 組だけです。

| dir | 本論文の条件 |
|---|---|
| `table-only` | 表のみ（図4-2） |
| `table-only-web` | 表のみ＋Web 検索（図4-2 の後に文 S と文 F） |
| `table-rules` | 表＋規則（図4-3） |
| `table-rules-tools` | 表＋規則＋計算の道具、表＋規則＋Web 検索（図4-3 の後に文 F。2 条件で同じ文） |
| `table-harness` | 表＋ハーネス（図4-4） |
| `table-previous-harness` | 表＋以前のハーネス |
| `table-intermediate-harness` | 以前のハーネスと最終版の間の版（本論文には載せていない条件） |

file の md5 は、888 回の全部で、実行の時に記録した値（`prompt-md5.csv`。4 字ごとに `-` で区切ってあります）と一致します。`score_answers.py` がこの一致も照らします。このうち 740 回は、送信した中身の記録そのものとも一致します。残りの 148 回（Claude Agent SDK で呼んだ、Sonnet の表のみと道具を使う 3 条件）は、SDK がこの文の前後に自分の文を足して送るので、送信した中身の記録の中に、この文がそのまま入っていることを確かめました（v0.90.3 の時の説明は「送信した中身を残していない」と書いていました。説明の誤りを直しました）。オープンモデルには、この文のほかに出力の形（JSON の schema）を渡しました。

## 返った文（answers/）の欄

| 欄 | 意味 |
|---|---|
| `problem`・`problem_id`・`attempt` | 問題・回数（2 は、形が読めないか途中で切れた時の 1 回だけの実行し直し） |
| `outcome` | `answered`＝最後まで返った。`truncated`＝出力か文脈の上限で切れた |
| `prompt_file` | 送った文の file |
| `answer` | 返った文 |
| `reasoning` | 推論モードの文（オープンモデルだけ。空の時は推論の文が出なかった） |
| `tool_calls`・`turns` | Sonnet が道具を使う条件の、道具の名・命令・検索の語・URL と、往復の数。道具が返した中身は、他の人の頁を含むので載せていません |
| `prompt_tokens`・`completion_tokens` | トークンの数（オープンモデルだけ） |
| `started_at`・`ended_at` | 記録した始めと終わりの時刻。オープンモデルの始めの時刻は送った時刻ではないので、1 回にかかった秒は `results/scores/attempts.csv` の `elapsed_sec` を見てください |

## Sonnet の記録について

- Sonnet は Claude Code の CLI を通して呼びました。設定した system の文は空ですが、CLI は自分の名乗りの 1 行と、実行した環境の説明・利用者の情報の行を自動で足します。`prompts/` にあるのは本研究が渡した文だけで、CLI が足した行は載せていません。
- Agent SDK の経路では、CLI が題名を付けるために別の小さなモデルを呼びます。その応答は答えにも採点にも使っていません。
- 推論の文は返されないので、ありません。

## 採点に入れない指摘

`harness/<条件>/final/` には、採点に入れない指摘が 79 件残っています。

- **写したセルの値が違う指摘（72 件）**: どの条件でも、LLM の指摘に書かれたセルの値が問題の表の値と違う時は、その指摘を採点に入れません。文字の正規化（NFKC）をして空白を除いてから比べるので、全角と半角・空白だけの違いは同じとみなします。72 件の内訳は、表＋以前のハーネスが 45（Gemma 4 E4B 43・Qwen4-35B-A3B 1・Gemma 4 26B-A4B 1）、表＋ハーネスが 2（Gemma 4 E4B 1・Gemma 4 26B-A4B 1）、本論文に載せていない `table-intermediate-harness` が 25 です。
- **疑いのセルで、LLM が「直す」とも「決められない」とも答えなかった指摘（7 件）**: 検査プログラムが疑いとして尋ねたセルは、LLM がこの 2 つのどちらかで答えた時だけ採点に入れます。7 件とも `table-intermediate-harness` の指摘です。「誤りではない」と答えた物が 6 件（P07 の 16 行・P23 の 25 行・P27 の 5 行の経度、P08 の 24 行・P34 の 20 行の緯度、P36 の 58 行の所在地_連結表記）、答えの無い物が 1 件（P15 の 3 行の経度）です。

採点から除くセル（問題の `excluded_cells`）への指摘も数えません。`--show` では「採点から除くセル」と表示します。

行は、元の表の行の番号（問題の `row_nos`）です。LLM の応答が途中で切れたか読めない問題は、検査プログラムの指摘だけで採点しています。

## 返った文を読む

`answers/` の file は 1 行が長く（推論の文を含めて数千〜数万字）、GitHub の画面では横に長く表示されます。大きい file（最大で約 3 MB）は表示に時間がかかります。1 つの問題の答えだけを読むには、この置き場の根で次を実行します。モデル・条件・問題の番号を替えて使ってください。

```
python3 -c "import json; [print(r['answer']) for r in map(json.loads, open('eval-data/runs/answers/gemma4-e4b/table-harness.jsonl', encoding='utf-8')) if r['problem'] == 'P27']"
```

## 採点し直す

```
python3 code/analysis/score_answers.py
python3 code/analysis/score_answers.py --show gemma4-e4b/table-harness P27
```

| 命令 | すること |
|---|---|
| `python3 code/analysis/score_answers.py` | 37 問題 × 21 条件を採点し、results/scores/ の記録と照らす |
| `python3 code/analysis/score_answers.py --show gemma4-e4b/table-harness P27` | 1 つの条件・1 つの問題の採点を見る |

各条件の設定の全部（引数・時間の上限・使った部品）は `code/harness-v4/arms/`、対応する file の名は `results/conditions.csv` にあります。
