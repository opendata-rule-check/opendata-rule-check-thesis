#!/usr/bin/env python3

"""卒業研究のハーネス v4 の部品（公開版）。"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import unicodedata
import zipfile
from collections import Counter, OrderedDict, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
FIX = os.path.join(
    REPO, "research", "thesis-self-organizing-agents", "impl", "tests",
    "fixtures", "opendata",
)
OUT = HERE
RAW = os.path.join(HERE, "raw")

EXP_RE = re.compile(r"^\s*[+-]?\d+(?:\.\d+)?[Ee][+-]?\d+\s*$")
A1_ID_COL_RE = re.compile(r"(ID|Ｉ?Ｄ|番号|コード|code|no\.?)", re.IGNORECASE)

JP_MD_RE = re.compile(r"^\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*$")
YMD_SLASH_RE = re.compile(r"^\s*\d{4}/\d{1,2}/\d{1,2}\s*$")

NUM_RE = re.compile(r"^\s*[+-]?(?:\d+\.?\d*|\.\d+)\s*$")
NUM_COMMA_RE = re.compile(r"^\s*[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?\s*$")

NUM_UNIT_RE = re.compile(r"^\s*[+-]?[\d,]+(?:\.\d+)?\s*(?:円|%|％|人|件|台|個|m|ｍ|km|㎞|年|月|日|時|分|秒)\s*$")

NONNUM_TOKEN_RE = re.compile(r"^\s*(?:[-−–—ー―]|該当なし|なし|無し|不明|未定|非公開|N/?A|n/?a|\.{1,3}|※.*|\*+|―+|－+)\s*$")

POSTAL_HYPHEN_RE = re.compile(r"^\s*\d{3}-\d{4}\s*$")
POSTAL_PLAIN_RE = re.compile(r"^\s*\d{7}\s*$")
TEL_HYPHEN_RE = re.compile(r"^\s*\d{2,5}-\d{1,4}-\d{3,4}\s*$")
TEL_PAREN_RE = re.compile(r"^\s*\(\d{2,5}\)\s*\d{1,4}-?\d{3,4}\s*$")
TEL_PLAIN_RE = re.compile(r"^\s*\d{9,11}\s*$")

TIME_HMS_RE = re.compile(r"^\s*\d{1,2}:\d{2}:\d{2}\s*$")
TIME_HM_RE = re.compile(r"^\s*\d{1,2}:\d{2}\s*$")
TIME_HM_PAD_RE = re.compile(r"^\s*\d{2}:\d{2}\s*$")

WAREKI_RE = re.compile(r"(令和|平成|昭和|大正|明治|R\d|H\d)\s*\d{1,2}\s*年")
SEIREKI_RE = re.compile(r"^\s*(?:19|20)\d{2}\s*[-/年]")

MEANINGLESS_COL_RE = re.compile(
    r"^\s*(?:Column\d*|column\d*|Unnamed:?\s*\d*|列\d+|項目\d+|~|～|-|−|\.|"
    r"[A-Z]|[a-z]|f\d+|field\d+|no|NO|#)\s*$"
)

NONSTD_LATLON_COL = re.compile(
    r"^\s*(?:X|Y|x|y|lon|lat|LON|LAT|世界_10進_[XY]|.*_10進_[XY]|経度_?\d*|緯度_?\d*)\s*$"
)

FULLWIDTH_DIGIT_RE = re.compile(r"[０-９]")
HALFWIDTH_DIGIT_RE = re.compile(r"[0-9]")

JP_LAT = (20.0, 46.0)
JP_LON = (122.0, 154.0)

def is_blank(v) -> bool:
    if v is None:
        return True
    s = str(v)

    return s.strip().strip("　").strip() == ""

def only_fullwidth_space(v) -> bool:
    if v is None:
        return False
    s = str(v)
    return s != "" and s.strip(" \t\r\n") != "" and s.strip(" \t\r\n　") == ""

MAGIC = [
    (b"PK\x03\x04", "zip/xlsx"),
    (b"\xff\xfe", "utf-16le-bom"),
    (b"\xfe\xff", "utf-16be-bom"),
    (b"\xef\xbb\xbf", "utf-8-bom"),
    (b"%PDF", "pdf"),
    (b"<!DO", "html"),
    (b"<htm", "html"),
]

def sniff(raw: bytes) -> str:
    for sig, name in MAGIC:
        if raw.startswith(sig):
            return name
    head = raw.lstrip()[:1]
    if head in (b"{", b"["):
        return "json"
    return "text"

def decode_cascade(raw: bytes):
    ""
    order = []
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        order = ["utf-16", "utf-8-sig", "cp932"]
    elif raw.startswith(b"\xef\xbb\xbf"):
        order = ["utf-8-sig", "cp932", "utf-8"]
    else:
        order = ["utf-8", "cp932", "utf-8-sig", "utf-16"]
    for enc in order:
        try:
            return raw.decode(enc), enc
        except (UnicodeDecodeError, UnicodeError):
            continue
    return None, None

def load_table(path: str):
    ""
    with open(path, "rb") as f:
        raw = f.read()
    meta = {
        "bytes": len(raw),
        "ext": os.path.splitext(path)[1].lower(),
        "sniffed": sniff(raw),
        "encoding": None,
        "read_via": None,
        "read_error": None,
        "crlf": raw.count(b"\r\n"),
        "lf_only": raw.count(b"\n") - raw.count(b"\r\n"),
        "cr_only": raw.count(b"\r") - raw.count(b"\r\n"),
        "xlsx_sheets": None,
        "xlsx_merged": None,
        "xlsx_hidden": None,
        "xlsx_formula": None,
        "xlsx_drawing": None,
    }

    if meta["sniffed"] == "zip/xlsx":
        try:
            import openpyxl
            wb = openpyxl.load_workbook(path, data_only=True, read_only=False)
            meta["xlsx_sheets"] = len(wb.sheetnames)
            ws = wb[wb.sheetnames[0]]
            meta["xlsx_merged"] = len(ws.merged_cells.ranges)
            hidden = 0
            for d in list(ws.row_dimensions.values()):
                if getattr(d, "hidden", False):
                    hidden += 1
            for d in list(ws.column_dimensions.values()):
                if getattr(d, "hidden", False):
                    hidden += 1
            meta["xlsx_hidden"] = hidden
            try:
                meta["xlsx_drawing"] = len(getattr(ws, "_images", [])) + len(
                    getattr(ws, "_charts", []))
            except Exception:
                meta["xlsx_drawing"] = None

            try:
                wb2 = openpyxl.load_workbook(path, data_only=False, read_only=True)
                ws2 = wb2[wb2.sheetnames[0]]
                nf = 0
                for row in ws2.iter_rows():
                    for c in row:
                        if isinstance(c.value, str) and c.value.startswith("="):
                            nf += 1
                meta["xlsx_formula"] = nf
                wb2.close()
            except Exception:
                meta["xlsx_formula"] = None

            grid = []
            for row in ws.iter_rows(values_only=True):
                grid.append(["" if c is None else str(c) for c in row])
            wb.close()

            while grid and all(is_blank(c) for c in grid[-1]):
                grid.pop()
            meta["read_via"] = "openpyxl"
            meta["encoding"] = "n/a(xlsx)"
            if not grid:
                return None, None, meta
            return grid[0], grid[1:], meta
        except Exception as e:
            meta["read_error"] = f"xlsx: {type(e).__name__}: {e}"
            return None, None, meta

    if meta["sniffed"] == "json" or meta["ext"] == ".json":
        text, enc = decode_cascade(raw)
        meta["encoding"] = enc
        try:
            obj = json.loads(text)
        except Exception as e:
            meta["read_error"] = f"json: {type(e).__name__}: {e}"
            return None, None, meta
        meta["read_via"] = "json"
        feats = None
        if isinstance(obj, dict) and obj.get("type") == "FeatureCollection":
            feats = obj.get("features", [])
            meta["read_via"] = "geojson"
        elif isinstance(obj, list):
            feats = [{"properties": o} for o in obj]
        if feats is None:
            return None, None, meta
        keys = OrderedDict()
        for ft in feats:
            for k in (ft.get("properties") or {}):
                keys[k] = 1

        header = list(keys) + ["__geom_lon", "__geom_lat"]
        rows = []
        for ft in feats:
            p = ft.get("properties") or {}
            r = ["" if p.get(k) is None else str(p.get(k)) for k in keys]
            g = ft.get("geometry") or {}
            co = g.get("coordinates")
            if isinstance(co, (list, tuple)) and len(co) >= 2 and \
                    all(isinstance(x, (int, float)) for x in co[:2]):
                r += [str(co[0]), str(co[1])]
            else:
                r += ["", ""]
            rows.append(r)
        return header, rows, meta

    text, enc = decode_cascade(raw)
    meta["encoding"] = enc
    if text is None:
        meta["read_error"] = "decode: all candidates failed"
        return None, None, meta
    try:
        rows = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error as e:
        meta["read_error"] = f"csv: {e}"
        return None, None, meta
    meta["read_via"] = "csv"
    if not rows:
        return None, None, meta
    return rows[0], rows[1:], meta

def load_table_a1_mode(path: str):
    ""
    for enc in ("utf-8-sig", "cp932", "utf-8"):
        try:
            with io.open(path, encoding=enc, newline="") as f:
                rows = list(csv.reader(f))
            if rows:
                return rows[0], rows[1:], enc
        except (UnicodeDecodeError, csv.Error):
            continue
    return None, None, None

def col_kind(name: str, vals: list) -> str:
    ""
    ne = [v for v in vals if not is_blank(v)]
    if not ne:
        return "empty"
    nnum = sum(1 for v in ne if NUM_RE.match(str(v)) or EXP_RE.match(str(v)))
    if nnum / len(ne) >= 0.8:
        return "numeric"
    return "text"

def scan_file(fname: str) -> dict:
    path = os.path.join(FIX, fname)
    header, rows, meta = load_table(path)
    rec = {
        "file": fname,
        "meta": meta,
        "n_cols": len(header) if header else 0,
        "n_rows": len(rows) if rows else 0,
        "header": header or [],
        "defects": [],
    }

    def add(did, column, count, samples=None, note=None):
        if not count:
            return
        rec["defects"].append({
            "id": did, "column": column, "count": int(count),
            "samples": [str(s)[:60] for s in (samples or [])[:3]],
            "note": note,
        })

    ext, sn = meta["ext"], meta["sniffed"]
    if ext == ".csv" and sn == "zip/xlsx":
        add("E-EXT-XLSX", "<file>", 1, note=".csv だが実体は XLSX(ZIP)")
    if ext == ".csv" and sn in ("utf-16le-bom", "utf-16be-bom"):
        add("E-ENC-UTF16", "<file>", 1, note=".csv だが実体は UTF-16")
    if ext in (".xlsx", ".json"):
        add("E-NOT-CSV", "<file>", 1, note=f"CSV ではなく {ext} で公開")
    if meta["crlf"] and meta["lf_only"] > 0:
        add("E-NEWLINE-MIX", "<file>", meta["lf_only"],
            note=f"CRLF {meta['crlf']} 行 / LF単独 {meta['lf_only']} 行")
    if meta["read_error"]:
        add("E-UNREADABLE", "<file>", 1, note=meta["read_error"])

    if meta.get("xlsx_sheets") and meta["xlsx_sheets"] > 1:
        add("S-MULTISHEET", "<file>", meta["xlsx_sheets"] - 1,
            note=f"シート {meta['xlsx_sheets']} 枚")
    if meta.get("xlsx_merged"):
        add("S-MERGED-CELL", "<file>", meta["xlsx_merged"])
    if meta.get("xlsx_hidden"):
        add("S-HIDDEN-ROWCOL", "<file>", meta["xlsx_hidden"])
    if meta.get("xlsx_formula"):
        add("V-FORMULA", "<file>", meta["xlsx_formula"])
    if meta.get("xlsx_drawing"):
        add("S-DRAWING-OBJ", "<file>", meta["xlsx_drawing"])

    if header is None:
        rec["parsed"] = False
        return rec
    rec["parsed"] = True

    ncol = len(header)

    cnt = Counter(h for h in header if not is_blank(h))
    dups = {k: v for k, v in cnt.items() if v > 1}
    if dups:
        add("S-HDR-DUP", ",".join(list(dups)[:3]), sum(dups.values()),
            samples=list(dups))
    nempty = sum(1 for h in header if is_blank(h))
    if nempty:
        add("S-HDR-EMPTY", "<header>", nempty)
    meaningless = [h for h in header
                   if not is_blank(h) and MEANINGLESS_COL_RE.match(str(h))]
    if meaningless:
        add("S-HDR-MEANINGLESS", ",".join(meaningless[:3]), len(meaningless),
            samples=meaningless)
    nonstd_ll = [h for h in header
                 if not is_blank(h) and NONSTD_LATLON_COL.match(str(h))]
    if nonstd_ll:
        add("M-LATLON-COLNAME", ",".join(nonstd_ll[:3]), len(nonstd_ll),
            samples=nonstd_ll)

    if rows:
        r0 = rows[0]
        if r0 and all(is_blank(c) or not NUM_RE.match(str(c)) for c in r0) and \
                sum(1 for c in r0 if not is_blank(c)) >= max(2, ncol // 2) and \
                len(set(str(c) for c in r0 if not is_blank(c))) < \
                sum(1 for c in r0 if not is_blank(c)):
            add("S-HDR-MULTIROW", "<row2>", 1, samples=r0[:3],
                note="2行目に重複語が多く複数行ヘッダの疑い")

    ragged = sum(1 for r in rows if len(r) != ncol)
    if ragged:
        add("S-RAGGED", "<rows>", ragged,
            note=f"ヘッダ {ncol} 列と列数が違う行")
    emptyrow = sum(1 for r in rows if all(is_blank(c) for c in r))
    if emptyrow:
        add("S-EMPTY-ROW", "<rows>", emptyrow)
    seen, duprow = set(), 0
    for r in rows:
        k = "\x1f".join(str(c) for c in r)
        if k in seen:
            duprow += 1
        else:
            seen.add(k)
    if duprow:
        add("S-DUP-ROW", "<rows>", duprow)
    nlfield = 0
    for r in rows:
        for c in r:
            if c and ("\n" in str(c) or "\r" in str(c)):
                nlfield += 1
    if nlfield:
        add("S-FIELD-NEWLINE", "<cells>", nlfield)

    cols = {}
    for i in range(ncol):
        name = str(header[i]) if not is_blank(header[i]) else f"<col{i}>"
        vals = [(r[i] if i < len(r) else "") for r in rows]
        cols[name] = (i, vals)

    latcol = loncol = None
    for name, (i, vals) in cols.items():
        ne = [v for v in vals if not is_blank(v)]
        kind = col_kind(name, vals)

        if rows and not ne:
            add("S-COL-ALL-EMPTY", name, len(vals))
        elif ne and len(set(str(v).strip() for v in ne)) == 1 and len(ne) > 1:
            add("S-COL-CONSTANT", name, len(ne), samples=ne)

        nblank = len(vals) - len(ne)
        if ne and nblank:
            add("V-PARTIAL-BLANK", name, nblank)

        exp = [v for v in ne if EXP_RE.match(str(v))]
        if exp:
            add("V-EXP-NOTATION", name, len(exp), samples=exp)

        md = [v for v in ne if JP_MD_RE.match(str(v))]
        ymd = [v for v in ne if YMD_SLASH_RE.match(str(v))]
        looks_dateish_col = any(k in name for k in
                                ("日", "年月", "date", "Date", "更新", "時点"))
        if md and not looks_dateish_col:
            add("V-DATE-COERCED", name, len(md), samples=md)
        if ymd and not looks_dateish_col and \
                any(k in name for k in ("番地", "所在", "住所", "丁目", "地番")):
            add("V-DATE-COERCED", name, len(ymd), samples=ymd)

        comma = [v for v in ne if NUM_COMMA_RE.match(str(v))]
        if comma:
            add("V-THOUSAND-SEP", name, len(comma), samples=comma)
        unit = [v for v in ne if NUM_UNIT_RE.match(str(v))]
        if unit and kind != "text":
            add("V-UNIT-IN-NUM", name, len(unit), samples=unit)
        if kind == "numeric":
            bad = [v for v in ne if NONNUM_TOKEN_RE.match(str(v))]
            if bad:
                add("V-NONNUM-IN-NUMCOL", name, len(bad), samples=bad)

        tw = [v for v in ne if str(v) != str(v).strip()]
        if tw:
            add("V-TRAILING-SPACE", name, len(tw), samples=tw)
        fw = [v for v in vals if only_fullwidth_space(v)]
        if fw:
            add("V-FULLWIDTH-BLANK", name, len(fw))

        has_fw = sum(1 for v in ne if FULLWIDTH_DIGIT_RE.search(str(v)))
        has_hw = sum(1 for v in ne if HALFWIDTH_DIGIT_RE.search(str(v)))
        if has_fw and has_hw:
            add("V-WIDTH-MIX", name, min(has_fw, has_hw),
                note=f"全角数字 {has_fw} / 半角数字 {has_hw}")

        if "郵便" in name or "〒" in name or "zip" in name.lower():
            h = sum(1 for v in ne if POSTAL_HYPHEN_RE.match(str(v)))
            p = sum(1 for v in ne if POSTAL_PLAIN_RE.match(str(v)))
            if h and p:
                add("V-POSTAL-HYPHEN-MIX", name, min(h, p),
                    note=f"ハイフン有 {h} / 無 {p}")
            short = [v for v in ne
                     if re.match(r"^\d{1,6}$", str(v).strip())]
            if short:
                add("V-LEADING-ZERO-LOST", name, len(short), samples=short,
                    note="郵便番号が7桁未満 = 先頭ゼロ落ちの疑い")

        if "電話" in name or "TEL" in name.upper() or "FAX" in name.upper():
            forms = Counter()
            for v in ne:
                s = str(v).strip()
                if TEL_HYPHEN_RE.match(s):
                    forms["hyphen"] += 1
                elif TEL_PAREN_RE.match(s):
                    forms["paren"] += 1
                elif TEL_PLAIN_RE.match(s):
                    forms["plain"] += 1
                else:
                    forms["other"] += 1
            core = {k: v for k, v in forms.items() if k != "other" and v}
            if len(core) > 1:
                add("V-TEL-FORMAT-MIX", name, sum(core.values()) - max(core.values()),
                    note=json.dumps(dict(forms), ensure_ascii=False))

        if any(k in name for k in ("時間", "時刻", "開始", "終了")):
            f = Counter()
            for v in ne:
                s = str(v).strip()
                if TIME_HMS_RE.match(s):
                    f["h:mm:ss"] += 1
                elif TIME_HM_PAD_RE.match(s):
                    f["hh:mm"] += 1
                elif TIME_HM_RE.match(s):
                    f["h:mm"] += 1
            if len([k for k in f if f[k]]) > 1:
                add("V-TIME-FORMAT-MIX", name, sum(f.values()) - max(f.values()),
                    note=json.dumps(dict(f), ensure_ascii=False))

        wa = sum(1 for v in ne if WAREKI_RE.search(str(v)))
        se = sum(1 for v in ne if SEIREKI_RE.match(str(v)))
        if wa and se:
            add("V-ERA-MIX", name, min(wa, se), note=f"和暦 {wa} / 西暦 {se}")
        elif wa and looks_dateish_col:
            add("V-WAREKI-ONLY", name, wa)

        if kind == "text" and not any(
                k in name for k in ("住所", "所在", "備考", "特記", "名称", "URL",
                                     "説明", "内容", "注記", "曜日")):
            multi = [v for v in ne
                     if re.search(r"[、,;／/]\s*\S", str(v)) and len(str(v)) > 6]
            if len(multi) >= max(3, len(ne) * 0.1):
                add("V-MULTI-IN-CELL", name, len(multi), samples=multi)

        n = name.replace(" ", "")
        if latcol is None and (n in ("緯度", "lat", "Lat", "LAT", "latitude",
                                     "__geom_lat") or n.endswith("_10進_Y")
                               or n == "Y"):
            latcol = (name, vals)
        if loncol is None and (n in ("経度", "lon", "lng", "Lon", "LON",
                                     "longitude", "__geom_lon")
                               or n.endswith("_10進_X") or n == "X"):
            loncol = (name, vals)

    if latcol and loncol:
        ln, lv = latcol
        gn, gv = loncol
        miss = oor = swap = nonnum = 0
        ss = []
        for a, b in zip(lv, gv):
            if is_blank(a) or is_blank(b):
                miss += 1
                continue
            try:
                fa, fb = float(str(a).strip()), float(str(b).strip())
            except ValueError:
                nonnum += 1
                continue
            ok = (JP_LAT[0] <= fa <= JP_LAT[1]) and (JP_LON[0] <= fb <= JP_LON[1])
            if ok:
                continue
            sw = (JP_LAT[0] <= fb <= JP_LAT[1]) and (JP_LON[0] <= fa <= JP_LON[1])
            if sw:
                swap += 1
                if len(ss) < 3:
                    ss.append(f"{ln}={a} {gn}={b}")
            else:
                oor += 1
                if len(ss) < 3:
                    ss.append(f"{ln}={a} {gn}={b}")
        if miss:
            add("V-LATLON-MISSING", f"{ln}/{gn}", miss,
                note=f"座標列を申告しながら空 ({miss}/{len(lv)})")
        if nonnum:
            add("V-LATLON-NONNUM", f"{ln}/{gn}", nonnum)
        if oor:
            add("V-LATLON-OUT-OF-RANGE", f"{ln}/{gn}", oor, samples=ss)
        if swap:
            add("V-LATLON-SWAPPED", f"{ln}/{gn}", swap, samples=ss)
    elif rows:
        add("M-NO-LATLON-COL", "<file>", 1, note="緯度経度列そのものが無い")

    return rec

def a1_replicate():
    ""
    files = sorted(f for f in os.listdir(FIX) if f.endswith(".csv"))
    exp_files, unreadable, percol = OrderedDict(), [], {}
    for fn in files:
        header, rows, enc = load_table_a1_mode(os.path.join(FIX, fn))
        if header is None:
            unreadable.append(fn)
            continue
        n, c = 0, {}
        for r in rows:
            for i, cell in enumerate(r):
                if EXP_RE.match(cell or ""):
                    n += 1
                    nm = header[i] if i < len(header) else f"<col{i}>"
                    c[nm] = c.get(nm, 0) + 1
        if n:
            exp_files[fn] = n
            percol[fn] = c
    return {
        "n_csv": len(files),
        "unreadable": unreadable,
        "exp_files": exp_files,
        "percol": percol,
        "total_cells": sum(exp_files.values()),
    }

DEFECT_META = {
    "E-EXT-XLSX": ("符号化", "拡張子 .csv だが実体は XLSX(ZIP)",
                   "fail", "L1-01", "read", "yes"),
    "E-ENC-UTF16": ("符号化", "拡張子 .csv だが実体は UTF-16",
                    "fail", "L3-08", "read", "yes"),
    "E-NOT-CSV": ("符号化", "CSV ではなく .xlsx / .json で公開",
                  "partial", "-", "read", "yes"),
    "E-NEWLINE-MIX": ("符号化", "改行コードが CRLF と LF で混在",
                      "pass", "-", "read", "yes"),
    "E-UNREADABLE": ("符号化", "既存パーサで読み込みが例外終了",
                     "fail", "-", "read", "yes"),
    "S-MULTISHEET": ("構造", "1ファイルに複数シート",
                     "partial", "L1-02", "read", "yes"),
    "S-MERGED-CELL": ("構造", "セルの結合", "partial", "L1-12", "read,agg", "partial"),
    "S-HIDDEN-ROWCOL": ("構造", "非表示の行・列が残存",
                        "pass", "L1-13", "agg", "yes"),
    "S-DRAWING-OBJ": ("構造", "画像・図形オブジェクト", "pass", "L1-10", "read", "no"),
    "V-FORMULA": ("値", "数式が値に変換されず残存", "pass", "L2-06", "agg", "partial"),
    "S-HDR-DUP": ("構造", "同一の列名が複数ある", "fail", "L2-03", "read,agg,link", "yes"),
    "S-HDR-EMPTY": ("構造", "列名が空", "fail", "L1-05", "read,agg,link", "no"),
    "S-HDR-MEANINGLESS": ("構造", "意味を推測できない列名 (Column1 / ~ 等)",
                          "fail", "L1-05", "read,link", "no"),
    "S-HDR-MULTIROW": ("構造", "複数行ヘッダの疑い", "fail", "L3-01", "read", "yes"),
    "S-RAGGED": ("構造", "行の列数がヘッダと不一致", "pass", "L1-15", "read,agg", "partial"),
    "S-EMPTY-ROW": ("構造", "完全な空行", "pass", "L1-03", "agg", "yes"),
    "S-DUP-ROW": ("構造", "完全に重複したレコード", "pass", "-", "agg,link", "partial"),
    "S-FIELD-NEWLINE": ("構造", "フィールド内改行", "pass", "L1-14", "read", "yes"),
    "S-COL-ALL-EMPTY": ("構造", "列を申告しながら全行空", "pass", "-", "map,agg,link", "no"),
    "S-COL-CONSTANT": ("値", "全行が同じ値の列 (実質情報が無い)",
                       "pass", "-", "link,agg", "no"),
    "V-PARTIAL-BLANK": ("値", "一部の行だけ空 (部分欠損)", "pass", "L1-09", "map,agg,link", "no"),
    "V-EXP-NOTATION": ("値", "指数表記による桁落ち (1.31E+11)",
                       "pass", "-", "link,agg", "no"),
    "V-DATE-COERCED": ("値", "日付でない値が日付に化けた (1-25 → 1月25日)",
                       "pass", "-", "map,link", "no"),
    "V-THOUSAND-SEP": ("値", "桁区切りカンマ入りの数値", "pass", "L2-01", "agg", "yes"),
    "V-UNIT-IN-NUM": ("値", "単位付きの数値", "pass", "L2-01", "agg", "yes"),
    "V-NONNUM-IN-NUMCOL": ("値", "数値列に紛れる文字列 (「-」「該当なし」等)",
                           "pass", "L2-01,L3-03", "agg", "partial"),
    "V-TRAILING-SPACE": ("値", "前後の余分な空白", "pass", "L1-06", "link", "yes"),
    "V-FULLWIDTH-BLANK": ("値", "全角空白だけのセル", "pass", "L1-06,L1-09", "agg,link", "yes"),
    "V-WIDTH-MIX": ("値", "全角数字と半角数字の混在", "pass", "L2-04", "link", "yes"),
    "V-POSTAL-HYPHEN-MIX": ("値", "郵便番号のハイフン有無が同一列内で混在",
                            "pass", "L2-04", "link", "yes"),
    "V-LEADING-ZERO-LOST": ("値", "先頭ゼロが落ちてコードが桁不足",
                            "pass", "-", "link", "no"),
    "V-TEL-FORMAT-MIX": ("値", "電話番号の書式が同一列内で混在", "pass", "L2-04", "link", "yes"),
    "V-TIME-FORMAT-MIX": ("値", "時刻形式が同一列内で混在 (8:00 / 8:00:00)",
                          "pass", "L3-05", "agg", "yes"),
    "V-ERA-MIX": ("値", "和暦と西暦の混在", "pass", "L3-05", "agg", "yes"),
    "V-WAREKI-ONLY": ("値", "和暦のみで西暦併記が無い", "pass", "L3-05", "agg", "yes"),
    "V-MULTI-IN-CELL": ("値", "1セルに複数データ", "pass", "L1-07", "agg,link", "partial"),
    "V-LATLON-MISSING": ("値", "座標列を申告しながら値が空", "pass", "-", "map", "no"),
    "V-LATLON-NONNUM": ("値", "座標列に数値でない値", "pass", "L2-01", "map", "partial"),
    "V-LATLON-OUT-OF-RANGE": ("値", "座標が日本の範囲外", "pass", "-", "map", "no"),
    "V-LATLON-SWAPPED": ("値", "緯度と経度が入れ替わっている", "pass", "-", "map", "yes"),
    "M-NO-LATLON-COL": ("形式", "緯度経度列そのものが存在しない",
                        "fail", "L3-06", "map", "partial"),
    "M-LATLON-COLNAME": ("形式", "座標列名が非標準 (X/Y・世界_10進_X 等)",
                         "fail", "L1-05,L3-06", "map,read", "yes"),
}

PURPOSE_JA = {"map": "地図", "agg": "集計", "link": "名寄せ", "read": "機械で読む"}
FORM_JA = {"pass": "通る", "fail": "落ちる", "partial": "様式次第"}
REV_JA = {"yes": "可逆", "no": "不可逆", "partial": "一部可逆"}

def main():
    if not os.path.isdir(FIX):
        print(f"fixtures が見つからない: {FIX}", file=sys.stderr)
        return 2
    os.makedirs(RAW, exist_ok=True)

    files = sorted(f for f in os.listdir(FIX)
                   if not f.startswith(".") and f != "README.md"
                   and os.path.isfile(os.path.join(FIX, f)))

    records = [scan_file(f) for f in files]

    with open(os.path.join(RAW, "per-file.json"), "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)

    with open(os.path.join(RAW, "defects.jsonl"), "w", encoding="utf-8") as f:
        for rec in records:
            for d in rec["defects"]:
                f.write(json.dumps({"file": rec["file"], **d},
                                   ensure_ascii=False) + "\n")

    by_type_files = defaultdict(set)
    by_type_cells = Counter()
    for rec in records:
        for d in rec["defects"]:
            by_type_files[d["id"]].add(rec["file"])
            by_type_cells[d["id"]] += d["count"]

    order = [k for k in DEFECT_META if k in by_type_files]
    order.sort(key=lambda k: (-len(by_type_files[k]), -by_type_cells[k]))
    with open(os.path.join(OUT, "catalog.tsv"), "w", encoding="utf-8") as f:
        f.write("\t".join([
            "欠陥ID", "分類", "欠陥種別", "該当ファイル数", "該当セル数",
            "様式検査", "30条", "影響する用途", "可逆性", "代表例",
        ]) + "\n")
        for k in order:
            g, desc, form, rule, purp, rev = DEFECT_META[k]
            exemplars = sorted(by_type_files[k])[:2]
            f.write("\t".join([
                k, g, desc, str(len(by_type_files[k])), str(by_type_cells[k]),
                FORM_JA[form], rule,
                "/".join(PURPOSE_JA[p] for p in purp.split(",")),
                REV_JA[rev], " ".join(exemplars),
            ]) + "\n")

    with open(os.path.join(OUT, "per-file.tsv"), "w", encoding="utf-8") as f:
        f.write("\t".join([
            "ファイル", "拡張子", "実体", "エンコーディング", "読めたか",
            "行", "列", "欠陥種別数", "欠陥セル総数", "欠陥ID一覧",
        ]) + "\n")
        for rec in sorted(records, key=lambda r: r["file"]):
            m = rec["meta"]
            ids = sorted({d["id"] for d in rec["defects"]})
            f.write("\t".join([
                rec["file"], m["ext"], m["sniffed"], str(m["encoding"]),
                "yes" if rec.get("parsed") else "NO",
                str(rec["n_rows"]), str(rec["n_cols"]),
                str(len(ids)), str(sum(d["count"] for d in rec["defects"])),
                ",".join(ids),
            ]) + "\n")

    a1 = a1_replicate()

    lines = []
    W = lines.append
    W("# 走査 summary")
    W(f"対象ディレクトリ: {os.path.relpath(FIX, REPO)}")
    W(f"走査対象ファイル数: {len(files)}  "
      f"(.csv {sum(1 for x in files if x.endswith('.csv'))} / "
      f".xlsx {sum(1 for x in files if x.endswith('.xlsx'))} / "
      f".json {sum(1 for x in files if x.endswith('.json'))})")
    npar = sum(1 for r in records if r.get("parsed"))
    W(f"表として読めた: {npar} / 読めなかった: {len(records) - npar}")
    for r in records:
        if not r.get("parsed"):
            W(f"  !! {r['file']}: {r['meta']['read_error']}")
    W("")
    W("## A1 recount_csv.py と同条件での再現 (1,338 の検算)")
    W(f"  CSV件数: {a1['n_csv']}")
    W(f"  A1条件で読めなかった: {len(a1['unreadable'])} → {a1['unreadable']}")
    for fn, n in a1["exp_files"].items():
        W(f"  {fn:42s} {n:6d}  {a1['percol'][fn]}")
    W(f"  => ファイル数 {len(a1['exp_files'])} / 総セル数 {a1['total_cells']}")
    idc = {fn: n for fn, n in a1["exp_files"].items()
           if any(k == "ID" for k in a1["percol"][fn])}
    hjn = {fn: n for fn, n in a1["exp_files"].items()
           if any("法人番号" in k for k in a1["percol"][fn])}
    W(f"  内訳 ID列        : {len(idc)}ファイル {sum(idc.values())}セル  {list(idc)}")
    W(f"  内訳 法人番号列  : {len(hjn)}ファイル {sum(hjn.values())}セル  {list(hjn)}")
    W("")
    W("## 本走査 (71件・UTF-16/XLSX偽装も読む) での指数表記")
    ev = [(r["file"], sum(d["count"] for d in r["defects"]
                          if d["id"] == "V-EXP-NOTATION"))
          for r in records]
    ev = [(a, b) for a, b in ev if b]
    for a, b in sorted(ev):
        W(f"  {a:42s} {b:6d}")
    W(f"  => ファイル数 {len(ev)} / 総セル数 {sum(b for _, b in ev)}")
    W("")
    W("## 欠陥種別 (ファイル数降順)")
    for k in order:
        g, desc, form, rule, purp, rev = DEFECT_META[k]
        W(f"  {k:24s} files={len(by_type_files[k]):3d} cells={by_type_cells[k]:7d} "
          f"様式={FORM_JA[form]:5s} 30条={rule:12s} {desc}")
    W("")
    W(f"欠陥種別の総数: {len(order)}")
    W(f"うち様式検査を通過する種別: "
      f"{sum(1 for k in order if DEFECT_META[k][2] == 'pass')}")
    W(f"うち30条のどの条項にも当たらない種別: "
      f"{sum(1 for k in order if DEFECT_META[k][3] == '-')}")
    W("  → " + ", ".join(k for k in order if DEFECT_META[k][3] == "-"))
    W(f"うち様式検査を通り、かつ30条にも当たらない種別: "
      f"{sum(1 for k in order if DEFECT_META[k][2] == 'pass' and DEFECT_META[k][3] == '-')}")
    W("  → " + ", ".join(k for k in order
                         if DEFECT_META[k][2] == "pass" and DEFECT_META[k][3] == "-"))
    W(f"うち不可逆な種別: "
      f"{sum(1 for k in order if DEFECT_META[k][5] == 'no')}")
    W("  → " + ", ".join(k for k in order if DEFECT_META[k][5] == "no"))
    W("")
    W("## ファイルあたりの欠陥種別数の分布")
    dist = Counter(len({d["id"] for d in r["defects"]}) for r in records)
    for k in sorted(dist):
        W(f"  {k:2d} 種別: {dist[k]:3d} ファイル")
    clean = [r["file"] for r in records if not r["defects"]]
    W(f"  欠陥ゼロのファイル: {len(clean)}  {clean}")

    txt = "\n".join(lines)
    with open(os.path.join(RAW, "summary.txt"), "w", encoding="utf-8") as f:
        f.write(txt + "\n")
    print(txt)
    return 0

if __name__ == "__main__":
    sys.exit(main())
