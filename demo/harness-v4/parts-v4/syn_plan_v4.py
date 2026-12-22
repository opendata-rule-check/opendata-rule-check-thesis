"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import contextlib
import hashlib
import sys
from pathlib import Path

sys.dont_write_bytecode = True
V2_DIR = Path(__file__).resolve().parents[1] / "parts-v2"
sys.path.insert(0, str(V2_DIR))
import syn_plan_v2 as v2p

sp, lp = v2p.sp, v2p.lp
HERE = Path(__file__).resolve().parent
RULES_V4_PATH = HERE / "l3p-rules-v4.csv"
RULES_V4 = sp.load_l3p(RULES_V4_PATH)
PROMPT_V4, PROMPT_V4N = "L3P-r4", "L3P-r4n"
SUPPRESS_V2_ORIG = v2p.SUPPRESS_V2
ANCHOR_ID = 'ただし ID の列は行を一つに決める項目なので、ほかの行に ID があるのに空の行は挙げてください。'
TAIL = '確かでなければ挙げないでください。'
M1 = '必須の項目でも、値が無いときに空欄で残すのは決まり（行は消さずに空欄で残す）なので、それだけでは挙げないでください。ただし次の 2 つは、この文と別に上の決まりのとおり挙げてください: ID の列で、ほかの行に ID があるのに空の行／理由が書かれていない条件つきの項目の空欄（ほかの列に理由や特記事項が何も書かれていない空欄）。'
M2 = '「・」だけでは挙げないでください。同じ列のほかの値が「;」で区切られているのに、このセルだけ「・」で複数の値を並べているときだけ挙げ、直す値は「;」で区切ってください。'
OUT = '直す値を書けない指摘は、値を決めてはいけない場合（ID の空欄・読めない字など）に限ってください。同じ列の多くの行を同じ理由でまとめて挙げないでください。'

def suppress_v4(out: bool = True) -> str:
    s = SUPPRESS_V2_ORIG
    if s.count(ANCHOR_ID) != 1 or s.count(TAIL) != 1 or not s.endswith(TAIL):
        raise sp.Stop(4, "v2 の抑えの文の形が替わった（syn_plan_v2.py が変わった？）")
    s = s.replace(ANCHOR_ID, ANCHOR_ID + M1 + M2)
    if out:
        s = s[: -len(TAIL)] + OUT + TAIL
    return s

@contextlib.contextmanager
def rule_table_v4():
    orig = lp.rule_table
    base = v2p._base_v2(orig)
    lp.rule_table = lambda c, banchi=True: sp.l3p_table(c, RULES_V4, base)
    try:
        yield
    finally:
        lp.rule_table = orig

@contextlib.contextmanager
def as_v4(out: bool = True):
    old = (v2p.rule_table_v2, v2p.SUPPRESS_V2)
    v2p.rule_table_v2, v2p.SUPPRESS_V2 = rule_table_v4, suppress_v4(out)
    try:
        yield
    finally:
        v2p.rule_table_v2, v2p.SUPPRESS_V2 = old

def build_prompt_v4(c, out: bool = True) -> str:
    with rule_table_v4():
        p = lp.build_prompt(c, "L3R")
    if p.count(lp.SUPPRESS) != 1:
        raise sp.Stop(4, "抑えの文が v1 の指示に 1 回ではない（llm_plan.py が変わった？）")
    return p.replace(lp.SUPPRESS, suppress_v4(out))

def schema_v4(c) -> dict:
    with rule_table_v4():
        return lp.schema(c, "L3R")

def md5s() -> dict[str, str]:
    f = lambda p: hashlib.md5(Path(p).read_bytes()).hexdigest()
    return {"syn_plan_v4.py": f(__file__), "l3p-rules-v4.csv": f(RULES_V4_PATH), "syn_plan_v2.py": f(v2p.__file__),
            "l3p-rules-v2.csv": f(v2p.RULES_V2_PATH), "v1 syn_plan.py": f(sp.__file__), "v1 llm_plan.py": f(lp.__file__)}

if __name__ == "__main__":
    if sys.argv[1:] == ["md5"]:
        for k, v in md5s().items():
            print(f"{k}\t{v[:4]}-{v[4:8]}-{v[8:12]}-{v[12:16]}")
        sys.exit(0)
    print(__doc__)
    sys.exit(2)
