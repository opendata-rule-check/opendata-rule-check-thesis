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
| 表6-2（応答の打ち切りの行） | [tables/table6-2-truncated.csv](tables/table6-2-truncated.csv) | 実行の記録の数と、出力の途中で切れた数 |
| 第5章の全部の比較 | [comparisons.json](comparisons.json) | 比較 86 本と仮説 34 本の値（小数第 6 位まで） |
| 条件の一覧 | [conditions.csv](conditions.csv) | 条件の名・モデルの識別子・本論文での役・設定の file |

`comparison_id`・`hypothesis_id` は、事前登録で付けた比較の番号です。同じ番号で `comparisons.json` を引けます。

## 計算し直す

```
python3 code/analysis/recount.py     # 採点の記録 → 比較 86 本と仮説 34 本。記録の値と全部一致すると rc 0
python3 code/analysis/tables.py      # 表と図の値 → 本論文の表の字と照らす。全部一致すると rc 0
```

標準の python だけで動きます（約 10 秒）。乱数の種は事前登録の値なので、信頼区間と p も同じ値になります。

## 採点の記録（scores/）

| file | 1 行の意味 |
|---|---|
| [scores/problems.csv](scores/problems.csv) | 38 問題。問題の番号（P01〜P38）と `eval-data/` の問題の id の対応・団体コード・様式・行と列の数・採点から除いたセルの数・入れた誤りとおとりの数 |
| [scores/errors.csv](scores/errors.csv) | 入れた誤り 76 個とおとり 2 個。位置・種類・層・難しさ・正解の形 |
| [scores/runs.csv](scores/runs.csv) | 条件 × 問題（21 条件 × 38 問題）。応答が読めたか・指したセルの数 |
| [scores/cells.csv](scores/cells.csv) | 条件 × セル。入れた誤り・おとりの全部と、条件が指したセルの全部 |
| [scores/attempts.csv](scores/attempts.csv) | 送った 1 回ごとの記録。回数・切れたか・トークンの数・始めと終わりの時刻 |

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

## 読む時の注意

- 本論文の表5-1 は、Sonnet の条件の総合 F1 値を点推定だけで示しています。区間も同じ手順で計算してあり、`comparisons.json` の `XLV-` で始まる比較にあります。
- `gemma4-e4b/table-intermediate-harness` は、以前のハーネスと最終版の間の版を確証用データで実行した条件です。本論文には載せていません。記録を省かないためにここに置いています。
- 事前登録には、ここに無い比較もあります。実行しなかった条件の比較と、数えの範囲を 38 問題に絞った時に外した比較です（`appendix/I-registration-deviations.md` の表I-4 の 147・149）。副次仮説は、登録の時は 16 個、絞った後は 10 個です。
- 仮説 `HS2`（Claude Sonnet 5.5 の表＋規則と表＋ハーネスの比較）の判定は、結果を見た後の決めを含みます（同じ表の 147・153）。`tables/table5-3.csv` と `comparisons.json` の `note` にも同じ注を書いています。
- `comparisons.json` の `not_run` が `true` の仮説は、実行しなかった条件の比較を、p＝1 として補正の数に残した物です。
- 各条件に渡した文と返った文は、まだ置いていません（デモの見本にした 1 問題の答えだけが `demo/samples/` にあります）。`eval-data/runs/` に今あるのは、表を再配布できる 21 問題について、12 の条件の結果を問題ごとに数えた表です。
