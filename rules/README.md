# rules/ — 規則 v4・ハーネス v4・プロンプト

本論文の実験で LLM と検査プログラムに渡した規則 v4、ハーネス v4 の各処理の説明、各条件のプロンプトです。どれも、確証用データで実行した最終の版です。

## どこに何があるか

| 置き場 | 中身 | 本論文 |
|---|---|---|
| [rule-table-v4/rules-v4.md](rule-table-v4/rules-v4.md) | 規則 v4 の説明。LLM に渡す文と、規則の表の組み方 | 3.3 節 |
| [rule-table-v4/confirmed-rules-v4.csv](rule-table-v4/confirmed-rules-v4.csv) | 確定ルール（38 行）。国の文書どうしが食い違う所などの扱いと、その拠り所 | 3.3.2 節・3.3.5 節 |
| [rule-table-v4/common-rules-v4.csv](rule-table-v4/common-rules-v4.csv) | 共通の決まり（18 行）。プロンプトの `[C1]` から始まる行。国の文書・版・文書の中の位置つき | 3.3.3 節・3.3.5 節 |
| [rule-table-v4/item-rules-v4.csv](rule-table-v4/item-rules-v4.csv) | 項目の決まり（1,889 行）。プロンプトの `[R1]` から始まる行。様式ごと | 3.3.3 節・3.3.5 節 |
| [rule-table-v4/national-rules.csv](rule-table-v4/national-rules.csv) | 国の規則の一覧（107 件）。規則の番号から、発行元・文書・版・文書の中の位置・水準を引ける | 3.3.3 節 |
| [harness-v4/harness-v4.md](harness-v4/harness-v4.md) | ハーネス v4 の 5 つの処理の中身・設定・部品のハッシュ値 | 3.4 節 |
| [harness-v4/r-v1-replacements.csv](harness-v4/r-v1-replacements.csv) | 検査プログラムの、前の版の置き換え 36 個の一覧と根拠（ハーネス v4 での違いは harness-v4.md） | 3.4.2 節 |
| [prompts/README.md](prompts/README.md) | 表のみ・表＋規則・表＋ハーネスのプロンプトの全文と、架空の見本の表で組んだ例 3 つ | 4.2 節 |

`item-rules-v4.csv` は約 600 KB あり、GitHub の画面では表にならず、字のまま表示されます。画面の右上のダウンロードの印で取り出し、表計算ソフトで開いてください（文字コードは UTF-8）。見本の表に当たる行だけなら、[prompts/example-table-rules-v4.txt](prompts/example-table-rules-v4.txt) の「決まり:」の下で読めます。

何を LLM に渡したかを知るには、`prompts/README.md`、`rule-table-v4/rules-v4.md`、`harness-v4/harness-v4.md` の順に読むと分かります。

## 関係する置き場

- ハーネス v4 のプログラム: [code/harness-v4/](../code/harness-v4/README.md)。`demo/harness-v4/` には、デモが使う部品の写しがあります。
- Sonnet に Web 検索か計算の道具を渡した 3 条件のプロンプト: [code/harness-v4/prompts-sonnet-tools/](../code/harness-v4/prompts-sonnet-tools/README.md)
- 規則と原文の照合の結果: [appendix/L-rule-verification.md](../appendix/L-rule-verification.md)
- 国の規則の一覧の作り方と、食い違う時の優先の順番: [appendix/K-national-survey.md](../appendix/K-national-survey.md) の K.5
- 評価の問題と正解: [eval-data/](../eval-data/README.md)。この rules/ には入っていません。

## 作り方

- `common-rules-v4.csv`・`item-rules-v4.csv` と、プロンプトの例・文は、実験でプロンプトを組んだプログラムの関数を呼んで書き出しました。例の中の規則の 26 行は、2 つの csv の行と一字一句同じです。
- `item-rules-v4.csv` は、データ項目定義書を写した表（`demo/research/opendata-survey/guidelines/schemas/`）から組みました。各行の「定義書の表」の列が元の file です。
- `national-rules.csv` は `demo/research/opendata-survey/guidelines/rules.csv` と同じ物です。`DA-MRR-01` の行の `source_file` にある `02-thesis/municipal-opendata/…` は、作業していた時の置き場の名です。その文書の写しは、この repo に入れていません。
- `confirmed-rules-v4.csv` は、実験に用いた表から、`source` 列の中身と、`basis` 列の作業用の印だけを外した物です。
