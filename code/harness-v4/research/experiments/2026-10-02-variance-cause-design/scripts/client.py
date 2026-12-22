"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass

BASE_URL = "http://localhost:11434"
CURL = "/usr/bin/curl"

@dataclass
class HttpResult:
    curl_rc: int
    http_status: int | None
    body: str
    elapsed_sec: float
    error: str | None = None

    @property
    def timed_out(self) -> bool:
        return self.curl_rc == 28

def openai_payload(model: str, prompt: str, temperature: float, top_p: float,
                   max_tokens: int, seed: int | None = None) -> dict:
    p = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "top_p": top_p,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if seed is not None:
        p["seed"] = seed
    return p

def native_chat_payload(model: str, prompt: str, temperature: float, top_p: float,
                        num_predict: int, think: bool | None) -> dict:
    p: dict = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "options": {"temperature": temperature, "top_p": top_p, "num_predict": num_predict},
    }
    if think is not None:
        p["think"] = think
    return p

def endpoint_url(endpoint: str, base_url: str = BASE_URL) -> str:
    return {"openai": f"{base_url}/v1/chat/completions", "native": f"{base_url}/api/chat"}[endpoint]

def curl_command(url: str, max_time_s: int) -> list[str]:
    return [CURL, "-sS", "--max-time", str(max_time_s), "--connect-timeout", "10",
            "-X", "POST", "-H", "Content-Type: application/json",
            "--data-binary", "@-", "-w", "\n%{http_code}", url]

def post_json(url: str, payload: dict, max_time_s: int) -> HttpResult:
    ""
    cmd = curl_command(url, max_time_s)
    t0 = time.monotonic()
    try:
        r = subprocess.run(cmd, input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                           capture_output=True, timeout=max_time_s + 30)
    except subprocess.TimeoutExpired:
        return HttpResult(-1, None, "", time.monotonic() - t0, "subprocess timeout(curl が止まらなかった)")
    elapsed = time.monotonic() - t0
    out = r.stdout.decode("utf-8", errors="replace")
    body, _, code = out.rpartition("\n")
    status = int(code) if code.strip().isdigit() and int(code) > 0 else None
    err = r.stderr.decode("utf-8", errors="replace").strip() or None
    return HttpResult(r.returncode, status, body, elapsed, err)

def parse_response(endpoint: str, body: str) -> dict:
    ""
    obj = json.loads(body)
    if endpoint == "openai":
        ch = obj["choices"][0]
        msg = ch.get("message", {})
        usage = obj.get("usage", {})
        return {
            "content": msg.get("content", ""),
            "thinking": msg.get("reasoning") or msg.get("reasoning_content"),
            "finish_reason": ch.get("finish_reason"),
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
        }
    msg = obj.get("message", {})
    return {
        "content": msg.get("content", ""),
        "thinking": msg.get("thinking"),
        "finish_reason": obj.get("done_reason"),
        "prompt_tokens": obj.get("prompt_eval_count"),
        "completion_tokens": obj.get("eval_count"),
    }
