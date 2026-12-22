"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import syn_plan as sp

client, gate, varrun = sp.client, sp.gate, sp.varrun

QWEN4_MODEL = "qwen4:35b-a3b-q4_K_M"
QWEN4_HEAD = "qwen4:"
MAIN_BASE = "http://localhost:11434"
QWEN4_BASE = "http://127.0.0.1:11435"
OLLAMA_BIN = "ollama"
QWEN4_HOST = "127.0.0.1:11435"
SERVE_LOG = "ollama-serve.log"
RESIDENT_GIB_PROVISIONAL = 36.0
NOCOMP_LINE_GIB = RESIDENT_GIB_PROVISIONAL - 5.0
NUM_PREDICT_QWEN4 = 34000
DEADLINE_S_QWEN4 = 3600
MAIN_TAG = "11434:"
QWEN4_TAG = "11435:"

_orig_endpoint_url = client.endpoint_url
_orig_loaded_models = gate.loaded_models
_orig_real_deps = varrun.real_deps

def endpoint_url(endpoint: str, base_url: str = QWEN4_BASE) -> str:
    return _orig_endpoint_url(endpoint, base_url)

def loaded_models(base_url: str | None = None) -> list[str]:
    ""
    main = [MAIN_TAG + n for n in _orig_loaded_models(MAIN_BASE)]
    q4 = _orig_loaded_models(base_url or QWEN4_BASE)
    if main:
        return main + [QWEN4_TAG + n for n in q4]
    return q4

def stop_qwen4(model: str) -> None:
    subprocess.run([OLLAMA_BIN, "stop", model], capture_output=True, text=True, timeout=60,
                   env={**os.environ, "OLLAMA_HOST": QWEN4_HOST})

def real_deps(log_path: str):
    deps = _orig_real_deps(log_path)
    deps.stop_model = stop_qwen4
    return deps

QWEN_FAMILY_HEADS = ("qwen3.5:", "qwen3.6:")

def with_qwen4_family(families: list) -> list:
    ""
    idx = [i for i, (heads, _) in enumerate(families) if tuple(heads[:2]) == QWEN_FAMILY_HEADS]
    if len(idx) != 1:
        raise SystemExit(f"[qwen4] 生成の設定の表に Qwen の族 {QWEN_FAMILY_HEADS} の行がちょうど 1 つ無い（{len(idx)}）")
    out = list(families)
    heads, v = out[idx[0]]
    if QWEN4_HEAD not in heads:
        out[idx[0]] = (tuple(heads) + (QWEN4_HEAD,), v)
    return out

def apply() -> None:
    ""
    sp._SAMPLING_FAMILIES = with_qwen4_family(sp._SAMPLING_FAMILIES)
    client.endpoint_url = endpoint_url
    gate.loaded_models = loaded_models
    gate.MODEL_RESIDENT_GIB[QWEN4_MODEL] = RESIDENT_GIB_PROVISIONAL
    gate.NOCOMP_NEED_GIB[QWEN4_MODEL] = NOCOMP_LINE_GIB
    sp.hb.NUM_PREDICT = NUM_PREDICT_QWEN4
    sp.hb.DEADLINE_S = DEADLINE_S_QWEN4
    varrun.real_deps = real_deps

def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    apply()
    if not sp.in_sampling_table(QWEN4_MODEL):
        print(f"止めた: 生成の設定の表に {QWEN4_MODEL} が無い（包みの差し込み with_qwen4_family の後でも当たらない）", file=sys.stderr)
        return 2
    if argv[:1] == ["run"]:
        if not os.environ.get("LLM_MODEL", "").startswith(QWEN4_HEAD):
            print(f"止めた: LLM_MODEL が {QWEN4_HEAD} で始まらない（この包みは Qwen4 だけ。他のモデルは syn_plan.py をそのまま）", file=sys.stderr)
            return 2
        if "--log-path" not in argv:
            argv += ["--log-path", SERVE_LOG]
    return sp.main(argv)

if __name__ == "__main__":
    sys.exit(main())
