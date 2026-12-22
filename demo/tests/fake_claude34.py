#!/usr/bin/env python3
"""卒業研究のデモ・研究の部品（公開版）。"""
import hashlib
import json
import os
import re
import sys
import time

argv = sys.argv[1:]
if argv[:1] in (["-v"], ["--version"]):
    print("9.9.9 (fake claude)")
    raise SystemExit(0)
text = sys.stdin.read()
rec, schema, skip = [], None, False
for i, x in enumerate(argv):
    if skip:
        rec.append("<schema>")
        try:
            schema = json.loads(x)
        except ValueError:
            schema = None
        skip = False
        continue
    rec.append(x)
    skip = x == "--json-schema"
if os.environ.get("FAKE_CLAUDE_ARGV"):
    with open(os.environ["FAKE_CLAUDE_ARGV"], "a", encoding="utf-8") as f:
        f.write(json.dumps({"argv": rec, "stdin_len": len(text), "env_has_claudecode": "CLAUDECODE" in os.environ,
                            "env_names": sorted(os.environ), "cwd_files": len(os.listdir("."))}, ensure_ascii=False) + "\n")
if os.environ.get("FAKE_CLAUDE_STDIN"):
    with open(os.environ["FAKE_CLAUDE_STDIN"], "a", encoding="utf-8") as f:
        f.write(json.dumps({"md5": hashlib.md5(text.encode("utf-8")).hexdigest(), "chars": len(text),
                            "schema": "cell" if schema and "answer" in (schema.get("properties") or {}) else
                            "findings" if schema else "none"}) + "\n")
mode = os.environ.get("FAKE_CLAUDE_MODE", "ok")
model = argv[argv.index("--model") + 1] if "--model" in argv else "?"
if mode == "bad_json":
    print("not json at all")
    raise SystemExit(0)
if mode == "slow":
    time.sleep(30)
dly = float(os.environ.get("FAKE_CLAUDE_TOK_DELAY", "0.02"))

def ev(o):
    print(json.dumps(o, ensure_ascii=False), flush=True)

def findings_of(t: str) -> list:
    lines = t.splitlines()
    k = next((i for i, ln in enumerate(lines) if ln.startswith("行,")), None)
    fs = []
    if k is None:
        return fs
    hdr = lines[k].split(",")[1:]
    for ln in lines[k + 1:]:
        if not re.match(r"^\d+,", ln):
            break
        r = ln.split(",")
        for j, v in enumerate(r[1:len(hdr) + 1]):
            if v != v.rstrip() or re.search(r"[０-９]", v):
                fx = v.rstrip().translate(str.maketrans("０１２３４５６７８９", "".join(map(str, range(10)))))
                fs.append({"row": int(r[0]), "column": hdr[j], "value": v, "rule": "C1", "symptom": "（偽の Sonnet）",
                           "cause": "（偽の Sonnet）", "candidates": [fx], "decision": "確定"})
    return fs

used = "claude-haiku-4-5" if mode == "other_model" else model
props = (schema or {}).get("properties") or {}
if "answer" in props:
    labels = (props["answer"].get("enum") or ["直す"])
    lab = next((x for x in labels if "直" in x), labels[0])
    obj = {"answer": lab, "fix": "偽の直す値"}
else:
    obj = {"findings": findings_of(text)}
js = json.dumps(obj, ensure_ascii=False)
is_err = mode in ("is_error", "length")
res_text = ("Claude's response exceeded the 17000 output token maximum." if mode == "length" else
            "（偽の Sonnet の答え）\n```json\n" + js + "\n```" if schema is None else js)
out = {"type": "result", "subtype": "error_during_execution" if mode == "is_error" else "success", "is_error": is_err,
       "result": res_text, "num_turns": 1, "total_cost_usd": 0.0, "duration_ms": 10,
       "usage": {"input_tokens": len(text), "output_tokens": len(js)}, "modelUsage": {used: {"inputTokens": 1, "outputTokens": 1}}}
if schema is not None:
    out["structured_output"] = obj
if "stream-json" in argv:
    ev({"type": "system", "subtype": "init", "model": model, "claude_code_version": "9.9.9", "tools": []})
    if "--include-partial-messages" in argv:
        for _ in range(int(os.environ.get("FAKE_CLAUDE_THINK", "20"))):
            ev({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                                   "delta": {"type": "thinking_delta", "thinking": "考"}}})
            time.sleep(dly)
        for i in range(0, len(js), 6):
            ev({"type": "stream_event", "event": {"type": "content_block_delta", "index": 1,
                                                   "delta": {"type": "input_json_delta", "partial_json": js[i:i + 6]}}})
            time.sleep(dly)
    else:
        time.sleep(dly * 10)
        ev({"type": "assistant", "message": {"model": used, "content": [
            {"type": "thinking", "thinking": "（偽の考えの要約）表の各列を決まりと照らす。", "signature": "x"},
            {"type": "text", "text": res_text}]}})
    if mode == "stream_cut":
        raise SystemExit(1)
    ev(out)
else:
    print(json.dumps(out, ensure_ascii=False))
