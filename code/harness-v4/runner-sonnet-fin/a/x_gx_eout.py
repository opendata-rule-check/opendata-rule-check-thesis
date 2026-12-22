#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.dont_write_bytecode = True
VERSION = "fin-a-gx-eout/1"
RX_BIN = Path(__file__).resolve().parent.parent.Path.cwd() / "code/harness-v4/runner"
sys.path.insert(0, str(RX_BIN))
import x_gx_wrap as W
import x_eout_patch

gx_batch, gx = W.gx_batch, W.gx
EOUT, TP = "Eout", "Tp"
_ORIG_MAKE_PLAN = gx_batch.make_plan
_ORIG_LOAD = gx.load_repo

def _build(chunks_path: Path, chunks: list[dict], sp, seed: int, name: str, set_label: str) -> dict:
    ""
    def block_of(c: dict):
        return 0 if set_label == EOUT else c.get("block")

    if any(not isinstance(block_of(c), int) for c in chunks):
        raise gx_batch.Stop(4, "区画（block）の無い塊がある")
    runs = []
    for b in sorted({block_of(c) for c in chunks}):
        for c in [c for c in chunks if block_of(c) == b]:
            conds = list(gx_batch.CONDS)
            random.Random(sp.sc.derive_seed(seed, name, c["chunk_id"])).shuffle(conds)
            for cond in conds:
                p, table = gx.prompts(sp, c, cond, seed)
                runs.append({"i": len(runs), "block": b, "chunk_id": c["chunk_id"], "cond": cond,
                             "key": f"gx|{name}|{set_label}|{gx.MODEL}|{c['chunk_id']}|{cond}",
                             "prompt_md5": gx_batch.md5_text(p), "table_md5": gx_batch.md5_text(table)})
    here = Path(gx_batch.__file__).resolve().parent
    plan = {"schema": gx_batch.SCHEMA_PLAN, "name": name, "set": set_label, "seed": seed, "model": gx.MODEL, "effort": gx.EFFORT,
            "chunks_file": str(chunks_path), "chunks_md5": gx_batch.md5_file(chunks_path), "n_chunks": len(chunks),
            "blocks": sorted({block_of(c) for c in chunks}), "conds": list(gx_batch.CONDS),
            "suffix_md5": {"SUFFIX_FILE": gx_batch.md5_text(gx.SUFFIX_FILE), "SUFFIX_SELF": gx_batch.md5_text(gx.SUFFIX_SELF)},
            "caps": {"max_turns": gx.MAX_TURNS, "deadline_sec": gx.DEADLINE_SEC, "max_output_tokens": gx.MAX_OUTPUT_TOKENS,
                     "web_caps": gx.WEB_CAPS, "max_budget_usd": gx.MAX_BUDGET_USD},
            "blocklist_md5": {p.name: gx_batch.md5_file(p) for p in sorted((here / "blocklist").glob("*.txt"))},
            "script_md5": {"gx_run.py": gx_batch.md5_file(here / "gx_run.py"), "gx_batch.py": gx_batch.md5_file(here / "gx_batch.py")},
            "runs": runs}
    plan["plan_md5"] = gx_batch.md5_text(json.dumps({k: v for k, v in plan.items() if k != "plan_md5"}, ensure_ascii=False,
                                                    sort_keys=True))
    return plan

def make_plan_sets(chunks_path: Path, sp, seed: int, name: str) -> dict:
    allc = [c for c in sp.sc.read_chunks(chunks_path) if c.get("set") in (TP, EOUT)]
    sets = {c["set"] for c in allc}
    if sets == {EOUT}:
        return _build(chunks_path, allc, sp, seed, name, EOUT)
    if sets == {TP} or not sets:
        return _ORIG_MAKE_PLAN(chunks_path, sp, seed, name)
    raise gx_batch.Stop(4, "Tp と Eout の塊が 1 つの file に混ざっている")

def install() -> None:
    ""
    if getattr(gx_batch, "X_GX_EOUT", None):
        return
    cur_load = gx.load_repo

    def load_repo():
        sp = cur_load()
        x_eout_patch.install(sc=sp.sc, sp=sp)
        return sp

    gx.load_repo = load_repo
    gx_batch.make_plan = make_plan_sets
    gx_batch.X_GX_EOUT = VERSION

def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("plan", "run"):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        install()
    except Exception as e:
        print(f"E-out の包み（{VERSION}）が入れられない: {type(e).__name__}", file=sys.stderr)
        return 4
    return W.main(argv)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
