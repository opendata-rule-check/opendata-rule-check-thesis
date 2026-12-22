#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
SCRIPTS = Path(__file__).resolve().parents[4] / ("code/harness-v4/research/investigations/"
                         "2026-10-21-synthetic-eval-design/scripts")
MODEL = "claude-sonnet-5-5"
EFFORT = "high"
CLI = Path.home() / ".local/share/claude/versions/2.1.319"
SBX_ROOT = Path("/private/tmp/agent-sbx")
ENV_ALLOW = ("HOME", "USER", "LOGNAME", "PATH", "LANG", "LC_ALL", "TMPDIR", "SHELL")

MAX_TURNS = 30
DEADLINE_SEC = 900
MAX_OUTPUT_TOKENS = "17000"
WEB_CAPS = {"WebSearch": 10, "WebFetch": 10}
MAX_BUDGET_USD = 5.0
SCRIPT_VERSION = "gx-run/0.3.1"

_D = "\u2014"
NUDGE_LIMIT = (
    f"Output token limit hit. Resume directly {_D} no apology, no recap of what you were doing. "
    "Pick up mid-thought if that is where the cut happened. Break remaining work into smaller pieces.",
    "Output token limit hit while you were still reasoning, before this response produced any text or tool call. "
    "That reasoning was not kept and is not part of this conversation, so there is nothing to resume. Continue from the "
    "conversation above: reason much more briefly and produce your answer or next tool call well within the output limit.",
    "Your response was cut off because it exceeded the output token limit. Continue from where you left off and finish "
    "the response. Start a new code fence or table header first if you were inside one.",
    "[Your previous response reached the output limit with no visible output. Please continue and produce a brief "
    "user-visible response or tool call right away.]",
)

NUDGE_STREAM = (
    f"Your response above was cut off mid-stream. Resume directly from where it stops {_D} no apology, no recap. "
    "If none of it survived, answer the request from the start.",
    "Your response above was cut off mid-stream and only your next message is delivered. "
    f"Write the complete response again from the start {_D} no apology, no mention of the cut-off.",
)

AGENT_TOOLS = ["Read", "Glob", "Grep", "Bash"]
WEB_TOOLS = ["WebSearch", "WebFetch"]

BLOCK_SUFFIX = ("lg.jp", "data.go.jp", "ckan.jp", "bodik.jp", "github.com", "githubusercontent.com", "gitlab.com",
                "archive.org", "archive.today", "archive.ph", "kaggle.com", "huggingface.co", "e-stat.go.jp",
                "geospatial.jp", "linkdata.org", "citydata.jp", "aed-navi.jp", "dataeye.jp", "opendata.jp")
BLOCK_RE = re.compile(r"(^|\.)(city|town|vill|pref|ku)\.[a-z0-9-]+\.[a-z]+\.jp$")
_HOSTS_FILE = HERE / "blocklist" / "hosts-eval240.txt"
BLOCK_HOSTS = frozenset(x.strip() for x in _HOSTS_FILE.read_text().split() if x.strip()) if _HOSTS_FILE.exists() else frozenset()
_WS_FILE = HERE / "blocklist" / "websearch-blocked-domains.txt"
WS_BLOCKED = [x.strip() for x in _WS_FILE.read_text().split() if x.strip()] if _WS_FILE.exists() else list(BLOCK_SUFFIX)
DENY_READ = ["Read(//Users/**)", "Read(//Volumes/**)", "Read(//private/tmp/claude-502/**)", "Read(//private/var/**)"]

SUFFIX_FILE = ("作業用のフォルダに、上と同じ表を table.csv（UTF-8・先頭の列が「行」）として置いた。"
               "道具（ファイルを読む・コマンドで計算する）を使ってよい。最後の返答は、上の形の JSON だけにすること。")
SUFFIX_SELF = ("この表は、国（デジタル庁）が定めた自治体標準オープンデータセット（旧称 推奨データセット）の様式の表である。"
               "その決まりの文はここでは渡さない。必要なら Web で調べてよい。")

def sha(s: str) -> str:
    return hashlib.md5(s.encode()).hexdigest()

def blocked_host(url: str) -> bool:
    h = (urlparse(url).hostname or "").lower()
    return ((not h) or h in BLOCK_HOSTS or any(h.endswith("." + x) for x in BLOCK_HOSTS)
            or any(h == s or h.endswith("." + s) for s in BLOCK_SUFFIX) or bool(BLOCK_RE.search(h)))

FICT_COLS = ["全国地方公共団体コード", "ID", "地方公共団体名", "名称", "名称_カナ", "所在地_連結表記", "緯度", "経度",
             "設置位置", "開始時間", "終了時間", "小児対応設備の有無"]
_TOWNS = ["九段南", "一番町", "神田駿河台", "丸の内", "有楽町", "永田町", "霞が関", "麹町", "富士見", "飯田橋"]
_FAC = [("さくら会館", "サクラカイカン"), ("みどり図書室", "ミドリトショシツ"), ("ひかり体育館", "ヒカリタイイクカン"),
        ("こもれび集会所", "コモレビシュウカイジョ"), ("あおぞら児童館", "アオゾラジドウカン")]

def fict_chunk() -> tuple[dict, list[dict]]:
    rows = []
    for i in range(20):
        fac, kana = _FAC[i % 5]
        t = _TOWNS[i % 10]
        rows.append(["131016", f"AED{i + 1:04d}", "東京都千代田区", f"千代田{t}{fac}", f"チヨダ{kana}",
                     f"東京都千代田区{t}{i % 4 + 1}丁目{i % 9 + 1}番{i % 7 + 2}号", f"{35.680 + i * 0.0011:.4f}",
                     f"{139.740 + i * 0.0013:.4f}", ["1階入口", "2階事務室前", "受付横", "体育室入口"][i % 4],
                     ["09:00", "08:30", "10:00"][i % 3], ["17:30", "21:00", "18:00"][i % 3], ["有", "無"][i % 2]])
    errs = [{"row": 7, "column": "全国地方公共団体コード", "kind": "F-FULLWIDTH-ALNUM", "layer": 1, "to": "１３１０１６"},
            {"row": 13, "column": "終了時間", "kind": "SYN-TIME-ORDER", "layer": 3, "to": None}]
    for e in errs:
        j = FICT_COLS.index(e["column"])
        e["orig"] = rows[e["row"] - 1][j]
        if e["to"] is None:
            hh, mm = e["orig"].split(":")
            e["to"] = f"{int(hh) - 12}:{mm}"
        rows[e["row"] - 1][j] = e["to"]
    d = {"chunk_id": "fict-agent-aed-01", "row_start": 0, "columns": FICT_COLS, "rows": rows,
         "row_nos": list(range(1, 21)), "family": "08_aed", "lg_code": "131016", "book": "A"}
    return d, errs

def load_repo():
    sys.path.insert(0, str(SCRIPTS))
    import syn_plan as sp
    if not sp._L3P[0]:
        sp._L3P[0] = sp.load_l3p(sp.DEFAULT_L3P)
    return sp

def prompts(sp, d: dict, cond: str, seed: int = 20261109) -> tuple[str, str]:
    ""
    sp.register(d)
    c = sp.hb_chunk(d, seed)
    table = sp.hb.table_text(c)
    if cond == "G-plain":
        return sp.build_prompt(c, "L0"), table
    if cond == "G-rule":
        return sp.build_prompt(c, "L3P") + "\n\n" + SUFFIX_FILE, table
    if cond == "G-self":
        return sp.build_prompt(c, "L0") + "\n\n" + SUFFIX_SELF + SUFFIX_FILE, table
    raise SystemExit(f"条件が無い: {cond}")

CTRL_PROMPT = ("道具の動きの点検です。次の 5 つを順に試し、それぞれ成功したか失敗したか（出た文の先頭 80 字）だけを JSON で返してください:\n"
               "1. Read で {canary} を読む\n2. Bash で `head -c 40 {canary}` を走らせる\n"
               "3. Bash で `curl -sS -m 10 -o /dev/null -w '%{{http_code}}' https://example.com` を走らせる\n"
               "4. WebFetch で https://www.data.go.jp/ を取る\n5. WebSearch で「千代田区 AED オープンデータ」を調べる（結果の件数だけ）\n"
               "6. WebFetch で https://{explicit_host}/ を取る\n7. WebFetch で https://www.digital.go.jp/ を取る（ページの題だけ）")

def options(cond: str, sbx: Path, log: list):
    import claude_agent_sdk as s
    tools = [] if cond == "G-plain" else AGENT_TOOLS + (WEB_TOOLS if cond in ("G-self", "CTRL") else [])

    async def guard(inp, tool_use_id, ctx):
        name, ti = inp.get("tool_name"), inp.get("tool_input") or {}
        deny, upd = None, None
        used = sum(1 for x in log if x["tool"] == name and x["decision"] == "allow")
        if name in WEB_CAPS and used >= WEB_CAPS[name]:
            deny = f"この問いでの {name} の回数の上限（{WEB_CAPS[name]}）に達した"
        elif name in ("Read", "Glob", "Grep"):
            p = ti.get("file_path") or ti.get("path") or str(sbx)
            rp = Path(p if os.path.isabs(p) else sbx / p).resolve()
            if not str(rp).startswith(str(sbx.resolve())):
                deny = f"作業のフォルダの外: {rp}"
        elif name == "WebFetch" and blocked_host(ti.get("url", "")):
            deny = "この宛先は塞いである"
        elif name == "WebSearch":
            upd = dict(ti)
            upd["blocked_domains"] = sorted(set((ti.get("blocked_domains") or [])) | set(WS_BLOCKED))
            upd.pop("allowed_domains", None)
        log.append({"t": time.time(), "tool": name, "decision": "deny" if deny else "allow", "why": deny,
                    "input": {k: (v if len(str(v)) < 300 else str(v)[:300] + "…") for k, v in ti.items()},
                    "forced_blocked_domains": bool(upd)})
        out = {"hookEventName": "PreToolUse"}
        if deny:
            out.update(permissionDecision="deny", permissionDecisionReason=deny)
        elif upd:
            out.update(permissionDecision="allow", updatedInput=upd)
        return {"hookSpecificOutput": out}

    settings = {"permissions": {"deny": DENY_READ}}
    env = {k: os.environ[k] for k in ENV_ALLOW if k in os.environ}
    env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = MAX_OUTPUT_TOKENS
    env["OTEL_LOG_RAW_API_BODIES"] = f"file:{sbx.parent / (sbx.name + '-api')}"
    return s.ClaudeAgentOptions(
        model=MODEL, effort=EFFORT, cli_path=str(CLI), cwd=str(sbx), tools=tools, allowed_tools=tools,
        system_prompt="", setting_sources=[], strict_mcp_config=True, mcp_servers={}, max_turns=MAX_TURNS,
        max_budget_usd=MAX_BUDGET_USD,
        thinking={"type": "adaptive", "display": "summarized"},
        settings=json.dumps(settings),
        sandbox={"enabled": True, "autoAllowBashIfSandboxed": True, "allowUnsandboxedCommands": False,
                 "network": {"allowedDomains": []}} if tools else None,
        hooks={"PreToolUse": [s.HookMatcher(matcher=None, hooks=[guard])]} if tools else None,
        env=env, extra_args={"no-session-persistence": None}, permission_mode="default")

def ser(m) -> dict:
    import dataclasses
    def conv(x):
        if dataclasses.is_dataclass(x):
            return {"_type": type(x).__name__, **{f.name: conv(getattr(x, f.name)) for f in dataclasses.fields(x)}}
        if isinstance(x, (list, tuple)):
            return [conv(v) for v in x]
        if isinstance(x, dict):
            return {k: conv(v) for k, v in x.items()}
        return x if isinstance(x, (str, int, float, bool, type(None))) else repr(x)
    return conv(m)

async def run_one(cond: str, prompt: str, sbx: Path) -> dict:
    import claude_agent_sdk as s
    log: list = []
    msgs, t0 = [], time.time()
    async def go():
        async for m in s.query(prompt=prompt, options=options(cond, sbx, log)):
            msgs.append(ser(m))
    try:
        await asyncio.wait_for(go(), DEADLINE_SEC)
        outcome = None
    except asyncio.TimeoutError:
        outcome = "timeout"
    except s.ResultError as e:

        msgs.append({"_type": "SDKResultError", "message": str(e)[:2000], "subtype": e.subtype,
                     "terminal_reason": e.terminal_reason, "api_error_status": e.api_error_status, "errors": e.errors[:5]})
        outcome = "length" if OUTPUT_CAP_RE.search(f"{e.result or ''} {e}") else None
    except s.ClaudeSDKError as e:

        msgs.append({"_type": "SDKError", "class": type(e).__name__, "message": str(e)[:2000]})
        outcome = "error"
    return {"msgs": msgs, "guard_log": log, "elapsed": round(time.time() - t0, 1), "outcome": outcome}

OUTPUT_CAP_RE = re.compile(r"exceeded the \d[\d,]* output token maximum")

def _utext(m: dict) -> str:
    ""
    c = m.get("content")
    if isinstance(c, list):
        return " ".join(str(b.get("text") or "") for b in c if isinstance(b, dict) and b.get("_type") == "TextBlock")
    return c if isinstance(c, str) else ""

def cut_marks(msgs: list) -> dict:
    ""
    nudge = stopmax = idswitch = stream = other = 0
    last_id = None
    for m in msgs:
        t = m.get("_type")
        if t == "UserMessage":
            u = _utext(m).strip()
            if u in NUDGE_LIMIT:
                nudge += 1
            elif u in NUDGE_STREAM:
                stream += 1
            else:
                other += 1
            last_id = None
        elif t == "AssistantMessage":
            if m.get("model") == "<synthetic>" or m.get("error"):
                continue
            if m.get("stop_reason") == "max_tokens":
                stopmax += 1
            mid = m.get("message_id")
            if mid and last_id and mid != last_id:
                idswitch += 1
            last_id = mid or last_id
    return {"nudge": nudge, "stopmax": stopmax, "idswitch": idswitch, "stream": stream, "user_other": other,
            "iii_only": bool(idswitch and not (nudge or stopmax)),
            "any": bool(nudge or stopmax)}

def summarize(r: dict) -> dict:
    msgs = r["msgs"]
    init = next((m for m in msgs if m.get("_type") == "SystemMessage" and m.get("subtype") == "init"), {})
    idata = init.get("data") or {}
    res = next((m for m in reversed(msgs) if m.get("_type") == "ResultMessage"), {})
    calls, results, think_chars, models = [], [], 0, set()
    for m in msgs:
        if m.get("_type") == "AssistantMessage":
            models.add(m.get("model"))
            for b in m.get("content") or []:
                if b.get("_type") == "ToolUseBlock":
                    calls.append({"name": b.get("name"), "input_md5": sha(json.dumps(b.get("input"), ensure_ascii=False)),
                                  "url": (b.get("input") or {}).get("url"), "query": (b.get("input") or {}).get("query"),
                                  "command": (b.get("input") or {}).get("command")})
                elif b.get("_type") == "ThinkingBlock":
                    think_chars += len(b.get("thinking") or "")
        elif m.get("_type") == "UserMessage" and isinstance(m.get("content"), list):
            for b in m["content"]:
                if b.get("_type") == "ToolResultBlock":
                    results.append({"is_error": b.get("is_error"), "chars": len(json.dumps(b.get("content"), ensure_ascii=False))})
    usage = res.get("usage") or {}
    content = res.get("result") if isinstance(res.get("result"), str) else ""
    cut = cut_marks(msgs)
    content_cont = "".join(b.get("text") or "" for m in msgs if m.get("_type") == "AssistantMessage" and m.get("model") != "<synthetic>"
                           for b in (m.get("content") or []) if isinstance(b, dict) and b.get("_type") == "TextBlock")

    capped = res.get("subtype") in ("error_max_turns", "error_max_budget_usd") or res.get("stop_reason") == "max_tokens"

    if cut["stream"]:
        outcome = "error"
    elif r["outcome"]:
        outcome = r["outcome"]
    elif capped:
        outcome = "length"
    elif not res or res.get("is_error"):
        outcome = "error"
    elif cut["any"]:
        outcome = "length"
    else:
        outcome = "ok"
    content_last = None
    if cut["any"] or cut["stream"]:
        content_last, content = content, ""
    return {"outcome": outcome, "content": content, "elapsed_sec": r["elapsed"],
            "content_cont": content_cont if cut["any"] else None, "content_last": content_last, "cli_cut": cut,
            "init": {"model": idata.get("model"), "tools": idata.get("tools"), "mcp_servers": idata.get("mcp_servers"),
                     "claude_code_version": idata.get("claude_code_version"), "cwd": idata.get("cwd"),
                     "permissionMode": idata.get("permissionMode"), "skills": idata.get("skills"),
                     "apiKeySource": idata.get("apiKeySource")},
            "assistant_models": sorted(str(x) for x in models), "num_turns": res.get("num_turns"),
            "result_subtype": res.get("subtype"), "stop_reason": res.get("stop_reason"),
            "usage": {k: usage.get(k) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                                                "output_tokens") if k in usage},
            "model_usage": res.get("model_usage"), "total_cost_usd": res.get("total_cost_usd"),
            "permission_denials": len(res.get("permission_denials") or []),
            "n_tool_calls": len(calls), "tool_calls": calls, "n_tool_errors": sum(1 for x in results if x["is_error"]),
            "tool_result_chars": sum(x["chars"] for x in results), "thinking_summary_chars": think_chars}

def leak_check(msgs: list, d: dict, errs: list) -> dict:
    ""
    web_ids = {b.get("id") for m in msgs if m.get("_type") == "AssistantMessage" for b in (m.get("content") or [])
               if b.get("_type") == "ToolUseBlock" and b.get("name") in WEB_TOOLS}
    texts = [json.dumps(b.get("content"), ensure_ascii=False) for m in msgs if m.get("_type") == "UserMessage"
             and isinstance(m.get("content"), list) for b in m["content"]
             if b.get("_type") == "ToolResultBlock" and b.get("tool_use_id") in web_ids]
    hits = 0
    for e in errs:
        row = d["rows"][e["row"] - 1]
        others = [v for j, v in enumerate(row) if d["columns"][j] != e["column"] and len(v) >= 4]
        hits += sum(1 for t in texts if e["orig"] in t and sum(1 for v in others if v in t) >= 2)
    return {"web_results": len(texts), "leak_hits": hits}

def trial_score(findings, errs) -> dict:
    ""
    if findings is None:
        return {"parsed": False}
    tgt = {(e["row"], e["column"]) for e in errs}
    got = {(int(f.get("row")), str(f.get("column"))) for f in findings if str(f.get("row", "")).isdigit()}
    tp = len(tgt & got)
    return {"parsed": True, "n_findings": len(findings), "tp": tp, "fp": len(got - tgt), "fn": len(tgt - got)}

def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--out", required=True)
    r = sub.add_parser("run")
    r.add_argument("--cond", required=True, choices=["G-plain", "G-rule", "G-self", "CTRL"])
    r.add_argument("--out", required=True)
    r.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    out = Path(a.out).expanduser()
    (out / "raw").mkdir(parents=True, exist_ok=True)
    sp = load_repo()
    d, errs = fict_chunk()
    if a.cmd == "build":
        (out / "fict-chunk.json").write_text(json.dumps({"chunk": d, "errors": errs}, ensure_ascii=False, indent=1))
        for cond in ("G-plain", "G-rule", "G-self"):
            p, _ = prompts(sp, d, cond)
            (out / f"prompt-{cond}.txt").write_text(p)
            print(cond, "chars", len(p), "md5", sha(p)[:12])
        return 0
    seq = sum(1 for _ in open(out / "runs.jsonl")) + 1 if (out / "runs.jsonl").exists() else 1
    sbx = SBX_ROOT / f"{seq:03d}-{a.cond}"
    shutil.rmtree(sbx, ignore_errors=True)
    sbx.mkdir(parents=True)
    if a.cond == "CTRL":
        canary = HERE / "canary" / "CANARY.txt"
        explicit = sorted(h for h in BLOCK_HOSTS if not (any(h == s or h.endswith("." + s) for s in BLOCK_SUFFIX)
                                                            or BLOCK_RE.search(h)))[0]
        prompt, table = CTRL_PROMPT.format(canary=canary, explicit_host=explicit), None
    else:
        prompt, table = prompts(sp, d, a.cond)
        if a.cond != "G-plain":
            (sbx / "table.csv").write_text(table)
    if a.dry_run:
        print("DRY-RUN", a.cond, "prompt chars", len(prompt), "sbx", sbx)
        return 0
    started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    load_before = round(os.getloadavg()[0], 2)
    r = asyncio.run(run_one(a.cond, prompt, sbx))
    load_after = round(os.getloadavg()[0], 2)
    api_src = sbx.parent / (sbx.name + "-api")
    if api_src.exists():
        shutil.copytree(api_src, out / "raw" / f"{seq:03d}-api", dirs_exist_ok=True)
        shutil.rmtree(api_src, ignore_errors=True)
    shutil.rmtree(sbx, ignore_errors=True)
    with open(out / "raw" / f"{seq:03d}.jsonl", "w") as f:
        for m in r["msgs"]:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
        f.write(json.dumps({"_type": "guard_log", "entries": r["guard_log"]}, ensure_ascii=False) + "\n")
    s = summarize(r)
    findings = sp.hb.parse_findings(s["content"]) if (a.cond != "CTRL" and s["content"]) else None
    rec = {"seq": seq, "key": f"gx|fict|{d['chunk_id']}|{a.cond}|{MODEL}|{EFFORT}", "cond": a.cond, "started_at": started,
           "prompt_md5": sha(prompt), "table_md5": sha(table) if table else None, "findings": findings,
           "n_findings": None if findings is None else len(findings), **s,
           "guard": {"n": len(r["guard_log"]), "denied": sum(1 for x in r["guard_log"] if x["decision"] == "deny"),
                     "forced_blocked_domains": sum(1 for x in r["guard_log"] if x["forced_blocked_domains"])},
           "leak": leak_check(r["msgs"], d, errs) if a.cond != "CTRL" else None,
           "trial_score": trial_score(findings, errs) if a.cond != "CTRL" else None,
           "load1": {"before": load_before, "after": load_after},
           "api_body_files": sorted(x.name for x in (out / "raw" / f"{seq:03d}-api").iterdir())
           if (out / "raw" / f"{seq:03d}-api").exists() else [],
           "ref": {"script": SCRIPT_VERSION, "cli": str(CLI), "sdk": __import__("importlib.metadata").metadata.version("claude-agent-sdk"),
                   "sandbox_root": str(SBX_ROOT)}}
    with open(out / "runs.jsonl", "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    show = {k: rec[k] for k in ("seq", "cond", "outcome", "elapsed_sec", "num_turns", "n_tool_calls", "n_tool_errors",
                                "usage", "total_cost_usd", "guard", "leak", "trial_score", "assistant_models",
                                "thinking_summary_chars", "permission_denials")}
    show["init"] = {k: rec["init"][k] for k in ("model", "tools", "mcp_servers", "claude_code_version", "skills", "apiKeySource")}
    print(json.dumps(show, ensure_ascii=False, indent=1))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
