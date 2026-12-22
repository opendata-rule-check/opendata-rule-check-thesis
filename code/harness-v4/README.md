# code/harness-v4/ — ハーネス v4 のプログラムと、確証用データで実行したプログラム

本論文のハーネス v4 と、確証用データで各モデル・各条件を実行した時のプログラムと設定です。実行した時の版のまま置いています。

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
| `score/` | 採点のプログラム（指摘と正解の突き合わせ） |
| `machine-check/` | 検査プログラムの出力の形を確かめるプログラムと、固定した時の照合の道具の写し |
| `research/` | 上のプログラムが読み込む部品（評価データの作りの部品・照合の道具・国の定義書の表） |
| `prompts-sonnet-tools/` | Sonnet に道具を渡した 3 条件（表のみ＋Web 検索・表＋規則＋計算の道具・表＋規則＋Web 検索）のプロンプトの例と、渡した道具と制限 |
| `MD5-PAIRS.tsv` | 各 file の、元の版の md5 と、この置き場の写しの md5 の対の表 |

## プログラムと設定の中の名前

プログラムと設定には、実験の時の短い名前が残っています。本論文の条件との対応は次のとおりです。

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

- プログラムの中の path は、この置き場の根から見た相対の path に書き換えてあります。この置き場の根で実行してください。
- 照合の道具の部品の 1 つが `requests` を使います（`python3 -m pip install requests`）。
- この置き場の写しは、元の版から注（`#` の行と説明の字）と内部の記録の字を外し、path を書き換えた物なので、md5 は元の版と違います（`MD5-PAIRS.tsv`）。処理 2 と処理 5 のプログラムが部品の md5 を確かめる所（`parts-v4/r4_pre.py` の `V3_POST_MD5_HEAD`・`gate/post_v4.py` の `PINS`）は、写しの md5 に替えてあります。計算・規則・プロンプトの字は替えていません。
- 実行のプログラム（`runner/x_run.py`）が、設定に書かれた部品の一覧を元の版の md5 で確かめる所は替えていません。このため、この置き場の写しでは、そこで止まります。
- 次の物は入れていません: モデルの重み（Ollama で取得してください）・Anthropic の API の鍵・評価データ（`eval-data/`）以外の入力・設定が `not-bundled/` で指す物（実行した機械の中の記録など）。
- `arms/` にあるのは、確証用データの実行の設定だけです。

## 本論文との対応

3.3 節（規則）・3.4 節（ハーネス。固定は 3.4.5 節）・4.1〜4.3 節（モデル・条件・生成の設定）・4.6 節（事前登録）・付録 Q（固定と再現の条件）。
