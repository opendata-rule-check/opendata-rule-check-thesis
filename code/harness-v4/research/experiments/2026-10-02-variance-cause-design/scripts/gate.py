"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import asdict, dataclass

LOAD_LIMIT = 8.0
LOAD_ABORT = 12.0
SWAPOUT_STOP = 1000
LOAD_MARGIN_GIB = 4.0
MODEL_RESIDENT_GIB = {
    "qwen3:4b": 5.17,
    "qwen3:30b-a3b": 20.0,

    "gemma4:e4b-it-qat": 7.0,
    "gemma4:26b-a4b-it-qat": 17.0,
    "gemma4:12b-it-q8_0": 14.5,
    "gemma4:31b-it-q8_0": 36.0,
    "qwen3.6:35b-a3b-q8_0": 38.0,
    "gpt-oss:20b": 14.5,
    "qwen3.5:4b-q4_K_M": 4.5,

    "nemotron-3.5-lightning:30b-a3b-q4_K_M": 24.5,

    "gemma4-e4b-base:q8_0": 10.0,
    "gemma4-e4b-lora-cv3-p4:q8_0": 10.0,
}

NOCOMP_NEED_GIB = {"qwen3.6:35b-a3b-q8_0": 33.0}
_NOCOMP_LABELS = {"free": "Pages free", "file_backed": "File-backed pages", "purgeable": "Pages purgeable"}
_READ = object()

_PAGE_LABELS = {
    "free": "Pages free",
    "inactive": "Pages inactive",
    "purgeable": "Pages purgeable",
    "speculative": "Pages speculative",
}

@dataclass(frozen=True)
class Reading:
    t: float
    load1: float
    swapouts: int
    usable_gib: float
    free_gib: float

    def as_dict(self) -> dict:
        return asdict(self)

@dataclass(frozen=True)
class Verdict:
    ok: bool
    reasons: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {"ok": self.ok, "reasons": list(self.reasons)}

def parse_vm_stat(text: str) -> dict:
    ""
    vals: dict[str, int | None] = {}
    m = re.search(r"page size of (\d+) bytes", text)
    vals["page_size"] = int(m.group(1)) if m else None
    for key, label in _PAGE_LABELS.items():
        mm = re.search(rf"^{re.escape(label)}:\s+(\d+)\.", text, re.M)
        vals[key] = int(mm.group(1)) if mm else None
    sw = re.search(r"^Swapouts:\s+(\d+)\.", text, re.M)
    vals["swapouts"] = int(sw.group(1)) if sw else None
    missing = sorted(k for k, v in vals.items() if v is None)
    if missing:
        raise ValueError(f"vm_stat の出力に次の項目が無い: {missing}")
    return vals

def usable_gib(v: dict) -> float:
    pages = v["free"] + v["inactive"] + v["purgeable"] + v["speculative"]
    return pages * v["page_size"] / 1024 ** 3

def read_now(vm_stat_path: str = "/usr/bin/vm_stat") -> Reading:
    out = subprocess.run([vm_stat_path], capture_output=True, text=True, timeout=30, check=True).stdout
    v = parse_vm_stat(out)
    return Reading(
        t=time.time(),
        load1=os.getloadavg()[0],
        swapouts=v["swapouts"],
        usable_gib=usable_gib(v),
        free_gib=v["free"] * v["page_size"] / 1024 ** 3,
    )

def parse_ps(body: str) -> list[str]:
    ""
    obj = json.loads(body)
    models = obj["models"]
    if not isinstance(models, list):
        raise ValueError("/api/ps の models が配列でない")
    return [m["name"] for m in models]

def nocomp_from(vm_text: str, sysctl_text: str) -> tuple[float, dict]:
    ""
    pages: dict[str, int] = {}
    for key, label in _NOCOMP_LABELS.items():
        mm = re.search(rf"^{re.escape(label)}:\s+(\d+)\.", vm_text, re.M)
        if not mm:
            raise ValueError(f"vm_stat の出力に {label} が無い")
        pages[key] = int(mm.group(1))
    sv = sysctl_text.split()
    if len(sv) != 2 or not all(x.isdigit() for x in sv):
        raise ValueError("sysctl の出力が reusable と pagesize の 2 つの数でない")
    pages["reusable"], ps = int(sv[0]), int(sv[1])
    if ps <= 0:
        raise ValueError("pagesize が 0")
    n = sum(pages.values()) * ps / 1024 ** 3
    parts = {k: round(v * ps / 1024 ** 3, 2) for k, v in pages.items()}
    parts["pagesize"] = ps
    return n, parts

def read_nocomp(vm_stat_path: str = "/usr/bin/vm_stat", sysctl_path: str = "/usr/sbin/sysctl") -> tuple[float, dict]:
    ""
    vm = subprocess.run([vm_stat_path], capture_output=True, text=True, timeout=30, check=True).stdout
    sc = subprocess.run([sysctl_path, "-n", "vm.page_reusable_count", "vm.pagesize"], capture_output=True, text=True,
                        timeout=30, check=True).stdout
    return nocomp_from(vm, sc)

def loaded_models(base_url: str = "http://localhost:11434") -> list[str]:
    r = subprocess.run(["/usr/bin/curl", "-sS", "--max-time", "5", f"{base_url}/api/ps"],
                       capture_output=True, text=True, timeout=15)
    if r.returncode != 0:
        raise RuntimeError(f"/api/ps に届かない: curl rc={r.returncode} {r.stderr.strip()}")
    return parse_ps(r.stdout)

def block_start_verdict(rc: int, output: str) -> Verdict:
    ""
    if rc == 0 and "RESOURCE_CHECK: OK" in output:
        return Verdict(True)
    return Verdict(False, (f"check_resources.sh rc={rc}",))

def nocomp_verdict(model: str, nocomp: float | None, parts: dict | None = None, usable: float | None = None) -> Verdict:
    ""
    need = NOCOMP_NEED_GIB[model]
    if nocomp is None:
        return Verdict(False, (f"空き N を測れない（閉じる）({model})",))
    detail = f"N {nocomp:.2f}GiB・部分 {parts or {}}・前の式 {usable if usable is None else round(usable, 2)}"
    if nocomp < need:
        return Verdict(False, (f"N {nocomp:.2f}GiB < 必要 {need:.2f}GiB({model})・{detail}",))
    return Verdict(True, (f"N {nocomp:.2f}GiB >= 必要 {need:.2f}GiB({model})・{detail}",))

def load_model_verdict(model: str, usable: float, loaded: list[str], nocomp=_READ, parts: dict | None = None) -> Verdict:
    ""
    if model in loaded:
        return Verdict(True)
    others = [m for m in loaded if m != model]
    if others:
        return Verdict(False, (f"別のモデルが載っている: {others}(他レーンの利用中の可能性。退避させない)",))
    if model not in MODEL_RESIDENT_GIB:
        return Verdict(False, (f"{model} の実メモリが未登録",))
    if model in NOCOMP_NEED_GIB:
        if nocomp is _READ:
            try:
                nocomp, parts = read_nocomp()
            except Exception as e:
                return Verdict(False, (f"空き N を測れない: {type(e).__name__}（閉じる）({model})",))
        return nocomp_verdict(model, nocomp, parts, usable)
    need = MODEL_RESIDENT_GIB[model] + LOAD_MARGIN_GIB
    if usable < need:
        return Verdict(False, (f"usable {usable:.2f}GiB < 必要 {need:.2f}GiB({model})",))
    return Verdict(True)

def precall_verdict(now: Reading, prev: Reading | None, loaded: list[str], model: str) -> Verdict:
    ""
    reasons = []
    if not now.load1 < LOAD_LIMIT:
        reasons.append(f"load1 {now.load1:.2f} >= {LOAD_LIMIT}")
    if prev is not None and now.swapouts > prev.swapouts:
        reasons.append(f"swapouts が増えた {prev.swapouts} -> {now.swapouts}")
    others = [m for m in loaded if m != model]
    if others:
        reasons.append(f"別のモデルが載っている: {others}")
    return Verdict(not reasons, tuple(reasons))

def monitor_verdict(samples: list[Reading], start: Reading) -> Verdict:
    ""
    reasons = []
    for a, b in zip(samples, samples[1:]):
        if a.load1 >= LOAD_ABORT and b.load1 >= LOAD_ABORT:
            reasons.append(f"load1 >= {LOAD_ABORT} が2回続いた({a.load1:.2f}, {b.load1:.2f})")
            break
    if any(s.swapouts > start.swapouts for s in samples):
        reasons.append("呼び出し中に swapouts が増えた")
    return Verdict(not reasons, tuple(reasons))

def emergency(now: Reading, block_start: Reading) -> bool:
    ""
    return now.swapouts - block_start.swapouts > SWAPOUT_STOP
