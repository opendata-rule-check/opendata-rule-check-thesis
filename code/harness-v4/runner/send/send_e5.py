#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import fcntl
import hashlib
import json
import os
import re
import signal
import statistics
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve()
DEFAULT_SCRIPTS = Path(__file__).resolve().parents[4] / ("code/harness-v4/research/investigations/"
                                 "2026-10-21-synthetic-eval-design/scripts")
MODEL = "claude-sonnet-5-5"
EFFORT = "high"
MAX_PARALLEL = 3
ENV_ALLOW = ("HOME", "USER", "LOGNAME", "PATH", "LANG", "LC_ALL", "TMPDIR", "SHELL")
SCRIPT_VERSION = "send-e5/2.3.1"
DEFAULT_BIN = Path.home() / ".local/share/claude/versions/2.1.319"
BIN_SHA256_HEAD = "1f53587e92de"
DEFAULT_STOP_AT = "2026-11-15T06:00:00+09:00"
DEFAULT_RUN_SEC = 180.0
WEEK_STOP, WEEK_START = 95, 95
SESSION_STOP, SESSION_START = 75, 60
FRESH_SEC = 600
MAX_ERR_PER_KEY = 3
MAX_ERR_STREAK = 3
MAX_LIMIT_STREAK = 3
EXCEEDED_RE = re.compile(r"exceeded the \d+ output token maximum", re.I)
LIMIT_RE = re.compile(r"usage limit|rate limit|rate_limit_error|limit reached|overloaded|\b429\b|\b529\b", re.I)
LENGTH_SUBTYPES = ("error_max_turns", "error_max_budget_usd")
SYNTHETIC = "<synthetic>"

_D = "\u2014"
NUDGE_LIMIT = (
    f"Output token limit hit. Resume directly {_D} no apology, no recap of what you were doing. "
    "Pick up mid-thought if that is where the cut happened. Break remaining work into smaller pieces.",
    "Output token limit hit while you were still reasoning, before this response produced any text or tool call. "
    "That reasoning was not kept and is not part of this conversation, so there is nothing to resume. Continue from the "
    "conversation above: reason much more briefly and produce your answer or next tool call well within the output limit.",
    "Your response was cut off because it exceeded the output token limit. Continue from where you left off and finish "
    "the response. Start a new code fence or table header first if you were inside one.",
    "[Your previous response reached the output limit with no visible output. Please continue and produce a brief "
    "user-visible response or tool call right away.]",
)

NUDGE_STREAM = (
    f"Your response above was cut off mid-stream. Resume directly from where it stops {_D} no apology, no recap. "
    "If none of it survived, answer the request from the start.",
    "Your response above was cut off mid-stream and only your next message is delivered. "
    f"Write the complete response again from the start {_D} no apology, no mention of the cut-off.",
)

sp = hb = sc = varrun = None

def _load_repo(scripts: Path) -> None:
    global sp, hb, sc, varrun
    sys.path.insert(0, str(scripts))
    import syn_plan as _sp
    sp, hb, sc, varrun = _sp, _sp.hb, _sp.sc, _sp.varrun
    assert varrun.RETRY_ONCE is True

def now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def md5_bytes(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()

def resolve_bin(arg: str) -> Path:
    ""
    if arg == "auto":
        raise SystemExit("--claude-bin auto は使わない（G 腕と同じ 2.1.319 の実体を使う）")
    return Path(arg).expanduser().resolve()

def bin_identity(b: Path) -> dict:
    st = b.stat()
    return {"path": str(b), "size": st.st_size, "mtime": st.st_mtime}

def clean_env(extra: dict | None = None) -> dict:
    env = {k: os.environ[k] for k in ENV_ALLOW if k in os.environ}
    env.update(extra or {})
    return env

def claude_version(b: Path) -> str:
    r = subprocess.run([str(b), "-v"], capture_output=True, text=True, timeout=60, env=clean_env(), cwd="/")
    return r.stdout.strip()

def sdk_version() -> str:
    try:
        from importlib.metadata import version, PackageNotFoundError
    except ImportError:
        return "unknown"
    try:
        return version("claude-agent-sdk")
    except PackageNotFoundError:
        return "not installed（この台本は SDK を使わず claude -p を呼ぶ）"

def versions(b: Path, scripts: Path, plan_path: Path | None = None) -> dict:
    files = {n: sc.md5_file(scripts / n) for n in ("syn_plan.py", "score.py")}
    files["hb_trial.py"] = sc.md5_file(Path(hb.__file__))
    files["run.py"] = sc.md5_file(Path(varrun.__file__))
    files["send_e5.py"] = sc.md5_file(HERE)
    out = {"at": now(), "script": SCRIPT_VERSION, "claude_bin": bin_identity(b), "claude_bin_sha256": sha256_file(b),
           "claude_version": claude_version(b), "claude_agent_sdk": sdk_version(),
           "python": sys.version.split()[0], "python_exe": sys.executable, "md5": files,
           "model": MODEL, "effort": EFFORT}
    if plan_path:
        out["plan_file_md5"] = sc.md5_file(plan_path)
    return out

def load_inputs(plan_path: Path, req_path: Path) -> tuple[dict, list[dict], dict[str, object]]:
    plan = sp.load_plan(plan_path)
    runs = [r for r in plan["runs"] if r["runner"] == "agent-sdk"]
    if not runs:
        raise sp.Stop(4, "計画に参照の腕（agent-sdk）の本が無い")
    reqs = sc.read_jsonl(req_path)
    by_key = {r["key"]: r for r in runs}
    if len(reqs) != len(runs) or len({q["key"] for q in reqs}) != len(reqs) or {q["key"] for q in reqs} != set(by_key):
        raise sp.Stop(4, f"requests と計画の参照の腕が合わない（requests {len(reqs)}・計画 {len(runs)}）")
    for q in reqs:
        r = by_key[q["key"]]
        if q["plan_md5"] != plan["plan_md5"] or q["prompt_md5"] != r["prompt_md5"] or sc.md5_text(q["prompt"]) != q["prompt_md5"]:
            raise sp.Stop(4, f"requests の行が計画と合わない: {q['key']}")
        if q["model"] != MODEL or r["model"] != MODEL or q["effort"] != EFFORT or r.get("effort") != EFFORT:
            raise sp.Stop(4, f"モデルか effort が A-37 と違う: {q['key']} {q['model']} {q['effort']}")
    specs = {s.key(): s for s in sp.specs_of(plan, runs)}
    if set(specs) != set(by_key):
        raise sp.Stop(4, "SynSpec の key と計画の key が合わない（syn_plan.py が替わった？）")
    order = sorted(runs, key=lambda r: (-1 if r["block"] is None else r["block"], r["seq"]))
    return plan, [{**by_key[r["key"]], "prompt": next(q for q in reqs if q["key"] == r["key"])["prompt"]} for r in order], specs

def read_go(go: Path | None, plan: dict, version: str) -> dict:
    ""
    if go is None or not go.exists():
        raise sp.Stop(13, "go の file が無い（送る直前の確認の後に書く）。1 本も送っていない")
    kv = dict(ln.split("=", 1) for ln in go.read_text(encoding="utf-8").splitlines() if "=" in ln and not ln.startswith("#"))
    if kv.get("plan_md5", "").strip() != plan["plan_md5"]:
        raise sp.Stop(13, "go の file の plan_md5 がこの計画と違う。1 本も送っていない")
    if kv.get("claude_version", "").strip() not in version:
        raise sp.Stop(15, f"go の file の claude の版（{kv.get('claude_version')}）が実物（{version}）と違う。1 本も送っていない")
    if not kv.get("user_yes", "").strip():
        raise sp.Stop(13, "go の file に user_yes（字と時刻）が無い。1 本も送っていない")
    return kv

def read_usage(path: Path) -> tuple[float | None, float | None, bool, str]:
    ""
    try:
        d = json.loads(path.read_text())
        ca = float(d["cached_at"])
        lim = {x.get("kind"): x.get("percent") for x in d.get("limits") or []}
        s, wk = lim.get("session"), lim.get("weekly_all")
        if not isinstance(s, (int, float)) or isinstance(s, bool):
            s = None
        if not isinstance(wk, (int, float)) or isinstance(wk, bool):
            return s, None, False, "週（weekly_all）の % が読めない"
        age = time.time() - ca
        if age > FRESH_SEC or age < -120:
            return s, wk, False, f"cached_at が {int(age)} 秒前（10 分より古い・または未来）"
        return s, wk, True, ""
    except Exception as e:
        return None, None, False, f"usage-cache を読めない（{type(e).__name__}）"

def build_argv(b: Path, system_file: Path) -> list[str]:

    return [str(b), "-p", "--safe-mode", "--tools", "", "--strict-mcp-config", "--disallowedTools", "mcp__*",
            "--max-turns", "1", "--no-session-persistence", "--model", MODEL, "--effort", EFFORT,
            "--output-format", "stream-json", "--verbose", "--system-prompt-file", str(system_file)]

def parse_stream(stdout: str) -> dict:
    ev, bad = [], 0
    for ln in stdout.splitlines():
        if not ln.strip():
            continue
        try:
            ev.append(json.loads(ln))
        except json.JSONDecodeError:
            bad += 1
    init = next((e for e in ev if e.get("type") == "system" and e.get("subtype") == "init"), None)
    all_a = [e for e in ev if e.get("type") == "assistant"]
    assistants = [e for e in all_a if (e.get("message") or {}).get("model") != SYNTHETIC]
    result = next((e for e in reversed(ev) if e.get("type") == "result"), None)
    retries = sum(1 for e in ev if e.get("type") == "system" and e.get("subtype") == "api_retry")
    rl = [((e.get("rate_limit_info") or {})) for e in ev if e.get("type") == "rate_limit_event"]
    rate = None
    if rl:
        x = rl[-1]
        rate = {"status": x.get("status"), "type": x.get("rateLimitType"), "utilization": x.get("utilization"),
                "rejected": any(y.get("status") == "rejected" for y in rl)}
    cut = cut_marks(ev)
    return {"n_events": len(ev), "bad_lines": bad, "init": init, "assistants": assistants, "result": result, "retries": retries,
            "synthetic": len(all_a) - len(assistants), "rate": rate, "cut": cut,
            "content_cont": "".join(b.get("text") or "" for a in assistants for b in ((a.get("message") or {}).get("content") or [])
                                    if isinstance(b, dict) and b.get("type") == "text")}

def _utext(e: dict) -> str:
    ""
    c = (e.get("message") or {}).get("content")
    if isinstance(c, list):
        return " ".join(str(b.get("text") or "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return c if isinstance(c, str) else ""

def cut_marks(ev: list) -> dict:
    ""
    nudge = stopmax = idswitch = stream = other = 0
    last_id = None
    for e in ev:
        t = e.get("type")
        if t == "user":
            u = _utext(e).strip()
            if u in NUDGE_LIMIT:
                nudge += 1
            elif u in NUDGE_STREAM:
                stream += 1
            else:
                other += 1
            last_id = None
        elif t == "assistant":
            m = e.get("message") or {}
            if m.get("model") == SYNTHETIC or e.get("error") or m.get("error"):
                continue
            if m.get("stop_reason") == "max_tokens":
                stopmax += 1
            mid = m.get("id")
            if mid and last_id and mid != last_id:
                idswitch += 1
            last_id = mid or last_id
    return {"nudge": nudge, "stopmax": stopmax, "idswitch": idswitch, "stream": stream, "user_other": other,
            "iii_only": bool(idswitch and not (nudge or stopmax)),
            "any": bool(nudge or stopmax)}

def check_models(p: dict, strict: bool = True) -> list[str]:
    ""
    bad = []
    init, res = p["init"], p["result"]
    if init is None:
        if strict:
            bad.append("init の行が無い")
    else:
        if init.get("model") != MODEL:
            bad.append(f"init.model={init.get('model')!r}")
        if init.get("tools") != []:
            bad.append(f"init.tools が空でない・無い（{type(init.get('tools')).__name__}・{len(init.get('tools') or [])} 個）")
        if init.get("mcp_servers"):
            bad.append(f"init.mcp_servers が空でない（{len(init['mcp_servers'])} 個）")
    ms = [((a.get("message") or {}).get("model")) for a in p["assistants"]]
    if not ms:
        if strict:
            bad.append("assistant の行が無い")
    elif any(m != MODEL for m in ms):
        bad.append(f"assistant の model={sorted({str(m) for m in ms})}")
    if res is None:
        if strict:
            bad.append("result の行が無い")
    elif strict or res.get("modelUsage"):
        mu = res.get("modelUsage")
        if not isinstance(mu, dict) or set(mu) != {MODEL}:
            bad.append(f"result.modelUsage の model={sorted(mu) if isinstance(mu, dict) else mu!r}")
        if res.get("num_turns") not in (1, None) and strict:
            bad.append(f"result.num_turns={res.get('num_turns')!r}")
    return bad

def text_and_thinking(p: dict) -> tuple[str, int, str | None]:
    res = p["result"] or {}
    content = res.get("result") if isinstance(res.get("result"), str) else ""
    think, stop = 0, None
    for a in p["assistants"]:
        m = a.get("message") or {}
        for blk in m.get("content") or []:
            if isinstance(blk, dict) and blk.get("type") == "thinking":
                think += len(blk.get("thinking") or "")
        stop = m.get("stop_reason") or stop
    stop = res.get("stop_reason") or stop
    return content, think, stop

def classify(timed_out: bool, rc: int | None, p: dict, stdout: str, stderr: str, deadline: int) -> tuple[str, str | None, bool]:
    ""
    res = p["result"] or {}
    rtext = res.get("result") if isinstance(res.get("result"), str) else ""
    c = p.get("cut") or {}
    if c.get("stream"):
        return "error", f"流れの切れの続け（文 {c['stream']}）", False
    if timed_out:
        return "timeout", f"{deadline} 秒で止めた", False
    if res.get("is_error") and EXCEEDED_RE.search(rtext or ""):
        return "length", "出力の上限越え（CLI の is_error の result）", True
    if not res and EXCEEDED_RE.search(stderr or ""):
        return "length", "出力の上限越え（stderr）", True
    if res.get("subtype") in LENGTH_SUBTYPES:
        return "length", f"subtype={res.get('subtype')}", False
    if rc != 0 or p["result"] is None or res.get("is_error"):
        return "error", f"rc={rc} subtype={res.get('subtype')!r} is_error={res.get('is_error')!r}", False
    if c.get("any"):
        return "length", f"CLI の続け（文 {c['nudge']}・max_tokens {c['stopmax']}・id の替わり {c['idswitch']}）", True
    _, _, stop = text_and_thinking(p)
    if stop == "max_tokens":
        return "length", None, False
    return "ok", None, False

def limit_sign(p: dict, stderr: str) -> bool:
    res = p["result"] or {}
    rtext = res.get("result") if isinstance(res.get("result"), str) else ""
    if res.get("api_error_status") in (429, 529, "429", "529"):
        return True
    if (p.get("rate") or {}).get("rejected"):
        return True
    return bool(LIMIT_RE.search(rtext or "") or LIMIT_RE.search(stderr or ""))

class Halt(Exception):
    def __init__(self, rc: int, why: str):
        super().__init__(why)
        self.rc, self.why = rc, why

class Runner:
    def __init__(self, a, plan, items, specs, b: Path, version: str, ident: dict, vers: dict):
        self.a, self.plan, self.items, self.specs, self.b, self.version, self.ident, self.vers = \
            a, plan, items, specs, b, version, ident, vers
        self.out = Path(a.out_dir).expanduser().resolve()
        self.store = varrun.Store(self.out, plan["store"])
        self.store.load()
        self.lock = threading.Lock()
        self.halt: tuple[int, str] | None = None
        self.err_streak = 0
        self.limit_streak = 0
        self.err_key: dict[str, int] = {}
        self.sent = 0
        self.cwd = self.out / "cwd-empty"
        self.cwd.mkdir(parents=True, exist_ok=True)
        self.sysfile = Path(a.system_prompt_file).expanduser().resolve()
        self.sys_md5 = sc.md5_file(self.sysfile)
        self.stop_at = datetime.fromisoformat(a.stop_at) if a.stop_at else None
        if self.stop_at is not None and self.stop_at.tzinfo is None:
            raise sp.Stop(2, "--stop-at に時差が無い（例 2026-11-15T06:00:00+09:00）")
        self.usage = Path(a.usage_cache).expanduser()
        self.holding = True
        self.last_rate: dict | None = None

    def stop(self, rc: int, why: str) -> None:
        with self.lock:
            if self.halt is None:
                self.halt = (rc, why)
                self.store.event("stop", rc=rc, reason=why)

    def next_seq(self) -> int:
        return max([r.get("seq", 0) for r in self.store.records] + [0]) + 1

    def stopf(self) -> bool:
        return (self.out / "STOP").exists()

    def past_deadline(self) -> bool:
        return self.stop_at is not None and datetime.now().astimezone() >= self.stop_at

    def est_block_sec(self, n: int) -> float:
        el = [r["elapsed_sec"] for r in self.store.records if r.get("outcome") in ("ok", "length", "timeout")
              and isinstance(r.get("elapsed_sec"), (int, float))]
        per = statistics.median(el) if el else self.a.default_run_sec
        return per * n * 1.3 / self.a.parallel

    def gate(self) -> None:
        ""
        last = None
        while True:
            if self.halt:
                raise Halt(*self.halt)
            if self.stopf():
                raise Halt(9, "STOP の file")
            if self.past_deadline():
                raise Halt(12, "--stop-at を過ぎた（この区画は済んでいない＝解析に入れない）")
            s, wk, fresh, why = read_usage(self.usage)
            if not fresh and not self.holding:
                lr = self.last_rate or {}
                u = lr.get("utilization")
                if lr.get("type") == "seven_day" and isinstance(u, (int, float)) and u * 100 >= WEEK_STOP:
                    self.holding = True
                    self.store.event("hold", source="rate_limit_event", utilization=u, why=why)
                    print(f"  {now()} 枠が読めない・直前の応答の 7 日の使用率 {u}: 新しい本を出さず待つ", flush=True)
                    continue
                if last != ("unreadable_continue", why):
                    self.store.event("unreadable_continue", why=why)
                    print(f"  {now()} 枠が読めない（{why}）: 走っている間は止めない（g_watch と同じ）", flush=True)
                    last = ("unreadable_continue", why)
                return
            if not fresh:
                state = ("unreadable", why)
            elif self.holding:
                if wk < WEEK_START and (s is None or s < SESSION_START):
                    self.holding = False
                    self.store.event("resume", weekly=wk, session=s)
                    print(f"  {now()} 枠が戻りの線の下（週 {wk}%・session {s}）: 送る", flush=True)
                    return
                state = ("hold", f"週 {wk}%・session {s}（戻りは 週 < {WEEK_START} かつ session < {SESSION_START}）")
            else:
                if wk >= WEEK_STOP or (s is not None and s >= SESSION_STOP):
                    self.holding = True
                    self.store.event("hold", weekly=wk, session=s)
                    print(f"  {now()} 枠の線（週 {wk}%・session {s}）: 新しい本を出さず待つ", flush=True)
                    continue
                return
            if state != last:
                self.store.event("wait", reason=state[0], detail=state[1])
                print(f"  {now()} 待つ: {state[1]}", flush=True)
                last = state
            time.sleep(self.a.quota_poll)

    def one(self, it: dict) -> None:
        if self.halt:
            return
        if bin_identity(self.b) != self.ident:
            return self.stop(14, f"claude の実体が替わった: {self.b}")
        if any(self.cwd.iterdir()):
            return self.stop(4, f"作業の dir が空でない: {self.cwd}")
        stdin = it["prompt"].encode("utf-8")
        if md5_bytes(stdin) != it["prompt_md5"]:
            return self.stop(4, f"指示の文の md5 が計画と違う: {it['key']}")
        with self.lock:
            seq = self.next_seq()
            self.store.records.append({"seq": seq, "key": "__reserved__", "outcome": "reserved"})
        api_dir = self.store.raw_dir / f"{seq:04d}-api"
        api_dir.mkdir(parents=True, exist_ok=True)
        extra = {"OTEL_LOG_RAW_API_BODIES": f"file:{api_dir}"}
        if self.a.max_output_tokens != "none":
            extra["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = str(int(self.a.max_output_tokens))
        env = clean_env(extra)
        argv = build_argv(self.b, self.sysfile)
        started, t0, load1 = now(), time.monotonic(), round(os.getloadavg()[0], 2)
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=str(self.cwd), env=env, start_new_session=True)
        timed_out = False
        try:
            out_b, err_b = proc.communicate(stdin, timeout=self.a.deadline)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                out_b, err_b = proc.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                out_b, err_b = proc.communicate()
        elapsed = time.monotonic() - t0
        stdout, stderr = out_b.decode("utf-8", "replace"), err_b.decode("utf-8", "replace")
        p = parse_stream(stdout)
        res = p["result"] or {}
        outcome, err, exceeded = classify(timed_out, proc.returncode, p, stdout, stderr, self.a.deadline)
        content, think, stop = text_and_thinking(p)
        cut = p["cut"]["any"]
        content_last = content if (cut or p["cut"]["stream"]) else None
        if exceeded or outcome == "error":
            content = ""
        api_files = sorted(x.name for x in api_dir.iterdir()) if api_dir.exists() else []
        strict = outcome == "ok" or (outcome == "length" and not exceeded and res.get("subtype") not in LENGTH_SUBTYPES)
        bad = check_models(p, strict=strict) if p["n_events"] else []
        if p["synthetic"] and outcome in ("ok", "timeout"):
            bad.append(f"<synthetic> の assistant が {p['synthetic']} 行（outcome {outcome}）")
        findings = hb.parse_findings(content) if (outcome in ("ok", "length") and content) else None
        mu = (res.get("modelUsage") or {}).get(MODEL) or {}
        lim = outcome == "error" and limit_sign(p, stderr)
        raw = {"key": it["key"], "argv": argv, "stdin_md5": md5_bytes(stdin), "prompt_md5": it["prompt_md5"],
               "env_names": sorted(env), "env_otel": extra.get("OTEL_LOG_RAW_API_BODIES"),
               "max_output_tokens": extra.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS"), "cwd": str(self.cwd),
               "rc": proc.returncode, "timed_out": timed_out, "stdout": stdout, "stderr": stderr}
        spec = asdict(self.specs[it["key"]])
        rec = {
            "seq": seq, "key": it["key"], "spec": spec, "started_at": started,
            "chunk": {"chunk_id": it["chunk_id"], "block": it["block"], "level": it["prompt"], "ctx": spec["ctx"]},
            "elapsed_sec": round(elapsed, 2), "outcome": outcome, "http_status": None, "error": err,
            "finish_reason": stop, "prompt_tokens": mu.get("inputTokens"), "completion_tokens": mu.get("outputTokens"),
            "thinking_chars": think, "content": content, "content_cont": p["content_cont"] if cut else None,
            "content_last": content_last, "findings": findings, "score": None, "decision_probs": None,
            "logcheck": None, "contaminated": bool(bad), "resources": None, "raw_path": None,
            "ref": {"runner": "claude-p", "script": SCRIPT_VERSION, "claude_version": self.version,
                    "claude_bin_sha256": self.vers["claude_bin_sha256"], "argv_md5": sc.md5_text(json.dumps(argv)),
                    "plan_md5": self.plan["plan_md5"], "prompt_md5": it["prompt_md5"], "ended_at": now(), "load1": load1,
                    "system_prompt_md5": self.sys_md5, "effort": EFFORT, "model_check_bad": bad,
                    "api_retries": p["retries"], "num_turns": res.get("num_turns"), "result_subtype": res.get("subtype"),
                    "api_error_status": res.get("api_error_status"), "exceeded": exceeded, "limit_sign": lim,
                    "cli_cut": p["cut"],
                    "synthetic_assistants": p["synthetic"], "rate_limit": p["rate"],
                    "model_usage": res.get("modelUsage"), "total_cost_usd": res.get("total_cost_usd"),
                    "api_body_files": api_files, "bad_lines": p["bad_lines"], "stdout_md5": sc.md5_text(stdout)},
        }
        with self.lock:
            self.store.records = [r for r in self.store.records if not (r.get("seq") == seq and r.get("key") == "__reserved__")]
            rec["raw_path"] = self.store.write_raw(seq, raw)
            self.store.append(rec)
            self.sent += 1
            if p["rate"]:
                self.last_rate = p["rate"]
            n_ok = sum(1 for r in self.store.records if r.get("outcome") in ("ok", "length", "timeout"))
            if outcome == "error":
                self.err_key[it["key"]] = self.err_key.get(it["key"], 0) + 1
                if lim:
                    self.limit_streak += 1
                else:
                    self.err_streak += 1
            else:
                self.err_streak = self.limit_streak = 0
        print(f"  [{seq}] {it['key'].split('|')[5]} block={it['block']}: {outcome} {elapsed:.1f}s "
              f"out={mu.get('outputTokens')} 読めた={findings is not None} "
              f"retries={p['retries']} api_body={len(api_files)}" + (" 上限越え" if exceeded else "")
              + (" 上限の印" if lim else "") + (f" 🔴 {bad}" if bad else ""), flush=True)
        if bad:
            return self.stop(10, f"照らしの不合格（seq {seq}）: {bad}")
        if self.a.require_api_body and outcome in ("ok", "length") and not exceeded and not api_files:
            return self.stop(10, f"API の要求の本文が保存されていない（seq {seq}・A-37）")
        if outcome == "error":
            if n_ok == 0:
                return self.stop(8, f"最初の本が失敗（seq {seq}）: {err}" + ("（上限の印）" if lim else ""))
            if self.limit_streak >= MAX_LIMIT_STREAK:
                return self.stop(8, f"上限・混雑の印のある失敗が {self.limit_streak} 回続いた（seq {seq}）")
            if self.err_streak >= MAX_ERR_STREAK:
                return self.stop(8, f"送る側の失敗が {self.err_streak} 本続いた（seq {seq}）: {err}")
            if lim:
                self.store.event("limit_wait", seq=seq, sec=self.a.limit_wait)
                print(f"  {now()} 上限・混雑の印: {self.a.limit_wait} 秒待ってから枠を照らし直す", flush=True)
                time.sleep(self.a.limit_wait)

    def run_block(self, b, block_items: list[dict], limit: int) -> None:
        done = self.store.done_keys()
        left = [it for it in block_items if it["key"] not in done]
        if not left:
            return
        if self.stop_at is not None:
            eta = time.time() + self.est_block_sec(len(left))
            if eta >= self.stop_at.timestamp():
                raise Halt(12, f"区画 {b} を始めると --stop-at を越える見込み（残り {len(left)} 本・見込み "
                               f"{int(self.est_block_sec(len(left)))} 秒）。区画の境で止めた")
        print(f"区画 {b}: {len(left)} / {len(block_items)} 本", flush=True)
        self.store.event("block", block=b, left=len(left), total=len(block_items))
        while True:
            done = self.store.done_keys()
            left = [it for it in block_items if it["key"] not in done and self.err_key.get(it["key"], 0) < MAX_ERR_PER_KEY]
            if not left:
                break
            with cf.ThreadPoolExecutor(max_workers=self.a.parallel) as ex:
                futs: set = set()
                try:
                    for it in left:
                        while len(futs) >= self.a.parallel:
                            dn, futs = cf.wait(futs, return_when=cf.FIRST_COMPLETED)
                            for f in dn:
                                f.result()
                        if self.sent + len(futs) >= limit:
                            break
                        self.gate()
                        futs.add(ex.submit(self.one, it))
                finally:
                    for f in cf.as_completed(futs):
                        f.result()
            if self.halt:
                raise Halt(*self.halt)
            if self.sent >= limit:
                return
        done = self.store.done_keys()
        if any(it["key"] not in done for it in block_items):
            raise Halt(8, f"区画 {b} に、送る側の失敗で確定しない key が残った")

    def loop(self) -> int:
        limit = 1 if self.a.canary else (self.a.limit or 10 ** 9)
        blocks: dict = {}
        for it in self.todo_items():
            blocks.setdefault(it["block"], []).append(it)
        try:
            for b in sorted(blocks, key=lambda x: -1 if x is None else x):
                self.run_block(b, blocks[b], limit)
                if self.sent >= limit:
                    break
        except Halt as h:
            self.stop(h.rc, h.why)
            if h.rc == 9:
                print(f"STOP の file で止めた（走っていた本は待った）。続きは STOP を改名して同じ命令: {self.out / 'STOP'}")
            else:
                print(f"止めた（rc {h.rc}）: {h.why}")
            return h.rc
        left = [it for it in self.todo_items() if it["key"] not in self.store.done_keys()]
        unsettled = self.store.unsettled([it["key"] for it in left])
        self.store.event("end", sent=self.sent, left=len(left), unsettled=unsettled)
        print(f"送った {self.sent} 本・済んでいない key {len(left)}（{unsettled}）")
        return 0

    def todo_items(self) -> list[dict]:
        blocks = None if not self.a.blocks else {int(x) for x in self.a.blocks.split(",")}
        return [it for it in self.items if blocks is None or it["block"] in blocks]

def notify(cmd: str | None, rc: int, msg: str) -> None:
    if not cmd:
        return
    try:
        subprocess.run(["/bin/bash", "-c", cmd], env={**os.environ, "E5_RC": str(rc), "E5_MSG": msg[:300]},
                       timeout=60, capture_output=True)
    except Exception as e:
        print(f"知らせに失敗: {type(e).__name__}", file=sys.stderr)

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scripts", default=str(DEFAULT_SCRIPTS), help="syn_plan.py の dir（既定は research の dir）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("versions", help="版を記録する（送らない）")
    v.add_argument("--claude-bin", default=str(DEFAULT_BIN))
    v.add_argument("--plan")
    v.add_argument("--out", required=True)
    c = sub.add_parser("check", help="計画と requests を照らす（送らない）")
    c.add_argument("--plan", required=True)
    c.add_argument("--requests", required=True)
    r = sub.add_parser("run", help="送る（go の file が要る）")
    r.add_argument("--plan", required=True)
    r.add_argument("--requests", required=True)
    r.add_argument("--out-dir", required=True)
    r.add_argument("--claude-bin", default=str(DEFAULT_BIN))
    r.add_argument("--no-bin-pin", dest="bin_pin", action="store_false", help="試しだけ: sha256 の固定を照らさない")
    r.add_argument("--go-file")
    r.add_argument("--system-prompt-file", required=True, help="全部の本で同じ file（記録 11 の＝空の file）")
    r.add_argument("--max-output-tokens", required=True, help="CLAUDE_CODE_MAX_OUTPUT_TOKENS（記録 11 の＝17000）")
    r.add_argument("--parallel", type=int, default=1)
    r.add_argument("--deadline", type=int, default=None, help="1 本の壁時計の上限（秒）。既定は hb_trial.DEADLINE_S")
    r.add_argument("--blocks", help="回す区画（例 0,1）。既定は全部（区画 0 から順）")
    r.add_argument("--limit", type=int, help="この起動で送る本数の上限")
    r.add_argument("--canary", action="store_true", help="1 本だけ送って止まる（最初の本の raw を人が見る）")
    r.add_argument("--dry-run", action="store_true", help="送らずに何を送るかを出す")
    r.add_argument("--no-require-api-body", dest="require_api_body", action="store_false")
    r.add_argument("--stop-at", default=DEFAULT_STOP_AT, help="ISO 8601（時差つき）。空の字で止めの時刻なし（試しだけ）")
    r.add_argument("--default-run-sec", type=float, default=DEFAULT_RUN_SEC, help="区画の見込みの 1 本の秒（記録が無い時）")
    r.add_argument("--usage-cache", default="code/harness-v4/not-bundled/usage-cache.json")
    r.add_argument("--quota-poll", type=float, default=60.0, help="枠の線で待つ時の照らし直しの秒")
    r.add_argument("--limit-wait", type=float, default=600.0, help="上限・混雑の印のある失敗の後に待つ秒")
    r.add_argument("--notify", help="終わる時に bash -c で打つ命令（E5_RC・E5_MSG を渡す）")
    a = ap.parse_args(argv)
    _load_repo(Path(a.scripts).expanduser())
    rc, msg = 2, ""
    try:
        if a.cmd == "versions":
            b = resolve_bin(a.claude_bin)
            d = versions(b, Path(a.scripts).expanduser(), Path(a.plan) if a.plan else None)
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(json.dumps({k: d[k] for k in ("claude_version", "claude_agent_sdk", "python")}, ensure_ascii=False))
            return 0
        plan, items, specs = load_inputs(Path(a.plan), Path(a.requests))
        blocks = sorted({it["block"] for it in items}, key=lambda x: -1 if x is None else x)
        if a.cmd == "check":
            print(f"OK plan_md5={plan['plan_md5']} 本数={len(items)} 区画={blocks} model={MODEL} effort={EFFORT}")
            return 0
        if not 1 <= a.parallel <= MAX_PARALLEL:
            print(f"--parallel は 1〜{MAX_PARALLEL}", file=sys.stderr)
            return 2
        if a.max_output_tokens != "none" and not a.max_output_tokens.isdigit():
            print("--max-output-tokens は整数か none", file=sys.stderr)
            return 2
        a.deadline = a.deadline or hb.DEADLINE_S
        b = resolve_bin(a.claude_bin)
        if a.bin_pin and sha256_file(b)[:12] != BIN_SHA256_HEAD:
            print(f"claude の実体の sha256 が固定の値と違う: {b}。1 本も送っていない", file=sys.stderr)
            return 16
        version = claude_version(b)
        out = Path(a.out_dir).expanduser().resolve()
        if a.dry_run:
            st = varrun.Store(out, plan["store"])
            st.load()
            done = st.done_keys()
            left = [it for it in items if it["key"] not in done]
            print(f"DRY-RUN（送らない）: claude={b}（{version}）・残り {len(left)} / {len(items)} 本・並べる {a.parallel}"
                  f"・止めの時刻 {a.stop_at or 'なし'}")
            print("argv:", json.dumps(build_argv(b, Path(a.system_prompt_file).expanduser().resolve()), ensure_ascii=False))
            print("stdin: 指示の文（requests.jsonl の prompt・md5 を照らした）・環境:", list(clean_env()))
            s, wk, fresh, why = read_usage(Path(a.usage_cache).expanduser())
            print(f"枠: 週 {wk}%・session {s}・{'新しい' if fresh else '読めない／古い: ' + why}")
            return 0
        go = read_go(Path(a.go_file).expanduser() if a.go_file else None, plan, version)
        out.mkdir(parents=True, exist_ok=True)
        fd = os.open(out / "send_e5.lock", os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"二重起動（錠が取られている）: {out / 'send_e5.lock'}", file=sys.stderr)
            os.close(fd)
            return 11
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
        try:
            vers = versions(b, Path(a.scripts).expanduser(), Path(a.plan))
            (out / "meta").mkdir(exist_ok=True)
            (out / "meta" / f"versions-{time.strftime('%Y%m%d-%H%M%S')}.json").write_text(
                json.dumps(vers, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            run = Runner(a, plan, items, specs, b, version, bin_identity(b), vers)
            run.store.event("start", plan_md5=plan["plan_md5"], claude_version=version, parallel=a.parallel,
                            go_user_yes=go.get("user_yes"), canary=a.canary, limit=a.limit, blocks=a.blocks,
                            max_output_tokens=a.max_output_tokens, system_prompt_md5=run.sys_md5, stop_at=a.stop_at,
                            script=SCRIPT_VERSION, script_md5=vers["md5"]["send_e5.py"],
                            lines={"week": [WEEK_STOP, WEEK_START], "session": [SESSION_STOP, SESSION_START]})
            rc = run.loop()
            msg = f"送った {run.sent} 本" + (f"・止め: {run.halt[1]}" if run.halt else "")
            return rc
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
            notify(getattr(a, "notify", None), rc, msg)
    except sp.Stop as e:
        print(f"止めた（rc {e.rc}）: {e}", file=sys.stderr)
        if a.cmd == "run" and not a.dry_run:
            notify(getattr(a, "notify", None), e.rc, str(e))
        return e.rc

if __name__ == "__main__":
    sys.exit(main())
