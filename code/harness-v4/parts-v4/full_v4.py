"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import syn_plan_v4 as v4p

import full_v2

NAME, NAME_N = "L3P-r4-full", "L3P-r4n-full"

def build_prompt_full(c, out: bool = True) -> str:
    with v4p.as_v4(out):
        return full_v2.build_prompt_full(c)

def schema_full(c, out: bool = True) -> dict:
    with v4p.as_v4(out):
        return full_v2.schema_full(c)
