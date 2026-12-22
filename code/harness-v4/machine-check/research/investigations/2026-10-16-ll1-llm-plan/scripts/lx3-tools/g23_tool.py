"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import copy
import csv
import glob
import hashlib
import json
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

MO = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(MO / "opendata-survey" / "tools"), str(MO / "investigations" / "2026-10-16-ll1-llm-plan" / "scripts")]
from conformance import profile_files as PF, readers
from conformance.schema_index import SchemaIndex, norm_exact
import cell_plan
from g19_sample import _locate, _member

G19_OUT = MO / "opendata-survey" / "profiles" / "corpus-all" / "g19-20261016" / "g23-750"
VOCAB = ("F-VOCAB", "F-VOCAB-TEXT", "F-VOCAB-AMB")
UND = "決まらない"
COLS = ["sheet_id", "type", "item_id", "column", "status", "codes", "other_cols", "tool5", "tool2"]

def sha256_of(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def profile(index, e: dict, grid, meta) -> dict:
    ""
    orig = PF.read_grid
    PF.read_grid = lambda p, ext: (copy.deepcopy(grid), dict(meta))
    try:
        return PF.profile_one(index, e)
    finally:
        PF.read_grid = orig

def cell_codes(index, e: dict, path: Path, row: int, column: str, value: str | None = None,
               item: str | None = None) -> tuple[str, list[dict], list[str]]:
    ""
    grid, meta = readers.read_grid(str(path), os.path.splitext(str(path))[1].lower())
    if grid is None:
        return f"読めない: {meta.get('read_error')}", [], []
    r1 = profile(index, e, grid, meta)
    hr = r1.get("header_row")
    if hr is None:
        return "見出しが決まらない", [], []
    body = readers.split_body(grid, hr)
    header = [f"<col{i}>" for i in range(len(body["header"]))] if r1.get("header_masked") else [norm_exact(h) for h in body["header"]]
    if column not in header or not 1 <= row <= len(body["rows"]):
        return "列か行が見つからない", [], []
    ci, target = header.index(column), body["rows"][row - 1]
    got = next((c.get("item") for c in r1.get("columns") or [] if c.get("name") == column), None)
    if item is not None and got != item:
        return f"列の項目が記録と違う（{got}）", [], []
    if value is not None and str(target[ci] if ci < len(target) else "").strip() != str(value).strip():
        return "値が記録と違う", [], []
    j = next(k for k, r in enumerate(grid) if r is target)
    g2 = [list(r) for r in grid]
    g2[j][ci] = ""
    r2 = profile(index, e, g2, meta)
    c2 = {(i["code"], i["column"]): i["count"] for i in r2.get("issues") or []}
    down = [i for i in r1.get("issues") or [] if c2.get((i["code"], i["column"]), 0) < i["count"]]
    name = header[ci]
    return "ok", [i for i in down if i["column"] == name], sorted({f"{i['code']}@{i['column']}" for i in down if i["column"] != name})

def value_only_codes(index, q: dict, hints: list[str]) -> tuple[str, list[dict], list[str]]:
    ""
    names, vals = [], []
    for h, v in q.get("context") or []:
        if h not in names:
            names.append(h)
            vals.append(q["value"] if h == q["column"] else v)
    if q["column"] not in names:
        names.append(q["column"])
        vals.append(q["value"])
    with tempfile.TemporaryDirectory(prefix="g23val_") as td:
        tp = Path(td) / "value-only.csv"
        with open(tp, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([names, vals])
        e = {"source": "value-only", "abspath": str(tp), "path": q["path"], "lg_code": q.get("lg_code"),
             "lg_method": "manifest", "hints": hints, "sha256": None}
        st, codes, other = cell_codes(index, e, tp, 1, q["column"], q["value"], q.get("item"))
    return ("(c) 値だけ" if st == "ok" else f"(c) {st}"), codes, other

def map_answers(t: str, codes: list[dict]) -> tuple[str, str]:
    if t == "T1":
        cs = {i["code"] for i in codes if i["code"] in VOCAB}
        if cs & {"F-VOCAB-AMB", "F-VOCAB-TEXT"}:
            return f"{UND}:{'+'.join(sorted(cs))}", ("外す" if "F-VOCAB-AMB" in cs else "問題あり")
        return ("breach-map", "問題あり") if "F-VOCAB" in cs else ("ok", "問題なし")
    if t == "T2":
        return "ok", "問題なし"
    bad = [i["code"] for i in codes if i.get("kind") == "value_broken" or i.get("level") in ("violation", "deviation")]
    amb = [i["code"] for i in codes if i.get("level") == "ambiguous"]
    if bad or amb:
        return f"{UND}:{'+'.join(sorted(set(bad + amb)))}", ("問題あり" if bad else "外す")
    return "ok", "問題なし"

def manifest_std() -> dict[str, str]:
    out = {}
    for mf in sorted(glob.glob(str(MO / "opendata-survey" / "corpus" / "manifest" / "*.jsonl"))):
        for line in open(mf, encoding="utf-8"):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("path") and r.get("std_id"):
                out[r["path"]] = r["std_id"]
    return out

def answers(a) -> int:
    index, items, std = SchemaIndex(), cell_plan.g23_items(G19_OUT), manifest_std()
    roots = [Path(x) for x in a.roots]
    rows, st = [], Counter()
    with tempfile.TemporaryDirectory(prefix="g23tool_") as td:
        for n, (iid, q) in enumerate(items.items()):
            if a.limit and n >= a.limit:
                break
            parent, _, member = q["path"].partition("#")
            p = _locate(parent, roots)
            if p is not None and member:
                p = _member(p, member, td)
            if p is None:
                status, codes, other = "原本が無い", [], []
            elif sha256_of(p) != q["sha256"]:
                sid = std.get(parent)
                hints = index.family_of_hint(sid) if sid else ([q["family"]] if q.get("family") else [])
                status, codes, other = value_only_codes(index, q, hints)
                status = f"原本が変わった→{status}"
            else:
                sid = std.get(parent)
                hints = index.family_of_hint(sid) if sid else ([q["family"]] if q.get("family") else [])
                e = {"source": "corpus", "abspath": str(p), "path": q["path"], "lg_code": q.get("lg_code"), "lg_method": "manifest",
                     "hints": hints, "url": q.get("url"), "sha256": q["sha256"], "std_id": sid}
                try:
                    status, codes, other = cell_codes(index, e, p, int(q["row"]), q["column"], q.get("value"), q.get("item"))
                except Exception as ex:
                    status, codes, other = f"道具が落ちた: {type(ex).__name__}", [], []
            ok = status == "ok" or status.endswith("(c) 値だけ")
            t5, t2 = map_answers(q["type"], codes) if ok or q["type"] == "T2" else ("測れなかった", "測れなかった")
            st[status] += 1
            rows.append({"sheet_id": q["sheet_id"], "type": q["type"], "item_id": iid, "column": q["column"], "status": status,
                         "codes": ";".join(f"{i['code']}:{i.get('level')}:{i.get('kind')}" for i in codes),
                         "other_cols": ";".join(other), "tool5": t5, "tool2": t2})
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"問い {len(rows)}・状態 {dict(st)}")
    for t in ("T1", "T2", "T3"):
        x = [r for r in rows if r["type"] == t]
        print(f"{t}: 5択 {dict(Counter(r['tool5'].split(':')[0] for r in x))}・2値 {dict(Counter(r['tool2'] for r in x))}")
    return 0

BIN = {"T1": {"breach-map": "問題あり", "breach-none": "問題あり", "ok": "問題なし"},
       "T2": {"conflict": "問題あり", "notation": "問題なし", "ok": "問題なし"},
       "T3": {"garbled-known": "問題あり", "garbled-lost": "問題あり", "breach": "問題あり", "ok": "問題なし"}}

def score(a) -> int:
    rd = lambda p: list(csv.DictReader(open(p, encoding="utf-8", newline=""), delimiter="\t"))
    gold_rows = rd(a.gold)

    key = next((k for k in ("id", "sheet_id") if not gold_rows or k in gold_rows[0]), None)
    if key is None:
        raise SystemExit(f"正解の TSV に問いの番号の列（id か sheet_id）が無い: {a.gold}")
    gold = {g[key]: g for g in gold_rows}
    out, cnt = [], Counter()
    for r in rd(a.tool):
        g = gold.get(r["sheet_id"])
        t, sha, row, col = r["item_id"].split("|", 3)
        if not g:
            why = "正解の行が無い"
        elif not (g.get("type") == t and g.get("sha256", "")[:16] == sha and f"r{g.get('row')}" == row and g.get("column") == col):
            why = "セルが合わない"
        elif not g.get(a.gold_col):
            why = "未回答"
        elif g[a.gold_col] == "undecided":
            why = "正解が決められない"
        else:
            why = ""
        gv = g.get(a.gold_col, "") if g else ""
        c5 = "" if why or r["tool5"] in ("測れなかった",) or r["tool5"].startswith(UND) else str(r["tool5"] == gv)
        gb = BIN[t].get(gv, "") if not why else ""
        c2 = "" if why or not gb or r["tool2"] in ("外す", "測れなかった") else str(r["tool2"] == gb)
        out.append(dict(r, gold=gv, gold2=gb, excluded=why, correct5=c5, correct2=c2))
        cnt[(t, why or "使う")] += 1
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]), delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    print("外した問い:", {f"{k[0]}・{k[1]}": v for k, v in sorted(cnt.items())})
    for t in ("T1", "T2", "T3"):
        x = [o for o in out if o["type"] == t and not o["excluded"]]
        s5 = [o for o in x if o["correct5"]]
        s2 = [o for o in x if o["correct2"]]
        cm = Counter((o["tool2"], o["gold2"]) for o in s2)
        print(f"{t}（正解のある {len(x)} 問）: 5択 一致 {sum(o['correct5'] == 'True' for o in s5)}/{len(s5)}"
              f"（道具が写せない {sum(o['tool5'].startswith(UND) for o in x)}・測れなかった {sum(o['tool5'] == '測れなかった' for o in x)}）"
              f"／2値 一致 {sum(o['correct2'] == 'True' for o in s2)}/{len(s2)}（外した {len(x) - len(s2)}）"
              f"・道具×正解 {dict(cm)}" + ("　🔵 T2 は道具に規則が無い（全問「問題なし」と数えた場合）。除く場合は T1・T3 だけを見る" if t == "T2" else ""))
    return 0

def probe(a) -> int:
    index = SchemaIndex()
    e = {"source": "probe", "abspath": a.file, "path": a.file, "lg_code": None, "lg_method": None, "hints": a.hint or []}
    status, codes, other = cell_codes(index, e, Path(a.file), a.row, a.column)
    print(status, [(i["code"], i["column"], i.get("level"), i.get("kind")) for i in codes], other)
    return 0

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("answers")
    s.add_argument("--roots", nargs="+", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--limit", type=int, default=0)
    s = sub.add_parser("score")
    s.add_argument("--tool", required=True)
    s.add_argument("--gold", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--gold-col", default="first_choice", choices=["first_choice", "choice"])
    s = sub.add_parser("probe")
    s.add_argument("--file", required=True)
    s.add_argument("--row", type=int, required=True)
    s.add_argument("--column", required=True)
    s.add_argument("--hint", nargs="*")
    a = ap.parse_args(argv)
    return {"answers": answers, "score": score, "probe": probe}[a.cmd](a)

if __name__ == "__main__":
    sys.exit(main())
