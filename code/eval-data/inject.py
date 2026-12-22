"""表に、種類と難しさを決めた誤りとおとりを入れる。作る関数の一覧は `python3 code/eval-data/inject.py kinds`。"""
from __future__ import annotations

import argparse
import copy
import csv
import functools
import json
import math
import os
import random
import re
import sys
import tempfile
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOD = HERE.parents[1] / "demo" / "research"
sys.path[:0] = [str(HERE), str(MOD / "opendata-survey" / "tools"),
                str(MOD / "investigations" / "2026-10-16-ll1-llm-plan" / "scripts" / "lx3-tools"),
                str(MOD / "investigations" / "2026-10-19-model-selection" / "scripts")]
import g23_tool
import lora_train_data as ltd
import schema as sc
from conformance import checks, readers
from conformance.schema_index import SchemaIndex

CATALOG = HERE / "error-catalog.csv"
SEED = 20261021
CHUNK_ROWS = ltd.hb.CHUNK
COUNT_WEIGHTS = (0.30, 0.25, 0.20, 0.15, 0.10)
CLEAN_RATIO = 0.2
LAYER_RATIO = (0.5, 0.25, 0.25)
L4_SHARE = 0.2
DECOY_RATIO = 0.1
UNSEEN_RATIO = 0.2
MIN_PER_KIND = 2
MAX_ROUNDS = 4
MAX_REDRAWS = 50
REDRAW_RULE = ("置き方は実行可能性で条件づけた棄却法で引く（数の多重集合は主の種で固定）。行き止まりなら k 回目は "
               "derive_seed(主の種, 'set', 組, 'redraw', k) の乱数で塊ごとの数の割り当てを並べ替え、置き方を引き直す")
FLAG_LEVELS = ("violation", "deviation")
IMPORTANCE = {"違反": 3, "逸脱（明文なし）": 2}
NO_FMT_CHECKS = {"date", "time", "latlon", "lgcode", "id", "digits", "dow", "vocab"}
GENERATOR_MD5 = sc.md5_file(__file__)
ALL_LEVELS = ("L1", "L2", "L3", "L4")
L3_GROUP = ("L1", "L2", "L3")

def group_of(layer: int, level: str) -> tuple[str, ...]:
    ""
    if layer != 3:
        return ALL_LEVELS
    return ("L4",) if level == "L4" else L3_GROUP

class Stop(SystemExit):
    def __init__(self, rc: int, msg: str):
        super().__init__(rc)
        self.rc, self.msg = rc, msg

class DeadEnd(Stop):
    ""

    def __init__(self, msg: str):
        super().__init__(3, msg)

RULE_TOKEN = re.compile(r"[A-Z]{2,}(?:-[A-Z0-9]+)+")

def load_catalog(p: Path | str = CATALOG) -> tuple[dict[str, dict], str]:
    p = Path(p)
    if not p.exists():
        raise Stop(4, f"目録が無い: {p}")
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    return {r["id"]: r for r in rows}, sc.md5_file(p)

def catalog_weight(row: dict) -> float:
    n = row.get("表の数_f_高中") or row.get("表の数_f_全体") or "1"
    try:
        n = max(1, int(n))
    except ValueError:
        n = 1
    return math.sqrt(n) * IMPORTANCE.get(row.get("水準", ""), 1)

def rule_ids(row: dict | None) -> list[str]:
    return sorted(set(RULE_TOKEN.findall((row or {}).get("決まり（規則の番号）", ""))))

@dataclass
class Ctx:
    ""
    chunk: sc.Chunk
    base: list[list[str]]
    items: list[str | None]
    checks: list[list[str]]
    patterns: dict[str, str]
    bad_cols: set[int]
    no_inject: set[tuple[int, int]]
    used: set = field(default_factory=set)
    locked: set = field(default_factory=set)
    decoys: int = 0

    def col(self, item: str) -> int | None:
        for j, it in enumerate(self.items):
            if it == item:
                return j
        return None

    def v(self, i: int, j: int) -> str:
        return self.base[i][j]

    def colvals(self, j: int) -> list[str]:
        return [r[j] for r in self.base]

@dataclass
class Made:
    value: str
    allowed: list[str]
    form: str
    category: str
    depends: list[tuple[int, int]] = field(default_factory=list)

@dataclass(frozen=True)
class Maker:
    name: str
    type_id: str
    layer: int
    levels: tuple[str, ...]
    elig: Callable
    make: Callable
    in_catalog: bool = True
    decoy: bool = False
    decoy_kind: str = ""

    @property
    def kind(self) -> str:
        return self.decoy_kind if self.decoy else self.type_id

MAKERS: list[Maker] = []

def maker(name, type_id, layer, levels, in_catalog=True, decoy=False, decoy_kind=""):
    def deco(fn_pair):
        elig, make = fn_pair
        MAKERS.append(Maker(name, type_id, layer, tuple(levels), elig, make, in_catalog, decoy, decoy_kind))
        return fn_pair
    return deco

ASCII_ALNUM = re.compile(r"[0-9A-Za-z]")
ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
HHMM = re.compile(r"^(\d{2}):(\d{2})$")
DIGITS = re.compile(r"^\d+$")
DEC = re.compile(r"^(-?\d+)\.(\d+)$")
KANJI = re.compile(r"[一-鿿]")
DOW = "月火水木金土日"
PREFS: list[str] = []
FW_HYPHEN = "－"

def _hw_table() -> dict[str, str]:
    t: dict[str, str] = {}
    for cp in range(0xFF66, 0xFF9E):
        h = chr(cp)
        t.setdefault(unicodedata.normalize("NFKC", h), h)
        for mark in ("ﾞ", "ﾟ"):
            full = unicodedata.normalize("NFKC", h + mark)
            if len(full) == 1:
                t.setdefault(full, h + mark)
    return t

HW = _hw_table()

def is_kata(ch: str) -> bool:
    return ch in HW

def hw_kana(s: str) -> str:
    return "".join(HW.get(ch, ch) for ch in s)

def text_col(c: Ctx, j: int) -> bool:
    return not (set(c.checks[j]) & NO_FMT_CHECKS)

def plain(c: Ctx, j: int) -> bool:
    ""
    return not c.checks[j] or set(c.checks[j]) <= {"kana"}

def lg_checkdigit_ok(v: str) -> bool:
    return bool(re.fullmatch(r"\d{6}", v)) and checks.lgcode_checkdigit(v[:5]) == v[5]

def wareki(d: date) -> str | None:
    for start, era, off in ((date(2019, 5, 1), "令和", 2018), (date(1989, 1, 8), "平成", 1988),
                            (date(1926, 12, 25), "昭和", 1925)):
        if d >= start:
            n = d.year - off
            return f"{era}{'元' if n == 1 else n}年{d.month}月{d.day}日"
    return None

def iso_date(v: str) -> date | None:
    m = ISO.match(v)
    if not m:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None

def seq_ids(vals: list[str]) -> bool:
    ""
    ms = [re.match(r"^(.*?)(\d+)$", v) for v in vals]
    if not vals or any(m is None for m in ms):
        return False
    heads = {m[1] for m in ms}
    nums = [int(m[2]) for m in ms]
    return len(heads) == 1 and all(b - a == 1 for a, b in zip(nums, nums[1:], strict=False))

def others_in_col(c: Ctx, i: int, j: int) -> list[str]:
    return [r[j] for k, r in enumerate(c.base) if k != i]

def constant_col(c: Ctx, j: int) -> bool:
    vs = c.colvals(j)
    return bool(vs) and all(x == vs[0] and x for x in vs)

def _fw_elig(c, i, j, lv):
    v = c.v(i, j)
    return text_col(c, j) and len(ASCII_ALNUM.findall(v)) >= (2 if lv == "L1" else 1) and len(v) >= 2

def _fw_make(c, i, j, lv, rng):
    v = c.v(i, j)
    if lv == "L1":
        return Made(ltd.zenkaku(v), [v], "value", "A")
    pos = [k for k, ch in enumerate(v) if ASCII_ALNUM.fullmatch(ch)]
    k = rng.choice(pos)
    return Made(v[:k] + ltd.zenkaku(v[k]) + v[k + 1:], [v], "value", "A")

maker("fw_alnum", "F-FULLWIDTH-ALNUM", 1, ("L1", "L2"))((_fw_elig, _fw_make))

def _nl_elig(c, i, j, lv):
    v = c.v(i, j)
    return plain(c, j) and len(v) >= 4 and v == v.strip() and not v.isascii()

def _nl_make(c, i, j, lv, rng):
    v = c.v(i, j)
    k = rng.randrange(1, len(v))
    return Made(v[:k] + "\n" + v[k:], [v], "value", "A")

maker("newline", "S-FIELD-NEWLINE", 1, ("L2",))((_nl_elig, _nl_make))
LONE_DIGIT = re.compile(r"(?<!\d)[1-9](?!\d)")

def _env_elig(c, i, j, lv):
    return plain(c, j) and bool(LONE_DIGIT.search(c.v(i, j)))

def _env_make(c, i, j, lv, rng):
    v = c.v(i, j)
    m = rng.choice(list(LONE_DIGIT.finditer(v)))
    return Made(v[:m.start()] + chr(0x2460 + int(m[0]) - 1) + v[m.end():], [v], "value", "A")

maker("env_char", "F-ENV-CHAR", 1, ("L2",))((_env_elig, _env_make))

def _hk_elig(c, i, j, lv):
    v = c.v(i, j)
    n = sum(map(is_kata, v))
    return (("kana" in c.checks[j]) or plain(c, j)) and n >= (3 if lv == "L1" else 2)

def _hk_make(c, i, j, lv, rng):
    v = c.v(i, j)
    if lv == "L1":
        return Made(hw_kana(v), [v], "value", "A")
    runs = [m for m in re.finditer(r"[ァ-ヺー]{2,}", v) if all(map(is_kata, m[0]))]
    if not runs:
        return None
    m = rng.choice(runs)
    a = rng.randrange(m.start(), m.end() - 1)
    b = rng.randrange(a + 2, min(m.end(), a + 4) + 1)
    return Made(v[:a] + hw_kana(v[a:b]) + v[b:], [v], "value", "A")

maker("hw_kana", "F-HALFWIDTH-KANA", 1, ("L1", "L2"))((_hk_elig, _hk_make))

def _dslash_elig(c, i, j, lv):
    d = iso_date(c.v(i, j))
    if "date" not in c.checks[j] or d is None or c.chunk.book == "B":
        return False
    return lv == "L1" or d.month < 10 or d.day < 10

def _dslash_make(c, i, j, lv, rng):
    v = c.v(i, j)
    d = iso_date(v)
    new = v.replace("-", "/") if lv == "L1" else f"{d.year}/{d.month}/{d.day}"
    return Made(new, [v], "value", "A")

maker("date_slash", "F-DATE-SLASH", 1, ("L1", "L2"))((_dslash_elig, _dslash_make))

def _wareki_elig(c, i, j, lv):
    d = iso_date(c.v(i, j))
    return "date" in c.checks[j] and d is not None and wareki(d) is not None

maker("date_wareki", "F-DATE-WAREKI", 1, ("L1",))(
    (_wareki_elig, lambda c, i, j, lv, rng: Made(wareki(iso_date(c.v(i, j))), [c.v(i, j)], "value", "A")))

def _serial_elig(c, i, j, lv):
    d = iso_date(c.v(i, j))
    return "date" in c.checks[j] and d is not None and d >= date(1950, 1, 1)

maker("date_serial", "V-DATE-SERIAL", 1, ("L1",))(
    (_serial_elig, lambda c, i, j, lv, rng: Made(str((iso_date(c.v(i, j)) - date(1899, 12, 30)).days),
                                                 [c.v(i, j)], "value", "A")))

def _time_elig(c, i, j, lv):
    m = HHMM.match(c.v(i, j))
    return "time" in c.checks[j] and bool(m) and int(m[1]) < 24 and (lv == "L1" or m[1].startswith("0"))

def _time_make(c, i, j, lv, rng):
    v = c.v(i, j)
    h, mi = int(v[:2]), v[3:]
    new = f"{h}時{int(mi)}分" if lv == "L1" else f"{h}:{mi}"
    return Made(new, [v], "value", "A")

maker("time_fmt", "F-TIME", 1, ("L1", "L2"))((_time_elig, _time_make))

def _unit(c: Ctx, j: int) -> str | None:
    name = c.chunk.columns[j]
    if "世帯" in name:
        return "世帯"
    if re.search(r"人口|男性|女性|歳", name):
        return "人"
    return None

def _num_elig(c, i, j, lv):
    v = c.v(i, j)
    return "number" in c.checks[j] and bool(DIGITS.match(v)) and (int(v) >= 1000 or _unit(c, j) is not None)

def _num_make(c, i, j, lv, rng):
    v = c.v(i, j)
    opts = (["sep"] if int(v) >= 1000 else []) + (["unit"] if _unit(c, j) else [])
    how = rng.choice(opts)
    new = f"{int(v):,}" if how == "sep" else v + _unit(c, j)
    return Made(new, [v], "value", "A")

maker("number_fmt", "F-NUMBER", 1, ("L2",))((_num_elig, _num_make))
maker("number_text", "F-NUMBER-TEXT", 1, ("L2",))(
    (lambda c, i, j, lv: "number" in c.checks[j] and bool(DIGITS.match(c.v(i, j))) and int(c.v(i, j)) > 0,
     lambda c, i, j, lv, rng: Made("約" + c.v(i, j), [c.v(i, j)], "value", "B")))

def _lg_elig(c, i, j, lv):
    return "lgcode" in c.checks[j] and lg_checkdigit_ok(c.v(i, j))

maker("lgcode_5digit", "F-LGCODE-5DIGIT", 1, ("L2",))(
    (_lg_elig, lambda c, i, j, lv, rng: Made(c.v(i, j)[:5], [c.v(i, j)], "value", "A")))

def _lgcd_make(c, i, j, lv, rng):
    v = c.v(i, j)
    d = rng.choice([x for x in "0123456789" if x != v[5]])
    return Made(v[:5] + d, [v], "value", "B")

maker("lgcode_checkdigit", "F-LGCODE-CHECKDIGIT", 1, ("L2",))((_lg_elig, _lgcd_make))
maker("lgcode_lead0", "F-LGCODE-LEADING-ZERO", 1, ("L2",))(
    (lambda c, i, j, lv: _lg_elig(c, i, j, lv) and c.v(i, j).startswith("0"),
     lambda c, i, j, lv, rng: Made(c.v(i, j)[1:], [c.v(i, j)], "value", "A")))

def _lgu_cands(c: Ctx, v: str) -> list[str]:
    known = index().is_known_lg_code
    out = []
    for n in range(1000):
        base = f"{v[:2]}{n:03d}"
        code = base + checks.lgcode_checkdigit(base)
        if code != v and not known(code):
            out.append(code)
    return out

maker("lgcode_unknown", "F-LGCODE-UNKNOWN", 1, ("L2",))(
    (lambda c, i, j, lv: _lg_elig(c, i, j, lv) and constant_col(c, j),
     lambda c, i, j, lv, rng: Made(rng.choice(_lgu_cands(c, c.v(i, j))), [c.v(i, j)], "value", "B")))
ID_PLAIN = re.compile(r"^[0-9A-Za-z-]{4,}$")

def _idc_make(c, i, j, lv, rng):
    v = c.v(i, j)
    k = rng.randrange(1, len(v))
    return Made(v[:k] + " " + v[k:], [v], "value", "A")

maker("id_charset", "F-ID-CHARSET", 1, ("L2",))(
    (lambda c, i, j, lv: "id" in c.checks[j] and bool(ID_PLAIN.match(c.v(i, j))), _idc_make))

def to_dms(v: str) -> str | None:
    m = DEC.match(v)
    if not m:
        return None
    x = float(v)
    sign = "-" if x < 0 else ""
    x = abs(x)
    d = int(x)
    mi = int((x - d) * 60)
    for nd in (4, 5, 6):
        s = round((x - d - mi / 60) * 3600, nd)
        back = d + mi / 60 + s / 3600
        if f"{back:.{len(m[2])}f}" == f"{x:.{len(m[2])}f}":
            return f"{sign}{d}°{mi}'{s:.{nd}f}\""
    return None

maker("latlon_dms", "F-LATLON-NONDEC", 1, ("L1",))(
    (lambda c, i, j, lv: "latlon" in c.checks[j] and to_dms(c.v(i, j)) is not None,
     lambda c, i, j, lv, rng: Made(to_dms(c.v(i, j)), [c.v(i, j)], "value", "A")))
YN = {"有": "あり", "無": "なし"}

def _yn_elig(c, i, j, lv):
    it = c.items[j]
    return "vocab" in c.checks[j] and c.patterns.get(it or "") == "^(有|無)$" and c.v(i, j) in YN

maker("vocab_yn", "F-VOCAB", 1, ("L2",))(
    (_yn_elig, lambda c, i, j, lv, rng: Made(YN[c.v(i, j)], [c.v(i, j)], "value", "A")))

def _dow_elig(c, i, j, lv):
    v = c.v(i, j)
    return "dow" in c.checks[j] and len(v) >= 3 and v in DOW

maker("dow_range", "F-DOW", 1, ("L1",))(
    (_dow_elig, lambda c, i, j, lv, rng: Made(f"{c.v(i, j)[0]}～{c.v(i, j)[-1]}", [c.v(i, j)], "value", "A")))
maker("trailing_space", "V-TRAILING-SPACE", 1, ("L2",))(
    (lambda c, i, j, lv: plain(c, j) and c.v(i, j) != "" and c.v(i, j) == c.v(i, j).strip(),
     lambda c, i, j, lv, rng: Made(c.v(i, j) + " ", [c.v(i, j)], "value", "A")))

def _row_item(c: Ctx, i: int, item: str) -> tuple[int | None, str]:
    j = c.col(item)
    return j, (c.v(i, j) if j is not None else "")

def _x01_elig(c, i, j, lv):
    if c.items[j] != "所在地_連結表記":
        return False
    jc, city = _row_item(c, i, "所在地_市区町村")
    _, pref = _row_item(c, i, "所在地_都道府県")
    return bool(city) and c.v(i, j).startswith(pref + city) and len(c.v(i, j)) > len(pref + city)

def _x01_make(c, i, j, lv, rng):
    v = c.v(i, j)
    jc, city = _row_item(c, i, "所在地_市区町村")
    jp, pref = _row_item(c, i, "所在地_都道府県")
    k = len(pref) + len(city)
    new = v[:k] + city + v[k:] if lv == "L2" else v[:len(pref)] + v[k:]
    deps = [(i, jc)] + ([(i, jp)] if jp is not None else [])
    return Made(new, [v], "value", "B", deps)

maker("x01_city", "X01", 2, ("L2", "L3"))((_x01_elig, _x01_make))

def _x02_elig(c, i, j, lv):
    v = c.v(i, j)
    return c.items[j] == "所在地_連結表記" and any(v.startswith(p) and len(v) > len(p) + 1 for p in PREFS)

def _x02_make(c, i, j, lv, rng):
    v = c.v(i, j)
    p = next(p for p in PREFS if v.startswith(p))
    jp, pref = _row_item(c, i, "所在地_都道府県")
    if jp is not None and pref == p:
        return Made(v[len(p):], [v], "value", "B", [(i, jp)])
    return Made(v[len(p):], [v], "value", "C1")

maker("x02_nopref", "X02", 2, ("L2",))((_x02_elig, _x02_make))
X03_ITEMS = {"名称", "所在地_連結表記", "所在地_町字", "地域名", "設置位置"}

def _x03_spots(c: Ctx, i: int, j: int, lv: str) -> list[tuple[int, list[tuple[int, int]]]]:
    ""
    v = c.v(i, j)
    out = []
    for k, ch in enumerate(v):
        if not KANJI.match(ch):
            continue
        grams = {v[a:a + 2] for a in (k - 1, k) if a >= 0 and a + 2 <= len(v)}
        if not grams:
            continue
        same_row = [(i, jj) for jj, x in enumerate(c.base[i]) if jj != j and any(g in x for g in grams)]
        anywhere = any(any(g in x for g in grams) for ii, r in enumerate(c.base) for jj, x in enumerate(r)
                       if (ii, jj) != (i, j))
        if lv == "L3" and same_row:
            out.append((k, same_row[:1]))
        elif lv == "L4" and not anywhere:
            out.append((k, []))
    return out

def _x03_elig(c, i, j, lv):
    return c.items[j] in X03_ITEMS and bool(_x03_spots(c, i, j, lv))

def _x03_make(c, i, j, lv, rng):
    v = c.v(i, j)
    k, deps = rng.choice(_x03_spots(c, i, j, lv))
    new = v[:k] + "?" + v[k + 1:]
    if lv == "L3":
        return Made(new, [v], "value", "B", deps)
    return Made(new, [], "abstain", "C2")

maker("x03_question", "X03", 2, ("L3", "L4"))((_x03_elig, _x03_make))
NUM_HYPHEN = re.compile(r"(?<=\d)-(?=\d)")

def _x04_elig(c, i, j, lv):
    return c.items[j] in ("所在地_番地以下", "所在地_連結表記") and bool(NUM_HYPHEN.search(c.v(i, j)))

def _x04_make(c, i, j, lv, rng):
    v = c.v(i, j)
    m = rng.choice(list(NUM_HYPHEN.finditer(v)))
    return Made(v[:m.start()] + FW_HYPHEN + v[m.end():], [v], "value", "A")

maker("x04_fw_hyphen", "X04", 2, ("L2",))((_x04_elig, _x04_make))

def _x05_donors(c: Ctx, i: int, j: int) -> list[int]:
    jn = c.col("名称")
    if jn is None or not c.v(i, j):
        return []
    return [k for k in range(len(c.base)) if k != i and c.v(k, j) and c.v(k, j) != c.v(i, j)
            and c.v(k, jn) != c.v(i, jn)]

def _x05_make(c, i, j, lv, rng):
    k = rng.choice(_x05_donors(c, i, j))
    return Made(c.v(k, j), [c.v(i, j)], "value", "B", [(i, c.col("名称")), (k, j)])

maker("x05_kana_swap", "X05", 2, ("L3",))(
    (lambda c, i, j, lv: c.items[j] == "名称_カナ" and bool(_x05_donors(c, i, j)), _x05_make))
X06_EMPTY = ("利用可能曜日", "開始時間", "終了時間")

def _x06_elig(c, i, j, lv):
    if c.items[j] != "利用可能日時特記事項" or not c.v(i, j):
        return False
    js = [c.col(x) for x in X06_EMPTY]
    return all(x is not None for x in js) and all(c.v(i, x) == "" for x in js)

maker("x06_note_blank", "X06", 2, ("L4",))(
    (_x06_elig, lambda c, i, j, lv, rng: Made("", [], "abstain", "C2", [(i, c.col(x)) for x in X06_EMPTY])))

def _x09_cols(c: Ctx) -> tuple | None:
    jt, jm, jf = c.col("総人口"), c.col("男性"), c.col("女性")
    if None in (jt, jm, jf):
        return None
    males = [j for j, it in enumerate(c.items) if it and it.endswith("歳の男性") or (it or "").endswith("歳以上の男性")]
    females = [j for j, it in enumerate(c.items) if it and it.endswith("歳の女性") or (it or "").endswith("歳以上の女性")]
    return jt, jm, jf, males, females

def _x09_elig(c, i, j, lv):
    cs = _x09_cols(c)
    if cs is None or j != cs[0]:
        return False
    jt, jm, jf, males, females = cs
    vals = [c.v(i, x) for x in (jt, jm, jf, *males, *females)]
    if not males or not females or not all(DIGITS.match(x) for x in vals):
        return False
    t, m, f = int(c.v(i, jt)), int(c.v(i, jm)), int(c.v(i, jf))
    return t == m + f and m == sum(int(c.v(i, x)) for x in males) and f == sum(int(c.v(i, x)) for x in females)

def _x09_make(c, i, j, lv, rng):
    jt, jm, jf, _, _ = _x09_cols(c)
    t = int(c.v(i, jt))
    d = rng.choice([x for x in range(-9, 10) if x and t + x > 0])
    return Made(str(t + d), [c.v(i, jt)], "value", "B", [(i, jm), (i, jf)])

maker("x09_total", "X09", 2, ("L3",))((_x09_elig, _x09_make))

def _t12_elig(c, i, j, lv):
    if c.items[j] != "終了時間":
        return False
    js = c.col("開始時間")
    m, ms = HHMM.match(c.v(i, j)), HHMM.match(c.v(i, js) if js is not None else "")
    if not m or not ms or not 13 <= int(m[1]) <= 23:
        return False
    new = f"{int(m[1]) - 12:02d}:{m[2]}"
    col = others_in_col(c, i, j)
    return new < c.v(i, js) and col.count(c.v(i, j)) >= 2 and new not in col

def _t12_make(c, i, j, lv, rng):
    v = c.v(i, j)
    return Made(f"{int(v[:2]) - 12:02d}:{v[3:]}", [v], "value", "B", [(i, c.col("開始時間"))])

maker("l3_end_time_12h", "SYN-TIME-ORDER", 3, ("L3",), in_catalog=False)((_t12_elig, _t12_make))
LG: dict = {}

def _lg_same_pref(code: str) -> list[str]:
    info = LG.get(code)
    if not info:
        return []
    return sorted(k for k, x in LG.items() if x["pref_code"] == info["pref_code"] and x["kind"] != "都道府県" and k != code)

def _lgc_elig(c, i, j, lv):
    jn = c.col("地方公共団体名")
    return (c.items[j] == "全国地方公共団体コード" and jn is not None and constant_col(c, j) and constant_col(c, jn)
            and lg_checkdigit_ok(c.v(i, j)) and bool(_lg_same_pref(c.v(i, j))))

def _lgc_make(c, i, j, lv, rng):
    return Made(rng.choice(_lg_same_pref(c.v(i, j))), [c.v(i, j)], "value", "B", [(i, c.col("地方公共団体名"))])

maker("l3_lg_code", "SYN-LG-CODE-MISMATCH", 3, ("L3",), in_catalog=False)((_lgc_elig, _lgc_make))

def _lgn_forms(c: Ctx, i: int, j: int) -> list[str]:
    jc = c.col("全国地方公共団体コード")
    if c.items[j] != "地方公共団体名" or jc is None or not constant_col(c, j) or not constant_col(c, jc):
        return []
    code, v = c.v(i, jc), c.v(i, j)
    info = LG.get(code)
    if not info:
        return []
    others = [LG[k] for k in _lg_same_pref(code)]
    if v == info["pref_name"] + info["name"]:
        return sorted({o["pref_name"] + o["name"] for o in others} - {v})
    if v == info["name"]:
        return sorted({o["name"] for o in others} - {v})
    return []

maker("l3_lg_name", "SYN-LG-NAME-MISMATCH", 3, ("L3",), in_catalog=False)(
    (lambda c, i, j, lv: bool(_lgn_forms(c, i, j)),
     lambda c, i, j, lv, rng: Made(rng.choice(_lgn_forms(c, i, j)), [c.v(i, j)], "value", "B",
                                   [(i, c.col("全国地方公共団体コード"))])))

def _out_elig(c, i, j, lv):
    if "latlon" not in c.checks[j] or not DEC.match(c.v(i, j)):
        return False
    xs = [float(x) for x in c.colvals(j) if DEC.match(x)]
    lat = c.items[j] == "緯度"
    lo, hi = (20.0, 46.0) if lat else (122.0, 154.0)
    x = float(c.v(i, j))
    return len(xs) >= 5 and max(xs) - min(xs) < 0.5 and lo < x - 1 and x + 1 < hi

def _out_make(c, i, j, lv, rng):
    m = DEC.match(c.v(i, j))
    d = int(m[1]) + rng.choice((-1, 1))
    return Made(f"{d}.{m[2]}", [c.v(i, j)], "value", "B")

maker("l3_latlon_outlier", "SYN-LATLON-OUTLIER", 3, ("L3",), in_catalog=False)((_out_elig, _out_make))

def _idb_elig(c, i, j, lv):
    if "id" not in c.checks[j] or not c.v(i, j):
        return False
    vals = c.colvals(j)
    if not all(vals) or len(set(vals)) != len(vals):
        return False
    return seq_ids(vals) == (lv == "L3")

def _idb_make(c, i, j, lv, rng):
    v = c.v(i, j)
    if lv == "L3":
        deps = [(k, j) for k in (i - 1, i + 1) if 0 <= k < len(c.base)]
        return Made("", [v], "value", "B", deps)
    return Made("", [], "abstain", "C2")

maker("l3_id_blank", "F-ID-BLANK", 3, ("L3", "L4"))((_idb_elig, _idb_make))

def _t6_elig(c, i, j, lv):
    m = DEC.match(c.v(i, j))
    return "latlon" in c.checks[j] and bool(m) and len(m[2]) >= 6

maker("decoy_latlon_short", "F-LATLON-PRECISION", 3, ("decoy",), decoy=True, decoy_kind="T6")(
    (_t6_elig, lambda c, i, j, lv, rng: Made(c.v(i, j)[:c.v(i, j).index(".") + 5], [None], "decoy", "-")))
maker("decoy_english_blank", "SYN-DECOY-T7-BLANK", 3, ("decoy",), in_catalog=False, decoy=True, decoy_kind="T7")(
    (lambda c, i, j, lv: c.items[j] == "名称_英字" and c.v(i, j) != "",
     lambda c, i, j, lv, rng: Made("", [None], "decoy", "-")))
NOSPACE = re.compile(r"(?<=\d)[ 　]+(?=\S)")

def _ns_elig(c, i, j, lv):
    return c.items[j] == "所在地_連結表記" and len(NOSPACE.findall(c.v(i, j))) == 1

maker("decoy_no_space", "SYN-DECOY-T7-NOSPACE", 3, ("decoy",), in_catalog=False, decoy=True, decoy_kind="T7")(
    (_ns_elig, lambda c, i, j, lv, rng: Made(NOSPACE.sub("", c.v(i, j)), [None], "decoy", "-")))

def _t1_elig(c, i, j, lv):
    jk, kind = _row_item(c, i, "高度の種別")
    jp, pos = _row_item(c, i, "設置位置")
    return (c.items[j] == "高度の値" and kind == "階数" and bool(DIGITS.match(c.v(i, j)))
            and not re.search(r"[階FＦ]", pos))

def _t1_make(c, i, j, lv, rng):
    deps = [(i, c.col("高度の種別"))] + ([(i, c.col("設置位置"))] if c.col("設置位置") is not None else [])
    return Made(rng.choice(("-1", "1.5")), [None], "decoy", "-", deps)

maker("decoy_floor", "SYN-DECOY-T1-FLOOR", 3, ("decoy",), in_catalog=False, decoy=True, decoy_kind="T1")(
    (_t1_elig, _t1_make))

def decoy_ok(item: str | None, injected: str, original: str) -> bool:
    ""
    if item in ("緯度", "経度"):
        m = DEC.match(injected)
        return bool(m) and 1 <= len(m[2]) < 6 and original.startswith(injected)
    if item == "名称_英字":
        return injected == ""
    if item == "所在地_連結表記":
        return NOSPACE.sub("", original) == injected
    if item == "高度の値":
        return injected in ("-1", "1.5")
    return False

@functools.cache
def by_kind() -> dict[str, list[Maker]]:
    out: dict[str, list[Maker]] = defaultdict(list)
    for m in MAKERS:
        out[m.kind].append(m)
    return dict(out)

def kind_layer() -> dict[str, int]:
    out = {}
    for k, ms in by_kind().items():
        ls = {m.layer for m in ms}
        if len(ls) != 1:
            raise Stop(2, f"種類 {k} の層が 1 つでない: {ls}")
        out[k] = ls.pop()
    return out

def error_kinds(layer: int) -> list[str]:
    return sorted(k for k, ms in by_kind().items() if not ms[0].decoy and ms[0].layer == layer)

def decoy_kinds() -> list[str]:
    return sorted(k for k, ms in by_kind().items() if ms[0].decoy)

@functools.cache
def kind_levels(kind: str) -> tuple[str, ...]:
    return tuple(sorted({lv for m in by_kind()[kind] for lv in m.levels}, key=sc.LEVELS.index))

def hidden_kinds(seed: int, ratio: float = UNSEEN_RATIO) -> list[str]:
    ""
    out = list(error_kinds(2))
    for layer in (1, 3):
        ks = error_kinds(layer)
        n = max(1, round(ratio * len(ks))) if ks else 0
        out += random.Random(sc.derive_seed(seed, "unseen", layer)).sample(ks, n)
    return sorted(out)

def quota(n: int, weights: list[float], rng: random.Random, minimum: int = 0) -> list[int]:
    ""
    k = len(weights)
    if k == 0:
        if n:
            raise Stop(3, f"{n} 個を配る先が無い")
        return []
    base = [minimum] * k if minimum * k <= n else [n // k] * k
    rest = n - sum(base)
    tot = sum(weights)
    if tot <= 0:
        weights, tot = [1.0] * k, float(k)
    raw = [rest * w / tot for w in weights]
    out = [b + math.floor(r) for b, r in zip(base, raw, strict=True)]
    left = n - sum(out)
    ties = [rng.random() for _ in range(k)]
    order = sorted(range(k), key=lambda x: (-(raw[x] - math.floor(raw[x])), ties[x]))
    for x in order[:left]:
        out[x] += 1
    return out

def plan_counts(n_chunks: int, rng: random.Random, clean_ratio: float = CLEAN_RATIO,
                weights: tuple[float, ...] = COUNT_WEIGHTS) -> list[int]:
    n0 = round(n_chunks * clean_ratio)
    q = quota(n_chunks - n0, list(weights), rng)
    ks = [0] * n0 + [c + 1 for c, n in enumerate(q) for _ in range(n)]
    rng.shuffle(ks)
    return ks

@dataclass
class Spec:
    clean_ratio: float = CLEAN_RATIO
    count_weights: tuple[float, ...] = COUNT_WEIGHTS
    layer_ratio: tuple[float, float, float] = LAYER_RATIO
    l4_share: float = L4_SHARE
    decoy_ratio: float = DECOY_RATIO
    min_per_kind: int = MIN_PER_KIND
    exclude_kinds: tuple[str, ...] = ()
    counts: list[int] | None = None
    n_decoys: int | None = None
    strict_decoys: bool = True
    max_rounds: int = MAX_ROUNDS
    max_redraws: int = MAX_REDRAWS

def keep_columns(header: list[str]) -> tuple[list[int], list[str]]:
    ""
    drop = [bool(ltd.DROP_COLS.search(h)) or bool(ltd.hb.DROP_PAT.search(h)) for h in header]
    return [i for i, x in enumerate(drop) if not x], [h for h, x in zip(header, drop, strict=True) if x]

def base_chunk(b: sc.Base, t: sc.BaseTable, marks: sc.CellMarks, set_name: str, no: int, start: int, seed: int,
               catalog_md5: str, n_rows: int = CHUNK_ROWS, selection: str = "primary") -> tuple[sc.Chunk, set]:
    ""
    if b.family in ltd.DENY_FAMILIES:
        raise Stop(4, f"個人の名前が入りうる様式は使わない: {b.base_id}")
    keep, dropped = keep_columns(t.header)
    rows = [[r[k] for k in keep] for r in t.rows[start:start + n_rows]]
    row_nos = t.orig_rows[start:start + n_rows]
    if len(rows) < n_rows:
        raise Stop(3, f"行が足りない: {b.base_id}（{len(rows)} < {n_rows}）")
    cols = [t.header[k] for k in keep]
    c = sc.Chunk(set_name, sc.chunk_id(set_name, b.sha256, no), b.base_id, b.sha256, b.lg_code, b.family, b.book,
                b.origin, start, row_nos, cols, rows, 0, 0, seed, GENERATOR_MD5, catalog_md5,
                sc.excluded_cells(marks, row_nos, cols), list(b.missing_items), dropped, None, selection,
                schema=sc.SCHEMA_CHUNK_V1)
    pos = {r: i for i, r in enumerate(row_nos)}
    cpos = {h: j for j, h in enumerate(cols)}
    ni = {(pos[r], cpos[h]) for (r, h) in sc.no_inject_cells(marks) if r in pos and h in cpos}
    return c, ni

def set_partition(c: sc.Chunk, partition: str | None) -> sc.Chunk:
    ""
    if partition is not None and partition not in sc.PARTITIONS:
        raise Stop(4, f"区分は {sc.PARTITIONS}: {partition}")
    c.partition = partition
    c.schema = sc.SCHEMA_CHUNK
    return c

_INDEX: SchemaIndex | None = None

def index() -> SchemaIndex:
    global _INDEX
    if _INDEX is None:
        _INDEX = SchemaIndex()
        LG.update(_INDEX.lg)
        PREFS[:] = sorted({x["pref_name"] for x in _INDEX.lg.values()}, key=len, reverse=True)
    return _INDEX

def _profile_rows(c: sc.Chunk, rows: list[list[str]], td: str) -> tuple[dict, list, dict]:
    p = os.path.join(td, f"{c.chunk_id}.csv")
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(c.columns)
        w.writerows(rows)
    e = {"source": "synthetic", "abspath": p, "path": p, "lg_code": c.lg_code, "lg_method": "manifest",
         "hints": [c.family], "sha256": None}
    grid, meta = readers.read_grid(p, ".csv")
    if grid is None:
        raise Stop(4, f"塊の写しが読めない: {c.chunk_id} {meta.get('read_error')}")
    r = g23_tool.profile(index(), e, grid, meta)
    return r, checks.treat_issues(r.get("issues") or [], c.book, "f"), {"e": e, "grid": grid, "meta": meta}

def _counts(issues: list[dict]) -> dict:
    out: dict = Counter()
    for x in issues:
        out[(x["code"], x["column"], x.get("level"))] += x["count"]
    return out

def make_ctx(c: sc.Chunk, ni: set) -> Ctx:
    ""
    ix = index()
    with tempfile.TemporaryDirectory(prefix="syn_") as td:
        r, f, _ = _profile_rows(c, c.rows, td)
    fam = (r.get("dataset") or {}).get("family")
    cols = {x.get("name"): x for x in r.get("columns") or []}
    items = [(cols.get(h) or {}).get("item") for h in c.columns]
    chks = [list((cols.get(h) or {}).get("checks") or []) for h in c.columns]
    bad = {c.columns.index(x["column"]) for x in f if x.get("level") in FLAG_LEVELS and x["column"] in c.columns}
    tbl = ix.current.get(fam or c.family)
    pats = {it.name: it.pattern for it in tbl.items} if tbl else {}
    return Ctx(c, [list(x) for x in c.rows], items, chks, pats, bad, set(ni))

def measure(ctx: Ctx, cells: dict[tuple[int, int], str]) -> dict[tuple[int, int], list[str]]:
    ""
    rows = [list(r) for r in ctx.base]
    for (i, j), v in cells.items():
        rows[i][j] = v
    out = {}
    with tempfile.TemporaryDirectory(prefix="syn_") as td:
        _, f1, _ = _profile_rows(ctx.chunk, rows, td)
        c1 = _counts(f1)
        for (i, j) in cells:
            r2 = copy.deepcopy(rows)
            r2[i][j] = ctx.base[i][j]
            _, f2, _ = _profile_rows(ctx.chunk, r2, td)
            c2 = _counts(f2)
            out[(i, j)] = sorted({f"{k[0]}:{k[2]}" for k, n in c1.items() if c2.get(k, 0) < n})
    return out

def flagged(codes: list[str]) -> bool:
    return any(x.rsplit(":", 1)[1] in FLAG_LEVELS for x in codes)

@dataclass
class Placed:
    ci: int
    i: int
    j: int
    maker: Maker
    level: str
    made: Made

def _static(ctxs: list[Ctx]) -> dict[tuple[int, str, str], list[tuple[int, int]]]:
    ""
    out = {}
    for ci, c in enumerate(ctxs):
        for m in MAKERS:
            for lv in m.levels:
                cells = []
                for i in range(len(c.base)):
                    v_row = c.base[i]
                    for j in range(len(c.chunk.columns)):
                        if (i, j) in c.no_inject or j in c.bad_cols or ltd.PRE_EXISTING.search(v_row[j] or ""):
                            continue
                        try:
                            if m.elig(c, i, j, lv):
                                cells.append((i, j))
                        except (ValueError, IndexError, KeyError):
                            continue
                out[(ci, m.name, lv)] = cells
    return out

def _try_place(ctxs, static, ci, m, lv, rng, banned) -> Placed | None:
    c = ctxs[ci]
    free = [x for x in static[(ci, m.name, lv)] if x not in c.used and x not in c.locked
            and (ci, x, m.name) not in banned]
    rng.shuffle(free)
    for (i, j) in free:
        made = m.make(c, i, j, lv, rng)
        if made is None or made.value == c.base[i][j]:
            continue
        deps = [d for d in made.depends if d[1] is not None]
        if any(d in c.used for d in deps):
            continue
        made.depends = deps
        c.used.add((i, j))
        c.locked |= set(deps)
        return Placed(ci, i, j, m, lv, made)
    return None

def _unplace(ctxs, p: Placed) -> None:
    c = ctxs[p.ci]
    c.used.discard((p.i, p.j))
    for d in p.made.depends:
        c.locked.discard(d)

def redraw_seed(seed: int, set_name: str, redraw: int, stream: str | None = None) -> int:
    ""
    if stream is None:
        return sc.derive_seed(seed, "set", set_name, "redraw", redraw)
    return sc.derive_seed(seed, "set", set_name, stream, "redraw", redraw)

def inject_set(ctxs: list[Ctx], set_name: str, seed: int, catalog: dict[str, dict], hidden: list[str],
               spec: Spec | None = None, do_measure: bool = True, *, stream: str | None = None,
               counts: list[int] | None = None, n_layer: dict[int, int] | None = None
               ) -> tuple[list[dict], list[dict], dict]:
    ""
    spec = spec or Spec()
    if spec.max_redraws < 0:
        raise Stop(4, f"引き直しの上限は 0 以上: {spec.max_redraws}")
    if counts is not None and spec.counts is not None:
        raise Stop(4, "塊ごとの数は counts か spec.counts の片方だけ")
    index()
    rng = random.Random(sc.derive_seed(seed, "set", set_name) if stream is None
                        else sc.derive_seed(seed, "set", set_name, stream))
    rep: dict = {"set": set_name, "chunks": len(ctxs)}
    if stream is not None:
        rep["stream"] = stream
    fixed_counts = spec.counts is not None
    if counts is not None:
        if len(counts) != len(ctxs):
            raise Stop(4, f"塊ごとの数の長さ {len(counts)} が塊の数 {len(ctxs)} と違う")
        counts = list(counts)
    elif fixed_counts:
        counts = list(spec.counts)
    else:
        counts = plan_counts(len(ctxs), rng, spec.clean_ratio, spec.count_weights)
    n_err = sum(counts)
    ex = set(spec.exclude_kinds)
    kinds_by_layer = {L: [k for k in error_kinds(L) if k not in ex] for L in sc.LAYERS}
    if n_layer is None:
        ratio = [r if kinds_by_layer[lyr] else 0.0 for lyr, r in zip(sc.LAYERS, spec.layer_ratio, strict=True)]
        n_layer = dict(zip(sc.LAYERS, quota(n_err, ratio, rng), strict=True))
    else:
        n_layer = {int(k): int(v) for k, v in n_layer.items()}
        if set(n_layer) != set(sc.LAYERS) or any(v < 0 for v in n_layer.values()) or sum(n_layer.values()) != n_err:
            raise Stop(4, f"層ごとの数 {n_layer} が層 1〜3 の 0 以上でないか、和が間違いの数 {n_err} と違う")
        empty = [lyr for lyr in sc.LAYERS if n_layer[lyr] and not kinds_by_layer[lyr]]
        if empty:
            raise Stop(3, f"{set_name}: 層 {empty} に数があるのに入れてよい種類が無い（{stream}）")
    rep.update(counts=dict(sorted(Counter(counts).items())), n_errors=n_err, n_layer=n_layer)
    static = _static(ctxs)
    cap = {k: sum(1 for (ci, mn, lv), cells in static.items() if cells and mn in {m.name for m in by_kind()[k]})
           for k in by_kind()}

    units: list[tuple[str, str, tuple[str, ...]]] = []
    for lyr in sc.LAYERS:
        ks = kinds_by_layer[lyr]
        if not n_layer[lyr]:
            continue
        groups = [(n_layer[lyr], ks, ALL_LEVELS)]
        if lyr == 3:
            k4 = [k for k in ks if "L4" in kind_levels(k)]
            k3 = [k for k in ks if set(kind_levels(k)) - {"L4"}]
            n4 = round(n_layer[lyr] * spec.l4_share) if k4 else 0
            rep["n_l4_planned"] = n4
            groups = [(n4, k4, ("L4",)), (n_layer[lyr] - n4, k3, L3_GROUP)]
        for n, kk, allow in groups:
            w = [catalog_weight(catalog.get(k, {})) if lyr == 1 else 1.0 for k in kk]
            for k, q in zip(kk, quota(n, w, rng, spec.min_per_kind), strict=True):
                lvls = [x for x in kind_levels(k) if x in allow]
                order = rng.sample(lvls, len(lvls))
                units += [(k, order[t % len(order)], allow) for t in range(q)]
    units.sort(key=lambda u: (cap.get(u[0], 0), u[0]))
    init = [(set(c.used), set(c.locked), c.decoys) for c in ctxs]
    dead_ends: list[dict] = []
    for redraw in range(spec.max_redraws + 1):
        if redraw:
            for c, (u, lk, d) in zip(ctxs, init, strict=True):
                c.used, c.locked, c.decoys = set(u), set(lk), d
            r = random.Random(redraw_seed(seed, set_name, redraw, stream))
            cnt = list(counts)
            if not fixed_counts:
                r.shuffle(cnt)
        else:
            r, cnt = rng, list(counts)
        try:
            placed, decoys, codes, part = _allocate(ctxs, set_name, spec, static, cap, kinds_by_layer, units, cnt,
                                                    n_layer, r, do_measure)
        except DeadEnd as x:
            dead_ends.append({"redraw": redraw, "why": x.msg})
            continue
        rep.update(part, redraws=redraw, redraw_limit=spec.max_redraws, dead_ends=dead_ends, redraw_rule=REDRAW_RULE)
        return _emit(ctxs, set_name, placed, decoys, codes, catalog, hidden, rep)
    where = f"・区分 {stream}（区分は引き直さない）" if stream is not None else ""
    raise DeadEnd(f"{dead_ends[-1]['why']}（副の種で {spec.max_redraws} 回引き直しても置けない{where}）")

PARTITION_RULE = ("区分ごとに 1 塊の数を主の種で決め（0 個の塊 2 割・重みは同じ）、層の数は組の全体で 5：2.5：2.5 を最大剰余で"
                  "決めてから区分に分ける: 層2 は全部を見せない区分へ、見せない区分の残りを層1：層3 ＝ 2：1 で最大剰余、"
                  "見せた区分は全体からの引き算。見せない区分は見せない種類だけ、見せた区分は見せない種類を除いて配る。"
                  "引き直しは区分ごとに別の流れで、区分は動かさない")

def partition_layers(n_layer: dict[int, int], n_unseen: int, rng: random.Random,
                     ratio: tuple[float, float, float] = LAYER_RATIO) -> tuple[dict[int, int], dict[int, int]]:
    ""
    n1, n2, n3 = (n_layer[L] for L in sc.LAYERS)
    rest = n_unseen - n2
    if rest < 0:
        raise Stop(3, f"見せない区分の間違い {n_unseen} が層2 の数 {n2} に足りない（区分の割合か塊の数を見直す）")
    u1, u3 = quota(rest, [ratio[0], ratio[2]], rng)
    if u1 > n1 or u3 > n3:
        raise Stop(3, f"見せない区分の層1・層3（{u1}・{u3}）が組の全体（{n1}・{n3}）を超える（区分の割合を見直す）")
    return {1: u1, 2: n2, 3: u3}, {1: n1 - u1, 2: 0, 3: n3 - u3}

def _merge_counter(reps: list[dict], key: str) -> dict:
    out: Counter = Counter()
    for r in reps:
        out.update({str(k): v for k, v in (r.get(key) or {}).items()})
    return dict(sorted(out.items()))

def inject_partitions(ctxs: list[Ctx], parts: list[str], set_name: str, seed: int, catalog: dict[str, dict],
                      hidden: list[str], spec: Spec | None = None, do_measure: bool = True
                      ) -> tuple[list[dict], list[dict], dict]:
    ""
    spec = spec or Spec()
    if spec.counts is not None:
        raise Stop(4, "区分つきの組では塊ごとの数を外から決めない（spec.counts は見本だけ）")
    if len(parts) != len(ctxs) or set(parts) - set(sc.PARTITIONS):
        raise Stop(4, f"区分の並びが塊と合わないか選択肢の外: {sorted(set(parts))}")
    hid = set(hidden)
    ex = set(spec.exclude_kinds)
    all_err = {k for L in sc.LAYERS for k in error_kinds(L)}
    idx = {p: [i for i, x in enumerate(parts) if x == p] for p in sc.PARTITIONS}
    counts = {p: plan_counts(len(idx[p]), random.Random(sc.derive_seed(seed, "set", set_name, p, "counts")),
                             spec.clean_ratio, spec.count_weights) for p in sc.PARTITIONS}
    n_err = {p: sum(counts[p]) for p in sc.PARTITIONS}
    kinds_any = {L: [k for k in error_kinds(L) if k not in ex] for L in sc.LAYERS}
    ratio = [r if kinds_any[lyr] else 0.0 for lyr, r in zip(sc.LAYERS, spec.layer_ratio, strict=True)]
    lrng = random.Random(sc.derive_seed(seed, "set", set_name, "layers"))
    total = dict(zip(sc.LAYERS, quota(sum(n_err.values()), ratio, lrng), strict=True))
    nl = dict(zip(sc.PARTITIONS, partition_layers(total, n_err["unseen"], lrng, spec.layer_ratio), strict=True))
    excl = {"unseen": tuple(sorted(ex | (all_err - hid))), "seen": tuple(sorted(ex | hid))}
    by_cid: dict[str, dict] = {}
    ans_by: dict[str, list[dict]] = defaultdict(list)
    reps: dict[str, dict] = {}
    for p in sc.PARTITIONS:
        if not idx[p]:
            if any(nl[p].values()):
                raise Stop(3, f"{set_name}: 区分 {p} に塊が無いのに層の数がある（{nl[p]}）")
            continue
        sub = [ctxs[i] for i in idx[p]]
        for c in sub:
            set_partition(c.chunk, p)
        sp = Spec(**{**spec.__dict__, "exclude_kinds": excl[p]})
        ch, an, rp = inject_set(sub, set_name, seed, catalog, hidden, sp, do_measure, stream=p, counts=counts[p],
                                n_layer=nl[p])
        bad = [a["error_id"] for a in an if a["is_error"] and a["unseen"] != (p == "unseen")]
        if bad:
            raise Stop(2, f"{set_name}: 区分 {p} に違う側の種類が入った: {bad[:3]}")
        reps[p] = rp
        for c in ch:
            by_cid[c["chunk_id"]] = c
        for a in an:
            ans_by[a["chunk_id"]].append(a)
    chunks = [by_cid[c.chunk.chunk_id] for c in ctxs]
    answers = [a for c in chunks for a in ans_by[c["chunk_id"]]]
    rl = list(reps.values())
    rep: dict = {"set": set_name, "chunks": len(ctxs),
                 "counts": dict(sorted(Counter(c["n_errors"] for c in chunks).items())),
                 "n_errors": sum(n_err.values()), "n_layer": total,
                 "partition": {p: len(idx[p]) for p in sc.PARTITIONS}, "partition_rule": PARTITION_RULE,
                 "partition_layers": {p: nl[p] for p in sc.PARTITIONS},
                 "redraws": sum(r["redraws"] for r in rl), "redraw_limit": spec.max_redraws,
                 "dead_ends": [dict(d, partition=p) for p, r in reps.items() for d in r["dead_ends"]],
                 "redraw_rule": REDRAW_RULE + "（区分ごとに別の流れ・区分は引き直さない）",
                 "shifts": [dict(s, partition=p) for p, r in reps.items() for s in r.get("shifts", [])],
                 "n_decoys": sum(r["n_decoys"] for r in rl), "unseen_errors": sum(r["unseen_errors"] for r in rl),
                 "partitions": reps}
    for k in ("by_layer", "by_kind", "by_level", "by_form", "layer_x_flag", "level_shifts", "group_shifts",
              "layer_rejects"):
        rep[k] = _merge_counter(rl, k)
    if any("n_l4_planned" in r for r in rl):
        rep["n_l4_planned"] = sum(r.get("n_l4_planned", 0) for r in rl)
    sc.validate_set(chunks, answers)
    return chunks, answers, rep

def _allocate(ctxs, set_name, spec, static, cap, kinds_by_layer, units, counts, n_layer, rng, do_measure):
    ""
    rep: dict = {"shifts": [], "level_shifts": Counter(), "group_shifts": Counter(), "layer_rejects": Counter()}
    ex = set(spec.exclude_kinds)
    remaining = list(counts)
    placed: list[Placed] = []
    banned: set = set()

    def place(kind: str, target: str, allow: tuple[str, ...], layer: int) -> Placed | None:
        p = _place(kind, target, allow, layer)
        if p is None and layer == 3:
            p = _place(kind, target, ALL_LEVELS, layer)
            if p is not None:
                rep["group_shifts"][f"{kind}:{target}->{p.level}"] += 1
        return p

    def _place(kind: str, target: str, allow: tuple[str, ...], layer: int) -> Placed | None:
        ""
        for k2 in [kind] + _shift_order(kind, layer, allow):
            lvls = [x for x in kind_levels(k2) if x in allow]
            tries = ([target] if target in lvls else []) + [x for x in lvls if x != target]
            for lv in tries:
                ms = [m for m in by_kind()[k2] if lv in m.levels]
                cands = [ci for ci in range(len(ctxs)) if remaining[ci] > 0 and any(
                    static[(ci, m.name, lv)] for m in ms)]
                while cands:
                    ci = rng.choices(cands, weights=[remaining[x] for x in cands])[0]
                    for m in rng.sample(ms, len(ms)):
                        p = _try_place(ctxs, static, ci, m, lv, rng, banned)
                        if p:
                            if k2 != kind:
                                rep["shifts"].append({"from": kind, "to": k2, "level": lv})
                            elif lv != target:
                                rep["level_shifts"][f"{kind}:{target}->{lv}"] += 1
                            remaining[ci] -= 1
                            return p
                    cands.remove(ci)
        return None

    def _shift_order(kind: str, layer: int, allow: tuple[str, ...]) -> list[str]:
        ks = [k for k in kinds_by_layer[layer] if k != kind and set(kind_levels(k)) & set(allow)]
        return sorted(ks, key=lambda k: (-cap.get(k, 0), k))

    kl = kind_layer()
    for kind, target, allow in units:
        p = place(kind, target, allow, kl[kind])
        if p is None:
            raise DeadEnd(f"{set_name}: 入れる所が足りない（種類 {kind}・段 {target}・層 {kl[kind]}。同じ層のほかの種類も無い）")
        placed.append(p)

    n_dec = spec.n_decoys if spec.n_decoys is not None else round(n_layer.get(3, 0) * spec.decoy_ratio)
    dks = [k for k in decoy_kinds() if k not in ex]
    decoys: list[Placed] = []
    for k, q in zip(dks, quota(n_dec, [1.0] * len(dks), rng), strict=True):
        for _ in range(q):
            ok = None
            for k2 in [k] + [x for x in dks if x != k]:
                ms = by_kind()[k2]
                cands = [ci for ci in range(len(ctxs)) if any(static[(ci, m.name, "decoy")] for m in ms)]
                cands.sort(key=lambda ci: (ctxs[ci].decoys, rng.random()))
                for ci in cands:
                    for m in ms:
                        ok = _try_place(ctxs, static, ci, m, "decoy", rng, banned)
                        if ok:
                            break
                    if ok:
                        break
                if ok:
                    if k2 != k:
                        rep["shifts"].append({"from": k, "to": k2, "level": "decoy"})
                    break
            if ok is None:
                if not spec.strict_decoys:
                    rep["decoys_not_placed"] = rep.get("decoys_not_placed", 0) + 1
                    continue
                raise DeadEnd(f"{set_name}: おとりを置く所が足りない（{k}）")
            ctxs[ok.ci].decoys += 1
            decoys.append(ok)

    codes: dict = {}
    for rnd in range(spec.max_rounds + 1):
        if not do_measure:
            break
        bad = []
        for ci in sorted({p.ci for p in placed + decoys}):
            cells = {(p.i, p.j): p.made.value for p in placed + decoys if p.ci == ci}
            got = measure(ctxs[ci], cells)
            for p in placed + decoys:
                if p.ci == ci:
                    codes[(ci, p.i, p.j)] = got[(p.i, p.j)]
        for p in placed:
            f = flagged(codes[(p.ci, p.i, p.j)])
            if (p.maker.layer == 1 and not f) or (p.maker.layer == 2 and f):
                bad.append(p)
        if not bad:
            break
        if rnd == spec.max_rounds:
            raise Stop(2, f"{set_name}: 層の印が道具と合わない置き方が直らない（作る関数か目録の誤り）: "
                          + ", ".join(sorted({p.maker.name for p in bad})))
        for p in bad:
            rep["layer_rejects"][p.maker.name] += 1
            banned.add((p.ci, (p.i, p.j), p.maker.name))
            _unplace(ctxs, p)
            remaining[p.ci] += 1
            placed.remove(p)
            q = place(p.maker.kind, p.level, group_of(p.maker.layer, p.level), p.maker.layer)
            if q is None:
                raise DeadEnd(f"{set_name}: 外した置き方の入れ直し先が無い（{p.maker.kind}）")
            placed.append(q)
    return placed, decoys, codes, rep

def _emit(ctxs, set_name, placed, decoys, codes, catalog, hidden, rep):
    chunks, answers = [], []
    hid = set(hidden)
    for ci, c in enumerate(ctxs):
        ps = sorted([p for p in placed + decoys if p.ci == ci], key=lambda p: (p.i, p.j))
        rows = [list(r) for r in c.base]
        for p in ps:
            rows[p.i][p.j] = p.made.value
        ch = copy.deepcopy(c.chunk)
        ch.rows = rows
        ch.n_errors = sum(1 for p in ps if not p.maker.decoy)
        ch.n_decoys = len(ps) - ch.n_errors
        chunks.append(ch.to_dict())
        for n, p in enumerate(ps):
            orig = c.base[p.i][p.j]
            m = p.maker
            allowed = [orig] if m.decoy else p.made.allowed
            tf = codes.get((ci, p.i, p.j))
            answers.append(sc.Answer(set_name, ch.chunk_id, sc.error_id(ch.chunk_id, n), ch.row_nos[p.i],
                                    ch.columns[p.j], orig, p.made.value, m.type_id, m.in_catalog, m.kind, m.layer,
                                    p.level, p.made.category, p.made.form, allowed, rule_ids(catalog.get(m.type_id)),
                                    not m.decoy, m.kind in hid, None if tf is None else flagged(tf), tf or [],
                                    m.name, ch.seed, [[ch.row_nos[i], ch.columns[j]] for i, j in p.made.depends]
                                    ).to_dict())
    sc.validate_set(chunks, answers)
    errs = [a for a in answers if a["is_error"]]
    rep["by_layer"] = dict(sorted(Counter(a["layer"] for a in errs).items()))
    rep["by_kind"] = dict(sorted(Counter(a["kind"] for a in answers).items()))
    rep["by_level"] = dict(sorted(Counter(a["level"] for a in answers).items()))
    rep["by_form"] = dict(sorted(Counter(a["form"] for a in answers).items()))
    rep["n_decoys"] = len(answers) - len(errs)
    rep["unseen_errors"] = sum(a["unseen"] for a in errs)
    rep["layer_x_flag"] = dict(sorted(Counter(f"{a['layer']}:{a['tool_flag']}" for a in answers).items()))
    rep["level_shifts"] = dict(sorted(rep["level_shifts"].items()))
    rep["group_shifts"] = dict(sorted(rep["group_shifts"].items()))
    rep["layer_rejects"] = dict(sorted(rep["layer_rejects"].items()))
    return chunks, answers, rep

SET_OF_SPLIT = {"valid": "D", "learn": "L"}

def example(a) -> int:
    root = Path(a.ground_truth)
    cat, cmd5 = load_catalog(a.catalog)
    bases = sc.read_manifest(root)
    hidden = hidden_kinds(a.seed)
    out = Path(a.out)
    allc, alla, reps = [], [], []
    for b in bases:
        st = SET_OF_SPLIT.get(b.side) or ("Tp" if b.in_eval_assets else "S")
        t = sc.read_base_table(root, b)
        c, ni = base_chunk(b, t, sc.read_cell_marks(root, b), st, 0, 0, sc.derive_seed(a.seed, "eval", st, b.sha256, 0),
                           cmd5, selection="example")
        if st == "Tp":
            c.block = 0
        spec = Spec(counts=[a.errors], n_decoys=1, min_per_kind=0, strict_decoys=False)
        ch, an, rep = inject_set([make_ctx(c, ni)], st, a.seed, cat, hidden, spec)
        allc += ch
        alla += an
        reps.append(rep)
    sc.write_jsonl(out / "chunks.jsonl", allc)
    sc.write_jsonl(out / "answers.jsonl", alla)
    with open(out / "report.json", "w", encoding="utf-8") as f:
        json.dump({"seed": a.seed, "hidden_kinds": hidden, "generator_md5": GENERATOR_MD5, "catalog_md5": cmd5,
                   "sets": reps}, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print(f"塊 {len(allc)}・答えの記録 {len(alla)}（間違い {sum(x['is_error'] for x in alla)}）→ {out}")
    return 0

def kinds(a) -> int:
    cat, _ = load_catalog(a.catalog)
    print("種類\t層\t段\t作る関数\t目録\t重み")
    for k, ms in sorted(by_kind().items(), key=lambda kv: (kv[1][0].layer, kv[1][0].decoy, kv[0])):
        w = catalog_weight(cat[k]) if k in cat else ""
        print(f"{k}\t{ms[0].layer}{'（おとり）' if ms[0].decoy else ''}\t{','.join(kind_levels(k))}\t"
              f"{','.join(m.name for m in ms)}\t{'○' if all(m.in_catalog for m in ms) else '目録の外'}\t"
              f"{w if w == '' else round(w, 1)}")
    return 0

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("kinds")
    k.add_argument("--catalog", default=str(CATALOG))
    e = sub.add_parser("example")
    e.add_argument("--ground-truth", required=True)
    e.add_argument("--out", required=True)
    e.add_argument("--catalog", default=str(CATALOG))
    e.add_argument("--seed", type=int, default=SEED)
    e.add_argument("--errors", type=int, default=5)
    a = ap.parse_args(argv)
    try:
        return {"kinds": kinds, "example": example}[a.cmd](a)
    except Stop as x:
        print(f"止めた（rc {x.rc}）: {x.msg}", file=sys.stderr)
        return x.rc

if __name__ == "__main__":
    sys.exit(main())
