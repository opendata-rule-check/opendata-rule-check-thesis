# figures/ — 本論文の図

本論文の本文（`thesis/honbun.md`）と概要（`thesis/gaiyou.md`）が使う図の全部（18 枚）です。図の番号は組み上げた後に振り直したので、file の名の数字と図の番号が違う物があります。図の番号は次の表で引いてください。

| 図の番号 | file | 中身 | 節 | 元の数 |
|---|---|---|---|---|
| 図3-1 | [fig3-1.svg](fig3-1.svg) | 研究の全体の流れ | 3 章の頭 | — |
| 図3-2 | [fig3-2.svg](fig3-2.svg) | 入力と出力の例（架空の見本の表） | 3.1.2 | — |
| 図3-3 | [fig3-3.svg](fig3-3.svg) | データの分割 | 3.1.4 | — |
| 図3-4 | [fig3-4.svg](fig3-4.svg) | 規則 v4 の構成 | 3.3.3 | — |
| 図3-5 | [fig3-5.svg](fig3-5.svg) | ハーネス v4 の流れ | 3.4.1 | — |
| 図3-6 | [fig3-6.svg](fig3-6.svg) | 点検システムの構成 | 3.5.1 | — |
| 図3-7 | [fig3-7.svg](fig3-7.svg) | 最初の画面 | 3.5.2 | — |
| 図3-8 | [fig3-8-real-settings.svg](fig3-8-real-settings.svg) | 詳細設定で Gemma 4 E4B とハーネス v4 を選んだ画面 | 3.5.2 | — |
| 図3-9 | [fig3-9-real-running.svg](fig3-9-real-running.svg) | Gemma 4 E4B を実際に実行している画面 | 3.5.2 | — |
| 図3-10 | [fig3-10-real-result-g.svg](fig3-10-real-result-g.svg) | Gemma 4 E4B とハーネス v4 で点検した結果の画面 | 3.5.2 | — |
| 図3-11 | [fig3-11.svg](fig3-11.svg) | 修正候補ごとに扱いを選ぶ画面 | 3.5.2 | — |
| 図3-12 | [fig3-12-real-result-sonnet.svg](fig3-12-real-result-sonnet.svg) | Claude Sonnet 5.5 とハーネス v4 で点検した結果の画面 | 3.5.2 | — |
| 図4-1 | [fig4-5.svg](fig4-5.svg) | 確証用データでの実験の流れ | 4 章の頭 | — |
| 図4-5 | [fig4-4.svg](fig4-4.svg) | 正解の数え方 | 4.5 | — |
| 図5-1 | [fig5-1-r3.svg](fig5-1-r3.svg) | モデルと条件ごとの総合 F1 値 | 5.1 | [results/figures/fig5-1.csv](../results/figures/fig5-1.csv) |
| 図5-2 | [fig5-2.svg](fig5-2.svg) | Sonnet の各条件との差 | 5.2 | [results/figures/fig5-2.csv](../results/figures/fig5-2.csv) |
| 図5-3 | [fig5-3.svg](fig5-3.svg) | 条件の並びと総合 F1 値 | 5.4 | [results/figures/fig5-3.csv](../results/figures/fig5-3.csv) |
| 図5-4 | [fig5-4.svg](fig5-4.svg) | ハーネスと以前のハーネスとの差 | 5.4 | [results/figures/fig5-4.csv](../results/figures/fig5-4.csv) |

図4-2〜図4-4 はプロンプトの全文で、画像ではなく本文の中の文字の枠です（本文 4.2 節）。

- 図5-1〜図5-4 は `code/analysis/make_figures.py` が本文の表の値から描いた物です。同じ命令で作り直せます。
- 図の中の字は線に直してあります。書体が無い環境でも同じ形で表示されます。
- 図3-7 と図3-11 は架空の避難場所の見本の表、図3-8〜図3-10 と図3-12 は福岡県みやま市の指定緊急避難場所の表（CC BY 4.0。出典は `eval-data/sources.csv`）を加工した問題で撮った画面です。`demo/screenshots/` に同じ画像があります。
