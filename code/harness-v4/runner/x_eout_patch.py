#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import copy
import runpy
import sys
from pathlib import Path

VERSION = "rx254-eout-patch/1"
SCRIPTS = Path(__file__).resolve().parents[3] / ("code/harness-v4/research/investigations/"
                         "2026-10-21-synthetic-eval-design/scripts")
EOUT = "Eout"

NAMED = {"set": EOUT, "base_sha256": "none", "generator_md5": "none", "catalog_md5": "none", "origin": "none",
         "lg_code": "", "family": "", "row_start": 1}

EXTRA = {"schema": "syn-chunk/2", "base_id": "none", "book": "", "n_errors": 0, "n_decoys": 0, "seed": 0,
         "excluded_cells": [], "missing_items": [], "dropped_columns": [], "selection": "none", "partition": None,
         "block": None}
FIXED = {**NAMED, **EXTRA}

_DUMMY_SHA = "0" * 64
_DUMMY = {"set": "L", "base_sha256": _DUMMY_SHA, "lg_code": "000000", "base_id": f"000000_{_DUMMY_SHA[:12]}",
          "origin": "viol0", "generator_md5": "0" * 32, "catalog_md5": "0" * 32, "chunk_id": f"L-{_DUMMY_SHA[:12]}-00"}
_STATE = {"installed": False, "calls": 0}

def tool_form(shown: dict) -> dict:
    ""
    if shown.get("set") != EOUT:
        raise ValueError("E-out の塊ではない")
    d = {"chunk_id": shown["chunk_id"], "row_nos": list(shown["row_nos"]), "columns": list(shown["columns"]),
         "rows": [list(r) for r in shown["rows"]]}
    d.update(copy.deepcopy(FIXED))
    return d

def _check_fixed(d: dict, sc) -> None:
    w = d.get("chunk_id")
    for k, v in FIXED.items():
        if k not in d:
            raise sc.SchemaError(f"E-out の塊 {w}: 欄 {k} が無い（包み {VERSION}）")
        got = d[k]
        if got != v or type(got) is not type(v):
            raise sc.SchemaError(f"E-out の塊 {w}: 欄 {k} が包みの固定の字と違う（包み {VERSION}）")
    if not isinstance(w, str) or not w or "/" in w or w.startswith("."):
        raise sc.SchemaError(f"E-out の塊の id が file の名の形でない（包み {VERSION}）")

def install(sc=None, sp=None) -> None:
    ""
    if _STATE["installed"]:
        return
    if sc is None:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import schema as sc
    orig_vc = sc.validate_chunk

    def validate_chunk(d: dict) -> None:
        if not isinstance(d, dict) or d.get("set") != EOUT:
            return orig_vc(d)
        _STATE["calls"] += 1
        _check_fixed(d, sc)
        w = d.get("chunk_id")
        shown = copy.deepcopy(d)
        shown.update(_DUMMY)
        try:
            return orig_vc(shown)
        except sc.SchemaError as e:
            raise sc.SchemaError(str(e).replace(_DUMMY["chunk_id"], str(w)) + f"（包み {VERSION} の上の元の照らし）") from e

    validate_chunk.__wrapped__ = orig_vc
    sc.validate_chunk = validate_chunk
    sc.X_EOUT_PATCH = VERSION
    _STATE["installed"] = True
    if sp is not None:
        install_conditions(sp)

def install_conditions(sp) -> None:
    ""
    if getattr(sp, "X_EOUT_COND", None):
        return
    orig = sp.validate_conditions

    def validate_conditions(d: dict) -> dict:
        if not isinstance(d, dict) or d.get("set") != EOUT:
            return orig(d)
        out = orig({**d, "set": "Tp"})
        out["set"] = EOUT
        return out

    validate_conditions.__wrapped__ = orig
    sp.validate_conditions = validate_conditions
    sp.X_EOUT_COND = VERSION

def main(argv: list[str]) -> int:
    with_sp = bool(argv) and argv[0] == "--with-syn-plan"
    if with_sp:
        argv = argv[1:]
    if not argv or not argv[0].endswith(".py"):
        print(__doc__, file=sys.stderr)
        return 2
    script = Path(argv[0]).resolve()
    sys.argv = [str(script), *argv[1:]]
    try:
        install()
        if with_sp:
            import syn_plan as sp
            install_conditions(sp)
    except Exception as e:
        print(f"E-out の包みが入れられない: {type(e).__name__}", file=sys.stderr)
        return 4
    sys.path.insert(0, str(script.parent))
    try:
        runpy.run_path(str(script), run_name="__main__")
    except SystemExit as e:
        code = e.code
        return code if isinstance(code, int) else (0 if code is None else 1)
    return 0

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.exit(main(sys.argv[1:]))
