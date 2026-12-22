"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v1"))
import full_v1

sp, lp = full_v1.sp, full_v1.lp
FULL = full_v1.NAME
FULL_V1 = FULL
sp.PROMPTS = tuple(sp.PROMPTS) + (FULL,)
sp.RULE_PROMPTS = tuple(sp.RULE_PROMPTS) + (FULL,)
sp.L3P_PROMPTS = tuple(sp.L3P_PROMPTS) + (FULL,)
_bp, _sf = sp.build_prompt, sp.schema_for

def build_prompt(c, prompt, rules=None):
    if prompt == FULL:
        return full_v1.build_prompt_full(c)
    return _bp(c, prompt, rules)

def schema_for(c, prompt, rules=None):
    if prompt == FULL:
        return full_v1.schema_full(c)
    return _sf(c, prompt, rules)

sp.build_prompt, sp.schema_for = build_prompt, schema_for

if __name__ == "__main__":
    sys.exit(sp.main(sys.argv[1:]))
