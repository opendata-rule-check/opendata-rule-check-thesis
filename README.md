# 自治体オープンデータの表の誤りの検出と修正において、オープンな大規模言語モデルは自作のハーネスによってクローズドなモデルにどこまで近づけるか

> 版 v0.90.3（2026-12-22）

- 頁で見る（GitHub Pages）: https://opendata-rule-check.github.io/opendata-rule-check-thesis/
- 論文の本文: [thesis/honbun.md](thesis/honbun.md)・概要: [thesis/gaiyou.md](thesis/gaiyou.md)・参考文献: [thesis/references.md](thesis/references.md)
- 結果のダッシュボード: [docs/dashboard/index.html](docs/dashboard/index.html)（頁で見るときは上の Pages から）
- デモ（表の点検の試用の画面）: [demo/README.md](demo/README.md)
- 規則（規則 v4 の表・ハーネス v4 の手順・プロンプト）: [rules/README.md](rules/README.md)
- ハーネス v4 の本体（部品・腕の表・走りと採点の台本）: [code/harness-v4/README.md](code/harness-v4/README.md)
- 評価のデータ（問題の表・正解・出典）: [eval-data/README.md](eval-data/README.md)
- 付録（v0.89.0 の付録の全文と本文の詳細）: [appendix/README.md](appendix/README.md)

## 研究の目的

本文 1.3節「目的と研究課題」の写しです。

本研究の目的は 3 つである。第一は、4 層の国の規則を一つの規則表にまとめ、原文と照合し、文書どうしの食い違いの扱いを確定することである。第二は、オープンモデル（Gemma 4 E4B、その LoRA による追加学習版、Qwen4-35B-A3B）が自治体の表の誤りを見つけて正しい値に直せる程度を測ることである。第三は、検査プログラム・規則の文・LLM を組み合わせた自作の点検の仕組み（以下、ハーネス）を加えたオープンモデルが、同じ課題と指標でクローズドモデル（Claude Sonnet 5.5）にどこまで近づくかを明らかにすることである。

この目的を、表1-1 の 4 つの研究課題として確かめる。

表1-1 研究課題

| 研究課題 | 問い |
|---|---|
| 1 | ハーネスを加えたオープンモデルは、クローズドモデルに表のみを渡した条件（Web で自ら調べさせる条件を含む）と表と規則を渡した条件（計算の道具や自ら調べる道具を併せた条件を含む）の各条件に、修正まで含めた指標でどこまで近づくか。条件によってはより高くなるか |
| 2 | 何も加えない場合・規則の文を加えた場合・ハーネスを加えた場合の順に成績が高くなるか。この順はクローズドモデルでも成り立つか |
| 3 | ハーネスのどの部品がどれだけ効くか（探索） |
| 4 | ハーネスは、決められない値を作ってしまう誤りと誤った修正を減らすか |

研究課題 1 で「より高い」と結論するのは、事前登録した検定で、同じオープンモデルがクローズドモデルの比較対象の全条件より高いと判定された場合だけである。あわせて、総合 F1 値（4.5節）が「ほぼ 100%」の基準（点推定 0.95 以上かつ 95% 信頼区間の下限 0.90 以上）に届くかを確かめる。規則とハーネスは開発用データと検証用データで改善して v4 で固定し、比較は固定の後に一度だけ開いた確証用データで行った（3.1.4節）。確証用データの誤りは開発用データと同じ作り方で入れたので、結論はこの範囲に限られる。

## 中身の地図

| 場所 | 中身 |
|---|---|
| `thesis/honbun.md` | 卒業論文の本文（v0.90.3）。詳細なデータ・code・指示の文は、この repo の各 dir にある |
| `thesis/gaiyou.md` | 本文と同じ版の概要（箇条の形） |
| `thesis/references.md` | 参考文献（本文の [n] に対応） |
| `docs/index.html` | GitHub Pages の入口 |
| `docs/dashboard/index.html` | 結果のダッシュボード（開けた値だけ。まだ開けていない条件の値は載せていません） |
| `demo/` | デモの画面（偽の結果の束と架空の見本の表で動く形）と使い方 |
| `rules/` | 規則 v4 の表・ハーネス v4 の手順・プロンプト（読む人向けの説明 README つき） |
| `code/harness-v4/` | ハーネス v4 の部品・腕の表（モデル × 条件の設定）・走りと採点の台本（確証用の組で回した時の版）。Sonnet に道具を渡した条件の指示の例は `code/harness-v4/prompts-sonnet-tools/` |
| `code/eval-data/`・`code/analysis/`・`code/national-check/` | 評価の問題を作った台本・表と図の値を計算した台本・全国の照合の道具の置き場 |
| `eval-data/` | 確証用の組の問題の表（21 問題・420 行）・正解（42 か所）・38 問題の元の表の出典（`sources.csv`） |
| `results/`・`registration/` | 本論文の表と図の元の数の置き場・事前登録の公開用の要約 |
| `appendix/` | 卒業論文 v0.89.0 の付録 A〜Q の全文と、本文の詳細（S 限界の全項・T 改善の経過） |

## 卒論の節と置き場

| 本論文の箇所 | 中身 | この置き場 |
|---|---|---|
| 本文・概要 | 卒業論文の本文と概要 | `thesis/` |
| 結果の一覧 | 結果のダッシュボード | `docs/dashboard/`（GitHub Pages） |
| 規則 v4 | 規則 v4 の表（確定ルール・共通の決まり・項目の決まり・国の文書の規則） | `rules/rule-table-v4/` |
| 指示の文 | 各条件で LLM に渡した指示の文の形と例 | `rules/prompts/` |
| ハーネス v4 | 段ごとの流れと設定・部品の md5 | `rules/harness-v4/` |
| ハーネス v4 の本体 | 部品・腕の表・走りと採点の台本（回した時の版） | `code/harness-v4/` |
| 評価のデータ | 確証用の組の問題の表・正解・元の表の出典 | `eval-data/` |
| 各モデルの実行の結果 | 渡した指示・返った文・採点の記録 | `eval-data/runs/` |
| 評価の問題の作り方 | 問題を作った台本 | `code/eval-data/` |
| 表と図の値 | 本論文の表と図の元の数と、それを計算した台本 | `results/`・`code/analysis/` |
| 事前登録 | 事前登録の公開用の要約（登録した中身・3 つの時点・外れの置き場） | `registration/` |
| 全国の照合 | 国の規則で照らす道具 | `code/national-check/` |
| 実演のアプリ | 動かせる一式・説明・見本・画面の撮り | `demo/` |
| 付録・本文の詳細 | v0.89.0 の付録 A〜Q の全文と、v0.89.0 の本文の限界の全項（S）・改善の経過（T） | `appendix/` |

## 付録（v0.89.0）と、この置き場の場所

| 付録 | 題 | 本文 | 表の元のデータ |
|---|---|---|---|
| A | 欠陥カタログの全表 | `appendix/A-defect-catalog.md` | `appendix/data/A/` |
| B | 海外の行政データ公開実務・標準・ツール・学術研究の比べの全表 | `appendix/B-overseas-comparison.md` | `appendix/data/B/` |
| C | 再現の手順と自作のプログラムの名前と役割 | `appendix/C-reproduction.md` | `appendix/data/C/` |
| H | 集めたデータの参照元とライセンス | `appendix/H-data-sources-licenses.md` | `appendix/data/H/` |
| I | 事前登録で固めた値と、登録からの外れ | `appendix/I-registration-deviations.md` | `registration/` |
| J | 予備の測定 | `appendix/J-preliminary-measurements.md` | `appendix/data/J/` |
| K | 全国の公開データの目録・収集・仕分けと、国の規則での照合 | `appendix/K-national-survey.md` | `appendix/data/K/` |
| L | 規則の確かめと、国の文書どうしの食い違い | `appendix/L-rule-verification.md` | `rules/rule-table-v4/`・`appendix/data/L/` |
| M | ライセンスと利用規約の分析 | `appendix/M-license-analysis.md` | `appendix/data/M/` |
| N | 取り込みの段の受入基準とその強さ | `appendix/N-acceptance-criteria.md` | `appendix/data/N/` |
| O | 実演のアプリ | `appendix/O-demo-app.md` | `demo/` |
| P | 段階1・段階2 の方法の細目 | `appendix/P-methods-stage1-2.md` | `appendix/data/P/` |
| Q | 凍結と再現の条件 | `appendix/Q-freeze-reproduction.md` | `code/harness-v4/`・`registration/`・`eval-data/` |
| S | 限界の全項（v0.89.0 の本文 7.3・7.4 節） | `appendix/S-limitations-full.md` | — |
| T | 改善の経過（v0.89.0 の本文 6.2 節） | `appendix/T-improvement-history.md` | — |
## 版と日付

| 物 | 版 | 日付 |
|---|---|---|
| 論文（本文・概要） | v0.90.3 | 2026-12-22 |
| ダッシュボード | v89 | 2026-12-22 |
| デモ | v4.9 | 2026-12-22 |

結論は、改善に用いた評価の組と同じ作りの誤りの範囲に限ります。

## データの出典と使用の条件

- 評価のデータ（`eval-data/problems/`）には、地方公共団体が公開した表から作った問題が入っています（公開元・データセットの名・URL・ライセンスは `eval-data/sources.csv`）。デモの見本の表（`demo/samples/`）は `eval-data/problems/` の問題から取った。
- 研究では、全国の地方公共団体と国が公開するオープンデータを用いました（出典: 各地方公共団体・国のオープンデータ）。各データの利用の条件は、それぞれの公開元の利用規約（公共データ利用規約（第1.0版）・政府標準利用規約（第2.0版）・クリエイティブ・コモンズ 表示 4.0 国際 など）によります。利用規約と置き場の一覧は参考文献 [52]〜[56]・[129]〜[136] に挙げています。
- 論文・ダッシュボードに出てくる数は、これらのデータをもとに作った評価の組の上で行った実験の結果です。
- この置き場のプログラムは MIT License（`LICENSE`）です。この研究で作った文章・表・データは CC BY 4.0、他の人が作った物は元の条件によります（`DATA-LICENSE.md`）。
