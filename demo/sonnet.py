"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
COUNT = Path(os.environ.get("DEMO_RUNS_DIR") or (HERE / "runs")) / "sonnet-count.json"
VIA = "Claude Sonnet 5.5（Agent SDK）"
TOKEN_LIKE = re.compile(r"(sk-[A-Za-z0-9_\-]{8,}|[A-Za-z0-9_\-]{40,})")

def resolve_bin(name: str) -> str | None:
    return name if os.path.isabs(name) and os.access(name, os.X_OK) else shutil.which(name)

def version(bin_path: str) -> str:
    ""
    try:
        cp = subprocess.run([bin_path, "-v"], capture_output=True, text=True, timeout=20)
        m = re.search(r"\d+\.\d+\.\d+", cp.stdout or "")
        return m.group(0) if m else "不明"
    except (OSError, subprocess.SubprocessError):
        return "不明"

def _today() -> str:
    return time.strftime("%Y-%m-%d")

def used_today() -> int:
    try:
        return int(json.loads(COUNT.read_text(encoding="utf-8")).get(_today(), 0))
    except (OSError, ValueError, AttributeError):
        return 0

def _bump() -> None:
    try:
        d = json.loads(COUNT.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            d = {}
    except (OSError, ValueError):
        d = {}
    d[_today()] = int(d.get(_today(), 0)) + 1
    COUNT.parent.mkdir(parents=True, exist_ok=True)
    COUNT.write_text(json.dumps(d), encoding="utf-8")

def _clean(s: str, n: int = 300) -> str:
    return TOKEN_LIKE.sub("［伏せた］", (s or "")[:n])

def _run_stream(argv: list, text: str, cfg: dict, env: dict, prog, should_stop, t0: float):
    ""
    import queue
    import signal
    import threading
    q: "queue.Queue" = queue.Queue()
    errbuf: list[str] = []
    n_think = n_out = 0
    t_first = None
    recent: list[float] = []
    last_push = 0.0
    res = None
    deadline = t0 + int(cfg.get("timeout", 300))

    def push(phase, force=False):
        nonlocal last_push
        now = time.time()
        if prog and (force or now - last_push >= 0.25):
            last_push = now
            while recent and now - recent[0] > 3:
                recent.pop(0)
            prog(phase, t_first=t_first, think_tokens=n_think, out_tokens=n_out,
                 tok_s=round(len(recent) / 3, 1) if t_first else None)

    with tempfile.TemporaryDirectory(prefix="demo_sonnet_") as cwd:
        try:
            p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 cwd=cwd, env=env, start_new_session=True)
        except OSError as e:
            return None, None, "", f"Sonnet の実行の口を起こせませんでした（{type(e).__name__}）"

        def feed():
            try:
                p.stdin.write(text)
                p.stdin.close()
            except OSError:
                pass

        def read_out():
            for line in p.stdout:
                q.put(line)
            q.put(None)

        def read_err():
            errbuf.append(p.stderr.read(4000))

        for fn in (feed, read_out, read_err):
            threading.Thread(target=fn, daemon=True).start()

        def kill():
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass

        push("wait_sonnet", True)
        while True:
            if should_stop and should_stop():
                kill()
                return None, None, "", "止めました（Sonnet の流れを切った）"
            if time.time() > deadline:
                kill()
                return None, None, "", f"Sonnet の答えが {cfg.get('timeout', 300)} 秒で返りませんでした"
            try:
                line = q.get(timeout=0.5)
            except queue.Empty:
                continue
            if line is None:
                break
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if not isinstance(ev, dict):
                continue
            if ev.get("type") == "result":
                res = ev
                continue
            if ev.get("type") != "stream_event":
                continue
            e = ev.get("event") if isinstance(ev.get("event"), dict) else {}
            dl = e.get("delta") if isinstance(e.get("delta"), dict) else {}
            kind = dl.get("type")
            now = time.time()
            if kind == "thinking_delta":
                n_think += 1
            elif kind in ("text_delta", "input_json_delta"):
                n_out += 1
            else:
                continue
            recent.append(now)
            if t_first is None:
                t_first = now
            push("write" if n_out else "think")
        try:
            rc = p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            kill()
            rc = None
    push("read", True)
    err_s = (errbuf[0] if errbuf else "")[:400]
    if res is None:
        return None, rc, err_s, f"Sonnet の流れが終わりの行の前に切れました（rc {rc}）: {_clean(err_s, 160)}"
    return res, rc, err_s, ""

def call(text: str, schema: dict, cfg: dict, prog=None, should_stop=None) -> dict:
    ""
    out = {"ok": False, "status": "error", "content": None, "done_reason": None, "model_ids": [], "sec": None,
           "why": "", "effort": cfg.get("effort") or "既定（--effort なし）", "via": VIA, "version": cfg.get("version", "不明"),
           "model": cfg["model"]}
    if used_today() >= int(cfg.get("daily_cap", 3)):
        out.update(status="cap", why=f"今日の Sonnet の上限（{cfg.get('daily_cap', 3)} 本）に達したので送りませんでした")
        return out
    b = resolve_bin(cfg["bin"])
    if not b:
        out.update(status="no_bin", why="Sonnet の実行の口が見つかりません")
        return out
    stream = prog is not None and cfg.get("stream", True) is not False
    fmt = ["--output-format", "stream-json", "--verbose", "--include-partial-messages"] if stream else ["--output-format", "json"]
    argv = [b, "-p", "--model", cfg["model"], "--safe-mode", "--tools", "", "--disallowedTools", "mcp__*",
            "--no-session-persistence", *fmt, "--json-schema", json.dumps(schema, ensure_ascii=False)]
    if cfg.get("effort"):
        argv += ["--effort", str(cfg["effort"])]
    env = dict(os.environ)
    if cfg.get("as_experiment"):
        empty = COUNT.parent / "empty-system.txt"
        empty.parent.mkdir(parents=True, exist_ok=True)
        empty.write_text("", encoding="utf-8")
        argv = [b, "-p", "--safe-mode", "--tools", "", "--strict-mcp-config", "--disallowedTools", "mcp__*", "--max-turns", "1",
                "--no-session-persistence", "--model", cfg["model"], "--effort", str(cfg["effort"]), *fmt, "--system-prompt-file", str(empty)]
        env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = str(int(cfg["max_output_tokens"]))
    for k in cfg.get("env_drop", ["CLAUDECODE"]):
        env.pop(k, None)
    t0 = time.time()
    _bump()
    if stream:
        res, rc, err_s, fail = _run_stream(argv, text, cfg, env, prog, should_stop, t0)
        out["sec"] = round(time.time() - t0, 1)
        if fail:
            out.update(why=fail, status="stopped" if fail.startswith("止めました") else "error")
            return out
    else:
        try:
            with tempfile.TemporaryDirectory(prefix="demo_sonnet_") as cwd:
                cp = subprocess.run(argv, input=text, capture_output=True, text=True, timeout=int(cfg.get("timeout", 300)),
                                    cwd=cwd, env=env, start_new_session=True)
        except subprocess.TimeoutExpired:
            out.update(why=f"Sonnet の答えが {cfg.get('timeout', 300)} 秒で返りませんでした", sec=round(time.time() - t0, 1))
            return out
        except OSError as e:
            out.update(why=f"Sonnet の実行の口を起こせませんでした（{type(e).__name__}）")
            return out
        out["sec"] = round(time.time() - t0, 1)
        rc = cp.returncode
        try:
            res = json.loads(cp.stdout)
            if not isinstance(res, dict):
                raise ValueError("not object")
        except ValueError:
            out.update(why=f"Sonnet の答えの形が読めませんでした（rc {rc}）: {_clean(cp.stderr, 160)}")
            return out
    mu = res.get("modelUsage")
    u = res.get("usage")
    out["cost_usd"] = res.get("total_cost_usd") if isinstance(res.get("total_cost_usd"), (int, float)) else None
    out["usage"] = {k: u.get(k) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                    if isinstance(u.get(k), int)} if isinstance(u, dict) else {}
    out["model_ids"] = sorted(mu) if isinstance(mu, dict) else []
    if res.get("is_error") and "output token maximum" in str(res.get("result") or ""):
        out.update(status="length", why=f"途中で切れた（出力の上限 {int(cfg.get('max_output_tokens') or 0):,}）＝結果なし" if cfg.get("max_output_tokens") else "途中で切れた（出力の上限）＝結果なし")
        return out
    if res.get("is_error") or rc != 0:
        out.update(why=f"Sonnet が失敗を返しました（{_clean(str(res.get('subtype') or ''), 60)}・rc {rc}）")
        return out
    if cfg["model"] not in out["model_ids"]:
        out.update(status="other_model", why=f"答えたモデルが {cfg['model']} ではありません（{'・'.join(out['model_ids']) or '不明'}）")
        return out
    so = res.get("structured_output")
    out["content"] = so if isinstance(so, (dict, list)) else res.get("result")
    out["done_reason"] = "length" if res.get("stop_reason") == "max_tokens" else "stop"
    out.update(ok=True, status="ok")
    return out
