"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import syn_plan as sp
import cell_plan
import g19_sample as g19
import h0_probe as h0
import rule_fix as rf
import schema as sc
from conformance import checks
from conformance.schema_index import norm_exact

SYN_CELL_MD5 = sc.md5_file(__file__)
SCHEMA_CELL_PLAN = sp.SCHEMA_CELL_PLAN
PART = "RL5"
STAGE = "⑤相当"
LABELS = ["直す", "決められない", "誤りではない"]
ANSWER_V = {"直す": "fix", "決められない": "undecided", "誤りではない": "not_error"}
RULE_SETS = ("L3P", "L3R")
CTX_CHARS = 200
RULE_ID_RE = re.compile(r"[A-Z]{2,}(?:-[A-Z0-9]+)+")
Stop = sp.Stop

def _column_meta(d: dict, col: str) -> tuple[str, str | None, list[str]]:
    ""
    sp.register(d)
    prof = sp.lp.NEG_PROF[d["chunk_id"]]
    cc = next((x for x in prof["columns"] if x.get("name") == norm_exact(col)), {})
    return prof["dataset"]["family"], cc.get("item"), list(cc.get("checks") or [])

def code_rules(tool_code: str) -> list[dict]:
    ""
    rules = sp.lp._rules_csv()
    out = []
    for code in tool_code.split(";"):
        for rid in RULE_ID_RE.findall(checks.REG.get(code, ("", "", "", "", ""))[3]):
            if rid in rules and rid not in [x["id"] for x in out]:
                r = rules[rid]
                out.append({"id": rid, "text": f"{r['rule']}（{r['document']}）"})
    return out

def cell_rules(d: dict, col: str, tool_code: str, rule_set: str, l3p: list) -> list[dict]:
    fam, item, chk = _column_meta(d, col)
    base = g19.rule_texts(sp.lp.GUIDE, fam, item or "", chk, "T3") if item else []
    out = [{"id": r["id"], "text": r["text"]} for r in base]
    out += [r for r in code_rules(tool_code) if r["id"] not in {x["id"] for x in out}]
    if rule_set == "L3P":
        by_id, by_item = sp.l3p_index(l3p)
        order = {id(r): k for k, r in enumerate(l3p)}
        item_rid = (sp.lp._items(fam).get(item or "") or {}).get("rule_id")
        for x in out:
            hits = list(by_id.get(x["id"], []))
            if x["id"] == item_rid and item:
                hits += by_item.get((fam, item), []) + by_item.get(("*", item), [])
            hits = sorted({id(h): h for h in hits}.values(), key=lambda h: order[id(h)])
            if hits:
                x["text"] = sp.l3p_sentence(hits)
    return out

def make_item(d: dict, ro: dict, rule_set: str, l3p: list) -> dict:
    i = d["row_nos"].index(ro["row"])
    j = d["columns"].index(ro["column"])
    ctx = [[h, v[:CTX_CHARS]] for k, (h, v) in enumerate(zip(d["columns"], d["rows"][i], strict=True)) if k != j]
    return {"id": item_id(d["chunk_id"], ro["row"], ro["column"], rule_set), "chunk_id": d["chunk_id"], "row": ro["row"],
            "column": ro["column"], "value": d["rows"][i][j], "tool_code": ro["tool_code"], "context": ctx,
            "rules": cell_rules(d, ro["column"], ro["tool_code"], rule_set, l3p), "labels": list(LABELS),
            "rule_set": rule_set, "stage": STAGE}

def item_id(chunk_id: str, row: int, column: str, rule_set: str) -> str:
    return f"{chunk_id}|r{row}|{column}|{rule_set}"

def prompt(it: dict) -> str:
    ""
    lines = ["以下は、ある自治体が公開しているオープンデータの表の、1つのセルの値です（列名と、同じ行のほかの列を添えます）。",
             "照合の道具が、このセルの値は次の「決まり」に反するとしました。",
             f"問い: 列「{it['column']}」のこの値を、決まりに合う値に直してください。同じ行の値と決まりから直す値が1つに"
             "決まらないときは「決められない」、決まりに反していないときは「誤りではない」を選んでください。", "", "決まり:",
             *[f"[{r['id']}] {r['text']}" for r in it["rules"]], "",
             f"列: {it['column']}", f"値: {it['value']}", "同じ行:", *[f"{k}: {v}" for k, v in it["context"]], "",
             "答えは次の選択肢から1つ: " + " / ".join(f'"{x}"' for x in it["labels"]),
             '出力: {"answer": "<選択肢のどれか1つ>", "fix": "<直した値。決められない・誤りではないときは空の文字列>"} '
             "の形の JSON だけを出力してください。"]
    return "\n".join(lines)

def parse_fix(content: str) -> str | None:
    ""
    t = h0.final_text(content or "").strip()
    s, e = t.find("{"), t.rfind("}")
    if s == -1 or e <= s:
        return None
    try:
        v = json.loads(t[s:e + 1]).get("fix")
    except (json.JSONDecodeError, AttributeError):
        return None
    return v if isinstance(v, str) else None

_LAST: dict = {"fix": None}
_H0_PARSE_CHOICE = h0.parse_choice

def parse_choice_keep_fix(content: str) -> str | None:
    ""
    _LAST["fix"] = parse_fix(content)
    return _H0_PARSE_CHOICE(content)

def score(item: dict, choice: str | None) -> dict:
    ""
    fix = _LAST["fix"] if choice == "直す" and _LAST["fix"] else None
    return {"in_enum": choice in ANSWER_V, "answer_v": ANSWER_V.get(choice), "stage": STAGE, "fix": fix}

def validate_conditions(d: dict) -> dict:
    def bad(msg):
        raise Stop(4, f"条件（型→LLM）: {msg}")
    for k in ("name", "set", "arms"):
        if k not in d:
            bad(f"欄 {k} が無い")
    if not isinstance(d["name"], str) or not sp.NAME_RE.match(d["name"]):
        bad(f"name は英数字と - _ だけ: {d['name']!r}")
    if d["set"] not in sc.EVAL_SETS:
        bad(f"set は {sc.EVAL_SETS} のどれか")
    seed = d.get("seed", sp.DEFAULT_SEED)
    if not isinstance(seed, int) or isinstance(seed, bool):
        bad("seed は整数")
    if not isinstance(d["arms"], list) or not d["arms"]:
        bad("arms が空")
    arms, seen = [], set()
    for n, a in enumerate(d["arms"]):
        w = f"arms[{n}]"
        if not isinstance(a, dict) or set(a) - {"model", "think", "rules", "select", "note"}:
            bad(f"{w}: 欄が違う {a}")
        m = a.get("model")
        if not isinstance(m, str) or not m or "<" in m or ">" in m:
            bad(f"{w}: model が埋まっていない {m!r}")
        t = a.get("think", False)
        if not isinstance(t, bool) and t not in ("low", "medium", "high"):
            bad(f"{w}: think は true・false・low・medium・high")
        rs = a.get("rules", "L3P")
        if rs not in RULE_SETS:
            bad(f"{w}: rules は {RULE_SETS}")
        sel = a.get("select", True)
        if not isinstance(sel, bool):
            bad(f"{w}: select は真偽")
        key = (m, rs, sp.think_label(t))
        if key in seen:
            bad(f"{w}: 同じ腕が 2 つ {key}")
        seen.add(key)
        arms.append({"model": m, "think": t, "rules": rs, "select": sel, **({"note": a["note"]} if "note" in a else {})})
    models = list(dict.fromkeys(a["model"] for a in arms))
    order = d.get("model_order", models)
    if not isinstance(order, list) or sorted(order) != sorted(models) or len(set(order)) != len(order):
        bad(f"model_order は腕のモデルをちょうど 1 回ずつ: {order}")
    return {"name": d["name"], "set": d["set"], "seed": seed, "arms": arms, "model_order": order}

def run_key(name: str, set_name: str, model: str, it: dict, think) -> str:
    return "|".join(["syncell", name, set_name, model, sp.t_label(model), it["chunk_id"], f"r{it['row']}", it["column"], it["rule_set"],
                     f"think={sp.think_label(think)}"])

@dataclass(frozen=True)
class CellSpec:
    ""
    part: str
    item_id: str
    no_think: bool
    use_format: bool
    rep: int
    temp: float
    plan: str
    set: str
    chunk_id: str
    block: int | None
    row: int
    column: str
    tool_code: str
    model: str
    think: str
    rules: str
    select: bool
    stage: str
    prompt_md5: str
    seq: int
    plan_md5: str

    def key(self) -> str:
        return "|".join(["syncell", self.plan, self.set, self.model, sp.t_label(self.model), self.chunk_id, f"r{self.row}", self.column,
                         self.rules, f"think={self.think}"])

def _inputs(chunks_path: Path, rule_out_path: Path, set_name: str) -> tuple[dict[str, dict], list[dict], dict]:
    chunks = {c["chunk_id"]: c for c in sp._read_chunks(chunks_path) if c["set"] == set_name}
    if not chunks:
        raise Stop(4, f"組 {set_name} の塊が無い: {chunks_path}")
    rp = Path(rule_out_path)
    head_p = rf.stem_of(rp).with_name(rf.stem_of(rp).name + ".head.json")
    if not rp.exists() or not head_p.exists():
        raise Stop(4, f"型の腕の出力か頭のファイルが無い: {rp}")
    head = json.loads(head_p.read_text(encoding="utf-8"))
    if head.get("out_md5") != sc.md5_file(rp) or head.get("chunks_md5") != sc.md5_file(chunks_path):
        raise Stop(4, "型の腕の出力が頭のファイルと合わないか、別の塊のファイルで作られた")
    outs = [o for o in sc.read_jsonl(rp) if o["chunk_id"] in chunks and o["undecided"]]
    return chunks, outs, head

def make_plan(chunks_path: Path, rule_out_path: Path, cond_raw: dict, l3p_path: Path | None) -> dict:
    cond = validate_conditions(cond_raw)
    name, seed, set_name = cond["name"], cond["seed"], cond["set"]
    chunks, outs, head = _inputs(chunks_path, rule_out_path, set_name)
    if set_name == "Tp" and any(not isinstance(c.get("block"), int) for c in chunks.values()):
        raise Stop(4, "T′ の塊に区画（block）の無い物がある")
    need = any(a["rules"] == "L3P" for a in cond["arms"])
    l3p = sp.load_l3p(l3p_path or sp.DEFAULT_L3P) if need else []
    blocks = sorted({c.get("block") for c in chunks.values()}, key=sp._bkey)
    groups, runs = [], []
    for b in blocks:
        cells = [o for o in outs if chunks[o["chunk_id"]].get("block") == b]
        for m in cond["model_order"]:
            arms_m = [a for a in cond["arms"] if a["model"] == m]
            g = {"no": len(groups), "block": b, "model": m, "runner": "ollama", "n": len(cells) * len(arms_m)}
            order = list(cells)
            random.Random(sc.derive_seed(seed, name, "cells", b, m)).shuffle(order)
            for o in order:
                arms_c = list(arms_m)
                random.Random(sc.derive_seed(seed, name, o["chunk_id"], o["row"], o["column"], m)).shuffle(arms_c)
                for a in arms_c:
                    it = make_item(chunks[o["chunk_id"]], o, a["rules"], l3p)
                    runs.append({"seq": len(runs), "group": g["no"], "block": b, "chunk_id": o["chunk_id"], "row": o["row"],
                                 "column": o["column"], "tool_code": o["tool_code"], "item_id": it["id"], "model": m,
                                 "think": a["think"], "rules": a["rules"], "select": a["select"], "runner": "ollama",
                                 "prompt_md5": sc.md5_text(prompt(it)), "key": run_key(name, set_name, m, it, a["think"])})
            if g["n"]:
                groups.append(g)
    if len({r["key"] for r in runs}) != len(runs):
        raise Stop(4, "key が重なった（計画の作りの誤り）")
    plan = {"schema": SCHEMA_CELL_PLAN, "name": name, "store": f"syncell-{name}", "set": set_name, "seed": seed,
            "conditions": cond, "conditions_md5": sc.md5_text(sc.dumps(cond)), "stage": STAGE, "part": PART,
            "chunks_file": str(chunks_path), "chunks_md5": sc.md5_file(chunks_path),
            "rule_out_file": str(rule_out_path), "rule_out_md5": head["out_md5"], "rule_fix_md5": head["rule_fix_md5"],
            "rules_md5": head["rules_md5"], "n_cells": len(outs),
            "l3p_rules_file": str(l3p_path or sp.DEFAULT_L3P) if need else None,
            "l3p_rules_md5": sc.md5_file(l3p_path or sp.DEFAULT_L3P) if need else None,
            "md5": {"syn_cell.py": SYN_CELL_MD5, "h0_probe.py": sc.md5_file(Path(h0.__file__)),
                    "cell_plan.py": sc.md5_file(Path(cell_plan.__file__)), "g19_sample.py": sc.md5_file(Path(g19.__file__)),
                    "syn_plan.py": sp.SYN_PLAN_MD5},
            "sampling": {m: (sp.sampling_for(m) if sp.in_sampling_table(m) else None)
                         for m in sorted({a["model"] for a in cond["arms"]})},
            "sampling_md5": sp.sampling_md5(), "num_ctx": cell_plan.NUM_CTX, "num_predict": cell_plan.NUM_PREDICT,
            "groups": groups, "runs": runs,
            "gate_unknown_models": sorted({a["model"] for a in cond["arms"]} - set(sp.gate.MODEL_RESIDENT_GIB))}
    plan["plan_md5"] = sc.md5_text(sc.dumps(plan))
    return plan

def load_plan(p: Path) -> dict:
    return sp.load_plan(p, SCHEMA_CELL_PLAN)

def specs_of(plan: dict, runs: list[dict]) -> list[CellSpec]:
    return [CellSpec(PART, r["item_id"], r["think"] is False, True, 1, ((plan.get("sampling") or {}).get(r["model"]) or {}).get("temperature", 0.0), plan["name"], plan["set"], r["chunk_id"], r["block"],
                     r["row"], r["column"], r["tool_code"], r["model"], sp.think_label(r["think"]), r["rules"], r["select"],
                     STAGE, r["prompt_md5"], r["seq"], plan["plan_md5"]) for r in runs]

_STATE: dict = {}

def payload(spec: CellSpec, item: dict) -> dict:
    if spec.model != h0.MODEL:
        raise SystemExit(f"[syncell] 計画のモデル {spec.model} と LLM_MODEL {h0.MODEL} が違う")
    _LAST["fix"] = None
    text = prompt(item)
    if sc.md5_text(text) != spec.prompt_md5:
        raise SystemExit(f"[syncell] 1 セルの問いの文が計画の後に変わった: {spec.key()}")
    plan = _STATE["plan"]
    think = {"on": True, "off": False}.get(spec.think, spec.think)
    s = (plan.get("sampling") or {}).get(h0.MODEL)
    if s is None or s != sp.sampling_for(h0.MODEL):
        raise SystemExit(f"[syncell] 計画の生成の設定が表と違う（計画の後に表が替わった）: {h0.MODEL}")
    p = sp.client.native_chat_payload(h0.MODEL, text, s["temperature"], s["top_p"], plan["num_predict"], think)
    p["options"].update({k: s[k] for k in ("top_k", "min_p", "presence_penalty", "repeat_penalty")})
    p["options"]["num_ctx"] = plan["num_ctx"]
    p["options"]["seed"] = plan["seed"]
    p["format"] = cell_plan.schema(item)
    p["logprobs"] = True
    p["top_logprobs"] = h0.TOP_LOGPROBS
    h0.TEMPERATURE, h0.TOP_P = s["temperature"], s["top_p"]
    return p

def prepare(plan: dict, chunks_path: Path, rule_out_path: Path) -> dict[str, dict]:
    ""
    if sc.md5_file(chunks_path) != plan["chunks_md5"] or sc.md5_file(rule_out_path) != plan["rule_out_md5"]:
        raise Stop(4, "塊のファイルか型の腕の出力の md5 が計画と違う")
    l3p = []
    if plan["l3p_rules_file"]:
        if not Path(plan["l3p_rules_file"]).exists() or sc.md5_file(plan["l3p_rules_file"]) != plan["l3p_rules_md5"]:
            raise Stop(4, "確定ルールの表が無いか md5 が計画と違う")
        l3p = sp.load_l3p(plan["l3p_rules_file"])
    chunks, outs, _ = _inputs(chunks_path, rule_out_path, plan["set"])
    by = {(o["chunk_id"], o["row"], o["column"]): o for o in outs}
    items = {}
    for r in plan["runs"]:
        if r["item_id"] not in items:
            o = by.get((r["chunk_id"], r["row"], r["column"]))
            if o is None:
                raise Stop(4, f"計画のセルが型の腕の出力に無い: {r['item_id']}")
            items[r["item_id"]] = make_item(chunks[r["chunk_id"]], o, r["rules"], l3p)
    return items

def configure(plan: dict, specs: list[CellSpec]) -> None:
    ""
    _STATE["plan"] = plan
    h0.PLAN = plan["store"]
    h0.BUDGET_SEC = sp.BUDGET_SEC
    h0.payload = payload
    h0.score = score
    h0.parse_choice = parse_choice_keep_fix
    h0.run_specs = lambda _p: specs

def run(plan_path: Path, chunks_path: Path, rule_out_path: Path, out_dir: Path, deps, say=print,
        chunk_plan_path: Path | None = None) -> int:
    model = os.environ.get("LLM_MODEL")
    if not model or model != h0.MODEL:
        say(f"[syncell] LLM_MODEL が無いか h0_probe のモデルと違う（{model} / {h0.MODEL}）。何も送らない")
        return 12
    plan = load_plan(plan_path)
    plans = ([sp.load_plan(chunk_plan_path)] if chunk_plan_path else []) + [plan]
    items = prepare(plan, chunks_path, rule_out_path)
    ran, tried = False, {}
    while True:
        got = sp.next_group(plans, out_dir)
        if got is None:
            say(f"[{plan['store']}] 全部済んだ")
            return 0
        owner, nxt = got
        if owner is not plan or nxt["model"] != model:
            say(f"[{plan['store']}] 次の番は {owner['store']} の区画 {nxt['block']} のモデル {nxt['model']}。ここでは送らない")
            return 0 if ran else 12
        if tried.get(nxt["no"], 0) >= sp.passes():
            note = sp.unsettled_note(plan["store"], [r["key"] for r in plan["runs"] if r["group"] == nxt["no"]], out_dir)
            say(f"[{plan['store']}] まとまり {nxt['no']} に済まない本が残った（{note}）。人が見る")
            return 7
        tried[nxt["no"]] = tried.get(nxt["no"], 0) + 1
        rs = [r for r in plan["runs"] if r["group"] == nxt["no"]]
        configure(plan, specs_of(plan, rs))
        sp.varrun.Store(Path(out_dir), plan["store"]).event("syncell_group", group=nxt["no"], block=nxt["block"],
                                                           model=model, plan_md5=plan["plan_md5"])
        rc = h0.run_probe([items[i] for i in dict.fromkeys(r["item_id"] for r in rs)], Path(out_dir), deps, say)
        ran = True
        if rc != 0:
            return rc

def dry_run(plan: dict, chunks_path: Path, rule_out_path: Path, say=print) -> dict:
    items = prepare(plan, chunks_path, rule_out_path)
    runs = plan["runs"]
    remade = sum(sc.md5_text(prompt(items[r["item_id"]])) == r["prompt_md5"] for r in runs)
    bseq = [sp._bkey(r["block"]) for r in runs]
    out = {"plan_md5": plan["plan_md5"], "n": len(runs), "n_cells": plan["n_cells"],
           "keys_overlap": len(runs) - len({r["key"] for r in runs}), "prompts_remade_same": remade,
           "block_order_ok": bseq == sorted(bseq), "groups": [(g["no"], g["block"], g["model"], g["n"]) for g in plan["groups"]],
           "gate_unknown_models": plan["gate_unknown_models"]}
    say(json.dumps(out, ensure_ascii=False, indent=1))
    if runs:
        say("\n".join(prompt(items[runs[0]["item_id"]]).splitlines()[:6]))
    return out

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("plan")
    for k in ("--chunks", "--rule-out", "--conditions", "--out"):
        a.add_argument(k, required=True)
    a.add_argument("--l3p-rules", default=None)
    for cmd in ("dry-run", "run", "status"):
        a = sub.add_parser(cmd)
        a.add_argument("--plan", required=True)
        if cmd != "status":
            a.add_argument("--chunks", required=True)
            a.add_argument("--rule-out", required=True)
        if cmd in ("run", "status"):
            a.add_argument("--out-dir", default=str(sp.DEFAULT_OUT))
        if cmd == "run":
            a.add_argument("--chunk-plan", default=None, help="syn_plan.py の計画（区画の順を合わせる）")
            a.add_argument("--log-path", default=None)
            a.add_argument("--load-limit", type=float, default=None, help="cell_plan.py run と同じ")
            a.add_argument("--load-abort", type=float, default=None, help="cell_plan.py run と同じ")
            a.add_argument("--swap-step", type=int, default=0, help="cell_plan.py run と同じ")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "plan":
            cond = json.loads(Path(a.conditions).read_text(encoding="utf-8"))
            plan = make_plan(Path(a.chunks), Path(a.rule_out), cond, Path(a.l3p_rules) if a.l3p_rules else None)
            md5 = sp.write_plan(plan, Path(a.out))
            print(f"計画（型→LLM）{plan['name']}: セル {plan['n_cells']}・本数 {len(plan['runs'])}・plan_md5 {plan['plan_md5']}"
                  f"・ファイルの md5 {md5}・門に無いモデル {plan['gate_unknown_models']}")
            return 0
        plan = load_plan(Path(a.plan))
        if a.cmd == "dry-run":
            out = dry_run(plan, Path(a.chunks), Path(a.rule_out))
            return 0 if out["keys_overlap"] == 0 and out["prompts_remade_same"] == out["n"] and out["block_order_ok"] else 4
        if a.cmd == "status":
            print(json.dumps(sp.status(plan, Path(a.out_dir)), ensure_ascii=False, indent=1))
            return 0
        import ollama_log
        deps = sp.varrun.real_deps(a.log_path or ollama_log.DEFAULT_LOG)
        deps = cell_plan.relax_gates(deps, a.load_limit, a.load_abort, a.swap_step)
        return run(Path(a.plan), Path(a.chunks), Path(a.rule_out), Path(a.out_dir), deps,
                   chunk_plan_path=Path(a.chunk_plan) if a.chunk_plan else None)
    except Stop as e:
        print(f"止めた: {e}", file=sys.stderr)
        return e.rc

if __name__ == "__main__":
    sys.exit(main())
