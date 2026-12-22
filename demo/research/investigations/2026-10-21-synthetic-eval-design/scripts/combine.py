"""卒業研究のデモ・研究の部品（公開版）。"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import score as sc

COMBINE_VERSION = "syn-combine/1"
OPS = ("lr", "union", "inter", "rl")
ARM = {"lr": "L→R", "union": "R∪L", "inter": "R∩L", "rl": "R→L", "majority": "多数決"}

class Source:
    ""

    def __init__(self, rec: dict | None, chunk: dict, label: str):
        self.label = label
        self.meta = sc.run_meta(rec) if rec is not None else None
        self.unsettled = rec.get("unsettled") if rec is not None else None
        if rec is None:
            self.ok, self.why, self.cells = False, "missing", {}
            return
        self.ok, self.why = sc.measured(rec)
        srcs = rec.get("unmeasured_sources") or []
        kept, _, _ = sc.filter_findings(rec.get("findings") if self.ok else [], chunk)
        self.cells = {k: sc.proposed_fix(f) for k, f in kept.items()}
        if srcs:
            self.ok, self.why = False, "source:" + ",".join(map(str, srcs))

def _cell_value(chunk: dict, row: int, col: str) -> str:
    return chunk["rows"][chunk["row_nos"].index(row)][chunk["columns"].index(col)]

def _record(chunk: dict, cells: dict[tuple, str | None], arm: str, like: dict, srcs: list[Source],
            extra: dict | None = None) -> dict:
    meta = dict(like)
    meta["arm"] = arm
    bad = [s.label for s in srcs if not s.ok]
    cond = "|".join(str(meta.get(k, "-")) for k in sc.COND_FIELDS)
    rec = {"key": f"{COMBINE_VERSION}|{cond}|{chunk['chunk_id']}", "outcome": "ok",
           "findings": [{"row": r, "column": c, "value": _cell_value(chunk, r, c), "fix": v}
                        for (r, c), v in sorted(cells.items())],
           "syn": {**{k: meta.get(k, "-") for k in sc.COND_FIELDS}, "role": meta.get("role", "main"),
                   "chunk_id": chunk["chunk_id"],
                   "set": chunk["set"], "block": chunk.get("block")},
           "combine": {"version": COMBINE_VERSION, "sources": [s.label for s in srcs], **(extra or {})}}
    if bad:
        rec["unmeasured_sources"] = bad
    uns = [s.label for s in srcs if s.unsettled]
    if uns:
        rec["unsettled"] = "source:" + ",".join(uns)
    return rec

def _cell_chunk(r: dict):
    src = [r.get("syn") or {}, r.get("cell") or {}, r.get("spec") or {}]
    return next((d["chunk_id"] for d in src if d.get("chunk_id") is not None), None)

def _first_value(*vals: tuple[bool, str | None]) -> str | None:
    ""
    for pointed, v in vals:
        if pointed and v is not None:
            return v
    return None

def op_lr(chunk: dict, L: Source, checks: dict[tuple, bool]) -> tuple[dict, dict]:
    cells, n = {}, Counter()
    for k, v in L.cells.items():
        if v is not None:
            bad = checks.get((chunk["chunk_id"], k[0], k[1], v))
            if bad is None:
                n["unchecked"] += 1
            elif bad:
                n["dropped_value"] += 1
                v = None
        cells[k] = v
    return cells, dict(n)

def op_union(R: Source, L: Source) -> dict:
    return {k: _first_value((k in R.cells, R.cells.get(k)), (k in L.cells, L.cells.get(k)))
            for k in set(R.cells) | set(L.cells)}

def op_inter(R: Source, L: Source) -> dict:
    return {k: _first_value((True, R.cells[k]), (True, L.cells[k])) for k in set(R.cells) & set(L.cells)}

def op_rl(R: Source, cell_answers: dict[tuple, tuple], chunk_id: str, not_error: str = "drop") -> tuple[dict, dict]:
    ""
    if not_error not in ("drop", "keep"):
        raise ValueError(f"not_error は drop／keep: {not_error}")
    cells, n = {}, Counter()
    for k, v in R.cells.items():
        if v is None:
            got = cell_answers.get((chunk_id, k[0], k[1]))
            if got is None:
                n["no_cell_run"] += 1
            elif not got[0]:
                n["cell_unmeasured"] += 1
            elif got[2] == "not_error":
                n["llm_not_error"] += 1
                if not_error == "drop":
                    continue
            else:
                v = got[1]
                n["asked"] += 1
        cells[k] = v
    return cells, dict(n)

def rl_answers(R: Source, cell_answers: dict[tuple, tuple], chunk_id: str) -> list[dict]:
    ""
    out = []
    for (r, c), v in sorted(R.cells.items()):
        if v is not None:
            continue
        got = cell_answers.get((chunk_id, r, c))
        kind = "no_run" if got is None else ("unmeasured" if not got[0] else got[2])
        out.append({"row": r, "column": c, "answer": kind})
    return out

def op_majority(Ls: list[Source]) -> dict:
    k_all = len(Ls)
    votes: dict[tuple, list] = defaultdict(list)
    for s in Ls:
        for k, v in s.cells.items():
            votes[k].append(v)
    out = {}
    for k, vs in votes.items():
        if len(vs) * 2 > k_all:
            cnt = Counter(vs).most_common()
            out[k] = None if (len(cnt) > 1 and cnt[0][1] == cnt[1][1]) else cnt[0][0]
    return out

CHOICE_V = {"直す": "fix", "決められない": "undecided", "誤りではない": "not_error",
            "fix": "fix", "undecided": "undecided", "not_error": "not_error"}

def content_fix(content: str | None) -> str | None:
    ""
    t = content or ""
    t = (t.rsplit("</think>", 1)[1] if "</think>" in t else t).strip()
    s, e = t.find("{"), t.rfind("}")
    if s == -1 or e <= s:
        return None
    try:
        v = json.loads(t[s:e + 1]).get("fix")
    except (json.JSONDecodeError, AttributeError):
        return None
    return v if isinstance(v, str) else None

def read_cell_answers(recs: list[dict]) -> dict[tuple, tuple[bool, str | None, str]]:
    ""
    out: dict[tuple, tuple[bool, str | None, str]] = {}
    for r in recs:
        src = [r.get("syn") or {}, r.get("cell") or {}, r.get("spec") or {}]
        cid, row, col = (next((d[k] for d in src if d.get(k) is not None), None) for k in ("chunk_id", "row", "column"))
        if cid is None or row is None or col is None:
            raise ValueError(f"1 セルの問いの記録に塊・行・列が無い: key={r.get('key')}")
        key = (cid, int(row), col)
        if key in out:
            raise ValueError(f"1 セルの問いの記録が重なる: {key}")
        if r.get("outcome", "ok") != "ok":
            out[key] = (False, None, "undecided")
            continue
        if "answer_v" in r or "choice" in r:
            raw = r.get("answer_v") if r.get("answer_v") is not None else r.get("choice")
            if raw is None:
                out[key] = (False, None, "undecided")
                continue
            kind = CHOICE_V.get(raw)
            if kind is None:
                raise ValueError(f"1 セルの問いの答えが選択肢の外: {key} {raw}")
            if kind != "fix":
                out[key] = (True, None, kind)
                continue
            v = r["fix"] if "fix" in r else r["value"] if "value" in r else content_fix(r.get("content"))
            out[key] = (True, str(v), "fix") if v not in (None, "") else (True, None, "undecided")
            continue
        if "value" in r:
            v = None if r["value"] is None else str(r["value"])
            out[key] = (True, v, "fix" if v is not None else "undecided")
            continue
        fs = r.get("findings")
        if not isinstance(fs, list):
            out[key] = (False, None, "undecided")
            continue
        v = sc.proposed_fix(fs[0]) if fs else None
        out[key] = (True, v, "fix" if v is not None else "undecided")
    return out

def read_checks(recs: list[dict]) -> dict[tuple, bool]:
    out = {}
    for r in recs:
        if not isinstance(r.get("violates"), bool):
            raise ValueError(f"道具の判定は violates（真偽）が要る: {r}")
        out[(r["chunk_id"], int(r["row"]), r["column"], str(r["value"]))] = r["violates"]
    return out

def need_checks(chunks: list[dict], runs: list[dict]) -> list[dict]:
    ""
    by_c = {c["chunk_id"]: c for c in chunks}
    need = set()
    for rec in runs:
        m = sc.run_meta(rec)
        L = Source(rec, by_c[m["chunk_id"]], m["arm"])
        for (r, c), v in L.cells.items():
            if v is not None:
                need.add((m["chunk_id"], r, c, v))
    return [{"chunk_id": a, "row": b, "column": c, "value": d} for a, b, c, d in sorted(need)]

def combine(chunks: list[dict], l_runs: list[dict], rule_runs: list[dict] | None = None,
            cell_runs: list[dict] | None = None, checks: dict[tuple, bool] | None = None,
            ops: tuple = OPS, majority: list[list[str]] | None = None,
            rl_not_error: str = "drop") -> tuple[list[dict], dict]:
    ""
    by_c = {c["chunk_id"]: c for c in chunks}
    L: dict[tuple, dict] = {}
    for rec in l_runs:
        m = sc.run_meta(rec)
        if m["arm"] in ("R", "Z") or "combine" in rec:
            raise ValueError(f"LLM の記録でない物が混ざった: {rec.get('key')}")
        k = (sc.condition_key(m), m["chunk_id"])
        if k in L:
            raise ValueError(f"同じ条件で同じ塊の記録が 2 本ある: {k}")
        L[k] = rec
    R = {sc.run_meta(r)["chunk_id"]: r for r in (rule_runs or [])}
    checks = checks or {}
    out, stats = [], Counter()
    need_r = any(o in ops for o in ("union", "inter", "rl"))
    for (_c, cid), rec in sorted(L.items()):
        ch = by_c[cid]
        Ls = Source(rec, ch, "L")
        like = sc.run_meta(rec)
        Rs = Source(R.get(cid), ch, "R") if need_r else None
        if need_r and cid not in R:
            raise ValueError(f"型の腕の記録が無い塊: {cid}")
        if "lr" in ops:
            cells, n = op_lr(ch, Ls, checks)
            out.append(_record(ch, cells, ARM["lr"], like, [Ls], {"counts": n}))
            stats.update({f"lr_{k}": v for k, v in n.items()})
        if "union" in ops:
            out.append(_record(ch, op_union(Rs, Ls), ARM["union"], like, [Rs, Ls]))
        if "inter" in ops:
            out.append(_record(ch, op_inter(Rs, Ls), ARM["inter"], like, [Rs, Ls]))
    if "rl" in ops:

        by_cond: dict[str, list[dict]] = defaultdict(list)
        for r in cell_runs or []:
            by_cond[sc.condition_key(sc.run_meta(r))].append(r)
        for _cond, rs in sorted(by_cond.items()):
            ans = read_cell_answers(rs)
            uns_c = {_cell_chunk(r) for r in rs if r.get("unsettled")}
            like = dict(zip(sc.COND_FIELDS, _cond.split("|"), strict=True))
            for cid in sorted(R):
                ch = by_c[cid]
                Rs = Source(R[cid], ch, "R")
                cells, n = op_rl(Rs, ans, cid, rl_not_error)
                rec = _record(ch, cells, ARM["rl"], like, [Rs], {"counts": n, "not_error": rl_not_error,
                                                                 "rl_answers": rl_answers(Rs, ans, cid)})
                if n.get("cell_unmeasured"):
                    rec["unmeasured_sources"] = rec.get("unmeasured_sources", []) + ["cell"]
                if cid in uns_c:
                    rec["unsettled"] = ",".join(x for x in (rec.get("unsettled"), "source:cell") if x)
                if n.get("no_cell_run"):

                    rec["unsettled"] = ",".join(x for x in (rec.get("unsettled"), "source:cell-missing") if x)
                out.append(rec)
                stats.update({f"rl_{k}": v for k, v in n.items()})
    for group in majority or []:
        if len(group) < 3:
            raise ValueError(f"多数決は 3 つ以上の条件で: {group}")
        cids = sorted({cid for (c, cid) in L if c in group})
        metas = [dict(zip(sc.COND_FIELDS, c.split("|"), strict=True)) for c in group]
        like = {k: (metas[0][k] if all(m[k] == metas[0][k] for m in metas) else "mixed") for k in sc.COND_FIELDS}
        like["model"] = "+".join(sorted({m["model"] for m in metas}))
        for cid in cids:
            missing = [c for c in group if (c, cid) not in L]
            if missing:
                raise ValueError(f"多数決の条件の記録が塊 {cid} に無い: {missing}")
            ch = by_c[cid]
            srcs = [Source(L[(c, cid)], ch, c) for c in group]
            out.append(_record(ch, op_majority(srcs), ARM["majority"], like, srcs, {"group": list(group)}))
    stats["records"] = len(out)
    return out, dict(stats)

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="型と LLM の組み合わせ（LLM の時間 0）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("need-checks")
    n.add_argument("--chunks", required=True, type=Path)
    n.add_argument("--runs", nargs="+", required=True, type=Path)
    n.add_argument("--out", required=True, type=Path)
    r = sub.add_parser("run")
    r.add_argument("--chunks", required=True, type=Path)
    r.add_argument("--runs", nargs="+", required=True, type=Path)
    r.add_argument("--rule-out", type=Path)
    r.add_argument("--cell-runs", nargs="*", type=Path, default=[])
    r.add_argument("--checks", type=Path)
    r.add_argument("--ops", default=",".join(OPS))
    r.add_argument("--majority", action="append", default=[], help="条件の key を ; で区切る（3 つ以上）")
    r.add_argument("--rl-not-error", choices=("drop", "keep"), default="drop",
                   help="型→LLM で LLM が「誤りではない」と答えたセル（既定 drop＝指摘から外す）")
    r.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    chunks = sc.read_jsonl(a.chunks)
    runs = sc.final_records([x for p in a.runs for x in sc.read_jsonl(p)])
    if a.cmd == "need-checks":
        md5 = sc.write_jsonl(a.out, need_checks(chunks, runs))
        print(json.dumps({"version": COMBINE_VERSION, "out_md5": md5}, ensure_ascii=False))
        return 0
    ops = tuple(o for o in a.ops.split(",") if o)
    if set(ops) - set(OPS):
        print(f"ops は {OPS} から: {ops}", file=sys.stderr)
        return 2
    rule = sc.rule_records(sc.read_jsonl(a.rule_out), chunks) if a.rule_out else []
    if not rule and any(o in ops for o in ("union", "inter", "rl")):
        print("和・積・型→LLM には --rule-out が要る", file=sys.stderr)
        return 2
    if "lr" in ops and not a.checks:
        print("L→R には --checks（tool_checks.py の道具の判定）が要る", file=sys.stderr)
        return 2
    cells = sc.final_records([x for p in a.cell_runs for x in sc.read_jsonl(p)])
    checks = read_checks(sc.read_jsonl(a.checks)) if a.checks else {}
    if "lr" in ops:
        miss = [n for n in need_checks(chunks, runs) if (n["chunk_id"], n["row"], n["column"], n["value"]) not in checks]
        if miss:
            print(f"L→R の道具の判定が無い値が {len(miss)} ある（--checks が同じ --runs の need-checks から作られていない）。"
                  f"例: " + "・".join(f"{n['chunk_id']} 行 {n['row']} 列 {n['column']}" for n in miss[:3]), file=sys.stderr)
            return 2
    recs, stats = combine(chunks, runs, rule, cells, checks, ops, [g.split(";") for g in a.majority], a.rl_not_error)
    md5 = sc.write_jsonl(a.out, recs)
    meta = {"version": COMBINE_VERSION, "script_md5": sc.md5_file(Path(__file__)), "out_md5": md5,
            "inputs": {str(p): sc.md5_file(p) for p in [a.chunks, *a.runs, *a.cell_runs]
                       + ([a.rule_out] if a.rule_out else []) + ([a.checks] if a.checks else [])},
            "ops": list(ops), "majority": a.majority, "rl_not_error": a.rl_not_error, "stats": stats}
    Path(str(a.out) + ".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
