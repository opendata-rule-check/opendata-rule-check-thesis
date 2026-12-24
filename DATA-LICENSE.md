# データと文章の利用の条件

## この置き場で作った物

この置き場の文章（本論文・付録・説明）・図・表、規則 v4 の表、評価の問題の正解（湖南市の 1 問題を除く。下の表）、実行の結果などのデータのうち、この研究で作った物は、クリエイティブ・コモンズ 表示 4.0 国際（CC BY 4.0, https://creativecommons.org/licenses/by/4.0/deed.ja ）で公開します。利用する時は「opendata-rule-check」の名と、この置き場の URL を表示してください。

プログラム（`code/`・`demo/` の台本など）は MIT License です（`LICENSE`）。

## 他の人が作った物

| 物 | 元 | 条件 |
|---|---|---|
| 評価の問題の表（`eval-data/problems/`） | 各地方公共団体が公開した表。公開元・データセットの名・URL・ライセンスと、問題ごとの出典の文は `eval-data/sources.csv`。ページで確かめた条件の記録は `eval-data/license-checks.csv` | 元の表のライセンス（CC BY 4.0・CC BY 2.1 日本・CC BY・公共データ利用規約（第1.0版）。次の行の 1 問題だけは ODC-By 1.0）。この研究で行と列を選び、誤りを差し込む加工をしています。元の公開元が作った物ではありません |
| 湖南市の表から作った 1 問題（P21・`S-a363217343f8-00`）の表と正解（`eval-data/problems/`・`eval-data/answers/` のこの id の行）と、`eval-data/runs/` の P21 の記録の中の表の値 | 湖南市「指定緊急避難場所一覧」（https://data.bodik.jp/dataset/252115_evacuation_space ） | Open Data Commons Attribution License v1.0（ODC-By 1.0, https://opendatacommons.org/licenses/by/1-0/ ）。この研究で行と列を選び、誤りを差し込む加工をしました。加工した表と正解も ODC-By 1.0 で公開します（CC BY 4.0 ではありません）。元の公開元が作った物ではありません |
| デモの見本の候補の 4 表の正解（`demo/sample-candidates/samples-answers.tsv` の値） | 岡崎市・中札内村・多久市・東御市が公開した指定緊急避難場所の表。公開元・URL・出典の文は `eval-data/sources.csv` の `S-cd0525ac5474-00`・`S-0f655c19e119-00`・`S-dc02a795a19a-00`・`S-7c8c2ae40715-00` の行 | CC BY 4.0。この研究で行と列を選び、住所などの一部を直し、誤りを差し込む加工をしています。元の公開元が作った物ではありません |
| 国の定義書の写し（`demo/research/opendata-survey/guidelines/`・`code/harness-v4/research/opendata-survey/guidelines/` など）と、国の文書の規則の表（`rules/rule-table-v4/national-rules.csv`） | デジタル庁ほか国の機関の公開文書。各行に発行元・文書・版を書いています | 各文書の利用規約（政府標準利用規約（第2.0版）・公共データ利用規約（第1.0版）など） |
