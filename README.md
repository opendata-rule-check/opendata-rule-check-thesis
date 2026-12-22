# 自治体オープンデータの表の誤りの検出と修正において、オープンな大規模言語モデルは自作のハーネスによってクローズドなモデルにどこまで近づけるか

卒業論文 v0.90.3（2026-12-22）の本文と、その規則・プログラム・プロンプト・評価データ・結果の置き場です。

- 論文: [本文](thesis/honbun.md)・[概要](thesis/gaiyou.md)・[参考文献](thesis/references.md)
- 結果を図と表で見る: [結果のダッシュボード](https://opendata-rule-check.github.io/opendata-rule-check-thesis/dashboard/)
- 1 つの問題を、送った文・返った答え・採点・論文の表の値までたどる: [eval-data/runs/example-P27.md](eval-data/runs/example-P27.md)
- 結果を計算し直す: 下の「[結果を計算し直す](#結果を計算し直す)」
- 表の点検を画面で試す: [demo/README.md](demo/README.md)

## 研究の目的

（本文 1.3 節から）

本研究の目的は 3 つである。第一は、4 層の国の規則を一つの規則表にまとめ、原文と照合し、文書どうしの食い違いの扱いを確定することである。第二は、オープンモデル（Gemma 4 E4B、その LoRA による追加学習版、Qwen4-35B-A3B）が自治体の表の誤りを見つけて正しい値に直せる程度を測ることである。第三は、検査プログラム・規則の文・LLM を組み合わせた自作の点検の仕組み（以下、ハーネス）を加えたオープンモデルが、同じ課題と指標でクローズドモデル（Claude Sonnet 5.5）にどこまで近づくかを明らかにすることである。

この目的を、表1-1 の 4 つの研究課題として確かめる。

表1-1 研究課題

| 研究課題 | 問い |
|---|---|
| 1 | ハーネスを加えたオープンモデルは、クローズドモデルに表のみを渡した条件（Web で自ら調べさせる条件を含む）と表と規則を渡した条件（計算の道具や自ら調べる道具を併せた条件を含む）の各条件に、修正まで含めた指標でどこまで近づくか。条件によってはより高くなるか |
| 2 | 何も加えない場合・規則の文を加えた場合・ハーネスを加えた場合の順に成績が高くなるか。この順はクローズドモデルでも成り立つか |
| 3 | ハーネスのどの部品がどれだけ効くか（探索） |
| 4 | ハーネスは、決められない値を作ってしまう誤りと誤った修正を減らすか |

## 主な結果

（本文の要旨から。総合 F1 値は、誤りのセルを指して正しい値に直した場合と、修正値の決まらない誤りで判断を保留した場合だけを正解とする F1 値です）

ハーネス v4 を組んだときの総合 F1 値は、Gemma 4 E4B で 0.865、その LoRA 版で 0.869、Qwen4-35B-A3B で 0.889 であった。Gemma 4 E4B に表だけを渡したときは 0.210、規則の文を足したときは 0.177 であった。Claude Sonnet 5.5 の 6 つの条件の総合 F1 値は 0.735〜0.868 であった。3 つのオープンモデルの表＋ハーネスと、Sonnet で最も高い表＋ハーネスの条件との差は −0.003〜+0.021 であり、95% 信頼区間はいずれも 0 をまたいだ。事前登録した主要仮説の検定では、オープンモデルが Sonnet の全条件より高いことも、総合 F1 値が 0.95 の基準に届くことも「確か」とは判定されなかった。Sonnet 5.5 の中でも、ハーネス v4 を足すと規則の文だけの場合より総合 F1 値が高く（差 +0.104、95% 信頼区間 +0.041〜+0.170）、副次仮説の検定で「確か」と判定された。これらの結論は、評価データと同じ作り方で入れた誤りの範囲に限られる。あわせて、職員が表を読み込み、モデルを選んで点検から修正と保存までを一つの画面で行うシステムを作った。

## どこに何があるか

| 本論文 | 置き場 | 中身 |
|---|---|---|
| 全体 | [thesis/](thesis/) | 本文・概要・参考文献 |
| 全体 | [figures/](figures/README.md) | 本文と概要の図 |
| 3.3 節 | [rules/rule-table-v4/](rules/rule-table-v4/rules-v4.md) | 規則 v4 の全ての行（共通の決まり・項目の決まり・確定ルール）と、国の規則の表 |
| 3.4 節 | [rules/harness-v4/](rules/harness-v4/harness-v4.md) | ハーネス v4 の各処理の説明と設定 |
| 3.4 節・4.3 節 | [code/harness-v4/](code/harness-v4/README.md) | ハーネス v4 のプログラムと、実験を実行したプログラム・条件ごとの設定 |
| 3.5 節 | [demo/](demo/README.md) | 点検システム一式（v4.9）と見本の表。本文の図の画面は v4.8 で撮った物 |
| 4.2 節 | [rules/prompts/](rules/prompts/README.md) | 表のみ・表＋規則・表＋ハーネスのプロンプト |
| 4.2 節 | [code/harness-v4/prompts-sonnet-tools/](code/harness-v4/prompts-sonnet-tools/) | Sonnet に Web 検索か計算の道具を渡した 3 条件のプロンプト |
| 4.4 節 | [eval-data/](eval-data/README.md) | 確証用データ 38 問題のうち、元の表を再配布できる 21 問題の表と正解。元の表の出典は 38 問題の全部 |
| 4.4 節 | [code/eval-data/](code/eval-data/README.md) | 評価データを作ったプログラム |
| 4.6 節 | [registration/](registration/README.md) | 事前登録の要約 |
| 4.6 節 | [appendix/I-registration-deviations.md](appendix/I-registration-deviations.md) | 事前登録からの逸脱の全部 |
| 第5章 | [eval-data/runs/](eval-data/runs/README.md) | 公開の 21 問題での、送ったプロンプト・応答・検査プログラムの結果 |
| 第5章 | [results/](results/README.md) | 表と図の元の値と、38 問題の全部の採点の記録 |
| 6.2 節 | [results/sensitivity/](results/README.md#数え方を替えた時の値) | ID が空の誤りの扱いを替えた時の値（結果を見た後の数えで、判定には使わない） |
| 第5章 | [code/analysis/](code/analysis/README.md) | 信頼区間・検定・表と図の値を計算するプログラム |
| 6.3 節 | [appendix/S-limitations-full.md](appendix/S-limitations-full.md) | 限界の全項 |
| 3.1 節・付録 K | [code/national-check/](code/national-check/README.md) | 全国の公開データの表を国の規則で照らした道具の案内 |
| 全体 | [appendix/](appendix/README.md) | 本文に入れなかった説明と表 |
| 全体 | [appendix/data/](appendix/data/README.md) | 付録の表の元のデータ |

次の物は、まだ置いていません。

- 事前登録の文書の本体とハッシュ値の表（本文 4.7 節の表4-10 の `registration/`）。ハッシュ値の一部は [appendix/Q-freeze-reproduction.md](appendix/Q-freeze-reproduction.md) にあります

確証用データの残りの 17 問題は、表と正解を置かず、出典だけを載せています。理由は [eval-data/README.md](eval-data/README.md#載せた範囲) にあります。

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

ハーネスのプログラムを公開の 21 問題で実行し、実験の時の記録と照らすには、次の 1 行を打ちます。照らすのは、検査プログラムの指摘・組んだプロンプト・採否の判定の後の指摘・誤検出の分けです。モデルは呼びません。部品の 1 つが `requests` を使います（`python3 -m pip install requests`）。

```sh
python3 code/analysis/check_harness.py
```

## データの出典と利用の条件

- 評価データは、地方公共団体が公開した表から行と列を選び、誤りを差し込んだ物です。元の公開元が作った物ではありません。公開元・データセットの名・URL・ライセンスは [eval-data/sources.csv](eval-data/sources.csv) にあります。
- デモの見本 1・2 は、この評価データの問題です。ほかの見本（`demo/samples/evac-kakuu*.csv`）は架空の表です。
- 規則の表は、デジタル庁ほか国の機関の公開文書から作りました。
- 研究に用いたデータの参照元とライセンスは [appendix/H-data-sources-licenses.md](appendix/H-data-sources-licenses.md)、利用規約の分析は [appendix/M-license-analysis.md](appendix/M-license-analysis.md) にあります。
- この置き場のプログラムは MIT License（[LICENSE](LICENSE)）です。この研究で作った文章・表・データは CC BY 4.0 で、他の人が作った物は元の条件によります（[DATA-LICENSE.md](DATA-LICENSE.md)）。
