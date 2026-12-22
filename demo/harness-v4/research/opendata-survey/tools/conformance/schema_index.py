"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import csv
import os
import re
import unicodedata
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
SURVEY = os.path.abspath(os.path.join(HERE, "..", ".."))
SCHEMAS = os.path.join(SURVEY, "guidelines", "schemas")
CATALOG = os.path.join(SURVEY, "catalog")

REQ_WEIGHT = {"required": 4.0, "required+conditional": 4.0, "conditional": 2.0,
              "recommended": 2.0, "optional": 1.0}
LEVEL_CREDIT = {"exact": 1.0, "sample_variant": 1.0, "conflict_variant": 1.0,
                "normalized": 0.75, "typo": 0.75, "legacy": 0.5, "english": 0.5, "synonym": 0.25}

LEGACY_RENAMES = {
    "都道府県コード又は市区町村コード": "全国地方公共団体コード",
    "NO": "ID",
    "No": "ID",
    "都道府県名": "地方公共団体名",
    "市区町村名": "地方公共団体名",
    "住所": "所在地_連結表記",
    "施設所在地": "所在地_連結表記",
    "方書": "建物名等(方書)",
    "営業所電話番号": "電話番号",
    "多機能トイレ数": "バリアフリートイレ数",
}

SYNONYMS = {
    "名称": ["施設名", "施設名称", "名前", "name", "設置施設名称", "設置場所名", "施設・場所名", "避難所名", "避難場所名",
             "設置施設名", "設置施設", "施設の名称", "学校名", "園名", "事業所名", "医療機関名", "名称(施設名)"],
    "名称_カナ": ["名称カナ", "名称(カナ)", "フリガナ", "ふりがな", "よみがな", "カナ", "施設名カナ",
                 "施設名(カナ)", "施設名_カナ", "名称_ふりがな", "名称(ふりがな)", "施設名かな"],
    "名称_英字": ["名称英字", "名称(英字)", "英語名", "名称_英語", "施設名(英字)", "英字"],
    "所在地_連結表記": ["所在地", "住所", "施設住所", "設置場所住所", "address", "所在地住所等", "住所(所在地)", "所在地住所", "設置住所"],
    "緯度": ["緯度(世界測地系)", "緯度(10進)", "lat", "latitude", "y", "世界_10進_y", "緯度_10進"],
    "経度": ["経度(世界測地系)", "経度(10進)", "lon", "lng", "longitude", "x", "世界_10進_x", "経度_10進"],
    "電話番号": ["電話", "tel", "電話番号(代表)", "連絡先電話番号", "連絡先", "問い合わせ先電話番号", "代表電話", "施設電話",
             "telephonenumber", "電話番号(代表)"],
    "FAX番号": ["fax", "ファックス", "ファクス番号", "fax番号"],
    "郵便番号": ["〒", "郵便", "zip", "postalcode"],
    "URL": ["ホームページ", "hp", "url(ホームページ)", "ホームページurl", "webサイト", "関連url"],
    "ID": ["番号", "no.", "通し番号", "整理番号", "識別番号", "施設id", "施設番号", "項番", "fixedid"],
    "全国地方公共団体コード": ["市区町村コード", "団体コード", "自治体コード", "地方公共団体コード", "市町村コード"],
    "地方公共団体名": ["自治体名", "市町村名", "団体名称"],
    "設置位置": ["設置場所", "設置箇所", "設置場所詳細", "設置位置(詳細)", "aed配置場所", "施設内設置位置",
             "aed設置場所", "設置場所(施設内)", "installationposition"],
    "備考": ["備考欄", "その他", "特記事項"],
    "利用可能曜日": ["利用可能日", "利用曜日"],
    "開始時間": ["利用開始時間", "開館時間", "開始時刻", "starttime"],
    "終了時間": ["利用終了時間", "閉館時間", "終了時刻", "endtime"],
    "小児対応設備の有無": ["小児対応", "小児用パッド", "equipmentforchildren"],
}

CONFLICT_HEADER_VARIANTS = [
    ("災害種別_崖崩れ、土石流及び地滑り", "災害種別_崖崩れ,土石流及び地滑り", 11),
]

_HYPHENS = "‐‑‒–—―−－﹣"
_SEPS = "、,，・･"

def norm_exact(s: str) -> str:
    return str(s or "").replace("﻿", "").replace("​", "").strip().strip('"').strip()

_ANNOT = re.compile(r"[(（]\s*(必須|任意|推奨|条件付き必須|条件付|◎|○|〇)\s*[)）]|※.*$")

def norm_looser(s: str) -> str:
    ""
    return norm_loose(_ANNOT.sub("", norm_exact(s))).replace("_", "")

def edit1(a: str, b: str) -> bool:
    ""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [(x, y) for x, y in zip(a, b) if x != y]
        return len(diff) == 1 and not (diff[0][0].isdigit() or diff[0][1].isdigit())
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:] and not b[i].isdigit()

def norm_loose(s: str) -> str:
    t = unicodedata.normalize("NFKC", norm_exact(s))
    t = re.sub(r"\s+", "", t)
    for ch in _HYPHENS:
        t = t.replace(ch, "-")
    for ch in _SEPS:
        t = t.replace(ch, "・")
    t = t.replace("[", "(").replace("]", ")").replace("【", "(").replace("】", ")")
    t = t.replace("〈", "(").replace("〉", ")").replace("<", "(").replace(">", ")")
    return t.lower()

@dataclass
class Item:
    dataset_id: str
    item_no: str
    name: str
    name_en: str
    requirement: str
    value_type: str
    pattern: str
    pattern_basis: str
    example: str
    example_vs_format: str
    vocabulary_ref: str
    rule_refs: list[str]
    sample_header: str
    rule_id: str
    book: str
    format_raw: str = ""
    description: str = ""

@dataclass
class Table:
    dataset_id: str
    dataset_name: str
    book: str
    version: str
    date: str
    path: str
    items: list[Item] = field(default_factory=list)
    family: str = ""
    slug: str = ""

    @property
    def is_legacy(self) -> bool:
        return self.book == "LEGACY"

def _slug(dataset_id: str) -> str:
    return re.sub(r"^(D-)?[0-9A-Z]+(?:-[0-9]+)?_", "", dataset_id)

class SchemaIndex:
    def __init__(self, schemas_dir: str = SCHEMAS, catalog_dir: str = CATALOG):
        self.tables: dict[str, Table] = {}
        meta = list(csv.DictReader(open(os.path.join(schemas_dir, "_datasets.csv"), encoding="utf-8")))
        for m in meta:
            key = ("legacy:" if m["book"] == "LEGACY" else "") + m["dataset_id"]
            t = Table(m["dataset_id"], m["dataset_name"], m["book"], m["book_version"], m["book_date"],
                      os.path.join(schemas_dir, m["path"]))
            for r in csv.DictReader(open(t.path, encoding="utf-8")):
                t.items.append(Item(
                    r["dataset_id"], r["item_no"], r["item_name"], r.get("item_name_en", ""),
                    r["requirement"] or "optional", r["value_type"], r["pattern"], r["pattern_basis"],
                    r["example"], r["example_vs_format"], r["vocabulary_ref"],
                    [x for x in (r["rule_refs"] or "").split(";") if x], r.get("sample_header", ""),
                    r["rule_id"], r["book"], r.get("format_raw", ""), r.get("description", "")))
            t.slug = _slug(m["dataset_id"])
            self.tables[key] = t

        flat = {t.dataset_name: k for k, t in self.tables.items() if t.book in ("A", "B", "C")}
        for k, t in self.tables.items():
            if t.book in ("A", "B", "C"):
                t.family = t.dataset_id
            elif t.dataset_id.startswith("D-GIF"):
                t.family = ""
            else:
                fk = flat.get(t.dataset_name)
                t.family = self.tables[fk].dataset_id if fk else ""
        self.current = {t.family: t for t in self.tables.values() if t.book in ("A", "B", "C")}
        self.legacy = {t.family: t for t in self.tables.values() if t.is_legacy and t.family}

        self.vocab: dict[str, set[str]] = {}
        for fn in ("_vocabularies.csv", "_vocabularies_b.csv"):
            p = os.path.join(schemas_dir, fn)
            if not os.path.exists(p):
                continue
            for r in csv.DictReader(open(p, encoding="utf-8")):
                if "value" in r:
                    vals = [r["value"]]
                else:
                    vals = [r.get("code", ""), r.get("name", "")]
                for v in vals:
                    if norm_exact(v):
                        self.vocab.setdefault(r["vocab_key"], set()).add(norm_exact(v))

        self.known_headers: set[str] = set()
        for t in self.tables.values():
            for it in t.items:
                self.known_headers.add(norm_loose(it.name))
                self.known_headers.add(norm_looser(it.name))
                if it.sample_header:
                    self.known_headers.add(norm_loose(it.sample_header))
        for k, vs in SYNONYMS.items():
            for v in vs:
                self.known_headers.add(norm_loose(v))
        for k in LEGACY_RENAMES:
            self.known_headers.add(norm_loose(k))
        self.syn_lookup = {norm_loose(v): k for k, vs in SYNONYMS.items() for v in vs}
        self.legacy_lookup = {norm_loose(k): v for k, v in LEGACY_RENAMES.items()}

        self.lg: dict[str, dict] = {}
        p = os.path.join(catalog_dir, "municipalities.csv")
        for r in csv.DictReader(open(p, encoding="utf-8")):
            self.lg[r["code"]] = {"name": r["name"], "pref_code": r["pref_code"], "pref_name": r["pref_name"],
                                  "kind": r["kind"]}
        self.special: dict[str, dict] = {}
        p = os.path.join(catalog_dir, "special_bodies.csv")
        if os.path.exists(p):
            for r in csv.DictReader(open(p, encoding="utf-8")):
                self.special[r["code"]] = {"name": r["name"], "pref_code": r["pref_code"]}
        p = os.path.join(catalog_dir, "wards.csv")
        self.wards: dict[str, dict] = {}
        if os.path.exists(p):
            for r in csv.DictReader(open(p, encoding="utf-8")):
                c = r.get("code") or ""
                if c:
                    self.wards[c] = r
        self.pref_names = {v["pref_code"]: v["pref_name"] for v in self.lg.values()}

    def lg_info(self, code: str | None) -> dict:
        if not code:
            return {}
        if code in self.lg:
            return dict(self.lg[code], code=code, source="municipalities")
        if code in self.special:
            d = self.special[code]
            return {"name": d["name"], "pref_code": d["pref_code"], "pref_name": self.pref_names.get(d["pref_code"], ""),
                    "kind": "一部事務組合等", "code": code, "source": "special_bodies"}
        if code in self.wards:
            d = self.wards[code]
            pc = code[:2]
            return {"name": d.get("name", ""), "pref_code": pc, "pref_name": self.pref_names.get(pc, ""),
                    "kind": "区", "code": code, "source": "wards"}
        return {}

    def lg_by_name(self, name: str, pref_name: str | None = None) -> str | None:
        hits = [c for c, v in self.lg.items() if v["name"] == name and (not pref_name or v["pref_name"] == pref_name)]
        return hits[0] if len(hits) == 1 else None

    def is_known_lg_code(self, code: str) -> bool:
        return code in self.lg or code in self.special or code in self.wards

    def is_known_header(self, h: str) -> bool:
        return norm_loose(h) in self.known_headers or norm_looser(h) in self.known_headers

    def _lookups(self, table: Table) -> dict:
        key = id(table)
        if not hasattr(self, "_lk"):
            self._lk = {}
            self._hcache = {}
        if key in self._lk:
            return self._lk[key]
        by_exact = {norm_exact(it.name): it for it in table.items}
        by_sample = {norm_exact(it.sample_header): it for it in table.items
                     if it.sample_header and norm_exact(it.sample_header) != norm_exact(it.name)}
        by_loose: dict[str, Item] = {}
        by_looser: dict[str, Item] = {}
        for it in table.items:
            by_loose.setdefault(norm_loose(it.name), it)
            by_looser.setdefault(norm_looser(it.name), it)
            if it.sample_header:
                by_loose.setdefault(norm_loose(it.sample_header), it)
                by_looser.setdefault(norm_looser(it.sample_header), it)
        by_name = {it.name: it for it in table.items}
        by_en = {norm_loose(it.name_en): it for it in table.items
                 if it.name_en and norm_loose(it.name_en) not in ("項目名",)}
        conflict = {norm_loose(alt): (by_name.get(nm), no) for nm, alt, no in CONFLICT_HEADER_VARIANTS
                    if nm in by_name}
        d = {"exact": by_exact, "sample": by_sample, "loose": by_loose, "looser": by_looser, "name": by_name,
             "en": by_en, "conflict": conflict, "loose_items": [(it, norm_loose(it.name)) for it in table.items]}
        self._lk[key] = d
        return d

    def match_columns(self, header: list[str], table: Table, use_legacy_names: bool = True,
                      allow_typo: bool = True) -> dict:
        ""
        lk = self._lookups(table)
        by_exact, by_sample, by_loose, by_name = lk["exact"], lk["sample"], lk["loose"], lk["name"]
        by_looser, by_en, conflict_var = lk["looser"], lk["en"], lk["conflict"]
        hcache = self._hcache
        taken: dict[str, int] = {}
        taken_level: dict[str, str] = {}
        cols = []
        for ci, h in enumerate(header):
            if h not in hcache:
                hcache[h] = (norm_exact(h), norm_loose(h), norm_looser(h))
            e, lo, lr = hcache[h]
            it, lvl, note = None, None, None
            if not e:
                cols.append({"col": ci, "item": None, "level": "empty_header"})
                continue
            if e in by_exact:
                it, lvl = by_exact[e], "exact"
            elif e in by_sample:
                it, lvl, note = by_sample[e], "sample_variant", "conflict#12"
            elif lo in conflict_var and conflict_var[lo][0] is not None and e != conflict_var[lo][0].name:
                it, lvl, note = conflict_var[lo][0], "conflict_variant", f"conflict#{conflict_var[lo][1]}"
            elif lo in by_loose:
                it, lvl = by_loose[lo], "normalized"
            elif lr in by_looser:
                it, lvl, note = by_looser[lr], "normalized", "注記・下線の違い"
            elif use_legacy_names and lo in self.legacy_lookup and self.legacy_lookup[lo] in by_name:
                it, lvl = by_name[self.legacy_lookup[lo]], "legacy"
            elif lo in by_en:
                it, lvl = by_en[lo], "english"
            elif lo in self.syn_lookup and self.syn_lookup[lo] in by_name:
                it, lvl = by_name[self.syn_lookup[lo]], "synonym"
            if it is None and allow_typo and len(lo) >= 5:

                cands = [x for x, xl in lk["loose_items"] if x.name not in taken and len(xl) >= 5 and edit1(lo, xl)]
                if len(cands) == 1:
                    it, lvl, note = cands[0], "typo", "1文字違い"
            if it is not None and it.name in taken:
                if lvl == "legacy" and taken_level.get(it.name) == "legacy":

                    cols.append({"col": ci, "item": it.name, "level": "legacy", "note": "legacy-split"})
                    continue
                cols.append({"col": ci, "item": it.name, "level": "duplicate_of", "dup_col": taken[it.name]})
                continue
            if it is not None:
                taken[it.name] = ci
                taken_level[it.name] = lvl
                cols.append({"col": ci, "item": it.name, "level": lvl, "note": note})
            else:
                cols.append({"col": ci, "item": None, "level": "unmatched"})
        missing = [it for it in table.items if it.name not in taken]
        return {"columns": cols, "taken": taken, "missing": missing}

    def score(self, header: list[str], table: Table, strong_only: bool = True, use_legacy_names: bool = False) -> dict:
        m = self.match_columns(header, table, use_legacy_names=use_legacy_names, allow_typo=False)
        strong = {"exact", "sample_variant", "conflict_variant", "normalized", "typo", "english"}
        n_f = sum(1 for h in header if norm_exact(h))
        n_t = len(table.items)
        k = sum(1 for c in m["columns"] if c["level"] in strong) if strong_only else \
            sum(1 for c in m["columns"] if c["level"] in LEVEL_CREDIT)
        dice = 2 * k / (n_f + n_t) if (n_f + n_t) else 0.0
        return {"dice": dice, "k": k, "n_file_cols": n_f, "n_items": n_t, "match": m}

    def col_score(self, header: list[str], table: Table) -> dict:
        ""
        m = self.match_columns(header, table, use_legacy_names=True)
        by_name = {it.name: it for it in table.items}
        num = den = 0.0
        credit_by_item = {}
        for c in m["columns"]:
            if c.get("item") and c["level"] in LEVEL_CREDIT:
                credit_by_item[c["item"]] = LEVEL_CREDIT[c["level"]]
        for it in table.items:
            w = REQ_WEIGHT.get(it.requirement, 1.0)
            den += w
            num += w * credit_by_item.get(it.name, 0.0)
        R = num / den if den else 0.0
        named = [c for c in m["columns"] if c["level"] != "empty_header"]
        P = (sum(LEVEL_CREDIT.get(c["level"], 0.0) for c in named) / len(named)) if named else 0.0
        F = 2 * P * R / (P + R) if (P + R) else 0.0
        return {"R": round(R, 4), "P": round(P, 4), "S_col": round(F, 4), "match": m, "by_name": by_name}

    def _idf(self) -> dict[str, float]:
        if getattr(self, "_idf_cache", None) is None:
            import math
            fam_names: dict[str, set[str]] = {}
            for t in self.tables.values():
                if not t.family:
                    continue
                fam_names.setdefault(t.family, set()).update(norm_loose(it.name) for it in t.items)
            n = len(fam_names)
            df: dict[str, int] = {}
            for names in fam_names.values():
                for nm in names:
                    df[nm] = df.get(nm, 0) + 1
            self._idf_cache = {nm: math.log(1 + n / d) for nm, d in df.items()}
        return self._idf_cache

    def type_score(self, header: list[str], table: Table) -> dict:
        ""
        idf = self._idf()
        m = self.match_columns(header, table, use_legacy_names=False, allow_typo=False)
        strong = {"exact", "sample_variant", "conflict_variant", "normalized", "typo", "english"}
        matched = {c["item"] for c in m["columns"] if c["level"] in strong}
        tot = sum(idf.get(norm_loose(it.name), 1.0) for it in table.items)
        got = sum(idf.get(norm_loose(it.name), 1.0) for it in table.items if it.name in matched)
        wR = got / tot if tot else 0.0
        n_f = sum(1 for h in header if norm_exact(h))
        P = len(matched) / n_f if n_f else 0.0
        F = 2 * wR * P / (wR + P) if (wR + P) else 0.0
        df = self._df()
        k_spec = sum(1 for it in table.items if it.name in matched and df.get(norm_loose(it.name), 99) <= 3)
        return {"F": F, "wR": wR, "P": P, "k": len(matched), "k_specific": k_spec}

    def _df(self) -> dict[str, int]:
        if getattr(self, "_df_cache", None) is None:
            fam_names: dict[str, set[str]] = {}
            for t in self.tables.values():
                if t.family:
                    fam_names.setdefault(t.family, set()).update(norm_loose(it.name) for it in t.items)
            df: dict[str, int] = {}
            for names in fam_names.values():
                for nm in names:
                    df[nm] = df.get(nm, 0) + 1
            self._df_cache = df
        return self._df_cache

    def candidate_tables(self) -> list[tuple[str, Table]]:
        return [(k, t) for k, t in self.tables.items() if t.family]

    def family_of_hint(self, hint: str | None) -> list[str]:
        ""
        if not hint:
            return []
        h = hint.strip()
        mm = re.match(r"^(?:MSODS-)?(\d{1,2})$", h)
        if mm:
            n = int(mm.group(1))
            return [f for f in self.current if re.match(rf"^{n:02d}(?:-\d)?_", f)]
        return [f for f, t in self.current.items() if t.slug == h]
