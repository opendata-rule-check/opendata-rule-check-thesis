# code/harness-v4/ — ハーネス v4 のプログラムと、確証用データで実行したプログラム

本論文のハーネス v4 と、確証用データで各モデル・各条件を実行した時のプログラムと設定です。実行した時の版から、注を外し、path を書き換えた写しです。計算・規則・プロンプトの字は替えていません（下の「実行する時の注意」）。

- 処理 1〜5 の説明と設定の値: [rules/harness-v4/harness-v4.md](../../rules/harness-v4/harness-v4.md)
- 規則 v4 の表: [rules/rule-table-v4/](../../rules/rule-table-v4/rules-v4.md)
- プロンプトの形と例: [rules/prompts/](../../rules/prompts/README.md)
- 実際に送ったプロンプトと返った文: [eval-data/runs/](../../eval-data/runs/README.md)

## 何がどこにあるか

| 置き場 | 中身 |
|---|---|
| `parts-v4/` | ハーネス v4 の部品: 処理 2（`r4_pre.py`・設定 `flags-v4-pre.json`）、表＋規則のプロンプトを組むプログラム（`syn_plan_v4.py`）、表＋ハーネスのプロンプトを組むプログラム（`full_v4.py`）、プロンプトを実行のプログラムに渡す部品（`rf229_smoke_v4.py`）、確定ルール（`l3p-rules-v4.csv`） |
| `parts-v2/`・`parts-v1/` | v4 の部品が読み込む、前の版の部品。処理 1 の検査プログラムは `parts-v2/rule_fix_v2.py` です。v4 はこれらを読み込み、違う所だけを替えています |
| `post/` | 処理 4 の後処理（`rf229_full.py`） |
| `gate/` | 処理 4 と 5 をつなぐプログラム（`post_v4.py`）と、処理 5 の採否の判定（`v3_post.py`・設定 `flags-v3.json`） |
| `runner/` | 実行のプログラム。`arms/` の設定を読み、問題ごと・条件ごとに実行する（`x_run.py`）。オープンモデルを呼ぶプログラム（`x_exec_syn.py` ほか）、Sonnet を呼ぶプログラム（`x_exec_sonnet.py`・`send/send_e5.py`）、Sonnet が道具を使う条件のプログラム（`agent/`） |
| `runner-sonnet-v4/`・`runner-sonnet-fin/` | Sonnet に表＋規則・表＋ハーネスのプロンプトを渡す時のプログラム |
| `runner-local/` | Ollama でオープンモデルを呼ぶ時のプログラム |
| `arms/` | 条件ごとの設定。モデルの名・プロンプトの種類・推論モード・出力の上限・呼ぶプログラムと引数・使った部品を書いた物 |
| `score/` | 採点のプログラム（指摘と正解の突き合わせ。`c0_score.py`） |
| `machine-check/` | 誤りを入れていないセルへの指摘を、誤検出・元の表に残っていた誤り・決定不能セルに分けるプログラム（`machine_check.py`）と、それが読み込む、固定した時の照合の道具の写し（`research/`）。`map/` は、検査プログラムと同じ照合だけを根拠にした分けを見分ける対応の表 |
| `research/` | 上のプログラムが読み込む部品（評価データの作りの部品・照合の道具・国の定義書の表）と、オープンモデルを呼ぶ前に機械の空きを見るプログラム（`check_resources.sh`・`gate.py`） |
| `prompts-sonnet-tools/` | Sonnet に道具を渡した 3 条件（表のみ＋Web 検索・表＋規則＋計算の道具・表＋規則＋Web 検索）のプロンプトの例と、渡した道具と制限 |
| `MD5-PAIRS.tsv` | 各 file の、元の版の md5 と、この置き場の写しの md5 の対の表 |

## プログラムと設定の中の名前

プログラムと設定には、実験の時の短い名前が残っています（`rx249`・`rx254`・`sn593`・`sc250` は、実行のプログラムと採点のプログラムの版の名です）。本論文の条件との対応は次のとおりです。

| `arms/` の `prompt` | 条件 |
|---|---|
| `L0` | 表のみ |
| `L3P-r4` | 表＋規則 |
| `L3P-r4-full` | 表＋ハーネス |
| `L3P-full` | 表＋以前のハーネス |
| `L3P-r2-full` | 以前のハーネスと最終版の間の版（本論文には載せていない） |

`arms/` の中の `R1`・`R2` は処理 1 の検査プログラム（以前のハーネスの版と、v2 以降の版）、`R4` は処理 2 です。条件と設定の file の対応は [results/conditions.csv](../../results/conditions.csv) にあります。

## ハーネス v4 の固定した部品

| 処理 | 部品 | 固定した版の md5 の頭（事前登録に記した字） | この置き場の file |
|---|---|---|---|
| 1 | 検査プログラム | 7930-12c5-7bd6-3770 | `parts-v2/rule_fix_v2.py` |
| 2 | 値を決める処理 | b1fa-5545-e0d4-3c5a | `parts-v4/r4_pre.py` |
| 2 | 値を決める処理の設定 | 020a-7726-d191-b596 | `parts-v4/flags-v4-pre.json` |
| 3 | 表＋規則のプロンプトを組むプログラム | 4913-6883-e328-d910 | `parts-v4/syn_plan_v4.py` |
| 3 | 確定ルール | c4bb-6440-876b-9213 | `parts-v4/l3p-rules-v4.csv` |
| 3 | 表＋ハーネスのプロンプトを組むプログラム | 415b-c802-e310-1f68 | `parts-v4/full_v4.py` |
| 3 | プロンプトを実行のプログラムに渡す部品 | 92a9-59f8-8540-2a10 | `parts-v4/rf229_smoke_v4.py` |
| 4・5 | 処理 4 と 5 をつなぐプログラム | 0010-5036-5ffc-73dd | `gate/post_v4.py` |
| 4 | 後処理 | 1aea-efac-7877-7792 | `post/rf229_full.py` |
| 5 | 採否の判定 | a06a-604f-62e4-8f9d | `gate/v3_post.py` |
| 5 | 採否の判定の設定 | 40aa-4731-06b0-5055 | `gate/flags-v3.json` |

## 実行した時の条件

| モデル（呼ぶ時の名） | 条件 | 推論モード |
|---|---|---|
| `gemma4-e4b-base:q8_0`（Gemma 4 E4B） | 表のみ・表＋規則・表＋ハーネス・表＋以前のハーネス・間の版 | on |
| `gemma4-e4b-lora-cv3-p4:q8_0`（Gemma 4 E4B の LoRA 版） | 表のみ・表＋規則・表＋ハーネス・表＋以前のハーネス | on |
| `qwen4:35b-a3b-q4_K_M`（Qwen4-35B-A3B） | 表のみ・表＋規則・表＋ハーネス・表＋以前のハーネス | on |
| `gemma4:26b-a4b-it-qat`（Gemma 4 26B-A4B） | 表＋ハーネス・表＋以前のハーネス | on |
| `claude-sonnet-5-5`（Claude Sonnet 5.5） | 表のみ・表のみ＋Web 検索・表＋規則・表＋規則＋計算の道具・表＋規則＋Web 検索・表＋ハーネス | 表のみと道具を使う条件は adaptive・ほかは提供元の既定 |

生成の設定は [eval-data/runs/settings.csv](../../eval-data/runs/settings.csv)、引数・時間の上限・使った部品の一覧は `arms/` の各 file にあります。`arms-fin1-q36h1.json` と `arms-fin1-q36h4.json`（`qwen3.6:35b-a3b-q8_0`）は用意した設定で、`results/` に対応する結果はありません。

オープンモデルは Ollama で、Sonnet は Claude Code の CLI（版 2.1.319）と Claude Agent SDK で呼びました。python は 3.13.18 です。Sonnet が道具を使う条件のプログラム（`runner/agent/`）は、Claude Agent SDK ほか（anyio 4.16.0・httpx2 2.16.0・jsonschema 4.26.0・mcp 2.3.0 ほか）を使います。

## 実行する時の注意

- プログラムの中の path は、この repo の根（`code/` や `eval-data/` のある所）から見た相対の path か、file の場所からの path に書き換えてあります。repo の根で実行してください。
- 照合の道具の部品の 1 つが `requests` を使います（`python3 -m pip install requests`）。`research/` を読み込むプログラムは、入れていないと `No module named 'requests'` で止まります。
- `research/` と `machine-check/research/` の中のプログラムは、ほかのプログラムが関数を読み込むための部品です。単独で実行した時に読む入力（見本の表・全国の公開データの目録と表・予備の測定の問題・LoRA の学習データの元など）は入れていません。`scan.py` や `check_month_name_cells.py` をそのまま実行すると、これを探して止まります。
- この置き場の写しは、元の版から注（`#` の行と説明の字）と内部の記録の字を外し、path（`profile_files.py` はロックの file の名も）を書き換えた物なので、md5 は元の版と違います（`MD5-PAIRS.tsv`）。プログラムが部品の md5 を確かめる所（`parts-v4/r4_pre.py` の `V3_POST_MD5_HEAD`・`gate/post_v4.py` の `PINS`・`parts-v1/full_v1.py` の `FROZEN`・`parts-v1/bin/rf253_full_v1.py` の `R1_MD5`・`score/c0_score.py` の `V1_MD5`）は、写しの md5 に替えてあります。計算・規則・プロンプトの字は替えていません。
- 実行のプログラム（`runner/x_run.py`）は、`arms/` の設定から実行の計画を作る所（`plan`）までは動きます。実行（`run`）は、元の版の部品の md5 の一覧を読む所で止まります（終わりの値 33）。一覧の file を入れていないためです。1 つの問題を 1 つの条件で実行する命令は、設定の `argv` にあります（オープンモデルは `runner/x_exec_syn.py`、Sonnet は `runner-sonnet-fin/c/x_exec_sonnet_fin1.py`）。この写しで動くことを確かめたのは、モデルを呼ばない所（下の「モデルを呼ばずに確かめる」）と、オープンモデルの代わりに決まった文を返すプログラムへ送る所までです。
- 次の物は入れていません: モデルの重み（下の「オープンモデルを呼ぶ時に要る物」）・Anthropic の API の鍵・評価データ（`eval-data/`）以外の入力・設定が `not-bundled/` で指す物（実行した機械の中の記録など）、`arms/` の設定が指す `CLOSURE-*.tsv`（部品の md5 の一覧）・`go-*.env`・`fin-s-account-*.txt`（Sonnet を呼ぶ前の確認の記録）と、`machine-check/map/mc-v1-frozen`、Sonnet の道具の制限を試す見本の file（`runner/agent/canary/`）。
- `02-thesis/municipal-opendata/` で始まる path は、作業していた時の置き場の名です。`02-thesis/municipal-opendata/investigations/` は、この置き場の `research/investigations/` に当たります。`check_month_name_cells.py` の 2 か所と、`rules.csv` の `DA-MRR-01` の行に残っています。指している file は入れていません。
- `arms/` にあるのは、確証用データの実行の設定だけです。
- Sonnet の 2 つの設定の `argv` は、上の入れていない物と、実験の時の打ち切りの時刻（`--stop-at`）を指すので、そのままでは動きません。

## オープンモデルを呼ぶ時に要る物

`arms/` のオープンモデルの設定（17 本）の `argv` を打つには、次の物が要ります。足りないと、モデルに何も送らずに止まります。

- macOS。メモリの空きを `vm_stat` と `sysctl` で読みます。
- 待ち時間。`check_resources.sh` が 3 分空けて 2 回測るので、命令を打ってからモデルを呼ぶまでに約 3 分かかります。メモリの追い出し（Swapouts）が 100 を超えて増えた時、1 分の load average が 8 以上の時、空きメモリがモデルごとの線に足りない時（`gate.py` の `load_model_verdict`）は止まります。
- Ollama とモデル。`localhost:11434` の Ollama に、設定の `--model` の名のモデルを用意します。Qwen4-35B-A3B の 4 つの設定は、2 つ目の Ollama を `127.0.0.1:11435` で動かして、そちらに用意します（`localhost:11434` の Ollama も動かしておきます）。
- Ollama の記録の file。送った要求が混ざっていないかを見るために、`/opt/homebrew/var/log/ollama.log`（Homebrew で動かした時の置き場）を読みます。別の置き場の時は、`research/experiments/2026-10-02-variance-cause-design/scripts/ollama_log.py` の `DEFAULT_LOG` を書き換えてください。Qwen4-35B-A3B の設定は、repo の根の `ollama-serve.log` を読みます。2 つ目の Ollama の記録をここに書き出してください。

`argv` の `{py}` は python3、`{chunk}` は 1 問題だけの file、`{chunks_all}` は問題の file、`{setdir}`・`{workdir}` は出力の dir です。Gemma 4 E4B の表＋ハーネス（`arms-fin1-gh4.json`）を最初の 1 問題で実行する命令は、次のとおりです。

```
mkdir -p out/try
head -n 1 eval-data/problems/fin-in-A.jsonl > out/try/chunk.jsonl
python3 code/harness-v4/parts-v2/rule_fix_v2.py run --chunks out/try/chunk.jsonl --out out/try/R2.jsonl
python3 code/harness-v4/parts-v4/r4_pre.py run --rule-out out/try/R2.jsonl --chunks out/try/chunk.jsonl --flags code/harness-v4/parts-v4/flags-v4-pre.json --out out/try/R4.jsonl
RF229_R_OUT=out/try/R4.jsonl python3 code/harness-v4/runner/x_exec_syn.py --wrapper code/harness-v4/parts-v4/rf229_smoke_v4.py --chunk out/try/chunk.jsonl --workdir out/try/work --store out/try/store --plan-name try --model gemma4-e4b-base:q8_0 --prompt L3P-r4-full --think on --py python3 --runner real
```

返った文は `out/try/work/result.json` に入ります。止まった時の理由は `out/try/work/run.stdout` と `run.stderr` にあります。

`gemma4-e4b-base:q8_0` と `gemma4-e4b-lora-cv3-p4:q8_0` は、GGUF の q8_0 の file から `ollama create` で作った時に付けた名です。`ollama pull` では取れません。重みは入れていません。

17 本の `argv` は、Ollama の代わりに決まった文を返すプログラムを立てて、公開の 1 問題で打ち、応答を記録する所まで動くことを確かめました（3 分の待ちと、負荷とメモリの線は外して打ちました）。

## モデルを呼ばずに確かめる

repo の根で実行します。出力は `out/` に書きます。

```
mkdir -p out
python3 code/harness-v4/parts-v2/rule_fix_v2.py run --chunks eval-data/problems/fin-in-A.jsonl --out out/R2.jsonl
python3 code/harness-v4/parts-v4/r4_pre.py run --rule-out out/R2.jsonl --chunks eval-data/problems/fin-in-A.jsonl --flags code/harness-v4/parts-v4/flags-v4-pre.json --out out/R4.jsonl
python3 code/harness-v4/gate/post_v4.py selftest
python3 code/harness-v4/machine-check/machine_check.py controls --chunks eval-data/problems/fin-in-A.jsonl --answers eval-data/answers/fin-in-A.jsonl --out out/controls.json
```

1 行目が処理 1、2 行目が処理 2 です。`out/R4.jsonl` は [eval-data/runs/harness/table-harness/program.jsonl](../../eval-data/runs/harness/table-harness/program.jsonl) と、欄の名と問題の番号の付け方を除いて同じ中身になります。3 行目は処理 4 と 5 をつなぐプログラムの試し、4 行目は分けのプログラムを正解と照らした数です。

処理 1〜5 と分けのプログラムを全部打って、実験の時の記録と照らすには、次の 1 行を打ちます（約 1 分）。モデルは呼びません。合った数と違った数を表示し、1 つでも違うと終わりの値が 1 になります。

```
python3 code/analysis/check_harness.py
```

公開した 37 問題では、次の全部が一致します。

| 確かめる物 | 照らす記録 |
|---|---|
| 処理 1・2 の指摘と疑い（ハーネスの 3 つの版） | `eval-data/runs/harness/<条件>/` の `program.jsonl`・`suspects.jsonl` |
| 処理 3 で組むプロンプト（オープンモデルの 15 条件・Sonnet の 6 条件） | `eval-data/runs/prompt-md5.csv` の md5 |
| 返った文の記録に処理 4・5 を当てた後の指摘（10 条件） | `eval-data/runs/harness/<条件>/final/` |
| `machine_check.py` の分け（指摘のあった 31 問題の 481 セル） | `results/scores/cells.csv` の `class` |

## 本論文との対応

3.3 節（規則）・3.4 節（ハーネス。固定は 3.4.5 節）・4.1〜4.3 節（モデル・条件・生成の設定）・4.6 節（事前登録）・付録 Q（固定と再現の条件）。
