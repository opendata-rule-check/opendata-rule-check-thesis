#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
from pathlib import Path

_real_connect = socket.socket.connect

def _guard(self, addr):
    if (isinstance(addr, tuple) and len(addr) > 1 and addr[1] == 11434) or "11434" in str(addr):
        raise ConnectionRefusedError("x_fake_cell: 11434 への接続は禁止（偽の口）")
    return _real_connect(self, addr)

socket.socket.connect = _guard
SCRIPTS = Path(__file__).resolve().parents[3] / ("code/harness-v4/research/investigations/"
                         "2026-10-21-synthetic-eval-design/scripts")

def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    for k in ("--plan", "--chunks", "--rule-out", "--out-dir"):
        ap.add_argument(k, required=True)
    ap.add_argument("--fake-spec", default="")
    a = ap.parse_args(argv)
    spec = json.loads(Path(a.fake_spec).read_text(encoding="utf-8")) if a.fake_spec else {}
    sys.path.insert(0, str(SCRIPTS))
    import syn_cell as scell
    sp, h0 = scell.sp, scell.h0
    gate, client, varrun = sp.gate, sp.client, sp.varrun
    calls = {"n": 0}
    script = spec.get("script") or ["ok"]
    ok_content = spec.get("content") or json.dumps({"answer": "決められない"}, ensure_ascii=False)

    def post(url, body, deadline):
        i = calls["n"]
        calls["n"] += 1
        oc = script[min(i, len(script) - 1)]
        if oc == "timeout":
            return client.HttpResult(28, None, "", 0.01, "偽の時間切れ")
        if oc == "error":
            return client.HttpResult(0, 500, "", 0.01, "偽の失敗")
        content = "<think>偽</think>読めない字" if oc == "unreadable" else ok_content
        resp = {"model": body.get("model"), "message": {"role": "assistant", "content": content, "thinking": "偽"},
                "done": True, "done_reason": "length" if oc == "length" else "stop", "prompt_eval_count": 10, "eval_count": 5}
        return client.HttpResult(0, 200, json.dumps(resp, ensure_ascii=False), 0.01, None)

    ok = gate.Verdict(True)
    for g in {gate, getattr(h0, "gate", gate)}:
        g.precall_verdict = lambda *x, **k: ok
        g.monitor_verdict = lambda *x, **k: ok
        g.emergency = lambda *x, **k: False
        g.load_model_verdict = lambda *x, **k: ok
        g.block_start_verdict = lambda *x, **k: ok
    deps = varrun.Deps(read=gate.read_now, loaded=lambda: [h0.MODEL], block_gate=lambda: (0, "RESOURCE_CHECK: OK"),
                       post=post, log_offset=lambda: 0, log_read=lambda off: "", sleep=lambda s: None,
                       clock=time.monotonic, stop_model=lambda m: None, monitor_interval=0.2, precall_retries=1,
                       precall_wait=0.0, log_settle=0.0)
    if os.environ.get("LLM_MODEL") != h0.MODEL:
        print("LLM_MODEL と h0.MODEL が違う", file=sys.stderr)
        return 12
    try:
        rc = scell.run(Path(a.plan), Path(a.chunks), Path(a.rule_out), Path(a.out_dir), deps, say=lambda *x, **k: None)
    except sp.Stop as e:
        print(f"Stop rc={e.rc}", file=sys.stderr)
        return e.rc
    print(json.dumps({"rc": rc, "posts": calls["n"]}))
    return rc

if __name__ == "__main__":
    sys.exit(main())
