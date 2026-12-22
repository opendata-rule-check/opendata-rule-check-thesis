# 付録C 再現の手順と自作のプログラムの名前と役割

卒業論文 v0.89.0 の付録Cの全文です。v0.90.0 では付録を本文から外し、ここに置きました。表の元のデータは [data/C/](data/README.md) にあります。節の番号は v0.89.0 の番号で、今の本文との対応は [README.md](README.md#節の番号の対応) にあります。

予備の測定と、本論の前に行った調べの再現の手順を、元の記録のとおりに示す。打つ場所の注（リポジトリのルートか、その調べの dir か）は、各節の元の字のままである。命令の後ろに在った注は、命令を端末にそのまま貼れるように、囲いの外へ移した（注の字は替えていない）。段階1〜3 の再現の条件は付録I・付録Q に置く。この付録に出てくるプログラムは、C.2 の `scan.py`（`demo/research/investigations/2026-08-20-defect-catalog/`）のほかは、この置き場に入れていない。`scan.py` は、入れていない見本の表が無いと止まる。見本の表を用意して `scan.py` だけを実行すると、再判定（`reclassify.py`）の前の数が出るので、表A-1 とは合わない。

## C.1 最初の試験（24回）

前提: macOS / Python 3.13+ / [uv](https://docs.astral.sh/uv/) / [Ollama](https://ollama.com) が入っていること。

1) モデルを取得（合計で数GB）

```bash
ollama pull qwen3:4b
ollama pull qwen3:30b-a3b
```

2) 本体リポジトリ側で環境を作る

```bash
uv sync
```

3) このフォルダの入力データを配置（既に同じものが fixtures にある）

```bash
cp <このフォルダ>/data/*.csv tests/fixtures/opendata/
```

4) 実行（逐次で約3.5時間かかる）

```bash
bash scripts/pilot_24run.sh
```

`code/pilot_24run.sh` は実行時のスクリプトそのもの。要点:

```bash
SELFORG_PROVIDER=ollama
SELFORG_OLLAMA_MODEL="$model"
SELFORG_OLLAMA_TIMEOUT=900
SELFORG_MAX_REPAIR="$mr"
SELFORG_NO_NOTIFY=1
SELFORG_GIT_COMMIT=0
```

| 行 | 注 |
|---|---|
| `SELFORG_PROVIDER=ollama` | ローカル実行。外部にデータを出さない |
| `SELFORG_OLLAMA_TIMEOUT=900` | 既定120秒だと練馬区が判定に到達せず、測っているのがタイムアウト値になる |
| `SELFORG_MAX_REPAIR="$mr"` | 0 または 3 |
| `SELFORG_GIT_COMMIT=0` | カタログ変更を git に入れない |

`set -e` を付けていないのは意図的。reject は exit 1 を返すのが正常で、そこで止まっては困る。

## C.2 欠陥カタログの走査と再判定

```bash
python3 scan.py
python3 reclassify.py
python3 reclassify.py --write-catalog
```

| 行 | 注 |
|---|---|
| `python3 scan.py` | 走査（raw/ を作り直す。数分） |
| `python3 reclassify.py` | 再判定の根拠を標準出力へ |
| `python3 reclassify.py --write-catalog` | catalog.tsv を書き出す |

ネットワーク・乱数・時刻を一切使わない。同じ入力なら同じ出力になる。

## C.3 値のばらつきの測定

```bash
python3 scripts/variance.py
python3 scripts/v2.py
python3 scripts/v3.py
```

| 行 | 注 |
|---|---|
| `python3 scripts/variance.py` | 測定1,2 と ゴミ列 |
| `python3 scripts/v2.py` | 準拠率・日付化 |
| `python3 scripts/v3.py` | 住所の値・ハイフン |

（カレントはリポジトリルートで実行すること。スクリプト内のパスが相対）

## C.4 モデルの規模の比べ（4b と 30b）

```bash
python3 scripts/build_inputs.py
python3 scripts/run_all.py
python3 scripts/run_resume.py
python3 scripts/run_resume2.py
python3 scripts/aggregate.py
python3 scripts/make_manifest.py
```

| 行 | 注 |
|---|---|
| `python3 scripts/build_inputs.py` | 入力データ抽出 (output/inputs.json) |
| `python3 scripts/run_all.py` | 主実験 (2回、外部要因で停止。元の記録の§2.6参照) |
| `python3 scripts/run_resume.py` | 1回目の停止後の再開 (優先順位を組み替え済み) |
| `python3 scripts/run_resume2.py` | 2回目の停止後、残り3回のみ再開 |
| `python3 scripts/aggregate.py` | 集計 (output/summary.json + 標準出力) |
| `python3 scripts/make_manifest.py` | MANIFEST.txt 生成 |

（カレントはこのフォルダ内で実行。`common.py`のROOTは相対パスでリポジトリルートを解決する）

## C.5 住所の問い（100問）

```bash
python3 scripts/01_scan_population.py
python3 scripts/02_extract_and_classify.py
python3 scripts/03_sample.py
python3 scripts/04_compute_ceiling.py
python3 scripts/05_run_llm.py --model qwen3:30b-a3b --condition A --reps 3 --batch-size 20
python3 scripts/06_two_stage_check.py
```

| 行 | 注 |
|---|---|
| `python3 scripts/06_two_stage_check.py` | 余力があれば(段階4) |
