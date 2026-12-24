# figures/ — 本論文の図

本論文の本文（`thesis/honbun.md`）が使う図の画像の全部（15 枚）です。file の名の数字は、図の番号と違う物があります。図の番号は次の表で引いてください。

| 図の番号 | file | 中身 | 節 | 元の数 |
|---|---|---|---|---|
| 図3-1 | [fig3-1-r2.svg](fig3-1-r2.svg) | 研究の全体の流れ | 3 章の頭 | — |
| 図3-2 | [fig3-2.svg](fig3-2.svg) | 架空の表の入出力の例 | 3.1.2 | — |
| 図3-3 | [fig3-3-r2.svg](fig3-3-r2.svg) | データの分割 | 3.1.4 | — |
| 図3-4 | [fig3-4-r2.svg](fig3-4-r2.svg) | 規則表の構成 | 3.3.3 | — |
| 図3-5 | [fig3-5-r2.svg](fig3-5-r2.svg) | ハーネスの流れ | 3.4.1 | — |
| 図3-6 | [fig3-6-r2.svg](fig3-6-r2.svg) | 点検システムの構成 | 3.5.1 | — |
| 図3-7 | [fig3-7-real-p35.svg](fig3-7-real-p35.svg) | 詳細設定の画面 (a) と点検中の画面 (b) | 3.5.2 | — |
| 図3-8 | [fig3-8-real-p35.svg](fig3-8-real-p35.svg) | Qwen4-35B-A3B とハーネスで点検した結果の画面 | 3.5.2 | — |
| 図3-9 | [fig3-9-real-p35.svg](fig3-9-real-p35.svg) | 修正候補ごとに扱いを選ぶ画面（「自分で直す」で入力欄を開いた状態） | 3.5.2 | — |
| 図4-1 | [fig4-1-r2.svg](fig4-1-r2.svg) | 確証用データでの実験の流れ | 4 章の頭 | — |
| 図4-6 | [fig4-6-r2.svg](fig4-6-r2.svg) | 正解の数え方 | 4.5 | — |
| 図4-7 | [fig4-judge.svg](fig4-judge.svg) | 差の比較の判定の流れ | 4.6.2 | — |
| 図5-1 | [fig5-1-r4.svg](fig5-1-r4.svg) | モデルと条件ごとの総合 F1 値 | 5.1 | [results/figures/fig5-1.csv](../results/figures/fig5-1.csv) |
| 図5-2 | [fig5-2-r2.svg](fig5-2-r2.svg) | Sonnet の各条件との差 | 5.2 | [results/figures/fig5-2.csv](../results/figures/fig5-2.csv) |
| 図5-3 | [fig5-3-r2.svg](fig5-3-r2.svg) | 条件の並びと総合 F1 値 | 5.4 | [results/figures/fig5-3.csv](../results/figures/fig5-3.csv) |

図4-2・図4-3・図4-4・図4-5 は、画像ではなく、本文の中の文字の枠です（本文 4.2 節）。

- 図5-1〜図5-3 は `code/analysis/make_figures.py` が本文の表の値から描いた物です。同じ命令で作り直せます。
- 図の中の字は線に直してあります。書体が無い環境でも同じ形で表示されます。
- 図3-7〜図3-9 は、佐賀県多久市「多久市　指定緊急避難場所一覧」（CC BY 4.0。出典は `eval-data/sources.csv`）を加工した見本 2（確証用の 38 問題の 1 つ。公開リポジトリの P35）を、v4.11 の画面で 1 回点検した時の写しです。画面の全体の写しは [demo/README.md](../demo/README.md#画面の写し) にあります。
- 図3-2 は架空の見本の表です。
