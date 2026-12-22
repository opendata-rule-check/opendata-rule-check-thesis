#!/usr/bin/env python3
"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import sys
import time
from pathlib import Path

def emit(o: dict) -> None:
    sys.stdout.write(json.dumps(o, ensure_ascii=False) + "\n")
    sys.stdout.flush()

class EmitList(list):
    ""

    def append(self, x):
        super().append(x)
        emit({"_type": "guard", "e": {k: x.get(k) for k in ("tool", "decision", "why")}})

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sbx", required=True)
    ap.add_argument("--prompt-file", required=True)
    ap.add_argument("--gx", required=True)
    ap.add_argument("--expect-md5", required=True)
    ap.add_argument("--cli", default=None)
    a = ap.parse_args()
    gx = Path(a.gx) / "gx_run.py"
    h = hashlib.md5(gx.read_bytes()).hexdigest()
    if not h.startswith(a.expect_md5):
        emit({"_type": "fatal", "why": "段階2 の台本の md5 が違う"})
        return 3
    sys.path.insert(0, str(gx.parent))
    import gx_run as G
    if a.cli:
        G.CLI = Path(a.cli)
    import claude_agent_sdk as s
    sbx = Path(a.sbx)
    prompt = Path(a.prompt_file).read_text(encoding="utf-8")
    log = EmitList()
    emit({"_type": "start", "sdk": importlib.metadata.version("claude-agent-sdk"), "cli": Path(str(G.CLI)).name,
          "script_md5": h[:12], "max_turns": G.MAX_TURNS, "deadline": G.DEADLINE_SEC})

    async def go():
        async for m in s.query(prompt=prompt, options=G.options("G-self", sbx, log)):
            emit({"_type": "msg", "t": time.time(), "m": G.ser(m)})

    outcome = None
    try:
        asyncio.run(asyncio.wait_for(go(), G.DEADLINE_SEC))
    except asyncio.TimeoutError:
        outcome = "timeout"
    except Exception as e:
        emit({"_type": "fatal", "why": f"SDK の実行で失敗（{type(e).__name__}）"})
        return 4
    emit({"_type": "end", "outcome": outcome, "n_guard": len(log)})
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
