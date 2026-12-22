# appendix/data/ — 付録の表の元のデータ

付録の表と数の元のデータを、付録の字ごとに置いています。どの file も、付録に書いた数と照らして、合うことを確かめてから置きました。

| file | 付録の箇所 | 行 | 照らした数 |
|---|---|---:|---:|
| [A/A-1-defect-catalog.csv](A/A-1-defect-catalog.csv) | 表A-1（代表例の file 名つき） | 31 | 311 |
| [C/C-1-first-trial-24runs.csv](C/C-1-first-trial-24runs.csv) | C.1（最初の試験の 24 回） | 24 | 4 |
| [H/H-1-licenses-by-source.csv](H/H-1-licenses-by-source.csv) | 表H-1（公開の場所ごと・ライセンスの分類ごと） | 1,193 | 6 |
| [H/H-licenses-by-organization.csv](H/H-licenses-by-organization.csv) | 別表（団体ごと） | 1,446 | 2 |
| [J/J-1-address-3runs.csv](J/J-1-address-3runs.csv) | 表J-1 | 6 | 18 |
| [J/J-2-table-20rows.csv](J/J-2-table-20rows.csv) | 表J-2（150 回の 1 回ごと） | 150 | 18 |
| [J/J-3-J-4-set1-questions.csv](J/J-3-J-4-set1-questions.csv) | 表J-3・表J-4 の種の組1（1 問ごと） | 1,279 | 18 |
| [J/J-4-set2-questions.csv](J/J-4-set2-questions.csv) | 表J-4 の種の組2（1 問ごと。種の組1 は J-3 の file） | 600 | 4 |
| [J/J-5-rule-prompts.csv](J/J-5-rule-prompts.csv) | 表J-5 の上の 4 行（1 回ごと） | 140 | 16 |
| [J/J-9-temperature-30seeds.csv](J/J-9-temperature-30seeds.csv) | J.9 節（30 の種） | 30 | 4 |
| [K/K-10-sample1-judgments.csv](K/K-10-sample1-judgments.csv) | 表K-10（1 回目の見本 295） | 295 | 15 |
| [K/K-3-files.csv](K/K-3-files.csv) | 表K-3 | 7 | 14 |
| [K/K-4-summary-by-confidence.csv](K/K-4-summary-by-confidence.csv) | 確度ごとのまとめ | 6 | 3 |
| [K/K-4-violations-by-confidence.csv](K/K-4-violations-by-confidence.csv) | 表K-4（全部の違反の種類） | 47 | 3 |
| [K/K-5-views.csv](K/K-5-views.csv) | 表K-5 | 9 | 18 |
| [K/K-6-by-organization-type.csv](K/K-6-by-organization-type.csv) | 表K-6 | 9 | 24 |
| [K/K-7-K-8-document-tables.csv](K/K-7-K-8-document-tables.csv) | 表K-7・表K-8（200 の表の 1 つずつ） | 200 | 5 |
| [K/K-8-6-population-files.csv](K/K-8-6-population-files.csv) | K.8.6 の人口の表 1,908 | 1,908 | 4 |
| [K/K-8-6-sample2-judgments.csv](K/K-8-6-sample2-judgments.csv) | K.8.6 の 2 回目の見本 125 | 125 | 5 |
| [K/K-9-repairable.csv](K/K-9-repairable.csv) | 表K-9 | 4 | 6 |
| [L/L-3-1-document-rules-107.csv](L/L-3-1-document-rules-107.csv) | L.3.1（文書の規則 107 件） | 107 | 7 |
| [L/L-3-1-item-rules-sample100.csv](L/L-3-1-item-rules-sample100.csv) | L.3.1（項目の規則の見本 100 件） | 100 | 4 |
| [L/L-3-2-conflicts-25.csv](L/L-3-2-conflicts-25.csv) | L.3.2（国の文書どうしの食い違い 25 件） | 25 | 2 |
| [M/M-1-licenses-by-source.csv](M/M-1-licenses-by-source.csv) | 表M-1（公開の場所ごと） | 90 | 6 |
| [M/M-2-declared-vs-majority.csv](M/M-2-declared-vs-majority.csv) | 表M-2 | 84 | 12 |
| [N/N-1-mutants-run1.csv](N/N-1-mutants-run1.csv) | 表N-1 の測定1（変異体 238） | 238 | 1 |
| [N/N-2-threshold-by-file.csv](N/N-2-threshold-by-file.csv) | 表N-2（ファイルごとの合否） | 71 | 3 |

行は見出しを除いた数です。「照らした数」は、付録の数のうち、この file から計算し直して一致を見た物の数です。実行の時刻・手元のファイルの置き場・判定の覚え書きの列は外しました。

## 欄の読み方

- 付録 J の 1 問・1 回ごとの表: `ctx` は渡した情報（`C0` 値と候補だけ・`E0` 同じ行のほかの列・`E-REN` は `E0` に連結表記を足した物・`E-ABR` は `E0` に台帳の照合を足した物）、`level`・`setting` は指示の種類、`think` は推論モード、`temp` は温度、`rep`・`repeat` は回、`shots` は例の組、`joint_p` は選んだ答えの確率です。`control` が `True` の行は、壊れの無い表（陰性対照）です。
- 付録 J の `hits` は挙げた壊れの数、`proposal_true` は直した値が正しい数、`n_findings` は指摘の数です。
- `J/J-5-rule-prompts.csv` には、壊れのある 20 問題のうち 5 問題に 2 回目の行（`repeat` が 2）があります。表J-5 は `repeat` が 1 の行だけを数えています。
- `J/J-3-J-4-set1-questions.csv`: 表J-3 は `part` が `H1` の行を数えています（推論モードの行もここに在ります）。`H2` にも同じ 50 問の行があります。
- `M/M-1-licenses-by-source.csv` と `K/K-6-by-organization-type.csv` には「合計」の行があります。足し上げる時は除いてください。
- `M/M-2-declared-vs-majority.csv`: 表M-2 の「比べた団体」は、欄を持つ公開の場所に無い団体、最も多いライセンスが同数の団体、すべて書いていない団体を除いた数です。
- 付録 K の `subset`: `all` はすべて、`high+medium`・`hm` は表の種類の確度が高・中のファイルです。`view` は付録 K の見方です（`f` が本論文の数え方）。
- `K/K-9-repairable.csv`（表K-9 は `scope` が `viol` の行）: `grp_none` 違反なし・`grp_A_only` 規則だけで直る・`grp_AB` 規則と LLM・`grp_C1_noC2` 外のデータが要る・`grp_C2` 正しい値がどこにも無い。
- `K/K-10-sample1-judgments.csv`・`K/K-8-6-sample2-judgments.csv` の `judgment`: `Y` 合う・`P` 近い・`N` 合わない・`U` 確かでない。
- `K/K-8-6-population-files.csv` の `判定` は、国の定義書の必須の 41 項目のうち、列の名では見つからなかった項目の中身が、ファイルの中に在るかで分けた物です。`形が違うだけ` は全部の中身がファイルの中に在る（書き方か並べ方が違う）、`本当に無い` は中身がファイルの中のどこにも無い項目が 1 つ以上ある、`決められない` はどちらとも決められないファイルです。`本当に無い` は、人口の値が無いという意味ではありません。487 のうち 439 は年齢の区切りの無い町丁別の人口と世帯数の表（`形の型` が `年齢なし`）、17（江別市・常総市・豊岡市・有田川町）は調査の時点だけがファイルの中に無い表で、17 のうち 15 はファイルの名に日付があります。
- `K/K-7-K-8-document-tables.csv`: `header_eq` 見出しの行が合う・`cols_eq` 列数が合う・`exact` すべてのセルが合う。`visual` はページの画像と見比べた判定で、`A` 表で列・見出し・値が正しい・`B` 表で値の列は揃うが形が崩れる・`C` 原本では表でない・`D` 表だが崩れる。
- `N/N-1-mutants-run1.csv` の `outcome`: `killed` は試験が検出した変異体、`survived` は検出しなかった変異体です。

## ここに無い物

- 付録 B の比べの全表は、付録の本文の表B-1 がすべてです。付録 I の表の元（事前登録の文書の本体）は、まだ置いていません。
- 付録 J の表J-5 の最後の行、付録 N の表N-1 の測定2、付録 P の表の元のデータは置いていません。`K/K-5-views.csv` には、表K-5 の `f` の 10月16日の 2 つの数（16,895 と 58,165）の行がありません。
