#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, "code/harness-v4/parts-v2/bin")
if os.environ.get("X_EOUT") == "1":
    sys.path.insert(0, str(HERE))
    import x_eout_patch
    x_eout_patch.install()
import rf229_smoke

sp, FULL = rf229_smoke.sp, rf229_smoke.FULL
NAMES = {FULL, rf229_smoke.NAME}
V1 = os.environ.get("X_V1_WRAPPER")
if V1:
    _s = importlib.util.spec_from_file_location(Path(V1).stem, V1)
    _m = importlib.util.module_from_spec(_s)
    sys.modules[Path(V1).stem] = _m
    _s.loader.exec_module(_m)
    if getattr(_m, "sp", None) is not sp:
        raise SystemExit("全部入り v1 の包みの sp が rf229_smoke の sp と違う（同じ syn_plan に足す物でない）")
    NAMES.add(getattr(_m, "FULL_V1", "L3P-full"))
SEND_E5 = Path(__file__).resolve().parent.parent / "e5" / "send_e5.py"
_validate = sp.validate_conditions
VERSION = "rx254-sonnet-wrap/1"

def validate_conditions(d: dict) -> dict:
    arms = d.get("arms") if isinstance(d, dict) else None
    if not isinstance(arms, list):
        return _validate(d)
    ours = [i for i, a in enumerate(arms) if isinstance(a, dict) and a.get("role") == "ref" and a.get("prompt") in NAMES]
    if not ours:
        return _validate(d)
    if len(ours) != len(arms) or len({a.get("prompt") for a in arms}) != 1:
        raise sp.Stop(4, "rx254: 段階3 の Sonnet の腕は 1 つの条件に 1 つの指示だけ（ほかの腕と混ぜない）")
    name = arms[0]["prompt"]
    out = _validate({**d, "arms": [{**a, "prompt": "L3P"} for a in arms]})
    for a in out["arms"]:
        a["prompt"] = name
    return out

sp.validate_conditions = validate_conditions
if os.environ.get("X_EOUT") == "1":
    x_eout_patch.install_conditions(sp)

def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("syn", "send"):
        print(__doc__, file=sys.stderr)
        return 2
    if argv[0] == "syn":
        return sp.main(argv[1:])
    spec = importlib.util.spec_from_file_location("send_e5_rx254", SEND_E5)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.main(argv[1:])

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
