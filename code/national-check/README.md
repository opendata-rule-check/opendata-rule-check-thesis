# code/national-check/ — 公開データの表を国の規則で照らす道具の案内

本論文 3.1.1 節と付録 K の、全国の公開データを国の規則で照らした数は、照合の道具で数えた物です。道具の本体は、ハーネス v4 の検査プログラムが使う物と同じなので、ここには写しを置かず、置き場だけを示します。

置き場: [code/harness-v4/research/opendata-survey/tools/conformance/](../harness-v4/research/opendata-survey/tools/conformance/)

| file | 中身 |
|---|---|
| `profile_files.py` | 入口。表のファイルを 1 つずつ読み、下の部品で照らして、ファイルごとの結果を JSON Lines で書く |
| `readers.py` | CSV・Excel・JSON などのファイルを表として読む |
| `schema_index.py` | 国の定義書の様式の一覧を読み、列の名から表の種類を見分ける（確度は高・中・低） |
| `checks.py` | 規則ごとの検査。違反の種類の番号（`F-FULLWIDTH-ALNUM` など）を付ける |
| `__init__.py` | 道具の版 |

道具が読む国の定義書の表は [guidelines/schemas/](../harness-v4/research/opendata-survey/guidelines/schemas/)、規則の一覧は [guidelines/rules.csv](../harness-v4/research/opendata-survey/guidelines/rules.csv)、団体の一覧は [catalog/](../harness-v4/research/opendata-survey/catalog/) にあります。

## 使う

`code/harness-v4/research/opendata-survey/tools/` で、次のように打つと引数の一覧が出ます。

```
python3 -m conformance.profile_files --help
```

1 つの表を画面で試すには [demo/](../../demo/README.md) を使ってください。同じ道具で照らした結果が出ます。

## 結果

照らした約 6 万 3 千の表のファイルそのものは置いていません。数えた結果は [appendix/data/K/](../../appendix/data/README.md) と [付録 K](../../appendix/K-national-survey.md) にあります。
