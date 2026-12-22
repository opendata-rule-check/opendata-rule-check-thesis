# rules/ — 規則・ハーネス・指示の文

卒業論文で、LLM に表の誤りを見つけて直させる時に使った規則 v4 の表・ハーネス v4 の手順・各条件の指示の文（プロンプト）を、読む人向けに整理したものです。中身は最後の版（v4）で、本論文の確証用の組で回した版です。値と字は、元の file と同じです。この置き場のために替えたのは、確定ルールの表の作業の印の 2 列だけです（下の「作り方」）。

## 何がどこにあるか

| 置き場 | 中身 | 本論文 |
|---|---|---|
| `rule-table-v4/rules-v4.md` | 規則 v4 の説明。LLM に渡す指示の文（v1・v2・v4 の差つき）と、決まりの表の組み方 | 4.4 節（規則の文の版 v4） |
| `rule-table-v4/confirmed-rules-v4.csv` | 確定ルールの表 v4（国の文書どうしが食い違う所などの決め。拠り所の物差しと海外の規則の略号つき） | 4.4 節・付録 K.5.2・付録 L.3 |
| `rule-table-v4/common-rules-v4.csv` | 共通の決まり（指示の `[C1]`〜）の全部の行。拠る国の文書・版・文書の中の位置つき | 4.4 節・付録 K.5.1 |
| `rule-table-v4/item-rules-v4.csv` | 定義書の項目の決まり（指示の `[R1]`〜）の全部の行。様式（データの種類）ごと | 4.4 節・付録 K.5.1 |
| `rule-table-v4/national-rules.csv` | 国の文書の規則の表（107 件）。決まりの番号から、発行元・文書・版・原本・文書の中の位置・水準をたどれる | 付録 K.5.1・付録 L.3.1 |
| `harness-v4/harness-v4.md` | ハーネス v4 の段ごとの流れ（検査プログラム R → 値を決める段 → LLM → 後の計算 → 門）と、各段の設定・部品の hash | 4.4 節・5.3 節・付録 Q |
| `harness-v4/r-v1-replacements.csv` | 検査プログラム R の段階 2 の版（v1）の置き換え 36 個（照合の道具の番号・拠る決まり・出どころ） | 付録 P.2.3（型 R） |
| `prompts/README.md` | 3 つの主の条件（表だけ・表＋規則 v4・表＋ハーネス v4）の指示の文の形 | 4.3 節・4.4 節 |
| `prompts/example-*.txt` | 3 つの条件の指示の文の例（デモの架空の見本の表で組んだ物） | 4.3 節 |

読む順の例: `prompts/README.md` で何を渡したかを見る → `rule-table-v4/rules-v4.md` で決まりの中身を見る → `harness-v4/harness-v4.md` でハーネスの段を見る。

## 本論文の名との対応

| 本論文の名 | ここでの名 |
|---|---|
| 規則の文（規則 v4） | 指示の文（抑えの文）＋決まりの表。`rule-table-v4/` |
| 検査プログラム R（R の v4） | `harness-v4/harness-v4.md` の段 1・段 2 |
| ハーネス（ハーネス v4・全部入り v4） | `harness-v4/harness-v4.md` の段 1〜段 5 |
| 表だけ（道具なし） | 指示の名 L0 |
| 表＋規則（改善後の版・道具なし） | 指示の名 L3P-r4 |
| 表＋ハーネス（改善後の版） | 指示の名 L3P-r4-full |
| 照合の道具（見方 f） | 段 1 で表を照らす道具（付録 K.5.3） |

本論文の 6.1.6 節と付録 P.5.6 の「書き方の決まり」は、結果を書く時の決まりで、ここの規則とは別の物です。

## demo/ との関係

| ここの file | demo/ の file |
|---|---|
| `rule-table-v4/national-rules.csv` | `demo/research/opendata-survey/guidelines/rules.csv` と同じ物 |
| `rule-table-v4/item-rules-v4.csv` | `demo/research/opendata-survey/guidelines/schemas/*.csv`（定義書の項目の表）と `_datasets.csv` から、規則 v4 の形に組んだ物。各行の「定義書の表」の列が元の file です |
| `rule-table-v4/confirmed-rules-v4.csv` | `demo/research/investigations/2026-10-21-synthetic-eval-design/data/l3p-rules.csv` の v4 の版。demo/ の file は段階 2 の版（v1）で、`basis`・`source` の列を空にしてあります。`sentence` の列で v1 から v4 で替えたのは 2 行です（`rules-v4.md` §2.4） |
| `harness-v4/r-v1-replacements.csv` | demo/ の R の v1 の台本（`demo/research/investigations/2026-10-21-synthetic-eval-design/scripts/` の rule_fix）の置き換えの一覧 |
| `prompts/example-*.txt` | `demo/samples/evac-kakuu.csv`（架空の見本の表）で組んだ物 |

demo/ のアプリは、段階 2 の版の指示（表だけ・表＋規則 v1 ほか）で動きます。規則 v4・R v4・ハーネス v4 の台本は demo/ に入っていません。v4 の中身は、このフォルダの説明と表で示します。

## 作り方

- `confirmed-rules-v4.csv`: この表は登録した規則の表と同じ中身で、作業の印の 2 列（`basis` の内部の印・`source`）だけ外したものです。
- `common-rules-v4.csv`・`item-rules-v4.csv`・`prompts/example-*.txt`・`rule-table-v4/rules-v4.md` の指示の文は、指示の文を組む元のプログラムの関数を呼んで書き出しました。手で写していません。`prompts/example-*.txt` の決まりの 26 行は、どれも `common-rules-v4.csv`・`item-rules-v4.csv` の行と一字一句同じであることを照らしました。
- ハーネスの段の説明は、各段のプログラムの説明と設定の file から書きました。設定の値は元の file のとおりです。

## ここに入れていない物

- 評価のデータ（問題の表・正解・各モデルの実行の結果）は `eval-data/` にあります。ここには評価の問題も正解も入っていません。
- プログラムの本体（指示を組む台本・R・後の計算・門）は入れていません。部品の hash は `harness-v4/harness-v4.md` にあります。
- クローズドモデルが自分で調べる条件・計算の道具を足した条件の指示と、改善前の版（v1・v2）のハーネスの指示は入れていません（`prompts/README.md`）。
- 確定ルールを決めた研究の内部の記録は、公開していません（`confirmed-rules-v4.csv` の `source` 列は空です）。
