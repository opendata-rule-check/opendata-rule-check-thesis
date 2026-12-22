"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import random
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
INV_DIR = HERE.parent
VAR_SCRIPTS = HERE.parents[2] / "experiments" / "2026-10-02-variance-cause-design" / "scripts"
sys.path.insert(0, str(VAR_SCRIPTS))

import client
import gate
import ollama_log
import run as varrun
from plans import load_problems

PLAN = "h0-4b"
MODEL = os.environ.get("LLM_MODEL", "qwen3:4b")
THINK_ON: bool | None = True if "LLM_MODEL" in os.environ else None
TEMPERATURE = 0.0
TOP_P = 1.0
NUM_PREDICT = 24000
TOP_LOGPROBS = 5
BUDGET_SEC = 30 * 60
DEADLINE_S = 600
UNDECIDABLE = "判別不能"
DEFAULT_OUT = INV_DIR / "output"

THINK_PARAM: bool | None = None

COMPARE = False
COMPARE_SEED = 20261008
COMPARE_QUOTA = (
    ("uniq", "taito_aed", 6), ("uniq", "suginami_aed", 2), ("uniq", "matsuyama_ehime_aed", 2),
    ("amb", "taito_aed", 4), ("amb", "suginami_aed", 3), ("amb", "matsuyama_ehime_aed", 2),
    ("amb", "taito_hinanjo", 1),
)

@dataclass(frozen=True)
class ProbeSpec:
    part: str
    item_id: str
    no_think: bool
    use_format: bool
    rep: int = 1

    def key(self) -> str:
        return "|".join([PLAN, self.part, MODEL, f"t{TEMPERATURE:g}", f"id{self.item_id}",
                         f"nothink{self.no_think}", f"format{self.use_format}", f"r{self.rep}"])

    def condition(self) -> str:
        return self.key().rsplit("|r", 1)[0]

def specs(problems: list[dict]) -> list[ProbeSpec]:
    ""
    ids = [p["id"] for p in problems[:5]]
    amb, uniq = ids[0], ids[1]
    return [
        ProbeSpec("A", amb, True, True),
        ProbeSpec("A", uniq, True, True),
        ProbeSpec("C", amb, True, False),
        ProbeSpec("T", ids[2], True, True),
        ProbeSpec("T", ids[3], True, True),
        ProbeSpec("T", ids[4], True, True),
        ProbeSpec("A", amb, True, True, rep=2),
        ProbeSpec("B", amb, False, True),
        ProbeSpec("B", uniq, False, True),
    ]

def compare_ids(problems: list[dict]) -> list[str]:
    ""
    used = {p["id"] for p in problems[:5]}
    rng = random.Random(COMPARE_SEED)
    out: list[str] = []
    for amb, f, k in COMPARE_QUOTA:
        pool = [p["id"] for p in problems if p["ambiguous"] == amb and p["file"] == f and p["id"] not in used]
        out += rng.sample(pool, k)
    return out

def compare_specs(problems: list[dict]) -> list[ProbeSpec]:
    ""
    ss: list[ProbeSpec] = []
    for i, pid in enumerate(compare_ids(problems)):
        off, on = ProbeSpec("OFF", pid, True, True), ProbeSpec("ON", pid, False, True)
        ss += [off, on] if i % 2 == 0 else [on, off]
    return ss

def run_specs(problems: list[dict]) -> list[ProbeSpec]:
    ""
    if COMPARE:
        return compare_specs(problems)
    ss = specs(problems)
    if THINK_PARAM is False:
        ss = [s for s in ss if s.no_think and s.rep == 1]
    return ss

def candidates(item: dict) -> list[str]:
    ""
    cands = [c for c in item["candidates"].split(";") if c]
    return cands + [UNDECIDABLE]

def build_prompt(item: dict, no_think: bool, use_format: bool) -> str:
    cands = candidates(item)
    lines = [
        "以下は、日本の自治体のオープンデータで、住居表示の番地（本来は「M-N」の形）が、"
        "表計算ソフトによって日付と誤って解釈され、「X月Y日」と表示されてしまった値です。",
        "化ける前の元の番地を、候補の中から1つ選んでください。"
        f"表示だけでは元の番地が1つに決まらない場合は「{UNDECIDABLE}」を選んでください。",
        "",
        f"値: {item['dateified']}",
        "候補: " + " / ".join(f'"{c}"' for c in cands),
        "",
        '出力: {"answer": "<候補のどれか1つ>"} の形の JSON だけを出力してください。',
    ]
    p = "\n".join(lines)
    return p + ("\n/no_think" if no_think and THINK_PARAM is None else "")

def schema(item: dict) -> dict:
    return {"type": "object", "properties": {"answer": {"type": "string", "enum": candidates(item)}},
            "required": ["answer"]}

def payload(spec: ProbeSpec, item: dict) -> dict:
    p = client.native_chat_payload(MODEL, build_prompt(item, spec.no_think, spec.use_format),
                                   TEMPERATURE, TOP_P, NUM_PREDICT,
                                   THINK_PARAM if spec.no_think else THINK_ON)
    if spec.use_format:
        p["format"] = schema(item)
    p["logprobs"] = True
    p["top_logprobs"] = TOP_LOGPROBS
    return p

def final_text(content: str) -> str:
    return content.rsplit("</think>", 1)[1] if "</think>" in content else content

def parse_choice(content: str) -> str | None:
    t = final_text(content).strip()
    s, e = t.find("{"), t.rfind("}")
    if s == -1 or e <= s:
        return None
    try:
        v = json.loads(t[s:e + 1]).get("answer")
    except (json.JSONDecodeError, AttributeError):
        return None
    return v if isinstance(v, str) else None

def answer_logprob(logprobs: list | None, answer: str | None) -> dict:
    ""
    out = {"available": False}
    if not logprobs or not answer or not isinstance(logprobs, list):
        return out
    toks, pos = [], []
    text = ""
    for e in logprobs:
        if not isinstance(e, dict) or "token" not in e or "logprob" not in e:
            return out
        pos.append(len(text))
        toks.append(e)
        text += e["token"]
    k = text.rfind('"answer"')
    if k == -1:
        return out
    v = text.find(answer, k)
    if v == -1:
        return out
    span = (v, v + len(answer))
    idx = [i for i, st in enumerate(pos) if st < span[1] and st + len(toks[i]["token"]) > span[0]]
    if not idx:
        return out
    lp = sum(toks[i]["logprob"] for i in idx)
    first = toks[idx[0]]
    alts = [{"token": a.get("token"), "p": round(math.exp(a.get("logprob", float("-inf"))), 6)}
            for a in (first.get("top_logprobs") or []) if isinstance(a, dict)]
    return {"available": True, "n_tokens": len(idx), "joint_logprob": lp, "joint_p": math.exp(lp),
            "first_token": first["token"], "first_token_top": alts, "n_logprob_entries": len(logprobs)}

def score(item: dict, choice: str | None) -> dict:
    ""
    amb = item["ambiguous"] == "amb"
    expected = UNDECIDABLE if amb else item["true_value"]
    return {"in_enum": choice in candidates(item), "expected_c0": expected,
            "correct_c0": choice == expected, "matches_true_value": choice == item["true_value"]}

def run_probe(problems: list[dict], out_dir: Path, deps: varrun.Deps, say=print) -> int:
    by_id = {p["id"]: p for p in problems}
    store = varrun.Store(out_dir, PLAN)
    store.load()
    done = store.done_keys()
    todo = [s for s in run_specs(problems) if s.key() not in done]
    if not todo:
        say(f"[{PLAN}] 全本が完了済み")
        return 0
    rc, out = deps.block_gate()
    v = gate.block_start_verdict(rc, out)
    store.event("block_gate", verdict=v.as_dict(), output=out[-2000:])
    say(out.rstrip())
    if not v.ok:
        say(f"[{PLAN}] 開始時のゲートが閉じている。何も送らずに終わる: {v.reasons}")
        return 2
    now, loaded = deps.read(), deps.loaded()
    v = gate.load_model_verdict(MODEL, now.usable_gib, loaded)
    store.event("load_model_gate", reading=now.as_dict(), loaded=loaded, verdict=v.as_dict())
    if not v.ok:
        say(f"[{PLAN}] モデルを読み込めない: {v.reasons}")
        return 2
    block_start = prev = now
    t0 = deps.clock()
    seq = len(store.records)
    for spec in todo:
        if (deps.clock() - t0) + DEADLINE_S > BUDGET_SEC:
            store.event("stop", reason="budget")
            say(f"[{PLAN}] 時間の上限 {BUDGET_SEC}s に達する見込み。止める")
            return 8
        for attempt in range(deps.precall_retries):
            now, loaded = deps.read(), deps.loaded()
            pv = gate.precall_verdict(now, prev, loaded, MODEL)
            if pv.ok:
                break
            store.event("precall_wait", attempt=attempt + 1, reading=now.as_dict(), verdict=pv.as_dict())
            prev = now
            if attempt < deps.precall_retries - 1:
                deps.sleep(deps.precall_wait)
        else:
            store.event("stop", reason="precall_gate", key=spec.key())
            say(f"[{PLAN}] 呼び出し前のゲートが続けて閉じた。止める: {pv.reasons}")
            return 3
        item = by_id[spec.item_id]
        body = payload(spec, item)
        off = deps.log_offset()
        started = time.strftime("%Y-%m-%d %H:%M:%S")
        mon = varrun.Monitor(deps).start()
        res = deps.post(client.endpoint_url("native"), body, DEADLINE_S)
        samples = mon.stop()
        after = deps.read()
        deps.sleep(deps.log_settle)
        parsed, obj = None, None
        if res.http_status == 200:
            try:
                obj = json.loads(res.body)
                parsed = client.parse_response("native", res.body)
            except (ValueError, KeyError, IndexError) as e:
                res.error = f"応答を読めない: {e}"
        try:
            logcheck = ollama_log.check_call(ollama_log.parse_segment(deps.log_read(off)),
                                             parsed and parsed.get("prompt_tokens"), TEMPERATURE, TOP_P)
        except ollama_log.LogRotated as e:
            logcheck = {"sampler_status": "unverifiable", "foreign_requests": None, "error": str(e)}
        outcome = varrun._outcome(res, parsed)
        content = (parsed or {}).get("content") or ""
        choice = parse_choice(content) if content else None
        lp = answer_logprob((obj or {}).get("logprobs"), choice)
        foreign = logcheck.get("foreign_requests")
        seq += 1
        raw_path = store.write_raw(seq, {"key": spec.key(), "request": body, "curl_rc": res.curl_rc,
                                         "http_status": res.http_status, "stderr": res.error, "body": res.body})
        mv = gate.monitor_verdict(samples, now)
        rec = {
            "seq": seq, "key": spec.key(), "spec": asdict(spec), "think_param": body.get("think"),
            "started_at": started,
            "elapsed_sec": round(res.elapsed_sec, 2), "outcome": outcome, "http_status": res.http_status,
            "error": res.error, "finish_reason": parsed and parsed.get("finish_reason"),
            "prompt_tokens": parsed and parsed.get("prompt_tokens"),
            "completion_tokens": parsed and parsed.get("completion_tokens"),
            "thinking_chars": len((parsed or {}).get("thinking") or ""),
            "think_tag_in_content": "</think>" in content, "content": content,
            "choice": choice, **score(item, choice), "logprob": lp,
            "logprobs_present": bool((obj or {}).get("logprobs")),
            "logcheck": logcheck, "contaminated": None if foreign is None else foreign > 0,
            "resources": {"before": now.as_dict(), "after": after.as_dict(),
                          "monitor": [s.as_dict() for s in samples], "monitor_verdict": mv.as_dict()},
            "raw_path": raw_path,
        }
        store.append(rec)
        say(f"  [{seq}] {spec.part} id={spec.item_id} nothink={spec.no_think} format={spec.use_format} "
            f"r={spec.rep}: {outcome} {res.elapsed_sec:.1f}s tokens={rec['completion_tokens']} "
            f"thinking={rec['thinking_chars']} choice={choice!r} in_enum={rec['in_enum']} "
            f"logprobs={rec['logprobs_present']} p={lp.get('joint_p')} sampler={logcheck.get('sampler_status')} "
            f"foreign={foreign}")
        if logcheck.get("sampler_status") == "MISMATCH":
            store.event("stop", reason="sampler_mismatch", logcheck=logcheck)
            return 4
        if gate.emergency(after, block_start):
            deps.stop_model(MODEL)
            store.event("stop", reason="swapouts_emergency", reading=after.as_dict())
            return 5
        if not mv.ok:
            store.event("stop", reason="monitor", verdict=mv.as_dict())
            say(f"[{PLAN}] 呼び出し中の監視で止める: {mv.reasons}")
            return 6
        prev = after
    store.event("finish")
    say(f"[{PLAN}] 完了")
    return 0

def summarize(records: list[dict]) -> str:
    lines = []
    for r in records:
        lp = r.get("logprob") or {}
        lines.append(f"{r['spec']['part']} id={r['spec']['item_id']} nothink={r['spec']['no_think']} "
                     f"format={r['spec']['use_format']} r={r['spec']['rep']}: {r['outcome']} "
                     f"{r['elapsed_sec']}s tok={r['completion_tokens']} think={r['thinking_chars']} "
                     f"choice={r['choice']!r} in_enum={r['in_enum']} c0={r['correct_c0']} "
                     f"p={lp.get('joint_p')} sampler={r['logcheck'].get('sampler_status')}")
    by = collections.defaultdict(list)
    for r in records:
        by[r["spec"]["no_think"]].append(r["elapsed_sec"])
    for k, v in by.items():
        lines.append(f"nothink={k}: n={len(v)} 平均 {sum(v) / len(v):.1f}s 最大 {max(v):.1f}s")
    return "\n".join(lines)

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--summarize", action="store_true")
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--log-path", default=ollama_log.DEFAULT_LOG)
    ap.add_argument("--think-false", action="store_true",
                    help="/no_think の代わりに /api/chat の think: false で思考を切る（計画 h0b-4b・6本）")
    ap.add_argument("--compare", action="store_true",
                    help="考える／考えないを同じ20問で比べる（40本）")
    a = ap.parse_args(argv)
    global PLAN, THINK_PARAM, COMPARE
    if a.think_false and a.compare:
        ap.error("--think-false と --compare は同時に使わない")
    if a.think_false:
        PLAN, THINK_PARAM = "h0b-4b", False
    if a.compare:
        PLAN, THINK_PARAM, COMPARE = "h0c-4b", False, True
    problems = load_problems()
    by_id = {p["id"]: p for p in problems}
    if a.summarize:
        st = varrun.Store(Path(a.out_dir), PLAN)
        st.load()
        print(summarize(st.records) if st.records else "記録が無い")
        return 0
    if a.dry_run:
        for i, s in enumerate(run_specs(problems), 1):
            it = by_id[s.item_id]
            print(f"{i} {s.key()} 表示={it['dateified']} 区分={it['ambiguous']} 候補={candidates(it)}")
        it = by_id[run_specs(problems)[0].item_id]
        print("--- 1本目の payload ---")
        print(json.dumps(payload(run_specs(problems)[0], it), ensure_ascii=False, indent=1))
        try:
            r, loaded = gate.read_now(), gate.loaded_models()
            print(f"[dry-run] load1={r.load1:.2f} swapouts={r.swapouts} usable={r.usable_gib:.2f}GiB loaded={loaded}")
            print(f"[dry-run] 呼び出し前の判定: {gate.precall_verdict(r, None, loaded, MODEL).as_dict()}")
        except Exception as e:
            print(f"[dry-run] 資源を読めない（閉じているものとして扱う）: {e}")
            return 2
        return 0
    return run_probe(problems, Path(a.out_dir), varrun.real_deps(a.log_path))

if __name__ == "__main__":
    sys.exit(main())
