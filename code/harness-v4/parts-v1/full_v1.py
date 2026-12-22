"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import contextlib
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
SED = Path("code/harness-v4/research/investigations/"
           "2026-10-21-synthetic-eval-design/scripts")
sys.path.insert(0, str(SED))
import syn_plan as sp

lp = sp.lp
NAME = "L3P-full"
LABELS = ["直す", "決められない", "誤りではない"]
OUT_TAIL = ' のどれか"}]}'
_R: dict = {}

FROZEN = {"syn_plan.py": "2cf8-39d4-c4d2-9f64-b05a-2f90-5f47-b944", "llm_plan.py": "dc79-ae0a-9a97-065b-dcbf-3e71-ad92-f001",
          "l3p-rules.csv": "624a-c0ea-030e-8e57-4e9b-7566-7de3-9ed5", "rule_fix.py": "4dbe-e985-07b2-f185-eefb-712b-fe14-9e78"}
RULES_V1 = sp.load_l3p(sp.DEFAULT_L3P)

def frozen_ok() -> None:
    ""
    now = {"syn_plan.py": sp.SYN_PLAN_MD5, "llm_plan.py": sp.sc.md5_file(lp.__file__),
           "l3p-rules.csv": sp.sc.md5_file(sp.DEFAULT_L3P), "rule_fix.py": sp.sc.md5_file(sp.rf.__file__)}
    bad = [k for k, v in FROZEN.items() if now[k] != v.replace("-", "")]
    if bad:
        raise sp.Stop(4, "v1 の file が凍った版と違う: " + " ".join(bad))

@contextlib.contextmanager
def rule_table_v1():
    ""
    frozen_ok()
    with sp._rule_table_as(RULES_V1):
        yield

def r1_guard(p: Path) -> None:
    ""
    h = p.with_name(p.stem + ".head.json")
    head = json.loads(h.read_text(encoding="utf-8")) if h.exists() else {}
    if head.get("schema") != "syn-rule-out-head/1" or head.get("rule_fix_md5") != FROZEN["rule_fix.py"].replace("-", ""):
        raise sp.Stop(4, f"R の出力が R v1（凍った rule_fix.py）の物ではない（頭 {h.name}）")
    if head.get("out_md5") != sp.sc.md5_file(p):
        raise sp.Stop(4, "R の出力の md5 が頭の out_md5 と違う")
    if p.with_name(p.stem + ".suspect.jsonl").exists():
        raise sp.Stop(4, "R の出力の隣に疑いの一覧（.suspect.jsonl）が在る＝R v2 の出力")

def r_results() -> dict:
    if not _R:
        p = Path(os.environ["RF229_R_OUT"])
        r1_guard(p)
        for o in map(json.loads, p.read_text(encoding="utf-8").splitlines()):
            _R.setdefault(o["chunk_id"], {"rows": [], "sus": []})["rows"].append(o)
        sp_ = p.with_name(p.stem + ".suspect.jsonl")
        if sp_.exists():
            for s in map(json.loads, sp_.read_text(encoding="utf-8").splitlines()):
                _R.setdefault(s["chunk_id"], {"rows": [], "sus": []})["sus"].append(s)
    return _R

def r_section(chunk_id: str) -> str:
    r = r_results().get(chunk_id, {"rows": [], "sus": []})
    fixed = [o for o in r["rows"] if o["value"] is not None]
    und = [o for o in r["rows"] if o["value"] is None]
    pointed = {(o["row"], o["column"]) for o in r["rows"]}
    sus = [s for s in r["sus"] if (s["row"], s["column"]) not in pointed]
    out = ["", "型の検査（照合の道具と決まりどおりの置き換え）の結果:",
           "確定（型が決まりどおりに直した。答えなくてよい）:"]
    out += [f"- 行 {o['row']}・列「{o['column']}」→「{o['value']}」（{o['tool_code']}）" for o in fixed] or ["- なし"]
    out.append("決められない（型が決まりの違反を見つけたが、直す値を決められなかった）:")
    out += [f"- 行 {o['row']}・列「{o['column']}」（{o['tool_code']}）" for o in und] or ["- なし"]
    out.append("疑い（型が怪しいとみたが、決まりの違反とは決めていない）:")
    out += [f"- 行 {s['row']}・列「{s['column']}」（{s['reason']}）" for s in sus] or ["- なし"]
    out += ["(a) 「決められない」と「疑い」の各セルについて、r_answers に 1 件ずつ、answer を「直す」「決められない」「誤りではない」の"
            "どれかで答えてください。「直す」のときは fix に直した後の値を書いてください。",
            "(b) 型が指していないセルで、決まりに反する値があれば findings に挙げてください（型が指したセルと疑いのセルは findings に入れない）。",
            ""]
    return "\n".join(out)

def build_prompt_full(c) -> str:
    with rule_table_v1():
        p = lp.build_prompt(c, "L3R")
    if p.count(lp.SUPPRESS) != 1:
        raise sp.Stop(4, "抑えの文が v1 の指示に 1 回ではない")

    head, sep, tail = p.rpartition("\n出力は次の形の JSON だけ: ")
    if not sep or not tail.endswith(OUT_TAIL):
        raise sp.Stop(4, "出力の形の行が v1 の指示と違う（llm_plan.py が変わった？）")
    tail = tail[: -len("}")] + ', "r_answers": [{"row": 行の番号, "column": "列名", "answer": "' + " / ".join(LABELS) + \
        ' のどれか", "fix": "直した後の値（直すのときだけ）"}]}'
    return head + r_section(c.file) + sep + tail

def schema_full(c) -> dict:
    with rule_table_v1():
        s = lp.schema(c, "L3R")
    s["properties"]["r_answers"] = {"type": "array", "items": {
        "type": "object", "properties": {"row": {"type": "integer"}, "column": {"type": "string"},
                                         "answer": {"type": "string", "enum": LABELS}, "fix": {"type": "string"}},
        "required": ["row", "column", "answer"]}}
    s["required"] = list(s.get("required") or []) + ["r_answers"]
    return s
