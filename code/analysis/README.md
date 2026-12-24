# code/analysis/ — 採点・信頼区間・検定・表と図のプログラム

本論文の第5章の表と図の値を、この置き場の記録だけから計算し直すプログラムです。1〜6 は標準の python（3.10 以上）だけで動きます。7 は `requests` も要ります（`python3 -m pip install requests`）。repo の根で実行してください。

| 順 | 命令 | すること | 入力 |
|---|---|---|---|
| 1 | `python3 code/analysis/score_answers.py` | 返った文を正解と照らして採点し、`results/scores/` の同じ問題の行と照らす。送った文の md5 も照らす | `eval-data/`（表を公開できる 37 問題） |
| 2 | `python3 code/analysis/recount.py` | 採点の記録から、比較 86 本（点推定・95% 信頼区間・p）と仮説 34 本（補正・判定）を計算し、記録の値と照らす | `results/scores/`（38 問題） |
| 3 | `python3 code/analysis/tables.py` | 表と図の値を採点の記録から作り、`results/` の表と、本論文（`thesis/honbun.md`）の表5-1〜表5-8・表4-6 と 5.4 節などの文の数に照らす | `results/`・`eval-data/` |
| 4 | `python3 code/analysis/sensitivity_id_blank.py` | ID が空の誤り 7 個の扱いを替えた時の値を数え、`results/sensitivity/` の記録と照らす（結果を見た後の数えで、判定には使わない） | `results/` |
| 5 | `python3 code/analysis/make_figures.py thesis/honbun.md <出力の dir>` | 図5-1〜図5-3 を描く（rsvg-convert が要る） | `thesis/honbun.md` |
| 6 | `python3 code/analysis/make_dashboard.py --out docs/dashboard/index.html` | 結果のダッシュボードを作る。3 と同じ照らしをして、違えば止まる | `thesis/honbun.md`・`results/` |
| 7 | `python3 code/analysis/check_harness.py` | ハーネスのプログラム（`code/harness-v4/`）を公開の 37 問題で実行し、実験の時の記録と照らす。モデルは呼ばない（約 1 分） | `code/harness-v4/`・`eval-data/`・`results/` |

1〜4 と 7 は、全部一致すると終わりの値が 0、1 つでも違うと 1 になります。

3 は、本論文の表の列と行を、位置ではなく見出しと名で引きます。照らし方を決めていない列や行があれば、違いとして名を出して止まります。理由の分かっている違い（表5-5 の 2 つ）は、理由と一緒に毎回表示します。表と図の番号は `tables.py` の頭の `NUMBER`・`FIGURE` にあります。

## 集計に使ったプログラムとの関係

本論文の値は、別々に作った 2 つのプログラムで集計し、出力が一致することを確かめた物です（本論文 3.3.4 節）。採点の部品は `code/harness-v4/score/` にあります。`recount.py` は、その集計の定義に合わせて、公開した記録だけで動くように書き直した物です。集計のプログラムの出力（`results/comparisons.json`）と、点推定・区間の端・p の全部が、小数第 6 位まで一致します。

38 問題のうち 1 問題（北本市）は、元の表の再配布の条件を確かめられないので、返った文を公開していません（`eval-data/README.md`）。1 と 7 は 37 問題、2〜4 は 38 問題の全部が対象です。
