#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gx_run as gx

CONDS = ("G-plain", "G-rule", "G-self")
BASE_PROMPT = {"G-plain": "L0", "G-rule": "L3P", "G-self": "L0"}
EXPECT_TOOLS = {"G-plain": set(), "G-rule": set(gx.AGENT_TOOLS), "G-self": set(gx.AGENT_TOOLS + gx.WEB_TOOLS)}
SCHEMA_PLAN = "gx-plan/1"
SCRIPT_VERSION = "gx-batch/1.2"
MAX_ERR_STREAK = 5
MAX_ERR_PER_KEY = 3
DEFAULT_RUN_SEC = 180.0

class Stop(Exception):
    def __init__(self, rc: int, msg: str):
        super().__init__(msg)
        self.rc = rc

def md5_text(s: str) -> str:
    return hashlib.md5(s.encode()).hexdigest()

def md5_file(p: Path) -> str:
    return hashlib.md5(Path(p).read_bytes()).hexdigest()

def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")

def fake_tp(out: Path, sp) -> None:
    sc = sp.sc
    base, errs0 = gx.fict_chunk()
    variants = []

    d2 = json.loads(json.dumps(base))
    j = gx.FICT_COLS
    for e in errs0:
        d2["rows"][e["row"] - 1][j.index(e["column"])] = e["orig"]
    e2 = [{"row": 3, "column": "緯度", "orig": d2["rows"][2][j.index("緯度")], "to": "35°40'50\""},
          {"row": 16, "column": "名称_カナ", "orig": d2["rows"][15][j.index("名称_カナ")], "to": "ﾁﾖﾀﾞｻｸﾗｶｲｶﾝ"}]
    for e in e2:
        d2["rows"][e["row"] - 1][j.index(e["column"])] = e["to"]
    d3 = json.loads(json.dumps(d2))
    for e in e2:
        d3["rows"][e["row"] - 1][j.index(e["column"])] = e["orig"]
    variants = [(base, errs0, 0), (d2, e2, 0), (d3, [], 1)]
    chunks, keys = [], {}
    for n, (d, errs, block) in enumerate(variants, 1):
        sha = hashlib.sha256(f"agent-fake-tp-{n}".encode()).hexdigest()
        cid = f"Tp-{sha[:12]}-{n:02d}"
        c = {"schema": sc.SCHEMA_CHUNK, "set": "Tp", "chunk_id": cid, "base_id": sc.base_id("131016", sha),
             "base_sha256": sha, "lg_code": "131016", "family": "08_aed", "book": "A", "origin": "viol0",
             "row_start": 0, "row_nos": list(range(1, 21)), "columns": list(d["columns"]), "rows": d["rows"],
             "n_errors": len(errs), "n_decoys": 0, "seed": 20261109, "generator_md5": md5_text("agent-fake"),
             "catalog_md5": md5_text("agent-fake-catalog"), "excluded_cells": [], "missing_items": [],
             "dropped_columns": [], "selection": "agent-fake", "block": block, "partition": "seen"}
        sc.validate_chunk(c)
        chunks.append(c)
        keys[cid] = [{"row": e["row"], "column": e["column"]} for e in errs]
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "fake-tp-chunks.jsonl", "w") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    (out / "fake-tp-key.json").write_text(json.dumps(keys, ensure_ascii=False, indent=1))
    print("fake T′:", len(chunks), "塊・区画", [c["block"] for c in chunks], "md5", md5_file(out / "fake-tp-chunks.jsonl")[:12])

def make_plan(chunks_path: Path, sp, seed: int, name: str) -> dict:
    chunks = [c for c in sp.sc.read_chunks(chunks_path) if c["set"] == "Tp"]
    if not chunks:
        raise Stop(4, f"T′ の塊が無い: {chunks_path}")
    if any(not isinstance(c.get("block"), int) for c in chunks):
        raise Stop(4, "区画（block）の無い塊がある")
    runs = []
    for b in sorted({c["block"] for c in chunks}):
        for c in [c for c in chunks if c["block"] == b]:
            conds = list(CONDS)
            random.Random(sp.sc.derive_seed(seed, name, c["chunk_id"])).shuffle(conds)
            for cond in conds:
                p, table = gx.prompts(sp, c, cond, seed)
                runs.append({"i": len(runs), "block": b, "chunk_id": c["chunk_id"], "cond": cond,
                             "key": f"gx|{name}|Tp|{gx.MODEL}|{c['chunk_id']}|{cond}",
                             "prompt_md5": md5_text(p), "table_md5": md5_text(table)})
    plan = {"schema": SCHEMA_PLAN, "name": name, "set": "Tp", "seed": seed, "model": gx.MODEL, "effort": gx.EFFORT,
            "chunks_file": str(chunks_path), "chunks_md5": md5_file(chunks_path), "n_chunks": len(chunks),
            "blocks": sorted({c["block"] for c in chunks}), "conds": list(CONDS),
            "suffix_md5": {"SUFFIX_FILE": md5_text(gx.SUFFIX_FILE), "SUFFIX_SELF": md5_text(gx.SUFFIX_SELF)},
            "caps": {"max_turns": gx.MAX_TURNS, "deadline_sec": gx.DEADLINE_SEC, "max_output_tokens": gx.MAX_OUTPUT_TOKENS,
                     "web_caps": gx.WEB_CAPS, "max_budget_usd": gx.MAX_BUDGET_USD},
            "blocklist_md5": {p.name: md5_file(p) for p in sorted((HERE / "blocklist").glob("*.txt"))},
            "script_md5": {"gx_run.py": md5_file(HERE / "gx_run.py"), "gx_batch.py": md5_file(Path(__file__))},
            "runs": runs}
    plan["plan_md5"] = md5_text(json.dumps({k: v for k, v in plan.items() if k != "plan_md5"}, ensure_ascii=False,
                                           sort_keys=True))
    return plan

def read_go(go: Path | None, plan: dict, cli_version: str) -> dict:
    if go is None or not Path(go).exists():
        raise Stop(13, "go の file が無い。1 本も送っていない")
    kv = {}
    for ln in Path(go).read_text().splitlines():
        if "=" in ln and not ln.lstrip().startswith("#"):
            k, v = ln.split("=", 1)
            kv[k.strip()] = v.strip()
    if kv.get("plan_md5") != plan["plan_md5"]:
        raise Stop(13, "go の file の plan_md5 が計画と違う。1 本も送っていない")
    if not kv.get("claude_version") or kv["claude_version"] not in cli_version:
        raise Stop(13, f"go の file の claude_version が実物（{cli_version}）と違う。1 本も送っていない")
    if not kv.get("user_yes"):
        raise Stop(13, "go の file に user_yes が無い。1 本も送っていない")
    return kv

def fake_result(cond: str, outcome: str, content: str) -> dict:
    tools = sorted(EXPECT_TOOLS[cond])
    model = "claude-opus-5-5" if outcome == "badmodel" else gx.MODEL
    init = {"_type": "SystemMessage", "subtype": "init", "data": {"model": gx.MODEL, "tools": tools, "mcp_servers": [],
                                                                  "claude_code_version": "fake", "cwd": "/fake"}}
    asst = {"_type": "AssistantMessage", "model": model, "content": [{"_type": "TextBlock", "text": content}]}
    res = {"_type": "ResultMessage", "subtype": "success", "is_error": False, "num_turns": 1, "stop_reason": "end_turn",
           "result": content, "usage": {"input_tokens": 1, "output_tokens": 1}, "model_usage": {gx.MODEL: {}},
           "total_cost_usd": 0.0, "permission_denials": []}
    if outcome == "max_turns":
        res.update(subtype="error_max_turns", is_error=True, result=None)
    elif outcome == "budget":
        res.update(subtype="error_max_budget_usd", is_error=True, result=None)
    elif outcome == "max_tokens":
        res.update(stop_reason="max_tokens")
    elif outcome == "error":
        return {"msgs": [init], "guard_log": [], "elapsed": 0.05, "outcome": None}
    return {"msgs": [init, asst, res], "guard_log": [], "elapsed": 0.05, "outcome": "timeout" if outcome == "timeout" else None}

def fake_elapsed(r: dict, sec: float | None) -> dict:
    if sec is not None:
        r["elapsed"] = sec
    return r

class Batch:
    def __init__(self, a, sp, plan: dict, chunks: dict, go: dict, fake: dict | None):
        self.a, self.sp, self.plan, self.chunks, self.go, self.fake = a, sp, plan, chunks, go, fake
        self.out = Path(a.out).expanduser()
        (self.out / "raw").mkdir(parents=True, exist_ok=True)
        self.runs_path = self.out / "runs.jsonl"
        self.records = [json.loads(x) for x in open(self.runs_path)] if self.runs_path.exists() else []
        self.err_streak, self.err_key = 0, {}
        self.fake_n = {}
        self.stop_at = datetime.fromisoformat(a.stop_at) if a.stop_at else None
        self.sem = asyncio.Semaphore(a.parallel)
        self.lock = asyncio.Lock()
        self.score = sp_score()

    def recs(self, key: str) -> list[dict]:
        return [r for r in self.records if r.get("key") == key]

    def settled(self, key: str) -> bool:
        return self.score.unsettled_reason(self.recs(key)) is None

    def stop_file(self) -> bool:
        return (self.out / "STOP").exists()

    def past_deadline(self) -> bool:
        return self.stop_at is not None and datetime.now().astimezone() >= self.stop_at

    def est_block_sec(self, n: int) -> float:
        el = [r["elapsed_sec"] for r in self.records if r.get("outcome") in ("ok", "length", "timeout")]
        per = statistics.median(el) if el else DEFAULT_RUN_SEC
        return per * n * 1.3 / self.a.parallel

    async def one(self, run: dict) -> None:
        async with self.sem:
            if self.stop_file() or self.past_deadline():
                return
            c = self.chunks[run["chunk_id"]]
            prompt, table = gx.prompts(self.sp, c, run["cond"], self.plan["seed"])
            if md5_text(prompt) != run["prompt_md5"]:
                raise Stop(4, f"指示の文の md5 が計画と違う: {run['key']}")
            async with self.lock:
                seq = len(self.records) + 1
                self.records.append({"key": "__reserved__", "seq": seq})
            sbx = gx.SBX_ROOT / f"{self.plan['name']}-{seq:05d}"
            shutil.rmtree(sbx, ignore_errors=True)
            sbx.mkdir(parents=True)
            if run["cond"] != "G-plain":
                (sbx / "table.csv").write_text(table)
            started, l0 = now_iso(), round(os.getloadavg()[0], 2)
            if self.fake is not None:
                n = self.fake_n.get(run["key"], 0)
                self.fake_n[run["key"]] = n + 1
                seq_out = self.fake.get(run["key"].split("|")[-2] + "|" + run["cond"], ["ok"])
                oc = seq_out[min(n, len(seq_out) - 1)]
                content = '{"findings": []}' if oc != "unparsed" else "（読めない）"
                r = fake_elapsed(fake_result(run["cond"], oc, content), self.fake.get("_elapsed"))
                if self.fake.get("_stop_after") and seq >= self.fake["_stop_after"]:
                    (self.out / "STOP").write_text("fake")
            else:
                r = await gx.run_one(run["cond"], prompt, sbx)
            l1 = round(os.getloadavg()[0], 2)
            api_src = sbx.parent / (sbx.name + "-api")
            if api_src.exists():
                shutil.copytree(api_src, self.out / "raw" / f"{seq:05d}-api", dirs_exist_ok=True)
                shutil.rmtree(api_src, ignore_errors=True)
            shutil.rmtree(sbx, ignore_errors=True)
            with open(self.out / "raw" / f"{seq:05d}.jsonl", "w") as f:
                for m in r["msgs"]:
                    f.write(json.dumps(m, ensure_ascii=False) + "\n")
                f.write(json.dumps({"_type": "guard_log", "entries": r["guard_log"]}, ensure_ascii=False) + "\n")
            s = gx.summarize(r)
            findings = self.sp.hb.parse_findings(s["content"]) if s["content"] else None
            bad = []
            if s["outcome"] != "error":
                if s["init"].get("model") != gx.MODEL:
                    bad.append(f"init.model={s['init'].get('model')}")
                if set(s["init"].get("tools") or []) != EXPECT_TOOLS[run["cond"]]:
                    bad.append(f"init.tools={sorted(s['init'].get('tools') or [])}")
                if s["init"].get("mcp_servers"):
                    bad.append("mcp_servers が空でない")

                syn_ok = s["outcome"] in ("length", "error")
                if any(m != gx.MODEL and not (m == "<synthetic>" and syn_ok) for m in s["assistant_models"]):
                    bad.append(f"assistant の model={s['assistant_models']}")
            rec = {"seq": seq, "key": run["key"], "plan_md5": self.plan["plan_md5"], "attempt": len(self.recs(run["key"])) + 1,
                   "syn": {"chunk_id": run["chunk_id"], "set": "Tp", "block": run["block"], "model": gx.MODEL,
                           "prompt": BASE_PROMPT[run["cond"]], "arm": run["cond"], "think": "adaptive", "role": "gx"},
                   "started_at": started, "prompt_md5": run["prompt_md5"], "table_md5": run["table_md5"],
                   "findings": findings, "contaminated": bool(bad), "check_bad": bad, **s,
                   "load1": {"before": l0, "after": l1},
                   "ref": {"script": SCRIPT_VERSION, "gx_run": gx.SCRIPT_VERSION, "cli": str(gx.CLI),
                           "fake": self.fake is not None, "go_user_yes_md5": md5_text(self.go.get("user_yes", ""))}}
            async with self.lock:
                self.records = [x for x in self.records if not (x.get("key") == "__reserved__" and x.get("seq") == seq)]
                self.records.append(rec)
                with open(self.runs_path, "a") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                if s["outcome"] == "error":
                    self.err_streak += 1
                    self.err_key[run["key"]] = self.err_key.get(run["key"], 0) + 1
                else:
                    self.err_streak = 0
            print(f"  [{seq}] b{run['block']} {run['chunk_id'][-15:]} {run['cond']}: {s['outcome']}"
                  f"{'' if findings is not None or s['outcome'] != 'ok' else '(unparsed)'} {s['elapsed_sec']}s"
                  f" calls={s['n_tool_calls']}" + (f" 🔴 {bad}" if bad else ""), flush=True)
            if bad:
                raise Stop(10, f"照らしの不合格（seq {seq}）: {bad}")
            if self.err_streak >= MAX_ERR_STREAK:
                raise Stop(8, f"送る側の失敗が {self.err_streak} 本続いた")

    async def go_all(self) -> int:
        for b in self.plan["blocks"]:
            block_runs = [r for r in self.plan["runs"] if r["block"] == b]
            left = [r for r in block_runs if not self.settled(r["key"])]
            if not left:
                continue
            if self.stop_file():
                raise Stop(9, "STOP が在る（区画の境）")
            if self.stop_at is not None:
                eta = time.time() + self.est_block_sec(len(left))
                if eta >= self.stop_at.timestamp():
                    raise Stop(12, f"区画 {b} を始めると --stop-at を越える見込み（残り {len(left)} 本）。区画の境で止めた")
            print(f"区画 {b}: {len(left)} / {len(block_runs)} 本", flush=True)
            while True:
                left = [r for r in block_runs if not self.settled(r["key"]) and self.err_key.get(r["key"], 0) < MAX_ERR_PER_KEY]
                if not left:
                    break
                await asyncio.gather(*(self.one(r) for r in left))
                if self.stop_file():
                    raise Stop(9, "STOP が在る（走っていた本は書いた）")
                if self.past_deadline():
                    raise Stop(12, "--stop-at を過ぎた（この区画は済んでいない＝解析に入れない）")
            if any(not self.settled(r["key"]) for r in block_runs):
                raise Stop(8, f"区画 {b} に、送る側の失敗で確定しない key が残った")
        return 0

def sp_score():
    import score
    return score

def status(plan: dict, out: Path, sp) -> None:
    recs = [json.loads(x) for x in open(out / "runs.jsonl")] if (out / "runs.jsonl").exists() else []
    sc_ = sp_score()
    by = {}
    for r in recs:
        by.setdefault(r["key"], []).append(r)
    rows = {}
    for run in plan["runs"]:
        rs = by.get(run["key"], [])
        st = "settled" if sc_.unsettled_reason(rs) is None else (sc_.unsettled_reason(rs) if rs else "not_run")
        t = rows.setdefault((run["block"], run["cond"]), {"n": 0})
        t["n"] += 1
        t[st] = t.get(st, 0) + 1
    oc = {}
    for r in recs:
        oc[r["outcome"]] = oc.get(r["outcome"], 0) + 1
    print(json.dumps({"plan_md5": plan["plan_md5"][:12], "records": len(recs), "outcomes": oc,
                      "unparsed_ok": sum(1 for r in recs if r["outcome"] == "ok" and r.get("findings") is None),
                      "by_block_cond": {f"b{b}|{c}": v for (b, c), v in sorted(rows.items())},
                      "elapsed_median": statistics.median([r["elapsed_sec"] for r in recs]) if recs else None,
                      "guard_denied": sum(r.get("guard", {}).get("denied", 0) for r in recs if isinstance(r.get("guard"), dict))},
                     ensure_ascii=False, indent=1))

def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fake-tp")
    f.add_argument("--out", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--chunks", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--name", default="gx-Tp")
    p.add_argument("--seed", type=int, default=None)
    r = sub.add_parser("run")
    r.add_argument("--plan", required=True)
    r.add_argument("--chunks", required=True)
    r.add_argument("--go")
    r.add_argument("--out", required=True)
    r.add_argument("--parallel", type=int, default=3, choices=[1, 2, 3])
    r.add_argument("--stop-at", default=None, help="ISO 8601（時差つき）。例 2026-11-15T06:00:00+09:00")
    r.add_argument("--fake", default=None, help="試しだけ: 結果の筋書きの JSON（Sonnet を呼ばない）")
    s = sub.add_parser("status")
    s.add_argument("--plan", required=True)
    s.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    sp = gx.load_repo()
    try:
        if a.cmd == "fake-tp":
            fake_tp(Path(a.out), sp)
            return 0
        if a.cmd == "plan":
            plan = make_plan(Path(a.chunks).resolve(), sp, sp.DEFAULT_SEED if a.seed is None else a.seed, a.name)
            Path(a.out).write_text(json.dumps(plan, ensure_ascii=False, indent=1))
            print("plan_md5", plan["plan_md5"], "runs", len(plan["runs"]), "blocks", plan["blocks"])
            return 0
        plan = json.loads(Path(a.plan).read_text())
        if a.cmd == "status":
            status(plan, Path(a.out), sp)
            return 0
        if md5_file(Path(a.chunks)) != plan["chunks_md5"]:
            raise Stop(4, "塊の file の md5 が計画と違う")
        chunks = {c["chunk_id"]: c for c in sp.sc.read_chunks(a.chunks)}
        cli_v = subprocess.run([str(gx.CLI), "-v"], capture_output=True, text=True, timeout=60, cwd="/",
                               env={k: os.environ[k] for k in gx.ENV_ALLOW if k in os.environ}).stdout.strip()
        go = read_go(Path(a.go) if a.go else None, plan, cli_v)
        fake = json.loads(Path(a.fake).read_text()) if a.fake else None
        b = Batch(a, sp, plan, chunks, go, fake)
        with open(b.out / "events.jsonl", "a") as ev:
            ev.write(json.dumps({"at": now_iso(), "event": "start", "plan_md5": plan["plan_md5"], "cli": cli_v,
                                 "parallel": a.parallel, "stop_at": a.stop_at, "fake": bool(fake)}, ensure_ascii=False) + "\n")
        rc = asyncio.run(b.go_all())
        msg = "済"
    except Stop as e:
        rc, msg = e.rc, str(e)
    except Exception as e:
        import traceback
        traceback.print_exc()
        rc, msg = 7, f"予期しない例外: {type(e).__name__}: {str(e)[:300]}"
    if a.cmd == "run":
        Path(a.out).mkdir(parents=True, exist_ok=True)
        with open(Path(a.out) / "events.jsonl", "a") as ev:
            ev.write(json.dumps({"at": now_iso(), "event": "end", "rc": rc, "msg": msg}, ensure_ascii=False) + "\n")
    print(f"rc={rc} {msg}")
    return rc

if __name__ == "__main__":
    raise SystemExit(main())
