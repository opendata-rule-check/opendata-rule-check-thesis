"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import syn_plan_v4 as v4p
import full_v4

sp, lp = v4p.sp, v4p.lp
NAMES = {v4p.PROMPT_V4: ("ro", True), v4p.PROMPT_V4N: ("ro", False),
         full_v4.NAME: ("full", True), full_v4.NAME_N: ("full", False)}
sp.PROMPTS = tuple(sp.PROMPTS) + tuple(NAMES)
sp.RULE_PROMPTS = tuple(sp.RULE_PROMPTS) + tuple(NAMES)
sp.L3P_PROMPTS = tuple(sp.L3P_PROMPTS) + tuple(NAMES)
_bp, _sf = sp.build_prompt, sp.schema_for

def build_prompt(c, prompt, rules=None):
    if prompt not in NAMES:
        return _bp(c, prompt, rules)
    kind, out = NAMES[prompt]
    return full_v4.build_prompt_full(c, out) if kind == "full" else v4p.build_prompt_v4(c, out)

def schema_for(c, prompt, rules=None):
    if prompt not in NAMES:
        return _sf(c, prompt, rules)
    kind, out = NAMES[prompt]
    return full_v4.schema_full(c, out) if kind == "full" else v4p.schema_v4(c)

sp.build_prompt, sp.schema_for = build_prompt, schema_for

if __name__ == "__main__":
    sys.exit(sp.main(sys.argv[1:]))
