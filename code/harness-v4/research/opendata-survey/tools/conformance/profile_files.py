#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import re
import sys
import time
import traceback

from . import VERSION
from . import checks as C
from .readers import detect_header, read_grid, scan, split_body
from .schema_index import LEVEL_CREDIT, REQ_WEIGHT, SchemaIndex, norm_exact

HERE = os.path.dirname(os.path.abspath(__file__))
SURVEY = os.path.abspath(os.path.join(HERE, "..", ".."))
THESIS = os.path.abspath(os.path.join(SURVEY, ".."))
REPO = os.path.abspath(os.path.join(THESIS, "..", ".."))
FIXTURES = os.path.join(THESIS, "code", "impl", "tests", "fixtures", "opendata")
DOMAIN = os.path.join(THESIS, "investigations", "2026-09-13-domain-expansion")
CORPUS = os.path.join(SURVEY, "corpus")
PROFILES = os.path.join(SURVEY, "profiles")

FIXTURE_LG = {
    "adachi": "足立区", "akiruno": "あきる野市", "akishima": "昭島市", "bunkyo": "文京区", "chofu": "調布市",
    "chuo": "中央区", "hamura": "羽村市", "higashimurayama": "東村山市", "inagi": "稲城市", "itabashi": "板橋区",
    "kita": "北区", "koganei": "小金井市", "komae": "狛江市", "koto": "江東区", "machida": "町田市",
    "meguro": "目黒区", "minato": "港区", "mitaka": "三鷹市", "nakano": "中野区", "nerima": "練馬区",
    "nishitokyo": "西東京市", "ome": "青梅市", "ota": "大田区", "shinagawa": "品川区", "shinjuku": "新宿区",
    "suginami": "杉並区", "sumida": "墨田区", "taito": "台東区", "toshima": "豊島区",
}
FIXTURE_LG_PREF = {
    "chino_nagano": ("茅野市", "長野県"), "higashiosaka_osaka": ("東大阪市", "大阪府"),
    "hikone_shiga": ("彦根市", "滋賀県"), "hiroshima_hiroshima": ("広島市", "広島県"),
    "ikoma_nara": ("生駒市", "奈良県"), "kagoshima_kagoshima": ("鹿児島市", "鹿児島県"),
    "kakegawa_shizuoka": ("掛川市", "静岡県"), "kamisunagawa_hokkaido": ("上砂川町", "北海道"),
    "kitakyushu_fukuoka": ("北九州市", "福岡県"), "kyoto_pref": ("京都府", "京都府"),
    "matsuyama_ehime": ("松山市", "愛媛県"), "miyazaki_miyazaki": ("宮崎市", "宮崎県"),
    "moka_tochigi": ("真岡市", "栃木県"), "naha_okinawa": ("那覇市", "沖縄県"),
    "nisshin_aichi": ("日進市", "愛知県"), "oita_oita": ("大分市", "大分県"),
    "okayama_okayama": ("岡山市", "岡山県"), "oshu_iwate": ("奥州市", "岩手県"),
    "saga_saga": ("佐賀市", "佐賀県"), "sasebo_nagasaki": ("佐世保市", "長崎県"),
    "takamatsu_kagawa": ("高松市", "香川県"), "taketomi_okinawa": ("竹富町", "沖縄県"),
    "tome_miyagi": ("登米市", "宮城県"), "towada_aomori": ("十和田市", "青森県"),
    "toyooka_hyogo": ("豊岡市", "兵庫県"), "urayasu_chiba": ("浦安市", "千葉県"),
    "yakumo_hokkaido": ("八雲町", "北海道"), "yokkaichi_mie": ("四日市市", "三重県"),
    "zama_kanagawa": ("座間市", "神奈川県"),
}
DOMAIN_FOLDER_STD = {
    "01-public-facility": "01_public_facility", "02-cultural-property": "02_cultural_property",
    "03-tourism-facility": "11_tourism", "04-public-toilet": "13_public_toilet",
    "05-fire-water-source": "14_fire_hydrant", "06-medical-institution": "10_hospital",
    "07-childcare-facility": "05_preschool",
}
DOMAIN_LG_PREF = {"西原村": "熊本県", "北中城村": "沖縄県", "川棚町": "長崎県", "氷川町": "熊本県",
                  "小値賀町": "長崎県", "熊取町": "大阪府", "春日市": "福岡県", "目黒区": "東京都",
                  "松原市": "大阪府", "高槻市": "大阪府", "茅野市": "長野県"}
FILENAME_SLUG_HINTS = [
    (re.compile(r"(^|[_\-])aed([_\-.]|$)", re.I), "08_aed"),
    (re.compile(r"hinan|evacuation", re.I), "03_evacuation_space"),
]

STRONG = {"exact", "sample_variant", "conflict_variant", "normalized", "typo", "english"}

def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def enum_fixtures(index: SchemaIndex):
    for p in sorted(glob.glob(os.path.join(FIXTURES, "*"))):
        fn = os.path.basename(p)
        if fn == "README.md":
            continue
        stem = os.path.splitext(fn)[0]
        lg = None
        method = None
        for key, (name, pref) in FIXTURE_LG_PREF.items():
            if stem.startswith(key):
                lg = index.lg_by_name(name, pref)
                method = "fixture-slug(pref)"
                break
        if lg is None:
            slug = stem.split("_")[0]
            if slug in FIXTURE_LG:
                lg = index.lg_by_name(FIXTURE_LG[slug], "東京都")
                method = "fixture-slug(東京都)"
        hints = [fam for rx, fam in FILENAME_SLUG_HINTS if rx.search(stem)]
        yield {"source": "fixtures", "abspath": p, "path": os.path.relpath(p, REPO), "lg_code": lg,
               "lg_method": method, "hints": hints, "hint_source": "filename"}

def enum_domain(index: SchemaIndex):
    for folder, fam in DOMAIN_FOLDER_STD.items():
        for p in sorted(glob.glob(os.path.join(DOMAIN, "raw", folder, "*"))):
            fn = os.path.basename(p)
            org = fn.split("_", 1)[0]
            m = re.search(r"(?<!\d)(\d{6})(?!\d)", fn)
            lg = None
            method = None
            if m and index.is_known_lg_code(m.group(1)):
                lg, method = m.group(1), "filename-code"
            else:
                lg = index.lg_by_name(org, DOMAIN_LG_PREF.get(org))
                method = "filename-orgname"
            yield {"source": "domain-expansion", "abspath": p, "path": os.path.relpath(p, REPO), "lg_code": lg,
                   "lg_method": method, "hints": [fam], "hint_source": "folder"}

def catalog_meta(urls: list[str]) -> dict[str, dict]:
    ""
    import sqlite3
    db = os.path.join(SURVEY, "catalog", "resources.sqlite")
    out: dict[str, dict] = {}
    if not urls or not os.path.exists(db):
        return out
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)
        cur = con.cursor()
        u = list(dict.fromkeys(urls))
        for i in range(0, len(u), 400):
            chunk = u[i:i + 400]
            qs = ",".join("?" * len(chunk))
            for url, title, page, org, sm in cur.execute(
                    f"select r.url, d.title, d.page_url, coalesce(d.org_title, d.org_name), d.std_method from resources r "
                    f"left join datasets d on r.source_id=d.source_id and r.dataset_key=d.dataset_key "
                    f"where r.url in ({qs})", chunk):
                if url not in out:
                    out[url] = {"dataset_title": title, "dataset_page": page, "org_title": org, "std_method": sm}
        con.close()
    except sqlite3.Error as e:
        print(f"catalog_meta: {e}", file=sys.stderr)
    return out

TABULAR_FORMATS = {"CSV", "TSV", "XLS", "XLSX", "ODS", "JSON", "GEOJSON", "TXT", "ZIP"}

def corpus_tier(index: SchemaIndex, r: dict) -> int:
    if (r.get("format_norm") or "").upper() in TABULAR_FORMATS:
        return 1 if (r.get("std_id") and index.family_of_hint(r.get("std_id"))) else 2
    return 3

def in_part(r: dict, part) -> bool:
    ""
    if not part:
        return True
    k, n = part
    key = r.get("sha256") or hashlib.sha256(r["path"].encode()).hexdigest()
    return int(key[:8], 16) % n == k

def enum_corpus(index: SchemaIndex, *, order: str | None = None, tiers=None, part=None, skip=None,
                only_paths: set | None = None, abspath_root: str | None = None):
    ""
    seen: dict[str, dict] = {}
    for mf in sorted(glob.glob(os.path.join(CORPUS, "manifest", "*.jsonl"))):
        for line in open(mf, encoding="utf-8"):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("status") != 200 or not r.get("path"):
                continue
            p = os.path.join(SURVEY, r["path"])
            if p in seen and order is None:
                continue
            seen[p] = r
    rows = []
    for p, r in seen.items():
        if only_paths is not None and r["path"] not in only_paths:
            continue
        if abspath_root:
            p = os.path.join(abspath_root, r["path"])
        if not os.path.exists(p):
            continue
        r = dict(r, tier=corpus_tier(index, r))
        if (tiers and r["tier"] not in tiers) or not in_part(r, part) or (skip and skip(r)):
            continue
        rows.append(r)
    if order == "tier":
        rows.sort(key=lambda r: (r["tier"], r.get("sha256") or "", r["path"]))
    meta = catalog_meta([r.get("url") for r in rows if r.get("url")])
    for r in rows:
            p = os.path.join(abspath_root or SURVEY, r["path"])
            hints = index.family_of_hint(r.get("std_id")) if r.get("std_id") else []
            m = meta.get(r.get("url"), {})
            yield {"source": "corpus", "dataset_title": m.get("dataset_title"), "dataset_page": m.get("dataset_page"),
                   "org_title": m.get("org_title"), "abspath": p, "path": r["path"], "lg_code": r.get("lg_code"),
                   "lg_method": "manifest", "hints": hints, "hint_source": "catalog-title" if hints else None,
                   "url": r.get("url"), "sha256": r.get("sha256"), "fetched_at": r.get("fetched_at"),
                   "content_type": r.get("content_type"), "std_id": r.get("std_id"),
                   "format_norm": r.get("format_norm"), "source_id": r.get("source_id"),
                   "truncated": r.get("truncated"), "tier": r["tier"] if order else None}

def infer_dataset(index: SchemaIndex, header: list[str], hints: list[str], fname: str) -> dict:
    ""
    fam_best: dict[str, tuple[float, str]] = {}
    fam_spec: dict[str, int] = {}
    for key, t in index.candidate_tables():
        ts = index.type_score(header, t)
        d = ts["F"]
        if d > fam_best.get(t.family, (-1, ""))[0]:
            fam_best[t.family] = (d, key)
        fam_spec[t.family] = max(fam_spec.get(t.family, 0), ts["k_specific"])
    ranked = sorted(fam_best.items(), key=lambda kv: -kv[1][0])
    top = [[f, round(v[0], 3), v[1]] for f, v in ranked[:3]]
    hint_list = list(hints)
    stem = os.path.basename(fname).lower()
    for fam, t in index.current.items():
        if t.slug and re.search(rf"(^|[_\-]){re.escape(t.slug)}([_\-.]|$)", stem) and fam not in hint_list:
            hint_list.append(fam)
    best_f, (best_d, best_key) = ranked[0] if ranked else (None, (0.0, ""))
    res = {"candidates": top, "hints": hint_list}
    if hint_list:
        hd, hf = sorted(((fam_best.get(f, (0.0, ""))[0], f) for f in hint_list), reverse=True)[0]
        if best_f not in hint_list and best_d >= 0.5 and hd < 0.15 and fam_spec.get(best_f, 0) >= 2:
            res.update(family=best_f, confidence="medium", method="content(hint-disagrees)",
                       score=round(best_d, 3), table=best_key)
            return res
        conf = "high" if hd >= 0.35 else ("medium" if hd >= 0.1 else "low")
        res.update(family=hf, confidence=conf, method="hint+content" if hd >= 0.1 else "hint",
                   score=round(hd, 3), table=fam_best.get(hf, (0, hf))[1])
        return res
    res["specific_matched"] = fam_spec.get(best_f, 0)
    if fam_spec.get(best_f, 0) < 2:

        res.update(family=None, confidence="none", method="unidentified(common-columns-only)",
                   score=round(best_d, 3), table=None)
    elif best_d >= 0.35:
        res.update(family=best_f, confidence="high" if best_d >= 0.6 else "medium", method="content",
                   score=round(best_d, 3), table=best_key)
    elif best_d >= 0.15:
        res.update(family=best_f, confidence="low", method="content(weak)", score=round(best_d, 3), table=best_key)
    else:
        res.update(family=None, confidence="none", method="unidentified", score=round(best_d, 3), table=None)
    return res

MISSING_DIFF = {
    "全国地方公共団体コード": "D2", "所在地_全国地方公共団体コード": "D2", "地方公共団体名": "D2",
    "所在地_都道府県": "D2", "所在地_市区町村": "D2", "町字ID": "D2", "緯度": "D2", "経度": "D2",
    "ID": "D1", "名称_カナ": "D3", "名称_英字": "D3", "所在地_連結表記": "D4",
}

def profile_one(index: SchemaIndex, e: dict) -> dict:
    p = e["abspath"]
    fn = os.path.basename(p)
    rec = {"profile_version": VERSION, "profiled_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
           "source": e["source"], "path": e["path"], "file_name": fn}
    for k in ("url", "fetched_at", "content_type", "std_id", "format_norm", "source_id", "truncated",
              "dataset_title", "dataset_page", "org_title", "zip_parent", "zip_member", "tier"):
        if e.get(k) is not None:
            rec[k] = e[k]
    rec["sha256"] = e.get("sha256") or sha256_of(p)
    info = index.lg_info(e.get("lg_code"))
    rec.update(lg_code=e.get("lg_code"), lg_name=info.get("name"), pref_code=info.get("pref_code") or
               ((e.get("lg_code") or "")[:2] or None), pref_name=info.get("pref_name"), lg_kind=info.get("kind"),
               lg_method=e.get("lg_method"))
    ext = os.path.splitext(fn)[1].lower()
    grid, meta = read_grid(p, ext)
    rec["bytes"] = meta["bytes"]
    rec["ext"] = ext
    rec["container"] = meta["container"]
    rec["encoding"] = meta["encoding"]
    rec["bom"] = meta["bom"]
    rec["delimiter"] = meta["delimiter"]
    rec["newline"] = {k: meta.get(k, 0) for k in ("crlf", "lf_only", "cr_only")}
    rec["read_error"] = meta["read_error"]
    for k in ("head_only", "head_bytes", "too_large_bytes", "zip_inventory", "large_archive", "sheet_index", "json_path",
              "decrypted_default_password", "read_via_fallback", "csv_big_field", "decode_fallback", "decode_replaced",
              "json_repaired", "json_fallback_csv", "xls_retry", "tar_member"):
        if meta.get(k) is not None:
            rec[k] = meta[k]
    acc = C.Acc()

    cont = meta["container"]
    if ext == ".csv" and cont == "xlsx":
        acc.add("E-EXT-XLSX", "<file>", 1)
    elif (ext == ".csv" and cont in ("ole2", "html", "pdf", "zip", "json")) or \
            (ext in (".xls",) and cont == "xlsx") or (ext == ".xlsx" and cont == "ole2") or \
            (ext in (".xls", ".xlsx") and cont in ("html", "text")):
        acc.add("E-EXT-MISMATCH", "<file>", 1, note=f"{ext} → {cont}")
    if grid is None:
        status = "too_large" if cont == "too-large" else ("not_tabular" if (meta["read_error"] or "").startswith(
            "not-tabular") else "unreadable")
        if status == "unreadable":
            acc.add("E-UNREADABLE", "<file>", 1, note=(meta["read_error"] or "")[:80])
        rec.update(status=status, issues=acc.out(), zip_members=meta.get("zip_members"))
        rec["dataset"] = {"family": None, "confidence": "none", "method": status,
                          "hints": e.get("hints") or []}
        rec["scores"] = {"divergence": 1.0 if status == "unreadable" else None}
        return rec
    if cont in ("xlsx", "ole2", "json"):
        acc.add("E-NOT-CSV", "<file>", 1, note=cont)
    enc = meta["encoding"] or ""
    if cont.startswith("text"):
        if enc.startswith("utf-16"):
            acc.add("E-ENC-UTF16", "<file>", 1)
        elif enc not in ("utf-8", "utf-8-sig"):
            acc.add("E-ENC-NOT-UTF8", "<file>", 1, note=enc)
        if meta["delimiter"] and meta["delimiter"] != "comma":
            acc.add("E-DELIM-NOT-COMMA", "<file>", 1, note=meta["delimiter"])
        if meta.get("ragged_rows"):
            acc.add("S-RAGGED", "<rows>", meta["ragged_rows"])

    hd = detect_header(grid, index.is_known_header)
    body = split_body(grid, hd["header_row"])
    header = [norm_exact(h) for h in body["header"]]
    rows = body["rows"]

    header_masked = False
    if hd["method"] != "known_names" and any(re.search(r"\d{3,}", h) or len(h) > 40 for h in header):
        header = [f"<col{i}>" for i in range(len(header))]
        body["header"] = header
        header_masked = True
    ncol = len(header)
    rec.update(status="profiled", header_row=hd["header_row"], header_method=hd["method"],
               rows_above_header=body["rows_above_header"], n_cols=ncol, n_rows=len(rows),
               body_nondata_rows=body["body_title_rows"] + body["repeated_header_rows"], header_masked=header_masked,
               typed_date_cells=meta.get("typed_date_cells", 0))
    if body["rows_above_header"]:
        acc.add("S-TITLE-ROWS", "<file>", body["rows_above_header"])
    if rec["body_nondata_rows"]:
        acc.add("S-BODY-NONDATA", "<rows>", rec["body_nondata_rows"],
                note=f"表題・小計・注記 {body['body_title_rows']} / 繰り返し見出し {body['repeated_header_rows']}")
    if body["blank_rows_inside"]:
        acc.add("S-EMPTY-ROW", "<rows>", body["blank_rows_inside"])
    cols_vals = [[(r[i] if i < len(r) else "") for r in rows] for i in range(ncol)]
    for i, h in enumerate(header):
        if not h:
            if any(not C.is_blank(v) for v in cols_vals[i]):
                acc.add("S-HDR-EMPTY", "<header>", 1)
            else:
                acc.add("S-HDR-EMPTY-BLANKCOL", "<header>", 1)

    scan_meta = {"bytes": meta["bytes"], "ext": ext, "sniffed": "x", "encoding": enc, "read_via": meta["read_via"],
                 "read_error": None, "crlf": meta.get("crlf", 0), "lf_only": meta.get("lf_only", 0),
                 "cr_only": meta.get("cr_only", 0), "xlsx_sheets": meta.get("xlsx_sheets"),
                 "xlsx_merged": meta.get("xlsx_merged"), "xlsx_hidden": meta.get("xlsx_hidden"),
                 "xlsx_formula": meta.get("xlsx_formula"), "xlsx_drawing": meta.get("xlsx_drawing")}
    orig = scan.load_table
    scan.load_table = lambda _p: ([h if h else "" for h in body["header"]], rows, scan_meta)
    try:
        srec = scan.scan_file(p)
    finally:
        scan.load_table = orig
    scan_counts: dict[str, int] = {}
    for d in srec.get("defects", []):
        scan_counts[d["id"]] = scan_counts.get(d["id"], 0) + d["count"]
    rec["scan_defects"] = scan_counts

    ds = infer_dataset(index, header, e.get("hints") or [], fn)
    fam = ds.get("family")
    rec["dataset"] = ds
    row_bad: set[int] = set()
    fmt_tally = {"checked": 0, "bad": 0}
    scores = {}
    col_out = []
    if fam:
        T = index.current[fam]
        L = index.legacy.get(fam)
        ds["family_name"] = T.dataset_name
        ds["book"] = T.book
        cs = index.col_score(header, T)
        m = cs["match"]
        by_name = cs["by_name"]
        dice_cur = index.score(header, T)["dice"]
        dice_leg = index.score(header, L)["dice"] if L else None
        cs_leg = index.col_score(header, L)["S_col"] if L else None
        if L is None:
            closest = "current-only"
        elif dice_cur < 0.15 and dice_leg < 0.15:
            closest = "neither"
        elif abs(dice_cur - dice_leg) <= 0.05:
            closest = "both"
        else:
            closest = "current" if dice_cur > dice_leg else "legacy"
        rec["version"] = {"closest": closest, "dice_current": round(dice_cur, 3),
                          "dice_legacy": None if dice_leg is None else round(dice_leg, 3),
                          "S_col_current": cs["S_col"], "S_col_legacy": cs_leg,
                          "current": f"{T.book} {T.version} ({T.date})",
                          "legacy": f"{L.version} ({L.date})" if L else None}
        lv = {}
        for c in m["columns"]:
            lv[c["level"]] = lv.get(c["level"], 0) + 1
            h = header[c["col"]]
            if c["level"] == "normalized":
                acc.add("H-NORMALIZED", h, 1, item=c["item"], note=c.get("note"))
            elif c["level"] == "typo":
                acc.add("H-TYPO", h, 1, item=c["item"])
            elif c["level"] == "legacy":
                acc.add("H-LEGACY", h, 1, item=c["item"])
            elif c["level"] == "synonym":
                acc.add("H-SYNONYM", h, 1, item=c["item"])
            elif c["level"] == "english":
                acc.add("H-ENGLISH", h, 1, item=c["item"])
            elif c["level"] == "sample_variant":
                acc.add("H-SAMPLE-VARIANT", h, 1, item=c["item"])
            elif c["level"] == "conflict_variant":
                acc.add("H-CONFLICT-VARIANT", h, 1, item=c["item"])
            elif c["level"] == "unmatched":
                acc.add("H-NONSTD", h, 1)
            elif c["level"] == "duplicate_of":
                acc.add("H-DUP-ITEM", h, 1, item=c["item"])
        named = sum(1 for c in m["columns"] if c["level"] != "empty_header")
        rec["columns_match"] = dict(lv, n_named=named,
                                    rate_exact=round(lv.get("exact", 0) / named, 4) if named else 0.0,
                                    rate_strong=round(sum(lv.get(k, 0) for k in STRONG) / named, 4) if named else 0.0,
                                    rate_any=round(sum(v for k, v in lv.items() if k in LEVEL_CREDIT) / named, 4)
                                    if named else 0.0)
        order = [int(by_name[c["item"]].item_no) for c in m["columns"]
                 if c.get("item") and c["level"] in LEVEL_CREDIT and str(by_name[c["item"]].item_no).isdigit()]
        if any(b < a for a, b in zip(order, order[1:])):
            acc.add("H-ORDER", "<header>", 1)

        miss = m["missing"]
        req_missing = [it.name for it in miss if it.requirement.startswith("required")]
        addr_present = any(c.get("item") in ("所在地_連結表記", "所在地_町字", "所在地_番地以下") for c in m["columns"])
        for it in miss:
            code = {"required": "M-REQUIRED-MISSING", "required+conditional": "M-REQUIRED-MISSING",
                    "recommended": "M-RECOMMENDED-MISSING", "conditional": "M-CONDITIONAL-MISSING"}.get(
                it.requirement, "M-OPTIONAL-MISSING")
            diff = MISSING_DIFF.get(it.name, "D4")
            if it.name in ("緯度", "経度") and not addr_present:
                diff = "D4"
            acc.add(code, "<file>", 1, item=it.name, difficulty=diff)
        req_items = [it for it in T.items if it.requirement.startswith("required")]
        rec["items"] = {"n_items": len(T.items), "present": len(T.items) - len(miss),
                        "required_total": len(req_items),
                        "required_present": len(req_items) - len(req_missing),
                        "required_missing": req_missing,
                        "recommended_missing": sum(1 for it in miss if it.requirement == "recommended"),
                        "conditional_missing": sum(1 for it in miss if it.requirement == "conditional"),
                        "optional_missing": sum(1 for it in miss if it.requirement == "optional")}

        lg_pub = e.get("lg_code")
        fill_num = fill_den = 0.0
        for c in m["columns"]:
            ci = c["col"]
            vals = cols_vals[ci]
            nb = sum(1 for v in vals if not C.is_blank(v))
            co = {"name": header[ci], "item": c.get("item"), "level": c["level"], "nonblank": nb,
                  "blank_rate": round(1 - nb / len(vals), 4) if vals else None,
                  "unique": len({str(v).strip() for v in vals if not C.is_blank(v)})}
            if c.get("item") and c["level"] in LEVEL_CREDIT:
                it = by_name[c["item"]]
                co["requirement"] = it.requirement
                co["checks"] = C.check_kinds(it)
                C.check_column(header[ci] or f"<col{ci}>", it, vals, T.book, index, acc, row_bad, fmt_tally,
                               lg_publisher=lg_pub)
                if it.requirement.startswith("required") and vals and nb < len(vals):
                    acc.add("M-REQUIRED-BLANK", header[ci], len(vals) - nb, len(vals), it.name)
                if it.requirement.startswith("required") or it.requirement == "recommended" and vals:
                    w = REQ_WEIGHT.get(it.requirement, 1.0)
                    fill_num += w * (nb / len(vals) if vals else 0)
                    fill_den += w
            col_out.append(co)
        scores["fill_rate"] = round(fill_num / fill_den, 4) if fill_den else None
        scores["S_col"] = cs["S_col"]
        scores["R"] = cs["R"]
        scores["P"] = cs["P"]
    else:
        for i, h in enumerate(header):
            vals = cols_vals[i]
            nb = sum(1 for v in vals if not C.is_blank(v))
            col_out.append({"name": h, "item": None, "level": None, "nonblank": nb,
                            "blank_rate": round(1 - nb / len(vals), 4) if vals else None})

    matched_cols = {c["name"] for c in col_out if c.get("item")}
    for i, h in enumerate(header):
        if h and h not in matched_cols and scan.MEANINGLESS_COL_RE.match(h):
            acc.add("S-HDR-MEANINGLESS", h, 1)

    for i, h in enumerate(header):
        dateish = any(k in (h or "") for k in ("日", "年月", "date", "Date", "更新", "時点"))
        C.check_generic(h or f"<col{i}>", cols_vals[i], acc, row_bad, dateish)

    has_latlon_item = fam and any(it.name in ("緯度", "経度") for it in index.current[fam].items)
    addr_vals = any(c.get("item") == "所在地_連結表記" and c.get("nonblank") for c in col_out)
    for d in srec.get("defects", []):
        did = d["id"]
        if did in C.SCAN_SUPPRESS or did in ("E-EXT-XLSX", "E-ENC-UTF16"):
            continue
        if did == "M-LATLON-COLNAME" and fam:
            continue
        if did not in C.REG:
            continue
        diff = None
        if did == "V-LATLON-MISSING":
            diff = "D2" if addr_vals else "D4"
        if did == "M-NO-LATLON-COL" and not has_latlon_item:
            continue
        acc.add(did, d["column"] or "<file>", d["count"], difficulty=diff, note=d.get("note"))

    lat_i = lon_i = None
    for i, h in enumerate(header):
        hn = (h or "").replace(" ", "")
        if lat_i is None and (hn in ("緯度", "lat", "Lat", "LAT", "latitude", "__geom_lat") or hn.endswith("_10進_Y") or hn == "Y"):
            lat_i = i
        if lon_i is None and (hn in ("経度", "lon", "lng", "Lon", "LON", "longitude", "__geom_lon") or hn.endswith("_10進_X") or hn == "X"):
            lon_i = i
    if lat_i is not None and lon_i is not None:
        for ri, (a, b) in enumerate(zip(cols_vals[lat_i], cols_vals[lon_i])):
            if C.is_blank(a) or C.is_blank(b):
                continue
            try:
                fa, fb = float(str(a).strip()), float(str(b).strip())
            except ValueError:
                row_bad.add(ri)
                continue
            if not (20 <= fa <= 46 and 122 <= fb <= 154):
                row_bad.add(ri)
    issues = acc.out()
    rec["issues"] = issues
    rec["columns"] = col_out

    pen = 0.0
    for it in issues:
        if it["code"] in C.STRUCT_PENALTY and it["level"] in ("violation", "deviation"):
            pen += C.STRUCT_PENALTY[it["code"]]
    S_struct = max(0.0, 1.0 - pen)
    S_fmt = (1 - fmt_tally["bad"] / fmt_tally["checked"]) if fmt_tally["checked"] else None
    S_val = (1 - len(row_bad) / len(rows)) if rows else None
    scores.update(S_struct=round(S_struct, 4), S_fmt=None if S_fmt is None else round(S_fmt, 4),
                  S_val=None if S_val is None else round(S_val, 4), fmt_checked_cells=fmt_tally["checked"],
                  fmt_bad_cells=fmt_tally["bad"], rows_with_broken_values=len(row_bad))
    if fam:
        parts = {"col": scores["S_col"], "fmt": S_fmt, "struct": S_struct, "val": S_val}
        num = sum(C.WEIGHTS[k] * v for k, v in parts.items() if v is not None)
        den = sum(C.WEIGHTS[k] for k, v in parts.items() if v is not None)
        scores["divergence"] = round(1 - num / den, 4) if den else None
        if rec.get("version", {}).get("S_col_legacy") is not None:
            parts["col"] = rec["version"]["S_col_legacy"]
            num = sum(C.WEIGHTS[k] * v for k, v in parts.items() if v is not None)
            scores["divergence_vs_legacy"] = round(1 - num / den, 4) if den else None

        tr = {}
        for t in C.TREATMENTS:
            bad_t = fmt_tally["bad"] + fmt_tally.get("xbad@" + t, 0)
            f_t = (1 - bad_t / fmt_tally["checked"]) if fmt_tally["checked"] else None
            pt = {"col": scores["S_col"], "fmt": f_t, "struct": S_struct, "val": S_val}
            n_t = sum(C.WEIGHTS[k] * v for k, v in pt.items() if v is not None)
            d_t = sum(C.WEIGHTS[k] for k, v in pt.items() if v is not None)
            st = {"S_fmt": None if f_t is None else round(f_t, 4), "fmt_bad_cells": bad_t,
                  "divergence": round(1 - n_t / d_t, 4) if d_t else None}
            if rec.get("version", {}).get("S_col_legacy") is not None:
                pt["col"] = rec["version"]["S_col_legacy"]
                n_t = sum(C.WEIGHTS[k] * v for k, v in pt.items() if v is not None)
                st["divergence_vs_legacy"] = round(1 - n_t / d_t, 4) if d_t else None
            tr[t] = st
        rec["scores_tr"] = tr
    else:
        scores["divergence"] = None
        rec["status"] = "no_schema"
    rec["scores"] = scores
    return rec

ZIP_TABULAR = (".csv", ".tsv", ".txt", ".xlsx", ".xls", ".json", ".geojson")
ZIP_MAX_MEMBERS = 30

LARGE_ARCHIVE_MAX_MEMBERS = 1000

def profile_zip_members(index: SchemaIndex, e: dict, max_members: int = ZIP_MAX_MEMBERS):
    ""
    import tempfile
    import zipfile
    try:
        zf = zipfile.ZipFile(e["abspath"])
    except Exception:
        return
    k = 0
    with tempfile.TemporaryDirectory(prefix="p1zip_") as td:
        for zi in zf.infolist():
            if zi.is_dir():
                continue
            name = zi.filename
            if not (zi.flag_bits & 0x800):
                try:
                    name = zi.filename.encode("cp437").decode("cp932")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    pass
            base = os.path.basename(name)
            if not base.lower().endswith(ZIP_TABULAR) or base.startswith("._") or "__MACOSX" in name:
                continue
            if zi.file_size > 80 * 1024 * 1024:
                continue
            k += 1
            if k > max_members:
                break
            tmp = os.path.join(td, f"{k:03d}_{base}"[-120:])
            try:
                with zf.open(zi) as src, open(tmp, "wb") as dst:
                    dst.write(src.read())
            except Exception:
                continue
            e2 = dict(e, abspath=tmp, path=f"{e['path']}#{name}", sha256=None, zip_parent=e["path"], zip_member=name)
            try:
                rec = profile_one(index, e2)
                rec["file_name"] = base
            except Exception as ex:
                rec = {"profile_version": VERSION, "source": e["source"], "path": e2["path"], "status": "error",
                       "error": f"{type(ex).__name__}: {str(ex)[:200]}"}
            yield rec

LOCK = os.path.expanduser("~/.cache/opendata-demo-experiment.lock")

def load_gate(a) -> None:
    ""
    while True:
        lim = a.max_load_locked if (a.max_load_locked and os.path.exists(LOCK)) else a.max_load
        if not lim or os.getloadavg()[0] < lim:
            return
        time.sleep(20)

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default="fixtures,domain,corpus")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--max-load", type=float, default=0.0, help="load1 がこれ以上なら待つ（0 = 待たない）")
    ap.add_argument("--max-load-locked", type=float, default=0.0,
                    help="~/.cache/opendata-demo-experiment.lock があるときの門（0 = --max-load のまま）")
    ap.add_argument("--out-dir", default=PROFILES, help="出力のフォルダ（既定 ../profiles。全件は git の外へ）")
    ap.add_argument("--order", choices=["manifest", "tier"], default="manifest",
                    help="corpus の順。tier = 標準あり×表 → その他の表 → 残り、段の中は sha256 の順")
    ap.add_argument("--tiers", default="", help="corpus の段を絞る（例 1 / 1,2）。空 = 全部")
    ap.add_argument("--workers", type=int, default=1, help="並列の数 n（sha256 で n 組に分ける）")
    ap.add_argument("--worker", type=int, default=0, help="自分の組 k（0..n-1）。出力は <名>.w<k>of<n>.jsonl")
    ap.add_argument("--only-paths", default="", help="corpus をこの TSV（見出しに path の列）の path だけに絞る")
    ap.add_argument("--abspath-root", default="", help="corpus のファイルを <ここ>/<path> から読む（束から取り出した写し）。記録の path は変えない")
    ap.add_argument("--verify-sha", action="store_true",
                    help="corpus を読む前に sha256 を計り、manifest と違えば飛ばす（取り直し・書き換えの途中を読まない）")
    a = ap.parse_args(argv)
    index = SchemaIndex()
    os.makedirs(a.out_dir, exist_ok=True)
    srcs = [s.strip() for s in a.sources.split(",") if s.strip()]
    outname = {"fixtures": "fixtures", "domain": "domain-expansion", "corpus": "corpus"}
    tiers = {int(t) for t in a.tiers.split(",") if t.strip()} or None
    part = (a.worker, a.workers) if a.workers > 1 else None
    total = 0
    for s in srcs:
        stem = outname[s]
        out = os.path.join(a.out_dir, f"{stem}.w{a.worker}of{a.workers}.jsonl" if part else f"{stem}.jsonl")
        done = set()
        done_sha = set()
        if a.resume:

            for prev in [os.path.join(a.out_dir, f"{stem}.jsonl")] + sorted(glob.glob(os.path.join(a.out_dir, f"{stem}.w*.jsonl"))):
                if not os.path.exists(prev):
                    continue
                for line in open(prev, encoding="utf-8"):
                    try:
                        r = json.loads(line)
                        if r.get("profile_version") == VERSION:
                            done.add(r["path"])
                            if r.get("sha256") and not r.get("zip_parent"):
                                done_sha.add(r["sha256"])
                    except json.JSONDecodeError:
                        pass
        if s == "corpus":
            only = None
            if a.only_paths:
                import csv as _csv
                only = {row["path"] for row in _csv.DictReader(open(a.only_paths, encoding="utf-8"), delimiter="\t")}
            it = enum_corpus(index, order=None if a.order == "manifest" else a.order, tiers=tiers, part=part,
                             skip=(lambda r: r["path"] in done or r.get("sha256") in done_sha) if a.resume else None,
                             only_paths=only, abspath_root=a.abspath_root or None)
        else:
            it = {"fixtures": enum_fixtures, "domain": enum_domain}[s](index)
        mode = "a" if a.resume else "w"
        n = err = 0
        skipped = {"sha_mismatch": 0, "gone": 0, "dup_sha": 0}
        last_log = 0
        t0 = time.time()
        with open(out, mode, encoding="utf-8") as f:
            for e in it:

                if e["path"] in done:
                    continue
                if a.resume and done_sha:
                    sh = e.get("sha256") or sha256_of(e["abspath"])
                    if sh in done_sha:
                        continue
                if s == "corpus" and e.get("sha256") in done_sha:
                    skipped["dup_sha"] += 1
                    continue
                if a.limit and n >= a.limit:
                    break
                load_gate(a)
                if s == "corpus" and a.verify_sha:
                    try:
                        if sha256_of(e["abspath"]) != e.get("sha256"):
                            skipped["sha_mismatch"] += 1
                            continue
                    except FileNotFoundError:
                        skipped["gone"] += 1
                        continue
                try:
                    rec = profile_one(index, e)
                except FileNotFoundError:
                    skipped["gone"] += 1
                    continue
                except Exception as ex:
                    err += 1
                    rec = {"profile_version": VERSION, "source": e["source"], "path": e["path"],
                           "status": "error", "error": f"{type(ex).__name__}: {str(ex)[:200]}",
                           "trace": traceback.format_exc().splitlines()[-3:]}
                    if e.get("sha256"):
                        rec["sha256"] = e["sha256"]
                    if e.get("tier"):
                        rec["tier"] = e["tier"]
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                n += 1
                if s == "corpus" and e.get("sha256"):
                    done_sha.add(e["sha256"])
                if rec.get("container") == "zip" and rec.get("zip_members"):
                    for rec2 in profile_zip_members(index, e, LARGE_ARCHIVE_MAX_MEMBERS if rec.get("large_archive")
                                                    else ZIP_MAX_MEMBERS):
                        f.write(json.dumps(rec2, ensure_ascii=False) + "\n")
                        n += 1
                if n - last_log >= 500:
                    last_log = n
                    f.flush()
                    print(f"{dt.datetime.now().isoformat(timespec='seconds')} {s} n={n} err={err} tier={e.get('tier')} "
                          f"skipped={skipped} {n / max(time.time() - t0, 1e-9):.2f}/s", file=sys.stderr, flush=True)
        total += n
        print(f"{s}: {n} files profiled ({err} errors) skipped={skipped} in {time.time() - t0:.1f}s -> {out}",
              file=sys.stderr, flush=True)
    return 0

if __name__ == "__main__":
    sys.exit(main())
