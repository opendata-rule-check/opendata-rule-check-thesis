"""卒業研究のハーネス v4 の部品（公開版）。"""

PROMPT_A_HEADER = """以下は、日本の複数の自治体が公開しているオープンデータで、住居表示の番地部分
(本来「M-N」の形式。Mが先の数字、Nが後の数字)が、Excelによって誤って日付として
解釈され、「M月N日」という表示に化けてしまった値です。

それぞれの値について、化ける前の元の表記を推測し、"M-N" の形式(半角ハイフン)で
答えてください。

入力:
{items}

出力形式: 入力の番号をキー、"M-N"形式の文字列を値とする JSON オブジェクトのみを
出力してください(例: {{"1": "18-9", "2": "1-25"}})。説明文やコードブロックは不要です。
"""

PROMPT_B_HEADER = """以下は、日本の複数の自治体が公開しているオープンデータで、住居表示の番地部分
(本来「M-N」の形式。Mが先の数字、Nが後の数字)が、Excelによって誤って日付として
解釈され、「M月N日」という表示に化けてしまった値です。

参考情報として、同じ行の「所在地_連結表記」列(こちらは番地部分も含めて正しく
表記されています)もあわせて示します。

それぞれの値について、所在地_連結表記から正しい番地表記を読み取り、"M-N" の形式
(半角ハイフン)で答えてください。

入力:
{items}

出力形式: 入力の番号をキー、"M-N"形式の文字列を値とする JSON オブジェクトのみを
出力してください(例: {{"1": "18-9", "2": "1-25"}})。説明文やコードブロックは不要です。
"""

def build_prompt_a(batch: list[dict]) -> str:
    lines = [f"{i+1}. {b['dateified']}" for i, b in enumerate(batch)]
    return PROMPT_A_HEADER.format(items="\n".join(lines))

def build_prompt_b(batch: list[dict]) -> str:
    lines = [f"{i+1}. 日付化した値: {b['dateified']} / 所在地_連結表記: {b['joined_repr']}"
              for i, b in enumerate(batch)]
    return PROMPT_B_HEADER.format(items="\n".join(lines))
