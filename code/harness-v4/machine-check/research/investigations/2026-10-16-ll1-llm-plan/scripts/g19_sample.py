"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import json
import math
import os
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

SEED = 20261017
TYPES = ("T1", "T2", "T3")
PER_TYPE = 90
QUESTIONS = 60
MIN_PER_KIND = 5
KIND_ORDER = ("都道府県", "政令市", "特別区", "市", "町", "村")
T3_CHECKS = ("id", "time", "date", "lgcode", "postal", "tel", "houjin")
ADDR = ("所在地_都道府県", "所在地_市区町村", "所在地_町字", "所在地_番地以下")
REN = "所在地_連結表記"
PRIVATE = re.compile(r"メール|FormURL|連絡先備考|備考|担当|URL|画像")

def source_group(r: dict) -> str:
    ""
    s = (r.get("source_id") or "").lower()
    u = (r.get("url") or "").lower()
    if "bodik" in s or "bodik" in u:
        return "BODIK"
    if "tokyo" in s and ("ckan" in s or "catalog" in s):
        return "東京都のカタログ"
    if "dataeye" in s or "dataeye" in u:
        return "dataeye"
    if s.startswith("ckan"):
        return "その他のカタログ"
    if s.startswith("html"):
        return "自治体などのHTML"
    return "その他"

def eligible_types(r: dict) -> dict[str, list[str]]:
    ""
    cols = [c for c in (r.get("columns") or []) if c.get("item") not in (None, "None")
            and c.get("level") not in ("unmatched", None) and (c.get("nonblank") or 0) > 0]
    slim = lambda c: {"name": c["name"], "item": c["item"], "checks": list(c.get("checks") or [])}
    out = {"T1": [slim(c) for c in cols if "vocab" in (c.get("checks") or [])],
           "T3": [slim(c) for c in cols if set(c.get("checks") or []) & set(T3_CHECKS)]}
    items = {c["item"] for c in cols}
    out["T2"] = [slim(c) for c in cols if c["item"] == REN] if REN in items and len(items & set(ADDR)) >= 2 else []
    return {k: v for k, v in out.items() if v}

SHA_RE = re.compile(r'"sha256": "([0-9a-f]{64})"')

def iter_profiles(patterns: list[str]):
    ""
    files = [f for g in patterns for f in sorted(glob.glob(g))]
    if not files:
        raise SystemExit(f"profile の記録が無い: {patterns}")
    for f in files:
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                m = SHA_RE.search(line)
                if not m:
                    continue
                if '"profiled"' not in line:
                    yield f, m.group(1), None
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    yield f, m.group(1), None
                    continue
                yield f, r.get("sha256") or m.group(1), r

def allocate(sizes: dict[str, int], n: int) -> dict[str, int]:
    ""
    w = {k: math.sqrt(v) for k, v in sizes.items() if v}
    base = {k: min(sizes[k], MIN_PER_KIND) for k in w}
    rest = n - sum(base.values())
    tot = sum(w.values())
    alloc = {k: base[k] + int(rest * w[k] / tot) for k in w}
    alloc = {k: min(v, sizes[k]) for k, v in alloc.items()}
    goal = min(n, sum(sizes.values()))
    while sum(alloc.values()) < goal:
        k = max((k for k in w if alloc[k] < sizes[k]), key=lambda k: w[k] / (alloc[k] + 1))
        alloc[k] += 1
    while sum(alloc.values()) > n:
        k = max(alloc, key=lambda k: alloc[k])
        alloc[k] -= 1
    return alloc

def systematic(rows: list[dict], n: int, rng: random.Random) -> list[dict]:
    ""
    if n >= len(rows):
        return list(rows)
    step = len(rows) / n
    u = rng.random() * step
    return [rows[int(u + i * step)] for i in range(n)]

def select(patterns: list[str], out: Path, per_type: int = PER_TYPE, seed: int = SEED) -> dict:
    seen, pop = set(), {t: [] for t in TYPES}
    stats = Counter()
    for src, s, r in iter_profiles(patterns):
        stats["records"] += 1
        if s in seen:
            stats["dup_sha256"] += 1
            continue
        seen.add(s)
        if r is None or r.get("status") != "profiled":
            stats["not_profiled"] += 1
            continue
        ds = r.get("dataset") or {}
        if ds.get("confidence") not in ("high", "medium"):
            stats["conf_low"] += 1
            continue
        if r.get("lg_kind") not in KIND_ORDER:
            stats["lg_unknown"] += 1
            continue
        stats["eligible_files"] += 1
        for t, cols in eligible_types(r).items():
            pop[t].append({"type": t, "sha256": s, "path": r.get("path"), "url": r.get("url") or "", "profile": src,
                           "lg_kind": r["lg_kind"], "lg_code": r.get("lg_code") or "", "lg": r.get("lg_name") or "",
                           "pref_code": r.get("pref_code") or "", "source_group": source_group(r),
                           "family": ds.get("family") or "", "header_row": r.get("header_row"),
                           "cols": cols, "n_rows": r.get("n_rows"), "n_cols": r.get("n_cols"), "ext": r.get("ext"),
                           "header_masked": bool(r.get("header_masked")), "source": r.get("source")})
    out.mkdir(parents=True, exist_ok=True)
    chosen, summary = [], {"stats": dict(stats), "types": {}}
    for i, t in enumerate(TYPES):
        rng = random.Random(seed * 10 + i)
        by_kind = defaultdict(list)
        for x in pop[t]:
            by_kind[x["lg_kind"]].append(x)
        sizes = {k: len(by_kind[k]) for k in KIND_ORDER}
        alloc = allocate(sizes, per_type)
        picked = []
        for k in KIND_ORDER:
            rows = sorted(by_kind[k], key=lambda x: (x["source_group"], x["family"], x["pref_code"], x["lg_code"], x["sha256"]))
            for x in systematic(rows, alloc.get(k, 0), rng):
                x["p_file"] = alloc[k] / sizes[k]
                picked.append(x)
        rng.shuffle(picked)
        for j, x in enumerate(picked, 1):
            x["priority"] = j
        chosen += picked
        summary["types"][t] = {"population": sizes, "alloc": alloc, "picked": len(picked),
                               "source_group": dict(Counter(x["source_group"] for x in picked)),
                               "family": dict(Counter(x["family"] for x in picked).most_common(12))}
    with open(out / "selection.jsonl", "w", encoding="utf-8") as f:
        for x in chosen:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    (out / "selection-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary

KAN = str.maketrans("一二三四五六七八九", "".join(str(i) for i in range(1, 10)))

def N(s: str) -> str:
    return re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", s or ""))

def addr_match(row: dict) -> bool:
    ""
    ren = N(row.get(REN, ""))
    parts = "".join(row.get(c, "") for c in ADDR + ("建物名等(方書)",))
    if not ren:
        return True
    return ren == N(parts) or ren == N("".join(row.get(c, "") for c in ADDR))

def shape(v: str) -> str:
    ""
    return re.sub(r"[A-Za-z]", "A", re.sub(r"[0-9]", "9", v.strip()))[:32]

def file_rng(sha: str, t: str, seed: int = SEED) -> random.Random:
    return random.Random(int(hashlib.sha256(f"{seed}:{t}:{sha}".encode()).hexdigest()[:16], 16))

def sha256_of(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def pick_cell(sel: dict, header: list[str], rows: list[list[str]]) -> dict | None:
    ""
    rng = file_rng(sel["sha256"], sel["type"])
    hidx = {h.strip(): i for i, h in enumerate(header) if h and h.strip() not in ("",)}
    get = lambda r, c: (r[hidx[c]] if c in hidx and hidx[c] < len(r) else "").strip()
    cols = {c["name"]: c for c in sel["cols"] if c["name"] in hidx}
    if not cols:
        return None
    col = rng.choice(sorted(cols))
    meta = cols[col]
    p = 1 / len(cols)
    t = sel["type"]
    if t == "T1":
        vals = sorted({get(r, col) for r in rows if get(r, col)})
        if not vals:
            return None
        v = rng.choice(vals)
        cand = [i for i, r in enumerate(rows) if get(r, col) == v]
        p *= 1 / len(vals)
        stratum = f"distinct={len(vals)}"
    elif t == "T3":
        shp = defaultdict(list)
        for i, r in enumerate(rows):
            if get(r, col):
                shp[shape(get(r, col))].append(i)
        if not shp:
            return None
        s = rng.choice(sorted(shp))
        cand = shp[s]
        p *= 1 / len(shp)
        stratum = f"shapes={len(shp)}"
    else:
        named = [{h: get(r, h) for h in hidx} for r in rows]
        idx = [i for i, d in enumerate(named) if d.get(REN)]
        if not idx:
            return None
        mis = [i for i in idx if not addr_match(named[i])]
        ok = [i for i in idx if addr_match(named[i])]
        if mis and ok:
            cand = mis if rng.random() < 0.5 else ok
            p_s = 0.5
        else:
            cand, p_s = (mis or ok), 1.0
        p = p_s
        stratum = ("不一致" if cand is mis else "一致") + f" mis={len(mis)} ok={len(ok)}"
    i = rng.choice(cand)
    p *= 1 / len(cand)
    r = rows[i]
    ctx_cols = [h for h in header if h and h.strip() in hidx and not PRIVATE.search(h)]
    if t == "T2":
        ctx_cols = [h for h in ctx_cols if h.strip() in ("名称",) + ADDR + (REN, "建物名等(方書)")]
    elif t == "T3" and any(k in col for k in ("時間", "時刻")):
        ctx_cols = [h for h in ctx_cols if h.strip() in ("名称", col, "利用可能曜日", "開始時間", "終了時間", "利用可能日時特記事項")]
    else:
        ctx_cols = [h for h in ctx_cols if h.strip() in ("名称", col)]
    return {"row": i + 1, "column": col, "item": meta["item"], "checks": meta["checks"], "value": get(r, col),
            "context": [[h.strip(), get(r, h.strip())[:200]] for h in ctx_cols],
            "p_cell": p, "stratum": stratum}

def _locate(path: str, roots: list[Path]) -> Path | None:
    for rt in roots:
        p = rt / path
        if p.exists():
            return p
    return None

def _member(zpath: Path, name: str, td: str) -> Path | None:
    ""
    import zipfile
    try:
        zf = zipfile.ZipFile(zpath)
    except Exception:
        return None
    for zi in zf.infolist():
        nm = zi.filename
        if not (zi.flag_bits & 0x800):
            try:
                nm = zi.filename.encode("cp437").decode("cp932")
            except (UnicodeEncodeError, UnicodeDecodeError):
                pass
        if nm == name:
            out = Path(td) / ("m_" + os.path.basename(name))[-120:]
            with zf.open(zi) as src, open(out, "wb") as dst:
                dst.write(src.read())
            return out
    return None

def read_like_profile(p: Path, sel: dict, readers, norm_exact) -> tuple[list[str], list[list[str]]] | str:
    ""
    grid, meta = readers.read_grid(str(p), sel.get("ext") or os.path.splitext(str(p))[1].lower())
    hr = sel.get("header_row")
    if grid is None or hr is None or hr >= len(grid):
        return f"表として読めない: {meta.get('read_error')}"
    body = readers.split_body(grid, hr)
    header = [norm_exact(h) for h in body["header"]]
    if sel.get("header_masked"):
        header = [f"<col{i}>" for i in range(len(header))]
    rows = body["rows"]
    if (sel.get("n_rows") is not None and len(rows) != sel["n_rows"]) or (sel.get("n_cols") is not None and len(header) != sel["n_cols"]):
        return f"読み方が記録と違う（行 {len(rows)}/{sel.get('n_rows')}・列 {len(header)}/{sel.get('n_cols')}）"
    return header, rows

def extract(out: Path, roots: list[Path] | Path) -> Counter:
    import tempfile
    sys.path.insert(0, os.getcwd())
    from conformance import readers
    from conformance.schema_index import norm_exact
    roots = [roots] if isinstance(roots, Path) else list(roots)
    sel = [json.loads(line) for line in open(out / "selection.jsonl", encoding="utf-8")]
    done = set()
    cp = out / "candidates.jsonl"
    if cp.exists():
        done = {(c["type"], c["sha256"]) for c in map(json.loads, open(cp, encoding="utf-8"))}
    st = Counter()
    with open(cp, "a", encoding="utf-8") as f, tempfile.TemporaryDirectory(prefix="g19_") as td:
        for s in sel:
            if (s["type"], s["sha256"]) in done:
                st["already"] += 1
                continue
            parent, _, member = s["path"].partition("#")
            p = _locate(parent, roots)
            if p is None:
                st["missing"] += 1
                continue
            rec = {k: s.get(k) for k in ("type", "sha256", "path", "url", "lg_kind", "lg_code", "lg", "pref_code",
                                         "source_group", "family", "priority", "p_file")}
            if member:
                p = _member(p, member, td)
            if p is None:
                rec["skip"] = "ZIP の中に無い"
            elif sha256_of(p) != s["sha256"]:
                rec["skip"] = "sha256 が記録と違う"
            else:
                got = read_like_profile(p, s, readers, norm_exact)
                if isinstance(got, str):
                    rec["skip"] = got
                else:
                    c = pick_cell(s, *got)
                    if c is None:
                        rec["skip"] = "対象の列に値が無い"
                    else:
                        rec.update(c)
            st["skip" if "skip" in rec else "ok"] += 1
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return st

def bundles(out: Path, members_glob: str, bundles_tsv: Path, idx750: Path | None) -> dict:
    ""
    import gzip
    import io
    sel = [json.loads(line) for line in open(out / "selection.jsonl", encoding="utf-8")]
    want = {s["path"].partition("#")[0] for s in sel if s.get("source") not in ("fixtures", "domain-expansion")}
    loc, bbytes = {}, {}
    for mf in sorted(glob.glob(members_glob)):
        b = os.path.basename(mf)[:-7]
        for row in csv.DictReader(io.TextIOWrapper(gzip.open(mf), encoding="utf-8"), delimiter="\t"):
            if row["path"] in want:
                loc.setdefault(row["path"], ("host-a", b))
    for row in csv.DictReader(open(bundles_tsv, encoding="utf-8"), delimiter="\t"):
        bbytes[row["bundle"].replace(".tar.zst", "")] = int(row["bytes"])
    if idx750:
        for mf in sorted(glob.glob(str(idx750 / "corpus" / "md-store" / "members" / "orig-*"))):
            b = os.path.basename(mf).split(".tsv")[0]
            op = gzip.open(mf, "rt", encoding="utf-8") if mf.endswith(".gz") else open(mf, encoding="utf-8")
            with op as fh:
                for row in csv.DictReader(fh, delimiter="\t"):
                    if row["path"] in want:
                        loc.setdefault(row["path"], ("750", b))
        bj = idx750 / "corpus" / "md-store" / "bundles.jsonl"
        if bj.exists():
            for line in open(bj, encoding="utf-8"):
                ev = json.loads(line)
                if ev.get("event") == "packed" and ev.get("kind") == "orig":
                    bbytes.setdefault(ev["bundle"].replace(".tar.zst", ""), ev["bytes"])
    need = defaultdict(lambda: {"files": 0, "where": ""})
    with open(out / "file-bundles.tsv", "w", encoding="utf-8") as w:
        w.write("type\tpath\tsha256\twhere\tbundle\n")
        for s in sel:
            parent = s["path"].partition("#")[0]
            where, b = ("local", "") if parent not in want else loc.get(parent, ("", ""))
            w.write(f"{s['type']}\t{s['path']}\t{s['sha256']}\t{where}\t{b}\n")
            if b:
                need[b]["files"] += 1
                need[b]["where"] = where
    with open(out / "bundles-needed.tsv", "w", encoding="utf-8") as w:
        w.write("bundle\twhere\tfiles\tbytes\n")
        for b, v in sorted(need.items()):
            w.write(f"{b}\t{v['where']}\t{v['files']}\t{bbytes.get(b, '')}\n")
    return {"files": len(sel), "local": sum(1 for s in sel if s["path"].partition("#")[0] not in want),
            "located": sum(1 for p in want if p in loc), "unlocated": sum(1 for p in want if p not in loc),
            "bundles": len(need), "bytes": sum(bbytes.get(b, 0) for b in need),
            "bytes_unknown": sum(1 for b in need if b not in bbytes)}

def questions(out: Path, n: int = QUESTIONS) -> list[dict]:
    ""
    cs = [json.loads(line) for line in open(out / "candidates.jsonl", encoding="utf-8")]
    qs = []
    for t in TYPES:
        ok = sorted((c for c in cs if c["type"] == t and "skip" not in c), key=lambda c: c["priority"])
        qs += ok[:n]
    return qs

def script_json(obj) -> str:
    ""
    s = json.dumps(obj, ensure_ascii=False)
    for ch, esc in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"), ("\u2028", "\\u2028"), ("\u2029", "\\u2029")):
        s = s.replace(ch, esc)
    return s

G19_CHOICES = {
    "T1": [{"v": "breach-map", "label": "反する・一覧の語（または空欄）に直せる（どれに当たるかをメモに）"},
           {"v": "breach-none", "label": "反する・一覧のどの語にも当たらない"},
           {"v": "ok", "label": "反しない"}, {"v": "undecided", "label": "決められない"}],
    "T2": [{"v": "conflict", "label": "食い違っている（壊れ）"}, {"v": "notation", "label": "書き方の違いだけ（壊れではない）"},
           {"v": "ok", "label": "食い違いは無い"}, {"v": "undecided", "label": "決められない"}],
    "T3": [{"v": "garbled-known", "label": "化けている・元の値が分かる"}, {"v": "garbled-lost", "label": "化けている・元の値は分からない"},
           {"v": "breach", "label": "化けてはいないが規則に反する"}, {"v": "ok", "label": "問題なし"},
           {"v": "undecided", "label": "決められない"}],
}
TYPE_LABEL = {"T1": "T1 統制語彙にない値", "T2": "T2 連結表記と分けた列の食い違い", "T3": "T3 表計算ソフトによる化け（番地以外）"}
REQ = {"required": "必須（◎）", "recommended": "推奨（○）", "optional": "任意（区分なし）", "conditional": "条件つき"}
KIND_RULES = {"vocab": ["DA-MSODS-COM-YESNO"], "time": ["DA-MSODS-COM-TIME", "DA-GIF-441-03"], "date": ["DA-MSODS-COM-DATE", "DA-GIF-441-01"],
              "id": ["DA-MSODS-COM-ID"], "lgcode": ["DA-MSODS-COM-ID-CODE"], "postal": ["DA-GIF-443-01"], "tel": ["DA-GIF-445-01"],
              "houjin": ["NTA-HOUJIN-01"]}
QUESTION = {"T1": "この値は「{col}」の決まり（語の一覧）に反するか。反するなら、どの語に当たるか。",
            "T2": "この行の「所在地_連結表記」と、分けた列（都道府県・市区町村・町字・番地以下・方書）は食い違っているか。",
            "T3": "この「{col}」の値は、表計算ソフトによって形が変わった（化けた）ものか。規則に反するか。"}

def rule_texts(guidelines: Path, family: str, item: str, checks: list[str], t: str) -> list[dict]:
    items, rules, vocab = {}, {}, defaultdict(list)
    meta = list(csv.DictReader(open(guidelines / "schemas" / "_datasets.csv", encoding="utf-8-sig")))
    for m in meta:
        if m["dataset_id"] == family:
            for r in csv.DictReader(open(guidelines / "schemas" / m["path"], encoding="utf-8-sig")):
                items[r["item_name"]] = r
    last_doc = ""
    for r in csv.DictReader(open(guidelines / "rules.csv", encoding="utf-8-sig")):
        if r["document"].startswith("同上"):
            r = dict(r, document=last_doc + r["document"][2:])
        else:
            last_doc = r["document"]
        rules[r["rule_id"]] = r
    for r in csv.DictReader(open(guidelines / "schemas" / "_vocabularies.csv", encoding="utf-8-sig")):
        vocab[r["vocab_key"]].append(r["value"])
    out = []
    want = [item] + (["所在地_町字", "所在地_番地以下"] if t == "T2" else [])
    for name in want:
        r = items.get(name)
        if not r:
            continue
        tx = f"{r['description']}　形式: {r['format_raw']}　区分: {REQ.get(r['requirement'], r['requirement'])}"
        if r.get("notes_cited"):
            tx += f"　{r['notes_cited']}"
        vr = r.get("vocabulary_ref") or ""
        if vocab.get(vr):
            tx += f"　語の一覧: {' / '.join(vocab[vr])}"
        elif vr.startswith("説明文の列挙"):
            tx += f"　語: {vr.split(':', 1)[1]}"
        out.append({"id": r["rule_id"], "text": tx, "src": r.get("source_cell", "")})
    ids = ["DA-GIF-442-03", "DA-GIF-442-04"] if t == "T2" else [x for k in checks for x in KIND_RULES.get(k, [])]
    if t == "T1" and not (items.get(item) or {}).get("pattern", "").startswith("^(有|無)"):
        ids = [x for x in ids if x != "DA-MSODS-COM-YESNO"]
    for rid in dict.fromkeys(ids):
        if rid in rules:
            r = rules[rid]
            out.append({"id": rid, "text": f"{r['rule']}（{r['document']}）", "src": f"{r['source_file']} {r['source_loc']}"})
    return out

def sheet(out: Path, html: Path, guidelines: Path, template: Path, n: int = QUESTIONS) -> Counter:
    qs = questions(out, n)
    items, cnt = [], Counter()
    for q in qs:
        cnt[q["type"]] += 1
        items.append({"id": f"{q['type']}-{cnt[q['type']]:03d}", "type": q["type"], "file": Path(q["path"]).name,
                      "row": q["row"], "column": q["column"], "value": q["value"], "context": q["context"],
                      "question": QUESTION[q["type"]].format(col=q["column"]),
                      "rules": rule_texts(guidelines, q["family"], q["item"], q["checks"], q["type"]),
                      "src": {k: q[k] for k in ("sha256", "lg_kind", "lg", "source_group", "family", "priority", "p_file", "p_cell", "stratum")}})
    data = {"sheet": "g19-gold", "title": "G19 の正解",
            "lead": f"全体から層別に選んだ {len(items)}問（{' '.join(f'{t} {cnt[t]}' for t in TYPES)}）。規則の文と値を見て答えを選んでください。ここで決めた答えが G19 の正解になります（照合の道具の判定は使いません）。",
            "choices": G19_CHOICES, "type_label": TYPE_LABEL, "items": items, "default_filter": "all"}
    t = template.read_text(encoding="utf-8")
    html.parent.mkdir(parents=True, exist_ok=True)
    html.write_text(t.replace("__TITLE__", data["title"]).replace("/*__DATA__*/null", script_json(data)), encoding="utf-8")
    return cnt

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("select")
    a1.add_argument("--profiles", nargs="+", required=True)
    a1.add_argument("--out", required=True)
    a1.add_argument("--per-type", type=int, default=PER_TYPE)
    a2 = sub.add_parser("extract")
    a2.add_argument("--out", required=True)
    a2.add_argument("--root", required=True, action="append", help="profile の path の根（repo の根・束の展開先。複数可）")
    a5 = sub.add_parser("bundles")
    a5.add_argument("--out", required=True)
    a5.add_argument("--members", default="../catalog/release-index/members/orig-*.tsv.gz")
    a5.add_argument("--bundles-tsv", default="../catalog/release-index/bundles.tsv")
    a5.add_argument("--idx750", default=None, help="Release の index-*-m750.tar.zst を展開した場所")
    a3 = sub.add_parser("count")
    a3.add_argument("--out", required=True)
    a4 = sub.add_parser("sheet")
    a4.add_argument("--out", required=True)
    a4.add_argument("--html", required=True)
    a4.add_argument("--guidelines", default="../guidelines", help="schemas/ と rules.csv の場所")
    a4.add_argument("--template", default=str(Path(__file__).with_name("sheet_template.html")))
    a = ap.parse_args(argv)
    out = Path(a.out)
    if a.cmd == "select":
        s = select(a.profiles, out, a.per_type)
        print(json.dumps(s, ensure_ascii=False, indent=1))
    elif a.cmd == "extract":
        print(dict(extract(out, [Path(x) for x in a.root])))
    elif a.cmd == "bundles":
        print(json.dumps(bundles(out, a.members, Path(a.bundles_tsv), Path(a.idx750) if a.idx750 else None), ensure_ascii=False))
    elif a.cmd == "sheet":
        print(dict(sheet(out, Path(a.html), Path(a.guidelines), Path(a.template))))
    else:
        qs = questions(out)
        print(dict(Counter(q["type"] for q in qs)))
    return 0

if __name__ == "__main__":
    sys.exit(main())
