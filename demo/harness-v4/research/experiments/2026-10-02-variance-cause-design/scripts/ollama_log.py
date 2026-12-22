"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

DEFAULT_LOG = "/opt/homebrew/var/log/ollama.log"
GEN_PATHS = ("/api/generate", "/api/chat", "/v1/chat/completions", "/v1/completions")

_TOPK_TOPP = re.compile(r"top_k = (\d+), top_p = ([0-9.]+)")
_TEMP = re.compile(r"\btemp = ([0-9.]+)")
_NTOK = re.compile(r"task\.n_tokens = (\d+)")
_GIN = re.compile(r'^\[GIN\][^|]*\|\s*(\d{3})\s*\|\s*([^|]+?)\s*\|[^|]*\|\s*(\w+)\s+"([^"]+)"')

class LogRotated(RuntimeError):
    pass

@dataclass
class Sampler:
    top_k: int
    top_p: float
    temp: float
    n_tokens: int | None = None

@dataclass
class Segment:
    samplers: list[Sampler] = field(default_factory=list)
    gen_requests: list[tuple[str, str, str]] = field(default_factory=list)
    model_loads: int = 0

    def as_dict(self) -> dict:
        return {
            "samplers": [s.__dict__ for s in self.samplers],
            "gen_requests": [list(g) for g in self.gen_requests],
            "model_loads": self.model_loads,
        }

def offset(path: str = DEFAULT_LOG) -> int:
    return os.path.getsize(path)

def read_segment(start: int, path: str = DEFAULT_LOG) -> str:
    size = os.path.getsize(path)
    if size < start:
        raise LogRotated(f"ログが縮んだ({start} -> {size})。区間を照合できない")
    with open(path, "rb") as f:
        f.seek(start)
        return f.read().decode("utf-8", errors="replace")

def parse_segment(text: str) -> Segment:
    seg = Segment()
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if "sampler params:" in line:
            top_k = top_p = temp = None
            j = i + 1
            while j < len(lines) and j <= i + 6 and "sampler params:" not in lines[j]:
                m = _TOPK_TOPP.search(lines[j])
                if m:
                    top_k, top_p = int(m.group(1)), float(m.group(2))
                    t = _TEMP.search(lines[j])
                    temp = float(t.group(1)) if t else None
                j += 1
            n_tokens = None
            k = i + 1
            while k < len(lines) and "sampler params:" not in lines[k]:
                n = _NTOK.search(lines[k])
                if n:
                    n_tokens = int(n.group(1))
                    break
                k += 1
            if top_k is not None and temp is not None:
                seg.samplers.append(Sampler(top_k, top_p, temp, n_tokens))
        elif line.startswith("[GIN]"):
            g = _GIN.search(line)
            if g and g.group(3) == "POST" and g.group(4) in GEN_PATHS:
                seg.gen_requests.append((g.group(1), g.group(2), g.group(4)))
        elif "starting llama-server" in line:
            seg.model_loads += 1
        i += 1
    return seg

def check_call(seg: Segment, prompt_tokens: int | None, temperature: float, top_p: float) -> dict:
    ""
    mine = [s for s in seg.samplers if prompt_tokens is not None and s.n_tokens == prompt_tokens]
    result: dict = {
        "n_samplers_in_segment": len(seg.samplers),
        "n_gen_requests_in_segment": len(seg.gen_requests),
        "model_loads_in_segment": seg.model_loads,
        "identified_by": "n_tokens",
    }
    if not mine and len(seg.samplers) == 1 and len(seg.gen_requests) == 1:

        mine = list(seg.samplers)
        result["identified_by"] = "uniqueness"
    if len(mine) != 1:
        result["sampler_status"] = "unidentified" if not mine else "ambiguous"
    else:
        s = mine[0]
        match = abs(s.temp - temperature) < 1e-3 and abs(s.top_p - top_p) < 1e-3
        result.update(sampler_status="match" if match else "MISMATCH",
                      sampler_temp=s.temp, sampler_top_p=s.top_p, sampler_top_k=s.top_k)

    if not seg.gen_requests:
        result["foreign_requests"] = None
    else:
        result["foreign_requests"] = len(seg.gen_requests) - 1
    return result
