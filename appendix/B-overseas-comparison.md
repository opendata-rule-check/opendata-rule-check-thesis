# 付録B 海外の行政データ公開実務・標準・ツール・学術研究の比べの全表

卒業論文 v0.89.0 の付録Bの全文です。v0.90.0 では付録を本文から外し、ここに置きました。[n] は [references-v0.89.0.md](references-v0.89.0.md) の番号です。節の番号は v0.89.0 の番号で、今の本文との対応は [README.md](README.md#節の番号の対応) にあります。

本文の2.2節で述べた28件を、5つの軸で比べた全表を表B-1に示す（2026年8月20日時点）。軸は、①公開前に止めるか事後に点検するか、②様式だけを見るか値の中身まで見るか、③用途の概念があるか、④基準を誰が書くか、⑤検査そのものの強さを測る仕組みがあるか、である。凡例は、有＝ある、無＝ない、部分的＝一部だけある、未確認＝確かめられなかった、とする。

表B-1 海外の行政データ公開実務・標準・ツール・学術研究の比べ（28件）

| 対象 | ①公開前ゲート | ②値の中身 | ③用途概念 | ④基準の書き手 | ⑤強さの測定 |
|---|---|---|---|---|---|
| 米 DCAT-US / Project Open Data [124] | 無 任意・事後 | 無 メタデータのみ | 無 | 人手（CDO Tiger Team） | 無 |
| 米 data.gov (CKAN harvest) [169] | 無 事後・エラーは黙ってskip | 無 ファイルを保有しない | 無 | 人手（POD schema） | 無 |
| 米 Evidence Act / FCSM [80] | 無 統治・報告要求 | 無 自己申告文書 | 有 "fitness-for-purpose" | 人手（機関の自己点検） | 無 |
| 加 open.canada.ca [24][125][82] | 無 "公開は止めない"と明記 | 部分的 構造のみ（6種） | 有 GC DQF 9次元 | 固定ルール（変更不可） | 無 |
| 英 UK Gov Data Quality Framework [81] | 無 原則・手順のみ | 無 何も検査しない | 有 中核概念 | 人手（各組織が自作） | 無 |
| 英 data.gov.uk [170] | 無 カタログ登録のみ | 無 メタデータのみ | 無 | 人手 | 無 |
| 英 CSV Lint (csvlint.io) [84] | 部分的 公開前を意図するが任意 | 有 値を検査する | 無 | 人手でスキーマ記述 | 無 |
| 英 ODI Open Data Certificates [171] | 無 任意バッジ | 無 "データ内容は検証しない"と明記 | 無 | 人手（アンケート回答） | 無 |
| EU data.europa.eu MQA [172] | 無 事後スコア表示 | 無 "メタデータに限定"と明記 | 無 | 固定指標 | 無 |
| EU DCAT-AP / SHACL [123][37] | 部分的 検証サービスは任意 | 無 メタデータの形状のみ | 無 | 人手（SHACL shapes） | 無 |
| EU HVD規則 2023/138 [173] | 無 "verify" は全文0件 | 無 自己申告メタデータ | 無 | — | 無 |
| W3C DWBP (勧告) [13] | 無 規範文書 | 無 記述せよと言うのみ | 有 BP6 に明記 | — | 無 |
| W3C DQV [174] | 無 語彙のみ | 無 | 部分的 `dqv:QualityPolicy` | 人手 | 無 |
| W3C DUV (Note) [17] | 無 語彙のみ | 無 | 部分的 `duv:Usage`（事後の利用記録） | 人手 | 無 |
| 豪 ABS Data Quality Framework [83] | 無 品質記述 | 無 統計的性質 | 有 "fit for your needs" | 人手（記述文書） | 無 |
| ISO 8000-8:2015 [11] | 無 概念規格 | 部分的 概念（syntactic/semantic/pragmatic） | 有 §5.3 で purpose/viewpoint の宣言を規定 | 人手（"formal requirements" 可と明記） | 無 |
| W3C CSVW [175][176] | 部分的 検証の意味論を定義 | 有 値を検査（length/value constraints） | 無 0件確認 | 人手 | 無 |
| Frictionless Table Schema [16] | 部分的 語彙のみ | 有 値を検査（`pattern` 正規表現あり） | 無 0件確認 | 人手 | 無 |
| frictionless-py [177] | どちらでも可 | 有 値を検査 | 無 | 部分的 型のみ推論。`constraints` は人手 | 無 |
| ckanext-validation [23] | 有 同期モードのみ真のゲート（既定は無効） | 有 値を検査（Table Schema 経由） | 無 | 人手（スキーマを UI/API で登録） | 無 |
| Great Expectations [25] | 無 汎用FW | 有 値を検査 | 無 語はあるが別概念 | 自動生成機能は削除済み | 無 |
| Soda (Contract Language) [85] | 無 CI 組込み | 有 値を検査 | 無 | 人手（profiling は統計提示のみ） | 無 |
| dbt (data_tests) [86] | 部分的 CI 運用依存 | 有 値を検査（SQL） | 無 0件確認 | 人手（YAML に明記） | 無 |
| 学術: SchemaAnalyst 系 [4][5] | — | 制約＝検査対象 | 無 | 人手のSQLスキーマ | 有 変異解析 |
| 学術: BART [6] | — | 有 値に誤りを注入 | 無 | 人手のDC制約 | 有 detectability |
| 学術: Jenga [7] | — | 有 値を破損 | 無 | — | 部分的 ML予測への影響のみ |
| 学術: Auto-Validate (SIGMOD'21) [178] | — | 有 値を検査 | 無 | 有 自動生成 | 部分的 代理指標のみ |
| TFDV / Deequ [26][28] | — | 有 値を検査 | 無 原文で不在確認 | 有 自動生成/提案 | 無 |
