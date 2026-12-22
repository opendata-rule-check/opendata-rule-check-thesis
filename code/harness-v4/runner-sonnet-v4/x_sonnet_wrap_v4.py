#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RX_BIN = Path.cwd() / "code/harness-v4/runner"
V4_DIR = Path.cwd() / "code/harness-v4/parts-v4"
SEND_E5 = Path.cwd() / "code/harness-v4/runner/send/send_e5.py"
if os.environ.get("X_V1_WRAPPER"):
    raise SystemExit("sn593 v4: X_V1_WRAPPER は使わない（v4 の包みは v1 の全部入りを読まない）")
if os.environ.get("X_EOUT") == "1":
    sys.path.insert(0, str(RX_BIN))
    import x_eout_patch
    x_eout_patch.install()
sys.path.insert(0, str(V4_DIR))
import rf229_smoke_v4

sp = rf229_smoke_v4.sp
NAMES = set(rf229_smoke_v4.NAMES)
_validate = sp.validate_conditions
VERSION = "sn593-sonnet-wrap-v4/1"

def validate_conditions(d: dict) -> dict:
    arms = d.get("arms") if isinstance(d, dict) else None
    if not isinstance(arms, list):
        return _validate(d)
    ours = [i for i, a in enumerate(arms) if isinstance(a, dict) and a.get("role") == "ref" and a.get("prompt") in NAMES]
    if not ours:
        return _validate(d)
    if len(ours) != len(arms) or len({a.get("prompt") for a in arms}) != 1:
        raise sp.Stop(4, "sn593 v4: v4 の Sonnet の腕は 1 つの条件に 1 つの指示だけ（ほかの腕と混ぜない）")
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
    spec = importlib.util.spec_from_file_location("send_e5_sn593v4", SEND_E5)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.main(argv[1:])

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
