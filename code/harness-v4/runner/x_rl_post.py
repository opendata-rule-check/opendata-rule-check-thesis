#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

CHOICE_V = {"直す": "fix", "決められない": "undecided", "誤りではない": "not_error",
            "fix": "fix", "undecided": "undecided", "not_error": "not_error"}
MODEL_SIDE = ("ok", "length", "timeout")
VERSION = "rx262-rl-post/3"

def content_fix(content):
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

def final_per_cell(recs: list[dict]) -> tuple[list[dict], set]:
    ""
    by: dict[tuple, list[dict]] = {}
    for r in recs:
        sp = r.get("spec") or {}
        by.setdefault((sp.get("chunk_id"), int(sp.get("row")), sp.get("column")), []).append(r)
    out, unsettled = [], set()
    for k, xs in by.items():
        xs = [x for x in xs if not x.get("contaminated") and x.get("outcome") in MODEL_SIDE]
        ok = [x for x in xs if x.get("outcome") == "ok" and (x.get("answer_v") or x.get("choice")) is not None]
        if ok:
            out.append(ok[0])
        elif len(xs) >= 2:
            out.append(xs[-1])
        else:
            unsettled.add(k)
    return out, unsettled

def read_cell_answers(recs: list[dict]) -> dict[tuple, tuple]:
    out = {}
    for r in recs:
        sp = r.get("spec") or {}
        key = (sp["chunk_id"], int(sp["row"]), sp["column"])
        if r.get("outcome", "ok") != "ok":
            out[key] = (False, None, "undecided")
            continue
        raw = r.get("answer_v") if r.get("answer_v") is not None else r.get("choice")
        if raw is None:
            out[key] = (False, None, "undecided")
            continue
        kind = CHOICE_V.get(raw)
        if kind is None:
            raise ValueError("1 セルの問いの答えが選択肢の外")
        if kind != "fix":
            out[key] = (True, None, kind)
            continue
        v = r["fix"] if "fix" in r else r["value"] if "value" in r else content_fix(r.get("content"))
        out[key] = (True, str(v), "fix") if v not in (None, "") else (True, None, "undecided")
    return out

def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rule-out", required=True)
    ap.add_argument("--cells", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--chunks", required=True)
    ap.add_argument("--chunk-ids-out", required=True)
    ap.add_argument("--not-error", choices=("drop", "keep"), default="drop")
    a = ap.parse_args(argv)
    ro = [json.loads(x) for x in open(a.rule_out, encoding="utf-8") if x.strip()]
    cp = Path(a.cells)
    if not cp.exists():
        print("[rl-post] 1 セルの記録の file が無い（R→L の枠が済んでいない）。何も書かない", file=sys.stderr)
        return 2
    cells = [json.loads(x) for x in open(cp, encoding="utf-8") if x.strip()]
    fin, unsettled = final_per_cell(cells)
    ans = read_cell_answers(fin)
    ids_all = [json.loads(x)["chunk_id"] for x in open(a.chunks, encoding="utf-8") if x.strip()]
    if any(r["chunk_id"] not in set(ids_all) for r in ro):
        print("[rl-post] R の出力の塊が塊の一覧に無い", file=sys.stderr)
        return 2
    n = Counter()
    drop_c = set()
    for r in ro:
        k = (r["chunk_id"], int(r["row"]), r["column"])
        if r.get("undecided") and (k not in ans or k in unsettled):
            drop_c.add(r["chunk_id"])
            n["no_cell_run" if k not in ans and k not in unsettled else "cell_unsettled"] += 1
    unm_c: Counter = Counter()
    unm_cells: list = []
    out = []
    for r in ro:
        r = dict(r)
        if r["chunk_id"] in drop_c:
            continue
        if r.get("undecided"):
            got = ans.get((r["chunk_id"], int(r["row"]), r["column"]))
            if not got[0]:
                n["cell_unmeasured"] += 1
                unm_c[r["chunk_id"]] += 1
                unm_cells.append([r["chunk_id"], int(r["row"]), r["column"]])
            elif got[2] == "not_error":
                n["llm_not_error"] += 1
                if a.not_error == "drop":
                    continue
            elif got[1] is not None:
                r["value"], r["undecided"] = got[1], False
                n["asked_fix"] += 1
            else:
                n["asked_undecided"] += 1
        out.append(r)
    with open(a.out, "w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    Path(a.chunk_ids_out).write_text(json.dumps(sorted(c for c in ids_all if c not in drop_c), ensure_ascii=False) + "\n",
                                     encoding="utf-8")
    Path(a.out + ".unmeasured.json").write_text(json.dumps({"version": VERSION, "chunks": dict(sorted(unm_c.items())),
                                                            "cells": sorted(unm_cells)}, ensure_ascii=False) + "\n",
                                                encoding="utf-8")
    Path(a.out + ".unsettled.json").write_text(json.dumps({"version": VERSION, "chunks": sorted(drop_c)}, ensure_ascii=False) + "\n",
                                               encoding="utf-8")
    Path(a.out + ".counts.json").write_text(json.dumps({"version": VERSION, **n, "chunks_dropped_unsettled": len(drop_c)},
                                                       ensure_ascii=False), encoding="utf-8")
    return 0

if __name__ == "__main__":
    sys.exit(main())
