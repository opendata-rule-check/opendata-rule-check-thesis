#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
_H = Path(__file__).resolve().parents[3]
_V4 = _H / "code/harness-v4/parts-v4"
_SCR = _H / "code/harness-v4/research/investigations/2026-10-21-synthetic-eval-design/scripts"
sys.path[:0] = [str(_V4), str(_SCR)]
import rf229_smoke_v4
import syn_qwen4_run

if rf229_smoke_v4.sp is not syn_qwen4_run.sp:
    sys.exit("止めた: 2 つの包みが別の syn_plan の module を見ている（差し替えが重ならない）")

if __name__ == "__main__":
    sys.exit(syn_qwen4_run.main())
