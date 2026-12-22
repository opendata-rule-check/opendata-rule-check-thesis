"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import json
import re
import time
from typing import Any

import requests

OLLAMA_CHAT_URL = "http://localhost:11434/v1/chat/completions"
OLLAMA_PS_URL = "http://localhost:11434/api/ps"

_THINK = re.compile(r"<think\b[^>]*>.*?</think\s*>", re.S | re.I)

def strip_think(text: str) -> str:
    return _THINK.sub("", text).strip()

def call_ollama(model: str, prompt: str, temperature: float | None = None,
                 timeout: float = 600.0) -> dict[str, Any]:
    ""
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
    }
    if temperature is not None:
        payload["temperature"] = temperature
    t0 = time.perf_counter()
    resp = requests.post(OLLAMA_CHAT_URL, json=payload, timeout=timeout)
    elapsed = time.perf_counter() - t0
    resp.raise_for_status()
    data = resp.json()
    raw_text = data["choices"][0]["message"]["content"]
    usage = data.get("usage", {})
    return {
        "elapsed_sec": elapsed,
        "raw_text": raw_text,
        "usage": usage,
    }

def get_ps_snapshot() -> Any:
    try:
        r = requests.get(OLLAMA_PS_URL, timeout=10)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        return {"error": str(e)}

_JSON_OBJ = re.compile(r"\{.*\}", re.S)
_PAIR = re.compile(r"(\d+)\s*[:\-]\s*[\"']?(\d{1,3}\s*-\s*\d{1,3})[\"']?")

def parse_answer(raw_text: str, keys: list[str]) -> dict[str, str | None]:
    ""
    text = strip_think(raw_text)
    result: dict[str, str | None] = {k: None for k in keys}
    m = _JSON_OBJ.search(text)
    if m:
        try:
            obj = json.loads(m.group(0))
            for k, v in obj.items():
                key = str(k)
                if key in result and isinstance(v, str):
                    result[key] = v.strip()
            if any(v is not None for v in result.values()):
                return result
        except Exception:
            pass
    for mm in _PAIR.finditer(text):
        idx, val = mm.group(1), mm.group(2).replace(" ", "")
        if idx in result and result[idx] is None:
            result[idx] = val
    return result

def normalize_answer(s: str | None) -> str | None:
    if s is None:
        return None
    s = s.strip()
    for ch in "‐‑–—−ー－":
        s = s.replace(ch, "-")
    m = re.match(r"^(\d{1,3})\s*-\s*(\d{1,3})$", s)
    if not m:
        return s
    return f"{int(m.group(1))}-{int(m.group(2))}"
