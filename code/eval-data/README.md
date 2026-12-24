# code/eval-data/ — 確証用データの問題を作ったプログラム

確証用データの 38 問題（`eval-data/`）を、元の表（基盤表）から作ったプログラムです。作り方の説明は `eval-data/README.md` と本論文 3.1.3 節・3.1.4 節にあります。

| file | 中身 |
|---|---|
| [build_evalset.py](build_evalset.py) | 全体のプログラム。基盤表から続いた 20 行を取り、入れる誤りの数と種類を決めて、問題・正解・索引を書く |
| [inject.py](inject.py) | 誤りとおとりを入れる部品。種類ごとに 1 つの関数がある。`python3 code/eval-data/inject.py kinds` で種類の一覧を表示する |
| [schema.py](schema.py) | 問題と正解の記録の形と、乱数の種の作り方 |
| [make_seed.py](make_seed.py) | 確証用データの乱数の種を、団体コードの一覧から計算する |
| [seed-organizations.txt](seed-organizations.txt) | 種の計算に使った 58 団体のコード。この団体を決めた順に調べ、作りの確認を通った 38 団体が確証用データになった |
| [error-catalog.csv](error-catalog.csv) | 公開データで見つけた壊れの目録。種類の名前・当たる規則・見つかった表と件の数。`inject.py` がここから種類を引く |
| [MD5-PAIRS.tsv](MD5-PAIRS.tsv) | 4 つのプログラムの、実行した版の md5 と、この置き場の写しの md5 の対 |

この置き場の写しは、実行した版から注（`#` の行と説明の字）を外し、手元の path をこの置き場の path に替えた物です。計算は替えていません。

## 種を計算する

```
python3 code/eval-data/make_seed.py code/eval-data/seed-organizations.txt
```

表示される種は、`eval-data/problems/fin-in-A.jsonl` の問題ごとの種（`seed`）の元です。`build_evalset.py` は、この種と、基盤表の file の SHA-256 などから、問題ごとの種を作ります。

## 問題を作り直す

基盤表は置いていません。38 問題のうち 37 問題は、基盤表から取った 20 行に誤りを入れた表が `eval-data/problems/` にあります。残りの 1 問題（北本市）は、元の表の再配布の条件を確かめられないので、表を置いていません。元の表の出典は `eval-data/sources.csv` にあります。基盤表の一覧（`MANIFEST.csv`）と表（`bases/`）を用意した時の実行の引数は、次のとおりです。

```
python3 code/eval-data/build_evalset.py build --ground-truth <基盤表の dir> --out <出力の dir> --sets S \
  --seed <上の種> --n-s 38 --n-t 0 --min-rows 10 --family-cap 1.0
```

検査プログラムの部品（`demo/research/` の照合の道具）を読み込むので、この置き場の根で実行してください。部品の 1 つが `requests` を使います（`python3 -m pip install requests`）。

実験の時の基盤表とこの置き場の写しで作り直すと、38 問題と正解 78 か所は、実験に使った物と全部の値が一致します。違うのは、目録とプログラムの md5 を書いた欄（`catalog_md5`・`generator_md5`）だけです。
