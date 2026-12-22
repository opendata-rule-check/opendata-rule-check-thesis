"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import csv
import datetime as _dt
import functools
import json
import os
import re
import sys
import tempfile
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOD = HERE.parents[2]
TOOLS = MOD / "opendata-survey" / "tools"
LX3 = MOD / "investigations" / "2026-10-16-ll1-llm-plan" / "scripts" / "lx3-tools"
sys.path[:0] = [str(HERE), str(TOOLS), str(LX3)]
import g23_tool
import schema as sc
from conformance import checks, readers
from conformance.schema_index import SchemaIndex, norm_exact, norm_loose

RULE_FIX_VERSION = "1"
RULE_FIX_MD5 = sc.md5_file(__file__)
VIEW = "f"
FLAG_LEVELS = ("violation", "deviation")
CELL_KINDS = ("format", "value_broken", "identity")
CELL_STRUCT = ("S-FIELD-NEWLINE",)
BLANK_CODES = ("F-ID-BLANK",)
GUIDE = MOD / "opendata-survey" / "guidelines"
TOOL_FILES = {"checks.py": TOOLS / "conformance" / "checks.py", "readers.py": TOOLS / "conformance" / "readers.py",
              "schema_index.py": TOOLS / "conformance" / "schema_index.py",
              "profile_files.py": TOOLS / "conformance" / "profile_files.py", "g23_tool.py": LX3 / "g23_tool.py",
              "rules.csv": GUIDE / "rules.csv"}

class Stop(Exception):
    def __init__(self, rc: int, msg: str):
        super().__init__(msg)
        self.rc = rc

@functools.lru_cache(maxsize=1)
def index() -> SchemaIndex:
    return SchemaIndex()

def profile_rows(chunk: dict, rows: list[list[str]]) -> tuple[dict, list[dict]]:
    ""
    with tempfile.TemporaryDirectory(prefix="rulefix_") as td:
        p = os.path.join(td, "chunk.csv")
        with open(p, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(chunk["columns"])
            w.writerows(rows)
        e = {"source": "synthetic", "abspath": p, "path": p, "lg_code": chunk["lg_code"], "lg_method": "manifest",
             "hints": [chunk["family"]], "sha256": None}
        grid, meta = readers.read_grid(p, ".csv")
        if grid is None:
            raise Stop(4, f"塊の写しが読めない: {chunk['chunk_id']} {meta.get('read_error')}")
        r = g23_tool.profile(index(), e, grid, meta)
    return r, checks.treat_issues(r.get("issues") or [], chunk["book"], VIEW)

def flag_counts(issues: list[dict]) -> Counter:
    ""
    out: Counter = Counter()
    for x in issues:
        if x.get("level") in FLAG_LEVELS:
            out[(x["code"], norm_exact(x.get("column") or ""))] += x["count"]
    return out

def cell_level(code: str) -> bool:
    return code in CELL_STRUCT or (checks.REG.get(code, ("",))[0] in CELL_KINDS)

@dataclass
class CellCtx:
    chunk: dict
    i: int
    j: int
    item: str | None
    checks: list[str]
    family: str
    book: str
    items: list[str | None]

    def col_of_item(self, name: str) -> int | None:
        return self.items.index(name) if name in self.items else None

@dataclass(frozen=True)
class Fixer:
    code: str
    fn: Callable[[str, CellCtx], str | None]
    rule_ids: tuple[str, ...]
    source: str

def nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s)

FW_ALNUM = re.compile(r"[０-９Ａ-Ｚａ-ｚ]")
FW_DIGIT = re.compile(r"[０-９]")
HW_KANA = re.compile(r"[･-ﾟ]+")
ENV_CHAR = re.compile(r"[①-⓿Ⅰ-ⅿ㈀-㏿❶-➓]")
HYPHENS = "‐‑‒–—―−－ー"
DATE_OK = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ERAS = {"令和": (2018, 99), "平成": (1988, 31), "昭和": (1925, 64), "大正": (1911, 15), "明治": (1867, 45),
        "R": (2018, 99), "H": (1988, 31), "S": (1925, 64), "T": (1911, 15), "M": (1867, 45)}
DAYS = "月火水木金土日"
DOW_CHARS = DAYS + "祝"
TEL_FORMS = (re.compile(r"^\(\d{2,5}\)\d{1,4}-\d{3,4}$"), re.compile(r"^0[789]0-\d{4}-\d{4}$"),
             re.compile(r"^0(120|570|800|180)-\d{2,3}-\d{3,4}$"), re.compile(r"^\d{2,5}-\d{1,4}-\d{3,4}$"))
QUALIFIER = re.compile(r"約|以上|以下|未満|程度|超|前後|頃|[~～〜]")
ID_CHARS = re.compile(r"^[A-Za-z0-9\-_.~]+$")
ID_LOWER = re.compile(r"^[a-z0-9\-_.~]+$")
EXCEL_EPOCH = _dt.date(1899, 12, 30)

def iso(y: int, m: int, d: int) -> str | None:
    try:
        return _dt.date(y, m, d).isoformat()
    except ValueError:
        return None

def fx_fullwidth_alnum(v: str, cx: CellCtx) -> str | None:
    ""
    return FW_ALNUM.sub(lambda m: nfkc(m.group()), v)

def fx_width_mix(v: str, cx: CellCtx) -> str | None:
    ""
    return FW_DIGIT.sub(lambda m: nfkc(m.group()), v)

def fx_halfwidth_kana(v: str, cx: CellCtx) -> str | None:
    ""
    return HW_KANA.sub(lambda m: nfkc(m.group()), v)

def fx_env_char(v: str, cx: CellCtx) -> str | None:
    ""
    out = ENV_CHAR.sub(lambda m: nfkc(m.group()), v)
    return None if ENV_CHAR.search(out) else out

def fx_newline(v: str, cx: CellCtx) -> str | None:
    ""
    def rep(m: re.Match) -> str:
        a, b = v[m.start() - 1:m.start()], v[m.end():m.end() + 1]
        return " " if (a.isascii() and a.isalnum() and b.isascii() and b.isalnum()) else ""
    return re.sub(r"(?:\r\n|\r|\n)+", rep, v)

def fx_trailing_space(v: str, cx: CellCtx) -> str | None:
    ""
    return v.strip()

def fx_fullwidth_blank(v: str, cx: CellCtx) -> str | None:
    ""
    return "" if v.strip() == "" else None

def fx_wareki(v: str, cx: CellCtx) -> str | None:
    ""
    s = nfkc(v).strip()
    s = re.sub(r"\s+", "", s)
    m = re.fullmatch(r"(令和|平成|昭和|大正|明治)(\d{1,2}|元)年(?:(\d{1,2})月(?:(\d{1,2})日)?)?", s) \
        or re.fullmatch(r"([RHSTM])(\d{1,2}|元)[./\-年](\d{1,2})[./\-月](\d{1,2})日?", s)
    if not m:
        return None
    base, top = ERAS[m.group(1)]
    n = 1 if m.group(2) == "元" else int(m.group(2))
    if not 1 <= n <= top:
        return None
    y = base + n
    if m.group(3) is None:
        return f"{y:04d}"
    if m.group(4) is None:
        return None
    return iso(y, int(m.group(3)), int(m.group(4)))

def fx_date(v: str, cx: CellCtx) -> str | None:
    ""
    s = nfkc(v).strip()
    for ch in HYPHENS:
        s = s.replace(ch, "-")
    m = re.fullmatch(r"(\d{4})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{1,2})", s) \
        or re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日", s) or re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s)
    if m:
        return iso(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if re.fullmatch(r"\d{4}年?", s):
        return s[:4]
    return fx_wareki(v, cx)

def fx_date_hyphen_char(v: str, cx: CellCtx) -> str | None:
    ""
    s = v
    for ch in HYPHENS:
        s = s.replace(ch, "-")
    return s if DATE_OK.match(s.strip()) else None

def fx_time(v: str, cx: CellCtx) -> str | None:
    ""
    s = re.sub(r"\s+", "", nfkc(v).strip())
    ampm = None
    m = re.fullmatch(r"(午前|午後|AM|PM|am|pm)?(\d{1,2})[:時](\d{1,2})?分?(?::?(\d{1,2})秒?)?(午前|午後|AM|PM|am|pm)?", s)
    if not m:
        return None
    ampm = m.group(1) or m.group(5)
    h, mi = int(m.group(2)), int(m.group(3) or 0)
    sec = m.group(4)
    if ampm:
        if h > 12:
            return None
        if ampm in ("午後", "PM", "pm") and h < 12:
            h += 12
        if ampm in ("午前", "AM", "am") and h == 12:
            h = 0
    if not (0 <= h <= 23 and 0 <= mi <= 59) or (sec is not None and not 0 <= int(sec) <= 59):
        return None
    return f"{h:02d}:{mi:02d}" + (f":{int(sec):02d}" if sec is not None else "")

def fx_dow(v: str, cx: CellCtx) -> str | None:
    ""
    s = nfkc(v).strip().replace("曜日", "").replace("曜", "")

    def span(m: re.Match) -> str:
        a, b = DAYS.index(m.group(1)), DAYS.index(m.group(2))
        return "".join(DAYS[(a + k) % 7] for k in range((b - a) % 7 + 1))
    s = re.sub(r"([月火水木金土日])\s*[~～〜\-－‐ー]\s*([月火水木金土日])", span, s)
    chars: list[str] = []
    for p in re.split(r"[・、,，;；\s/／]+|及び|と", s):
        if not p:
            continue
        if not all(ch in DOW_CHARS for ch in p):
            return None
        chars += list(p)
    if not chars:
        return None
    return "".join(sorted(set(chars), key=DOW_CHARS.index))

def tel_ok(s: str) -> bool:
    return any(p.match(s) for p in TEL_FORMS)

def _tel_norm(s: str) -> str:
    s = nfkc(s).strip()
    for ch in HYPHENS + "ｰ":
        s = s.replace(ch, "-")
    s = s.replace("【", "(").replace("】", ")").replace("［", "(").replace("］", ")")
    s = re.sub(r"\s*-\s*", "-", s)
    s = re.sub(r"(?<=\d)\s+(?=\d)", "-", s)
    return re.sub(r"\s*([()])\s*", r"\1", s)

def fx_tel_char(v: str, cx: CellCtx) -> str | None:
    ""
    s = _tel_norm(v)
    return s if tel_ok(s) else None

def fx_tel_annot(v: str, cx: CellCtx) -> str | None:
    ""
    if "内線" in v:
        return None
    s = re.sub(r"[（(][^）)]*[^\d\s（）()\-‐－][^）)]*[）)]", "", nfkc(v))
    s = re.sub(r"代表|直通", "", s)
    s = _tel_norm(s)
    return s if tel_ok(s) else None

def fx_tel_multi(v: str, cx: CellCtx) -> str | None:
    ""
    if cx.book != "A":
        return None
    parts = [p for p in re.split(r"\s*(?:[、,，;；/／]|\s{1,}(?=[\d(（]))\s*", nfkc(v).strip()) if p]
    parts = [_tel_norm(p) for p in parts]
    return " / ".join(parts) if len(parts) >= 2 and all(tel_ok(p) for p in parts) else None

def fx_ext(v: str, cx: CellCtx) -> str | None:
    ""
    s = re.sub(r"^内線\s*", "", nfkc(v).strip())
    parts = [p for p in re.split(r"\s*[、,，;；/／]\s*", s) if p]
    return " / ".join(parts) if parts and all(p.isdigit() and p.isascii() for p in parts) else None

def fx_number(v: str, cx: CellCtx) -> str | None:
    ""
    s = nfkc(v).strip()
    if QUALIFIER.search(s):
        return None
    s = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", s)
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*([^\d\s.+\-]{1,4})?", s)
    return m.group(1) if m else None

def fx_kana(v: str, cx: CellCtx) -> str | None:
    ""
    s = "".join(chr(ord(ch) + 0x60) if "ぁ" <= ch <= "ゖ" else ch for ch in v)
    return re.sub(r"(?<=[゠-ヿ])[－‐\-―‑−]", "ー", s)

def lg_checkdigit(code5: str) -> str:
    ""
    s = sum(int(d) * w for d, w in zip(code5, (6, 5, 4, 3, 2), strict=True))
    return str((11 - s % 11) % 10)

def fx_lgcode_format(v: str, cx: CellCtx) -> str | None:
    ""
    s = re.sub(r"[\s\-]", "", nfkc(v))
    return s if re.fullmatch(r"\d{6}", s) and lg_checkdigit(s[:5]) == s[5] else None

def fx_lgcode_5digit(v: str, cx: CellCtx) -> str | None:
    ""
    s = nfkc(v).strip()
    return s + lg_checkdigit(s) if re.fullmatch(r"\d{5}", s) else None

def fx_lgcode_zero(v: str, cx: CellCtx) -> str | None:
    ""
    s = "0" + nfkc(v).strip()
    return s if re.fullmatch(r"\d{6}", s) and lg_checkdigit(s[:5]) == s[5] else None

def fx_id_charset(v: str, cx: CellCtx) -> str | None:
    ""
    s = nfkc(v).strip()
    return s if ID_CHARS.match(s) else None

def fx_id_upper_new(v: str, cx: CellCtx) -> str | None:
    ""
    s = v.lower()
    return s if ID_LOWER.match(s) else None

def fx_machiaza_hyphen(v: str, cx: CellCtx) -> str | None:
    ""
    s = nfkc(v).strip().replace("-", "")
    return s if re.fullmatch(r"\d{7}", s) else None

def fx_postal(v: str, cx: CellCtx) -> str | None:
    ""
    s = nfkc(v).strip().lstrip("〒").strip()
    m = re.fullmatch(r"(\d{3})-(\d{4})", s)
    return m.group(1) + m.group(2) if m else None

def fx_latlon_nondec(v: str, cx: CellCtx) -> str | None:
    ""
    s = re.sub(r"\s+", "", nfkc(v))
    m = re.fullmatch(r"(北緯|南緯|東経|西経|[NSEW])?(\d{1,3})[°度](\d{1,2})['′分](\d{1,2}(?:\.\d+)?)(?:\"|″|''|秒)?([NSEW])?", s)
    if not m:
        return None
    deg, mi, se = int(m.group(2)), int(m.group(3)), float(m.group(4))
    if mi >= 60 or se >= 60:
        return None
    x = deg + mi / 60 + se / 3600
    if (m.group(1) or "") in ("南緯", "西経", "S", "W") or (m.group(5) or "") in ("S", "W"):
        x = -x
    return f"{x:.6f}"

def fx_date_serial(v: str, cx: CellCtx) -> str | None:
    ""
    s = nfkc(v).strip()
    if "date" in cx.checks and re.fullmatch(r"\d{5}(?:\.0+)?", s):
        return (EXCEL_EPOCH + _dt.timedelta(days=int(float(s)))).isoformat()
    if "time" in cx.checks and re.fullmatch(r"0?\.\d+", s):
        t = round(float(s) * 1440)
        return f"{t // 60:02d}:{t % 60:02d}" if t < 1440 else None
    return None

def fx_vocab(v: str, cx: CellCtx) -> str | None:
    ""
    tbl = index().current.get(cx.family)
    it = next((x for x in (tbl.items if tbl else []) if x.name == cx.item), None)
    if it is None:
        return None
    allowed, conflict = checks.vocab_allowed(it, index())
    if not allowed or conflict:
        return None
    loose = {norm_loose(a): a for a in allowed}
    out = []
    for p in ([x.strip() for x in v.split(";")] if ";" in v else [v]):
        lo = norm_loose(p)
        if p in allowed:
            out.append(p)
        elif lo in loose:
            out.append(loose[lo])
        elif checks.YES_MAP.get(p) in allowed:
            out.append(checks.YES_MAP[p])
        elif checks.YES_MAP.get(lo) in allowed:
            out.append(checks.YES_MAP[lo])
        else:
            return None
    return ";".join(out)

SWAP = "V-LATLON-SWAPPED"

def fx_swap(v: str, cx: CellCtx) -> str | None:
    ""
    other = {"緯度": "経度", "経度": "緯度"}.get(cx.item or "")
    k = cx.col_of_item(other) if other else None
    return None if k is None else cx.chunk["rows"][cx.i][k]

FIXERS: dict[str, Fixer] = {f.code: f for f in [
    Fixer("F-FULLWIDTH-ALNUM", fx_fullwidth_alnum, ("DA-MSODS-COM-01",), "rules.csv DA-MSODS-COM-01"),
    Fixer("V-WIDTH-MIX", fx_width_mix, ("DA-MSODS-COM-01",), "rules.csv DA-MSODS-COM-01"),
    Fixer("F-HALFWIDTH-KANA", fx_halfwidth_kana, ("DA-MSODS-COM-02",), "rules.csv DA-MSODS-COM-02"),
    Fixer("F-ENV-CHAR", fx_env_char, ("DA-MSODS-COM-03",), "rules.csv DA-MSODS-COM-03＋Unicode UAX #15（NFKC）"),
    Fixer("V-TRAILING-SPACE", fx_trailing_space, ("MIC-STAT-1-5",), "rules.csv MIC-STAT-1-5（準用）"),
    Fixer("V-FULLWIDTH-BLANK", fx_fullwidth_blank, ("MIC-STAT-1-5",), "rules.csv MIC-STAT-1-5（準用）"),
    Fixer("S-FIELD-NEWLINE", fx_newline, ("DA-MSODS-COM-04",), "rules.csv DA-MSODS-COM-04"),
    Fixer("F-DATE", fx_date, ("DA-MSODS-COM-DATE", "DA-GIF-441-01"), "rules.csv DA-GIF-441-01・DA-MSODS-COM-DATE"),
    Fixer("F-DATE-SLASH", fx_date, ("DA-GIF-441-01", "判断の記録 No.3"), "rules.csv DA-GIF-441-01・判断の記録 No.3"),
    Fixer("F-DATE-HYPHEN-CHAR", fx_date_hyphen_char, ("DA-GIF-441-01", "判断の記録 No.4"),
          "判断の記録 No.4（U+002D）"),
    Fixer("F-DATE-WAREKI", fx_wareki, ("DA-GIF-441-05", "DA-GIF-441-01"), "rules.csv DA-GIF-441-05"),
    Fixer("V-WAREKI-ONLY", fx_wareki, ("DA-GIF-441-05", "DA-GIF-441-01"), "rules.csv DA-GIF-441-05"),
    Fixer("V-ERA-MIX", fx_wareki, ("DA-GIF-441-05", "DA-GIF-441-01"), "rules.csv DA-GIF-441-05"),
    Fixer("V-DATE-SERIAL", fx_date_serial, ("DA-GIF-441-01", "DA-GIF-441-03"),
          "rules.csv DA-GIF-441-01・441-03＋表計算ソフトの 1900 年の系"),
    Fixer("F-TIME", fx_time, ("DA-MSODS-COM-TIME", "DA-GIF-441-03", "DA-GIF-441-05"), "rules.csv DA-GIF-441-03・441-05"),
    Fixer("V-TIME-FORMAT-MIX", fx_time, ("DA-GIF-441-03",), "rules.csv DA-GIF-441-03"),
    Fixer("F-DOW", fx_dow, ("DA-MSODS-COM-DOW", "DA-GIF-441-02"), "rules.csv DA-GIF-441-02"),
    Fixer("F-TEL-CHAR", fx_tel_char, ("DA-GIF-445-01",), "rules.csv DA-GIF-445-01"),
    Fixer("F-TEL-ANNOT", fx_tel_annot, ("DA-GIF-445-02",), "rules.csv DA-GIF-445-02"),
    Fixer("F-TEL-MULTI-SEP", fx_tel_multi, ("DA-MSODS-COM-TEL", "DA-GIF-445-02"), "rules.csv DA-MSODS-COM-TEL"),
    Fixer("F-EXT", fx_ext, ("DA-MSODS-COM-EXT",), "rules.csv DA-MSODS-COM-EXT"),
    Fixer("F-NUMBER", fx_number, ("MIC-STAT-1-3",), "定義書の形式欄（数値）・rules.csv MIC-STAT-1-3（準用）"),
    Fixer("V-THOUSAND-SEP", fx_number, ("MIC-STAT-1-3",), "rules.csv MIC-STAT-1-3（準用）"),
    Fixer("V-UNIT-IN-NUM", fx_number, ("MIC-STAT-1-3",), "rules.csv MIC-STAT-1-3（準用）"),
    Fixer("F-KANA", fx_kana, ("DA-MSODS-COM-KANA", "DA-MSODS-COM-02"), "rules.csv DA-MSODS-COM-KANA"),
    Fixer("F-LGCODE-FORMAT", fx_lgcode_format, ("DA-MSODS-COM-ID-CODE",), "rules.csv DA-MSODS-COM-ID-CODE"),
    Fixer("F-LGCODE-5DIGIT", fx_lgcode_5digit, ("MIC-LGCODE-04", "判断の記録 No.24"),
          "判断の記録 No.24・rules.csv MIC-LGCODE-04"),
    Fixer("F-LGCODE-LEADING-ZERO", fx_lgcode_zero, ("DA-MSODS-COM-ID-CODE",), "rules.csv DA-MSODS-COM-ID-CODE"),
    Fixer("F-ID-CHARSET", fx_id_charset, ("DA-MSODS-COM-ID",), "rules.csv DA-MSODS-COM-ID"),
    Fixer("F-ID-UPPER-NEW", fx_id_upper_new, ("判断の記録 No.8",), "定義書A 第3.07版 D21〜D27・判断の記録 No.8"),
    Fixer("F-MACHIAZA-HYPHEN", fx_machiaza_hyphen, ("DA-ABR-01", "判断の記録 No.5"), "判断の記録 No.5"),
    Fixer("F-POSTAL-HYPHEN", fx_postal, ("DA-GIF-443-01",), "rules.csv DA-GIF-443-01"),
    Fixer("V-POSTAL-HYPHEN-MIX", fx_postal, ("DA-GIF-443-01",), "rules.csv DA-GIF-443-01"),
    Fixer("F-LATLON-NONDEC", fx_latlon_nondec, ("DA-GIF-444-01",), "rules.csv DA-GIF-444-01"),
    Fixer(SWAP, fx_swap, ("DA-GIF-444-01",), "rules.csv DA-GIF-444-01"),
    Fixer("F-VOCAB", fx_vocab, ("DA-MSODS-COM-YESNO", "DA-MSODS-COM-OKNG"),
          "定義書の統制語彙（guidelines/schemas/_vocabularies.csv）・照合の道具の YES_MAP"),
]}
PRIORITY = {c: k for k, c in enumerate(FIXERS)}

def rules_table() -> list[dict]:
    ""
    return [{"code": f.code, "fixer": f.fn.__name__, "rule_ids": list(f.rule_ids), "source": f.source,
             "tool_rule": checks.REG[f.code][3], "tool_difficulty": checks.REG[f.code][2]} for f in FIXERS.values()]

def rules_md5() -> str:
    return sc.md5_text(sc.dumps({"rules": rules_table(), "version": RULE_FIX_VERSION}))

@dataclass
class CellResult:
    i: int
    j: int
    codes: list[str]
    value: str | None
    reason: str = ""
    pair: tuple[int, int] | None = None

@dataclass
class ChunkResult:
    chunk_id: str
    cells: list[CellResult] = field(default_factory=list)
    n_profile: int = 0

def _ctx(chunk: dict, prof: dict, i: int, j: int) -> CellCtx:
    cols = {c.get("name"): c for c in prof.get("columns") or []}
    items = [(cols.get(norm_exact(h)) or {}).get("item") for h in chunk["columns"]]
    chk = list((cols.get(norm_exact(chunk["columns"][j])) or {}).get("checks") or [])
    fam = (prof.get("dataset") or {}).get("family") or chunk["family"]
    return CellCtx(chunk, i, j, items[j], chk, fam, chunk["book"], items)

def cell_flags(chunk: dict) -> tuple[dict, Counter, dict[tuple[int, int], list[str]], int]:
    ""
    rows = chunk["rows"]
    prof, f0 = profile_rows(chunk, rows)
    c0 = flag_counts(f0)
    n = 1
    names = [norm_exact(h) for h in chunk["columns"]]
    want = sorted({col for (code, col) in c0 if cell_level(code) and col in names})
    flags: dict[tuple[int, int], list[str]] = {}
    for col in want:
        j = names.index(col)
        codes_here = {code for (code, cc) in c0 if cc == col and cell_level(code)}
        for i in range(len(rows)):
            if rows[i][j] == "":
                got = [c for c in BLANK_CODES if c in codes_here]
            else:
                r2 = [list(r) for r in rows]
                r2[i][j] = ""
                _, f1 = profile_rows(chunk, r2)
                n += 1
                c1 = flag_counts(f1)
                got = [code for code in codes_here if c1.get((code, col), 0) < c0[(code, col)]]
            if got:
                flags[(i, j)] = sorted(got, key=lambda c: (PRIORITY.get(c, len(PRIORITY)), c))
    return prof, c0, flags, n

def _verify(chunk: dict, c0: Counter, subst: dict[tuple[int, int], str], codes: list[str]) -> tuple[bool, int]:
    ""
    rows = [list(r) for r in chunk["rows"]]
    for (i, j), v in subst.items():
        rows[i][j] = v
    _, f2 = profile_rows(chunk, rows)
    c2 = flag_counts(f2)
    cols = {norm_exact(chunk["columns"][j]) for (_, j) in subst}
    for (_i, j) in subst:
        col = norm_exact(chunk["columns"][j])
        if any(c2.get((code, col), 0) >= c0.get((code, col), 0) for code in codes if (code, col) in c0):
            return False, 1
    for (code, col), n in c2.items():
        if col in cols and n > c0.get((code, col), 0):
            return False, 1
    return True, 1

def fix_chunk(chunk: dict) -> ChunkResult:
    prof, c0, flags, n = cell_flags(chunk)
    res = ChunkResult(chunk["chunk_id"], n_profile=n)
    done: set = set()
    for (i, j), codes in sorted(flags.items()):
        if (i, j) in done:
            continue
        cx = _ctx(chunk, prof, i, j)
        have = [c for c in codes if c in FIXERS]
        missing = [c for c in codes if c not in FIXERS]
        if not have:
            res.cells.append(CellResult(i, j, codes, None, "置き換えの無い番号: " + ";".join(missing)))
            continue
        v = chunk["rows"][i][j]
        subst: dict[tuple[int, int], str] = {}
        pair = None
        bad = ""
        for code in have:
            if code == SWAP:
                other = {"緯度": "経度", "経度": "緯度"}.get(cx.item or "")
                k = cx.col_of_item(other) if other else None
                if k is None:
                    bad = code
                    break
                pair = (i, k)
                subst[pair] = chunk["rows"][i][j]
            out = FIXERS[code].fn(v, cx)
            if out is None:
                if v != chunk["rows"][i][j]:
                    continue
                bad = code
                break
            v = out
        if bad:
            res.cells.append(CellResult(i, j, codes, None, f"置き換えで決まらない値: {bad}"))
            continue
        if v == chunk["rows"][i][j] and not pair:
            res.cells.append(CellResult(i, j, codes, None, "置き換えても値が変わらない"))
            continue
        subst[(i, j)] = v
        ok, k = _verify(chunk, c0, subst, codes)
        res.n_profile += k
        if not ok:
            res.cells.append(CellResult(i, j, codes, None, "直した値で旗が残る（置き換えの無い番号: " + ";".join(missing) + "）"
                                        if missing else "直した値がまだ旗を立てる"))
            continue
        res.cells.append(CellResult(i, j, codes, v, "", pair))
        done.add((i, j))
        if pair:
            pi, pj = pair
            res.cells.append(CellResult(pi, pj, flags.get(pair, [SWAP]), subst[pair], "", (i, j)))
            done.add(pair)
    return res

def rule_outs(chunk: dict, res: ChunkResult) -> list[dict]:
    out = []
    order = sorted(res.cells, key=lambda c: (c.i, c.j))
    for c in order:
        out.append(asdict(sc.RuleOut(chunk["chunk_id"], chunk["row_nos"][c.i], chunk["columns"][c.j], ";".join(c.codes),
                                     c.value, c.value is None)))
    return out

def stem_of(out: Path) -> Path:
    return out.with_suffix("") if out.suffix else out

def tool_md5() -> dict[str, str]:
    return {k: sc.md5_file(p) for k, p in TOOL_FILES.items()}

def run(chunks_path: Path, out: Path) -> dict:
    if not chunks_path.exists():
        raise Stop(4, f"塊のファイルが無い: {chunks_path}")
    try:
        chunks = sc.read_chunks(chunks_path)
    except (sc.SchemaError, json.JSONDecodeError, KeyError) as e:
        raise Stop(4, f"塊のファイルが型に合わない: {e}") from e
    outs, details = [], []
    reasons: Counter = Counter()
    by_code: Counter = Counter()
    n_prof = 0
    for ch in chunks:
        res = fix_chunk(ch)
        n_prof += res.n_profile
        outs += rule_outs(ch, res)
        for c in sorted(res.cells, key=lambda c: (c.i, c.j)):
            details.append({"chunk_id": ch["chunk_id"], "row": ch["row_nos"][c.i], "column": ch["columns"][c.j],
                            "codes": c.codes, "fixed": c.value is not None, "reason": c.reason,
                            "pair": None if c.pair is None else [ch["row_nos"][c.pair[0]], ch["columns"][c.pair[1]]]})
            reasons[c.reason or "直した"] += 1
            for code in c.codes:
                by_code[(code, "直した" if c.value is not None else "決められない")] += 1
    stem = stem_of(out)
    md5_out = sc.write_jsonl(out, outs)
    md5_det = sc.write_jsonl(stem.with_name(stem.name + ".detail.jsonl"), details)
    head = {"schema": "syn-rule-out-head/1", "rule_fix_version": RULE_FIX_VERSION, "rule_fix_md5": RULE_FIX_MD5,
            "rules_md5": rules_md5(), "view": VIEW, "flag_levels": list(FLAG_LEVELS),
            "n_rules": len(FIXERS), "rules": rules_table(), "tool_md5": tool_md5(),
            "chunks_file": str(chunks_path), "chunks_md5": sc.md5_file(chunks_path), "n_chunks": len(chunks),
            "out_md5": md5_out, "detail_md5": md5_det, "n_cells_flagged": len(outs),
            "n_fixed": sum(1 for o in outs if not o["undecided"]), "n_undecided": sum(1 for o in outs if o["undecided"]),
            "reasons": dict(sorted(reasons.items())),
            "by_code": {f"{k}|{v}": n for (k, v), n in sorted(by_code.items())}, "n_profile_runs": n_prof}
    stem.with_name(stem.name + ".head.json").write_text(json.dumps(head, ensure_ascii=False, indent=1, sort_keys=True)
                                                       + "\n", encoding="utf-8")
    return head

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("rules")
    a = sub.add_parser("run")
    a.add_argument("--chunks", required=True)
    a.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "rules":
        print(f"rule_fix {RULE_FIX_VERSION} md5 {RULE_FIX_MD5} rules_md5 {rules_md5()} 決まりの数 {len(FIXERS)}")
        for r in rules_table():
            print(f"  {r['code']:22s} {r['fixer']:20s} {','.join(r['rule_ids']):40s} {r['source']}")
        return 0
    try:
        h = run(Path(a.chunks), Path(a.out))
    except Stop as e:
        print(f"止めた: {e}", file=sys.stderr)
        return e.rc
    print(f"塊 {h['n_chunks']}・旗のセル {h['n_cells_flagged']}・直した {h['n_fixed']}・決められない {h['n_undecided']}"
          f"・照らした回数 {h['n_profile_runs']}（決まり {h['n_rules']}・md5 {h['rule_fix_md5']}）")
    return 0

if __name__ == "__main__":
    sys.exit(main())
