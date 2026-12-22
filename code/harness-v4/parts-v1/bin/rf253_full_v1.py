"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
V2_DIR = Path("code/harness-v4/parts-v2")
sys.path.insert(0, str(V2_DIR))
import combine_rk as rk

ANSWER_V = {"直す": "fix", "決められない": "undecided", "誤りではない": "not_error"}
UNREAD: Counter = Counter()

def content_obj(content) -> dict | None:
    ""
    if not isinstance(content, str):
        return None
    t = content.rsplit("</think>", 1)[-1].strip()
    s, e = t.find("{"), t.rfind("}")
    if s == -1 or e <= s:
        return None
    try:
        o = json.loads(t[s:e + 1])
    except json.JSONDecodeError:
        return None
    return o if isinstance(o, dict) else None

def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()

def read_jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

def write_jsonl(p: Path, rows: list[dict]) -> None:
    p.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8")

def suspects_of(rule_out: Path) -> list[dict]:
    sp = rule_out.with_name(rule_out.stem + ".suspect.jsonl")
    return read_jsonl(sp) if sp.exists() else []

def prep(chunks: Path, rule_out: Path, out: Path) -> int:
    rows = read_jsonl(rule_out)
    have = {(r["chunk_id"], r["row"], r["column"]) for r in rows}
    add = []
    for s in suspects_of(rule_out):
        k = (s["chunk_id"], s["row"], s["column"])
        if k in have:
            continue
        have.add(k)
        add.append({"chunk_id": s["chunk_id"], "row": s["row"], "column": s["column"], "tool_code": s["code"],
                    "value": None, "undecided": True, "schema": "syn-rule-out/1"})
    write_jsonl(out, rows + add)
    rh = json.loads(rule_out.with_name(rule_out.stem + ".head.json").read_text(encoding="utf-8"))
    head = {"schema": "rf229-ask-head/1", "from_rule_out_md5": md5(rule_out), "out_md5": md5(out),
            "chunks_md5": md5(chunks),

            "rule_fix_md5": rh.get("v2_md5"), "rules_md5": "v2:" + str(rh.get("v2_md5")) + "+v1:" + str(rh.get("v1_md5")),
            "note": "rule_fix_md5 は R v2（rule_fix_v2.py）の md5。疑いのセルを決められないの行として足した問う一覧"}
    out.with_name(out.stem + ".head.json").write_text(json.dumps(head, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("済（問う一覧と頭を書いた）")
    return 0

def read_cell_answers(runs: list[dict]) -> dict[tuple, tuple]:
    out = {}
    for rec in runs:
        spec = rec.get("spec") or {}
        k = (spec.get("chunk_id"), spec.get("row"), spec.get("column"))
        if None in k:
            continue
        kind = rec.get("answer_v") or ANSWER_V.get(rec.get("choice") or "")
        ok = kind in ("fix", "undecided", "not_error")
        fix = rec.get("fix") if kind == "fix" else None
        if kind == "fix" and not fix:
            kind = "undecided"
        out[k] = (ok, fix, kind)
    return out

def combine(rule_out: Path, runs_p: Path, out: Path) -> int:
    rows = read_jsonl(rule_out)
    ans = read_cell_answers(read_jsonl(runs_p))
    cells, n = rk.op_rl_rk(rows, ans, suspects_of(rule_out))
    code = {(r["chunk_id"], r["row"], r["column"]): r["tool_code"] for r in rows}
    sus = {(s["chunk_id"], s["row"], s["column"]): s["code"] for s in suspects_of(rule_out)}
    recs = [{"chunk_id": k[0], "row": k[1], "column": k[2], "tool_code": code.get(k) or sus.get(k, ""), "value": v,
             "undecided": v is None, "schema": "syn-rule-out/1"} for k, v in sorted(cells.items(), key=lambda x: str(x[0]))]
    write_jsonl(out, recs)
    kinds = Counter(v[2] for v in ans.values())
    print("済（組み合わせを書いた）・答えの種類の名:", sorted(kinds), "・数の種類の名:", sorted(n))
    return 0

def _v2():
    import importlib.util
    p = V2_DIR / "rule_fix_v2.py"
    spec = importlib.util.spec_from_file_location("rule_fix_v2", p)
    m = importlib.util.module_from_spec(spec)
    sys.modules["rule_fix_v2"] = m
    spec.loader.exec_module(m)
    return m

SED = Path("code/harness-v4/research/investigations/"
           "2026-10-21-synthetic-eval-design/scripts")
R1_MD5 = "e84d-75d8-0e42-ccd1-f15d-df21-b323-f3b9".replace("-", "")

def _r1(rule_out: Path):
    ""
    import importlib.util
    import types
    p = SED / "rule_fix.py"
    if md5(p) != R1_MD5:
        print("rf253: rule_fix.py が凍った R v1 と違う", file=sys.stderr)
        raise SystemExit(4)
    h = rule_out.with_name(rule_out.stem + ".head.json")
    head = json.loads(h.read_text(encoding="utf-8")) if h.exists() else {}
    if (head.get("schema") != "syn-rule-out-head/1" or head.get("rule_fix_md5") != R1_MD5 or head.get("out_md5") != md5(rule_out)
            or rule_out.with_name(rule_out.stem + ".suspect.jsonl").exists()):
        print(f"rf253: R の出力が R v1 の物ではない（頭 {h.name}・out_md5・疑いの一覧の有無を照らした）", file=sys.stderr)
        raise SystemExit(4)
    spec = importlib.util.spec_from_file_location("rule_fix", p)
    m = importlib.util.module_from_spec(spec)
    sys.modules["rule_fix"] = m
    spec.loader.exec_module(m)
    return types.SimpleNamespace(rf1=m, norm_exact=m.norm_exact, _items=lambda chunk, prof: [], EXTRA_CHECKS=())

BLANK_OK = ("recommended", "optional", "conditional")

def blank_allowed(v2, chunk: dict, prof: dict, j: int) -> bool:
    ""
    rf1 = v2.rf1
    cx = rf1._ctx(chunk, prof, 0, j)
    if not cx.item or "id" in cx.checks or cx.item.endswith("ID"):
        return False
    tbl = rf1.index().current.get(cx.family)
    it = next((x for x in (tbl.items if tbl else []) if x.name == cx.item), None)
    return bool(it) and it.requirement in BLANK_OK

def value_ok(v2, chunk: dict, i: int, j: int, v: str) -> bool:
    rf1 = v2.rf1
    if v.strip() == "":
        prof, _ = rf1.profile_rows(chunk, [list(r) for r in chunk["rows"]])
        return blank_allowed(v2, chunk, prof, j)
    rb = [list(r) for r in chunk["rows"]]
    rb[i][j] = ""
    rv = [list(r) for r in chunk["rows"]]
    rv[i][j] = v
    _, fb = rf1.profile_rows(chunk, rb)
    prof, fv = rf1.profile_rows(chunk, rv)
    cb, cv = rf1.flag_counts(fb), rf1.flag_counts(fv)
    col = v2.norm_exact(chunk["columns"][j])
    if any(n > cb.get((code, c), 0) for (code, c), n in cv.items() if c == col):
        return False
    ch2 = dict(chunk, rows=rv)
    items = v2._items(ch2, prof)
    return not any((x.i, x.j) == (i, j) for fn in v2.EXTRA_CHECKS for x in fn(ch2, items))

FIX_DECISIONS = ("確定", "1件ずつ選ぶ")

def read_l_findings(runs: list[dict], chunks: dict) -> dict[tuple, str | None]:
    ""
    out: dict = {}
    for rec in runs:
        spec = rec.get("spec") or {}
        cid = spec.get("chunk_id") or rec.get("chunk_id")
        ch = chunks.get(cid)
        if ch is None:
            continue
        fs = rec.get("findings")
        if fs is None:
            o = content_obj(rec.get("content"))
            fs = o.get("findings") if o else None
            if not isinstance(fs, list):
                UNREAD["findings"] += 1
                fs = []
        for f in fs or []:
            if not isinstance(f, dict):
                continue
            row, col = f.get("row"), f.get("column")
            if row not in ch["row_nos"] or col not in ch["columns"]:
                continue
            cands = f.get("candidates") or []
            v = cands[0] if f.get("decision") in FIX_DECISIONS and cands and isinstance(cands[0], str) else None
            out.setdefault((cid, row, col), v)
    return out

def read_r_answers(runs: list[dict]) -> dict[tuple, tuple]:
    ""
    out: dict = {}
    for rec in runs:
        cid = (rec.get("spec") or {}).get("chunk_id")
        o = content_obj(rec.get("content"))
        ra = o.get("r_answers") if o else None
        if not isinstance(ra, list):
            UNREAD["r_answers"] += 1
            ra = []
        for x in ra:
            if not isinstance(x, dict):
                continue
            kind = ANSWER_V.get(x.get("answer") or "")
            fix = x.get("fix") if kind == "fix" and isinstance(x.get("fix"), str) and x.get("fix") else None
            if kind == "fix" and fix is None:
                kind = "undecided"
            out.setdefault((cid, x.get("row"), x.get("column")), (kind is not None, fix, kind))
    return out

def s53(chunks_p: Path, rule_out: Path, cell_runs: Path | None, l_runs: Path, out: Path) -> int:
    v2 = _r1(rule_out)
    chunks = {json.loads(x)["chunk_id"]: json.loads(x) for x in chunks_p.read_text(encoding="utf-8").splitlines() if x}
    rows = read_jsonl(rule_out)
    sus = suspects_of(rule_out)
    lr = read_jsonl(l_runs)
    a = read_cell_answers(read_jsonl(cell_runs)) if cell_runs else read_r_answers(lr)
    b = read_l_findings(lr, chunks)
    sens = out.with_name(out.stem + ".sens-all.jsonl")
    expl = out.with_name(out.stem + ".sens-noterr.jsonl")
    for path, mode in ((out, "main"), (sens, "sens_all"), (expl, "sens_noterr")):
        recs, n = assemble(v2, chunks, rows, sus, a, b, mode)
        write_jsonl(path, recs)
        path.with_name(path.stem + ".counts.json").write_text(json.dumps(dict(n), ensure_ascii=False, indent=1) + "\n",
                                                              encoding="utf-8")
    un = f"読めない本 findings {UNREAD['findings']}・r_answers {UNREAD['r_answers']}"
    if UNREAD["findings"] or UNREAD["r_answers"]:
        print(f"rf232: {un}", file=sys.stderr)
    print(f"済（§5-3 の形で組んだ・主 {out.name}・登録の感度 {sens.name}・足した感度 {expl.name}）・{un}・数の種類の名:", sorted(n))
    return 0

def assemble(v2, chunks: dict, rows: list[dict], sus: list[dict], a: dict, b: dict, mode: str):
    ""
    if mode not in ("main", "sens_all", "sens_noterr"):
        raise ValueError(f"mode: {mode!r}")
    n: Counter = Counter()

    def checked(k, v):
        if v is None:
            return None
        ch = chunks[k[0]]
        ok = value_ok(v2, ch, ch["row_nos"].index(k[1]), ch["columns"].index(k[2]), v)
        n["value_kept" if ok else "value_dropped"] += 1
        return v if ok else None
    cells, code = {}, {}
    for r in rows:
        k = (r["chunk_id"], r["row"], r["column"])
        code[k] = r["tool_code"]
        if r["value"] is not None:
            cells[k] = r["value"]
            n["R_fixed_kept"] += 1
            continue
        got = a.get(k)
        cells[k] = checked(k, got[1]) if got and got[0] and got[2] == "fix" else None
        n["R_undecided_" + (got[2] if got and got[0] else "no_answer")] += 1
    for s in sus:
        k = (s["chunk_id"], s["row"], s["column"])
        if k in cells or k in code:
            continue
        code[k] = s["code"]
        got = a.get(k)
        kind = got[2] if got and got[0] else None
        if kind == "not_error" and mode != "sens_all":
            n["suspect_dropped_by_not_error"] += 1
            continue
        if kind is None and mode == "main":
            n["suspect_dropped_no_answer"] += 1
            continue
        cells[k] = checked(k, got[1]) if kind == "fix" else None
        n["suspect_" + (kind or "no_answer")] += 1
    for k, v in b.items():
        if k in code:
            continue
        code[k] = "L3P-r2"
        cells[k] = checked(k, v)
        n["b_added"] += 1
    recs = [{"chunk_id": k[0], "row": k[1], "column": k[2], "tool_code": code.get(k, ""), "value": v,
             "undecided": v is None, "schema": "syn-rule-out/1"} for k, v in sorted(cells.items(), key=lambda x: str(x[0]))]
    return recs, n

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("prep")
    a.add_argument("--chunks", type=Path, required=True)
    a.add_argument("--rule-out", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    a = sub.add_parser("combine")
    a.add_argument("--rule-out", type=Path, required=True)
    a.add_argument("--runs", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    a = sub.add_parser("s53")
    a.add_argument("--chunks", type=Path, required=True)
    a.add_argument("--rule-out", type=Path, required=True)
    a.add_argument("--cell-runs", type=Path, default=None, help="（旧）1 セルの問いの記録。無ければ --l-runs の r_answers")
    a.add_argument("--l-runs", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--r-version", choices=("v1",), default="v1",
                   help="R の版（この入口は v1 だけ。v2 は rf232 の rf229_full.py）")
    a = ap.parse_args()
    if a.cmd == "s53":
        return s53(a.chunks, a.rule_out, a.cell_runs, a.l_runs, a.out)
    if a.cmd == "prep":
        return prep(a.chunks, a.rule_out, a.out)
    return combine(a.rule_out, a.runs, a.out)

if __name__ == "__main__":
    sys.exit(main())
