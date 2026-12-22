#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = Path(__file__).resolve().parents[3] / ("code/harness-v4/research/investigations/"
                         "2026-10-21-synthetic-eval-design/scripts")
VERSION = "rx254-exec-cell/1"

def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    for k in ("--chunks", "--rule-out", "--workdir", "--store", "--plan-name", "--model"):
        ap.add_argument(k, required=True)
    ap.add_argument("--think", default="on")
    ap.add_argument("--rules", default="L3P", choices=("L3P", "L3R"))
    ap.add_argument("--set", default="Tp")
    ap.add_argument("--py", default=sys.executable)
    ap.add_argument("--runner", choices=("real", "fake"), default="real")
    ap.add_argument("--fake-spec")
    a = ap.parse_args(argv)
    wd, store = Path(a.workdir), Path(a.store)
    wd.mkdir(parents=True, exist_ok=True)
    store.mkdir(parents=True, exist_ok=True)
    think = {"on": True, "off": False}.get(a.think, a.think)
    cond = {"name": a.plan_name, "set": a.set, "arms": [{"model": a.model, "think": think, "rules": a.rules}]}
    (wd / "cond.json").write_text(json.dumps(cond, ensure_ascii=False), encoding="utf-8")
    plan_p = wd / "plan.json"
    cell = str(SCRIPTS / "syn_cell.py")
    with open(wd / "plan.stdout", "wb") as so, open(wd / "plan.stderr", "wb") as se:
        rc = subprocess.run([a.py, "-B", cell, "plan", "--chunks", a.chunks, "--rule-out", a.rule_out, "--conditions",
                             str(wd / "cond.json"), "--out", str(plan_p)], stdout=so, stderr=se).returncode
    if rc != 0 or not plan_p.exists():
        print(f"計画が作れない rc={rc}", file=sys.stderr)
        return 4
    plan = json.loads(plan_p.read_text(encoding="utf-8"))
    env = dict(os.environ, LLM_MODEL=a.model)
    if a.runner == "real":
        argv2 = [a.py, "-B", cell, "run", "--plan", str(plan_p), "--chunks", a.chunks, "--rule-out", a.rule_out, "--out-dir", str(store)]
    else:
        argv2 = [a.py, "-B", str(HERE / "x_fake_cell.py"), "--plan", str(plan_p), "--chunks", a.chunks, "--rule-out", a.rule_out,
                 "--out-dir", str(store), "--fake-spec", a.fake_spec or ""]
    with open(wd / "run.stdout", "wb") as so, open(wd / "run.stderr", "wb") as se:
        rc = subprocess.run(argv2, stdout=so, stderr=se, env=env).returncode
    info = {"runner_version": VERSION, "plan_md5": plan["plan_md5"], "store": plan["store"], "rc": rc,
            "n_runs_planned": "（計画の file の runs の長さ・人は数を書かない）"}
    (wd / "result.json").write_text(json.dumps({"attempts": [], "info": info}, ensure_ascii=False), encoding="utf-8")
    return rc

if __name__ == "__main__":
    sys.exit(main())
