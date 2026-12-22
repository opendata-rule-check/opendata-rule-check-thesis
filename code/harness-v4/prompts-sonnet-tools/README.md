# Claude Sonnet 5.5 に道具を渡した 3 条件のプロンプト

確証用の評価セット（FIN-in）で、Claude Sonnet 5.5 に道具を渡して回した 3 条件のプロンプトの例と、渡した道具・設定をまとめる。主の 3 条件（表のみ・表＋規則 v4・表＋ハーネス v4）のプロンプトは `rules/prompts/` にある。ここはその残りである。

## 1. プロンプトの組み方

実行に使ったプログラムは、プロンプトを次のように組む。`build_prompt(c, 名)` は主の 3 条件のプロンプトを組む関数と同じ関数である。

| 条件 | 組み方 | 出どころ |
|---|---|---|
| 表のみ・自分で調べる | 表のみのプロンプト（L0）＋空行＋SUFFIX_SELF＋SUFFIX_FILE | `code/harness-v4/runner/agent/gx_run.py` の `prompts()`（cond＝G-self） |
| 表＋規則 v4＋計算の道具 | 表＋規則 v4 のプロンプト（L3P-r4）＋空行＋SUFFIX_FILE | `code/harness-v4/runner-sonnet-fin/b/x_gx_wrap_v4.py` の `prompts()`（cond＝G-rule・規則 v4） |
| 表＋規則 v4・自分で調べる | 表＋規則 v4＋計算の道具と同じ字（自分で調べる促しの文は付けない）。違いは渡す道具だけ | `code/harness-v4/runner-sonnet-fin/c/x_gx_wrap_fin1.py` の `patch_self_v4()` |

付け足す 2 つの文（`gx_run.py` の定数を ast で読み、字のまま書き出した）:

- SUFFIX_SELF（`suffix-self.txt`）: 「この表は、国（デジタル庁）が定めた自治体標準オープンデータセット（旧称 推奨データセット）の様式の表である。その決まりの文はここでは渡さない。必要なら Web で調べてよい。」
- SUFFIX_FILE（`suffix-file.txt`）: 「作業用のフォルダに、上と同じ表を table.csv（UTF-8・先頭の列が「行」）として置いた。道具（ファイルを読む・コマンドで計算する）を使ってよい。最後の返答は、上の形の JSON だけにすること。」

## 2. 例（デモの架空の見本の表で組んだ物・評価の問題ではない）

`rules/prompts/example-table-only.txt`・`example-table-rules-v4.txt`（同じ関数で同じ見本の表から書き出した物）に、上の組み方で文を足した。実行のプログラムの定数と関数から機械で書き出した物で、手で写していない。

| file | 条件 | md5 の頭 |
|---|---|---|
| `example-table-only-self.txt` | 表のみ・自分で調べる | da0d-33c9 |
| `example-table-rules-v4-calc.txt` | 表＋規則 v4＋計算の道具 | c4da-2fc6 |
| `example-table-rules-v4-self.txt` | 表＋規則 v4・自分で調べる（字は calc と同じ） | c4da-2fc6 |

## 3. 渡した道具と制限（`gx_run.py` の `options()`・定数）

| 項目 | 値 |
|---|---|
| 送り方 | Claude Agent SDK（claude-agent-sdk 0.2.179）から Claude Code CLI 2.1.319 を起動 |
| モデル・推論の強さ | `claude-sonnet-5-5`・effort high |
| 考える設定 | adaptive（表示は要約） |
| システムプロンプト | 空。設定の読み込み元なし・MCP サーバなし |
| 道具（計算の道具の条件） | Read・Glob・Grep・Bash |
| 道具（自分で調べる 2 条件） | Read・Glob・Grep・Bash・WebSearch・WebFetch |
| ファイルの範囲 | 1 問ごとの作業用フォルダの中だけ（外を読む Read・Glob・Grep は拒否） |
| Bash | サンドボックスの中で実行し、ネットワークは許可しない |
| Web の回数 | 1 問あたり WebSearch 10 回・WebFetch 10 回まで |
| Web の禁止先 | 評価用データの取得元の host の一覧（段階1・2 の評価用の 240 表から機械で作った 98 行）・自治体の host の形（city・town・vill・pref・ku の .jp）・データの収集や写しのサイト（lg.jp・data.go.jp・ckan.jp・bodik.jp・github.com・archive.org・kaggle.com・huggingface.co・e-stat.go.jp など 19）。WebSearch には禁止の一覧（28 行）を毎回付ける |
| 往復の上限 | 30 ターン |
| 1 問の時間の上限 | 900 秒 |
| 出力の上限 | 1 応答 17,000 トークン（環境変数 CLAUDE_CODE_MAX_OUTPUT_TOKENS） |
| 費用の上限 | 1 問の見積り額 5 米ドル |

未確認: 確証用の評価セット（FIN-in）の 38 表の取得元の host が、上の禁止の一覧に入っていたか（一覧は段階1・2 の評価用の表から作った物）。
