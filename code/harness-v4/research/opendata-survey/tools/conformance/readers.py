"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import csv
import datetime as _dt
import importlib.util
import io
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
THESIS = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SCAN_PY = os.path.join(THESIS, "investigations", "2026-08-20-defect-catalog", "scan.py")
PARSER_PY = os.path.join(THESIS, "code", "impl", "src", "selforg", "ingestor", "parser.py")

def _load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod

scan = _load("defect_catalog_scan", SCAN_PY)
parser = _load("selforg_parser", PARSER_PY)

MAX_BYTES = 80 * 1024 * 1024

HEAD_BYTES = 32 * 1024 * 1024
JSON_FULL_MAX = 400 * 1024 * 1024
NONTAB_EXT = {".shp", ".shx", ".dbf", ".7z", ".lzh", ".lha", ".rar", ".gz", ".tgz", ".tar", ".las", ".laz"}
XLS_DEFAULT_PASSWORD = "VelvetSweatshop"
TYPED_DT_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) 00:00:00$")

def _sniff(raw: bytes) -> str:
    head = raw[:8]
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                names = zf.namelist()
        except zipfile.BadZipFile:
            return "zip-broken"
        if "xl/workbook.xml" in names:
            return "xlsx"
        if "mimetype" in names and "content.xml" in names:
            return "ods"
        if "word/document.xml" in names:
            return "docx"
        return "zip"
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return "ole2"
    s = scan.sniff(raw)
    if s == "pdf":
        return "pdf"
    lead = raw.lstrip(b"\xef\xbb\xbf \t\r\n")[:64].lower()
    if lead.startswith(b"<!doctype html") or lead.startswith(b"<html") or s == "html":
        return "html"
    if lead.startswith(b"<?xml") or lead.startswith(b"<kml") or lead.startswith(b"<rdf"):
        return "xml"
    if s == "json":
        return "json"
    if s in ("utf-16le-bom", "utf-16be-bom"):
        return "text-utf16"
    return "text"

def _newline_counts(raw: bytes) -> dict:
    crlf = raw.count(b"\r\n")
    return {"crlf": crlf, "lf_only": raw.count(b"\n") - crlf, "cr_only": raw.count(b"\r") - crlf}

def _xls_grid(raw: bytes, meta: dict) -> list[list[str]] | None:
    try:
        import xlrd
    except ImportError:
        meta["read_error"] = "xls: xlrd が無い（uv run --with xlrd で動かす）"
        return None
    import xlrd
    try:
        try:
            book = xlrd.open_workbook(file_contents=raw, formatting_info=True)
        except Exception:
            book = xlrd.open_workbook(file_contents=raw)
    except Exception as e:
        dec = _xls_decrypt_default(raw) if "encrypted" in str(e).lower() else None
        retry = None
        if dec is None and isinstance(e, (UnicodeDecodeError, LookupError)):
            retry = {"encoding_override": "cp932"}
        elif dec is None and type(e).__name__ == "CompDocError":
            retry = {"ignore_workbook_corruption": True}
        if retry:
            try:
                book = xlrd.open_workbook(file_contents=raw, **retry)
                meta["xls_retry"] = next(iter(retry))
            except Exception as e3:
                g = _xls_calamine(raw, meta) or _xls_soffice(raw, meta)
                if g is not None:
                    return g
                meta["read_error"] = f"xls: {type(e).__name__}: {str(e)[:60]} / retry {type(e3).__name__}"
                return None
            dec = b""
        if dec is None:
            g = _xls_calamine(raw, meta) or _xls_soffice(raw, meta)
            if g is not None:
                return g
            meta["read_error"] = f"xls: {type(e).__name__}: {str(e)[:80]}"
            return None
        if dec:
            try:
                book = xlrd.open_workbook(file_contents=dec)
            except Exception as e2:
                meta["read_error"] = f"xls: decrypted but {type(e2).__name__}: {str(e2)[:60]}"
                return None
            meta["decrypted_default_password"] = True
    meta["xlsx_sheets"] = book.nsheets
    si = _first_nonempty_xls_sheet(book)
    if si:
        meta["sheet_index"] = si
    sh = book.sheet_by_index(si)
    try:
        meta["xlsx_merged"] = len(sh.merged_cells)
    except Exception:
        meta["xlsx_merged"] = None
    typed_dates = 0
    grid = []
    for r in range(sh.nrows):
        row = []
        for c in range(sh.ncols):
            cell = sh.cell(r, c)
            if cell.ctype == xlrd.XL_CELL_DATE:
                try:
                    tup = xlrd.xldate_as_tuple(cell.value, book.datemode)
                    if tup[:3] == (0, 0, 0):
                        v = "%02d:%02d:%02d" % tup[3:]
                    else:
                        v = "%04d-%02d-%02d" % tup[:3]
                        if tup[3:] != (0, 0, 0):
                            v += " %02d:%02d:%02d" % tup[3:]
                    typed_dates += 1
                except Exception:
                    v = str(cell.value)
            elif cell.ctype == xlrd.XL_CELL_NUMBER:
                f = cell.value
                v = str(int(f)) if float(f).is_integer() else repr(f)
            elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                v = ""
            elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                v = "TRUE" if cell.value else "FALSE"
            elif cell.ctype == xlrd.XL_CELL_ERROR:
                v = "#ERR"
            else:
                v = str(cell.value)
            row.append(v)
        grid.append(row)
    meta["typed_date_cells"] = typed_dates
    return grid

def _xls_decrypt_default(raw: bytes) -> bytes | None:
    ""
    try:
        import msoffcrypto
        f = msoffcrypto.OfficeFile(io.BytesIO(raw))
        f.load_key(password=XLS_DEFAULT_PASSWORD)
        out = io.BytesIO()
        f.decrypt(out)
        return out.getvalue()
    except Exception:
        return None

def _xls_calamine(raw: bytes, meta: dict) -> list[list[str]] | None:
    ""
    try:
        from python_calamine import CalamineWorkbook
        wb = CalamineWorkbook.from_filelike(io.BytesIO(raw))
    except Exception:
        return None
    for i, name in enumerate(wb.sheet_names):
        try:
            rows = wb.get_sheet_by_name(name).to_python()
        except Exception:
            continue
        grid = []
        for r in rows:
            out = []
            for v in r:
                if v is None:
                    out.append("")
                elif isinstance(v, bool):
                    out.append("TRUE" if v else "FALSE")
                elif isinstance(v, float) and v.is_integer():
                    out.append(str(int(v)))
                elif isinstance(v, (_dt.datetime, _dt.date, _dt.time)):
                    out.append(v.isoformat())
                else:
                    out.append(str(v))
            grid.append(out)
        if any(any(c.strip() for c in r) for r in grid):
            meta.update(read_via_fallback="calamine", xlsx_sheets=len(wb.sheet_names))
            if i:
                meta["sheet_index"] = i
            return grid
    return None

def _xls_soffice(raw: bytes, meta: dict) -> list[list[str]] | None:
    ""
    import shutil
    import subprocess
    import tempfile
    exe = shutil.which("soffice") or ("/opt/homebrew/bin/soffice" if os.path.exists("/opt/homebrew/bin/soffice") else None)
    if not exe:
        return None
    with tempfile.TemporaryDirectory(prefix="p2lo_") as td:
        src = os.path.join(td, "in.xls")
        with open(src, "wb") as f:
            f.write(raw)
        try:
            subprocess.run([exe, f"-env:UserInstallation=file://{td}/profile", "--headless", "--convert-to",
                            'csv:Text - txt - csv (StarCalc):44,34,76', "--outdir", td, src],
                           capture_output=True, timeout=180)
        except Exception:
            return None
        out = os.path.join(td, "in.csv")
        if not os.path.exists(out):
            return None
        with open(out, encoding="utf-8", errors="replace", newline="") as f:
            grid = list(csv.reader(f))
    if not any(any(c.strip() for c in r) for r in grid):
        return None
    meta.update(read_via_fallback="libreoffice(first-sheet)")
    return grid

def _first_nonempty_xls_sheet(book) -> int:
    ""
    for i in range(book.nsheets):
        sh = book.sheet_by_index(i)
        if sh.nrows and any(str(v).strip() for r in range(min(sh.nrows, 50)) for v in sh.row_values(r)):
            return i
    return 0

def _xlsx_any_sheet(path: str, meta: dict) -> list[list[str]] | None:
    ""
    import openpyxl
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as e:
        meta["read_error_any_sheet"] = f"{type(e).__name__}: {str(e)[:60]}"
        return None
    for i, ws in enumerate(wb.worksheets):
        grid = []
        for row in ws.iter_rows(values_only=True):
            out = []
            for v in row:
                if v is None:
                    out.append("")
                elif isinstance(v, bool):
                    out.append("TRUE" if v else "FALSE")
                elif isinstance(v, float) and v.is_integer():
                    out.append(str(int(v)))
                elif isinstance(v, (_dt.datetime, _dt.date, _dt.time)):
                    out.append(v.isoformat())
                else:
                    out.append(str(v))
            grid.append(out)
        if any(any(c.strip() for c in r) for r in grid):
            meta["sheet_index"] = wb.sheetnames.index(ws.title)
            meta["xlsx_sheets"] = len(wb.sheetnames)
            return grid
    meta["xlsx_no_data"] = "chart-only" if (not wb.worksheets and wb.chartsheets) else "empty"
    return None

def _json_records(raw: bytes, first_value: bool = False) -> tuple[list[str] | None, list[list[str]] | None, str | None]:
    ""
    import json as _json
    text, _enc = scan.decode_cascade(raw)
    if text is None:
        return None, None, None
    try:
        obj = _json.JSONDecoder().raw_decode(text.lstrip("\ufeff").lstrip())[0] if first_value else _json.loads(text)
    except Exception:
        return None, None, None
    if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj[:50]):
        obj = {"": obj}
    if isinstance(obj, dict) and obj.get("type") == "FeatureCollection" and isinstance(obj.get("features"), list):
        obj = {"features": [dict((f.get("properties") or {})) for f in obj["features"] if isinstance(f, dict)]}
    if not isinstance(obj, dict):
        return None, None, None

    def lists(d, prefix=""):
        for k, v in d.items():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v[:50]):
                yield prefix + str(k), v
    cand = list(lists(obj))
    if not cand:
        for k, v in obj.items():
            if isinstance(v, dict):
                cand += list(lists(v, f"{k}."))
    if cand:
        best, recs = max(cand, key=lambda kv: len(kv[1]))
    else:
        dv = {k: v for k, v in obj.items() if isinstance(v, dict)}
        lv = {k: v for k, v in obj.items() if isinstance(v, list) and v and not any(isinstance(x, (dict, list)) for x in v[:50])}
        lens = {len(v) for v in lv.values()}
        if len(lv) >= 2 and len(lens) == 1 and len(lv) >= 0.8 * len(obj):
            n = lens.pop()
            best, recs = "{columns}", [{k: lv[k][i] for k in lv} for i in range(n)]
        elif len(dv) >= 2 and len(dv) >= 0.8 * len(obj):
            best, recs = "{*}", [dict(v, _key=k) for k, v in dv.items()]
        elif obj and all(not isinstance(v, (dict, list)) for v in obj.values()) and len(obj) > 50:
            best, recs = "{key:value}", [{"_key": k, "_value": v} for k, v in obj.items()]
        elif obj and len(obj) <= 50 and sum(not isinstance(v, (dict, list)) for v in obj.values()) >= 0.5 * len(obj):
            best, recs = "{record}", [obj]
        else:
            return None, None, None
    recs = [x for x in recs if isinstance(x, dict)]
    keys: dict[str, int] = {}
    for x in recs:
        for kk in x:
            keys[kk] = 1
    hdr = list(keys)

    def cell(v):
        if v is None:
            return ""
        if isinstance(v, (dict, list)):
            return _json.dumps(v, ensure_ascii=False)
        return str(v)
    return hdr, [[cell(x.get(kk)) for kk in hdr] for x in recs], str(best)

def _tar_inner(raw: bytes, meta: dict):
    import tarfile
    import tempfile
    try:
        t = tarfile.open(fileobj=io.BytesIO(raw))
        ms = [m for m in t.getmembers() if m.isfile()]
    except Exception as e:
        meta["read_error"] = f"tar: {type(e).__name__}: {str(e)[:60]}"
        return None, meta
    exts: dict[str, int] = {}
    for m in ms:
        e = os.path.splitext(m.name)[1].lower() or "(none)"
        exts[e] = exts.get(e, 0) + 1
    meta["zip_members"] = exts
    meta["zip_inventory"] = {"members": len(ms), "uncompressed_bytes": sum(m.size for m in ms), "via": "tarfile"}
    tab = [m for m in ms if os.path.splitext(m.name)[1].lower() in (".csv", ".tsv", ".txt", ".xlsx", ".xls", ".json", ".geojson")
           and m.size <= MAX_BYTES]
    if not tab:
        meta["read_error"] = "not-tabular: tar (members listed)"
        return None, meta
    m = max(tab, key=lambda x: x.size)
    ext = os.path.splitext(m.name)[1].lower()
    with tempfile.TemporaryDirectory(prefix="p2tar_") as td:
        tp = os.path.join(td, "inner" + ext)
        with open(tp, "wb") as f:
            f.write(t.extractfile(m).read())
        g, m2 = read_grid(tp, ext)
    for k in ("encoding", "bom", "delimiter", "read_via", "read_error", "crlf", "lf_only", "cr_only", "ragged_rows", "width_mode"):
        if k in m2:
            meta[k] = m2[k]
    meta["tar_member"] = os.path.basename(m.name)
    meta["read_via_fallback"] = "tar(inner)"
    return g, meta

def _archive_list(path: str, meta: dict) -> None:
    ""
    if meta["ext"] not in (".lzh", ".lha", ".7z", ".rar") or not os.path.exists("/usr/bin/tar"):
        return
    import subprocess
    try:
        p = subprocess.run(["/usr/bin/tar", "-tf", path], capture_output=True, text=True, timeout=300)
    except Exception:
        return
    if p.returncode != 0:
        meta["archive_list_error"] = (p.stderr or "")[:80]
        return
    names = [x for x in p.stdout.splitlines() if x.strip() and not x.endswith("/")]
    exts: dict[str, int] = {}
    for n in names:
        e = os.path.splitext(n)[1].lower() or "(none)"
        exts[e] = exts.get(e, 0) + 1
    meta["zip_members"] = exts
    meta["zip_inventory"] = {"members": len(names), "uncompressed_bytes": None, "via": "bsdtar",
                             "tabular_members": sum(v for k, v in exts.items() if k in (".csv", ".tsv", ".txt", ".xlsx", ".xls", ".json", ".geojson"))}

def _too_large(path: str, size: int, meta: dict):
    ""
    with open(path, "rb") as fh:
        head = fh.read(1 << 16)
    kind = _sniff(head)
    meta["too_large_bytes"] = size
    if kind in ("zip", "xlsx", "ods", "docx", "zip-broken"):
        try:
            with zipfile.ZipFile(path) as zf:
                exts: dict[str, int] = {}
                n = unc = tab = 0
                for zi in zf.infolist():
                    if zi.is_dir():
                        continue
                    n += 1
                    unc += zi.file_size
                    e = os.path.splitext(zi.filename)[1].lower() or "(none)"
                    exts[e] = exts.get(e, 0) + 1
                    tab += e in (".csv", ".tsv", ".txt", ".xlsx", ".xls", ".json", ".geojson")
            meta["container"] = "zip"
            meta["zip_members"] = exts
            meta["zip_inventory"] = {"members": n, "uncompressed_bytes": unc, "tabular_members": tab}
            meta["large_archive"] = True
            meta["read_error"] = "not-tabular: zip (too-large; members listed)"
        except Exception as e:
            meta["container"] = "zip-broken"
            meta["read_error"] = f"zip: {type(e).__name__}: {str(e)[:60]}"
        return None
    if kind == "json" and size <= JSON_FULL_MAX:
        return "json-full"
    if kind in ("text", "text-utf16") and meta["ext"] not in NONTAB_EXT:
        with open(path, "rb") as fh:
            raw = fh.read(HEAD_BYTES)
        cut = raw.rfind(b"\n")
        raw = raw[:cut + 1] if cut > 0 else raw
        meta["head_only"] = True
        meta["head_bytes"] = len(raw)
        return raw
    if meta["ext"] in NONTAB_EXT:
        _archive_list(path, meta)
        meta["container"] = "archive"
        meta["read_error"] = f"not-tabular: {meta['ext'].lstrip('.')} (too-large" + ("; members listed)" if meta.get("zip_inventory") else ")")
        return None
    meta["container"] = kind if kind not in ("text", "text-utf16") else "too-large"
    meta["read_error"] = (f"not-tabular: {kind} (too-large)" if kind in ("pdf", "html", "xml") or meta["ext"] in NONTAB_EXT
                          else f"too-large: {size} bytes > {MAX_BYTES}")
    return None

def read_grid(path: str, ext: str | None = None) -> tuple[list[list[str]] | None, dict]:
    ""
    size = os.path.getsize(path)
    meta = {"bytes": size, "ext": (ext or os.path.splitext(path)[1]).lower(), "container": None,
            "encoding": None, "bom": False, "delimiter": None, "read_via": None, "read_error": None,
            "xlsx_sheets": None, "xlsx_merged": None, "xlsx_hidden": None, "xlsx_formula": None,
            "xlsx_drawing": None, "typed_date_cells": 0, "crlf": 0, "lf_only": 0, "cr_only": 0,
            "zip_members": None}
    raw = None
    if size > MAX_BYTES:
        got = _too_large(path, size, meta)
        if got is None:
            if not meta.get("container"):
                meta["container"] = "too-large"
            return None, meta
        if isinstance(got, bytes):
            raw = got
    if raw is None:
        raw = open(path, "rb").read()
    kind = _sniff(raw)
    meta["container"] = kind
    if kind == "xlsx":
        tmp = None
        src = path
        if not path.lower().endswith((".xlsx", ".xlsm")):

            import shutil
            import tempfile
            fd, tmp = tempfile.mkstemp(suffix=".xlsx")
            os.close(fd)
            shutil.copyfile(path, tmp)
            src = tmp
        try:
            hdr, rows, m2 = scan.load_table(src)
            if hdr is None:
                g2 = _xlsx_any_sheet(src, meta)
                if g2:
                    hdr, rows = g2[0], g2[1:]
                    m2["read_error"] = None
                    meta["read_via_fallback"] = "openpyxl(any-sheet)"
        finally:
            if tmp:
                os.unlink(tmp)
        if hdr is None and m2.get("read_error"):
            try:
                g = parser.read_xlsx_grid(raw)
                if g:
                    hdr, rows = g[0], g[1:]
                    m2["read_error"] = None
                    meta["read_via_fallback"] = "parser.read_xlsx_grid"
            except Exception:
                pass
        for k in ("xlsx_sheets", "xlsx_merged", "xlsx_hidden", "xlsx_formula", "xlsx_drawing", "read_error"):
            meta[k] = m2.get(k)
        meta["read_via"] = "openpyxl"
        if hdr is None:
            if meta.get("xlsx_no_data") == "chart-only":
                meta["read_error"] = "not-tabular: xlsx (グラフのシートだけ)"
            elif meta.get("xlsx_no_data") == "empty":
                meta["read_error"] = "not-tabular: empty (値が1つも無い)"
            elif not meta["read_error"]:
                meta["read_error"] = "xlsx: empty sheet"
            return None, meta
        grid = [hdr] + rows
        typed = 0
        for r in grid:
            for i, v in enumerate(r):
                if v and TYPED_DT_RE.match(v):
                    r[i] = v[:10]
                    typed += 1
        meta["typed_date_cells"] = typed
        return _rect(grid, meta), meta
    if kind == "text" and raw[:4] in (b"\x09\x00\x04\x00", b"\x09\x02\x06\x00", b"\x09\x04\x06\x00"):
        kind = "xls-biff2-4"
        meta["container"] = kind
    if kind in ("ole2", "xls-biff2-4"):
        if meta["ext"] in (".doc", ".ppt", ".msg"):
            meta["read_error"] = f"not-tabular: ole2{meta['ext']}"
            return None, meta
        grid = _xls_grid(raw, meta)
        if grid is None and "Can't find workbook" in (meta.get("read_error") or ""):
            meta["read_error"] = "not-tabular: ole2 (Excel のブックではない)"
        if not grid and not meta.get("read_error"):
            meta["read_error"] = "not-tabular: empty (値が1つも無い)"
            grid = None
        meta["read_via"] = "xlrd"
        return (_rect(grid, meta) if grid else None), meta
    if kind == "json":
        hdr, rows, m2 = scan.load_table(path)
        meta["read_via"] = m2.get("read_via")
        meta["encoding"] = m2.get("encoding")
        meta["read_error"] = m2.get("read_error")
        if hdr is None and "JSONDecodeError" in (meta["read_error"] or ""):
            if "Extra data" in meta["read_error"]:
                hdr, rows, jp = _json_records(raw, first_value=True)
                if hdr is not None:
                    meta.update(read_error=None, json_path=jp, json_repaired="first_value", read_via="json(first-value)")
                    return _rect([hdr] + rows, meta), meta
            else:
                meta["read_error"] = None
                meta["json_fallback_csv"] = True
                return _text_grid(raw, meta)
        if hdr is None and not meta["read_error"]:
            hdr, rows, jp = _json_records(raw)
            if hdr is not None:
                meta["json_path"] = jp
                meta["read_via"] = "json(records)"
        if hdr is None:
            meta["read_error"] = meta["read_error"] or "not-tabular: json (表の形でない)"
            return None, meta
        return _rect([hdr] + rows, meta), meta
    if kind in ("zip", "zip-broken", "ods", "docx", "pdf", "html", "xml"):
        if kind == "zip":
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                    exts = {}
                    for n in zf.namelist():
                        e = os.path.splitext(n)[1].lower() or "(none)"
                        exts[e] = exts.get(e, 0) + 1
                    meta["zip_members"] = exts
            except Exception:
                pass
        meta["read_error"] = f"not-tabular: {kind}"
        return None, meta

    if meta["ext"] in NONTAB_EXT:
        _archive_list(path, meta)
        meta["read_error"] = f"not-tabular: {meta['ext'].lstrip('.')}" + (" (members listed)" if meta.get("zip_inventory") else "")
        return None, meta
    return _text_grid(raw, meta)

def _text_grid(raw: bytes, meta: dict):
    ""
    if raw[257:262] == b"ustar":
        return _tar_inner(raw, meta)
    for magic, what in ((b"\xff\xd8\xff", "image(jpeg)"), (b"\x89PNG", "image(png)"), (b"GIF8", "image(gif)"),
                        (b"SQLite format 3\x00", "sqlite(geopackage など)"),
                        (b"II*\x00", "image(tiff)"), (b"MM\x00*", "image(tiff)"), (b"\x00\x00'\n", "shapefile")):
        if raw.startswith(magic):
            meta["read_error"] = f"not-tabular: {what}"
            return None, meta
    meta.update(_newline_counts(raw))
    text, enc = scan.decode_cascade(raw)
    if text is None and raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text, enc = raw.decode("utf-16", errors="replace"), "utf-16(replace)"
        meta["decode_replaced"] = True
    if text is None:
        head = raw[:4000]
        z_odd, z_even = head[1::2].count(0), head[0::2].count(0)
        cands = (["utf-16-le"] if z_odd > len(head) // 8 else []) + (["utf-16-be"] if z_even > len(head) // 8 else []) + \
            ["shift_jis_2004", "euc_jp"]
        for c in cands:
            try:
                text, enc = raw.decode(c), c
                meta["decode_fallback"] = c
                break
            except (UnicodeDecodeError, LookupError):
                continue
    if text is None and raw:
        best = None
        for c in ("utf-8-sig", "cp932"):
            t = raw.decode(c, errors="replace")
            bad = t.count("\ufffd")
            if best is None or bad < best[0]:
                best = (bad, t, c)
        bad, t, c = best
        ctl = sum(1 for ch in t[:4000] if ord(ch) < 9 or 13 < ord(ch) < 32)
        if bad < 0.02 * max(1, len(t)) and ctl < 0.01 * max(1, min(len(t), 4000)):
            text, enc = t, f"{c}(replace)"
            meta["decode_replaced"] = True
    meta["encoding"] = enc
    meta["bom"] = raw.startswith(b"\xef\xbb\xbf") or raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff")
    if text is None:
        meta["read_error"] = "decode: all candidates failed"
        return None, meta
    delim = parser.sniff_delimiter(text)
    meta["delimiter"] = {",": "comma", "\t": "tab", ";": "semicolon"}.get(delim, delim)
    try:
        grid = list(csv.reader(io.StringIO(text, newline=""), delimiter=delim))
    except csv.Error as e:
        if "field larger than field limit" not in str(e):
            meta["read_error"] = f"csv: {e}"
            return None, meta
        old = csv.field_size_limit(1 << 30)
        try:
            grid = list(csv.reader(io.StringIO(text, newline=""), delimiter=delim))
            meta["csv_big_field"] = True
        except csv.Error as e2:
            meta["read_error"] = f"csv: {e2}"
            return None, meta
        finally:
            csv.field_size_limit(old)
    meta["read_via"] = "csv"
    if not grid or not any(any(str(c).strip() for c in r) for r in grid):
        meta["read_error"] = "not-tabular: empty (値が1つも無い)"
        return None, meta
    return _rect(grid, meta), meta

def _rect(grid: list[list[str]], meta: dict | None = None) -> list[list[str]]:
    ""
    from collections import Counter
    width = max((len(r) for r in grid), default=0)
    if meta is not None:
        lens = Counter(len(r) for r in grid if any(str(c).strip() for c in r))
        mode = lens.most_common(1)[0][0] if lens else width
        meta["ragged_rows"] = sum(n for L, n in lens.items() if L != mode)
        meta["width_mode"] = mode
    return [[("" if c is None else str(c)) for c in r] + [""] * (width - len(r)) for r in grid]

def _nonempty(row) -> list[str]:
    return [c for c in row if str(c).strip()]

def detect_header(grid: list[list[str]], is_known, max_scan: int = 30) -> dict:
    ""
    best_i, best_k = None, 1
    width = max((len(r) for r in grid), default=0)
    for i, row in enumerate(grid[:max_scan]):
        cells = _nonempty(row)
        if len(cells) < 2:
            continue
        k = sum(1 for c in cells if is_known(c))
        if k > best_k:
            best_i, best_k = i, k
    method = "known_names"
    if best_i is None:
        method = "first_non_title_row"
        for i, row in enumerate(grid[:max_scan]):
            if _nonempty(row) and not parser._is_title_row(row, width):
                best_i = i
                break
        if best_i is None:
            best_i = 0
    return {"header_row": best_i, "known_in_header": best_k if method == "known_names" else 0, "method": method}

_NONDATA = re.compile(
    r"(小計|合計|総計|^計$|箇所$|か所$|件$|^※|^\*|^注|^出典|^備考|^資料|^作成|^更新|^最終更新|^単位|^令和|^平成|"
    r"^[0-9０-９一二三四五六七八九十]+[　 .．、)）]|^[(（][0-9０-９一二三四五六七八九十]+[)）]|^[■□◆◇●○【\[]|現在$|時点$)")

def _looks_nondata(cell: str) -> bool:
    ""
    return bool(_NONDATA.search(str(cell).strip()))

def split_body(grid: list[list[str]], header_row: int) -> dict:
    ""
    header = grid[header_row]
    width = len(header)
    hdr_key = "\x1f".join(str(c).strip() for c in header)
    rows, title_rows, repeated_hdr, blank_rows = [], 0, 0, 0
    trailing_blank = 0
    for r in grid[header_row + 1:]:
        if not _nonempty(r):
            blank_rows += 1
            trailing_blank += 1
            continue
        trailing_blank = 0
        if "\x1f".join(str(c).strip() for c in r) == hdr_key:
            repeated_hdr += 1
            continue
        if parser._is_title_row(r, width) and _looks_nondata(_nonempty(r)[0]):
            title_rows += 1
            continue
        rows.append(r)
    above = sum(1 for r in grid[:header_row] if _nonempty(r))
    return {"header": [str(c) for c in header], "rows": rows, "rows_above_header": above,
            "body_title_rows": title_rows, "repeated_header_rows": repeated_hdr,
            "blank_rows_inside": blank_rows - trailing_blank}
