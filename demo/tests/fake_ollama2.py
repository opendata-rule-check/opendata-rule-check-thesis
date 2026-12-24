#!/usr/bin/env python3
"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TAGS = ["gemma4:e4b-it-qat", "gemma4:12b-it-q8_0", "gemma4:26b-a4b-it-qat", "qwen3.5:4b-q4_K_M",
        "qwen3.6:35b-a3b-q8_0", "gpt-oss:20b", "nemotron-3.5-lightning:30b-a3b-q4_K_M", "gemma4-e4b-base:q8_0",
        "gemma4-e4b-lora-p3:q8_0"]
A = argparse.Namespace(mode="good", loaded=[], count=None, load_delay=0.0, think_tokens=0, tok_delay=0.0, stall_after=0,
                       stall_sec=300.0, bad_after=0)
N: Counter = Counter()
LAST: dict = {}

def good_findings(text: str) -> list[dict]:
    lines = text.splitlines()
    k = next((i for i, ln in enumerate(lines) if ln.startswith("行,")), None)
    if k is None:
        return []
    hdr = lines[k].split(",")[1:]
    out = []
    for ln in lines[k + 1:]:
        if not ln.strip() or not re.match(r"^\d+,", ln):
            break
        r = ln.split(",")
        for j, v in enumerate(r[1:len(hdr) + 1]):
            if re.search(r"[ｦ-ﾟ]", v) or re.search(r"[０-９]", v):
                out.append({"row": int(r[0]), "column": hdr[j], "value": v, "rule": "C1", "symptom": "（偽の答え）",
                            "cause": "（偽の答え）", "candidates": ["（偽）"], "decision": "確定"})
    return out

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _raw(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._raw(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _chat(self, content: str, done_reason: str = "stop") -> None:
        if not LAST.get("stream"):
            self._json({"model": LAST.get("model"), "message": {"role": "assistant", "content": content}, "done": True,
                        "done_reason": done_reason, "fake": True})
            return
        self._stream(content, done_reason)

    def _stream(self, content: str, done_reason: str) -> None:
        ""
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        t0, k = time.time(), 0
        model = LAST.get("model")

        def emit(obj) -> bool:
            nonlocal k
            try:
                self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                return False
            k += 1
            if A.bad_after and k == A.bad_after:
                self.wfile.write(b"<not json line>\n")
                self.wfile.flush()
            if A.stall_after and k == A.stall_after:
                time.sleep(A.stall_sec)
                return False
            time.sleep(A.tok_delay)
            return True

        time.sleep(A.load_delay)
        if LAST.get("think") not in (None, False):
            for _ in range(A.think_tokens):
                if not emit({"model": model, "message": {"role": "assistant", "content": "", "thinking": "考"}, "done": False}):
                    return
        for i in range(0, len(content), 4):
            if not emit({"model": model, "message": {"role": "assistant", "content": content[i:i + 4]}, "done": False}):
                return
        emit({"model": model, "message": {"role": "assistant", "content": ""}, "done": True, "done_reason": done_reason,
              "eval_count": k, "prompt_eval_count": LAST.get("prompt_len", 0) // 4, "load_duration": int(A.load_delay * 1e9),
              "total_duration": int((time.time() - t0) * 1e9), "fake": True})

    def _bump(self, k: str) -> None:
        N[k] += 1
        if A.count:
            with open(A.count, "w", encoding="utf-8") as f:
                json.dump({**N, "last_chat": LAST}, f, ensure_ascii=False)

    def do_GET(self):
        self._bump("GET " + self.path)
        if self.path == "/api/ps":
            self._json({"models": [{"name": m, "model": m} for m in A.loaded]})
        elif self.path == "/api/tags":
            self._json({"models": [{"name": m} for m in TAGS]})
        else:
            self.send_error(404)

    def do_POST(self):
        p = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8"))
        text = p["messages"][0]["content"]
        cell_q = "答えは次の選択肢から1つ" in text
        LAST.clear()
        LAST.update({"model": p.get("model"), "think": p.get("think"), "stream": p.get("stream"),
                     "keep_alive": p.get("keep_alive"), "options": p.get("options"), "has_format": "format" in p,
                     "cell_question": cell_q, "prompt_len": len(text)})
        self._bump("POST " + self.path)
        m = A.mode
        if m in ("cell_fix", "cell_length") and cell_q:
            if m == "cell_fix":
                self._chat(json.dumps({"answer": "直す", "fix": "1"}, ensure_ascii=False))
            else:
                self._chat('{"answer": "直', "length")
            return
        if m in ("good", "cell_fix", "cell_length"):
            content = json.dumps({"answer": "決められない", "fix": ""} if cell_q else {"findings": good_findings(text)},
                                 ensure_ascii=False)
            self._chat(content)
        elif m == "length_bad":
            self._chat('{"findings": [{"row": 3, "column": "名称_カナ", "value": "ｱ', "length")
        elif m == "length_2nd":
            self._chat('{"findings": [{"row": 3, "colu', "length") if N["POST " + self.path] == 2 else self._chat(json.dumps({"findings": good_findings(text)}, ensure_ascii=False))
        elif m == "length_ok":
            self._chat(json.dumps({"findings": good_findings(text)}, ensure_ascii=False), "length")
        elif m == "http500":
            self._json({"error": "llama runner process has terminated: exit status 2"}, 500)
        elif m == "notjson":
            self._raw(200, b"Internal glitch: <not json>", "text/plain")
        elif m == "listbody":
            self._json([{"message": {"content": "{}"}}])
        elif m == "findings_str":
            self._chat(json.dumps({"findings": "oops"}))
        elif m == "findings_int":
            self._chat(json.dumps({"findings": [1, 2]}))
        elif m == "noloc":
            self._chat(json.dumps({"findings": [{"value": "x", "rule": "C1", "symptom": "（偽の答え）", "candidates": ["y"], "decision": "確定"}]}, ensure_ascii=False))
        elif m == "rule_list":
            self._chat(json.dumps({"findings": [{"row": 1, "column": "名称", "value": "x", "rule": ["R1"]}]},
                                  ensure_ascii=False))
        elif m == "empty":
            self._chat("")
        elif m == "slow":
            time.sleep(20)
            self._chat(json.dumps({"findings": []}))
        else:
            self._chat(json.dumps({"findings": []}))

def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--port", type=int, required=True)
    a.add_argument("--mode", default="good")
    a.add_argument("--loaded", default="")
    a.add_argument("--count", default=None)
    a.add_argument("--load-delay", type=float, default=0.0)
    a.add_argument("--think-tokens", type=int, default=0)
    a.add_argument("--tok-delay", type=float, default=0.0)
    a.add_argument("--stall-after", type=int, default=0)
    a.add_argument("--stall-sec", type=float, default=300.0)
    a.add_argument("--bad-after", type=int, default=0)
    a.add_argument("--extra-tags", default="", help="一覧に足す名（試し: 研究の台本の表に無い名）")
    ns = a.parse_args()
    if ns.port == 11434:
        raise SystemExit("11434 は本物の port")
    A.mode, A.loaded, A.count = ns.mode, [x for x in ns.loaded.split(",") if x], ns.count
    A.load_delay, A.think_tokens, A.tok_delay = ns.load_delay, ns.think_tokens, ns.tok_delay
    A.stall_after, A.stall_sec, A.bad_after = ns.stall_after, ns.stall_sec, ns.bad_after
    TAGS.extend(x for x in ns.extra_tags.split(",") if x)
    ThreadingHTTPServer(("127.0.0.1", ns.port), H).serve_forever()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
