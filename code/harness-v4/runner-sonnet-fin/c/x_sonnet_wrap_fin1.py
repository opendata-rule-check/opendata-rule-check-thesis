#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

sys.dont_write_bytecode = True
VERSION = "tl1-sonnet-wrap-fin1/1"
ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = Path(__file__).resolve().parents[4] / ("code/harness-v4/research/investigations/"
                         "2026-10-21-synthetic-eval-design/scripts")
TARGETS = {Path.cwd() / "code/harness-v4/runner/x_sonnet_wrap.py", Path.cwd() / "code/harness-v4/runner-sonnet-v4/x_sonnet_wrap_v4.py"}

def install_s(sp) -> None:
    if getattr(sp, "X_TL1_S_COND", None):
        return
    orig = sp.validate_conditions

    def validate_conditions(d: dict) -> dict:
        arms = d.get("arms") if isinstance(d, dict) else None
        if (not isinstance(d, dict) or d.get("set") != "S" or not isinstance(arms, list) or not arms
                or any(not isinstance(a, dict) or a.get("role") != "ref" for a in arms)):
            return orig(d)
        out = orig({**d, "set": "Tp"})
        out["set"] = "S"
        return out

    validate_conditions.__wrapped__ = orig
    sp.validate_conditions = validate_conditions
    sp.X_TL1_S_COND = VERSION

def main(argv: list[str]) -> int:
    if len(argv) < 2 or not argv[0].endswith(".py"):
        print(__doc__, file=sys.stderr)
        return 2
    target = Path(argv[0]).resolve()
    if target not in {t.resolve() for t in TARGETS}:
        print(f"元の包みが知っている物でない: {target.name}", file=sys.stderr)
        return 4
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import syn_plan as sp
        install_s(sp)
    except Exception as e:
        print(f"組 S の包みが入れられない: {type(e).__name__}", file=sys.stderr)
        return 4
    sys.argv = [str(target), *argv[1:]]
    sys.path.insert(0, str(target.parent))
    try:
        runpy.run_path(str(target), run_name="__main__")
    except SystemExit as e:
        code = e.code
        return code if isinstance(code, int) else (0 if code is None else 1)
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
