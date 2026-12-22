# code/harness-v4/ — ハーネス v4 と、確証用の組を回した台本

本論文の確証用の組で、各モデルと各条件を回した時の台本と部品を、回した時の版のまま置いています。
ハーネス v4 の段の説明（何をする段か・設定の値）は `rules/harness-v4/harness-v4.md` に、規則 v4 の表は `rules/rule-table-v4/` に、指示の文の形と例は `rules/prompts/` にあります。ここは、その台本そのものです。

## 何がどこにあるか

| dir | 中身 |
|---|---|
| `parts-v4/` | ハーネス v4 の部品: 段 2 の前の段（`r4_pre.py`・設定 `flags-v4-pre.json`）、規則 v4 の指示を組む台本（`syn_plan_v4.py`）、全部入り v4 の指示を組む台本（`full_v4.py`）、実行の輪に指示を差し込む包み（`rf229_smoke_v4.py`）、確定ルールの表 v4（`l3p-rules-v4.csv`） |
| `parts-v2/`・`parts-v1/` | v4 の部品が読み込む土台（段 1 の検査プログラム R v2 の `rule_fix_v2.py`、指示を組む台本の v1・v2）。v4 はこれらを読み込んで、差し替える所だけを替えています |
| `post/` | 段 4 の後の計算（`rf229_full.py`） |
| `gate/` | 段 4・5 をつなぐ台本（`post_v4.py`）と、段 5 の門（`v3_post.py`・設定 `flags-v3.json`） |
| `runner/` | 走りの台本。腕の表（`arms/`）を読んで、問題ごと・腕ごとに実行する（`x_run.py`）。ローカルのモデルを呼ぶ台本（`x_exec_syn.py` ほか）と、Sonnet を呼ぶ台本（`x_exec_sonnet.py`・`send/send_e5.py`）、Sonnet が道具を使う条件の台本（`agent/`） |
| `runner-sonnet-v4/`・`runner-sonnet-fin/` | Sonnet に規則 v4・全部入り v4 の指示を渡す時の包み |
| `runner-local/` | ローカルのモデル（ollama）を呼ぶ時の包み |
| `arms/` | 腕の表。腕（モデル × 条件）ごとに、モデルの名・指示の名・推論の設定・出力の上限・呼ぶ台本と引数・使った部品を書いた物 |
| `score/` | 採点の台本（突き合わせ・数え） |
| `machine-check/` | 機械の照らし（検査プログラムの出力の形を照らす台本と、その時に凍結した研究の部品の写し） |
| `research/` | 上の台本が読み込む研究の部品（評価の設計・照合の道具・国の定義書の表）。元の研究の置き場と同じ形の相対の道で置いています |
| `prompts-sonnet-tools/` | Sonnet に道具を渡した 3 条件（表だけ・自分で調べる／表＋規則 v4＋計算の道具／表＋規則 v4・自分で調べる）の指示の文の例と、渡した道具と制限。主の 3 条件の指示の文は `rules/prompts/` |
| `MD5-PAIRS.tsv` | 各 file の、元の版の md5 と、この置き場の写しの md5 の対の表 |

## ハーネス v4 の凍結した部品と、この置き場の file

| 段 | 部品 | 凍結した版の md5 の頭（事前登録に記した字） | この置き場の file |
|---|---|---|---|
| 段 1 | R v2 | 7930-12c5-7bd6-3770 | `parts-v2/rule_fix_v2.py` |
| 段 2 | R v4 の前の段 | b1fa-5545-e0d4-3c5a | `parts-v4/r4_pre.py` |
| 段 2 | R v4 の前の段の設定 | 020a-7726-d191-b596 | `parts-v4/flags-v4-pre.json` |
| 段 3 | 規則 v4 の指示の文を組む台本 | 4913-6883-e328-d910 | `parts-v4/syn_plan_v4.py` |
| 段 3 | 確定ルールの表 v4 | c4bb-6440-876b-9213 | `parts-v4/l3p-rules-v4.csv` |
| 段 3 | 全部入り v4 の指示の文を組む台本 | 415b-c802-e310-1f68 | `parts-v4/full_v4.py` |
| 段 3 | 指示を実行の輪に差し込む包み | 92a9-59f8-8540-2a10 | `parts-v4/rf229_smoke_v4.py` |
| 段 4・5 | 後の段をつなぐ台本 | 0010-5036-5ffc-73dd | `gate/post_v4.py` |
| 段 4 | 後の計算 | 1aea-efac-7877-7792 | `post/rf229_full.py` |
| 段 5 | 門（v3 の後の段） | a06a-604f-62e4-8f9d | `gate/v3_post.py` |
| 段 5 | 門の設定 | 40aa-4731-06b0-5055 | `gate/flags-v3.json` |

## 回した時の条件（腕の表から）

| モデル（ollama・Anthropic の名） | 指示 | 推論 |
|---|---|---|
| `gemma4-e4b-base:q8_0`（Gemma 4 E4B） | 表だけ（L0）・表＋規則 v4（L3P-r4）・表＋ハーネス v4（L3P-r4-full） | on |
| `gemma4-e4b-lora-cv3-p4:q8_0`（Gemma 4 E4B に LoRA） | 同じ 3 つ | on |
| `qwen4:35b-a3b-q4_K_M`（Qwen 4 35B-A3B） | 同じ 3 つ | on |
| `qwen3.6:35b-a3b-q8_0`・`gemma4:26b-a4b-it-qat` | 表＋ハーネス v4 | on |
| （上の各ローカルのモデル） | 改善前のハーネス（v1・v2）の腕もある（`arms/` の `*h1.json`・`gh2.json`） | on |
| `claude-sonnet-5-5`（Sonnet 5.5） | 表だけ・表＋規則 v4・表＋ハーネス v4（出力の上限 17000）、Sonnet が自分で調べる条件・道具を使う条件 | 既定・adaptive |

各腕の細かい設定（引数・時間の上限・使った部品の一覧）は `arms/` の各 file にあります。ローカルのモデルは ollama で、Sonnet は Claude Code の CLI（版 2.1.319）と Anthropic の API で呼びました。python は 3.13.18 です。Sonnet が道具を使う条件の台本（`runner/agent/`）は、Claude Agent SDK ほか（anyio 4.16.0・httpx2 2.16.0・jsonschema 4.26.0・mcp 2.3.0 ほか）を使います。

## 走らせる時の注意

- 台本の中の道は、この repo の根から見た相対の道に書き換えてあります。走らせる時は repo の根を作業の dir にしてください。
- この置き場の写しは、元の版から注（`#` の行と docstring）を外し、家の中の道を相対の道に替え、内部の記録の字を外しています。そのため md5 は元の版と違います（`MD5-PAIRS.tsv`）。ハーネス v4 の段 2・段 5 の md5 の照らし（`parts-v4/r4_pre.py` の `V3_POST_MD5_HEAD`・`gate/post_v4.py` の `PINS`）は、この写しの md5 に替えてあります（凍結の版の値は上の表と `MD5-PAIRS.tsv`）。走りの台本（`runner/x_run.py`）が腕の表の部品の一覧を元の版の md5 で照らす所は替えていないので、そこで止まります。中身の動き（指示の文・規則・計算）は替えていません。
- 走りに要る物のうち、次の物はここに入れていません: モデルの重み（ollama で取ってください）・Anthropic の API の鍵・評価の問題（`eval-data/`）以外の入力・`not-bundled/` を指す道の物（実行した時の手元の記録など）。
- 腕の表は、本論文の確証用の組で使った腕だけにしています。

## 本論文との対応

4.4 節（規則 v4・ハーネス v4）・5.3 節（凍結）・付録 Q（凍結と再現の条件）。
