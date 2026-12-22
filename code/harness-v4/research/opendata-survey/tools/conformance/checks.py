"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import datetime as _dt
import re
import unicodedata
from collections import Counter, defaultdict

from .schema_index import Item, norm_exact, norm_loose

KIND_JA = {
    "structure": "構造（形式・文字コード・見出し）",
    "column_name": "列名の相違",
    "missing_item": "項目の欠落",
    "format": "書式の違反",
    "value_broken": "値の壊れ",
    "identity": "一意性・参照",
}
LEVEL_JA = {"violation": "違反", "deviation": "逸脱（明文なし）", "gap": "欠落・原則からの逸脱",
            "ambiguous": "国の文書が食い違う", "info": "観察"}
DIFF_JA = {"D1": "規則だけで直せる", "D2": "参照データで直せる", "D3": "意味の判断が要る", "D4": "直せない（元が無い）"}

REG: dict[str, tuple[str, str, str, str, str]] = {

    "E-EXT-XLSX": ("structure", "deviation", "D1", "DA-ODBP-02(解釈)", "拡張子 .csv だが実体は XLSX"),
    "E-EXT-MISMATCH": ("structure", "deviation", "D1", "DA-ODBP-02(解釈)", "拡張子と実体の形式が違う（XLS・HTML 等）"),
    "E-ENC-UTF16": ("structure", "deviation", "D1", "DA-ODBP-02(解釈)", "実体が UTF-16"),
    "E-ENC-NOT-UTF8": ("structure", "info", "D1", "定義書A/C/D に規定なし（B は UTF-8: DA-MSODS-B-01）", "文字コードが UTF-8 でない（CP932 等）"),
    "E-ENC-NOT-UTF8-B": ("structure", "violation", "D1", "DA-MSODS-B-01", "支援制度情報が UTF-8 でない"),
    "E-NOT-CSV": ("structure", "info", "D1", "DA-ODBP-07", "CSV ではなく XLSX/XLS/JSON で公開"),
    "E-DELIM-NOT-COMMA": ("structure", "info", "D1", "—", "区切りがカンマでない（タブ・セミコロン）"),
    "E-NEWLINE-MIX": ("structure", "deviation", "D1", "—", "改行コードの混在"),
    "E-UNREADABLE": ("structure", "deviation", "D3", "DA-ODBP-02(解釈)", "表として読めない（文字化け・壊れ）"),
    "S-MULTISHEET": ("structure", "deviation", "D3", "MIC-STAT-2-1(準用)", "複数シート"),
    "S-MERGED-CELL": ("structure", "deviation", "D1", "MIC-STAT-1-4(準用)", "セルの結合"),
    "S-HIDDEN-ROWCOL": ("structure", "deviation", "D1", "—", "非表示の行・列"),
    "S-DRAWING-OBJ": ("structure", "info", "D4", "MIC-STAT-1-7(準用)", "図形・画像"),
    "V-FORMULA": ("structure", "deviation", "D1", "MIC-STAT-1-7(準用)", "数式が残る"),
    "S-TITLE-ROWS": ("structure", "deviation", "D1", "DA-MSODS-ITEM(解釈: 1行目が項目名)", "見出しより上に表題・空行"),
    "S-BODY-NONDATA": ("structure", "deviation", "D3", "MIC-STAT-2-1(準用)", "本文中の表題・小計・注記・繰り返し見出し（表が複数）"),
    "S-HDR-MULTIROW": ("structure", "deviation", "D3", "—", "複数行の見出しの疑い"),
    "S-HDR-DUP": ("structure", "deviation", "D3", "MIC-STAT-1-6(準用)", "同じ列名が複数"),
    "S-HDR-EMPTY": ("structure", "deviation", "D3", "MIC-STAT-1-6(準用)", "列名が空（値のある列）"),
    "S-HDR-EMPTY-BLANKCOL": ("structure", "info", "D1", "—", "列名も値も空の列（Excel の余白）"),
    "S-HDR-MEANINGLESS": ("structure", "deviation", "D3", "—", "意味の分からない列名（Column1 等）"),
    "S-RAGGED": ("structure", "deviation", "D3", "—", "列数が揃わない行"),
    "S-EMPTY-ROW": ("structure", "deviation", "D1", "MIC-STAT-2-1(準用)", "本文中の空行"),
    "S-FIELD-NEWLINE": ("format", "violation", "D1", "DA-MSODS-COM-04", "セル内の改行"),

    "H-TYPO": ("column_name", "deviation", "D1", "DA-MSODS-ITEM", "列名の1文字違い（誤記。例 所在地_連結標記）"),
    "H-NORMALIZED": ("column_name", "deviation", "D1", "DA-MSODS-ITEM", "列名が全角半角・空白・括弧だけ違う"),
    "H-LEGACY": ("column_name", "deviation", "D1", "DA-MSODS-GEN-01", "旧2.1版の列名のまま"),
    "H-ENGLISH": ("column_name", "deviation", "D1", "DA-MSODS-ITEM", "列名が定義書の英語名（項目名は日本語）"),
    "H-SYNONYM": ("column_name", "deviation", "D3", "DA-MSODS-ITEM", "標準と違う名前（同義語）"),
    "H-SAMPLE-VARIANT": ("column_name", "ambiguous", "D1", "食い違い #12", "国のサンプルの見出し（定義書の項目名と違う）"),
    "H-CONFLICT-VARIANT": ("column_name", "ambiguous", "D1", "食い違い #11", "国の文書で表記が割れている列名"),
    "H-NONSTD": ("column_name", "deviation", "D3", "DA-MSODS-ITEM", "標準に無い列（独自の列・意味の判断が要る）"),
    "H-DUP-ITEM": ("column_name", "deviation", "D3", "DA-MSODS-ITEM", "同じ標準項目に当たる列が複数"),
    "M-LATLON-COLNAME": ("column_name", "deviation", "D1", "DA-GIF-444-01", "座標の列名が非標準（X/Y 等）"),
    "H-ORDER": ("column_name", "info", "D1", "—", "列の並びが定義書の順でない"),

    "M-REQUIRED-MISSING": ("missing_item", "violation", "D4", "DA-MSODS-GEN-04", "必須項目の列が無い"),
    "M-RECOMMENDED-MISSING": ("missing_item", "gap", "D4", "DA-MSODS-GEN-04", "推奨項目の列が無い"),
    "M-CONDITIONAL-MISSING": ("missing_item", "gap", "D4", "DA-MSODS-GEN-04", "条件付き項目の列が無い"),
    "M-OPTIONAL-MISSING": ("missing_item", "info", "D4", "DA-MSODS-GEN-04", "任意項目の列が無い"),
    "M-REQUIRED-BLANK": ("missing_item", "gap", "D4", "DA-MSODS-COM-06", "必須項目の値が空の行（行は残す規則なので違反ではない）"),
    "V-LATLON-MISSING": ("missing_item", "gap", "D2", "DA-GIF-444-01", "座標の列があるのに値が空"),

    "F-LGCODE-FORMAT": ("format", "violation", "D1", "DA-MSODS-COM-ID-CODE", "団体コードが6桁の半角数字でない"),
    "F-LGCODE-5DIGIT": ("format", "ambiguous", "D2", "食い違い #24・#7", "団体コードが5桁（検査数字なし）"),
    "F-ID-BLANK": ("identity", "violation", "D1", "DA-MSODS-COM-ID", "ID が空"),
    "F-ID-CHARSET": ("format", "violation", "D1", "DA-MSODS-COM-ID", "ID に使えない文字"),
    "F-ID-UPPER": ("format", "ambiguous", "D1", "食い違い #8", "ID に大文字・英字（国の記入例どおり）"),
    "F-DATE": ("format", "violation", "D1", "DA-MSODS-COM-DATE / DA-GIF-441-01", "日付が YYYY-MM-DD でない"),
    "F-DATE-TEXT": ("format", "violation", "D3", "DA-MSODS-COM-DATE", "日付の列に日付でない文"),
    "F-DATE-WAREKI": ("format", "violation", "D1", "DA-GIF-441-05", "日付が和暦"),
    "F-DATE-SLASH": ("format", "ambiguous", "D1", "食い違い #3", "日付が YYYY/MM/DD（定義書B の書式）"),
    "F-DATE-HYPHEN-CHAR": ("format", "ambiguous", "D1", "食い違い #4", "日付のハイフンが ASCII でない（国の記入例どおり）"),
    "F-TIME": ("format", "violation", "D1", "DA-MSODS-COM-TIME / DA-GIF-441-03", "時刻が hh:mm でない（0埋め・24時間）"),
    "F-TIME-TEXT": ("format", "violation", "D3", "DA-MSODS-COM-TIME", "時刻の列に時刻でない文"),
    "F-DOW": ("format", "violation", "D1", "DA-MSODS-COM-DOW / DA-GIF-441-02", "曜日が規則の書き方でない（月曜日・月～金 等）"),
    "F-DOW-TEXT": ("format", "info", "D3", "DA-GIF-441-02（特定日・繰り返しは自由記述とする）", "曜日の列に文（平日・年中無休・第2土曜 等。GIF は自由記述を認める）"),
    "F-TEL-STYLE": ("format", "info", "D1", "DA-GIF-445-01（本文は半角ハイフン区切りを定め、括弧は任意。例は括弧つき）", "電話番号が GIF・定義書の例の「(市外局番)」の形でない（ハイフン区切り。本文上は可）"),
    "F-TEL-STYLE-AMB": ("format", "info", "D1", "食い違い #9", "電話番号の形（形式欄と記入例が食い違う表）"),
    "F-TEL-PAREN-LOCAL": ("format", "violation", "D1", "DA-GIF-445-01（括弧は市内でなく市外局番に）", "電話番号の括弧が市内局番に付いている"),
    "F-TEL-DIGITS": ("format", "violation", "D2", "DA-GIF-445-01", "電話番号が区切りなしの数字（市外局番の表が要る）"),
    "F-TEL-NOAREA": ("format", "violation", "D2", "DA-GIF-445-01", "電話番号に市外局番が無い（地域の表が要る）"),
    "F-TEL-ANNOT": ("format", "violation", "D1", "DA-GIF-445-02", "電話番号に（代表）等の注記"),
    "F-TEL-CHAR": ("format", "violation", "D1", "DA-GIF-445-01（半角数字・半角ハイフン）", "電話番号の区切り・括弧の文字が違う（ー・‐・空白・【】 等）"),
    "F-TEL-INVALID": ("format", "violation", "D3", "DA-GIF-445-01", "電話番号として読めない"),
    "F-TEL-MULTI-SEP": ("format", "violation", "D1", "DA-MSODS-COM-TEL", "複数の電話番号の区切りが「 / 」でない"),
    "F-TEL-MULTI-AMB": ("format", "ambiguous", "D1", "食い違い #1", "複数の電話番号の併記（A は可・C/D は不可）"),
    "F-EXT": ("format", "violation", "D1", "DA-MSODS-COM-EXT", "内線番号が半角数字でない"),
    "F-POSTAL": ("format", "violation", "D3", "DA-GIF-443-01", "郵便番号として読めない"),
    "F-POSTAL-HYPHEN": ("format", "gap", "D1", "DA-GIF-443-01（区切りなし7桁を推奨）", "郵便番号がハイフン入り・〒付き（GIF は区切りなしの7桁を推奨）"),
    "F-POSTAL-AMB": ("format", "ambiguous", "D1", "記入例がハイフン入り（定義書C 24）", "郵便番号のハイフン（記入例どおり）"),
    "F-POSTAL-SHORT": ("value_broken", "deviation", "D2", "DA-GIF-443-01", "郵便番号が7桁未満（先頭0落ちの疑い）"),
    "F-HOUJIN": ("format", "violation", "D2", "NTA-HOUJIN-01", "法人番号が13桁の数字でない"),
    "F-HOUJIN-CHECK": ("identity", "violation", "D2", "NTA-HOUJIN-02", "法人番号の検査用数字が合わない"),
    "F-HOUJIN-EXAMPLE": ("value_broken", "ambiguous", "D2", "食い違い #16", "法人番号が定義書の記入例のまま"),
    "F-MACHIAZA": ("format", "violation", "D2", "DA-ABR-01", "町字ID が7桁の数字でない"),
    "F-MACHIAZA-HYPHEN": ("format", "ambiguous", "D1", "食い違い #5", "町字ID がハイフン入り（定義書の記入例どおり）"),
    "F-URI": ("format", "deviation", "D1", "定義書の形式欄（URL。スキームの明記は無い）", "URL が http(s):// で始まらない"),
    "F-VOCAB": ("format", "violation", "D1", "定義書の統制語彙・DA-MSODS-COM-YESNO/OKNG", "統制語彙にない値（言い換えで直せる）"),
    "F-VOCAB-TEXT": ("format", "violation", "D3", "定義書の統制語彙", "統制語彙にない値（意味の判断が要る）"),
    "F-VOCAB-AMB": ("format", "ambiguous", "D1", "食い違い #10・#14・#17", "国の文書で語彙・参照が割れている項目の値"),
    "F-NUMBER": ("format", "violation", "D1", "定義書の形式欄（数値・半角数字）", "数値の列に桁区切り・単位・全角"),
    "F-NUMBER-TEXT": ("format", "violation", "D3", "定義書の形式欄（数値・半角数字）", "数値の列に数値でない文"),
    "F-PATTERN": ("format", "violation", "D1", "定義書の形式欄", "形式欄の書式に合わない"),
    "F-LATLON-NONDEC": ("format", "violation", "D1", "DA-GIF-444-01", "座標が10進の数でない（度分秒・文字）"),
    "F-LATLON-PRECISION": ("format", "gap", "D2", "DA-GIF-444-01（原則）", "座標が小数点以下6桁未満"),
    "F-KANA": ("format", "violation", "D1", "DA-MSODS-COM-KANA / COM-02", "カナの列にひらがな・ハイフン（長音でない）"),
    "F-FULLWIDTH-ALNUM": ("format", "violation", "D1", "DA-MSODS-COM-01", "英数字が全角"),
    "F-HALFWIDTH-KANA": ("format", "violation", "D1", "DA-MSODS-COM-02", "半角カタカナ"),
    "F-ENV-CHAR": ("format", "violation", "D1", "DA-MSODS-COM-03", "機種依存文字（①・㈱・Ⅱ 等）"),
    "V-THOUSAND-SEP": ("format", "deviation", "D1", "MIC-STAT-1-3(準用)", "桁区切りのカンマ"),
    "V-UNIT-IN-NUM": ("format", "deviation", "D1", "MIC-STAT-1-3(準用)", "数値に単位"),
    "V-NONNUM-IN-NUMCOL": ("format", "deviation", "D3", "MIC-STAT-1-13(準用)", "数値の列に「-」「該当なし」等"),
    "V-TEL-FORMAT-MIX": ("format", "deviation", "D1", "DA-GIF-445-01", "電話番号の書き方が列の中で混在"),
    "V-TIME-FORMAT-MIX": ("format", "deviation", "D1", "DA-GIF-441-03", "時刻の書き方が列の中で混在"),
    "V-POSTAL-HYPHEN-MIX": ("format", "deviation", "D1", "DA-GIF-443-01", "郵便番号のハイフン有無が混在"),
    "V-ERA-MIX": ("format", "violation", "D1", "DA-GIF-441-05", "和暦と西暦の混在"),
    "V-WAREKI-ONLY": ("format", "violation", "D1", "DA-GIF-441-05", "和暦だけ（西暦が無い）"),
    "V-MULTI-IN-CELL": ("format", "deviation", "D3", "MIC-STAT-1-2(準用)・DA-MSODS-COM-05", "1セルに複数の値（「;」以外の区切り）"),
    "V-WIDTH-MIX": ("format", "deviation", "D1", "DA-MSODS-COM-01", "全角数字と半角数字が列の中で混在"),

    "V-EXP-NOTATION": ("value_broken", "deviation", "D4", "—", "指数表記で桁が落ちた（1.31E+11）"),
    "V-DATE-COERCED": ("value_broken", "deviation", "D2", "—", "番地などが日付に化けた（1-25 → 1月25日・25-Jan）"),
    "V-DATE-SERIAL": ("value_broken", "deviation", "D1", "—", "日付・時刻の列に Excel の通し番号（45000・0.375 等）"),
    "F-LGCODE-LEADING-ZERO": ("value_broken", "ambiguous", "D2", "食い違い #7", "団体コードの先頭0落ち（国の記入例と同じ形）"),
    "V-LEADING-ZERO-LOST": ("value_broken", "deviation", "D2", "—", "先頭0落ちの疑い（郵便番号）"),
    "V-TRAILING-SPACE": ("value_broken", "deviation", "D1", "MIC-STAT-1-5(準用)", "前後の余分な空白"),
    "V-FULLWIDTH-BLANK": ("value_broken", "deviation", "D1", "MIC-STAT-1-5(準用)", "全角空白だけのセル"),
    "V-LATLON-NONNUM": ("value_broken", "deviation", "D3", "DA-GIF-444-01", "座標に数でない値"),
    "V-LATLON-OUT-OF-RANGE": ("value_broken", "deviation", "D3", "—", "座標が日本の範囲外（0 や平面直角座標の疑い）"),
    "V-LATLON-SWAPPED": ("value_broken", "deviation", "D1", "—", "緯度と経度が入れ替わり"),

    "F-ID-DUP": ("identity", "violation", "D3", "DA-MSODS-COM-ID", "ID の重複"),
    "S-DUP-ROW": ("identity", "deviation", "D3", "—", "まったく同じ行の重複"),
    "F-LGCODE-CHECKDIGIT": ("identity", "violation", "D2", "MIC-LGCODE-04", "団体コードの検査数字が合わない"),
    "F-LGCODE-UNKNOWN": ("identity", "violation", "D2", "MIC-LGCODE-05", "団体コードがコード表に無い（廃止・誤記）"),
    "F-LGCODE-OTHER": ("identity", "info", "D2", "DA-MSODS-FN-03", "団体コードが公開元と違う（都道府県の一括公開等もありうる）"),

    "S-COL-ALL-EMPTY": ("structure", "info", "D4", "DA-MSODS-COM-06", "列はあるが全行が空"),
    "S-COL-CONSTANT": ("structure", "info", "D1", "—", "全行が同じ値の列"),
    "V-PARTIAL-BLANK": ("missing_item", "info", "D4", "DA-MSODS-COM-06", "一部の行だけ空"),
    "M-NO-LATLON-COL": ("missing_item", "info", "D2", "—", "座標の列そのものが無い"),

    "V-ADDR-SERIAL": ("value_broken", "deviation", "D2", "—",
                      "番地の列に5桁の数（番地が日付に化け、表計算ソフトの通し番号になった疑い）"),

    "F-ID-UPPER-CD": ("format", "ambiguous", "D1", "食い違い #8", "ID に大文字（定義書C・D の表）"),
    "F-ID-LOWER-CD": ("format", "ambiguous", "D1", "食い違い #8・#9",
                      "ID に小文字英字（定義書C・D の表。共通ルールどおり・形式欄は「半角数字」）"),
    "F-DATE-HYPHEN-B": ("format", "ambiguous", "D1", "食い違い #3", "日付が YYYY-MM-DD（定義書B の表。B は YYYY/MM/DD）"),
    "F-VOCAB-YESNO": ("format", "ambiguous", "D1", "食い違い #9（飲食可否）",
                      "飲食可否が「有」「無」（項目の説明・記入例どおり。共通ルールは「可」「否」）"),
    "F-VOCAB-VARIANT": ("format", "ambiguous", "D1", "食い違い #10・#17",
                        "語彙の表記ゆれ（告示・国の一覧の書き方。意味は定義書の語と同じ）"),
    "F-NUMBER-SIGNED": ("format", "ambiguous", "D1", "#26（候補）",
                        "高度の値が負の数・小数（項目の説明「地下1階は-1,中2階は1.5」どおり。形式欄は「半角数字」）"),

    "F-VOCAB-YESNO-ALT": ("format", "violation", "D3", "定義書の統制語彙",
                          "可否の項目の「有」「無」（記入例は「可」。定義書A 注10 の置き換え。見方 f では規則どおり）"),

    "F-VOCAB-AMB-YN": ("format", "ambiguous", "D1", "食い違い #14", "C・D の可否の項目の「有」「無」（見方 f では規則どおり）"),
    "F-VOCAB-AMB-FIX": ("format", "ambiguous", "D1", "食い違い #14", "C・D の可否の項目の、言い換えで直せる値（見方 f では F-VOCAB）"),
    "F-VOCAB-AMB-TEXT": ("format", "ambiguous", "D1", "食い違い #14", "C・D の可否の項目の、ほかの値（見方 f では F-VOCAB-TEXT）"),

    "F-ID-UPPER-NEW": ("format", "violation", "D1",
                       "定義書A 第3.07版 データ項目特記事項 D21〜D27（2025-05-01。作った時点の版で測る＝物差し ⑥。判断の記録 問3）",
                       "ID に大文字（定義書A・B の表。2025-05-01 以後に作った・作り直したファイル）"),
    "F-VOCAB-YESNO-MIX": ("format", "deviation", "D1", "判断の記録 問1（No.9。1 つの列は 1 組の語）",
                          "可否の項目の 1 つの列に「可」「否」と「有」「無」が混ざる（列ごとに 1 件）"),
}

VIEWS = ("old", "now", "p", "all", "f")

TREATMENTS = ("now", "p", "all")
VIEW_JA = {"old": "直す前の分類（10-10 の集計と同じ分け方）",
           "now": "いまの扱い（定義書と様式を基準・食い違いは違反に数えない。飲食可否の「有」「無」・高度の値の負の数と小数は食い違い）",
           "p": "主: 優先の物差し P1〜P6（法の読み方の当てはめで、国の文書が定めた順番ではない）",
           "all": "3: 食い違いもすべて違反に数える",
           "f": "確定: 判断の記録 の確定の表。p を引き継ぎ、問1〜問3・問5 で変わる所だけ変える"}

P_OVERRIDE: dict[str, tuple[str, str, str, str, str]] = {
    "F-DATE-SLASH": ("format", "violation", "D1", "DA-MSODS-COM-DATE / DA-GIF-441-01（食い違い #3。A・C・D は GIF に委ねる＝P3）",
                     "日付が YYYY/MM/DD（定義書A・C・D の表。B の表では月日の0埋めが無いもの）"),
    "F-DATE-HYPHEN-CHAR": ("format", "violation", "D1", "DA-MSODS-COM-DATE / DA-GIF-441-01（半角。食い違い #4＝記入例の誤記・P2）",
                           "日付のハイフンが ASCII でない（国の記入例の誤記どおり）"),
    "F-LGCODE-5DIGIT": ("format", "violation", "D1", "DA-MSODS-COM-ID-CODE・MIC-LGCODE（6桁。食い違い #24・P4）",
                        "団体コードが5桁（検査数字なし。計算で足せる）"),
    "F-LGCODE-LEADING-ZERO": ("value_broken", "violation", "D2", "DA-MSODS-COM-ID-CODE（6桁・先頭0埋め。食い違い #7・P2・P4）",
                              "団体コードの先頭0落ち（国の記入例の誤記と同じ形）"),
    "F-MACHIAZA-HYPHEN": ("format", "violation", "D1", "DA-ABR-01（7桁。食い違い #5・P4）", "町字ID がハイフン入り（国の記入例の誤記どおり）"),
    "F-HOUJIN-EXAMPLE": ("value_broken", "violation", "D2", "NTA-HOUJIN-01/02（食い違い #16・P4）", "法人番号が定義書の記入例のまま（架空の値）"),
    "F-TEL-MULTI-AMB": ("format", "violation", "D1", "定義書C・D の共通ルール「複数の番号の併記は不可」（食い違い #1・P3）",
                        "複数の電話番号の併記（定義書C・D の表。C・D は不可）"),
    "F-ID-UPPER": ("format", "ambiguous", "D1", "食い違い #8（定義書A は 3.07 で文字の一覧に変更・旧1行と記入例が残る。P5・P6）",
                   "ID に大文字（定義書A・B の表。3.06 以前の規則・国の記入例どおり）"),
    "F-ID-UPPER-CD": ("format", "violation", "D1", "DA-MSODS-COM-ID（C・D の共通ルールは小文字だけ。食い違い #8・P2）",
                      "ID に大文字（定義書C・D の表。C・D の共通ルールは小文字だけ）"),
    "H-SAMPLE-VARIANT": ("column_name", "deviation", "D1", "DA-MSODS-ITEM（食い違い #12・P2）", "国のサンプルの見出し（定義書の項目名と違う）"),
    "H-CONFLICT-VARIANT": ("column_name", "deviation", "D1", "DA-MSODS-ITEM（食い違い #11・P2）", "国の文書で表記が割れている列名"),
    "F-VOCAB-VARIANT": ("format", "deviation", "D1", "定義書の統制語彙（食い違い #10・#17。P3: 定義書の語へ寄せる）",
                        "語彙の表記ゆれ（告示・国の一覧の書き方。意味は定義書の語と同じ）"),
    "F-VOCAB-AMB": ("format", "ambiguous", "D1", "食い違い #14", "可否の値（定義書C・D の共通ルールに規定が無い＝参照切れ）"),
}
P_DROP = {"F-ID-LOWER-CD",
          "F-NUMBER-SIGNED"}
P_RENAME = {"F-POSTAL-AMB": "F-POSTAL-HYPHEN"}

PART_CODES = {"F-ID-UPPER", "F-DATE-SLASH", "F-VOCAB-TEXT", "F-VOCAB-AMB", "F-NUMBER-TEXT"}
PHEN_NOTE = {"F-ID-UPPER": "conflict#8", "F-ID-UPPER-CD": "conflict#8", "F-ID-LOWER-CD": "conflict#8/#9",
             "F-DATE-HYPHEN-B": "B の表で YYYY-MM-DD", "F-VOCAB-YESNO": "conflict#9", "F-NUMBER-SIGNED": "conflict#26"}

YESNO_CONFLICT = {"飲食可否": {"有", "無"}}

SIGNED_NUMBER_ITEMS = {"高度の値"}

F_RULES: tuple[tuple[str, str, str, str], ...] = (
    ("1", "電話番号の複数記載", "確定（問5）", "F-TEL-MULTI-AMB（C・D の表の併記）は違反、A の表の「 / 」の併記は問題なし＝p のまま"),
    ("2", "座標参照系", "確定（案どおり）", "照合の規則に無い（数えない）"),
    ("3", "日付の書式", "確定（問2・問5）",
     "F-DATE-HYPHEN-B（B の表の YYYY-MM-DD）→ 問題なし。F-DATE-SLASH（A・C・D の表の「/」）は違反＝p のまま。"
     "B の表の YYYY/MM/DD は照合が数えない＝p のまま"),
    ("4", "日付の記入例の文字", "確定（案どおり）", "F-DATE-HYPHEN-CHAR は違反＝p のまま"),
    ("5", "町字ID", "確定（案どおり）", "F-MACHIAZA-HYPHEN は違反＝p のまま"),
    ("6", "定義書B の対象地域コード", "確定（案どおり）", "照合の規則に無い（数えない）"),
    ("7", "団体コードの記入例", "確定（案どおり）", "F-LGCODE-LEADING-ZERO は違反＝p のまま"),
    ("8", "ID の文字の規則", "確定（問3）",
     "F-ID-UPPER（A・B の表）→ 作った日 < 2025-05-01 は問題なし／≥ 2025-05-01 は F-ID-UPPER-NEW（違反）／"
     "作った日が分からない は F-ID-UPPER（食い違いのまま）。F-ID-UPPER-CD（C・D の表）は違反＝p のまま"),
    ("9", "形式欄と記入例（44 項目）", "確定（案どおり）", "記入例どおりは規則どおり（F-TEL-STYLE-AMB は観察 など）＝p のまま"),
    ("9 のうち", "飲食可否・車椅子可", "確定（問1）",
     "F-VOCAB-YESNO・F-VOCAB-YESNO-ALT（「有」「無」）→ 問題なし。1 つの列に「可」「否」と「有」「無」→ "
     "F-VOCAB-YESNO-MIX（逸脱）を列ごとに 1 件。ほかの値（○・1 など）は F-VOCAB・F-VOCAB-TEXT の違反＝p のまま"),
    ("10", "消防水利の種別の語", "確定（問4）", "F-VOCAB-VARIANT（conflict#10）は逸脱＝p のまま（数を変えない）"),
    ("11", "災害種別の項目名", "確定（問4）", "H-CONFLICT-VARIANT は逸脱＝p のまま（数を変えない）"),
    ("12", "見本の見出し", "確定（問4）", "H-SAMPLE-VARIANT は逸脱＝p のまま（数を変えない）"),
    ("13", "区分の凡例（○）", "確定（案どおり）", "○＝推奨。M-RECOMMENDED-MISSING は欠落（gap）＝p のまま"),
    ("14", "共通ルールの範囲", "確定（No.14。定義書A の規則を当てる）",
     "C・D の表の可否の項目（F-VOCAB-AMB conflict#14）にも問1 と同じ決め: F-VOCAB-AMB-YN（「有」「無」）→ 問題なし、"
     "1 つの列に 2 組 → F-VOCAB-YESNO-MIX（逸脱）、F-VOCAB-AMB-FIX → F-VOCAB（違反）、F-VOCAB-AMB-TEXT → F-VOCAB-TEXT（違反）"),
    ("15", "言語コード", "確定（案どおり）", "照合の規則に無い（数えない）"),
    ("16", "法人番号の記入例", "確定（案どおり）", "F-HOUJIN-EXAMPLE は違反＝p のまま"),
    ("17", "ライセンスの表記", "確定（問4）", "F-VOCAB-VARIANT（conflict#17）は逸脱＝p のまま（数を変えない）"),
    ("18", "参照先の名前の古さ", "確定（案どおり）", "照合の外"),
    ("19", "国自身の全国データ", "確定（案どおり）", "照合の外"),
    ("20", "見出し・番号・語の誤記", "確定（案どおり）", "照合の外"),
    ("21", "国の調査データ自体", "確定（案どおり）", "照合の外"),
    ("22", "避難所・避難場所の ID", "確定（案どおり）", "照合の外"),
    ("23", "全国データの二重系統", "確定（案どおり）", "照合の外"),
    ("24", "団体コードの桁", "確定（案どおり）", "F-LGCODE-5DIGIT は違反＝p のまま"),
    ("25", "参照先の URL の寿命", "確定（案どおり）", "照合の外"),
    ("番号なし", "郵便番号のハイフン", "確定（案どおり）", "F-POSTAL-AMB は F-POSTAL-HYPHEN（gap）にまとめる＝p のまま"),
)

YESNO_F_ITEMS = {"飲食可否", "車椅子可"}
YESNO_UMU, YESNO_KAHI = {"有", "無"}, {"可", "否"}

ID_RULE_SINCE = "2025-05-01"
_ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
F_OVERRIDE: dict[str, tuple[str, str, str, str, str]] = dict(
    P_OVERRIDE,
    **{"F-ID-UPPER": ("format", "ambiguous", "D1",
                      "食い違い #8・判断の記録 問3（作った日の手がかりが無い＝物差し ⑥ で決まらない）",
                      "ID に大文字（定義書A・B の表。作った日が分からない）")})
F_DROP = P_DROP | {"F-DATE-HYPHEN-B",
                   "F-VOCAB-YESNO",
                   "F-VOCAB-YESNO-ALT",
                   "F-VOCAB-AMB-YN"}
F_RENAME = dict(P_RENAME, **{"F-VOCAB-AMB-FIX": "F-VOCAB", "F-VOCAB-AMB-TEXT": "F-VOCAB-TEXT"})

F_ONLY_PHEN = {"F-VOCAB-YESNO-ALT": "F-VOCAB-TEXT",
               "F-VOCAB-AMB-YN": "F-VOCAB-AMB", "F-VOCAB-AMB-FIX": "F-VOCAB-AMB", "F-VOCAB-AMB-TEXT": "F-VOCAB-AMB"}
UMU_PHEN = ("F-VOCAB-YESNO", "F-VOCAB-YESNO-ALT", "F-VOCAB-AMB-YN")

def id_rule_side(file_date: str | None) -> str | None:
    ""
    if not file_date or not _ISO_DAY.match(file_date):
        return None
    return "before" if file_date < ID_RULE_SINCE else "after"

def reg_view(code: str, view: str = "old") -> tuple[str, str, str, str, str]:
    ""
    base = REG[code]
    if view == "p":
        return P_OVERRIDE.get(code, base)
    if view == "f":
        return F_OVERRIDE.get(code, base)
    if view == "all" and base[1] == "ambiguous":
        return (base[0], "violation") + base[2:]
    return base

def phen_of(e: dict, book: str | None) -> list[tuple[str, int]]:
    ""
    code = e["code"]
    if code not in PART_CODES:
        return [(code, e["count"])]
    if e.get("parts"):
        return [(p["code"], p["count"]) for p in e["parts"]]
    note = e.get("note") or ""
    if code == "F-ID-UPPER":
        if note == "conflict#8/#9":
            return [("F-ID-LOWER-CD", e["count"])]
        return [("F-ID-UPPER-CD" if book in ("C", "D") else "F-ID-UPPER", e["count"])]
    if code == "F-DATE-SLASH" and note == "B の表で YYYY-MM-DD":
        return [("F-DATE-HYPHEN-B", e["count"])]
    if code == "F-VOCAB-AMB" and note in ("conflict#10", "conflict#17"):
        return [("F-VOCAB-VARIANT", e["count"])]
    return [(code, e["count"])]

def phen_view(phen: str, view: str, file_date: str | None = None) -> str | None:
    ""
    if view == "f":
        if phen in F_DROP:
            return None
        if phen == "F-ID-UPPER":
            side = id_rule_side(file_date)
            return None if side == "before" else "F-ID-UPPER-NEW" if side == "after" else phen
        return F_RENAME.get(phen, phen)
    phen = F_ONLY_PHEN.get(phen, phen)
    if view == "p":
        if phen in P_DROP:
            return None
        return P_RENAME.get(phen, phen)
    return phen

def phen_level(phen: str, view: str, file_date: str | None = None) -> str | None:
    c = phen_view(phen, view, file_date)
    return None if c is None else reg_view(c, view)[1]

def yesno_mix(e: dict) -> int:
    ""
    kahi = e.get("kahi") or 0
    if not kahi:
        return 0
    umu = sum(p["count"] for p in e.get("parts") or () if p["code"] in UMU_PHEN)
    return min(kahi, umu)

def treat_issues(issues: list[dict], book: str | None, view: str, file_date: str | None = None) -> list[dict]:
    ""
    if view == "old":
        return issues
    out: list[dict] = []
    idx: dict[tuple, int] = {}
    for e in issues:
        segs = phen_of(e, book)
        multi = len(segs) > 1
        for phen, cnt in segs:
            code = phen_view(phen, view, file_date)
            if code is None or cnt <= 0:
                continue
            ne = {k: v for k, v in e.items() if k not in ("parts", "kahi")}
            ne["code"] = code
            ne["count"] = cnt

            if code != e["code"] or REG[code][1] == "ambiguous" or (view == "p" and code in P_OVERRIDE) \
                    or (view == "f" and code in F_OVERRIDE):
                kind, lvl, diff, rule, _ = reg_view(code, view)
                ne.update(kind=kind, level=lvl, difficulty=diff, rule=rule)
            if e["code"] in PART_CODES:
                if code == "F-ID-UPPER-NEW":
                    ne["note"] = f"問3 作った日 {file_date}（{ID_RULE_SINCE} 以後）"
                elif phen in PHEN_NOTE:
                    ne["note"] = PHEN_NOTE[phen]
                elif phen in ("F-VOCAB-TEXT", "F-DATE-SLASH", "F-NUMBER-TEXT") or \
                        (view == "f" and phen in ("F-VOCAB-AMB-FIX", "F-VOCAB-AMB-TEXT")):
                    ne.pop("note", None)
            if multi:
                ne.pop("shapes", None)
            key = (code, e["column"]) if ne["level"] != "ambiguous" else (code, e["column"], ne.get("note"))
            if key in idx:
                m = out[idx[key]]
                m["count"] += cnt
                continue
            idx[key] = len(out)
            out.append(ne)
        if view == "f" and (mix := yesno_mix(e)):
            kind, lvl, diff, rule, _ = reg_view("F-VOCAB-YESNO-MIX", view)
            key = ("F-VOCAB-YESNO-MIX", e["column"])
            if key not in idx:
                idx[key] = len(out)
                out.append({"code": "F-VOCAB-YESNO-MIX", "column": e["column"], "item": e.get("item"), "kind": kind,
                            "level": lvl, "difficulty": diff, "rule": rule, "count": mix, "denom": e.get("denom")})
    return out

SCAN_SUPPRESS = {"M-NO-LATLON-COL", "S-HDR-MEANINGLESS", "E-NOT-CSV", "E-UNREADABLE", "S-RAGGED", "S-EMPTY-ROW", "S-HDR-EMPTY",
                 "V-LEADING-ZERO-LOST"}

STRUCT_PENALTY = {
    "E-EXT-XLSX": 0.3, "E-EXT-MISMATCH": 0.3, "E-ENC-UTF16": 0.1, "E-ENC-NOT-UTF8-B": 0.2, "E-NOT-CSV": 0.1,
    "S-TITLE-ROWS": 0.2, "S-BODY-NONDATA": 0.2, "S-HDR-MULTIROW": 0.2, "S-RAGGED": 0.2,
    "S-MERGED-CELL": 0.1, "S-MULTISHEET": 0.05, "S-HIDDEN-ROWCOL": 0.05, "V-FORMULA": 0.05,
    "S-HDR-EMPTY": 0.1, "S-HDR-DUP": 0.1, "S-HDR-MEANINGLESS": 0.1, "E-NEWLINE-MIX": 0.05, "S-EMPTY-ROW": 0.05,
    "S-FIELD-NEWLINE": 0.1,
}
SEVERE_VALUE_CODES = {"V-EXP-NOTATION", "V-DATE-COERCED", "V-DATE-SERIAL", "V-LATLON-SWAPPED",
                      "V-LATLON-OUT-OF-RANGE", "V-LATLON-NONNUM", "F-LGCODE-LEADING-ZERO", "F-POSTAL-SHORT"}
WEIGHTS = {"col": 0.5, "fmt": 0.2, "struct": 0.15, "val": 0.15}

def shape(v: str, limit: int = 24) -> str:
    out = []
    for ch in str(v)[:limit]:
        o = ord(ch)
        if "0" <= ch <= "9":
            out.append("9")
        elif "０" <= ch <= "９":
            out.append("９")
        elif "a" <= ch <= "z":
            out.append("a")
        elif "A" <= ch <= "Z":
            out.append("A")
        elif 0x3040 <= o <= 0x309F:
            out.append("あ")
        elif 0x30A0 <= o <= 0x30FF and ch != "ー":
            out.append("ア")
        elif 0xFF66 <= o <= 0xFF9F:
            out.append("ｱ")
        elif 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF:
            out.append("漢")
        elif ch in "年月日時分秒曜代表内線〒令和平成昭和":
            out.append(ch)
        else:
            out.append(ch)
    s = "".join(out)
    if len(str(v)) > limit:
        s += "…"
    return s

def is_blank(v) -> bool:
    return str(v or "").strip().strip("　").strip() == ""

def lgcode_checkdigit(code5: str) -> str:
    s = sum(int(d) * w for d, w in zip(code5, (6, 5, 4, 3, 2)))
    return str((11 - s % 11) % 10)

def houjin_ok(s: str) -> bool:
    if not re.fullmatch(r"\d{13}", s):
        return False
    base = s[1:]
    P = 0
    for n, d in enumerate(reversed(base), start=1):
        P += int(d) * (2 if n % 2 == 0 else 1)
    return int(s[0]) == 9 - (P % 9)

DATE_OK = re.compile(r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")
DATE_YEAR = re.compile(r"^\d{4}$")
DATE_ISO_DT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(\+09:00|Z)?$")
DATE_SLASH = re.compile(r"^\d{4}/\d{1,2}/\d{1,2}$")
DATE_UNPAD = re.compile(r"^\d{4}-\d{1,2}-\d{1,2}$")
DATE_ODDHYPHEN = re.compile(r"^\d{4}[‐‑‒–—―−－]\d{1,2}[‐‑‒–—―−－]\d{1,2}$")
DATE_KANJI = re.compile(r"^\d{4}年\d{1,2}月\d{1,2}日$")
DATE_8 = re.compile(r"^(19|20)\d{6}$")
DATE_SERIAL = re.compile(r"^\d{5}(\.0+)?$")
DATE_DT = re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}[ T]\d{1,2}:\d{2}(:\d{2})?$")
WAREKI = re.compile(r"(令和|平成|昭和|大正|明治|R\s*\d|H\s*\d|S\s*\d)")
TIME_OK = re.compile(r"^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$")
TIME_UNPAD = re.compile(r"^\d:[0-5]\d(:[0-5]\d)?$")
TIME_JP = re.compile(r"^\d{1,2}時(\d{1,2}分)?$")
TIME_RANGE = re.compile(r"^\d{1,2}[:：時]\d{0,2}分?\s*[~～〜\-－‐ー]\s*\d{1,2}[:：時]\d{0,2}分?$")
TIME_24 = re.compile(r"^24:00(:00)?$")
DOW_OK = re.compile(r"^(?:[1-7]+|[月火水木金土日祝]+|0?\d{0,2}(Mo|Tu|We|Th|Fr|Sa|Su))(?:\s*;\s*(?:[1-7]+|[月火水木金土日祝]+))*$")
DOW_FIXABLE = re.compile(r"^[月火水木金土日祝曜・、,，;；\s~～〜\-－‐ー及びと]+$")
TEL_PAREN = re.compile(r"^\(\d{2,5}\)\d{1,4}-\d{3,4}$")
TEL_MOBILE = re.compile(r"^0[789]0-\d{4}-\d{4}$")
TEL_FREE = re.compile(r"^0(120|570|800|180)-\d{2,3}-\d{3,4}$")
TEL_HYPHEN = re.compile(r"^\d{2,5}-\d{1,4}-\d{3,4}$")
TEL_DIGITS = re.compile(r"^\d{10,11}$")
TEL_ANNOT = re.compile(r"[（(][^）)]*[^\d\s（）()\-][^）)]*[）)]|内線\S*|代表|直通")
TEL_LOCAL = re.compile(r"^\d{1,4}-\d{4}$")
POSTAL_OK = re.compile(r"^\d{7}$")
POSTAL_HY = re.compile(r"^〒?\s*\d{3}-\d{4}$")
NUM_OK = re.compile(r"^-?\d+(\.\d+)?$")
DIGITS_OK = re.compile(r"^\d*$")
URI_OK = re.compile(r"^https?://\S+$")
ID_OK = re.compile(r"^[a-z0-9\-_.~]+$")
ID_UPPER_OK = re.compile(r"^[A-Za-z0-9\-_.~]+$")
FW_ALNUM = re.compile(r"[０-９Ａ-Ｚａ-ｚ]")
HW_KANA = re.compile(r"[ｦ-ﾟ]")
ENV_CHAR = re.compile(r"[①-⓿Ⅰ-ⅿ㈀-㏿❶-➓]")
HIRAGANA = re.compile(r"[ぁ-ゖ]")
KANA_BADHY = re.compile(r"(?<=[゠-ヿ])[－‐\-―‑−]")
MONTH_NAME = re.compile(r"^(\d{1,2}-(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)|(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-\d{1,2})$", re.I)
JP_MD = re.compile(r"^\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*$")
EXP = re.compile(r"^\s*[+-]?\d+(?:\.\d+)?[Ee][+-]?\d+\s*$")

YES_MAP = {"有り": "有", "あり": "有", "○": "有", "◯": "有", "〇": "有", "有る": "有", "yes": "有", "1": "有",
           "無し": "無", "なし": "無", "×": "無", "ー": "無", "-": "無", "no": "無", "0": "無",
           "可能": "可", "〇可": "可", "不可": "否", "不可能": "否",

           "防火水槽": "防火水そう", "防火用水槽": "防火水そう", "河川": "河川・溝等", "池": "濠・池等", "私設": "私設消火栓"}

class Acc:
    ""

    def __init__(self):
        self.d: dict[tuple[str, str], dict] = {}

    def add(self, code: str, column: str, n: int = 1, denom: int | None = None, item: str | None = None,
            shp: str | None = None, note: str | None = None, level: str | None = None,
            difficulty: str | None = None, part: str | None = None):
        ""
        if n <= 0:
            return
        key = (code, column)
        e = self.d.get(key)
        if e is None:
            kind, lvl, diff, rule, label = REG[code]
            e = {"code": code, "column": column, "item": item, "kind": kind, "level": level or lvl,
                 "difficulty": difficulty or diff, "rule": rule, "count": 0, "denom": denom, "_shapes": Counter()}
            if note:
                e["note"] = note
            self.d[key] = e
        e["count"] += n
        if denom is not None:
            e["denom"] = denom
        if shp is not None:
            e["_shapes"][shp] += 1
        if part is not None:
            e.setdefault("_parts", Counter())[part] += n

    def out(self) -> list[dict]:
        res = []
        for e in self.d.values():
            e = dict(e)
            sh = e.pop("_shapes")
            if sh:
                e["shapes"] = [s for s, _ in sh.most_common(3)]
            parts = e.pop("_parts", None)
            if parts and any(p != e["code"] for p in parts):
                e["parts"] = [{"code": p, "count": c} for p, c in parts.items()]
            res.append(e)
        return res

def check_kinds(it: Item) -> list[str]:
    refs = set(it.rule_refs)
    n = it.name
    ks = []
    if "DA-MSODS-COM-ID-CODE" in refs or (it.pattern == "^[0-9]{6}$" and "コード" in n):
        ks.append("lgcode")
    elif "DA-MSODS-COM-ID" in refs or n == "ID":
        ks.append("id")
    if "DA-MSODS-COM-LATLON" in refs and ("緯度" in n or "経度" in n):
        ks.append("latlon")
    if "DA-MSODS-COM-TEL" in refs or n in ("電話番号", "FAX番号"):
        ks.append("tel")
    if "DA-MSODS-COM-EXT" in refs:
        ks.append("ext")
    if "DA-MSODS-COM-DATE" in refs or it.value_type == "date" or it.pattern.startswith("^([0-9]{4}/"):
        ks.append("date")
    if "DA-MSODS-COM-TIME" in refs or it.value_type == "time":
        ks.append("time")
    if "DA-MSODS-COM-DOW" in refs:
        ks.append("dow")
    if "DA-MSODS-COM-ABR-MACHIAZA" in refs:
        ks.append("machiaza")
    if "郵便番号" in n:
        ks.append("postal")
    if "法人番号" in n:
        ks.append("houjin")
    if it.value_type == "uri":
        ks.append("uri")
    if "DA-MSODS-COM-KANA" in refs or n.endswith("_カナ") or n.endswith("カナ"):
        ks.append("kana")
    vr = it.vocabulary_ref or ""
    if vr and not vr.startswith("EXTERNAL") and not vr.startswith("UNDEFINED"):
        ks.append("vocab")
    elif it.pattern in ("^(有|無)$", "^(可|否)$", "^(0|1)$", "^(TRUE|FALSE)$", "^[1-3]$"):
        ks.append("vocab")
    if not set(ks) & {"lgcode", "id", "latlon", "tel", "ext", "date", "time", "postal", "houjin", "vocab", "machiaza"}:
        if it.pattern == r"^-?[0-9]+(\.[0-9]+)?$":
            ks.append("number")
        elif it.pattern == "^[0-9]*$":
            ks.append("digits")
        elif it.pattern and it.pattern not in ("^[0-9]{6}$",):
            ks.append("pattern")
    return ks

def vocab_allowed(it: Item, index) -> tuple[set[str] | None, str | None]:
    ""
    vr = it.vocabulary_ref or ""
    if vr.startswith("BROKEN-REF"):
        return {"可", "否"}, "conflict#14"
    if vr.startswith("説明文の列挙"):
        body = vr.split(":", 1)[1] if ":" in vr else ""
        vals = {norm_exact(x) for x in body.split(";") if norm_exact(x) and "空欄" not in x}
        return vals, None
    if vr and ":" in vr:
        vals = index.vocab.get(vr)
        if vals:
            return vals, None
    m = re.match(r"^\^\((.+)\)\$$", it.pattern or "")
    if m:
        return set(m.group(1).split("|")), None
    if it.pattern == "^[1-3]$":
        return {"1", "2", "3"}, None
    return None, None

def check_column(colname: str, it: Item, vals: list[str], book: str, index, acc: Acc, row_bad: set,
                 fmt_tally: dict, lg_publisher: str | None = None):
    ""
    kinds = check_kinds(it)
    nb = [(i, str(v).strip()) for i, v in enumerate(vals) if not is_blank(v)]
    if not nb:
        return
    denom = len(nb)
    xbad = {t: 0 for t in TREATMENTS}

    def tally(bad: int, checked: int):
        fmt_tally["checked"] += checked
        fmt_tally["bad"] += bad

    def tr(phen: str, phen_was_bad: bool = False, other_bad: bool = False):
        ""
        old = phen_was_bad or other_bad
        for t in TREATMENTS:
            new = other_bad or phen_level(phen, t) == "violation"
            xbad[t] += int(new) - int(old)

    if "lgcode" in kinds:
        bad = 0
        for i, s in nb:
            t = unicodedata.normalize("NFKC", s)
            if re.fullmatch(r"\d{6}", s):
                if lgcode_checkdigit(s[:5]) != s[5]:
                    acc.add("F-LGCODE-CHECKDIGIT", colname, 1, denom, it.name, shape(s))
                elif not index.is_known_lg_code(s):
                    acc.add("F-LGCODE-UNKNOWN", colname, 1, denom, it.name)
                elif lg_publisher and s != lg_publisher and it.name == "全国地方公共団体コード":
                    acc.add("F-LGCODE-OTHER", colname, 1, denom, it.name)
            elif re.fullmatch(r"\d{5}", s):
                if index.is_known_lg_code("0" + s):
                    acc.add("F-LGCODE-LEADING-ZERO", colname, 1, denom, it.name, shape(s))
                    row_bad.add(i)
                    tr("F-LGCODE-LEADING-ZERO")
                else:
                    acc.add("F-LGCODE-5DIGIT", colname, 1, denom, it.name, shape(s))
                    tr("F-LGCODE-5DIGIT")
            elif EXP.match(s):
                pass
            else:
                acc.add("F-LGCODE-FORMAT", colname, 1, denom, it.name, shape(s),
                        difficulty="D1" if re.fullmatch(r"\d{6}", t) else "D2")
                bad += 1
        tally(bad, denom)

    if "id" in kinds:
        blanks = len(vals) - denom
        if blanks:
            acc.add("F-ID-BLANK", colname, blanks, len(vals), it.name)
        cnt = Counter(s for _, s in nb)
        dup = sum(c - 1 for c in cnt.values() if c > 1)
        if dup:
            acc.add("F-ID-DUP", colname, dup, denom, it.name)
        bad = 0
        letters_ok_book = book in ("A", "B")
        for i, s in nb:
            if EXP.match(s):
                continue
            if ID_OK.match(s):
                if book in ("C", "D") and re.search(r"[a-z]", s):
                    acc.add("F-ID-UPPER", colname, 1, denom, it.name, shape(s), note="conflict#8/#9",
                            part="F-ID-LOWER-CD")
                    tr("F-ID-LOWER-CD")
                continue
            if ID_UPPER_OK.match(s):
                ph = "F-ID-UPPER-CD" if book in ("C", "D") else "F-ID-UPPER"
                acc.add("F-ID-UPPER", colname, 1, denom, it.name, shape(s), note="conflict#8", part=ph)
                tr(ph)
                continue
            t = unicodedata.normalize("NFKC", s)
            if ID_UPPER_OK.match(t):
                acc.add("F-ID-CHARSET", colname, 1, denom, it.name, shape(s), difficulty="D1")
            else:
                acc.add("F-ID-CHARSET", colname, 1, denom, it.name, shape(s), difficulty="D3")
            bad += 1
        _ = letters_ok_book
        tally(bad, denom)

    if "latlon" in kinds:
        bad = 0
        for i, s in nb:
            t = unicodedata.normalize("NFKC", s).replace(",", "")
            if NUM_OK.match(t):
                dec = len(t.split(".", 1)[1]) if "." in t else 0
                if dec < 6:
                    acc.add("F-LATLON-PRECISION", colname, 1, denom, it.name, shape(s))
            elif re.search(r"[度°′″'\"分秒]", t):
                acc.add("F-LATLON-NONDEC", colname, 1, denom, it.name, shape(s), difficulty="D1")
                bad += 1
            elif EXP.match(t):
                pass
            else:
                acc.add("F-LATLON-NONDEC", colname, 1, denom, it.name, shape(s), difficulty="D3")
                bad += 1
        tally(bad, denom)

    if "tel" in kinds:
        bad = 0
        style_amb = (it.example_vs_format or "").startswith("CONFLICT")
        for i, s in nb:
            t = unicodedata.normalize("NFKC", s).strip()
            cell_bad = False
            multi_amb = False
            if TEL_ANNOT.search(t):
                acc.add("F-TEL-ANNOT", colname, 1, denom, it.name, shape(t))
                cell_bad = True
                t = TEL_ANNOT.sub("", t).strip()
            if " / " in t:
                parts = [p.strip() for p in t.split(" / ")]
                if book in ("C", "D"):
                    acc.add("F-TEL-MULTI-AMB", colname, 1, denom, it.name)
                    multi_amb = True
            elif re.search(r"[、,;；/／]|\s{1,}(?=\(?\d)", t) and len(re.findall(r"\d", t)) >= 18:
                parts = [p.strip() for p in re.split(r"[、,;；/／\s]+", t) if p.strip()]
                if book in ("C", "D"):
                    acc.add("F-TEL-MULTI-AMB", colname, 1, denom, it.name)
                    multi_amb = True
                else:
                    acc.add("F-TEL-MULTI-SEP", colname, 1, denom, it.name, shape(t))
                    cell_bad = True
            else:
                parts = [t]
            for p in parts:
                if TEL_PAREN.match(p) or TEL_MOBILE.match(p) or TEL_FREE.match(p):
                    continue
                q = re.sub(r"\s*([‐‑‒–—―−ーｰ])\s*", "-", p.replace("【", "(").replace("】", ")"))
                q = re.sub(r"(?<=\d)\s+(?=\d)", "-", q).replace(")-", ")")
                if q != p and (TEL_PAREN.match(q) or TEL_MOBILE.match(q) or TEL_FREE.match(q) or TEL_HYPHEN.match(q)):
                    acc.add("F-TEL-CHAR", colname, 1, denom, it.name, shape(p))
                    cell_bad = True
                    break
                if TEL_HYPHEN.match(p):
                    acc.add("F-TEL-STYLE-AMB" if style_amb else "F-TEL-STYLE", colname, 1, denom, it.name, shape(p))
                elif TEL_DIGITS.match(p):
                    acc.add("F-TEL-DIGITS", colname, 1, denom, it.name, shape(p))
                    cell_bad = True
                elif TEL_LOCAL.match(p):
                    acc.add("F-TEL-NOAREA", colname, 1, denom, it.name, shape(p))
                    cell_bad = True
                elif re.fullmatch(r"\d{2,5}\(\d{1,4}\)\d{3,4}", p):
                    acc.add("F-TEL-PAREN-LOCAL", colname, 1, denom, it.name, shape(p))
                    cell_bad = True
                elif re.fullmatch(r"\(\d{2,5}\)\d{5,8}", p):
                    acc.add("F-TEL-STYLE", colname, 1, denom, it.name, shape(p), note="括弧の後にハイフンなし")
                else:
                    acc.add("F-TEL-INVALID", colname, 1, denom, it.name, shape(p))
                    cell_bad = True
                break
            if multi_amb:
                tr("F-TEL-MULTI-AMB", other_bad=cell_bad)
            bad += 1 if cell_bad else 0
        tally(bad, denom)

    if "ext" in kinds:
        bad = 0
        for i, s in nb:
            if not all(re.fullmatch(r"\d+", p.strip()) for p in s.split(" / ")):
                acc.add("F-EXT", colname, 1, denom, it.name, shape(s))
                bad += 1
        tally(bad, denom)

    if "date" in kinds:
        b_style = it.pattern.startswith("^([0-9]{4}/")
        bad = 0
        for i, s in nb:
            if b_style:
                if re.fullmatch(r"\d{4}/\d{2}/\d{2}", s):
                    continue
                if DATE_OK.match(s):
                    acc.add("F-DATE-SLASH", colname, 1, denom, it.name, shape(s), note="B の表で YYYY-MM-DD",
                            part="F-DATE-HYPHEN-B")
                    tr("F-DATE-HYPHEN-B")
                    continue
            elif DATE_OK.match(s) or DATE_YEAR.match(s) or DATE_ISO_DT.match(s):
                continue
            if DATE_SLASH.match(s):
                acc.add("F-DATE-SLASH", colname, 1, denom, it.name, shape(s), part="F-DATE-SLASH")
                tr("F-DATE-SLASH")
            elif DATE_ODDHYPHEN.match(s):
                acc.add("F-DATE-HYPHEN-CHAR", colname, 1, denom, it.name, shape(s))
                tr("F-DATE-HYPHEN-CHAR")
            elif DATE_SERIAL.match(s):
                acc.add("V-DATE-SERIAL", colname, 1, denom, it.name, shape(s))
                row_bad.add(i)
                bad += 1
            elif WAREKI.search(s):
                acc.add("F-DATE-WAREKI", colname, 1, denom, it.name, shape(s))
                bad += 1
            elif DATE_UNPAD.match(s) or DATE_KANJI.match(s) or DATE_8.match(s) or DATE_DT.match(s):
                acc.add("F-DATE", colname, 1, denom, it.name, shape(s))
                bad += 1
            elif FW_ALNUM.search(s) and DATE_OK.match(unicodedata.normalize("NFKC", s)):
                acc.add("F-DATE", colname, 1, denom, it.name, shape(s))
                bad += 1
            else:
                acc.add("F-DATE-TEXT", colname, 1, denom, it.name, shape(s))
                bad += 1
        tally(bad, denom)

    if "time" in kinds:
        bad = 0
        for i, s in nb:
            if TIME_OK.match(s):
                continue
            t = unicodedata.normalize("NFKC", s)
            if TIME_OK.match(t) or TIME_UNPAD.match(t) or TIME_JP.match(t) or TIME_RANGE.match(t):
                acc.add("F-TIME", colname, 1, denom, it.name, shape(s))
            elif re.fullmatch(r"0?\.\d+|\d{5}\.\d+", t):
                acc.add("V-DATE-SERIAL", colname, 1, denom, it.name, shape(s), note="Excel の時刻・日時の通し番号")
                row_bad.add(i)
            elif TIME_24.match(t):
                acc.add("F-TIME", colname, 1, denom, it.name, shape(s), difficulty="D3", note="24:00")
            else:
                acc.add("F-TIME-TEXT", colname, 1, denom, it.name, shape(s))
            bad += 1
        tally(bad, denom)

    if "dow" in kinds:
        bad = 0
        for i, s in nb:
            if DOW_OK.match(s):
                continue
            if DOW_FIXABLE.match(s):
                acc.add("F-DOW", colname, 1, denom, it.name)
                bad += 1
            else:
                acc.add("F-DOW-TEXT", colname, 1, denom, it.name)
        tally(bad, denom)

    if "machiaza" in kinds:
        bad = 0
        for i, s in nb:
            if re.fullmatch(r"\d{7}", s):
                continue
            if re.fullmatch(r"\d{4}-\d{3}", s):
                acc.add("F-MACHIAZA-HYPHEN", colname, 1, denom, it.name, shape(s))
                tr("F-MACHIAZA-HYPHEN")
            else:
                acc.add("F-MACHIAZA", colname, 1, denom, it.name, shape(s))
                bad += 1
        tally(bad, denom)

    if "postal" in kinds:
        bad = 0
        ex_hyphen = "-" in (it.example or "")
        for i, s in nb:
            t = unicodedata.normalize("NFKC", s).strip()
            if POSTAL_OK.match(s):
                continue
            if POSTAL_HY.match(t) or POSTAL_OK.match(t.replace("〒", "").strip()):
                if ex_hyphen and re.fullmatch(r"\d{3}-\d{4}", t):
                    acc.add("F-POSTAL-AMB", colname, 1, denom, it.name, shape(s))
                    tr("F-POSTAL-AMB")
                else:
                    acc.add("F-POSTAL-HYPHEN", colname, 1, denom, it.name, shape(s))
            elif re.fullmatch(r"\d{1,6}", t):
                acc.add("F-POSTAL-SHORT", colname, 1, denom, it.name, shape(s))
                row_bad.add(i)
                bad += 1
            else:
                acc.add("F-POSTAL", colname, 1, denom, it.name, shape(s), difficulty="D3")
                bad += 1
        tally(bad, denom)

    if "houjin" in kinds:
        bad = 0
        for i, s in nb:
            t = unicodedata.normalize("NFKC", s).strip()
            if it.example and t == unicodedata.normalize("NFKC", it.example).strip():
                acc.add("F-HOUJIN-EXAMPLE", colname, 1, denom, it.name)
                tr("F-HOUJIN-EXAMPLE")
                continue
            if re.fullmatch(r"\d{13}", t):
                if not houjin_ok(t):
                    acc.add("F-HOUJIN-CHECK", colname, 1, denom, it.name)
                    bad += 1
            elif EXP.match(t):
                pass
            else:
                acc.add("F-HOUJIN", colname, 1, denom, it.name, shape(s))
                bad += 1
        tally(bad, denom)

    if "uri" in kinds:
        bad = 0
        for i, s in nb:
            parts = [p.strip() for p in s.split(";") if p.strip()]
            if all(URI_OK.match(p) for p in parts):
                continue
            if all(URI_OK.match(p) or p.startswith("www.") for p in parts):
                acc.add("F-URI", colname, 1, denom, it.name)
            else:
                acc.add("F-URI", colname, 1, denom, it.name, difficulty="D3")
        tally(bad, denom)

    if "kana" in kinds:
        bad = 0
        for i, s in nb:
            if HIRAGANA.search(s) or KANA_BADHY.search(s):
                acc.add("F-KANA", colname, 1, denom, it.name)
                bad += 1
        tally(bad, denom)

    if "vocab" in kinds:
        allowed, conflict = vocab_allowed(it, index)
        if allowed:
            allowed_loose = {norm_loose(a): a for a in allowed}
            allowed_nohy = {re.sub(r"[\s\-]", "", norm_loose(a)): a for a in allowed}
            bad = 0
            fire_conflict = it.dataset_id == "14_fire_hydrant" and it.name == "種別"
            license_item = "ライセンス" in it.name

            yesno_alt = YESNO_CONFLICT.get(it.name) if (not conflict and set(allowed) == {"可", "否"}
                                                         and (it.example_vs_format or "").startswith("CONFLICT")) else None

            yesno_f = (not conflict and it.name in YESNO_F_ITEMS and set(allowed) == YESNO_KAHI)
            umu_phen = "F-VOCAB-YESNO" if yesno_alt else "F-VOCAB-YESNO-ALT"

            amb14 = conflict == "conflict#14" and set(allowed) == YESNO_KAHI
            n_kahi = 0
            amb_phen = "F-VOCAB-AMB" if conflict else "F-VOCAB-VARIANT"
            for i, s in nb:
                vals_ = [p.strip() for p in s.split(";")] if ";" in s else [s]
                cell_bad = cell_amb = False
                fixable = True
                yes_only = bool(yesno_alt) or yesno_f or amb14
                if (yesno_f or amb14) and all(v in YESNO_KAHI for v in vals_ if v) and any(vals_):
                    n_kahi += 1
                for v in vals_:
                    if not v or v in allowed:
                        continue
                    if v not in (yesno_alt or (YESNO_UMU if (yesno_f or amb14) else ())):
                        yes_only = False
                    lo = norm_loose(v)
                    if conflict:
                        cell_amb = True
                        if not (lo in allowed_loose or YES_MAP.get(v) in allowed or YES_MAP.get(lo) in allowed):
                            fixable = False
                    elif fire_conflict and lo in allowed_loose:
                        cell_amb = True
                    elif license_item and re.sub(r"[\s\-]", "", lo) in allowed_nohy:
                        cell_amb = True
                    elif lo in allowed_loose or YES_MAP.get(v) in allowed or YES_MAP.get(lo) in allowed:
                        cell_bad = True
                    else:
                        cell_bad = True
                        fixable = False
                if cell_bad:
                    if fixable:
                        acc.add("F-VOCAB", colname, 1, denom, it.name)
                    else:
                        yes = yes_only and cell_bad
                        acc.add("F-VOCAB-TEXT", colname, 1, denom, it.name,
                                part=umu_phen if yes else "F-VOCAB-TEXT")
                        if yes:
                            tr(umu_phen, phen_was_bad=True)
                    bad += 1
                elif cell_amb:
                    ph = amb_phen if not amb14 else ("F-VOCAB-AMB-YN" if yes_only else
                                                     "F-VOCAB-AMB-FIX" if fixable else "F-VOCAB-AMB-TEXT")
                    acc.add("F-VOCAB-AMB", colname, 1, denom, it.name, note=conflict or
                            ("conflict#10" if fire_conflict else "conflict#17"), part=ph)
                    tr(ph)
            ent = acc.d.get(("F-VOCAB-TEXT", colname)) if yesno_f else acc.d.get(("F-VOCAB-AMB", colname)) if amb14 else None
            if ent is not None:
                ent["kahi"] = n_kahi
            tally(bad, denom)

    if "number" in kinds or "digits" in kinds:
        rx = NUM_OK if "number" in kinds else DIGITS_OK
        signed_ok = "digits" in kinds and it.name in SIGNED_NUMBER_ITEMS
        bad = 0
        for i, s in nb:
            if rx.match(s):
                continue
            if EXP.match(s):
                continue
            t = unicodedata.normalize("NFKC", s).replace(",", "").strip()
            t2 = re.sub(r"(円|%|人|件|台|個|m|km|㎡|年|月|日|時|分|秒|か所|箇所|床|名|回|台分)$", "", t)
            if rx.match(t) or rx.match(t2):
                acc.add("F-NUMBER", colname, 1, denom, it.name, shape(s))
            else:
                signed = signed_ok and bool(NUM_OK.match(s))
                acc.add("F-NUMBER-TEXT", colname, 1, denom, it.name, shape(s),
                        part="F-NUMBER-SIGNED" if signed else "F-NUMBER-TEXT")
                if signed:
                    tr("F-NUMBER-SIGNED", phen_was_bad=True)
            bad += 1
        tally(bad, denom)

    if "pattern" in kinds:
        try:
            rx = re.compile(it.pattern)
        except re.error:
            rx = None
        if rx:
            bad = 0
            for i, s in nb:
                if not rx.match(s):
                    acc.add("F-PATTERN", colname, 1, denom, it.name, shape(s))
                    bad += 1
            tally(bad, denom)

    for t in TREATMENTS:
        if xbad[t]:
            fmt_tally["xbad@" + t] = fmt_tally.get("xbad@" + t, 0) + xbad[t]

ADDR_NUM_COL = re.compile(r"番地|地番")
ADDR_SERIAL_MIN, ADDR_SERIAL_MAX = 10959, 47483
_EXCEL_EPOCH = _dt.date(1899, 12, 30)

def addr_serial_plausible(n: int) -> bool:
    ""
    if not (ADDR_SERIAL_MIN <= n <= ADDR_SERIAL_MAX):
        return False
    d = _EXCEL_EPOCH + _dt.timedelta(days=n)
    return d.year >= 2000 or d.day == 1

def check_generic(colname: str, vals: list[str], acc: Acc, row_bad: set, dateish: bool):
    ""
    n_fw = n_hk = n_env = 0
    nb = 0
    addr_col = not dateish and bool(ADDR_NUM_COL.search(colname or ""))
    n_ser = 0
    for i, v in enumerate(vals):
        s = str(v)
        if is_blank(s):
            continue
        nb += 1
        if FW_ALNUM.search(s):
            n_fw += 1
        if HW_KANA.search(s):
            n_hk += 1
        if ENV_CHAR.search(s):
            n_env += 1
        st = s.strip()
        if EXP.match(st):
            row_bad.add(i)
        elif not dateish and (JP_MD.match(st) or MONTH_NAME.match(st)):
            row_bad.add(i)
        elif addr_col and DATE_SERIAL.match(st) and addr_serial_plausible(int(float(st))):
            n_ser += 1
            row_bad.add(i)
    if n_fw:
        acc.add("F-FULLWIDTH-ALNUM", colname, n_fw, nb)
    if n_hk:
        acc.add("F-HALFWIDTH-KANA", colname, n_hk, nb)
    if n_env:
        acc.add("F-ENV-CHAR", colname, n_env, nb)
    if not dateish:
        n_mn = sum(1 for v in vals if MONTH_NAME.match(str(v).strip()))
        if n_mn:
            acc.add("V-DATE-COERCED", colname, n_mn, nb, note="月名-数字（英語版 Excel の日付化）")
    if n_ser:
        acc.add("V-ADDR-SERIAL", colname, n_ser, nb, note="番地が日付に化けた疑い")
