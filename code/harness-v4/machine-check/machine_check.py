"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

SED = Path(__file__).resolve().parent / ("research/"
           "investigations/2026-10-21-synthetic-eval-design/scripts")
sys.path.insert(0, str(SED))
import inject as inj
import schema as sc

VERSION = "syn-machinecheck/8"
FW_ALNUM = re.compile(r"[０-９Ａ-Ｚａ-ｚ]")
HW_KANA = re.compile(r"[｡-ﾟ]")
ENV = re.compile(r"[①-⓿Ⅰ-ⅿ㈀-㋿㌀-㏿]")
ENV_EXT = re.compile(r"[№℡〝〟∮∑∟⊿]")
NUM_FW_HYPHEN = re.compile(r"(?<=\d)[－‐―−ー](?=\d)")
ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
HHMM = re.compile(r"^(\d{2}):(\d{2})$")
NUMBER = re.compile(r"^-?\d+(\.\d+)?$")
X06_COLS = ("利用可能曜日", "開始時間", "終了時間", "利用可能日時特記事項")
ADDR_WORDS = ("所在地", "住所", "番地")
X03_ITEMS = tuple(getattr(inj, "X03_ITEMS", ()))
FORMAL_TYPES = {"date", "time", "number", "uri", "boolean", "controlled_vocabulary"}
CHECKED_NAMES = {"ID", "全国地方公共団体コード", "地方公共団体名", "緯度", "経度"}

def md5_file(p: Path | str) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def read_jsonl(p) -> list[dict]:
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]

class Stop(Exception):
    pass

def is_addr(name: str) -> bool:
    return any(w in name for w in ADDR_WORDS)

def is_id(name: str) -> bool:
    return name == "ID"

def lg_checkdigit(code5: str) -> str:
    ""
    s = sum(int(d) * w for d, w in zip(code5, (6, 5, 4, 3, 2)))
    return str((11 - s % 11) % 10)

def col_kind(family: str, name: str, item) -> str:
    ""
    if name.endswith("カナ") or "曜日" in name or "特記事項" in name or "法人番号" in name:
        return "semantic"
    if item is None:
        return "free"
    if item.value_type in FORMAL_TYPES or item.pattern or item.vocabulary_ref or name in CHECKED_NAMES \
            or "郵便番号" in name:
        return "formal"
    return "free"

def lg_names(ix, code: str) -> set[str]:
    x = ix.lg.get(code)
    if not x:
        return set()
    nm, pf = x.get("name") or "", x.get("pref_name") or ""
    out = {nm, pf + nm} if nm != pf else {nm}
    return {s for s in out if s}

def item_of(ix, family: str, name: str):
    tbl = ix.current.get(family)
    return next((it for it in tbl.items if it.name == name), None) if tbl else None

def indep_checks(ix, c: dict, i: int, j: int) -> tuple[list[str], list[str]]:
    ""
    hits, soft = [], []
    cols, row = c["columns"], c["rows"][i]
    name, v = cols[j], row[j]
    item = item_of(ix, c["family"], name)

    if FW_ALNUM.search(v):
        hits.append("COM-01")
    if HW_KANA.search(v):
        hits.append("COM-02")
    if ENV.search(v):
        hits.append("COM-03")
    if ENV_EXT.search(v):
        soft.append("COM-03-ext")
    if "\n" in v or "\r" in v:
        hits.append("COM-04")
    if v and v.strip(" 　") == "":
        hits.append("V-FULLWIDTH-BLANK")
    elif v != v.strip(" 　"):
        hits.append("V-TRAILING-SPACE")
    s = v.strip(" 　")

    if s == "":
        if is_id(name):
            hits.append("F-ID-BLANK")
        elif item is not None and getattr(item, "requirement", "") == "required":
            soft.append("M-REQUIRED-BLANK")

    if item is not None and s:
        parts = [p.strip() for p in s.split(";")] if ";" in s else [s]
        if item.pattern:

            try:
                rx = re.compile(item.pattern)
                if any(not rx.search(p) for p in parts):
                    soft.append("F-PATTERN")
            except re.error:
                soft.append("pattern-unusable")
        if item.vocabulary_ref:
            voc = ix.vocab.get(item.vocabulary_ref)
            if voc is None:
                soft.append("vocab-unavailable")
            elif any(p not in voc for p in parts):
                hits.append("F-VOCAB")
        vt = item.value_type
        if vt == "date":
            for p in parts:
                m = ISO.match(p)
                ok = False
                if m:
                    try:
                        date(int(m[1]), int(m[2]), int(m[3]))
                        ok = True
                    except ValueError:
                        ok = False
                if not ok:
                    hits.append("F-DATE")
                    break
        elif vt == "time":
            for p in parts:
                m = HHMM.match(p)
                if p == "24:00":
                    soft.append("time-2400")
                elif not m or int(m[1]) > 23 or int(m[2]) > 59:
                    hits.append("F-TIME")
                    break
        elif vt == "number":
            if any(not NUMBER.match(p) for p in parts):
                hits.append("F-NUMBER")
        elif vt == "uri":
            if any(not (p.startswith("http://") or p.startswith("https://")) for p in parts):
                hits.append("F-URI")

    if name == "全国地方公共団体コード" and s:
        if not re.fullmatch(r"\d{6}", s):
            hits.append("F-LGCODE-FORMAT")
        elif lg_checkdigit(s[:5]) != s[5]:
            hits.append("F-LGCODE-CHECKDIGIT")
        elif s not in ix.lg:
            hits.append("F-LGCODE-UNKNOWN")
        elif "地方公共団体名" in cols:
            nm = row[cols.index("地方公共団体名")].strip()
            if nm and nm not in lg_names(ix, s):
                soft.append("SYN-LG-CODE-MISMATCH")
    if name == "地方公共団体名" and s:
        code = row[cols.index("全国地方公共団体コード")].strip() if "全国地方公共団体コード" in cols else ""
        if code not in ix.lg:
            soft.append("lgname-unchecked")
        elif s not in lg_names(ix, code):
            soft.append("SYN-LG-NAME-MISMATCH")

    if name in ("開始時間", "終了時間") and "開始時間" in cols and "終了時間" in cols:
        a, b = row[cols.index("開始時間")].strip(), row[cols.index("終了時間")].strip()
        if HHMM.match(a) and HHMM.match(b) and a > b:
            soft.append("SYN-TIME-ORDER")

    if "郵便番号" in name and s:
        pz = s.lstrip("〒").strip(" 　")
        if not re.fullmatch(r"\d{3}-?\d{4}", pz):
            hits.append("F-POSTAL")

    if name in ("緯度", "経度") and s and not NUMBER.match(s):
        hits.append("F-LATLON-NONDEC")

    if is_id(name) and s and re.search(r"[^0-9A-Za-z_\-]", s):
        hits.append("F-ID-CHARSET")
    if is_id(name) and s:
        if re.search(r"[A-Z]", s):
            soft.append("F-ID-UPPER")
        if sum(1 for r in c["rows"] if r[j].strip(" 　") == s) > 1:
            soft.append("F-ID-DUP")

    if is_addr(name) and NUM_FW_HYPHEN.search(v):
        hits.append("X04")
    if "?" in v:
        if name in X03_ITEMS or is_addr(name) or "名称" in name:
            hits.append("X03")
        else:
            soft.append("X03-other-item")
    if "？" in v:
        soft.append("X03-fullwidth")
    if (is_addr(name) or "名称" in name) and "、" in v:
        soft.append("V-MULTI-IN-CELL")
    if name == "所在地_連結表記" and s and not any(s.startswith(p) for p in inj.PREFS):
        hits.append("X02")

    if name in ("所在地_連結表記", "所在地_市区町村") and "所在地_連結表記" in cols and "所在地_市区町村" in cols:
        joined = row[cols.index("所在地_連結表記")].strip(" 　")
        city = row[cols.index("所在地_市区町村")].strip(" 　")
        pref = row[cols.index("所在地_都道府県")].strip(" 　") if "所在地_都道府県" in cols else ""
        if city and joined:
            v2 = joined
            if pref and joined.startswith(pref):
                v2 = joined[len(pref):]
            elif not pref:
                p0 = next((p for p in inj.PREFS if joined.startswith(p)), "")
                v2 = joined[len(p0):]
            if (city + city) in v2 or city not in v2:
                soft.append("X01")

    if c["family"].startswith("08_") and name in X06_COLS and all(x in cols for x in X06_COLS) \
            and all(row[cols.index(x)].strip(" 　") == "" for x in X06_COLS):
        soft.append("X06")

    if name in ("緯度", "経度") and s and NUMBER.match(s):
        x = float(s)
        if (name == "緯度" and not 20 <= x <= 46) or (name == "経度" and not 122 <= x <= 154):
            hits.append("V-LATLON-OUT-OF-RANGE")
        others = sorted(float(r[j].strip()) for k, r in enumerate(c["rows"]) if k != i and NUMBER.match(r[j].strip()))
        med = others[len(others) // 2] if others else None
        core = [y for y in others if abs(y - med) < 0.25] if others else []
        if len(core) >= 4 and len(others) - len(core) <= 1:
            d = abs(x - med)
            if d >= 0.9:
                hits.append("SYN-LATLON-OUTLIER")
            elif d >= 0.5:
                soft.append("latlon-0.5-0.9")
        else:
            soft.append("latlon-spread")

    if c["family"].startswith("04_") and all(x in cols for x in ("総人口", "男性", "女性")):
        males = [k for k, h in enumerate(cols) if h.endswith("歳の男性") or h.endswith("歳以上の男性")]
        females = [k for k, h in enumerate(cols) if h.endswith("歳の女性") or h.endswith("歳以上の女性")]
        jt, jm, jf = cols.index("総人口"), cols.index("男性"), cols.index("女性")
        inv = {jt, jm, jf, *males, *females}
        vals = [row[k].strip() for k in (jt, jm, jf, *males, *females)]
        if males and females and j in inv and all(re.fullmatch(r"\d+", x) for x in vals):
            t, m, f = int(row[jt]), int(row[jm]), int(row[jf])
            if not (t == m + f and m == sum(int(row[k]) for k in males) and f == sum(int(row[k]) for k in females)):
                soft.append("X09")
    return sorted(set(hits)), sorted(set(soft))

_MIX: dict[tuple, set] = {}

def mix_columns(c: dict, td: str) -> set:
    ""
    key = (c["chunk_id"], hashlib.md5(json.dumps(c["rows"], ensure_ascii=False).encode()).hexdigest())
    if key not in _MIX:
        ch = sc.Chunk.from_dict(c)
        _, f, _ = inj._profile_rows(ch, [list(r) for r in c["rows"]], td)
        _MIX[key] = {x["column"] for x in f if "MIX" in str(x.get("code", ""))}
    return _MIX[key]

def tool_hits(c: dict, row_no: int, column: str, td: str) -> list[str]:
    import tool_checks as tc
    i = c["row_nos"].index(row_no)
    j = c["columns"].index(column)
    return tc.check_one(c, {"chunk_id": c["chunk_id"], "row": row_no, "column": column, "value": c["rows"][i][j]},
                        td)["codes"]

def classify(ix, c: dict, row_no: int, column: str, td: str | None) -> dict:
    if row_no not in c["row_nos"] or column not in c["columns"]:
        raise Stop(f"セルが塊に無い: {c['chunk_id']} {row_no} {column}")
    i, j = c["row_nos"].index(row_no), c["columns"].index(column)
    item = item_of(ix, c["family"], column)
    ck = col_kind(c["family"], column, item)
    ind, soft = indep_checks(ix, c, i, j)
    tl_all = tool_hits(c, row_no, column, td) if td is not None else []
    tl = [x for x in tl_all if "MIX" not in x]
    if len(tl) != len(tl_all) or (td is not None and column in mix_columns(c, td)):
        soft = sorted(set(soft) | {"column-mix"})
    quiet = not ind and not tl and not soft
    b = quiet and ck == "formal" and td is not None
    cls_main = "a" if (ind or tl) else ("b" if b else "c")
    cls_p1 = "a" if ind else ("b" if b else "c")
    return {"chunk_id": c["chunk_id"], "row": row_no, "column": column, "indep": ind, "tool": tl_all, "soft": soft,
            "col_kind": ck, "cls_main": cls_main, "cls_p1": cls_p1}

def restored(chunks: dict, answers: list[dict]) -> dict:
    ""
    out = {k: copy.deepcopy(v) for k, v in chunks.items()}
    for x in answers:
        c = out.get(x["chunk_id"])
        if c is None:
            raise Stop(f"答えの塊が無い: {x['chunk_id']}")
        if x["row"] not in c["row_nos"] or x["column"] not in c["columns"]:
            raise Stop(f"答えのセルが塊に無い: {x['chunk_id']}")
        c["rows"][c["row_nos"].index(x["row"])][c["columns"].index(x["column"])] = x["original"]
    return out

def cells_from_scores(rows: list[dict]) -> list[tuple]:
    ""
    out = set()
    for s in rows:
        if s.get("row_type") == "cell" and s.get("pointed") and not s.get("error_id") \
                and s.get("excluded_reason") not in ("fixed", "pre-existing", "stage2-flag"):
            out.add((s["chunk_id"], int(s["row"]), s["column"]))
    return sorted(out)

def cmd_run(a) -> int:
    answers = read_jsonl(a.answers)
    chunks = restored({c["chunk_id"]: c for c in read_jsonl(a.chunks)}, answers)
    if a.scores:
        cells = cells_from_scores(read_jsonl(a.scores))
    else:
        cells = sorted({(k["chunk_id"], int(k["row"]), k["column"]) for k in read_jsonl(a.cells)})
    ans_cells = {(x["chunk_id"], int(x["row"]), x["column"]) for x in answers}
    if any(k in ans_cells for k in cells):
        raise Stop("照らすセルに答えのセルが入っている（採点の行の error_id を確かめる）")
    ix = inj.index()
    out = []
    with tempfile.TemporaryDirectory(prefix="mc_") as td:
        for cid, r, col in cells:
            if cid not in chunks:
                raise Stop(f"塊が無い: {cid}")
            out.append(classify(ix, chunks[cid], r, col, None if a.no_tool else td))
    md5 = sc.write_jsonl(a.out, out)
    cnt = {k: dict(Counter(o[k] for o in out)) for k in ("cls_main", "cls_p1", "col_kind")}
    srcs = [a.chunks, a.answers, a.scores or a.cells]
    meta = {"version": VERSION, "script_md5": md5_file(__file__), "inject_md5": md5_file(inj.__file__),
            "tool_checks_md5": md5_file(SED / "tool_checks.py"), "out_md5": md5, "no_tool": bool(a.no_tool),
            "inputs": {str(p): md5_file(p) for p in srcs}, "n": len(out), "counts": cnt}
    Path(str(a.out) + ".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"n": len(out), **cnt}, ensure_ascii=False))
    return 0

def control_counts(chunks: dict, answers: list[dict], td: str | None, seed: int = 139, per_chunk: int = 10) -> dict:
    ""
    import random
    ix = inj.index()
    back = restored(chunks, answers)
    ans_cells = {(x["chunk_id"], int(x["row"]), x["column"]) for x in answers}
    excl = {(c["chunk_id"], e["row"], e["column"]) for c in chunks.values() for e in c.get("excluded_cells", [])}
    res = {k: defaultdict(Counter) for k in ("pos_kind_main", "pos_kind_p1", "pos_item_main", "pos_item_p1",
                                             "decoy_kind_main", "decoy_item_main", "dep_kind_main", "dep_kind_p1")}
    unt = {"main": Counter(), "p1": Counter()}
    seen_dep = set()
    for x in answers:
        k = classify(ix, chunks[x["chunk_id"]], int(x["row"]), x["column"], td)
        kind = f"L{x['layer']}:{x['kind']}"
        if x["is_error"]:
            res["pos_kind_main"][kind][k["cls_main"]] += 1
            res["pos_kind_p1"][kind][k["cls_p1"]] += 1
            res["pos_item_main"][x["column"]][k["cls_main"]] += 1
            res["pos_item_p1"][x["column"]][k["cls_p1"]] += 1
        else:
            res["decoy_kind_main"][kind][k["cls_main"]] += 1
            res["decoy_item_main"][x["column"]][k["cls_main"]] += 1
        for r, col in x.get("depends_on") or []:
            key = (x["chunk_id"], int(r), col)
            if key in ans_cells or key in seen_dep:
                continue
            seen_dep.add(key)
            d = classify(ix, back[x["chunk_id"]], int(r), col, td)
            res["dep_kind_main"][kind][d["cls_main"]] += 1
            res["dep_kind_p1"][kind][d["cls_p1"]] += 1
    rng = random.Random(seed)
    for cid in sorted(chunks):
        c = chunks[cid]
        if c.get("n_errors") != 0 or c.get("n_decoys"):
            continue
        cand = [(r, col) for r in c["row_nos"] for col in c["columns"]
                if (cid, r, col) not in ans_cells and (cid, r, col) not in excl]
        for r, col in rng.sample(cand, min(per_chunk, len(cand))):
            k = classify(ix, back[cid], r, col, td)
            unt["main"][k["cls_main"]] += 1
            unt["p1"][k["cls_p1"]] += 1
    out = {k: {i: dict(v) for i, v in sorted(d.items())} for k, d in res.items()}
    out["untouched_clean_main"], out["untouched_clean_p1"] = dict(unt["main"]), dict(unt["p1"])

    def tot(d):
        t = Counter()
        for v in d.values():
            t.update(v)
        return dict(t)
    out["summary"] = {"pos_main": tot(res["pos_kind_main"]), "pos_p1": tot(res["pos_kind_p1"]),
                      "decoy_main": tot(res["decoy_kind_main"]), "dep_main": tot(res["dep_kind_main"]),
                      "dep_p1": tot(res["dep_kind_p1"]), "untouched_main": dict(unt["main"]),
                      "pos_b_items_main": sorted(i for i, v in res["pos_item_main"].items() if v.get("b")),
                      "pos_b_items_p1": sorted(i for i, v in res["pos_item_p1"].items() if v.get("b")),
                      "decoy_a_items": sorted(i for i, v in res["decoy_item_main"].items() if v.get("a")),
                      "dep_a_kinds": sorted(i for i, v in res["dep_kind_main"].items() if v.get("a"))}
    return out

def cmd_controls(a) -> int:
    chunks = {c["chunk_id"]: c for c in read_jsonl(a.chunks)}
    answers = read_jsonl(a.answers)
    with tempfile.TemporaryDirectory(prefix="mcc_") as td:
        res = control_counts(chunks, answers, None if a.no_tool else td, a.seed, a.per_chunk)
    res = {"version": VERSION, "script_md5": md5_file(__file__), "no_tool": bool(a.no_tool),
           "inputs": {str(p): md5_file(p) for p in (a.chunks, a.answers)}, **res}
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(res["summary"], ensure_ascii=False))
    return 0

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--chunks", required=True, type=Path)
    r.add_argument("--answers", required=True, type=Path)
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--scores", type=Path)
    g.add_argument("--cells", type=Path)
    r.add_argument("--out", required=True, type=Path)
    r.add_argument("--no-tool", action="store_true")
    k = sub.add_parser("controls")
    k.add_argument("--chunks", required=True, type=Path)
    k.add_argument("--answers", required=True, type=Path)
    k.add_argument("--out", required=True, type=Path)
    k.add_argument("--no-tool", action="store_true")
    k.add_argument("--seed", type=int, default=139)
    k.add_argument("--per-chunk", type=int, default=10)
    a = ap.parse_args(argv)
    try:
        return cmd_run(a) if a.cmd == "run" else cmd_controls(a)
    except Stop as e:
        print(f"[machine_check] 止めた: {e}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    sys.exit(main())
