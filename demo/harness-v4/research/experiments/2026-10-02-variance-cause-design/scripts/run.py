"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import collections
import json
import statistics
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import client
import gate
import ollama_log
from classify import classify_call
from plans import (
    CALL_DEADLINE_S,
    EXP_0913,
    EXP_DIR,
    Plan,
    build_prompt,
    get_plan,
    items_for,
    load_problems,
)

sys.path.insert(0, str(EXP_0913 / "scripts"))
from common import normalize_answer, parse_answer

CHECK_RESOURCES = HERE.parents[1] / "2026-09-13-finetune-feasibility" / "scripts" / "check_resources.sh"
DEFAULT_OUT = EXP_DIR / "output"
DONE_OUTCOMES = ("ok", "length", "timeout")

RETRY_ONCE = False
MAX_TRIES = 2
TRIED_OUTCOMES = ("ok", "length", "timeout")

def readable(rec: dict) -> bool:
    ""
    if "findings" in rec:
        return isinstance(rec["findings"], list)
    if "choice" in rec:
        return rec["choice"] is not None
    if "answers" in rec:
        return bool(rec["answers"])
    return True

@dataclass
class Deps:
    read: Callable[[], gate.Reading]
    loaded: Callable[[], list[str]]
    block_gate: Callable[[], tuple[int, str]]
    post: Callable[[str, dict, int], client.HttpResult]
    log_offset: Callable[[], int]
    log_read: Callable[[int], str]
    sleep: Callable[[float], None]
    clock: Callable[[], float]
    stop_model: Callable[[str], None]
    monitor_interval: float = 30.0
    precall_retries: int = 3
    precall_wait: float = 60.0
    log_settle: float = 1.0

def real_deps(log_path: str) -> Deps:
    def block_gate() -> tuple[int, str]:
        r = subprocess.run(["/bin/bash", str(CHECK_RESOURCES)], capture_output=True, text=True, timeout=400)
        return r.returncode, r.stdout + r.stderr

    def stop_model(model: str) -> None:
        subprocess.run(["ollama", "stop", model], capture_output=True, text=True, timeout=60)

    return Deps(
        read=gate.read_now,
        loaded=gate.loaded_models,
        block_gate=block_gate,
        post=client.post_json,
        log_offset=lambda: ollama_log.offset(log_path),
        log_read=lambda off: ollama_log.read_segment(off, log_path),
        sleep=time.sleep,
        clock=time.monotonic,
        stop_model=stop_model,
    )

class Monitor:
    ""

    def __init__(self, deps: Deps):
        self.deps = deps
        self.samples: list[gate.Reading] = []
        self.errors: list[str] = []
        self._stop = threading.Event()
        self._th = threading.Thread(target=self._loop, daemon=True)

    def _loop(self) -> None:
        while not self._stop.wait(self.deps.monitor_interval):
            try:
                self.samples.append(self.deps.read())
            except Exception as e:
                self.errors.append(str(e))

    def start(self) -> "Monitor":
        self._th.start()
        return self

    def stop(self) -> list[gate.Reading]:
        self._stop.set()
        self._th.join(timeout=5)
        return self.samples

@dataclass
class Store:
    out_dir: Path
    plan: str
    records: list[dict] = field(default_factory=list)

    @property
    def runs(self) -> Path:
        return self.out_dir / "runs" / f"{self.plan}.jsonl"

    @property
    def events(self) -> Path:
        return self.out_dir / "runs" / f"{self.plan}.events.jsonl"

    @property
    def raw_dir(self) -> Path:
        return self.out_dir / "raw" / self.plan

    def load(self) -> None:
        self.records = []
        if self.runs.exists():
            with open(self.runs, encoding="utf-8") as f:
                self.records = [json.loads(line) for line in f if line.strip()]

    def done_keys(self) -> set[str]:
        if not RETRY_ONCE:
            return {r["key"] for r in self.records
                    if r.get("outcome") in DONE_OUTCOMES and r.get("contaminated") is not True}
        tries: dict[str, int] = {}
        ok: set[str] = set()
        for r in self.records:
            if r.get("contaminated") is True or r.get("outcome") not in TRIED_OUTCOMES:
                continue
            tries[r["key"]] = tries.get(r["key"], 0) + 1
            if r["outcome"] == "ok" and readable(r):
                ok.add(r["key"])
        return ok | {k for k, n in tries.items() if n >= MAX_TRIES}

    def tries(self, key: str) -> int:
        ""
        return sum(1 for r in self.records if r.get("key") == key and r.get("contaminated") is not True
                   and r.get("outcome") in TRIED_OUTCOMES)

    def unsettled(self, keys) -> dict[str, int]:
        ""
        done = self.done_keys()
        by: dict[str, list[dict]] = collections.defaultdict(list)
        for r in self.records:
            by[r.get("key")].append(r)
        out = {"one_try": 0, "error": 0, "contaminated": 0, "none": 0}
        for k in dict.fromkeys(keys):
            if k in done:
                continue
            rs = by.get(k, [])
            clean = [r for r in rs if r.get("contaminated") is not True]
            if any(r.get("outcome") in TRIED_OUTCOMES for r in clean):
                out["one_try"] += 1
            elif any(r.get("outcome") == "error" for r in clean):
                out["error"] += 1
            elif any(r.get("contaminated") is True for r in rs):
                out["contaminated"] += 1
            else:
                out["none"] += 1
        return out

    def append(self, rec: dict) -> None:
        self.runs.parent.mkdir(parents=True, exist_ok=True)
        with open(self.runs, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.records.append(rec)

    def event(self, kind: str, **kw) -> None:
        self.events.parent.mkdir(parents=True, exist_ok=True)
        with open(self.events, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind, **kw},
                               ensure_ascii=False) + "\n")

    def write_raw(self, seq: int, obj: dict) -> str:
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        p = self.raw_dir / f"{seq:04d}.json"
        p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
        return str(p.relative_to(self.out_dir))

def _payload(spec, prompt: str) -> dict:
    if spec.endpoint == "openai":
        return client.openai_payload(spec.model, prompt, spec.temperature, spec.top_p, spec.max_tokens)
    return client.native_chat_payload(spec.model, prompt, spec.temperature, spec.top_p, spec.max_tokens, spec.think)

def _score(items: list[dict], content: str) -> tuple[list[dict], str | None]:
    if "</think>" in content:

        content = content.rsplit("</think>", 1)[1]
    keys = [str(i + 1) for i in range(len(items))]
    parsed = parse_answer(content, keys)
    answers = []
    for i, p in enumerate(items):
        raw = parsed.get(str(i + 1))
        norm = normalize_answer(raw)
        answers.append({
            "id": p["id"], "dateified": p["dateified"], "true_value": p["true_value"],
            "candidates": p["candidates"], "ambiguous": p["ambiguous"],
            "raw_answer": raw, "normalized_answer": norm, "correct": norm == p["true_value"],
        })
    return answers, classify_call(answers)

def _outcome(res: client.HttpResult, parsed: dict | None) -> str:
    if res.timed_out:
        return "timeout"
    if res.http_status != 200 or parsed is None:
        return "error"
    if parsed.get("finish_reason") == "length":
        return "length"
    return "ok"

def execute(plan: Plan, out_dir: Path, deps: Deps, problems: list[dict], say=print) -> int:
    store = Store(out_dir, plan.name)
    store.load()
    done = store.done_keys()
    todo = [s for s in plan.specs if s.key() not in done]
    if not todo:
        say(f"[{plan.name}] 全 {len(plan.specs)} 本が完了済み")
        return 0
    models = {s.model for s in todo}
    if len(models) != 1:
        raise ValueError(f"1つの計画に複数のモデルが混ざっている: {models}")
    model = todo[0].model

    rc, out = deps.block_gate()
    v = gate.block_start_verdict(rc, out)
    store.event("block_gate", verdict=v.as_dict(), output=out[-2000:])
    say(out.rstrip())
    if not v.ok:
        say(f"[{plan.name}] 開始時のゲートが閉じている。何も送らずに終わる: {v.reasons}")
        return 2
    now = deps.read()
    loaded = deps.loaded()
    v = gate.load_model_verdict(model, now.usable_gib, loaded)
    store.event("load_model_gate", reading=now.as_dict(), loaded=loaded, verdict=v.as_dict())
    if not v.ok:
        say(f"[{plan.name}] モデルを読み込めない: {v.reasons}")
        return 2

    block_start = prev = now
    t_start = deps.clock()
    streak: dict[str, int] = collections.Counter()
    retried: set[str] = set()
    queue = list(todo)
    seq = len(store.records)

    prev_key: str | None = None
    last_end: int | None = None
    while queue:
        spec = queue.pop(0)
        if plan.budget_sec is not None and (deps.clock() - t_start) + CALL_DEADLINE_S > plan.budget_sec:
            store.event("stop", reason="budget", elapsed=deps.clock() - t_start)
            say(f"[{plan.name}] 時間の上限 {plan.budget_sec}s に達する見込み。止める")
            return 8
        for attempt in range(deps.precall_retries):
            now = deps.read()
            loaded = deps.loaded()
            pv = gate.precall_verdict(now, prev, loaded, model)
            if pv.ok:
                break
            store.event("precall_wait", attempt=attempt + 1, reading=now.as_dict(), verdict=pv.as_dict())
            prev = now
            if attempt < deps.precall_retries - 1:
                deps.sleep(deps.precall_wait)
        else:
            store.event("stop", reason="precall_gate", key=spec.key())
            say(f"[{plan.name}] 呼び出し前のゲートが {deps.precall_retries} 回続けて閉じた。止める: {pv.reasons}")
            return 3

        items = items_for(spec, problems)
        prompt = build_prompt(spec.prompt_variant, items)
        payload = _payload(spec, prompt)
        gap_requests = None
        if last_end is not None:

            try:
                gap_requests = len(ollama_log.parse_segment(deps.log_read(last_end)).gen_requests)
            except ollama_log.LogRotated:
                gap_requests = None
        off = deps.log_offset()
        started = time.strftime("%Y-%m-%d %H:%M:%S")
        mon = Monitor(deps).start()
        res = deps.post(client.endpoint_url(spec.endpoint), payload, CALL_DEADLINE_S)
        samples = mon.stop()
        after = deps.read()
        deps.sleep(deps.log_settle)
        parsed = None
        if res.http_status == 200:
            try:
                parsed = client.parse_response(spec.endpoint, res.body)
            except (ValueError, KeyError, IndexError) as e:
                res.error = f"応答を読めない: {e}"
        try:
            seg = ollama_log.parse_segment(deps.log_read(off))
            logcheck = ollama_log.check_call(seg, parsed and parsed.get("prompt_tokens"),
                                             spec.temperature, spec.top_p)
        except ollama_log.LogRotated as e:
            logcheck = {"sampler_status": "unverifiable", "foreign_requests": None, "error": str(e)}
        outcome = _outcome(res, parsed)
        answers, cls = ([], None)
        if parsed is not None and parsed.get("content"):
            answers, cls = _score(items, parsed["content"])
        foreign = logcheck.get("foreign_requests")
        contaminated = None if foreign is None else foreign > 0
        seq += 1
        raw_path = store.write_raw(seq, {
            "key": spec.key(), "request": payload, "curl_rc": res.curl_rc,
            "http_status": res.http_status, "stderr": res.error, "body": res.body,
        })
        mv = gate.monitor_verdict(samples, now)
        rec = {
            "seq": seq, "key": spec.key(), "spec": spec.as_dict(), "started_at": started,
            "elapsed_sec": round(res.elapsed_sec, 2), "outcome": outcome,
            "http_status": res.http_status, "curl_rc": res.curl_rc, "error": res.error,
            "finish_reason": parsed and parsed.get("finish_reason"),
            "prompt_tokens": parsed and parsed.get("prompt_tokens"),
            "completion_tokens": parsed and parsed.get("completion_tokens"),
            "thinking_chars": len(parsed["thinking"]) if parsed and parsed.get("thinking") else 0,
            "content": parsed and parsed.get("content"),
            "class": cls, "n_correct": sum(a["correct"] for a in answers), "answers": answers,
            "logcheck": logcheck, "contaminated": contaminated,
            "resources": {"before": now.as_dict(), "after": after.as_dict(),
                          "monitor": [s.as_dict() for s in samples], "monitor_errors": mon.errors,
                          "monitor_verdict": mv.as_dict()},
            "raw_path": raw_path,
            "covariates": {
                "model_loaded_during_call": (logcheck.get("model_loads_in_segment") or 0) > 0,
                "prev_key": prev_key,
                "prev_same_prompt": prev_key is not None and prev_key.rsplit("|r", 1)[0] == spec.condition(),
                "gen_requests_since_prev_call": gap_requests,
            },
        }
        store.append(rec)
        say(f"  [{seq}] {spec.part} {spec.prompt_variant} t={spec.temperature:g} b={spec.batch_idx} "
            f"items={len(items)} r={spec.rep}: {outcome} {res.elapsed_sec:.1f}s "
            f"tokens={rec['completion_tokens']} class={cls} correct={rec['n_correct']}/{len(items)} "
            f"sampler={logcheck.get('sampler_status')} foreign={foreign}")

        if logcheck.get("sampler_status") == "MISMATCH":
            store.event("stop", reason="sampler_mismatch", key=spec.key(), logcheck=logcheck)
            say(f"[{plan.name}] 🔴 sampler が要求と違う。ここまでの結果を使わずに止める: {logcheck}")
            return 4
        if gate.emergency(after, block_start):
            deps.stop_model(model)
            store.event("stop", reason="swapouts_emergency", reading=after.as_dict())
            say(f"[{plan.name}] 🔴 swapouts が {gate.SWAPOUT_STOP} を超えて増えた。ollama stop {model}")
            return 5
        if not mv.ok:
            store.event("stop", reason="monitor", verdict=mv.as_dict())
            say(f"[{plan.name}] 呼び出し中の監視で止める: {mv.reasons}")
            return 6
        cond = spec.condition()
        if outcome in ("timeout", "error"):
            streak[cond] += 1
            if streak[cond] >= 2:
                store.event("stop", reason="consecutive_failures", condition=cond)
                say(f"[{plan.name}] 同じ条件で失敗が2本続いた。止める: {cond}")
                return 7
        else:
            streak[cond] = 0
        if contaminated and spec.key() not in retried:
            retried.add(spec.key())
            queue.append(spec)
        prev = after
        prev_key = spec.key()
        try:
            last_end = deps.log_offset()
        except OSError:
            last_end = None
    store.event("finish")
    say(f"[{plan.name}] 完了")
    return 0

def summarize(records: list[dict]) -> str:
    lines = []
    by_part = collections.defaultdict(list)
    for r in records:
        by_part[(r["spec"]["part"], r["spec"]["prompt_variant"], r["spec"]["temperature"],
                 r["spec"]["endpoint"], r["spec"]["think"])].append(r)
    for k, rs in sorted(by_part.items(), key=lambda kv: str(kv[0])):
        toks = [r["completion_tokens"] for r in rs if r.get("completion_tokens") is not None]
        els = [r["elapsed_sec"] for r in rs]
        lines.append(
            f"{k}: n={len(rs)} outcome={dict(collections.Counter(r['outcome'] for r in rs))} "
            f"class={dict(collections.Counter(r['class'] for r in rs))} "
            f"tokens(mean/max)={statistics.mean(toks):.0f}/{max(toks)} " if toks else f"{k}: n={len(rs)} tokens=なし "
        )
        lines[-1] += (f"elapsed(mean/max)={statistics.mean(els):.1f}/{max(els):.1f}s "
                      f"contaminated={sum(1 for r in rs if r.get('contaminated'))} "
                      f"sampler={dict(collections.Counter(r['logcheck'].get('sampler_status') for r in rs))}")

    groups = collections.defaultdict(list)
    for r in records:
        if r["outcome"] in DONE_OUTCOMES and r["answers"]:
            groups[r["key"].rsplit("|r", 1)[0]].append(tuple(a["normalized_answer"] for a in r["answers"]))
    for cond, vecs in groups.items():
        if len(vecs) >= 2:
            lines.append(f"反復の一致: {cond}: {len(vecs)}本中 異なる答えの並び {len(set(vecs))} 通り")
    return "\n".join(lines)

def dry_run(plan: Plan, problems: list[dict], log_path: str, say=print) -> int:
    say(f"[dry-run] 計画 {plan.name}: {len(plan.specs)} 本 / 時間の上限 {plan.budget_sec}s / 生成はしない")
    for n in plan.notes:
        say(f"  - {n}")
    for i, s in enumerate(plan.specs, 1):
        prompt = build_prompt(s.prompt_variant, items_for(s, problems))
        say(f"  {i:3d} {s.part} {s.model} {s.endpoint} {s.prompt_variant} t={s.temperature:g} p={s.top_p:g} "
            f"think={s.think} b={s.batch_idx} items={len(s.item_ids)} r={s.rep} prompt_chars={len(prompt)}")
    try:
        r = gate.read_now()
        loaded = gate.loaded_models()
        say(f"[dry-run] 資源の実測: load1={r.load1:.2f} swapouts={r.swapouts} usable={r.usable_gib:.2f}GiB "
            f"free={r.free_gib:.2f}GiB loaded={loaded}")
        say(f"[dry-run] 呼び出し前の判定: {gate.precall_verdict(r, None, loaded, plan.specs[0].model).as_dict()}")
        say(f"[dry-run] 読み込みの判定: {gate.load_model_verdict(plan.specs[0].model, r.usable_gib, loaded).as_dict()}")
        say(f"[dry-run] ログ {log_path}: {ollama_log.offset(log_path)} バイト")
    except Exception as e:
        say(f"[dry-run] 資源・ログを読めない(ゲートは閉じているものとして扱う): {e}")
        return 2
    say("[dry-run] 開始時のゲート(check_resources.sh、3分)は dry-run では走らせない")
    return 0

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--summarize", action="store_true")
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--log-path", default=ollama_log.DEFAULT_LOG)
    a = ap.parse_args(argv)
    problems = load_problems()
    plan = get_plan(a.plan, problems)
    if a.dry_run:
        return dry_run(plan, problems, a.log_path)
    if a.summarize:
        st = Store(Path(a.out_dir), plan.name)
        st.load()
        print(summarize(st.records) if st.records else "記録が無い")
        return 0
    return execute(plan, Path(a.out_dir), real_deps(a.log_path), problems)

if __name__ == "__main__":
    sys.exit(main())
