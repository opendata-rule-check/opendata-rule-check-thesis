"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = "claude-sonnet-5-5"
EFFORT = "high"

STAGE2_BIN = Path("not-bundled/claude-cli")
ENV_ALLOW = ("HOME", "USER", "LOGNAME", "PATH", "LANG", "LC_ALL", "TMPDIR", "SHELL")
MAX_OUTPUT_TOKENS = "17000"
E5_SCRIPT = Path("not-bundled/send_e5.py")
E5_SCRIPT_MD5 = "e1fb140af3af"
GX_DIR = Path("not-bundled/gx")
GX_MD5 = "efc2a62e57f9"
GX_PY = GX_DIR / ".venv/bin/python"
SBX_PARENT = tempfile.gettempdir()
CUT = 4000

TOOL_JA = {"WebSearch": "Web 検索", "WebFetch": "ページを取る", "Read": "ファイルを読む", "Bash": "コマンドで計算",
           "Grep": "ファイルの中を探す", "Glob": "ファイルを探す"}
_TOOL_RE = re.compile(r"\b(" + "|".join(TOOL_JA) + r")\b")

def tool_ja(s) -> str:
    return _TOOL_RE.sub(lambda m: TOOL_JA[m.group(1)], str(s or ""))

PRESETS = {
    "rule": {"label": "Sonnet＋ルール（チャット）",
             "plain": "Claude アプリと同じく、確定ルールつきの指示と表を 1 通の文で送り、返った文をそのまま読む",
             "same_as": "以前の評価の実験の Sonnet＋ルールと同じ指示の文・同じ送り方（道具なし・1 往復・考える深さ high・出力の上限 17,000）"},
    "self": {"label": "Sonnet＋Web 検索＋計算（チャット）",
             "plain": "ルールは渡さず、国の標準の様式の表だと伝え、Sonnet に Web で調べさせる",
             "same_as": "以前の評価の実験の Sonnet＋Web 検索＋計算（G-self）と同じ指示の文・同じ道具（ファイルを読む・コマンドで計算〈網なし〉・"
                        "Web 検索・ページを取る〈元データの置き場は塞ぐ〉）・往復 30・900 秒"},
}

def md5_file(p: Path) -> str:
    try:
        return hashlib.md5(p.read_bytes()).hexdigest()
    except OSError:
        return ""

def md5_text(s: str) -> str:
    return hashlib.md5((s or "").encode("utf-8")).hexdigest()

_GX: dict = {}

def gx_module():
    ""
    if "m" in _GX:
        return _GX["m"]
    f = GX_DIR / "gx_run.py"
    if not md5_file(f).startswith(GX_MD5):
        _GX["m"] = None
        return None
    spec = importlib.util.spec_from_file_location("gx_run_stage2", f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    _GX["m"] = m
    return m

def state(preset: str, fake: bool) -> tuple[bool, str]:
    ""
    if preset not in PRESETS:
        return False, "知らないチャットの形です"
    if preset == "self" and gx_module() is None:
        return False, f"段階2 の台本（gx_run.py）の md5 が {GX_MD5} と違うか読めないので送りません"
    if fake:
        return True, ""
    if not (STAGE2_BIN.is_file() and os.access(STAGE2_BIN, os.X_OK)):
        return False, "段階2 と同じ実行の口（2.1.319 の版）が見つかりません"
    if preset == "rule" and not md5_file(E5_SCRIPT).startswith(E5_SCRIPT_MD5):
        return False, f"段階2 の E5 の台本の md5 が {E5_SCRIPT_MD5} と違うか読めないので、同じ送り方と言えません（送りません）"
    if preset == "self" and not GX_PY.is_file():
        return False, "段階2 の G 腕の Python（claude-agent-sdk 入り）が見つかりません"
    return True, ""

def build(preset: str, d: dict, A) -> dict:
    ""
    if preset == "rule":
        text, _ = A.l_prompt(d, "L3P")
        return {"prompt": text, "table": None}
    G = gx_module()
    with A.PROMPT_LOCK:
        text, table = G.prompts(A.sp, d, "G-self", seed=A.SEED)
    return {"prompt": text, "table": table}

def e5_argv(b: Path, system_file: Path) -> list[str]:
    ""
    return [str(b), "-p", "--safe-mode", "--tools", "", "--strict-mcp-config", "--disallowedTools", "mcp__*",
            "--max-turns", "1", "--no-session-persistence", "--model", MODEL, "--effort", EFFORT,
            "--output-format", "stream-json", "--verbose", "--system-prompt-file", str(system_file)]

def clean_env(fake: bool, extra: dict | None = None) -> dict:
    env = {k: os.environ[k] for k in ENV_ALLOW if k in os.environ}
    if fake:
        env.update({k: v for k, v in os.environ.items() if k.startswith("FAKE_")})
    env.update(extra or {})
    return env

def _cut(s: str, n: int = CUT) -> str:
    s = s if isinstance(s, str) else json.dumps(s, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + f"\n…（以下 {len(s) - n:,} 字は画面では省きました）"

def _result_text(c) -> str:
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        out = []
        for x in c:
            if isinstance(x, dict) and isinstance(x.get("text"), str):
                out.append(x["text"])
            elif isinstance(x, dict) and x.get("type") == "image":
                out.append("（画像）")
            else:
                out.append(json.dumps(x, ensure_ascii=False))
        return "\n".join(out)
    return json.dumps(c, ensure_ascii=False) if c is not None else ""

class Conv:
    ""

    def __init__(self, t0: float, prompt: str):
        self.t0 = t0
        self.msgs: list[dict] = [{"role": "user", "kind": "text", "text": prompt, "t": 0.0}]
        self.models: list[str] = []
        self.versions: dict = {}
        self.result: dict | None = None
        self.n_tool = 0
        self.tool_names: dict = {}

    def add(self, **m) -> None:
        m.setdefault("t", round(time.time() - self.t0, 1))
        self.msgs.append(m)

    def cli_event(self, ev: dict) -> None:
        t = ev.get("type")
        if t == "system" and ev.get("subtype") == "init":
            self.versions.update({k: ev.get(k) for k in ("claude_code_version", "model") if ev.get(k)})
            self.versions["tools"] = ev.get("tools")
        elif t == "assistant":
            msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
            self._assistant(msg.get("content"), msg.get("model"), kind_key="type")
        elif t == "user":
            msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
            self._user(msg.get("content"), kind_key="type")
        elif t == "result":
            self.result = {"is_error": bool(ev.get("is_error")), "subtype": ev.get("subtype"), "result": ev.get("result"),
                           "num_turns": ev.get("num_turns"), "usage": ev.get("usage"),
                           "model_usage": sorted((ev.get("modelUsage") or {}).keys()) if isinstance(ev.get("modelUsage"), dict) else [],
                           "cost": ev.get("total_cost_usd"), "duration_ms": ev.get("duration_ms")}

    def sdk_msg(self, m: dict) -> None:
        ty = m.get("_type")
        if ty == "SystemMessage" and m.get("subtype") == "init":
            data = m.get("data") if isinstance(m.get("data"), dict) else {}
            self.versions.update({k: data.get(k) for k in ("claude_code_version", "model") if data.get(k)})
            self.versions["tools"] = data.get("tools")
        elif ty == "AssistantMessage":
            self._assistant(m.get("content"), m.get("model"), kind_key="_type")
        elif ty == "UserMessage":
            self._user(m.get("content"), kind_key="_type")
        elif ty == "ResultMessage":
            mu = m.get("model_usage")
            self.result = {"is_error": bool(m.get("is_error")), "subtype": m.get("subtype"), "result": m.get("result"),
                           "num_turns": m.get("num_turns"), "usage": m.get("usage"),
                           "model_usage": sorted(mu.keys()) if isinstance(mu, dict) else [],
                           "cost": m.get("total_cost_usd"), "duration_ms": m.get("duration_ms")}

    def _assistant(self, content, model, kind_key: str) -> None:
        if isinstance(model, str) and model:
            self.models.append(model)
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            k = b.get(kind_key)
            if k in ("thinking", "ThinkingBlock"):
                self.add(role="assistant", kind="thinking", text=b.get("thinking") or "")
            elif k in ("text", "TextBlock"):
                self.add(role="assistant", kind="text", text=b.get("text") or "")
            elif k in ("tool_use", "ToolUseBlock"):
                self.n_tool += 1
                self.tool_names[b.get("id")] = b.get("name")
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                self.add(role="assistant", kind="tool_use", name=b.get("name") or "", id=b.get("id"),
                         input={k2: _cut(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False), 600) for k2, v in inp.items()})

    def _user(self, content, kind_key: str) -> None:
        for b in content if isinstance(content, list) else []:
            if isinstance(b, dict) and b.get(kind_key) in ("tool_result", "ToolResultBlock"):
                self.add(role="tool", kind="tool_result", id=b.get("tool_use_id"), name=self.tool_names.get(b.get("tool_use_id"), ""),
                         text=_cut(_result_text(b.get("content"))), is_error=bool(b.get("is_error")))

def _read_lines(p: subprocess.Popen, q: "queue.Queue") -> None:
    for line in p.stdout:
        q.put(line)
    q.put(None)

def _kill(p: subprocess.Popen) -> None:
    try:
        os.killpg(p.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass

def _pump(p: subprocess.Popen, on_line, prog, should_stop, deadline: float, conv: Conv) -> str:
    ""
    q: "queue.Queue" = queue.Queue()
    threading.Thread(target=_read_lines, args=(p, q), daemon=True).start()
    last = 0.0
    while True:
        if should_stop and should_stop():
            _kill(p)
            return "止めました（Sonnet との会話を切った）"
        if time.time() > deadline:
            _kill(p)
            return f"段階2 と同じ上限（{int(deadline - conv.t0)} 秒）で終わらなかったので止めました"
        try:
            line = q.get(timeout=0.5)
        except queue.Empty:
            continue
        if line is None:
            return ""
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict):
            on_line(ev)
        now = time.time()
        if prog and now - last >= 0.25:
            last = now
            prog("chat_tool" if conv.n_tool and conv.msgs[-1].get("kind") in ("tool_use", "tool_result") else "chat",
                 step=f"道具 {conv.n_tool} 回" if conv.n_tool else None)

def run(preset: str, d: dict, A, *, fake_bin: str | None = None, fake_agent: str | None = None,
        prog=None, should_stop=None) -> dict:
    ""
    fake = bool(fake_bin if preset == "rule" else fake_agent)
    out = {"preset": preset, "label": PRESETS.get(preset, {}).get("label", preset), "status": "error", "why": "",
           "final": None, "messages": [], "model_ids": [], "assistant_models": [], "versions": {}, "sec": None,
           "same_as": PRESETS.get(preset, {}).get("same_as", ""), "fake": fake, "model": MODEL, "effort": EFFORT}
    ok, why = state(preset, fake)
    if not ok:
        out.update(status="stopped", why=why)
        return out
    try:
        b = build(preset, d, A)
    except (Exception, SystemExit) as e:
        out.update(why=f"送る文を作れませんでした（{type(e).__name__}）")
        return out
    prompt = b["prompt"]
    out.update(prompt_md5=md5_text(prompt), prompt_chars=len(prompt), table_md5=md5_text(b["table"]) if b["table"] else None)
    t0 = time.time()
    conv = Conv(t0, prompt)
    guard_log: list = []
    fail = ""
    rc = None
    try:
        with tempfile.TemporaryDirectory(prefix="demo_chat_", dir=SBX_PARENT) as td:
            tdp = Path(td)
            if preset == "rule":
                sysf = tdp / "system.txt"
                sysf.write_text("", encoding="utf-8")
                cwd = tdp / "cwd"
                cwd.mkdir()
                bin_ = Path(fake_bin) if fake_bin else STAGE2_BIN
                argv = e5_argv(bin_, sysf)
                env = clean_env(fake, {"CLAUDE_CODE_MAX_OUTPUT_TOKENS": MAX_OUTPUT_TOKENS})
                deadline = t0 + int(getattr(A.sp.hb, "DEADLINE_S", 900) or 900)
                on_line = conv.cli_event
            else:
                G = gx_module()
                sbx = tdp / "sbx"
                sbx.mkdir()
                (sbx / "table.csv").write_text(b["table"], encoding="utf-8")
                pf = tdp / "prompt.txt"
                pf.write_text(prompt, encoding="utf-8")
                if fake_agent:
                    argv = [sys.executable, "-I", "-B", str(fake_agent), "--sbx", str(sbx), "--prompt-file", str(pf)]
                else:
                    argv = [str(GX_PY), "-I", "-B", str(HERE / "chat_agent.py"), "--sbx", str(sbx), "--prompt-file", str(pf),
                            "--gx", str(GX_DIR), "--expect-md5", GX_MD5, "--cli", str(STAGE2_BIN)]
                env = clean_env(fake)
                cwd = tdp
                deadline = t0 + int(G.DEADLINE_SEC) + 60

                def on_line(ev, _c=conv):
                    ty = ev.get("_type")
                    if ty == "msg" and isinstance(ev.get("m"), dict):
                        _c.sdk_msg(ev["m"])
                    elif ty == "guard" and isinstance(ev.get("e"), dict):
                        e = ev["e"]
                        guard_log.append({"tool": e.get("tool"), "decision": e.get("decision"), "why": e.get("why")})
                        if e.get("decision") == "deny":
                            _c.add(role="system", kind="note", text=f"{tool_ja(e.get('tool'))} を止めました: {tool_ja(e.get('why'))}")
                    elif ty == "start":
                        _c.versions.update({k: ev.get(k) for k in ("sdk", "cli", "script_md5") if ev.get(k)})
                    elif ty == "end":
                        if ev.get("outcome") == "timeout":
                            _c.versions["timeout"] = True
                    elif ty == "fatal":
                        _c.versions["fatal"] = str(ev.get("why") or "")[:200]
            try:
                p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                     cwd=str(cwd), env=env, start_new_session=True)
            except OSError as e:
                out.update(why=f"Sonnet の実行の口を起こせませんでした（{type(e).__name__}）")
                return out
            if preset == "rule":
                def feed():
                    try:
                        p.stdin.write(prompt)
                        p.stdin.close()
                    except OSError:
                        pass
                threading.Thread(target=feed, daemon=True).start()
            else:
                p.stdin.close()
            if prog:
                prog("chat")
            fail = _pump(p, on_line, prog, should_stop, deadline, conv)
            try:
                rc = p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                _kill(p)
    except OSError as e:
        out.update(why=f"作業のフォルダを作れませんでした（{type(e).__name__}）")
        return out
    out["sec"] = round(time.time() - t0, 1)
    out["messages"] = conv.msgs
    out["versions"] = conv.versions
    out["guard"] = {"n": len(guard_log), "denied": sum(1 for x in guard_log if x.get("decision") == "deny"),
                    "by_tool": {k: sum(1 for x in guard_log if x.get("tool") == k and x.get("decision") == "allow")
                                for k in sorted({x.get("tool") for x in guard_log if x.get("tool")})}}
    out["n_tool"] = conv.n_tool
    am = [m for m in conv.models if m != "<synthetic>"]
    out["assistant_models"] = sorted(set(am))
    r = conv.result or {}
    out["model_ids"] = r.get("model_usage") or []
    out.update(num_turns=r.get("num_turns"), usage=r.get("usage"), cost=r.get("cost"))
    if fail:
        out.update(status="stopped" if fail.startswith("止めました") else "no_result", why=fail)
        return out
    if conv.versions.get("fatal"):
        out.update(why=f"子が止まりました: {conv.versions['fatal']}")
        return out
    if conv.versions.get("timeout"):
        out.update(status="no_result", why="段階2 と同じ上限（900 秒）で終わらなかった＝結果なし")
        return out
    if not conv.result:
        out.update(why=f"会話が終わりの行の前に切れました（rc {rc}）")
        return out
    final = r.get("result")
    out["final"] = final if isinstance(final, str) else (json.dumps(final, ensure_ascii=False) if final is not None else None)
    if r.get("is_error"):
        txt = str(final or "")
        if r.get("subtype") in ("error_max_turns", "error_max_budget_usd") or "output token maximum" in txt:
            out.update(status="length", why=f"上限で切れた＝結果なし（{r.get('subtype') or '出力の上限越え'}）")
        else:
            out.update(why=f"Sonnet が失敗を返しました（{str(r.get('subtype') or '')[:60]}・rc {rc}）")
        return out
    if am and any(m != MODEL for m in am):
        out.update(status="other_model", why=f"答えたモデルが {MODEL} ではありません（{'・'.join(sorted(set(am)))}）")
        return out
    out.update(status="ok")
    return out

def read_answer(text: str | None, d: dict, A) -> dict:
    ""
    fs = A.sp.hb.parse_findings(text or "")
    if fs is None:
        return {"status": "bad_shape", "why": f"{A.SHAPE_MSG}（答えの文に findings の JSON が見つからない）", "findings_raw": None,
                "cells": []}
    return A.read_llm_answer({"findings": fs}, "stop", d)
