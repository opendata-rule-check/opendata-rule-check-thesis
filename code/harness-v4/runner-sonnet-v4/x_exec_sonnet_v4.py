#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path.cwd() / "code/harness-v4/runner"
WRAP_V4 = Path(__file__).resolve().parent / "x_sonnet_wrap_v4.py"
VERSION = "sn593-exec-sonnet-v4/1"
SEND_E5 = Path(__file__).resolve().parent.parent / "e5" / "send_e5.py"
KEEP = ("seq", "spec", "started_at", "elapsed_sec", "http_status", "error", "finish_reason", "prompt_tokens",
        "completion_tokens", "thinking_chars", "contaminated", "raw_path", "content_cont", "content_last")
KEEP_REF = ("claude_version", "plan_md5", "prompt_md5", "model_check_bad", "exceeded", "limit_sign", "result_subtype",
            "api_retries", "num_turns", "synthetic_assistants", "rate_limit", "cli_cut")
KEEP_GX = ("seq", "attempt", "started_at", "elapsed_sec", "prompt_md5", "table_md5", "check_bad", "contaminated",
           "n_tool_calls", "error", "finish_reason", "content_cont", "content_last", "cli_cut")
ACCOUNT_RE = re.compile(r"^口座 [0-9]{1,2}$")

def md5_file(p: Path) -> str:
    return hashlib.md5(Path(p).read_bytes()).hexdigest()

def grouped(h: str) -> str:
    return "-".join(h[i:i + 4] for i in range(0, len(h), 4))

def read_kv(p: Path) -> dict:
    kv = {}
    for ln in p.read_text(encoding="utf-8").splitlines():
        if "=" in ln and not ln.lstrip().startswith("#"):
            k, v = ln.split("=", 1)
            kv[k.strip()] = v.strip()
    return kv

def quota_ok(cache: Path) -> tuple[bool, dict]:
    ""
    spec = importlib.util.spec_from_file_location("send_e5_quota", SEND_E5)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    s, wk, fresh, why = mod.read_usage(cache)
    info = {"weekly": wk, "session": s, "fresh": fresh}
    if not fresh:
        info["why"] = why
        return False, info
    ok = wk < mod.WEEK_START and (s is None or s < mod.SESSION_START)
    return ok, info

def write_result(wd: Path, atts: list, info: dict) -> None:
    (wd / "result.json").write_text(json.dumps({"attempts": atts, "info": info}, ensure_ascii=False), encoding="utf-8")

def run(argv: list[str], wd: Path, name: str, env: dict | None = None) -> int:
    with open(wd / f"{name}.stdout", "wb") as so, open(wd / f"{name}.stderr", "wb") as se:
        return subprocess.run(argv, stdout=so, stderr=se, env=env).returncode

def go_file(master: Path, plan_md5: str, out: Path) -> dict:
    kv = read_kv(master)
    if not kv.get("user_yes") or not kv.get("claude_version"):
        raise ValueError("go の親の file に user_yes か claude_version が無い")
    out.write_text(f"# rx254: go の親の file（md5 {grouped(md5_file(master))}）から、この 1 塊の計画の plan_md5 で作った\n"
                   f"plan_md5={plan_md5}\nclaude_version={kv['claude_version']}\nuser_yes={kv['user_yes']}\n", encoding="utf-8")
    return kv

def collect(recs: list[dict], key: str, keep: tuple, keep_ref: tuple = ()) -> list[dict]:
    atts = []
    for r in recs:
        if r.get("key") != key:
            continue
        rid = hashlib.md5(json.dumps(r, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        extra = {"runner_key": key, **{k: r.get(k) for k in keep}}
        if keep_ref:
            extra["ref"] = {k: (r.get("ref") or {}).get(k) for k in keep_ref}
        atts.append({"outcome": r.get("outcome", "error"), "content": r.get("content") or "", "elapsed_sec": r.get("elapsed_sec"),
                     "contaminated": bool(r.get("contaminated")), "rid": rid, "extra": extra})
    return atts

def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=("e5", "gx"), required=True)
    ap.add_argument("--chunk", required=True)
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--store", required=True)
    ap.add_argument("--plan-name", required=True)
    ap.add_argument("--go-master", required=True)
    ap.add_argument("--account-file", required=True)
    ap.add_argument("--usage-cache", default="code/harness-v4/not-bundled/usage-cache.json")
    ap.add_argument("--stop-at", required=True, help="ISO（時差つき）。打ち切りの時刻")
    ap.add_argument("--runner", choices=("real", "fake"), default="real")
    ap.add_argument("--py", default=sys.executable)

    ap.add_argument("--prompt")
    ap.add_argument("--claude-bin")
    ap.add_argument("--fake-claude")
    ap.add_argument("--system-prompt-file")
    ap.add_argument("--max-output-tokens", default="17000")
    ap.add_argument("--r-out", help="全部入りの R の出力（RF229_R_OUT）")
    ap.add_argument("--v1-wrapper", help="全部入り v1 の包み（X_V1_WRAPPER）")
    ap.add_argument("--eout", action="store_true", help="E-out の塊（x_eout_patch の包みを入れる）")

    ap.add_argument("--cond", choices=("G-plain", "G-rule", "G-self"))
    ap.add_argument("--rules", choices=("v1", "v2"), default="v1")
    ap.add_argument("--gx-py", default="code/harness-v4/not-bundled/python")
    ap.add_argument("--fake-spec")
    a = ap.parse_args(argv)
    wd, store = Path(a.workdir), Path(a.store).expanduser()
    wd.mkdir(parents=True, exist_ok=True)
    store.mkdir(parents=True, exist_ok=True)
    info = {"runner_version": VERSION, "kind": a.kind}
    ch = [json.loads(x) for x in open(a.chunk, encoding="utf-8") if x.strip()]
    if len(ch) != 1:
        print("1 塊の file ではない", file=sys.stderr)
        return 4
    acc = Path(a.account_file).expanduser()
    label = acc.read_text(encoding="utf-8").strip() if acc.is_file() else ""
    if not ACCOUNT_RE.match(label):
        print("口座の file が無いか形が違う（「口座 1」の 1 行）", file=sys.stderr)
        write_result(wd, [], info)
        return 4
    info["account"] = label
    master = Path(a.go_master).expanduser()
    if not master.is_file():
        print("go の親の file が無い。1 本も送っていない", file=sys.stderr)
        write_result(wd, [], info)
        return 13
    info["go_master_md5"] = grouped(md5_file(master))
    ok, q = quota_ok(Path(a.usage_cache).expanduser())
    info["quota"] = q
    if not ok:
        print("枠の門（起動の線）の外か、usage-cache が読めない・古い。送っていない", file=sys.stderr)
        write_result(wd, [], info)
        return 23
    if a.kind == "e5":
        return run_e5(a, wd, store, ch[0], master, info)
    return run_gx(a, wd, store, ch[0], master, info)

def run_e5(a, wd: Path, store: Path, chunk: dict, master: Path, info: dict) -> int:
    if not a.prompt or not a.system_prompt_file:
        print("--prompt と --system-prompt-file が要る", file=sys.stderr)
        return 2
    if a.runner == "real" and (not a.claude_bin or a.fake_claude):
        print("本物は --claude-bin だけ（--fake-claude を渡さない）", file=sys.stderr)
        return 2
    if a.runner == "fake" and not a.fake_claude:
        print("偽は --fake-claude が要る", file=sys.stderr)
        return 2
    env = {k: v for k, v in os.environ.items() if k not in ("X_EOUT", "X_V1_WRAPPER", "RF229_R_OUT")}
    if a.eout:
        env["X_EOUT"] = "1"
    if a.v1_wrapper:
        env["X_V1_WRAPPER"] = str(Path(a.v1_wrapper).expanduser())
    if a.r_out:
        env["RF229_R_OUT"] = str(Path(a.r_out).expanduser())
    wrap = [a.py, "-B", str(WRAP_V4)]
    cond = {"name": a.plan_name, "set": chunk["set"],
            "arms": [{"model": "claude-sonnet-5-5", "prompt": a.prompt, "think": "default", "role": "ref", "effort": "high"}]}
    (wd / "cond.json").write_text(json.dumps(cond, ensure_ascii=False), encoding="utf-8")
    plan_p, req_p = wd / "plan.json", wd / "requests.jsonl"
    rc = run(wrap + ["syn", "plan", "--chunks", a.chunk, "--conditions", str(wd / "cond.json"), "--out", str(plan_p)], wd, "plan", env)
    if rc != 0 or not plan_p.exists():
        print(f"計画が作れない rc={rc}", file=sys.stderr)
        write_result(wd, [], info)
        return 4
    rc = run(wrap + ["syn", "export-ref", "--plan", str(plan_p), "--chunks", a.chunk, "--out", str(req_p)], wd, "export", env)
    plan = json.loads(plan_p.read_text(encoding="utf-8"))
    refs = [r for r in plan["runs"] if r.get("runner") == "agent-sdk"]
    if rc != 0 or len(refs) != 1 or len(plan["runs"]) != 1:
        print(f"要求が書き出せない・1 塊 1 腕の計画でない rc={rc}", file=sys.stderr)
        write_result(wd, [], info)
        return 4
    key = refs[0]["key"]
    info.update({"plan_md5": plan["plan_md5"], "prompt_md5": refs[0]["prompt_md5"], "store": plan["store"]})
    try:
        go_file(master, plan["plan_md5"], wd / "go.env")
    except ValueError as e:
        print(str(e), file=sys.stderr)
        write_result(wd, [], info)
        return 13
    bin_ = a.fake_claude if a.runner == "fake" else a.claude_bin
    send = wrap + ["send", "run", "--plan", str(plan_p), "--requests", str(req_p), "--out-dir", str(store),
                   "--claude-bin", str(Path(bin_).expanduser()), "--go-file", str(wd / "go.env"),
                   "--system-prompt-file", str(Path(a.system_prompt_file).expanduser()),
                   "--max-output-tokens", a.max_output_tokens, "--parallel", "1", "--stop-at", a.stop_at,
                   "--usage-cache", str(Path(a.usage_cache).expanduser())]
    if a.runner == "fake":
        send.append("--no-bin-pin")
    rc = run(send, wd, "send", env)
    rp = store / "runs" / f"{plan['store']}.jsonl"
    recs = [json.loads(x) for x in open(rp, encoding="utf-8") if x.strip()] if rp.exists() else []
    atts = collect(recs, key, KEEP, KEEP_REF)
    cv = next((x["extra"]["ref"].get("claude_version") for x in atts if x["extra"].get("ref")), None)
    info.update({"rc": rc, "cli": cv, "sdk": "claude -p（SDK を使わない・send-e5/2.3.1）"})
    write_result(wd, atts, info)
    return rc

def run_gx(a, wd: Path, store: Path, chunk: dict, master: Path, info: dict) -> int:
    if not a.cond or chunk.get("set") != "Tp":
        print("gx は --cond が要る・E-in（set Tp）の塊だけ（gx_batch.make_plan が Tp だけを読む）", file=sys.stderr)
        write_result(wd, [], info)
        return 4
    if a.runner == "fake" and not (a.fake_spec and a.fake_claude):
        print("偽は --fake-spec と --fake-claude が要る", file=sys.stderr)
        return 2
    wrap = [a.gx_py, "-B", str(HERE / "x_gx_wrap.py")]
    plan_p = wd / "plan.json"
    rc = run(wrap + ["plan", "--chunk", a.chunk, "--cond", a.cond, "--rules", a.rules, "--name", a.plan_name,
                     "--out", str(plan_p)], wd, "plan")
    if rc != 0 or not plan_p.exists():
        print(f"計画が作れない rc={rc}", file=sys.stderr)
        write_result(wd, [], info)
        return 4
    plan = json.loads(plan_p.read_text(encoding="utf-8"))
    key = plan["runs"][0]["key"]
    info.update({"plan_md5": plan["plan_md5"], "prompt_md5": plan["runs"][0]["prompt_md5"], "cond": a.cond, "rules": a.rules})
    try:
        go_file(master, plan["plan_md5"], wd / "go.env")
    except ValueError as e:
        print(str(e), file=sys.stderr)
        write_result(wd, [], info)
        return 13
    cmd = wrap + ["run", "--rules", a.rules, "--plan", str(plan_p), "--chunks", a.chunk, "--go", str(wd / "go.env"),
                  "--out", str(store), "--parallel", "1", "--stop-at", a.stop_at]
    if a.runner == "fake":
        cmd += ["--fake", str(Path(a.fake_spec).expanduser()), "--fake-cli", str(Path(a.fake_claude).expanduser()),
                "--sbx", str(wd / "sbx")]
    elif a.claude_bin:
        cmd += ["--cli", str(Path(a.claude_bin).expanduser())]
    rc = run(cmd, wd, "run")
    rp = store / "runs.jsonl"
    recs = [json.loads(x) for x in open(rp, encoding="utf-8") if x.strip()] if rp.exists() else []
    atts = collect(recs, key, KEEP_GX)
    ref = next((r.get("ref") for r in recs if r.get("key") == key and r.get("ref")), {}) or {}
    info.update({"rc": rc, "cli": ref.get("cli"), "sdk": "claude-agent-sdk（gx の venv）", "gx": ref.get("script")})
    write_result(wd, atts, info)
    return rc

if __name__ == "__main__":
    sys.exit(main())
