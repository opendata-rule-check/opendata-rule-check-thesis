"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import syn_plan_v2 as v2p

sp, lp = v2p.sp, v2p.lp
NAME = "L3P-r2-full"
LABELS = ["直す", "決められない", "誤りではない"]
OUT_TAIL = ' のどれか"}]}'
_R: dict = {}

def r_results() -> dict:
    if not _R:
        p = Path(os.environ["RF229_R_OUT"])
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
    with v2p.rule_table_v2():
        p = lp.build_prompt(c, "L3R")
    if p.count(lp.SUPPRESS) != 1:
        raise sp.Stop(4, "抑えの文が v1 の指示に 1 回ではない")
    p = p.replace(lp.SUPPRESS, v2p.SUPPRESS_V2)
    head, sep, tail = p.rpartition("\n出力は次の形の JSON だけ: ")
    if not sep or not tail.endswith(OUT_TAIL):
        raise sp.Stop(4, "出力の形の行が v1 の指示と違う（llm_plan.py が変わった？）")
    tail = tail[: -len("}")] + ', "r_answers": [{"row": 行の番号, "column": "列名", "answer": "' + " / ".join(LABELS) + \
        ' のどれか", "fix": "直した後の値（直すのときだけ）"}]}'
    return head + r_section(c.file) + sep + tail

def schema_full(c) -> dict:
    with v2p.rule_table_v2():
        s = lp.schema(c, "L3R")
    s["properties"]["r_answers"] = {"type": "array", "items": {
        "type": "object", "properties": {"row": {"type": "integer"}, "column": {"type": "string"},
                                         "answer": {"type": "string", "enum": LABELS}, "fix": {"type": "string"}},
        "required": ["row", "column", "answer"]}}
    s["required"] = list(s.get("required") or []) + ["r_answers"]
    return s
