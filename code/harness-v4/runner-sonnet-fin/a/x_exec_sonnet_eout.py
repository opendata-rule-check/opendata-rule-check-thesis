#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
VERSION = "fin-a-exec-sonnet-eout/1"
HERE = Path(__file__).resolve().parent
RX_BIN = Path(__file__).resolve().parents[4] / "code/harness-v4/runner"
sys.path.insert(0, str(RX_BIN))
import x_exec_sonnet as XS

_ORIG_RUN_GX = XS.run_gx
GX_EOUT = HERE / "x_gx_eout.py"

def run_gx_sets(a, wd: Path, store: Path, chunk: dict, master: Path, info: dict) -> int:
    if chunk.get("set") != "Eout":
        return _ORIG_RUN_GX(a, wd, store, chunk, master, info)
    if not a.eout:
        print("E-out の塊は --eout が要る（腕の表の argv に --eout が無い）", file=sys.stderr)
        XS.write_result(wd, [], info)
        return 4
    if not a.cond:
        print("gx は --cond が要る", file=sys.stderr)
        XS.write_result(wd, [], info)
        return 4
    if a.runner == "fake" and not (a.fake_spec and a.fake_claude):
        print("偽は --fake-spec と --fake-claude が要る", file=sys.stderr)
        return 2
    wrap = [a.gx_py, "-B", str(GX_EOUT)]
    plan_p = wd / "plan.json"
    rc = XS.run(wrap + ["plan", "--chunk", a.chunk, "--cond", a.cond, "--rules", a.rules, "--name", a.plan_name,
                        "--out", str(plan_p)], wd, "plan")
    if rc != 0 or not plan_p.exists():
        print(f"計画が作れない rc={rc}", file=sys.stderr)
        XS.write_result(wd, [], info)
        return 4
    plan = json.loads(plan_p.read_text(encoding="utf-8"))
    if plan.get("set") != "Eout" or len(plan.get("runs") or []) != 1:
        print("E-out の 1 塊 1 条件の計画でない", file=sys.stderr)
        XS.write_result(wd, [], info)
        return 4
    key = plan["runs"][0]["key"]
    info.update({"plan_md5": plan["plan_md5"], "prompt_md5": plan["runs"][0]["prompt_md5"], "cond": a.cond, "rules": a.rules,
                 "eout_wrap": VERSION})
    try:
        XS.go_file(master, plan["plan_md5"], wd / "go.env")
    except ValueError as e:
        print(str(e), file=sys.stderr)
        XS.write_result(wd, [], info)
        return 13
    cmd = wrap + ["run", "--rules", a.rules, "--plan", str(plan_p), "--chunks", a.chunk, "--go", str(wd / "go.env"),
                  "--out", str(store), "--parallel", "1", "--stop-at", a.stop_at]
    if a.runner == "fake":
        cmd += ["--fake", str(Path(a.fake_spec).expanduser()), "--fake-cli", str(Path(a.fake_claude).expanduser()),
                "--sbx", str(wd / "sbx")]
    elif a.claude_bin:
        cmd += ["--cli", str(Path(a.claude_bin).expanduser())]
    rc = XS.run(cmd, wd, "run")
    rp = store / "runs.jsonl"
    recs = [json.loads(x) for x in open(rp, encoding="utf-8") if x.strip()] if rp.exists() else []
    atts = XS.collect(recs, key, XS.KEEP_GX)
    ref = next((r.get("ref") for r in recs if r.get("key") == key and r.get("ref")), {}) or {}
    info.update({"rc": rc, "cli": ref.get("cli"), "sdk": "claude-agent-sdk（gx の venv）", "gx": ref.get("script")})
    XS.write_result(wd, atts, info)
    return rc

def main(argv=None) -> int:
    XS.run_gx = run_gx_sets
    XS.VERSION = f"{XS.VERSION}+{VERSION}"
    return XS.main(argv)

if __name__ == "__main__":
    sys.exit(main())
