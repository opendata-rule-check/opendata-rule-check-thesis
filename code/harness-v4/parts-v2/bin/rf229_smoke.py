"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v2"))
import syn_plan_v2 as v2p

import full_v2

sp, lp = v2p.sp, v2p.lp
NAME = v2p.PROMPT_V2
FULL = full_v2.NAME
sp.PROMPTS = tuple(sp.PROMPTS) + (NAME, FULL)
sp.RULE_PROMPTS = tuple(sp.RULE_PROMPTS) + (NAME, FULL)
sp.L3P_PROMPTS = tuple(sp.L3P_PROMPTS) + (NAME, FULL)
_bp, _sf = sp.build_prompt, sp.schema_for

def build_prompt(c, prompt, rules=None):
    if prompt == FULL:
        return full_v2.build_prompt_full(c)
    if prompt != NAME:
        return _bp(c, prompt, rules)
    with v2p.rule_table_v2():
        p = lp.build_prompt(c, "L3R")
    if p.count(lp.SUPPRESS) != 1:
        raise sp.Stop(4, "抑えの文が v1 の指示に 1 回ではない")
    return p.replace(lp.SUPPRESS, v2p.SUPPRESS_V2)

def schema_for(c, prompt, rules=None):
    if prompt == FULL:
        return full_v2.schema_full(c)
    if prompt != NAME:
        return _sf(c, prompt, rules)
    with v2p.rule_table_v2():
        return lp.schema(c, "L3R")

sp.build_prompt, sp.schema_for = build_prompt, schema_for

if __name__ == "__main__":
    sys.exit(sp.main(sys.argv[1:]))
