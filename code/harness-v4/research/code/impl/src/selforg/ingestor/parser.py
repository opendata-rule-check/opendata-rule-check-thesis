"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

JAPAN_BBOX: tuple[float, float, float, float] = (20.0, 46.0, 122.0, 154.0)

_XLSX_MAGIC = b"PK\x03\x04"
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_DOC_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

_ALIAS_TRAPS = ("コード", "code", "id", "カナ", "英字", "ふりがな", "ﾌﾘｶﾞﾅ")

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "name": ("名称", "施設名", "学校名", "避難所名", "施設・場所名", "設置場所名", "名前", "name"),
    "lat": ("緯度", "latitude", "lat"),
    "lon": ("経度", "longitude", "lon", "lng"),
    "address": ("所在地_連結表記", "住所", "所在地", "address"),
}

_INNER_SPACE = re.compile(r"\s+")

def normalize_header(text: str) -> str:
    ""
    return _INNER_SPACE.sub("", unicodedata.normalize("NFKC", str(text or "")).strip().strip("﻿")).lower()

HEADER_SPACE_RULE_VERSION = "1"

def _space_key(text: str) -> str:
    return _INNER_SPACE.sub("", unicodedata.normalize("NFKC", str(text or "")).strip().strip("﻿"))

def propose_header_fixes(header: list[str], defined_names: list[str], *, table_index: int = 0,
                         file_sha256: str | None = None) -> list[dict[str, Any]]:
    ""
    by_key: dict[str, list[str]] = {}
    for n in defined_names:
        if str(n or "").strip():
            by_key.setdefault(_space_key(n), []).append(str(n).strip())
    exact = {str(n).strip() for n in defined_names if str(n or "").strip()}
    out: list[dict[str, Any]] = []
    for i, raw in enumerate(header):
        name = str(raw if raw is not None else "")
        if not name.strip() or name.strip() in exact:
            continue
        nfkc = unicodedata.normalize("NFKC", name).strip()
        if not _INNER_SPACE.search(nfkc):
            continue
        hits = sorted(set(by_key.get(_space_key(name), [])))
        if not hits:
            continue
        sure = len(hits) == 1
        out.append({
            "id": f"fix-header-t{table_index}-c{i}",
            "target": {"file_sha256": file_sha256, "table_index": table_index, "row": None,
                       "column": {"name": name, "index": i}},
            "symptom": {"kind": "header.inner_space", "before": name},
            "candidates": [{"value": h, "preview": h, "authority": {"source": "国の項目定義", "result": "MATCH"},
                            "evidence": []} for h in hits],
            "basis": (f"空白（半角・全角）を除くと定義書の項目名「{hits[0]}」と一致する" if sure else
                      f"空白を除くと定義書の項目名 {len(hits)} 個（{'・'.join(hits)}）と一致し、1つに決まらない"),
            "confidence": {"source": "rule", "p": None, "method": None},
            "origin": {"layer": "L1", "rung": 1,
                       "rule": {"id": "header.inner_space (DA-MSODS-ITEM・MIC-STAT-1-5 準用)",
                                "version": HEADER_SPACE_RULE_VERSION}},
            "decision": {"state": "確定" if sure else "保留", "chosen": hits[0] if sure else None,
                         "route_to_human": {"value": not sure, "reasons": [] if sure else ["定義書の項目名が複数当たる"]}},
            "class": "bulk_ok" if sure else "one_by_one",
        })
    return out

def to_float(value: Any) -> float | None:
    ""
    text = unicodedata.normalize("NFKC", str(value if value is not None else "")).strip()
    text = text.replace(",", "").replace(" ", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None

def valid_latlon(
    lat: float | None, lon: float | None, bbox: tuple[float, float, float, float] = JAPAN_BBOX
) -> bool:
    ""
    if lat is None or lon is None:
        return False
    lat_min, lat_max, lon_min, lon_max = bbox
    return lat_min <= lat <= lat_max and lon_min <= lon <= lon_max

def sniff_format(raw: bytes) -> str:
    ""
    if raw[:4] != _XLSX_MAGIC:
        return "csv"
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            names = set(zf.namelist())
    except zipfile.BadZipFile:
        return "csv"
    return "xlsx" if "xl/workbook.xml" in names else "csv"

def decode_text(raw: bytes) -> tuple[str, str]:
    ""
    if raw[:3] == b"\xef\xbb\xbf":
        return raw.decode("utf-8-sig"), "utf-8-sig"
    for enc in ("utf-8", "cp932"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8/replace"

def sniff_delimiter(text: str) -> str:
    ""
    line = next((ln for ln in text.splitlines() if ln.strip()), "")
    counts = {d: line.count(d) for d in (",", "\t", ";")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] > 0 else ","

def _col_index(ref: str) -> int:
    ""
    n = 0
    for ch in ref:
        if ch.isalpha():
            n = n * 26 + (ord(ch.upper()) - 64)
        else:
            break
    return max(n - 1, 0)

def _shared_strings(zf: zipfile.ZipFile) -> list[str]:
    try:
        root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    out: list[str] = []
    for si in root.findall(f"{_NS}si"):
        parts: list[str] = []
        for child in si:
            if child.tag == f"{_NS}t":
                parts.append(child.text or "")
            elif child.tag == f"{_NS}r":
                for t in child.findall(f"{_NS}t"):
                    parts.append(t.text or "")

        out.append("".join(parts))
    return out

def _first_sheet_path(zf: zipfile.ZipFile) -> str:
    names = zf.namelist()
    try:
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        sheet = wb.find(f"{_NS}sheets/{_NS}sheet")
        rid = sheet.get(f"{_DOC_REL_NS}id") if sheet is not None else None
        for rel in rels.findall(f"{_REL_NS}Relationship"):
            if rel.get("Id") == rid:
                target = (rel.get("Target") or "").lstrip("/")
                candidate = target if target.startswith("xl/") else f"xl/{target}"
                if candidate in names:
                    return candidate
    except (KeyError, ET.ParseError, AttributeError):
        pass
    sheets = sorted(n for n in names if n.startswith("xl/worksheets/") and n.endswith(".xml"))
    if not sheets:
        raise ValueError("xlsx container has no worksheet")
    return sheets[0]

def read_xlsx_grid(raw: bytes) -> list[list[str]]:
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        shared = _shared_strings(zf)
        root = ET.fromstring(zf.read(_first_sheet_path(zf)))
        grid: list[list[str]] = []
        for row in root.iter(f"{_NS}row"):
            cells: dict[int, str] = {}
            for cell in row.findall(f"{_NS}c"):
                idx = _col_index(cell.get("r") or "")
                ctype = cell.get("t")
                value_el = cell.find(f"{_NS}v")
                if ctype == "s" and value_el is not None and value_el.text is not None:
                    try:
                        text = shared[int(value_el.text)]
                    except (ValueError, IndexError):
                        text = ""
                elif ctype == "inlineStr":
                    is_el = cell.find(f"{_NS}is")
                    text = "".join(t.text or "" for t in is_el.iter(f"{_NS}t")) if is_el is not None else ""
                else:
                    text = value_el.text if value_el is not None and value_el.text is not None else ""
                cells[idx] = text
            width = max(cells) + 1 if cells else 0
            grid.append([cells.get(i, "") for i in range(width)])
    width = max((len(r) for r in grid), default=0)
    return [r + [""] * (width - len(r)) for r in grid]

def read_csv_grid(text: str, delimiter: str | None = None) -> list[list[str]]:
    delimiter = delimiter or sniff_delimiter(text)
    grid = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    width = max((len(r) for r in grid), default=0)
    return [r + [""] * (width - len(r)) for r in grid]

@dataclass
class Table:
    ""

    header: list[str]
    rows: list[list[str]]
    source: str = ""
    fmt: str = "csv"
    encoding: str = ""
    header_row: int = 0
    index: int = 0
    title: str = ""

    def column(self, key_or_index: str | int) -> int | None:
        if isinstance(key_or_index, int):
            return key_or_index
        return resolve_columns(self.header).get(key_or_index)

    def to_meta(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "format": self.fmt,
            "encoding": self.encoding,
            "header_row": self.header_row,
            "table_index": self.index,
            "title": self.title,
            "columns": len(self.header),
            "rows": len(self.rows),
        }

def _nonempty(row: list[str]) -> list[str]:
    return [c for c in row if str(c).strip()]

def _is_title_row(row: list[str], width: int) -> bool:
    ""
    cells = _nonempty(row)
    return width >= 2 and len(cells) == 1 and to_float(cells[0]) is None

def split_tables(grid: list[list[str]]) -> list[tuple[str, int, list[list[str]]]]:
    ""
    width = max((len(r) for r in grid), default=0)
    blocks: list[tuple[str, int, list[list[str]]]] = []
    title = ""
    header_row = -1
    current: list[list[str]] = []

    def flush() -> None:
        nonlocal current, header_row
        if current:
            blocks.append((title, header_row, current))
        current = []
        header_row = -1

    for i, row in enumerate(grid):
        if not _nonempty(row):
            continue
        if _is_title_row(row, width):
            flush()
            title = _nonempty(row)[0].strip()
            continue
        if not current:
            header_row = i
        current.append(row)
    flush()
    return blocks

def read_grid(path: str | Path) -> tuple[list[list[str]], str, str]:
    ""
    raw = Path(path).read_bytes()
    fmt = sniff_format(raw)
    if fmt == "xlsx":
        return read_xlsx_grid(raw), "xlsx", ""
    text, encoding = decode_text(raw)
    return read_csv_grid(text), "csv", encoding

def read_tables(path: str | Path) -> list[Table]:
    grid, fmt, encoding = read_grid(path)
    tables: list[Table] = []
    for idx, (title, header_row, block) in enumerate(split_tables(grid)):
        header = [str(c).strip() for c in block[0]]
        tables.append(
            Table(
                header=header,
                rows=[list(r) for r in block[1:]],
                source=str(path),
                fmt=fmt,
                encoding=encoding,
                header_row=header_row,
                index=idx,
                title=title,
            )
        )
    if not tables:
        tables = [Table(header=[], rows=[], source=str(path), fmt=fmt, encoding=encoding)]
    return tables

def read_table(path: str | Path, table_index: int | None = None) -> Table:
    ""
    tables = read_tables(path)
    if table_index is None:
        return max(tables, key=lambda t: len(t.rows))
    if 0 <= table_index < len(tables):
        return tables[table_index]
    raise IndexError(f"{path}: no table #{table_index} (found {len(tables)})")

def resolve_columns(header: list[str]) -> dict[str, int | None]:
    ""
    norm = [normalize_header(h) for h in header]
    out: dict[str, int | None] = {}
    for field_name, aliases in FIELD_ALIASES.items():
        found: int | None = None
        for alias in aliases:
            target = normalize_header(alias)
            if target in norm:
                found = norm.index(target)
                break
        if found is None:
            candidates: list[tuple[int, int]] = []
            for alias in aliases:
                target = normalize_header(alias)
                for i, h in enumerate(norm):
                    if target and target in h and not any(trap in h for trap in _ALIAS_TRAPS):
                        candidates.append((len(h), i))
                if candidates:
                    break
            if candidates:
                found = min(candidates)[1]
        out[field_name] = found
    return out

def resolve_id_column(header: list[str]) -> int | None:
    ""
    norm = [normalize_header(h) for h in header]
    target = normalize_header("ID")
    return norm.index(target) if target in norm else None

def cell(row: list[str], index: int | None) -> str:
    if index is None or index < 0 or index >= len(row):
        return ""
    return str(row[index]).strip()

@dataclass
class Profile:
    ""

    window: int
    counted: int
    filled: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"window": self.window, "counted": self.counted, "filled": dict(self.filled)}

def profile(table: Table, window: int = 20) -> Profile:
    columns = resolve_columns(table.header)
    sample = table.rows[:window]
    filled = {
        key: sum(1 for row in sample if cell(row, idx))
        for key, idx in columns.items()
        if idx is not None
    }
    return Profile(window=window, counted=len(sample), filled=filled)

def preview(table: Table, rows: int = 3) -> dict[str, Any]:
    ""
    return {
        **table.to_meta(),
        "header": list(table.header),
        "sample_rows": [list(r) for r in table.rows[:rows]],
        "resolved_columns": resolve_columns(table.header),
        "profile": profile(table).to_dict(),
    }
