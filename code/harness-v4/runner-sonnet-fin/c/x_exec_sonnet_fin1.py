#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
VERSION = "tl1-exec-sonnet-fin1/1"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RX_BIN = Path.cwd() / "code/harness-v4/runner"
SN593_BIN = Path.cwd() / "code/harness-v4/runner-sonnet-v4"
RQ978_BIN = Path.cwd() / "code/harness-v4/runner-sonnet-fin/b"
WRAP_E5 = {RX_BIN / "x_sonnet_wrap.py", SN593_BIN / "x_sonnet_wrap_v4.py"}
CHILD_E5 = HERE / "x_sonnet_wrap_fin1.py"
CHILD_GX = HERE / "x_gx_wrap_fin1.py"
V4_NAMES = ("L3P-r4", "L3P-r4n", "L3P-r4-full", "L3P-r4n-full")
SET_NOTE = {"S": "組 S の塊を子の処理の包みで通した（E5: 条件の照らしに Tp と見せる・gx: 区画 0 と読む）・chunk_id と key の組は S のまま",
            "Tp": "元の道のまま（包みは何もしない）", "Eout": "元の E-out の包み（x_eout_patch・x_gx_eout）"}

def _load(name: str, path: Path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod

def _peek(argv: list[str], flag: str):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else None

def _chunk_meta(p: str | None) -> dict:
    try:
        b = Path(p).read_bytes()
        xs = [json.loads(x) for x in b.decode("utf-8").splitlines() if x.strip()]
    except (OSError, TypeError, ValueError):
        return {}
    if len(xs) != 1:
        return {"n": len(xs)}
    return {"set": xs[0].get("set"), "chunk_id": xs[0].get("chunk_id"), "md5": hashlib.md5(b).hexdigest()}

def _wrap_run(mod) -> None:
    ""
    orig = mod.run

    def run(argv, wd, name, env=None):
        if len(argv) >= 3 and argv[1] == "-B" and Path(argv[2]) in WRAP_E5:
            argv = [argv[0], "-B", str(CHILD_E5), *argv[2:]]
        return orig(argv, wd, name, env)

    mod.run = run

def _wrap_write(mod, meta: dict) -> None:
    orig = mod.write_result

    def write_result(wd, atts, info):
        info = dict(info)
        info["fin1"] = {"exec": VERSION, "chunk_in": meta, "set_note": SET_NOTE.get(meta.get("set"), "受けない組")}
        return orig(wd, atts, info)

    mod.write_result = write_result

def make_run_gx(XC):
    ""
    def run_gx_fin1(a, wd: Path, store: Path, chunk: dict, master: Path, info: dict) -> int:
        st = chunk.get("set")
        if not a.cond or st not in ("Tp", "S", "Eout"):
            print("gx は --cond が要る・組 Tp・S・Eout の塊だけ", file=sys.stderr)
            XC.write_result(wd, [], info)
            return 4
        if st == "Eout" and not a.eout:
            print("E-out の塊は --eout が要る（腕の表の argv に --eout が無い）", file=sys.stderr)
            XC.write_result(wd, [], info)
            return 4
        if st != "Eout" and a.eout:
            print("--eout は E-out の塊だけ", file=sys.stderr)
            XC.write_result(wd, [], info)
            return 4
        if a.runner == "fake" and not (a.fake_spec and a.fake_claude):
            print("偽は --fake-spec と --fake-claude が要る", file=sys.stderr)
            return 2
        wrap = [a.gx_py, "-B", str(CHILD_GX)]
        plan_p = wd / "plan.json"
        rc = XC.run(wrap + ["plan", "--chunk", a.chunk, "--cond", a.cond, "--rules", a.rules, "--name", a.plan_name,
                            "--out", str(plan_p)], wd, "plan")
        if rc != 0 or not plan_p.exists():
            print(f"計画が作れない rc={rc}", file=sys.stderr)
            XC.write_result(wd, [], info)
            return 4
        plan = json.loads(plan_p.read_text(encoding="utf-8"))
        if plan.get("set") != st or len(plan.get("runs") or []) != 1:
            print("塊の組の 1 塊 1 条件の計画でない", file=sys.stderr)
            XC.write_result(wd, [], info)
            return 4
        key = plan["runs"][0]["key"]
        info.update({"plan_md5": plan["plan_md5"], "prompt_md5": plan["runs"][0]["prompt_md5"], "cond": a.cond, "rules": a.rules})
        try:
            XC.go_file(master, plan["plan_md5"], wd / "go.env")
        except ValueError as e:
            print(str(e), file=sys.stderr)
            XC.write_result(wd, [], info)
            return 13
        cmd = wrap + ["run", "--rules", a.rules, "--plan", str(plan_p), "--chunks", a.chunk, "--go", str(wd / "go.env"),
                      "--out", str(store), "--parallel", "1", "--stop-at", a.stop_at]
        if a.runner == "fake":
            cmd += ["--fake", str(Path(a.fake_spec).expanduser()), "--fake-cli", str(Path(a.fake_claude).expanduser()),
                    "--sbx", str(wd / "sbx")]
        elif a.claude_bin:
            cmd += ["--cli", str(Path(a.claude_bin).expanduser())]
        rc = XC.run(cmd, wd, "run")
        rp = store / "runs.jsonl"
        recs = [json.loads(x) for x in open(rp, encoding="utf-8") if x.strip()] if rp.exists() else []
        atts = XC.collect(recs, key, XC.KEEP_GX)
        ref = next((r.get("ref") for r in recs if r.get("key") == key and r.get("ref")), {}) or {}
        info.update({"rc": rc, "cli": ref.get("cli"), "sdk": "claude-agent-sdk（gx の venv）", "gx": ref.get("script"),
                     "gx_wrap": (plan.get("x") or {}).get("wrap")})
        XC.write_result(wd, atts, info)
        return rc

    return run_gx_fin1

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    kind, prompt = _peek(argv, "--kind"), _peek(argv, "--prompt")
    meta = _chunk_meta(_peek(argv, "--chunk"))
    if kind == "e5":
        mod = _load("x_exec_sonnet_v4", SN593_BIN / "x_exec_sonnet_v4.py") if prompt in V4_NAMES \
            else _load("x_exec_sonnet", RX_BIN / "x_exec_sonnet.py")
        _wrap_run(mod)
    else:
        mod = _load("x_exec_sonnet_calc4", RQ978_BIN / "x_exec_sonnet_calc4.py")
        mod.run_gx = make_run_gx(mod)
    _wrap_write(mod, meta)
    mod.VERSION = f"{mod.VERSION}+{VERSION}"
    return mod.main(argv)

if __name__ == "__main__":
    sys.exit(main())
