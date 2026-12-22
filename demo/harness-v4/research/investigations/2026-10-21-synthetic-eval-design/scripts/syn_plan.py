"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import contextlib
import csv
import json
import os
import random
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOD = HERE.parents[2]
LL1 = MOD / "investigations" / "2026-10-16-ll1-llm-plan" / "scripts"
HBD = MOD / "investigations" / "2026-10-05-llm-eval-design" / "scripts"
sys.path[:0] = [str(HERE), str(LL1), str(HBD), str(MOD / "opendata-survey" / "tools")]

import hb_trial as hb
import llm_plan as lp
import client
import gate
import run as varrun
varrun.RETRY_ONCE = True
import rule_fix as rf
import schema as sc
from conformance.schema_index import norm_exact

SYN_PLAN_MD5 = sc.md5_file(__file__)
SCHEMA_PLAN = "syn-plan/2"
SCHEMA_CELL_PLAN = "syn-cell-plan/1"
PROMPTS = ("L0", "L3R", "L3P", "L3P-v1", "L3P-v2")
RULE_PROMPTS = ("L3R", "L3P", "L3P-v1", "L3P-v2")
L3P_PROMPTS = ("L3P", "L3P-v1", "L3P-v2")
ROLES = ("main", "paraphrase", "ref")
RUNNERS = ("ollama", "agent-sdk")
DEFAULT_SEED = 20261021
DEFAULT_NUM_CTX = 24576
DEFAULT_OUT = Path(__file__).resolve().parents[4] / "not-bundled/runs"
DEFAULT_L3P = HERE.parent / "data" / "l3p-rules.csv"

SCHEMA_SAMPLING = "syn-sampling/1"
_SAMPLING_FAMILIES: list[tuple[tuple[str, ...], dict]] = [
    (("qwen3.5:", "qwen3.6:"),
     {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0.0, "presence_penalty": 1.5, "repeat_penalty": 1.0}),
    (("gemma4:", "gemma4-e4b-base:", "gemma4-e4b-lora"),
     {"temperature": 1.0, "top_p": 0.95, "top_k": 64, "min_p": 0.0, "presence_penalty": 0.0, "repeat_penalty": 1.0}),
    (("nemotron-3.5-lightning:",),
     {"temperature": 1.0, "top_p": 0.95, "top_k": 0, "min_p": 0.0, "presence_penalty": 0.0, "repeat_penalty": 1.0}),
    (("gpt-oss:",),
     {"temperature": 1.0, "top_p": 1.0, "top_k": 0, "min_p": 0.0, "presence_penalty": 0.0, "repeat_penalty": 1.0}),
]

def sampling_for(model: str) -> dict:
    ""
    hits = [dict(v) for heads, v in _SAMPLING_FAMILIES if model.startswith(heads)]
    if len(hits) != 1:
        raise SystemExit(f"[syn] 生成の設定の表に {model} が無い（または 2 つ当たる）: _SAMPLING_FAMILIES に足す")
    return hits[0]

def in_sampling_table(model: str) -> bool:
    return sum(1 for heads, _ in _SAMPLING_FAMILIES if model.startswith(heads)) == 1

def t_label(model: str) -> str:
    ""
    return f"t{sampling_for(model)['temperature']:g}" if in_sampling_table(model) else f"t{hb.TEMPERATURE:g}"

def sampling_md5() -> str:
    return sc.md5_text(sc.dumps({"schema": SCHEMA_SAMPLING, "families": [[list(h), v] for h, v in _SAMPLING_FAMILIES]}))
CTX = "E0"
BUDGET_SEC = 72 * 3600
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")
L3P_COLS = ("no", "target", "sentence", "basis", "source")

REF_CONDITIONS = {"safe_mode": True, "system_prompt": "全部の腕で同じ（この台本の指示の文だけを送る）", "tools": "",
                  "save_request_body": True, "thinking": "切れない（記録する）", "effort": "腕の effort の値（計画の runs に書いた値）",
                  "fallback_model": "指定しない（応答のモデル ID を毎回確かめ、違う回は記録して除く）"}
REF_SETS = ("Tp",)

ORIG_LEAD = "以下は、ある自治体が公開しているオープンデータの表の一部です（列名つき。先頭の「行」は行の番号）。"
ORIG_EMPTY = "おかしなところが無ければ findings を空の配列にしてください。"
ORIG_RULES = "\n決まり:\n"
ORIG_OUT = "出力は次の形の JSON だけ: "
PARAPHRASE: dict[str, list[tuple[str, str]]] = {
    "L3P-v1": [
        (ORIG_LEAD, "次に示すのは、地方公共団体がオープンデータとして公開している表から取り出した一部です。"
                    "列名つきで、先頭の列「行」は行の番号を表します。"),
        (lp.SUPPRESS, "下に並べた「決まり」に照らして反している値があれば、それだけを 1 件ずつ示してください。"
                      "決まりに書かれていない観点（地名と施設名が合っているか、分類が適切か、書き方の好みなど）では示さないでください。"
                      "任意・推奨の項目が空であること、条件つきの項目が理由つきで空であることは示さないでください。"
                      "確信が持てないものは示さないでください。"),
        (ORIG_EMPTY, "反している値が 1 つも無いときは、findings を空の配列にしてください。"),
        (ORIG_RULES, "\n決まりの一覧:\n"),
        (ORIG_OUT, "次の形の JSON だけを出力してください: "),
    ],
    "L3P-v2": [
        (ORIG_LEAD, "これから、ある市区町村などが公開したオープンデータの表の抜き出しを渡します"
                    "（列名を含みます。先頭の「行」の列は行の番号です）。"),
        (lp.SUPPRESS, "挙げてよいのは、次の「決まり」のどれかに反している値だけです。1 つの値ごとに分けて挙げてください。"
                      "決まりの外のこと（地名と施設名の対応・分類の正しさ・好みの表記など）を理由に挙げてはいけません。"
                      "任意・推奨の項目の空欄、および理由の書かれた条件つきの項目の空欄も挙げないでください。"
                      "確かでないときは挙げないでください。"),
        (ORIG_EMPTY, "該当する値が無い場合、findings は空の配列 [] にしてください。"),
        (ORIG_RULES, "\n決まり（番号つき）:\n"),
        (ORIG_OUT, "出力の形（JSON のみ）: "),
    ],
}

def paraphrase_md5() -> dict[str, str]:
    return {k: sc.md5_text(sc.dumps({"pairs": v})) for k, v in PARAPHRASE.items()}

class Stop(Exception):
    def __init__(self, rc: int, msg: str):
        super().__init__(msg)
        self.rc = rc

@dataclass(frozen=True)
class L3PRule:
    no: str
    target: str

    sentence: str
    basis: str
    source: str

def load_l3p(p: Path | str) -> list[L3PRule]:
    p = Path(p)
    if not p.exists():
        raise Stop(4, f"確定ルールの表が無い: {p}")
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows or any(k not in rows[0] for k in L3P_COLS):
        raise Stop(4, f"確定ルールの表の列が足りない（要る列 {L3P_COLS}）: {p}")
    out, seen = [], set()
    for n, r in enumerate(rows, 2):
        x = L3PRule(*[(r.get(k) or "").strip() for k in L3P_COLS])
        if not x.target or not x.sentence or not x.no:
            raise Stop(4, f"確定ルールの表 {n} 行: 件の番号・当たる所・文のどれかが空")
        if x.target.startswith("item:") and len(x.target.split(":")) != 3:
            raise Stop(4, f"確定ルールの表 {n} 行: item: の形は item:<様式 または *>:<項目名>")
        if x.target.startswith("none:") and not x.target[5:].strip():
            raise Stop(4, f"確定ルールの表 {n} 行: none: には理由を書く")
        if (x.no, x.target) in seen:
            raise Stop(4, f"確定ルールの表 {n} 行: 同じ件の番号と当たる所が重なる {x.no} {x.target}")
        seen.add((x.no, x.target))
        out.append(x)
    return out

def l3p_index(rules: list[L3PRule]) -> tuple[dict[str, list[L3PRule]], dict[tuple[str, str], list[L3PRule]]]:
    ""
    by_id: dict = {}
    by_item: dict = {}
    for r in rules:
        if r.target.startswith("item:"):
            by_item.setdefault(tuple(r.target.split(":")[1:]), []).append(r)
        elif not r.target.startswith("none:"):
            by_id.setdefault(r.target, []).append(r)
    return by_id, by_item

def l3p_sentence(hits: list[L3PRule]) -> str:
    ""
    return " ".join(h.sentence.rstrip("。") + "。" for h in hits)

_L3P: list[list[L3PRule]] = [[]]

def _r_items(c: hb.Chunk) -> dict[str, tuple[str, str, str]]:
    ""
    prof = lp._profile(c.file)
    fam = (prof.get("dataset") or {}).get("family") or ""
    items = lp._items(fam)
    cols = {cc["name"]: cc for cc in prof.get("columns") or []}
    out = {}
    for h in c.header:
        it = items.get((cols.get(norm_exact(h)) or {}).get("item") or "")
        if it:
            out[it["rule_id"]] = (fam, it["item_name"], h, it)
    return out

def _l3p_entries(c: hb.Chunk, rules: list[L3PRule], base_fn=None) -> list[tuple[str, str, str, str | None]]:
    ""
    base = (base_fn or lp.rule_table)(c, banchi=False)
    ritems = _r_items(c)
    by_id, by_item = l3p_index(rules)
    order = {id(r): k for k, r in enumerate(rules)}
    out = []
    for k, rid, text in base:
        hits = list(by_id.get(rid, []))
        if k.startswith("R") and rid in ritems:
            fam, name, _h, _it = ritems[rid]
            hits += by_item.get((fam, name), []) + by_item.get(("*", name), [])
        hits = sorted({id(h): h for h in hits}.values(), key=lambda h: order[id(h)])
        if not hits:
            out.append((k, rid, text, None))
            continue
        s = l3p_sentence(hits)
        if k.startswith("R") and rid in ritems:
            _fam, _name, h, it = ritems[rid]
            text = f"列「{h}」: {s}{lp.REQ.get(it['requirement'], it['requirement'])}"
        else:
            text = s
        out.append((k, rid, text, ";".join(dict.fromkeys(h.no for h in hits))))
    return out

def l3p_table(c: hb.Chunk, rules: list[L3PRule], base_fn=None) -> list[tuple[str, str, str]]:
    return [(k, rid, t) for k, rid, t, _ in _l3p_entries(c, rules, base_fn)]

def l3p_hits(c: hb.Chunk, rules: list[L3PRule]) -> list[str]:
    ""
    return list(dict.fromkeys(x for *_, no in _l3p_entries(c, rules) if no for x in no.split(";")))

@contextlib.contextmanager
def _rule_table_as(rules: list[L3PRule]):
    ""
    orig = lp.rule_table
    lp.rule_table = lambda c, banchi=True: l3p_table(c, rules, orig)
    try:
        yield
    finally:
        lp.rule_table = orig

def hb_chunk(d: dict, seed: int) -> hb.Chunk:
    ""
    order = random.Random(sc.derive_seed(seed, "order", d["chunk_id"])).sample(hb.DECISIONS, len(hb.DECISIONS))
    return hb.Chunk(d["chunk_id"], d["row_start"], list(d["columns"]), [list(r) for r in d["rows"]], list(d["row_nos"]),
                    {}, order)

def register(d: dict) -> None:
    ""
    if d["chunk_id"] in lp.NEG_PROF:
        return
    prof, _ = rf.profile_rows(d, [[""] * len(d["columns"])])
    lp.NEG_PROF[d["chunk_id"]] = {"dataset": {"family": (prof.get("dataset") or {}).get("family") or d["family"]},
                                  "columns": [{"name": x.get("name"), "item": x.get("item"), "checks": x.get("checks") or []}
                                              for x in prof.get("columns") or []]}

def build_prompt(c: hb.Chunk, prompt: str, rules: list[L3PRule] | None = None) -> str:
    if prompt == "L0":
        return lp.build_prompt(c, "L0")
    if prompt == "L3R":
        return lp.build_prompt(c, "L3R")
    if prompt not in L3P_PROMPTS:
        raise Stop(4, f"指示の段が無い: {prompt}")
    if rules is None:
        rules = _L3P[0]
    with _rule_table_as(rules):
        p = lp.build_prompt(c, "L3R")
    for orig, new in PARAPHRASE.get(prompt, []):
        if p.count(orig) != 1:
            raise Stop(4, f"言い換えの元の文が L3P の指示に 1 回ではない（llm_plan.py が変わった？）: {orig[:20]}…")
        p = p.replace(orig, new)
    return p

def schema_for(c: hb.Chunk, prompt: str, rules: list[L3PRule] | None = None) -> dict:
    if prompt == "L0":
        return lp.schema(c, "L0")
    if prompt == "L3R":
        return lp.schema(c, "L3R")
    with _rule_table_as(_L3P[0] if rules is None else rules):
        return lp.schema(c, "L3R")

def rule_lines(prompt_text: str) -> list[str]:
    return [ln for ln in prompt_text.splitlines() if re.match(r"^\[(R|C|B)\d+\] ", ln)]

def think_label(t) -> str:
    return {True: "on", False: "off"}.get(t, str(t))

def validate_conditions(d: dict) -> dict:
    ""
    def bad(msg):
        raise Stop(4, f"条件: {msg}")
    for k in ("name", "set", "arms"):
        if k not in d:
            bad(f"欄 {k} が無い")
    if not isinstance(d["name"], str) or not NAME_RE.match(d["name"]):
        bad(f"name は英数字と - _ だけ: {d['name']!r}")
    if d["set"] not in sc.EVAL_SETS:
        bad(f"set は {sc.EVAL_SETS} のどれか: {d['set']!r}")
    seed, ctx = d.get("seed", DEFAULT_SEED), d.get("num_ctx", DEFAULT_NUM_CTX)
    if not isinstance(seed, int) or isinstance(seed, bool) or not isinstance(ctx, int) or isinstance(ctx, bool) or ctx <= 0:
        bad("seed・num_ctx は整数")
    if not isinstance(d["arms"], list) or not d["arms"]:
        bad("arms が空")
    arms, seen = [], set()
    for n, a in enumerate(d["arms"]):
        w = f"arms[{n}]"
        if not isinstance(a, dict) or set(a) - {"model", "prompt", "think", "role", "runner", "select", "effort", "note"}:
            bad(f"{w}: 欄が違う {a}")
        m = a.get("model")
        if not isinstance(m, str) or not m or "<" in m or ">" in m:
            bad(f"{w}: model が埋まっていない {m!r}")
        role = a.get("role", "main")
        if role not in ROLES:
            bad(f"{w}: role は {ROLES}")
        runner = a.get("runner", "agent-sdk" if role == "ref" else "ollama")
        if runner not in RUNNERS:
            bad(f"{w}: runner は {RUNNERS}")
        p = a.get("prompt")
        if p not in PROMPTS:
            bad(f"{w}: prompt は {PROMPTS}")
        t = a.get("think", True)
        if not isinstance(t, (bool, str)):
            bad(f"{w}: think は true・false か文字列")
        sel = a.get("select", role == "main")
        if not isinstance(sel, bool):
            bad(f"{w}: select は真偽")
        if role == "ref":
            if runner != "agent-sdk" or sel:
                bad(f"{w}: 参照の腕（ref）は runner agent-sdk・select false（1 位の選びに入れない）")
            if t != "default":
                bad(f"{w}: 参照の腕の think は default（考えるを切れない）")
            if d["set"] not in REF_SETS or p != "L3P":
                bad(f"{w}: 参照の腕は T′（Tp）の L3P だけ")
            ef = a.get("effort")
            if not isinstance(ef, str) or not ef or "<" in ef or ">" in ef:
                bad(f"{w}: 参照の腕の effort を明示する: {ef!r}")
        else:
            if "effort" in a:
                bad(f"{w}: effort は参照の腕だけ")
            if runner != "ollama":
                bad(f"{w}: ref 以外は runner ollama")
            if not isinstance(t, bool) and t not in ("low", "medium", "high"):
                bad(f"{w}: think は true・false・low・medium・high（{t!r}）")
        if role == "paraphrase":
            if p not in ("L3P-v1", "L3P-v2") or sel:
                bad(f"{w}: 言い換えの腕は prompt L3P-v1・L3P-v2・select false（推定だけ）")
            if d["set"] != "S":
                bad(f"{w}: 言い換えの腕は S だけ")
        elif p in ("L3P-v1", "L3P-v2"):
            bad(f"{w}: L3P-v1・v2 は role paraphrase だけ")
        key = (m, p, think_label(t))
        if key in seen:
            bad(f"{w}: 同じ腕が 2 つ {key}")
        seen.add(key)
        arms.append({"model": m, "prompt": p, "think": t, "role": role, "runner": runner, "select": sel,
                     **({"effort": a["effort"]} if role == "ref" else {}),
                     **({"note": a["note"]} if "note" in a else {})})
    models = list(dict.fromkeys(a["model"] for a in arms))
    order = d.get("model_order", models)
    if not isinstance(order, list) or sorted(order) != sorted(models) or len(set(order)) != len(order):
        bad(f"model_order は腕のモデルをちょうど 1 回ずつ: {order}")
    return {"name": d["name"], "set": d["set"], "seed": seed, "num_ctx": ctx, "arms": arms, "model_order": order}

TEMPLATE = {
    "name": "stage1-S", "set": "S", "seed": DEFAULT_SEED, "num_ctx": DEFAULT_NUM_CTX,
    "_note": "1 段目の下書き。<…> を埋めるまで plan は通らない。段① の 50 本は llm_plan.py。"
             "考えないは 26B-A4B・E4B の L3P だけ。31B は別の下書き（template --stage s-31B。本番の 180 塊の後に回す）。"
             "Sonnet は S に入れない（T′ の下書きは template --stage ref-Tp）",
    "arms": (
        [{"model": m, "prompt": p, "think": t} for m, t in [
            ("gemma4:e4b-it-qat", True), ("gemma4:26b-a4b-it-qat", True), ("gemma4:12b-it-q8_0", True),
            ("qwen3.5:4b-q4_K_M", True), ("nemotron-3.5-lightning:30b-a3b-q4_K_M", True), ("gpt-oss:20b", "medium"),
            ("qwen3.6:35b-a3b-q8_0", True), ("gemma4-e4b-base:q8_0", True), ("<E4B の LoRA>", True)]
         for p in ("L0", "L3R", "L3P")]
        + [{"model": "gemma4:26b-a4b-it-qat", "prompt": "L3P", "think": False},
           {"model": "gemma4:e4b-it-qat", "prompt": "L3P", "think": False}]
        + [{"model": m, "prompt": p, "think": True, "role": "paraphrase"}
           for m in ("gemma4:26b-a4b-it-qat", "qwen3.5:4b-q4_K_M") for p in ("L3P-v1", "L3P-v2")]),
}
TEMPLATE_31B = {
    "name": "s-31b", "set": "S", "seed": DEFAULT_SEED, "num_ctx": DEFAULT_NUM_CTX,
    "_note": "31B の下書き: S の 60 塊で L3P・L0 だけ・本番（T′ の 180 塊）の"
             "後に回す・2 段目の候補に入れない（select false）。型→LLM と段① の 50 本は回さない",
    "arms": [{"model": "gemma4:31b-it-q8_0", "prompt": p, "think": True, "select": False} for p in ("L3P", "L0")],
}
TEMPLATE_REF = {
    "name": "ref-Tp", "set": "Tp", "seed": DEFAULT_SEED, "num_ctx": DEFAULT_NUM_CTX,
    "_note": "参照の列の下書き: T′ の 180 塊で L3P を 1 回。effort は high で固定。"
             "この台本の run は送らない（export-ref で書き出す。送るのは別の台本で、送る直前に user に yes/no）",
    "arms": [{"model": "claude-sonnet-5-5", "prompt": "L3P", "think": "default", "role": "ref", "effort": "high"}],
}
TEMPLATES = {"stage1-S": TEMPLATE, "s-31B": TEMPLATE_31B, "ref-Tp": TEMPLATE_REF}

@dataclass(frozen=True)
class SynSpec:
    ""
    arm: str
    chunk: int
    level: str
    ctx: str
    plan: str
    set: str
    chunk_id: str
    block: int | None
    model: str
    think: str
    role: str
    select: bool
    runner: str
    prompt_md5: str
    seq: int
    plan_md5: str

    def key(self) -> str:
        return "|".join(["syn", self.plan, self.set, self.model, t_label(self.model), self.chunk_id, self.level,
                         f"think={self.think}"])

def run_key(name: str, set_name: str, model: str, chunk_id: str, prompt: str, think) -> str:
    return "|".join(["syn", name, set_name, model, t_label(model), chunk_id, prompt,
                     f"think={think_label(think)}"])

def _read_chunks(p: Path) -> list[dict]:
    if not Path(p).exists():
        raise Stop(4, f"塊のファイルが無い: {p}")
    try:
        return sc.read_chunks(p)
    except (sc.SchemaError, json.JSONDecodeError, KeyError) as e:
        raise Stop(4, f"塊のファイルが型に合わない: {e}") from e

def _md5s() -> dict[str, str]:
    return {"syn_plan.py": SYN_PLAN_MD5, "llm_plan.py": sc.md5_file(LL1 / "llm_plan.py"),
            "hb_trial.py": sc.md5_file(HBD / "hb_trial.py"), "rule_fix.py": rf.RULE_FIX_MD5,
            "schema.py": sc.md5_file(HERE / "schema.py"), "client.py": sc.md5_file(Path(client.__file__)),
            "gate.py": sc.md5_file(Path(gate.__file__))}

def make_plan(chunks_path: Path, cond_raw: dict, l3p_path: Path | None) -> dict:
    cond = validate_conditions(cond_raw)
    chunks = [c for c in _read_chunks(chunks_path) if c["set"] == cond["set"]]
    if not chunks:
        raise Stop(4, f"組 {cond['set']} の塊が無い: {chunks_path}")
    if cond["set"] == "Tp" and any(not isinstance(c.get("block"), int) for c in chunks):
        raise Stop(4, "T′ の塊に区画（block）の無い物がある")
    need_l3p = any(a["prompt"] in L3P_PROMPTS for a in cond["arms"])
    rules = load_l3p(l3p_path or DEFAULT_L3P) if need_l3p else []
    name, seed, set_name = cond["name"], cond["seed"], cond["set"]
    ids = [c["chunk_id"] for c in chunks]
    hbc = {}
    for c in chunks:
        register(c)
        hbc[c["chunk_id"]] = hb_chunk(c, seed)
    blocks = sorted({c.get("block") for c in chunks}, key=lambda b: -1 if b is None else b)
    groups, runs = [], []
    for b in blocks:
        in_b = [c["chunk_id"] for c in chunks if c.get("block") == b]
        ordered = sorted(cond["model_order"], key=lambda m: next(a["runner"] for a in cond["arms"] if a["model"] == m)
                         == "agent-sdk")
        for m in ordered:
            arms_m = [a for a in cond["arms"] if a["model"] == m]
            g = {"no": len(groups), "block": b, "model": m, "runner": arms_m[0]["runner"], "n": len(in_b) * len(arms_m)}
            order = list(in_b)
            random.Random(sc.derive_seed(seed, name, "group", b, m)).shuffle(order)
            for cid in order:
                arms_c = list(arms_m)
                random.Random(sc.derive_seed(seed, name, cid, m)).shuffle(arms_c)
                for a in arms_c:
                    text = build_prompt(hbc[cid], a["prompt"], rules)
                    runs.append({"seq": len(runs), "group": g["no"], "block": b, "chunk_id": cid, "chunk": ids.index(cid),
                                 "model": m, "prompt": a["prompt"], "think": a["think"], "role": a["role"],
                                 "select": a["select"], "runner": a["runner"], "prompt_md5": sc.md5_text(text),
                                 "prompt_chars": len(text), **({"effort": a["effort"]} if "effort" in a else {}),
                                 "key": run_key(name, set_name, m, cid, a["prompt"], a["think"])})
            groups.append(g)
    plan = {"schema": SCHEMA_PLAN, "name": name, "store": f"syn-{name}", "set": set_name, "seed": seed,
            "num_ctx": cond["num_ctx"],
            "conditions": cond, "conditions_md5": sc.md5_text(sc.dumps(cond)),
            "chunks_file": str(chunks_path), "chunks_md5": sc.md5_file(chunks_path), "n_chunks": len(chunks),
            "l3p_rules_file": str(l3p_path or DEFAULT_L3P) if need_l3p else None,
            "l3p_rules_md5": sc.md5_file(l3p_path or DEFAULT_L3P) if need_l3p else None, "n_l3p_rules": len(rules),
            "paraphrase_md5": paraphrase_md5(), "md5": _md5s(),

            "sampling": {m: (sampling_for(m) if in_sampling_table(m) else None)
                         for m in sorted({a["model"] for a in cond["arms"] if a["runner"] == "ollama"})},
            "sampling_md5": sampling_md5(),
            "num_predict": hb.NUM_PREDICT,
            "chunks": [{"chunk_id": c["chunk_id"], "row_start": c["row_start"], "block": c.get("block"),
                        "order": hbc[c["chunk_id"]].order,
                        "l3p_hits": l3p_hits(hbc[c["chunk_id"]], rules) if rules else []} for c in chunks],
            "groups": groups, "runs": runs,
            "gate_unknown_models": sorted({a["model"] for a in cond["arms"] if a["runner"] == "ollama"}
                                          - set(gate.MODEL_RESIDENT_GIB)),
            "ref_conditions": REF_CONDITIONS if any(a["runner"] == "agent-sdk" for a in cond["arms"]) else None}
    if len({r["key"] for r in runs}) != len(runs):
        raise Stop(4, "key が重なった（計画の作りの誤り）")
    plan["plan_md5"] = sc.md5_text(sc.dumps(plan))
    return plan

def write_plan(plan: dict, out: Path) -> str:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(plan, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    return sc.md5_file(out)

def load_plan(p: Path, schema: str = SCHEMA_PLAN) -> dict:
    ""
    if not Path(p).exists():
        raise Stop(4, f"計画のファイルが無い: {p}")
    plan = json.loads(Path(p).read_text(encoding="utf-8"))
    if plan.get("schema") != schema:
        raise Stop(4, f"計画の形が違う: {plan.get('schema')}")
    body = {k: v for k, v in plan.items() if k != "plan_md5"}
    if sc.md5_text(sc.dumps(body)) != plan.get("plan_md5"):
        raise Stop(4, "計画の中身が plan_md5 と合わない（作った後に書き換えられた）")
    return plan

def specs_of(plan: dict, runs: list[dict]) -> list[SynSpec]:
    return [SynSpec(think_label(r["think"]) if r["runner"] == "ollama" else "REF", r["chunk"], r["prompt"], CTX,
                    plan["name"], plan["set"], r["chunk_id"], r["block"], r["model"], think_label(r["think"]), r["role"],
                    r["select"], r["runner"], r["prompt_md5"], r["seq"], plan["plan_md5"]) for r in runs]

_STATE: dict = {}

def payload(spec: SynSpec, c: hb.Chunk) -> dict:
    if spec.model != hb.MODEL:
        raise SystemExit(f"[syn] 計画のモデル {spec.model} と LLM_MODEL {hb.MODEL} が違う")
    rules = _L3P[0]
    text = build_prompt(c, spec.level, rules)
    if sc.md5_text(text) != spec.prompt_md5:
        raise SystemExit(f"[syn] 指示の文が計画の後に変わった（台本か決まりの表）: {spec.key()}")
    plan = _STATE["plan"]
    think = {"on": True, "off": False}.get(spec.think, spec.think)
    s = (plan.get("sampling") or {}).get(hb.MODEL)
    if s is None or s != sampling_for(hb.MODEL):
        raise SystemExit(f"[syn] 計画の生成の設定が表と違う（計画の後に表が替わった）: {hb.MODEL}")
    hb.TEMPERATURE, hb.TOP_P = s["temperature"], s["top_p"]
    p = client.native_chat_payload(hb.MODEL, text, s["temperature"], s["top_p"], hb.NUM_PREDICT, think)
    p["options"].update({k: s[k] for k in ("top_k", "min_p", "presence_penalty", "repeat_penalty")})
    p["options"]["num_ctx"] = plan["num_ctx"]
    p["options"]["seed"] = plan["seed"]
    p["format"] = schema_for(c, spec.level, rules)
    p["logprobs"] = True
    p["top_logprobs"] = hb.TOP_LOGPROBS
    return p

def prepare(plan: dict, chunks_path: Path) -> dict[str, hb.Chunk]:
    ""
    if sc.md5_file(chunks_path) != plan["chunks_md5"]:
        raise Stop(4, "塊のファイルの md5 が計画と違う")
    if plan["l3p_rules_file"]:
        if not Path(plan["l3p_rules_file"]).exists() or sc.md5_file(plan["l3p_rules_file"]) != plan["l3p_rules_md5"]:
            raise Stop(4, "確定ルールの表が無いか md5 が計画と違う")
        _L3P[0] = load_l3p(plan["l3p_rules_file"])
    else:
        _L3P[0] = []
    by = {c["chunk_id"]: c for c in _read_chunks(chunks_path)}
    out = {}
    for x in plan["chunks"]:
        d = by.get(x["chunk_id"])
        if d is None:
            raise Stop(4, f"計画の塊が入力に無い: {x['chunk_id']}")
        register(d)
        out[x["chunk_id"]] = hb_chunk(d, plan["seed"])
        if out[x["chunk_id"]].order != x["order"]:
            raise Stop(4, f"判断の並びが計画と違う: {x['chunk_id']}")
    return out

def configure(plan: dict, chunks: dict[str, hb.Chunk], specs: list[SynSpec]) -> None:
    ""
    picks = [(x["chunk_id"], x["row_start"], x["order"]) for x in plan["chunks"]]
    _STATE["plan"] = plan
    hb.MAIN = True
    hb.MAIN_BUDGET_SEC = BUDGET_SEC
    hb.PLAN = plan["store"]
    hb.main_picks = lambda seed=None: picks
    hb.specs_main = lambda n, seed=None: specs
    hb.make_chunk = lambda name, start, order, keep_ren=False: chunks[name]
    hb.payload = payload

def done_keys(plan: dict, out_dir: Path) -> set[str]:
    st = varrun.Store(Path(out_dir), plan["store"])
    st.load()
    return st.done_keys()

EST_NAME = "stage2-Tp-est"
AFTER_NAMES = ("stage2-Tp-main", "stage2-G19")

AFTER_SCHEMAS = (SCHEMA_PLAN, SCHEMA_CELL_PLAN, "g19t-plan/2")

def est_wait(plan: dict, after: list[Path] | None, out_dir: Path) -> str | None:
    ""
    if plan.get("name") != EST_NAME:
        return None
    if not after:
        return f"推定だけの計画は --after に {' と '.join(AFTER_NAMES)} の計画を渡す（G19 が済むまで回さない）"
    names, left, main_cell = [], [], None
    for p in after:
        if not Path(p).exists():
            raise Stop(4, f"--after の計画のファイルが無い: {p}")
        s = json.loads(Path(p).read_text(encoding="utf-8")).get("schema")
        if s not in AFTER_SCHEMAS:
            raise Stop(4, f"--after の計画の形が違う: {p} {s}")
        q = load_plan(Path(p), s)
        if q["name"] == EST_NAME or q["name"] not in (*AFTER_NAMES, f"{AFTER_NAMES[0]}-cell"):
            raise Stop(4, f"--after に渡せるのは {AFTER_NAMES} と {AFTER_NAMES[0]}-cell だけ: {q['name']}")
        names.append(q["name"])
        if q["name"] == AFTER_NAMES[1]:
            main_cell = (q.get("conditions") or {}).get("main_cell")
        rs = [r for r in q["runs"] if r.get("runner", "ollama") == "ollama"]
        done = done_keys(q, out_dir)
        n = sum(r["key"] not in done for r in rs)
        if n:
            left.append(f"{q['name']} の残り {n}／{len(rs)}")
    miss = [x for x in AFTER_NAMES if x not in names]
    if miss or len(names) != len(set(names)):
        raise Stop(4, f"--after に {AFTER_NAMES} を 1 つずつ渡す（無い: {miss}・渡した: {names}）")
    if not isinstance(main_cell, bool):
        raise Stop(4, f"{AFTER_NAMES[1]} の計画の conditions に main_cell が無い（古い計画。stage2_conditions.py で作り直す）")
    if main_cell != (f"{AFTER_NAMES[0]}-cell" in names):
        raise Stop(4, f"--after の {AFTER_NAMES[0]}-cell が G19 の計画の main_cell={main_cell} と合わない"
                      f"（{'R→L の 1 セルの計画を渡す' if main_cell else 'R→L の 1 セルの計画は無いはず'}）: {names}")
    return f"先の計画が済んでいない（{'・'.join(left)}）" if left else None

def passes() -> int:
    ""
    return varrun.MAX_TRIES if varrun.RETRY_ONCE else 1

def unsettled_note(store: str, keys, out_dir: Path) -> str:
    ""
    st = varrun.Store(Path(out_dir), store)
    st.load()
    u = st.unsettled(keys)
    st.event("unsettled", **u)
    return (f"済まない本 {sum(u.values())}（error だけ {u['error']}・回し直す前の 1 回だけ {u['one_try']}・"
            f"汚れた記録だけ {u['contaminated']}・記録なし {u['none']}）")

def _bkey(b) -> int:
    return -1 if b is None else b

def merged_order(plans: list[dict]) -> list[tuple[dict, dict]]:
    ""
    blocks = sorted({g["block"] for p in plans for g in p["groups"]}, key=_bkey)
    models = list(dict.fromkeys(g["model"] for p in plans for g in p["groups"] if g["runner"] == "ollama"))
    return [(p, g) for b in blocks for m in models for p in plans for g in p["groups"]
            if g["block"] == b and g["model"] == m and g["runner"] == "ollama"]

def next_group(plans: list[dict], out_dir: Path) -> tuple[dict, dict] | None:
    done = {p["store"]: done_keys(p, out_dir) for p in plans}
    for p, g in merged_order(plans):
        if any(r["key"] not in done[p["store"]] for r in p["runs"] if r["group"] == g["no"]):
            return p, g
    return None

def blocks_complete(plans: list[dict], out_dir: Path) -> list:
    ""
    done = {p["store"]: done_keys(p, out_dir) for p in plans}
    blocks = sorted({g["block"] for p in plans for g in p["groups"]}, key=_bkey)
    return [b for b in blocks if all(r["key"] in done[p["store"]] for p in plans for r in p["runs"]
                                     if r["block"] == b and r["runner"] == "ollama")]

BLOCKS_SCHEMA = "syn-blocks/1"

def blocks_doc(plans: list[dict], out_dir: Path) -> dict:
    ""
    if not plans:
        raise Stop(4, "計画を 1 つ以上渡す")
    sets = {p["set"] for p in plans}
    if len(sets) != 1:
        raise Stop(4, f"計画の組（set）がそろわない: {sorted(sets)}")
    if len({p["store"] for p in plans}) != len(plans):
        raise Stop(4, "同じ計画（store）を 2 回渡した")
    est = [p for p in plans if p["name"] == EST_NAME]
    main = [p for p in plans if p["name"] != EST_NAME]
    if len(est) > 1 or not main:
        raise Stop(4, f"主の計画は 1 つ以上・推定だけの計画（{EST_NAME}）は 0 か 1: 主 {len(main)}・推定だけ {len(est)}")
    every = sorted({g["block"] for p in plans for g in p["groups"]}, key=_bkey)
    body = {"schema": BLOCKS_SCHEMA, "set": sets.pop(),
            "plans": [{"name": p["name"], "store": p["store"], "schema": p["schema"], "plan_md5": p["plan_md5"],
                       "est": p["name"] == EST_NAME, "complete_blocks": blocks_complete([p], out_dir)} for p in plans],
            "blocks": every, "complete_main": blocks_complete(main, out_dir),
            "complete_est": blocks_complete(main + est, out_dir) if est else None}
    return {**body, "body_md5": sc.md5_text(sc.dumps(body))}

def status(plan: dict, out_dir: Path) -> dict:
    done = done_keys(plan, out_dir)
    per_block: dict = defaultdict(lambda: Counter())
    groups = []
    for g in plan["groups"]:
        rs = [r for r in plan["runs"] if r["group"] == g["no"]]
        n = sum(r["key"] in done for r in rs)
        groups.append({**g, "done": n})
        per_block[g["block"]]["n"] += len(rs)
        per_block[g["block"]]["done"] += n
        if g["runner"] == "ollama":
            per_block[g["block"]]["n_ollama"] += len(rs)
            per_block[g["block"]]["done_ollama"] += n
    blocks = [{"block": b, **dict(c)} for b, c in per_block.items()]
    return {"plan": plan["name"], "plan_md5": plan["plan_md5"], "groups": groups, "blocks": blocks,
            "complete_blocks": [b["block"] for b in blocks if b["done"] == b["n"]],
            "complete_blocks_ollama": [b["block"] for b in blocks if b.get("done_ollama", 0) == b.get("n_ollama", 0)],
            "n": len(plan["runs"]), "done": sum(r["key"] in done for r in plan["runs"])}

def run(plan_path: Path, chunks_path: Path, out_dir: Path, deps: varrun.Deps, say=print,
        cell_plan_path: Path | None = None, after: list[Path] | None = None) -> int:
    ""
    model = os.environ.get("LLM_MODEL")
    if not model or model != hb.MODEL:
        say(f"[syn] LLM_MODEL が無いか hb_trial のモデルと違う（{model} / {hb.MODEL}）。何も送らない")
        return 12
    plan = load_plan(plan_path)
    why = est_wait(plan, after, out_dir)
    if why:
        say(f"[{plan['store']}] {why}。何も送らない")
        return 12
    plans = [plan] + ([load_plan(cell_plan_path, SCHEMA_CELL_PLAN)] if cell_plan_path else [])
    chunks = prepare(plan, chunks_path)
    ran = False
    tried: dict[int, int] = {}
    while True:
        got = next_group(plans, out_dir)
        if got is None:
            say(f"[{plan['store']}] Ollama の腕は全部済んだ（参照の腕は export-ref で別に送る）")
            return 0
        owner, nxt = got
        if owner is not plan or nxt["model"] != model:
            say(f"[{plan['store']}] 次の番は {owner['store']} の区画 {nxt['block']} のモデル {nxt['model']}。ここでは送らない")
            return 0 if ran else 12
        if tried.get(nxt["no"], 0) >= passes():
            note = unsettled_note(plan["store"], [r["key"] for r in plan["runs"] if r["group"] == nxt["no"]], out_dir)
            say(f"[syn-{plan['name']}] まとまり {nxt['no']} に済まない本が残った（{note}）。人が見る")
            return 7
        tried[nxt["no"]] = tried.get(nxt["no"], 0) + 1
        specs = specs_of(plan, [r for r in plan["runs"] if r["group"] == nxt["no"]])
        configure(plan, chunks, specs)
        varrun.Store(Path(out_dir), hb.PLAN).event("syn_group", group=nxt["no"], block=nxt["block"], model=model,
                                                    plan_md5=plan["plan_md5"])
        rc = hb.run_trial(Path(out_dir), deps, say=say)
        ran = True
        if rc != 0:
            return rc

def post_filter(rec: dict, chunk: dict) -> tuple[list[dict], int, int]:
    ""
    c = hb_chunk(chunk, 0)
    register(chunk)
    lvl = (rec.get("spec") or {}).get("level") or rec["chunk"]["level"]
    r2 = dict(rec, chunk=dict(rec["chunk"], level="L3R" if lvl in RULE_PROMPTS else lvl))
    return lp.post_filter(r2, c)

def export_ref(plan: dict, chunks_path: Path, out: Path) -> int:
    ""
    chunks = prepare(plan, chunks_path)
    rows = []
    for r in plan["runs"]:
        if r["runner"] != "agent-sdk":
            continue
        c = chunks[r["chunk_id"]]
        text = build_prompt(c, r["prompt"])
        if sc.md5_text(text) != r["prompt_md5"]:
            raise Stop(4, f"指示の文が計画と違う: {r['key']}")
        rows.append({"key": r["key"], "model": r["model"], "effort": r["effort"], "prompt": text, "prompt_md5": r["prompt_md5"],
                     "format": schema_for(c, r["prompt"]), "conditions": plan["ref_conditions"], "plan_md5": plan["plan_md5"]})
    sc.write_jsonl(out, rows)
    return len(rows)

def dry_run(plan: dict, chunks_path: Path, say=print) -> dict:
    chunks = prepare(plan, chunks_path)
    runs = plan["runs"]
    remade = sum(sc.md5_text(build_prompt(chunks[r["chunk_id"]], r["prompt"])) == r["prompt_md5"] for r in runs)
    oll = [r for r in runs if r["runner"] == "ollama"]
    blocks_seq = [r["block"] for r in oll]
    order_ok = all((-1 if a is None else a) <= (-1 if b is None else b) for a, b in zip(blocks_seq, blocks_seq[1:], strict=False))
    gseq = [r["group"] for r in runs]
    contiguous = all(a <= b for a, b in zip(gseq, gseq[1:], strict=False))
    out = {"plan_md5": plan["plan_md5"], "n": len(runs), "keys_overlap": len(runs) - len({r["key"] for r in runs}),
           "prompts_remade_same": remade, "block_order_ok": order_ok, "groups_contiguous": contiguous,
           "by_arm": dict(Counter(f"{r['model']}|{r['prompt']}|{think_label(r['think'])}|{r['role']}" for r in runs)),
           "groups": [(g["no"], g["block"], g["model"], g["runner"], g["n"]) for g in plan["groups"]],
           "gate_unknown_models": plan["gate_unknown_models"]}
    say(json.dumps(out, ensure_ascii=False, indent=1))
    first = runs[0]
    p = build_prompt(chunks[first["chunk_id"]], first["prompt"])
    say(f"--- 1 本目 {first['key']}（{len(p)} 字）---")
    say("\n".join(p.splitlines()[:6]))
    return out

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("template")
    a.add_argument("--out", required=True)
    a.add_argument("--stage", choices=sorted(TEMPLATES), default="stage1-S")
    a = sub.add_parser("plan")
    a.add_argument("--chunks", required=True)
    a.add_argument("--conditions", required=True)
    a.add_argument("--l3p-rules", default=None)
    a.add_argument("--out", required=True)
    a = sub.add_parser("blocks", help="済んだ区画の一覧（aggregate.py compare の --blocks）を書く")
    a.add_argument("--plan", required=True, nargs="+", help="主の計画（と主の 1 セルの計画・推定だけの計画）。G19 の計画は渡さない")
    a.add_argument("--out-dir", default=str(DEFAULT_OUT))
    a.add_argument("--out", required=True)
    for cmd in ("dry-run", "run", "status", "export-ref"):
        a = sub.add_parser(cmd)
        a.add_argument("--plan", required=True)
        if cmd != "status":
            a.add_argument("--chunks", required=True)
        if cmd in ("run", "status"):
            a.add_argument("--out-dir", default=str(DEFAULT_OUT))
        if cmd == "export-ref":
            a.add_argument("--out", required=True)
        if cmd == "run":
            a.add_argument("--log-path", default=None)
            a.add_argument("--cell-plan", default=None, help="syn_cell.py の計画（型→LLM も区画の順に入れる）")
            a.add_argument("--after", nargs="+", default=None,
                           help="推定だけの計画（stage2-Tp-est）の前に済んでいるべき計画（stage2-Tp-main〈と -cell〉・stage2-G19）")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "template":
            Path(a.out).write_text(json.dumps(TEMPLATES[a.stage], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(f"下書き: {a.out}（<…> を埋めてから plan）")
            return 0
        if a.cmd == "plan":
            cond = json.loads(Path(a.conditions).read_text(encoding="utf-8"))
            plan = make_plan(Path(a.chunks), cond, Path(a.l3p_rules) if a.l3p_rules else None)
            md5 = write_plan(plan, Path(a.out))
            print(f"計画 {plan['name']}: 塊 {plan['n_chunks']}・本数 {len(plan['runs'])}・まとまり {len(plan['groups'])}"
                  f"・plan_md5 {plan['plan_md5']}・ファイルの md5 {md5}・門に無いモデル {plan['gate_unknown_models']}")
            return 0
        if a.cmd == "blocks":
            plans = []
            for p in a.plan:
                s = json.loads(Path(p).read_text(encoding="utf-8")).get("schema") if Path(p).exists() else None
                if s not in (SCHEMA_PLAN, SCHEMA_CELL_PLAN):
                    raise Stop(4, f"済んだ区画の一覧に渡せるのは syn_plan・syn_cell の計画（{SCHEMA_PLAN}・{SCHEMA_CELL_PLAN}）だけ"
                                  f"（G19 の計画は塊の区画が無い）: {p} {s}")
                plans.append(load_plan(Path(p), s))
            doc = blocks_doc(plans, Path(a.out_dir))
            text = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
            Path(a.out).write_text(text, encoding="utf-8")
            print(f"済んだ区画の一覧: {a.out}（md5 {sc.md5_text(text)}・body_md5 {doc['body_md5']}・区画 {doc['blocks']}・"
                  f"主の計画が済んだ区画 {doc['complete_main']}・推定だけの計画も済んだ区画 {doc['complete_est']}）")
            return 0
        plan = load_plan(Path(a.plan))
        if a.cmd == "dry-run":
            out = dry_run(plan, Path(a.chunks))
            return 0 if out["keys_overlap"] == 0 and out["prompts_remade_same"] == out["n"] and out["block_order_ok"] else 4
        if a.cmd == "status":
            print(json.dumps(status(plan, Path(a.out_dir)), ensure_ascii=False, indent=1))
            return 0
        if a.cmd == "export-ref":
            print(f"参照の腕の要求 {export_ref(plan, Path(a.chunks), Path(a.out))} 件を書いた（送っていない）: {a.out}")
            return 0
        import ollama_log
        deps = varrun.real_deps(a.log_path or ollama_log.DEFAULT_LOG)
        return run(Path(a.plan), Path(a.chunks), Path(a.out_dir), deps,
                   cell_plan_path=Path(a.cell_plan) if a.cell_plan else None,
                   after=[Path(x) for x in a.after] if a.after else None)
    except Stop as e:
        print(f"止めた: {e}", file=sys.stderr)
        return e.rc

if __name__ == "__main__":
    sys.exit(main())
