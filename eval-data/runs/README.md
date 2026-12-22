# eval-data/runs/ — 各モデルの実行の結果

確証用の組で、各モデル・各条件（腕）を回した結果の置き場です。回した台本と腕の表は `code/harness-v4/` にあります。

| file | 中身 |
|---|---|
| `per-problem/COUNT-21x12.tsv` | 公開の 21 問題（`eval-data/problems/fin-in-A.jsonl`）のそれぞれについて、12 腕の結果を数えた表 |
| `per-problem/COUNT-caf5a2bb9632.tsv`・`per-problem/CELLS-caf5a2bb9632.tsv` | デモの見本に使った 1 問題の、12 腕の数えと、セルごとの結果 |

これらは 1 問題ごとの値で、本論文の表の値（事前登録で決めた数え方で、全部の問題を合わせた値）とは別の物です。各腕に渡した指示の文・返った文の全部は、今はここにありません。
