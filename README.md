# 自治体オープンデータの表の誤りの検出と修正において、オープンな大規模言語モデルは自作のハーネスによってクローズドなモデルにどこまで近づけるか

卒業論文 v0.91.0（2026-12-25）の本文と、その規則・プログラム・プロンプト・評価データ・結果の置き場です。

- 論文: [本文](thesis/honbun.md)・[概要](thesis/gaiyou.md)・[参考文献](thesis/references.md)
- 結果を図と表で見る: [結果のダッシュボード](https://opendata-rule-check.github.io/opendata-rule-check-thesis/dashboard/)
- 1 つの問題を、送った文・返った答え・採点・論文の表の値までたどる: [eval-data/runs/example-P27.md](eval-data/runs/example-P27.md)
- 結果を計算し直す: 下の「[結果を計算し直す](#結果を計算し直す)」
- 表の点検を画面で試す: [demo/README.md](demo/README.md)

## 研究の目的

（本文 1.3 節から）

本研究の目的は、手元の計算機で動くオープンモデルが、自作の点検の仕組み（以下、ハーネス）によって、クローズドモデルにどこまで近づくかを明らかにすることである。ハーネスは、検査プログラム、規則の文、LLM を組み合わせる。オープンモデルには Gemma 4 E4B、これに LoRA（元の重みを替えず、少数の重みを足して学習する方法）で追加の学習をした版、Qwen4-35B-A3B を、クローズドモデルには Claude Sonnet 5.5（以下、Sonnet）を用い、表の誤りを見つけて正しく直す同じ課題で比べた。成績は、誤りを指して正しく直せたかを数える総合 F1 値（4.5節）で測る。研究課題を表1-1 に示す。

表1-1 研究課題

| 研究課題 | 問い |
|---|---|
| 1 | ハーネスを加えたオープンモデルは Sonnet の各条件にどこまで近づくか。各条件より高いか |
| 2 | 表のみ、表＋規則、表＋ハーネスの順に総合 F1 値が高くなるか。Sonnet でも成り立つか |
| 3 | ハーネスのどの部品がどれだけ効くか（探索） |
| 4 | ハーネスは、値が決まらない誤りに値を作ることと、誤った値に直すことを減らすか（探索） |

注: 「表のみ」は表だけを、「表＋規則」は表と規則の文を、「表＋ハーネス」はさらに検査プログラムの結果を LLM に渡す条件である（3.2節）。「探索」は検定せず値と信頼区間を示す。4 の仮説は判定から外した（4.6.3節）。

## 主な結果

（本文の要旨から。総合 F1 値は、誤りのセルを指して正しい値に直した場合と、修正値の決まらない誤りで判断を保留した場合だけを正解とする F1 値です）

規則で決まる誤りは検査プログラムが直し、残る誤りの一部を LLM が補った。誤り 76 個のうち検査プログラムだけで 63 個を誤検出なしで正しく扱い、LLM を加えると Sonnet は 69 個（誤検出 8）、オープンモデルの Qwen4-35B-A3B は 68 個（同 3）、Gemma 4 E4B は 64 個（同 1）、その追加学習（LoRA）版は 63 個（同 0）になった。ハーネスの無い Sonnet は、表だけで 73 個（同 17）と最も多い。

総合 F1 値は検査プログラムだけで 0.869、ハーネスを加えた Gemma 4 E4B で 0.865（表だけ 0.210）、LoRA 版で 0.869、Qwen4-35B-A3B で 0.889、Sonnet で 0.868（同 0.864）である。ハーネスの値が表だけの Sonnet に近いのは誤検出が少ないためである。LLM で上がるとはいえない（差の 95% 信頼区間が 0 を含む。事後の探索）。ともにハーネスを加えた 3 モデルと Sonnet の差（−0.003〜+0.021）の区間も 0 を含むが、正誤の決まらない決定不能セルを除くと Gemma 4 E4B と LoRA 版の方が低い（区間 0 未満）。3 モデルの主要仮説（ハーネスの無い Sonnet の全条件より高い、0.95 に届く）に支持されたものは無い。

ハーネスを加えた Sonnet は、表と規則の文だけより 0.104 高い（95% 信頼区間 +0.041〜+0.170）。表だけとの差は +0.004（同 −0.070〜+0.090）である。

検査プログラムの値が高い一因は、その部品で評価データを作ったことである。結論は開発用の表と同じ作り方の誤りに限り、違う作り方や実データには広げない。その範囲では、規則で決まる誤りは検査プログラムで直し、LLM の答えは職員が確かめるとよい。

判定の語は、本論文では「支持された・支持されなかった・判定できない」、事前登録の文書と `results/` では「確か・確かとは言えない・判定できない」です。順に同じ意味です。

「規則 v4」「ハーネス v4」は、評価に用いた版の名で、本論文の「規則表」「ハーネス」と同じ物です。

## どこに何があるか

| 本論文 | 置き場 | 中身 |
|---|---|---|
| 全体 | [thesis/](thesis/) | 本文・概要・参考文献 |
| 全体 | [figures/](figures/README.md) | 本文と概要の図 |
| 3.3 節 | [rules/rule-table-v4/](rules/rule-table-v4/rules-v4.md) | 規則 v4 の全ての行（共通の決まり・項目の決まり・確定ルール）と、国の規則の一覧 |
| 3.4 節 | [rules/harness-v4/](rules/harness-v4/harness-v4.md) | ハーネス v4 の各処理の説明と設定 |
| 3.4 節・4.3 節 | [code/harness-v4/](code/harness-v4/README.md) | ハーネス v4 のプログラムと、実験を実行したプログラム・条件ごとの設定 |
| 3.5 節 | [demo/](demo/README.md) | 点検システム一式（v4.11）と見本の表。本文の図3-7〜図3-9 は、この版で撮った画面 |
| 4.2 節 | [rules/prompts/](rules/prompts/README.md) | 表のみ・表＋規則・表＋ハーネスのプロンプト |
| 4.2 節 | [code/harness-v4/prompts-sonnet-tools/](code/harness-v4/prompts-sonnet-tools/) | Sonnet に Web 検索か計算の道具を渡した 3 条件のプロンプト |
| 4.4 節 | [eval-data/](eval-data/README.md) | 確証用データ 38 問題のうち、元の表を再配布できる 37 問題の表と正解。元の表の出典は 38 問題の全部 |
| 4.4 節 | [code/eval-data/](code/eval-data/README.md) | 評価データを作ったプログラム |
| 4.6 節 | [registration/](registration/README.md) | 事前登録の要約 |
| 4.6 節 | [appendix/I-registration-deviations.md](appendix/I-registration-deviations.md) | 事前登録からの逸脱の全部 |
| 第5章 | [eval-data/runs/](eval-data/runs/README.md) | 公開の 37 問題での、送ったプロンプト・応答・検査プログラムの結果 |
| 第5章 | [results/](results/README.md) | 表と図の元の値と、38 問題の全部の採点の記録 |
| 6.2 節 | [results/sensitivity/](results/README.md#数え方を替えた時の値) | ID が空の誤りの扱いを替えた時の値（結果を見た後の数えで、判定には使わない） |
| 第5章 | [code/analysis/](code/analysis/README.md) | 信頼区間・検定・表と図の値を計算するプログラム |
| 6.3 節 | [appendix/S-limitations-full.md](appendix/S-limitations-full.md) | 限界の全項 |
| 3.1 節・付録 K | [code/national-check/](code/national-check/README.md) | 全国の公開データの表を国の規則で照らした道具の案内 |
| 2.1 節 | [appendix/B-overseas-comparison.md](appendix/B-overseas-comparison.md) | 海外の実務・標準・検査ツール・学術研究 28 件の比較の全表 |
| 3.1.1 節 | [appendix/A-defect-catalog.md](appendix/A-defect-catalog.md) | 欠陥カタログの全表 |
| 3.1.1 節 | [appendix/K-national-survey.md](appendix/K-national-survey.md) | 全国の公開データの照合の方法と内訳 |
| 3.2 節 | [appendix/T-improvement-history.md](appendix/T-improvement-history.md) | 規則とハーネスの改善の手順と各版の結果 |
| 3.3.1 節 | [appendix/L-rule-verification.md](appendix/L-rule-verification.md) | 国の文書の照合と、文書どうしの食い違い |
| 4.1 節 | [appendix/P-methods-stage1-2.md](appendix/P-methods-stage1-2.md) | モデルの候補の一覧と選び方 |
| 全体 | [appendix/](appendix/README.md) | 本文に入れなかった説明と表 |
| 全体 | [appendix/data/](appendix/data/README.md) | 付録の表の元のデータ |

次の物は、まだ置いていません。

- 事前登録の文書の本体とハッシュ値の表（`registration/` に置いたのは要約です）。ハッシュ値の一部は [appendix/Q-freeze-reproduction.md](appendix/Q-freeze-reproduction.md) にあります

確証用データの残りの 1 問題（北本市）は、表と正解を置かず、出典だけを載せています。元の資源のページが無くなり、利用条件を確かめられないためです。載せた範囲の説明は [eval-data/README.md](eval-data/README.md#載せた範囲) にあります。

## 結果を計算し直す

Python 3.10 以上で動きます。標準の部品だけを使います。この置き場の根で実行します。

```sh
python3 code/analysis/recount.py
python3 code/analysis/tables.py
```

| 命令 | すること |
|---|---|
| `python3 code/analysis/recount.py` | 採点の記録から、点推定・95% 信頼区間・p・判定を計算し、記録の値と照らす |
| `python3 code/analysis/tables.py` | 表と図の値を作り、本文の表の値と照らす |

どちらも、全部一致すると終了コードが 0、1 つでも違うと 1 になります。

ハーネスのプログラムを公開の 37 問題で実行し、実験の時の記録と照らすには、次の 1 行を打ちます。照らすのは、検査プログラムの指摘・組んだプロンプト・採否の判定の後の指摘・誤検出の分けです。モデルは呼びません。部品の 1 つが `requests` を使います（`python3 -m pip install requests`）。

```sh
python3 code/analysis/check_harness.py
```

## データの出典と利用の条件

- 評価データは、地方公共団体が公開した表から行と列を選び、誤りを差し込んだ物です。元の公開元が作った物ではありません。公開元・データセットの名・URL・ライセンスと、問題ごとの出典の文は [eval-data/sources.csv](eval-data/sources.csv) にあります。
- デモの見本 1・2 は、この評価データの問題です。ほかの見本（`demo/samples/evac-kakuu*.csv`）は架空の表です。
- 規則の表は、デジタル庁ほか国の機関の公開文書から作りました。
- 研究に用いたデータの参照元とライセンスは [appendix/H-data-sources-licenses.md](appendix/H-data-sources-licenses.md)、利用規約の分析は [appendix/M-license-analysis.md](appendix/M-license-analysis.md) にあります。
- この置き場のプログラムは MIT License（[LICENSE](LICENSE)）です。この研究で作った文章・表・データは CC BY 4.0 で、他の人が作った物は元の条件によります。湖南市の表から作った 1 問題（P21）は、表も正解も ODC-By 1.0 です（[DATA-LICENSE.md](DATA-LICENSE.md)）。
