# results/ — 本論文の表と図の元の値

本論文の第5章の表と図の値と、その値を計算し直すための採点の記録です。採点の記録は、確証用データの 38 問題の全部について、どの条件がどのセルを指し、正しく直したかを 1 セルずつ並べた物です。表のセルの値そのもの（自治体の公開データ）は入っていません。

## 本論文の表・図との対応

| 本論文 | file | 中身 |
|---|---|---|
| 表5-1 | [tables/table5-1.csv](tables/table5-1.csv) | モデルと条件ごとの総合 F1 値と 95% 信頼区間 |
| 表5-2 | [tables/table5-2.csv](tables/table5-2.csv) | 表＋ハーネスのオープンモデルと Sonnet の各条件との差（主と副の数え方） |
| 表5-3 | [tables/table5-3.csv](tables/table5-3.csv) | 事前登録した仮説の判定（補正に用いた p・補正の後の p・判定） |
| 表5-4 | [tables/table5-4.csv](tables/table5-4.csv) | 探索の比較 |
| 図5-1〜図5-4 | [figures/](figures/) の `fig5-1.csv`〜`fig5-4.csv` | 図に描いた値 |
| 表3-17 | [tables/table3-17.csv](tables/table3-17.csv) | 見本 1 で正しく直した誤りの数 |
| 表4-5 | [tables/table4-5.csv](tables/table4-5.csv) | 確証用データの内訳 |
| 5.5 節 | [tables/sec5-5-undecidable.csv](tables/sec5-5-undecidable.csv) | 決定不能セルを指した答えの数 |
| 6.2 節 | [sensitivity/](sensitivity/) | ID が空の誤り 7 個の扱いを替えた時の値（下の「[数え方を替えた時の値](#数え方を替えた時の値)」） |
| 表6-2（応答の打ち切りの行） | [tables/table6-2-truncated.csv](tables/table6-2-truncated.csv) | 実行の記録の数と、出力の途中で切れた数 |
| 第5章の全部の比較 | [comparisons.json](comparisons.json) | 比較 86 本と仮説 34 本の値（小数第 6 位まで） |
| 条件の一覧 | [conditions.csv](conditions.csv) | 条件の名・モデルの識別子・本論文での役・設定の file |

`comparison_id`・`hypothesis_id` は、事前登録で付けた比較の番号です。同じ番号で `comparisons.json` を引けます。

## 計算し直す

```
python3 code/analysis/recount.py
python3 code/analysis/tables.py
python3 code/analysis/score_answers.py
python3 code/analysis/sensitivity_id_blank.py
```

| 命令 | すること |
|---|---|
| `python3 code/analysis/recount.py` | 採点の記録 → 比較 86 本と仮説 34 本。記録の値と全部一致すると rc 0 |
| `python3 code/analysis/tables.py` | 表と図の値 → 本論文の表の字と照らす。全部一致すると rc 0 |
| `python3 code/analysis/score_answers.py` | 返った文 → 採点の記録（公開の 21 問題） |
| `python3 code/analysis/sensitivity_id_blank.py` | ID が空の誤りの扱いを替えた時の値 |

ハーネスのプログラムを公開の 21 問題で実行し、`cells.csv` の `class` などの記録と照らすのは `python3 code/analysis/check_harness.py` です（モデルは呼びません。`requests` が要ります）。

上の 4 本は、標準の python（3.10 以上）だけで動きます（約 10 秒）。乱数の種は事前登録の値なので、信頼区間と p も同じ値になります。

## 採点の記録（scores/）

| file | 1 行の意味 |
|---|---|
| [scores/problems.csv](scores/problems.csv) | 38 問題。問題の番号（P01〜P38）と `eval-data/` の問題の id の対応・団体コード・様式・行と列の数・採点から除いたセルの数・入れた誤りとおとりの数 |
| [scores/errors.csv](scores/errors.csv) | 入れた誤り 76 個とおとり 2 個。位置・種類・層・難しさ・正解の形 |
| [scores/error-types.csv](scores/error-types.csv) | `errors.csv` の `error_type` の一覧（誤り 24 種・おとり 1 種）。日本語の名・何を誤りにしたか・層・38 問題での数。入れる候補にした種類の全部は `eval-data/error-types.csv` |
| [scores/runs.csv](scores/runs.csv) | 条件 × 問題（21 条件 × 38 問題）。応答が読めたか・指したセルの数 |
| [scores/cells.csv](scores/cells.csv) | 条件 × セル。入れた誤り・おとりの全部と、条件が指したセルの全部 |
| [scores/attempts.csv](scores/attempts.csv) | 送った 1 回ごとの記録。回数・切れたか・トークンの数・記録した始めと終わりの時刻・かかった秒（`elapsed_sec`） |

行の番号（`row`）は、元の表の行の番号です。1 問題は元の表から続いた 20 行を取った物なので、1〜20 とは限りません。公開している 21 問題では、`eval-data/problems/` の `row_nos` の値と同じです。

列の番号（`column_no`）は、問題の表の左から 1 で始まる番号です。公開している 21 問題では、`eval-data/problems/` の `columns` の並びと同じです。

`cells.csv` の欄:

| 欄 | 意味 |
|---|---|
| `error_id` | 入れた誤りかおとりの番号。空なら、誤りを入れていないセル |
| `pointed` | その条件がそのセルを誤りと指したか（1・0） |
| `fix_correct` | 修正値が許容する値と字のまま一致したか。`fix_correct_normalized` は文字の正規化の後、`fix_correct_any_candidate` は候補のどれか |
| `withheld_correctly`・`made_value` | 修正値の決まらない誤りで、保留したか・値を作ったか |
| `gave_fix`・`decided_by` | 修正値を出したか・検査プログラム（program）と LLM（llm）のどちらの指摘か |
| `excluded` | 採点から除いたセル（`fixed_in_base_table`＝元の表の本物の誤りを直したセル・`flagged_by_automatic_check`＝自動の検査で印の付いたセル） |
| `class` | 誤りを入れていないセルを指した時の分け。`genuine`＝元の表の本物の誤りと分かったセル、`undecidable`＝決定不能セル、`false_alarm`＝誤検出 |
| `class_guard_program` | 検査プログラムを使う条件を含む比較に使う分け。検査プログラムと同じ照合だけを根拠に `genuine` としたセルを `undecidable` に移した物（`class_guard_previous_program` は以前のハーネスと表のみの比較に使う） |

### 総合 F1 値の出し方

1 つの条件の `cells.csv` の行から、`excluded` に字の在る行を除いて、38 問題の全部を合わせて数えます。

- 正しい指摘: `error_id` が在り、`pointed` が 1 で、`fix_correct` か `withheld_correctly` が 1 の行
- 全ての指摘: `pointed` が 1 の行。ただし `class` が `genuine` の行は除く
- 入れた誤り: `errors.csv` の `kind` が `error` の 76 個

総合 F1 値 ＝ 2 × 正しい指摘 ÷（全ての指摘 ＋ 入れた誤り）です。例えば Qwen4-35B-A3B の表＋ハーネス（`qwen4-35b-a3b/table-harness`）は、正しい指摘 68・全ての指摘 77 なので、2 × 68 ÷（77 ＋ 76）＝ 0.888889 です。表5-1 の 14 の値は、どれもこの式で出ます。条件どうしの差と信頼区間は、比べる 2 つの条件から除くセルを決めるので、`recount.py` を使ってください。

かかった秒は `elapsed_sec` を使ってください。1 つの条件の時間を出す時は、1 問題の全部の回の `elapsed_sec` を足してから、38 問題の中央値を取ります。`started_at` は送った時刻ではありません（オープンモデルでは送る前の準備の時刻で、2 回送った問題では 2 回とも同じ時刻のことがあります）。`ended_at` との差は、かかった秒と合いません。Sonnet が道具を使う条件の秒は、道具の実行と往復を含みます。

## 数え方を替えた時の値

`sensitivity/` は、ID が空の誤り 7 個の扱いを替えて総合 F1 値を数え直した物です。**結果を見た後に採点を変えた数えで、判定には使いません。**

規則の文は「値を決めてはいけない場合」の例に ID の空欄を挙げています。一方、評価データの 7 個は、前後の行の連番から決まる値を正解にしています。規則に従って値を出さなかった答えが正しい扱いに数えられないので、その影響を見るための数えです。

| file | 中身 |
|---|---|
| [sensitivity/id-blank-conditions.csv](sensitivity/id-blank-conditions.csv) | 21 条件の全部の総合 F1 値と 95% 信頼区間（条件 × 3 つの数え方） |
| [sensitivity/id-blank-differences.csv](sensitivity/id-blank-differences.csv) | 条件どうしの差（`a` − `b`）16 組と 95% 信頼区間 |
| [sensitivity/id-blank-answers.csv](sensitivity/id-blank-answers.csv) | 7 個のうち、正しい値を出した数・保留した数・違う値を出した数・指さなかった数 |

| `counting` | 数え方 |
|---|---|
| `as_registered` | 登録した数え方。本論文の第5章の値と同じ |
| `excluded` | 7 個を採点から除く |
| `withholding_accepted` | 連番の値に加えて、値を出さない保留も正しい扱いに数える |

`_main` は決定不能セルへの指摘を誤検出に数えた値、`_sub` は除いた値です。`class_column` は、誤検出の分けに使った欄です（`none` は `cells.csv` の `class`、`program` は `class_guard_program`）。

## 読む時の注意

- 本論文の表5-1 は、Sonnet の条件の総合 F1 値を点推定だけで示しています。区間も同じ手順で計算してあり、`comparisons.json` の `XLV-` で始まる比較にあります。
- `gemma4-e4b/table-intermediate-harness` は、以前のハーネスと最終版の間の版を確証用データで実行した条件です。本論文には載せていません。記録を省かないためにここに置いています。
- 事前登録には、ここに無い比較もあります。実行しなかった条件の比較と、数えの範囲を 38 問題に絞った時に外した比較です（`appendix/I-registration-deviations.md` の表I-4 の 147・149）。副次仮説は、登録の時は 16 個、絞った後は 10 個です。
- 仮説 `HS2`（Claude Sonnet 5.5 の表＋規則と表＋ハーネスの比較）の判定は、結果を見た後の決めを含みます（同じ表の 147・153）。`tables/table5-3.csv` と `comparisons.json` の `note` にも同じ注を書いています。
- `comparisons.json` の `not_run` が `true` の仮説は、実行しなかった条件の比較を、p＝1 として補正の数に残した物です。
- 各条件に渡した文と返った文は、表を再配布できる 21 問題の分を `eval-data/runs/` に置いています。
