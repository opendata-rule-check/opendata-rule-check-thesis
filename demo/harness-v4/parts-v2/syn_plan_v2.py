"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import contextlib
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
SED = (Path(__file__).resolve().parents[1] / "research/investigations/"
           "2026-10-21-synthetic-eval-design/scripts")
sys.path.insert(0, str(SED))
import syn_plan as sp

lp = sp.lp
HERE = Path(__file__).resolve().parent
RULES_V2_PATH = HERE / "l3p-rules-v2.csv"
RULES_V2 = sp.load_l3p(RULES_V2_PATH)
PROMPT_V2 = "L3P-r2"

SUPPRESS_V2 = (
    "次の「決まり」に反する値だけを、1つずつ挙げてください。決まりに無いこと（分類の当否、好みの書き方など）では挙げないでください。"
    "ただし、同じ行のほかの列と食い違う値（団体コードと団体名、住所の連結表記と分けて書いた列、名称とそのカナ、合計と内訳、"
    "開始と終了の時刻）は、項目の説明に反するので挙げてください。"
    "任意・推奨の項目の空欄と、理由が書かれている条件つきの項目の空欄は挙げないでください。"
    "ただし ID の列は行を一つに決める項目なので、ほかの行に ID があるのに空の行は挙げてください。"
    "直した後の値の案が元の値と同じになるときは、decision を「確定」にせず「症状のみ」にしてください。"
    "確かでなければ挙げないでください。")
P4_RULE = ("MIC-STAT-1-5", "値の前後に余分な空白（全角の空白を含む）を入れない（スペースや改行で体裁を整えない）")
P5_ADD = "（例: 17:00 を 05:00 と書くのは 12 時間表記の取り違えで、24時間表記に反する）"

def _base_v2(orig):
    ""
    def f(c, banchi: bool = True):
        out = []
        for k, rid, t in orig(c, banchi=banchi):
            if rid == "DA-GIF-441-03":
                t = t.rstrip("。") + P5_ADD
            out.append((k, rid, t))
        cn = [int(m.group(1)) for k, _, _ in out for m in [re.fullmatch(r"C(\d+)", k)] if m]
        at = max((i for i, (k, _, _) in enumerate(out) if k.startswith("C")), default=len(out) - 1) + 1
        if P4_RULE[0] not in {rid for _, rid, _ in out}:
            out.insert(at, (f"C{(max(cn) if cn else 0) + 1}", P4_RULE[0], P4_RULE[1]))
        return out
    return f

@contextlib.contextmanager
def rule_table_v2():
    orig = lp.rule_table
    base = _base_v2(orig)
    lp.rule_table = lambda c, banchi=True: sp.l3p_table(c, RULES_V2, base)
    try:
        yield
    finally:
        lp.rule_table = orig

def _hb(d: dict):
    sp.register(d)
    return sp.hb_chunk(d, sp.DEFAULT_SEED)

def build_prompt_v2(d: dict) -> str:
    c = _hb(d)
    with rule_table_v2():
        p = lp.build_prompt(c, "L3R")
    if p.count(lp.SUPPRESS) != 1:
        raise sp.Stop(4, "抑えの文が v1 の指示に 1 回ではない（llm_plan.py が変わった？）")
    return p.replace(lp.SUPPRESS, SUPPRESS_V2)

def build_prompt_v1(d: dict) -> str:
    ""
    return sp.build_prompt(_hb(d), "L3P", sp.load_l3p(sp.DEFAULT_L3P))

def schema_v2(d: dict) -> dict:
    c = _hb(d)
    with rule_table_v2():
        return lp.schema(c, "L3R")

def md5s() -> dict[str, str]:
    return {"syn_plan_v2.py": sp.sc.md5_file(__file__), "l3p-rules-v2.csv": sp.sc.md5_file(RULES_V2_PATH),
            "v1 syn_plan.py": sp.SYN_PLAN_MD5, "v1 l3p-rules.csv": sp.sc.md5_file(sp.DEFAULT_L3P),
            "v1 llm_plan.py": sp.sc.md5_file(lp.__file__)}

if __name__ == "__main__":
    if sys.argv[1:] == ["md5"]:
        for k, v in md5s().items():
            print(f"{k}\t{v[:12]}")
        sys.exit(0)
    print(__doc__)
    sys.exit(2)
