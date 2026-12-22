#!/usr/bin/env python3
"""卒業研究のデモ・研究の部品（公開版）。"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--sbx", required=True)
ap.add_argument("--prompt-file", required=True)
a, _ = ap.parse_known_args()
mode = os.environ.get("FAKE_AGENT_MODE", "ok")
prompt = Path(a.prompt_file).read_text(encoding="utf-8")
table = (Path(a.sbx) / "table.csv").read_text(encoding="utf-8")
if os.environ.get("FAKE_AGENT_LOG"):
    with open(os.environ["FAKE_AGENT_LOG"], "a", encoding="utf-8") as f:
        f.write(json.dumps({"prompt_md5": hashlib.md5(prompt.encode()).hexdigest(), "chars": len(prompt),
                            "table_md5": hashlib.md5(table.encode()).hexdigest(),
                            "sbx_files": sorted(os.listdir(a.sbx))}) + "\n")
dly = 1.0 if mode == "slow" else 0.05
M = "claude-haiku-4-5" if mode == "other_model" else "claude-sonnet-5-5"

def emit(o):
    sys.stdout.write(json.dumps(o, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    time.sleep(dly)

if mode == "fatal":
    emit({"_type": "fatal", "why": "（偽の子の失敗）"})
    raise SystemExit(4)
emit({"_type": "start", "sdk": "0.0.0-fake", "cli": "fake", "script_md5": "fake", "max_turns": 30, "deadline": 900})
emit({"_type": "msg", "m": {"_type": "SystemMessage", "subtype": "init",
                            "data": {"model": "claude-sonnet-5-5", "claude_code_version": "9.9.9",
                                     "tools": ["Read", "Glob", "Grep", "Bash", "WebSearch", "WebFetch"]}}})
emit({"_type": "msg", "m": {"_type": "AssistantMessage", "model": M, "content": [
    {"_type": "ThinkingBlock", "thinking": "（偽の考えの要約）様式の決まりを Web で調べる。", "signature": "x"},
    {"_type": "ToolUseBlock", "id": "t1", "name": "WebSearch", "input": {"query": "自治体標準オープンデータセット 指定緊急避難場所 様式"}}]}})
emit({"_type": "guard", "e": {"tool": "WebSearch", "decision": "allow", "why": None}})
emit({"_type": "msg", "m": {"_type": "UserMessage", "content": [
    {"_type": "ToolResultBlock", "tool_use_id": "t1", "content": "（偽の検索の結果）デジタル庁 自治体標準オープンデータセット の様式の頁", "is_error": False}]}})
emit({"_type": "msg", "m": {"_type": "AssistantMessage", "model": M, "content": [
    {"_type": "ToolUseBlock", "id": "t2", "name": "WebFetch", "input": {"url": "https://www.example.lg.jp/opendata", "prompt": "様式"}}]}})
emit({"_type": "guard", "e": {"tool": "WebFetch", "decision": "deny", "why": "この宛先は塞いである"}})
emit({"_type": "msg", "m": {"_type": "UserMessage", "content": [
    {"_type": "ToolResultBlock", "tool_use_id": "t2", "content": "この宛先は塞いである", "is_error": True}]}})
emit({"_type": "msg", "m": {"_type": "AssistantMessage", "model": M, "content": [
    {"_type": "ToolUseBlock", "id": "t3", "name": "Bash", "input": {"command": "head -3 table.csv"}}]}})
emit({"_type": "guard", "e": {"tool": "Bash", "decision": "allow", "why": None}})
emit({"_type": "msg", "m": {"_type": "UserMessage", "content": [
    {"_type": "ToolResultBlock", "tool_use_id": "t3", "content": [{"type": "text", "text": "\n".join(table.splitlines()[:3])}], "is_error": False}]}})
fs = []
lines = table.splitlines()
hdr = lines[0].split(",")[1:] if lines else []
for ln in lines[1:]:
    if not re.match(r"^\d+,", ln):
        continue
    r = ln.split(",")
    for j, v in enumerate(r[1:len(hdr) + 1]):
        if re.search(r"[０-９]", v):
            fs.append({"row": int(r[0]), "column": hdr[j], "value": v, "rule": "（Web で調べた）", "symptom": "全角数字",
                       "cause": "（偽）", "candidates": [v.translate(str.maketrans("０１２３４５６７８９", "".join(map(str, range(10)))))], "decision": "確定"})
final = "表を調べました。\n```json\n" + json.dumps({"findings": fs}, ensure_ascii=False) + "\n```"
emit({"_type": "msg", "m": {"_type": "AssistantMessage", "model": M, "content": [{"_type": "TextBlock", "text": final}]}})
if mode == "timeout":
    emit({"_type": "end", "outcome": "timeout", "n_guard": 3})
    raise SystemExit(0)
emit({"_type": "msg", "m": {"_type": "ResultMessage", "subtype": "error_max_turns" if mode == "max_turns" else "success",
                            "is_error": mode == "max_turns", "num_turns": 4, "result": final, "total_cost_usd": 0.0,
                            "usage": {"input_tokens": len(prompt), "output_tokens": len(final)}, "duration_ms": 10,
                            "model_usage": {M: {}}}})
emit({"_type": "end", "outcome": None, "n_guard": 3})
