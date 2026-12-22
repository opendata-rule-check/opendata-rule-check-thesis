#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEEP = ("seq", "spec", "started_at", "elapsed_sec", "http_status", "error", "finish_reason", "prompt_tokens",
        "completion_tokens", "thinking_chars", "contaminated", "raw_path")

def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wrapper", required=True)
    ap.add_argument("--chunk", required=True)
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--store", required=True)
    ap.add_argument("--plan-name", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--think", default="on")
    ap.add_argument("--py", default=sys.executable)
    ap.add_argument("--runner", choices=("real", "fake", "plan-only"), default="real")
    ap.add_argument("--fake-spec")
    ap.add_argument("--eout", action="store_true", help="E-out の塊（x_eout_patch の包みを入れて段階2 の道具を回す・F-14）")
    a = ap.parse_args(argv)
    pre = [str(HERE / "x_eout_patch.py"), "--with-syn-plan"] if a.eout else []
    wd, store = Path(a.workdir), Path(a.store)
    wd.mkdir(parents=True, exist_ok=True)
    store.mkdir(parents=True, exist_ok=True)
    ch = [json.loads(x) for x in open(a.chunk, encoding="utf-8") if x.strip()]
    if len(ch) != 1:
        print("1 塊の file ではない", file=sys.stderr)
        return 4
    think = {"on": True, "off": False}.get(a.think, a.think)
    cond = {"name": a.plan_name, "set": ch[0]["set"], "arms": [{"model": a.model, "prompt": a.prompt, "think": think}]}
    (wd / "cond.json").write_text(json.dumps(cond, ensure_ascii=False), encoding="utf-8")
    plan_p = wd / "plan.json"
    with open(wd / "plan.stdout", "wb") as so, open(wd / "plan.stderr", "wb") as se:
        rc = subprocess.run([a.py, "-B", *pre, a.wrapper, "plan", "--chunks", a.chunk, "--conditions", str(wd / "cond.json"),
                             "--out", str(plan_p)], stdout=so, stderr=se).returncode
    if rc != 0 or not plan_p.exists():
        print(f"計画が作れない rc={rc}", file=sys.stderr)
        return 4
    plan = json.loads(plan_p.read_text(encoding="utf-8"))
    if len(plan["runs"]) != 1:
        print("1 塊・1 腕の計画ではない", file=sys.stderr)
        return 4
    key = plan["runs"][0]["key"]
    info = {"runner_version": "rx254-exec-syn/0.2", "eout_patch": bool(a.eout), "plan_md5": plan["plan_md5"], "prompt_md5": plan["runs"][0]["prompt_md5"],
            "store": plan["store"], "md5": plan.get("md5"), "sampling_md5": plan.get("sampling_md5")}
    if a.runner == "plan-only":
        with open(wd / "dry.stdout", "wb") as so, open(wd / "dry.stderr", "wb") as se:
            rc = subprocess.run([a.py, "-B", *pre, a.wrapper, "dry-run", "--plan", str(plan_p), "--chunks", a.chunk],
                                stdout=so, stderr=se).returncode
        (wd / "result.json").write_text(json.dumps({"attempts": [], "info": {**info, "dry_rc": rc}}, ensure_ascii=False),
                                        encoding="utf-8")
        return rc
    env = dict(os.environ, LLM_MODEL=a.model)
    env.pop("X_EOUT", None)
    if a.eout:
        env["X_EOUT"] = "1"
    if a.runner == "real":
        argv2 = [a.py, "-B", *pre, a.wrapper, "run", "--plan", str(plan_p), "--chunks", a.chunk, "--out-dir", str(store)]
    else:
        argv2 = [a.py, "-B", str(HERE / "x_fake_syn.py"), "--wrapper", a.wrapper, "--plan", str(plan_p), "--chunks", a.chunk,
                 "--out-dir", str(store), "--fake-spec", a.fake_spec or ""]
    with open(wd / "run.stdout", "wb") as so, open(wd / "run.stderr", "wb") as se:
        rc = subprocess.run(argv2, stdout=so, stderr=se, env=env).returncode
    recs = []
    rp = store / "runs" / f"{plan['store']}.jsonl"
    if rp.exists():
        recs = [json.loads(x) for x in open(rp, encoding="utf-8") if x.strip()]
    atts = []
    for r in recs:
        if r.get("key") != key:
            continue
        rid = hashlib.md5(json.dumps(r, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        atts.append({"outcome": r.get("outcome", "error"), "content": r.get("content") or "",
                     "elapsed_sec": r.get("elapsed_sec"), "contaminated": bool(r.get("contaminated")),
                     "rid": rid, "extra": {"runner_key": key, **{k: r.get(k) for k in KEEP}}})
    (wd / "result.json").write_text(json.dumps({"attempts": atts, "info": {**info, "rc": rc}}, ensure_ascii=False),
                                    encoding="utf-8")
    return rc

if __name__ == "__main__":
    sys.exit(main())
