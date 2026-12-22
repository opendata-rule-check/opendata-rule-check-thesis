"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import csv
import dataclasses
import json
import math
import random
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLAN_DIR = HERE.parent
MOD = HERE.parents[2]
sys.path.insert(0, str(MOD / "investigations" / "2026-10-05-llm-eval-design" / "scripts"))
sys.path.insert(0, str(MOD / "opendata-survey" / "tools"))
sys.path.insert(0, str(HERE))
import h0_probe as h0
import hb_trial as hb
import client
import ollama_log
import run as varrun
from plans import load_problems
import g19_sample as g19
import gate

SEED = 20261016
OUT = PLAN_DIR / "output"
MODEL = h0.MODEL
TOP_P = 1.0
NUM_CTX = hb.NUM_CTX
NUM_PREDICT = h0.NUM_PREDICT
ABR = MOD / "experiments" / "2026-09-13-address-n100" / "output" / "two_stage_check.json"
G19_OUT = MOD / "opendata-survey" / "profiles" / "corpus-all" / "g19-20261016"
GUIDE = MOD / "opendata-survey" / "guidelines"
UND = h0.UNDECIDABLE
CORE_N = 50
SHOT_STRATA = [("taito_aed", "uniq"), ("taito_aed", "amb"), ("suginami_aed", "amb"), ("matsuyama_ehime_aed", "uniq")]
H3_TEMPS = [(0.0, 2), (0.6, 5), (1.0, 5)]

SEED_S = 20261116

SEED_M = 20261216
M_REPS = 30

STATE_ORDER = [("E0", "none"), ("C0", "none"), ("E0", "A"), ("C0", "A"), ("E0", "B"), ("C0", "B")]
G23_THINK_PER_TYPE = 20
H0_SCORE = h0.score

@dataclass(frozen=True)
class CellSpec:
    part: str
    item_id: str
    no_think: bool
    use_format: bool = True
    rep: int = 1
    temp: float = 0.0

    def key(self) -> str:
        return "|".join([h0.PLAN, self.part, MODEL, f"t{self.temp:g}", self.item_id, f"nothink{self.no_think}", f"r{self.rep}"])

def core_ids(problems: list[dict], n: int = CORE_N, seed: int = SEED) -> list[str]:
    ""
    groups = defaultdict(list)
    for p in problems:
        groups[(p["file"], p["ambiguous"])].append(p["id"])
    q = {g: n * len(v) / len(problems) for g, v in groups.items()}
    k = {g: math.floor(x) for g, x in q.items()}
    for g in sorted(groups, key=lambda g: (-(q[g] - k[g]), g))[: n - sum(k.values())]:
        k[g] += 1
    rng = random.Random(seed)
    out = []
    for g in sorted(groups):
        out += rng.sample(sorted(groups[g], key=int), k[g])
    return sorted(out, key=int)

def shot_sets(problems: list[dict], core: list[str], seed: int = SEED + 2) -> dict[str, list[str]]:
    ""
    rng = random.Random(seed)
    sets = {"A": [], "B": []}
    for f, amb in SHOT_STRATA:
        pool = sorted((p["id"] for p in problems if p["file"] == f and p["ambiguous"] == amb and p["id"] not in core), key=int)
        a, b = rng.sample(pool, 2)
        sets["A"].append(a)
        sets["B"].append(b)
    return sets

@lru_cache(maxsize=None)
def abr_index() -> dict[tuple[int, str], dict]:
    ""
    d = json.loads(ABR.read_text(encoding="utf-8"))
    out = {}
    for r in d["results_taito_aed"]:
        cands = {r["true_value"]: (r["status"], r["detail"])}
        if r.get("other_candidate_check"):
            o = r["other_candidate_check"]
            cands[o["candidate"]] = (o["status"], o["detail"])
        out[(int(r["id"]), r["dateified"])] = cands
    return out

def has_abr(p: dict) -> bool:
    return (int(p["row_index_0based_in_body"]), p["dateified"]) in abr_index()

def expected(p: dict, ctx: str) -> str:
    ""
    if ctx == "E-REN" or p["ambiguous"] != "amb":
        return p["true_value"]
    if ctx == "E-ABR":
        st = abr_index()[(int(p["row_index_0based_in_body"]), p["dateified"])]
        others = [s for c, (s, _) in st.items() if c != p["true_value"]]
        if st.get(p["true_value"], ("",))[0] == "MATCH" and all(s != "MATCH" for s in others):
            return p["true_value"]
    return UND

def row_table(p: dict, keep_ren: bool) -> str:
    c = hb.make_chunk(p["file"] + ".csv", int(p["row_index_0based_in_body"]), [], keep_ren=keep_ren)
    c.rows, c.row_nos = c.rows[:1], c.row_nos[:1]
    return hb.table_text(c).rstrip("\n")

def item_lines(p: dict, ctx: str) -> list[str]:
    out = [f"値: {p['dateified']}", "候補: " + " / ".join(f'"{c}"' for c in h0.candidates(p))]
    if ctx != "C0":
        out += ["同じ行の他の列（列名つき。先頭の「行」は行の番号）:", row_table(p, ctx == "E-REN")]
    if ctx == "E-ABR":
        st = abr_index()[(int(p["row_index_0based_in_body"]), p["dateified"])]
        out += ["住所の台帳（アドレス・ベース・レジストリの住居表示の住所）で候補を照らした結果:"]
        out += [f'"{c}": {st[c][1]}' if c in st else f'"{c}": 照らしていない' for c in h0.candidates(p) if c != UND]
    return out

def build_prompt(item: dict) -> str:
    ""
    base = h0.build_prompt(item, False, True).splitlines()
    head, out_line = base[:2], base[-1]
    if item["ctx"] != "C0":
        head[1] = head[1].replace("表示だけでは", "値と下に示した情報だけでは", 1)
    lines = head + [""]
    if item["shots"] != "none":
        lines += ["答え方の例:"]
        for k, ex in enumerate(item["examples"], 1):
            lines += [f"例{k}", *item_lines(ex, item["ctx"]), "答え: " + json.dumps({"answer": expected(ex, item["ctx"])}, ensure_ascii=False), ""]
        lines += ["問い:"]
    return "\n".join(lines + item_lines(item, item["ctx"]) + ["", out_line])

def g21_items(problems: list[dict] | None = None) -> tuple[dict[str, dict], dict]:
    problems = problems or load_problems()
    by = {p["id"]: p for p in problems}
    core = core_ids(problems)
    sets = shot_sets(problems, core)
    items = {}
    for pid in core:
        p = by[pid]
        for ctx in ("C0", "E0", "E-REN", "E-ABR"):
            if ctx == "E-ABR" and not has_abr(p):
                continue
            for shots in (("none", "A", "B") if ctx in ("C0", "E0") else ("none",)):
                iid = f"id{pid}|{ctx}|{shots}"
                items[iid] = dict(p, id=iid, pid=pid, ctx=ctx, shots=shots, expected=expected(p, ctx),
                                  examples=[by[x] for x in sets[shots]] if shots != "none" else [])
    return items, {"core": core, "shots": sets}

def g21_specs(state: tuple[str, str] | None, seed: int = SEED) -> list[CellSpec]:
    ""
    items, meta = g21_items()
    rng = random.Random(seed + 21)
    S = CellSpec
    h1 = [S("H1", f"id{p}|{cx}|none", True) for p in meta["core"] for cx in ("C0", "E0", "E-REN", "E-ABR")
          if f"id{p}|{cx}|none" in items]
    h2 = [S("H2", f"id{p}|{cx}|{sh}", True) for p in meta["core"] for cx in ("C0", "E0") for sh in ("none", "A", "B")]
    rng.shuffle(h1)
    rng.shuffle(h2)
    if state is None:
        return h1 + h2
    h3 = [S("H3", f"id{p}|{state[0]}|{state[1]}", True, rep=r, temp=t) for p in meta["core"] for t, n in H3_TEMPS
          for r in range(1, n + 1)]
    on = [S("H1", f"id{p}|{cx}|none", False) for p in meta["core"] for cx in ("C0", "E0")]
    rng.shuffle(h3)
    rng.shuffle(on)
    return h1 + h2 + h3 + on

def g21s_specs(state: tuple[str, str], seed: int = SEED) -> list[CellSpec]:
    ""
    _, meta = g21_items()
    out = [CellSpec("H3S", f"id{p}|{state[0]}|{state[1]}", True, rep=r, temp=t) for p in meta["core"] for t, n in H3_TEMPS if t > 0
           for r in range(1, n + 1)]
    random.Random(seed + 211).shuffle(out)
    return out

def g21m_specs(state: tuple[str, str], seed: int = SEED) -> list[CellSpec]:
    ""
    _, meta = g21_items()
    out = [CellSpec("H3M", f"id{p}|{state[0]}|{state[1]}", True, rep=r, temp=t) for p in meta["core"] for t in (0.6, 1.0)
           for r in range(1, M_REPS + 1)]
    random.Random(seed + 2111).shuffle(out)
    return out

def choose_state(records: list[dict], items: dict[str, dict]) -> tuple[tuple[str, str], dict]:
    ""
    got = Counter()
    n = Counter()
    for r in records:
        if r["spec"]["part"] != "H2" or r.get("outcome") not in varrun.DONE_OUTCOMES:
            continue
        it = items[r["spec"]["item_id"]]
        n[(it["ctx"], it["shots"])] += 1
        got[(it["ctx"], it["shots"])] += bool(r.get("correct"))
    best = max(STATE_ORDER, key=lambda s: (got[s], -STATE_ORDER.index(s)))
    return best, {f"{c}|{s}": [got[(c, s)], n[(c, s)]] for c, s in STATE_ORDER}

def g21_score(item: dict, choice: str | None) -> dict:
    sc = H0_SCORE(item, choice)
    return dict(sc, expected=item["expected"], correct=choice == item["expected"])

def g23_items(g19_out: Path | None = None) -> dict[str, dict]:
    items, cnt = {}, Counter()
    for q in g19.questions(g19_out or G19_OUT):
        cnt[q["type"]] += 1
        iid = f"{q['type']}|{q['sha256'][:16]}|r{q['row']}|{q['column']}"
        labels = [c["label"] for c in g19.G19_CHOICES[q["type"]]]
        items[iid] = dict(q, id=iid, sheet_id=f"{q['type']}-{cnt[q['type']]:03d}", order=cnt[q["type"]], labels=labels,
                          rules=g19.rule_texts(GUIDE, q["family"], q["item"], q["checks"], q["type"]))
    return items

def g23_prompt(it: dict) -> str:
    lines = ["以下は、ある自治体が公開しているオープンデータの表の、1つのセルの値です（列名と、同じ行の関係する列を添えます）。",
             "次の「決まり」（国の定義書・ガイドの文）に照らして、問いに答えてください。",
             f"問い: {g19.QUESTION[it['type']].format(col=it['column'])}", "", "決まり:",
             *[f"[{r['id']}] {r['text']}" for r in it["rules"]], "",
             f"列: {it['column']}", f"値: {it['value']}", "同じ行:", *[f"{k}: {v}" for k, v in it["context"]], "",
             "答えは次の選択肢から1つ: " + " / ".join(f'"{x}"' for x in it["labels"]),
             '出力: {"answer": "<選択肢のどれか1つ>", "fix": "<直した値。直せない・直す必要が無いときは空の文字列>"} の形の JSON だけを出力してください。']
    return "\n".join(lines)

def g23_specs(items: dict[str, dict], seed: int = SEED) -> list[CellSpec]:
    rng = random.Random(seed + 23)
    off = [CellSpec("G23", i, True) for i in items]
    on = [CellSpec("G23", i, False) for i, it in items.items() if it["order"] <= G23_THINK_PER_TYPE]
    rng.shuffle(off)
    rng.shuffle(on)
    return off + on

def g23_score(item: dict, choice: str | None) -> dict:
    v = {c["label"]: c["v"] for c in g19.G19_CHOICES[item["type"]]}
    return {"in_enum": choice in v, "answer_v": v.get(choice)}

def schema(item: dict) -> dict:
    if "labels" in item:
        return {"type": "object", "properties": {"answer": {"type": "string", "enum": item["labels"]}, "fix": {"type": "string"}},
                "required": ["answer", "fix"]}
    return h0.schema(item)

def payload(spec: CellSpec, item: dict) -> dict:
    prompt = g23_prompt(item) if "labels" in item else build_prompt(item)
    p = client.native_chat_payload(MODEL, prompt, spec.temp, TOP_P, NUM_PREDICT, False if spec.no_think else h0.THINK_ON)
    p["options"]["num_ctx"] = NUM_CTX
    p["options"]["seed"] = (SEED_S + spec.rep if spec.part == "H3S"
                            else SEED_M + spec.rep if spec.part == "H3M"
                            else SEED + (spec.rep if spec.temp > 0 else 0))
    p["format"] = schema(item)
    p["logprobs"] = True
    p["top_logprobs"] = h0.TOP_LOGPROBS
    h0.TEMPERATURE, h0.TOP_P = spec.temp, TOP_P
    return p

def configure(name: str) -> dict[str, dict]:
    ""
    h0.PLAN = f"ll1-{name}"
    h0.BUDGET_SEC = 72 * 3600
    h0.payload = payload
    if name in ("g21", "g21s", "g21m"):
        items, _ = g21_items()
        h0.score = g21_score
    elif name == "g23":
        items = g23_items()
        h0.score = g23_score
    else:
        raise SystemExit(f"計画が無い: {name}")
    return items

def state_file(out_dir: Path) -> Path:
    return out_dir / "runs" / "ll1-g21.h3-state.json"

def relax_gates(deps: varrun.Deps, load_limit: float | None, load_abort: float | None, swap_step: int) -> varrun.Deps:
    ""
    if load_abort is not None:
        gate.LOAD_ABORT = load_abort
    if swap_step:
        pre, mon = gate.precall_verdict, gate.monitor_verdict
        gate.precall_verdict = lambda now, prev, loaded, model: pre(
            now, None if prev is not None and 0 <= now.swapouts - prev.swapouts <= swap_step else prev, loaded, model)
        gate.monitor_verdict = lambda samples, start: mon(
            samples, dataclasses.replace(start, swapouts=max([start.swapouts] + [s.swapouts for s in samples]))
            if all(s.swapouts - start.swapouts <= swap_step for s in samples) else start)
    if load_limit is None:
        return deps
    gate.LOAD_LIMIT = load_limit
    inner = deps.block_gate

    def block_gate() -> tuple[int, str]:
        rc, out = inner()
        m = re.search(r"load1: ([0-9.]+) -> ([0-9.]+)", out)
        d = re.search(r"swapouts増分\([^)]*\): (-?\d+)", out)
        ok = bool(m and d) and int(d.group(1)) <= 100 and max(float(m.group(1)), float(m.group(2))) < load_limit
        return (0 if ok else 1), out + f"\nRESOURCE_CHECK: {'OK' if ok else 'NG'} (cell_plan --load-limit {load_limit:g} で判定し直した)\n"
    return dataclasses.replace(deps, block_gate=block_gate)

def run(name: str, out_dir: Path, deps: varrun.Deps, say=print, load_limit: float | None = None,
        load_abort: float | None = None, swap_step: int = 0) -> int:
    items = configure(name)
    deps = relax_gates(deps, load_limit, load_abort, swap_step)
    if load_limit is not None or load_abort is not None or swap_step:
        varrun.Store(out_dir, h0.PLAN).event("gates", load_limit=gate.LOAD_LIMIT, load_abort=gate.LOAD_ABORT, swap_step=swap_step)
    pl = list(items.values())
    if name == "g23":
        specs = g23_specs(items)
        h0.run_specs = lambda _p: specs
        return h0.run_probe(pl, out_dir, deps, say)
    if name in ("g21s", "g21m"):
        sf = state_file(out_dir)
        if not sf.exists():
            raise SystemExit(f"[ll1-{name}] 本の G21 の H3 の組が無い: {sf}")
        specs = (g21s_specs if name == "g21s" else g21m_specs)(tuple(json.loads(sf.read_text(encoding="utf-8"))["state"]))
        h0.run_specs = lambda _p: specs
        return h0.run_probe(pl, out_dir, deps, say)
    first = g21_specs(None)
    h0.run_specs = lambda _p: first
    rc = h0.run_probe(pl, out_dir, deps, say)
    if rc:
        return rc
    sf = state_file(out_dir)
    if sf.exists():
        state = tuple(json.loads(sf.read_text(encoding="utf-8"))["state"])
    else:
        st = varrun.Store(out_dir, h0.PLAN)
        st.load()
        state, counts = choose_state(st.records, items)
        sf.write_text(json.dumps({"state": list(state), "h2_correct_of_n": counts, "rule": "cell_plan.choose_state"},
                                 ensure_ascii=False), encoding="utf-8")
        st.event("h3_state", state=list(state), h2_correct_of_n=counts)
        say(f"[{h0.PLAN}] H3 の組: {state}（H2 の正しかった数/本数 {counts}）")
    rest = g21_specs(state)
    h0.run_specs = lambda _p: rest
    return h0.run_probe(pl, out_dir, deps, say)

COLS = ["seq", "plan", "part", "item_id", "pid", "ctx", "shots", "sheet_id", "type", "think", "temp", "rep", "started_at", "elapsed_sec",
        "outcome", "prompt_tokens", "completion_tokens", "thinking_chars", "choice", "in_enum", "expected", "correct",
        "correct_c0", "matches_true_value", "answer_v", "fix", "joint_p", "sampler_status", "foreign_requests", "raw_path"]

MAJ_SAME = ("plan", "item_id", "pid", "ctx", "shots", "sheet_id", "type", "think", "temp", "expected")

def _maj_sum(runs: list[dict], key: str, nd: int | None = None):
    ""
    v = [x[key] for x in runs]
    if any(y is None or y == "" for y in v):
        return None
    s = sum(v)
    return round(s, nd) if nd is not None else s

def majority_row(part: str, runs: list[dict], top: tuple, item: dict) -> dict:
    ""
    for k in MAJ_SAME:
        if len({repr(x[k]) for x in runs}) != 1:
            raise SystemExit(f"多数決の行: {part} {runs[0]['item_id']} 温度 {runs[0]['temp']} の {k} が回で違う")
    sc = h0.score(item, top[0])
    st = [x["sampler_status"] for x in runs]
    row = {k: runs[0][k] for k in MAJ_SAME}
    row.update(seq="", part=f"{part}-maj", rep=f"1-{len(runs)}", outcome="majority",
               started_at=min(x["started_at"] for x in runs), elapsed_sec=round(sum(x["elapsed_sec"] or 0 for x in runs), 2),
               prompt_tokens=_maj_sum(runs, "prompt_tokens"), completion_tokens=_maj_sum(runs, "completion_tokens"),
               thinking_chars=_maj_sum(runs, "thinking_chars"),
               choice=top[0], joint_p=round(top[1] / len(runs), 4), correct=top[0] == runs[0]["expected"],
               in_enum=sc.get("in_enum"), correct_c0=sc.get("correct_c0"), matches_true_value=sc.get("matches_true_value"),
               answer_v=sc.get("answer_v"), fix=None,
               sampler_status=st[0] if len(set(st)) == 1 else ";".join(str(s) for s in st),
               foreign_requests=_maj_sum(runs, "foreign_requests"), raw_path=";".join(x["raw_path"] for x in runs))
    missing = [k for k in COLS if k not in row]
    if missing:
        raise SystemExit(f"多数決の行: 作っていない列がある {missing}")
    return row

def summary(name: str, out_dir: Path, tsv: Path) -> Counter:
    ""
    configure(name)
    st = varrun.Store(out_dir, f"ll1-{name}")
    st.load()
    items = g21_items()[0] if name in ("g21", "g21s", "g21m") else g23_items()
    rows, cnt, maj = [], Counter(), defaultdict(list)
    for r in st.records:
        sp, it = r["spec"], items.get(r["spec"]["item_id"], {})
        fix = None
        if name == "g23" and r.get("content"):
            try:
                fix = json.loads(h0.final_text(r["content"]).strip()).get("fix")
            except (ValueError, AttributeError):
                fix = None
        row = {"seq": r["seq"], "plan": name, "part": sp["part"], "item_id": sp["item_id"], "pid": it.get("pid"),
               "ctx": it.get("ctx"), "shots": it.get("shots"), "sheet_id": it.get("sheet_id"), "type": it.get("type"),
               "think": not sp["no_think"], "temp": sp["temp"], "rep": sp["rep"], "started_at": r["started_at"],
               "elapsed_sec": r["elapsed_sec"], "outcome": r["outcome"], "prompt_tokens": r["prompt_tokens"],
               "completion_tokens": r["completion_tokens"], "thinking_chars": r["thinking_chars"], "choice": r.get("choice"),
               "in_enum": r.get("in_enum"), "expected": r.get("expected"), "correct": r.get("correct"),
               "correct_c0": r.get("correct_c0"), "matches_true_value": r.get("matches_true_value"),
               "answer_v": r.get("answer_v"), "fix": fix, "joint_p": (r.get("logprob") or {}).get("joint_p"),
               "sampler_status": (r.get("logcheck") or {}).get("sampler_status"),
               "foreign_requests": (r.get("logcheck") or {}).get("foreign_requests"), "raw_path": r["raw_path"]}
        rows.append(row)
        cnt[(sp["part"], "think" if row["think"] else "nothink")] += 1
        if sp["part"] in ("H3", "H3S", "H3M") and sp["temp"] > 0 and r["outcome"] in varrun.DONE_OUTCOMES:
            maj[(sp["part"], sp["item_id"], sp["temp"])].append(row)
    for (part, iid, t), runs in sorted(maj.items()):
        if len(runs) < max(n for tt, n in H3_TEMPS if tt == t):
            continue
        c = Counter(x["choice"] for x in runs)
        top = sorted(c.items(), key=lambda kv: (-kv[1], str(kv[0])))[0]
        rows.append(majority_row(part, runs, top, items.get(iid, {})))
        cnt[(f"{part}-maj", "nothink")] += 1
    tsv.parent.mkdir(parents=True, exist_ok=True)
    with open(tsv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow({k: ("" if v is None else v) for k, v in row.items()})
    return cnt

def all_specs(name: str, out_dir: Path) -> list[CellSpec]:
    ""
    if name == "g23":
        return g23_specs(g23_items())
    sf = state_file(out_dir)
    state = tuple(json.loads(sf.read_text(encoding="utf-8"))["state"]) if sf.exists() else STATE_ORDER[0]
    return g21s_specs(state) if name == "g21s" else g21m_specs(state) if name == "g21m" else g21_specs(state)

def main(argv: list[str] | None = None) -> int:
    global G19_OUT
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("dry-run", "run", "summary"):
        a = sub.add_parser(cmd)
        a.add_argument("--plan", required=True, choices=["g21", "g21s", "g21m", "g23"])
        a.add_argument("--out-dir", default=str(OUT))
        a.add_argument("--g19-out", default=str(G19_OUT), help="g23 の問題（g19_sample.py の --out。candidates.jsonl のある所）")
        if cmd == "run":
            a.add_argument("--log-path", default=ollama_log.DEFAULT_LOG)
            a.add_argument("--load-limit", type=float, default=None, help="呼び出し前・開始時の load1 の上限（既定 8＝gate.py）")
            a.add_argument("--load-abort", type=float, default=None, help="呼び出し中の監視の load1 の上限（既定 12＝gate.py）")
            a.add_argument("--swap-step", type=int, default=0, help="呼び出しごとに許す swapouts の増分（既定 0）")
        if cmd == "summary":
            a.add_argument("--tsv", required=True)
    a = ap.parse_args(argv)
    G19_OUT = Path(a.g19_out)
    out = Path(a.out_dir)
    if a.cmd == "summary":
        print(dict(summary(a.plan, out, Path(a.tsv))))
        return 0
    if a.cmd == "run":
        return run(a.plan, out, varrun.real_deps(a.log_path), load_limit=a.load_limit, load_abort=a.load_abort, swap_step=a.swap_step)
    items = configure(a.plan)
    specs = all_specs(a.plan, out)
    st = varrun.Store(out, h0.PLAN)
    st.load()
    done = st.done_keys()
    print(f"計画 {a.plan}: 問い {len(items)}・本数 {len(specs)}・key の重なり {len(specs) - len({s.key() for s in specs})}"
          f"・済み {sum(1 for s in specs if s.key() in done)}・記録の行 {len(st.records)}")
    print(dict(Counter((s.part, "考えない" if s.no_think else "考える", s.temp) for s in specs)))
    s0 = specs[0]
    it = items[s0.item_id]
    p = payload(s0, it)
    print(f"--- 1本目 {s0.key()} の指示の文字数 {len(p['messages'][0]['content'])} ---")
    print("\n".join(p["messages"][0]["content"].splitlines()[:8]))
    return 0

if __name__ == "__main__":
    sys.exit(main())
