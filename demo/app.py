#!/usr/bin/env python3
"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import argparse
import csv as csvmod
import glob
import io as iomod
import hashlib
import json
import os
import re
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import arms as A
import guard as G
import sonnet as SN
import v3 as V3
import chat as CH
import h4 as H4
import fin_rec as FR

CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
CANDS = {m: t for m, t in CFG["candidates"]}
LABELS = CFG.get("labels", {})
FAKE_DEFAULT = "http://127.0.0.1:18434"
ARGS = argparse.Namespace(ollama=FAKE_DEFAULT, allow_real_llm=False, allow_sonnet=False, claude_bin=None, timeout=900,
                          no_llm=False, no_stream=False, idle_timeout=120, warm=False, fake_agent=None, ollama_q=None)
SON = dict(CFG["sonnet"])
LLM_LOCK = threading.Lock()
RUNS: dict[str, dict] = {}
RUNS_DIR = Path(os.environ.get("DEMO_RUNS_DIR") or (HERE / "runs"))

def log(msg: str) -> None:
    sys.stderr.write(f"{time.strftime('%H:%M:%S')} {msg}\n")

RECORD_VERSION = "2.2-p1"

def md5_text(x) -> str:
    ""
    s = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, sort_keys=True)
    return hashlib.md5(s.encode("utf-8")).hexdigest()

def code_versions() -> dict:
    ""
    files = {"app.py": __file__, "arms.py": A.__file__, "guard.py": G.__file__, "sonnet.py": SN.__file__}
    for alias in ("sp", "rf", "za", "cb", "tc", "scell", "cell_plan", "h0", "checks", "sc"):
        f = getattr(getattr(A, alias, None), "__file__", None)
        if f:
            files[Path(f).name] = f
    for alias in ("hb", "client"):
        f = getattr(getattr(getattr(A, "sp", None), alias, None), "__file__", None)
        if f:
            files[Path(f).name] = f
    rp = (getattr(A, "_REFS", {}) or {}).get("rp")
    if getattr(rp, "__file__", None):
        files[Path(rp.__file__).name] = rp.__file__
    l3p = getattr(getattr(A, "sp", None), "DEFAULT_L3P", None)
    if l3p:
        files["L3P:" + Path(str(l3p)).name] = str(l3p)
    out = {}
    for k, f in sorted(files.items()):
        try:
            out[k] = hashlib.md5(Path(f).read_bytes()).hexdigest()
        except OSError:
            out[k] = None
    return out

def io_output(content, done_reason, **kw) -> dict:
    return {"raw": content, "raw_md5": md5_text(content), "done_reason": done_reason, **kw}

PHASE_JA = {"queued": "待ち", "guard": "送る前の照らし", "load": "モデルを読み込み中", "think": "考えている",
            "write": "答えを書いている", "read": "読み取り", "refs": "参照データを読み込み中", "check": "検査",
            "ask_cells": "1 セルの問い", "combo": "組み合わせ", "replay_read": "記録の答えを読み直し",
            "wait_sonnet": "Sonnet の答えを待っている", "done": "済", "stopped": "止めた",
            "chat": "Sonnet と会話している", "chat_tool": "Sonnet が道具を使っている",
            "prep": "型の検査（R v4）", "mem_wait": "順番待ち", "post": "後の段（R と門で整える）"}
MODES = ("live", "background", "replay")

def set_prog(a: dict, phase: str | None = None, **kw) -> None:
    ""
    now = time.time()
    old = a.get("progress") or {}
    pr = {"phase": "queued", "t_start": now, "t_first": None, "think_tokens": 0, "out_tokens": 0, "tok_s": None,
          "step": None, "limit": A.num_predict(), **old, **kw, "updated": now}
    if phase:
        pr["phase"] = phase
    pr["phase_ja"] = PHASE_JA.get(pr["phase"], pr["phase"]) + (f"（{pr['step']}）" if pr.get("step") else "")
    a["progress"] = pr
    tl = a.get("timeline")
    if tl is None:
        tl = []
        a["timeline"] = tl
    el = round(now - pr["t_start"], 1)
    if len(tl) < 3600 and (not tl or el - tl[-1][0] >= 1 or tl[-1][1] != pr["phase"]):
        tl.append([el, pr["phase"], pr["think_tokens"], pr["out_tokens"]])

def is_test_backend() -> bool:
    ""
    from urllib.parse import urlsplit
    def fake(url: str) -> bool:
        try:
            u = urlsplit(url)
            port = u.port
        except ValueError:
            return False
        return u.hostname in ("127.0.0.1", "localhost") and port is not None and port not in (11434, 11435)
    return fake(ARGS.ollama) and (not ARGS.ollama_q or fake(ARGS.ollama_q))

def sonnet_fake() -> bool:
    return bool(ARGS.claude_bin)

def _get(path: str, timeout: float = 5) -> dict:
    with urllib.request.urlopen(ARGS.ollama + path, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

def local_state() -> tuple[bool, str, set]:
    ""
    if ARGS.no_llm:
        return False, "この画面ではローカルの LLM を閉じています", set()
    running, why = G.experiment_running(CFG.get("experiment"))
    if running:
        return False, "実験中のため停止（" + "・".join(why[:2]) + (" ほか" if len(why) > 2 else "") + "）", set()
    if not is_test_backend() and not ARGS.allow_real_llm:
        return False, "本物のモデルへは --allow-real-llm で起こした時だけ送ります（停止）", set()
    try:
        ps, tags = _get("/api/ps"), _get("/api/tags")
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, f"モデルの実行系に繋がりません（{type(e).__name__}）", set()
    if not isinstance(ps, dict) or not isinstance(ps.get("models"), list) or not isinstance(tags, dict):
        return False, "モデルの実行系の状態が読めません", set()
    have = {m.get("name") for m in (tags.get("models") or []) if isinstance(m, dict)}
    if ps["models"]:
        return False, "ほかのモデルが載っています（実験の可能性。降りるまで待つ）", have
    return True, "", have

def sonnet_state() -> tuple[bool, str]:
    if not ARGS.allow_sonnet and not sonnet_fake():
        return False, "Sonnet は --allow-sonnet で起こした時だけ呼びます（停止）"
    if SN.used_today() >= int(SON.get("daily_cap", 3)):
        return False, f"今日の Sonnet の上限（{SON.get('daily_cap', 3)} 本）に達しました"
    if not SN.resolve_bin(SON["bin"]):
        return False, "Sonnet の実行の口が見つかりません"
    return True, ""

ROLE_TOP = ("top1-L3P", "top2-L3P", "top3-L3P")
ROLE_ALL = ("top1-L3P", "top1-L0", "top2-L3P", "top2-L0", "top3-L3P", "top3-L0", "e4b-base-L3P", "e4b-lora-L3P")
ROLE_NAME = {"top1": "1 位", "top2": "2 位", "top3": "3 位", "e4b-base": "E4B の対・素", "e4b-lora": "E4B の対・LoRA"}
COMBO_ARMS = ("R→L", "L→R", "R∪L", "R∩L")
OLD_VIA = "Claude Code の headless（Agent SDK と同じ実行系）"

def role_name(role: str | None) -> str:
    return ROLE_NAME.get((role or "").rsplit("-", 1)[0], "") if role else ""

def _demo_think(model: str, think: str) -> str | None:
    ""
    if think == "off":
        return "off"
    on = CANDS.get(model)
    if think == "on" or (isinstance(on, str) and think == on):
        return "on"
    return None

def roles_view() -> dict:
    ""
    rc = CFG.get("roles") or {}
    if rc.get("path"):
        f = Path(os.path.expanduser(rc["path"]))
        f = f if f.is_absolute() else HERE / f
        files = [f] if f.is_file() else []
    else:
        g = os.path.expanduser(rc["glob"]) if rc.get("glob") else ""
        g = g if (not g or os.path.isabs(g)) else str(HERE / g)
        files = sorted(glob.glob(g)) if g else []
    if not files:
        return {"state": "none", "note": "役の表（roles.json）はまだ無い＝候補の一覧のまま"}
    if len(files) > 1:
        return {"state": "ambiguous", "note": f"役の表が {len(files)} つ在る＝使わない（config.json の roles.path で 1 つを指す）"}
    f = Path(files[0])
    try:
        raw = f.read_bytes()
        md5 = hashlib.md5(raw).hexdigest()
        want = str(rc.get("md5") or "").lower()
        if want and not md5.startswith(want):
            return {"state": "bad", "note": f"役の表の md5 {md5[:12]} が設定の {want[:12]} と違う＝使わない"}
        roles = json.loads(raw.decode("utf-8"))
        if not isinstance(roles, dict) or not all(isinstance(v, (str, type(None))) for v in roles.values()):
            raise ValueError("形")
    except (OSError, ValueError, UnicodeDecodeError) as e:
        return {"state": "bad", "note": f"役の表が読めない（{type(e).__name__}）＝使わない"}
    entries, skipped = {}, []
    for r in ROLE_ALL:
        v = roles.get(r)
        if v is None:
            continue
        parts = v.split("|")
        if len(parts) != 5:
            skipped.append(r)
            continue
        m, arm, prompt, think, lora = parts
        t = _demo_think(m, think)
        if arm != "L" or lora != "-" or m not in CANDS or prompt not in A.PROMPTS or t is None:
            skipped.append(r)
            continue
        entries[r] = {"model": m, "prompt": prompt, "think": t, "role": r}
    selected = [entries[r] for r in ROLE_TOP if r in entries]
    allv, seen = [], set()
    for r in ROLE_ALL:
        if r in entries and (k := (entries[r]["model"], entries[r]["prompt"], entries[r]["think"])) not in seen:
            seen.add(k)
            allv.append(entries[r])
    combo = None
    cb = roles.get("combo-best")
    if isinstance(cb, str) and len(cb.split("|")) == 5:
        m, arm, prompt, think, _ = cb.split("|")
        if arm in COMBO_ARMS:
            base = next((e for e in selected if (e["model"], e["prompt"]) == (m, prompt)), None)
            combo = {"arm": arm, "model": m, "prompt": prompt, "think": _demo_think(m, think), "label": LABELS.get(m, m),
                     "base_role": base["role"] if base else None}
        else:
            skipped.append("combo-best")
    if not selected:
        return {"state": "bad", "note": "役の表に選ばれた L の役（top1〜3-L3P）が読めない＝使わない", "skipped": skipped}
    return {"state": "ok", "file": f"{f.parent.name}/{f.name}", "md5": md5[:12], "selected": selected, "all": allv,
            "combo": combo, "sonnet": isinstance(roles.get("sonnet-L3P"), str), "skipped": skipped,
            "note": f"役の表 {f.parent.name}/{f.name}（md5 頭 {md5[:12]}）"}

def status() -> dict:
    running, why = G.experiment_running(CFG.get("experiment"))
    ok, lwhy, have = local_state()
    sok, swhy = sonnet_state()
    return {"experiment": {"running": running, "why": why}, "local": {"ok": ok, "why": lwhy, "installed": sorted(have)},
            "sonnet": {"ok": sok, "why": swhy, "used_today": SN.used_today(), "cap": SON.get("daily_cap", 3)},
            "test_backend": is_test_backend(), "sonnet_fake": sonnet_fake(), "h4": h4_status()}

def ollama_chat(payload: dict) -> tuple[dict | None, str]:
    ""
    rq = urllib.request.Request(ARGS.ollama + "/api/chat", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(rq, timeout=ARGS.timeout) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        return None, f"モデルの実行系が失敗を返しました（HTTP {e.code}）"
    except (urllib.error.URLError, OSError) as e:
        name = type(getattr(e, "reason", None)).__name__ if isinstance(e, urllib.error.URLError) else type(e).__name__
        return None, f"モデルの答えが返りませんでした（{name}）"
    try:
        out = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, f"{A.SHAPE_MSG}（本文が JSON でない）"
    if not isinstance(out, dict):
        return None, f"{A.SHAPE_MSG}（本文が JSON の object でない）"
    return out, ""

def ollama_chat_stream(payload: dict, prog=None, should_stop=None, base: str | None = None,
                       timeout: int | None = None) -> tuple[dict | None, str]:
    ""
    p = {**payload, "stream": True}
    tmo = int(timeout or ARGS.timeout)
    rq = urllib.request.Request((base or ARGS.ollama) + "/api/chat", data=json.dumps(p, ensure_ascii=False).encode("utf-8"),
                                headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    deadline = t0 + tmo
    parts: list[str] = []
    n_think = n_out = 0
    t_first = None
    recent: list[float] = []
    last_push = 0.0
    final = None
    fake = False

    def push(phase, force=False):
        nonlocal last_push
        now = time.time()
        if prog and (force or now - last_push >= 0.25):
            last_push = now
            while recent and now - recent[0] > 3:
                recent.pop(0)
            prog(phase, t_first=t_first, think_tokens=n_think, out_tokens=n_out,
                 tok_s=round(len(recent) / 3, 1) if t_first else None)

    push("load", True)
    try:
        with urllib.request.urlopen(rq, timeout=ARGS.idle_timeout) as r:
            while True:
                if should_stop and should_stop():
                    return None, "止めました（流れを切った）"
                if time.time() > deadline:
                    return None, f"モデルの答えが {tmo} 秒で終わりませんでした"
                line = r.readline()
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    ch = json.loads(line.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    return None, f"{A.SHAPE_MSG}（流れの 1 行が JSON でない）"
                if not isinstance(ch, dict):
                    return None, f"{A.SHAPE_MSG}（流れの 1 行が JSON の object でない）"
                if ch.get("error"):
                    return None, "モデルの実行系が失敗を返しました（流れの中）"
                fake = fake or bool(ch.get("fake"))
                msg = ch.get("message") if isinstance(ch.get("message"), dict) else {}
                th, ct = msg.get("thinking"), msg.get("content")
                now = time.time()
                if (th or ct) and t_first is None:
                    t_first = now
                if th:
                    n_think += 1
                    recent.append(now)
                if isinstance(ct, str) and ct:
                    n_out += 1
                    recent.append(now)
                    parts.append(ct)
                if ch.get("done"):
                    final = ch
                    break
                push("write" if n_out else ("think" if n_think else "load"))
    except urllib.error.HTTPError as e:
        return None, f"モデルの実行系が失敗を返しました（HTTP {e.code}）"
    except TimeoutError:
        return None, f"モデルから {ARGS.idle_timeout} 秒 何も届きませんでした（止まった）"
    except (urllib.error.URLError, OSError) as e:
        name = type(getattr(e, "reason", None)).__name__ if isinstance(e, urllib.error.URLError) else type(e).__name__
        if name in ("timeout", "TimeoutError"):
            return None, f"モデルから {ARGS.idle_timeout} 秒 何も届きませんでした（止まった）"
        return None, f"モデルの答えが返りませんでした（{name}）"
    if final is None:
        return None, "モデルの流れが終わりの行の前に切れました"
    push("read", True)
    out = {k: final.get(k) for k in ("eval_count", "prompt_eval_count", "load_duration", "eval_duration", "total_duration")}
    out.update({"done_reason": final.get("done_reason"), "message": {"content": "".join(parts)}, "fake": fake})
    return out, ""

def ask_local(model: str, text: str, schema: dict, think, prog=None, should_stop=None) -> tuple[dict | None, str, str | None]:
    ""
    ok, why, have = local_state()
    if not ok:
        return None, why, "stopped"
    if model not in have:
        return None, "このモデルはこの機器に入っていません", "stopped"
    if not LLM_LOCK.acquire(blocking=False):
        return None, "ほかの問いの答えを待っています（同時に 1 本）", "stopped"
    try:
        ok, why, _ = local_state()
        if not ok:
            return None, why, "stopped"
        if ARGS.no_stream:
            if prog:
                prog("load")
            out, err = ollama_chat(A.ollama_payload(model, text, schema, think))
        else:
            out, err = ollama_chat_stream(A.ollama_payload(model, text, schema, think), prog, should_stop)
    finally:
        LLM_LOCK.release()
    if out is None:
        return None, err, ("stopped" if err.startswith("止めました") else None)
    msg = out.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    stats = {k: out.get(k) for k in ("eval_count", "prompt_eval_count", "load_duration", "eval_duration", "total_duration")
             if isinstance(out.get(k), (int, float))}
    return {"content": content, "fake": bool(out.get("fake")), "stats": stats}, "", out.get("done_reason")

def new_arm(st: dict, key: str, label: str, kind: str, **kw) -> dict:
    a = {"key": key, "label": label, "kind": kind, "status": "waiting", "why": "", "sec": None, "cells": [],
         "dropped": 0, "think": kw.pop("think", "—"), "source": "live", **kw}
    set_prog(a, "queued")
    st["arms"].append(a)
    return a

def _set_llm_result(a: dict, ans: dict) -> None:
    a["status"] = ans["status"]
    a["why"] = ans.get("why", "")
    a["cells"] = ans.get("cells", [])
    a["dropped"] = ans.get("dropped", 0)

def run_combos(st: dict, d: dict, r: dict, l_arm: dict, l_rec: dict | None, combos: dict, asker, ref: bool,
               parallel: int = 1) -> None:
    ""
    tag = "（参考）" if ref else ""
    name = l_arm["label"]
    want = [c for c in ("R∪L", "R∩L", "L→R", "R→L") if combos.get(c)]
    made = {c: new_arm(st, f"{c}|{l_arm['key']}", f"{c.replace('L', '〔' + name + '〕')}{tag}", "combo", base=l_arm["key"])
            for c in want}
    if not made:
        return
    if r is None or r["arm"]["status"] != "ok":
        for a in made.values():
            a.update(status="no_result", why="R が結果なし")
        return
    if l_arm["status"] != "ok" or l_rec is None:
        for a in made.values():
            a.update(status="no_result", why=f"元の {name} が結果なし（{l_arm['why'] or l_arm['status']}）")
        return
    for c, a in made.items():
        a["status"] = "running"
        t0 = time.time()
        set_prog(a, "combo", t_start=t0)
        try:
            if c in ("R∪L", "R∩L"):
                a["cells"] = A.combo_union_inter(d, r["rec"], r["arm"], l_rec, l_arm, name)[c]
                a["status"] = "ok"
            elif c == "L→R":
                a["cells"], n = A.combo_lr(d, l_rec, l_arm, name)
                a["status"], a["note"] = "ok", f"捨てた直す値 {n.get('dropped_value', 0)}"
            elif c == "R→L":
                if asker is None:
                    a.update(status="stopped", why="この L では 1 セルの問いを止めています（設定）")
                    continue
                items, over = A.rl_items(d, r["outs"], int(CFG.get("rl", {}).get("max_cells", 5)))
                recs, stop_why = [], ""
                io_items: list[dict] = []
                a["io"] = {"step": "R→L の 1 セルの問い（ローカルの LLM）", "max_cells": int(CFG.get("rl", {}).get("max_cells", 5)),
                           "over": over, "items": io_items}
                def ask_one(k, it, _a=a, _n=len(items)):
                    q, sch = A.rl_question(it)
                    stp = f"{k}／{_n}"
                    set_prog(_a, "ask_cells", step=stp)
                    got, err, dr = asker(q, sch, lambda ph=None, _s=stp, **kw: set_prog(_a, ph, step=_s, **kw))
                    return it, q, sch, got, err, dr

                if parallel > 1 and len(items) > 1:
                    from concurrent.futures import ThreadPoolExecutor
                    with ThreadPoolExecutor(max_workers=min(parallel, len(items))) as ex:
                        answers = list(ex.map(lambda kv: ask_one(*kv), enumerate(items, 1)))
                else:
                    answers = [ask_one(k, it) for k, it in enumerate(items, 1)]
                for it, q, sch, got, err, dr in answers:
                    io_items.append({"cell": {"chunk_id": it["chunk_id"], "row": it["row"], "column": it["column"]},
                                     "input": {"text_md5": md5_text(q), "schema_md5": md5_text(sch)},
                                     "output": None if got is None else io_output(got["content"], dr, stats=got.get("stats", {})),
                                     "error": err or None})
                    if got is None:
                        stop_why = err
                        recs.append({"syn": {"chunk_id": it["chunk_id"], "row": it["row"], "column": it["column"]},
                                     "outcome": "error"})
                        continue
                    recs.append(A.rl_read(it, got["content"], dr))
                a["cells"], n = A.combo_rl(d, r["rec"], r["arm"], recs, name)
                a["l_view"] = [{"row": row, "column": col, "measured": ok, "kind": kind, "fix": v}
                               for (_cid, row, col), (ok, v, kind) in sorted(A.cb.read_cell_answers(recs).items(),
                                                                             key=lambda kv: (kv[0][1], str(kv[0][2])))]
                a["status"] = "ok"
                a["note"] = f"1 セルの問い {len(items)} 本" + (f"・上限で問わなかったセル {over}" if over else "")
                n_len = sum(1 for x in recs if x.get("outcome") == "length")
                n_bad = sum(1 for x in recs if x.get("outcome") in ("unparsed", "error"))
                if n_len or n_bad:
                    a["partial"] = True
                    a["why"] = (f"1 セルの問い {len(items)} 本のうち、途中で切れた {n_len} 本・読めなかった {n_bad} 本"
                                f"（そのセルは R の「決められない」のまま）" + (f"。{stop_why}" if stop_why else ""))
        except (Exception, SystemExit) as e:
            log(f"combo {c} 失敗: {type(e).__name__}\n{traceback.format_exc()}")
            a.update(status="error", why=f"組み合わせの計算で失敗しました（{type(e).__name__}）")
        a["sec"] = round(time.time() - t0, 2)
        set_prog(a, "done", step=None)

H4_KEYS = ("g", "c", "q", "s")
MEM_WAIT_MAX = 600

def h4_base(key: str) -> str:
    ""
    if key != "q":
        return ARGS.ollama
    if ARGS.ollama_q:
        return ARGS.ollama_q
    return ARGS.ollama[:-len(":11434")] + ":11435" if ARGS.ollama.endswith(":11434") else ARGS.ollama

def h4_state(key: str) -> tuple[bool, str]:
    ""
    if key == "s":
        return sonnet_state()
    if ARGS.no_llm:
        return False, "この画面ではローカルの LLM を閉じています"
    running, why = G.experiment_running(CFG.get("experiment"))
    if running:
        return False, "実験中のため停止（" + "・".join(why[:2]) + "）"
    if not is_test_backend() and not ARGS.allow_real_llm:
        return False, "本物のモデルへは --allow-real-llm で起こした時だけ送ります（停止）"
    have = H4.installed(h4_base(key))
    if have is None:
        return False, "モデルの実行系に繋がりません"
    if H4.MODELS[key]["model"] not in have:
        return False, "このモデルはこの機器に入っていません"
    return True, ""

def h4_status() -> dict:
    out = {}
    for k in H4_KEYS:
        ok, why = h4_state(k)
        mm = H4.MODELS[k]
        out[k] = {"ok": ok, "why": why, "sym": mm["sym"], "label": mm["label"], "model": mm["model"],
                  "resident": mm.get("resident")}
    out["_mem_gib"] = None if is_test_backend() else H4.mem_gib()
    return out

H4_PREP: dict = {}
H4_PREP_LOCK = threading.Lock()

def _h4_prep(st: dict, d: dict) -> dict:
    ""
    with H4_PREP_LOCK:
        if st["id"] not in H4_PREP:
            try:
                H4_PREP[st["id"]] = H4.prepare(d, RUNS_DIR / "h4work" / st["id"])
            except (Exception, SystemExit) as e:
                log(traceback.format_exc())
                H4_PREP[st["id"]] = {"error": f"型の検査（R v4）が失敗しました（{type(e).__name__}）"}
        return H4_PREP[st["id"]]

def _h4_wait_turn(st: dict, a: dict, key: str, stop) -> str:
    ""
    t0 = time.time()
    while not LLM_LOCK.acquire(timeout=2):
        if stop():
            return "止めました"
        set_prog(a, "mem_wait", step="ほかのモデルの番")
        if time.time() - t0 > 3 * 3600:
            return "順番が 3 時間 来ませんでした"
    mm = H4.MODELS[key]
    need = mm.get("need_line") or (mm["resident"] + H4.MARGIN_GIB)
    t1 = time.time()
    while True:
        if stop():
            LLM_LOCK.release()
            return "止めました"
        busy = []
        for k2 in ("g", "q"):
            b = h4_base(k2)
            ld = H4.loaded(b)
            if ld is None and not is_test_backend():
                LLM_LOCK.release()
                return "モデルの実行系に繋がりません"
            busy += ld or []
        n = None if is_test_backend() else H4.mem_gib()
        if not busy and (n is None or n >= need):
            a["mem"] = {"free_gib": n, "need_gib": need}
            return ""
        step = "ほかのモデルが載っている" if busy else f"記憶の空き待ち・空き {n:.0f} GiB／要る {need:.0f} GiB"
        set_prog(a, "mem_wait", step=step)
        if time.time() - t1 > MEM_WAIT_MAX:
            LLM_LOCK.release()
            return (f"記憶が足りないので止めました（要る {need:.0f} GiB・空き {n:.0f} GiB・{MEM_WAIT_MAX // 60} 分待った）"
                    if not busy else f"ほかのモデルが {MEM_WAIT_MAX // 60} 分降りなかったので止めました")
        time.sleep(3)

H4_COND_JA = {"h": "表＋ハーネス", "0": "表のみ", "4": "表＋規則"}
NO_ANSWER = json.dumps({"findings": [], "r_answers": []})

def h4_limit_ja(mm: dict) -> str:
    ""
    n = int(mm.get("num_predict") or A.num_predict())
    return f"文脈の長さの上限 {A.NUM_CTX:,}" if n > A.NUM_CTX else f"出力の上限 {n:,}"

def h4_prompt(cond: str) -> str:
    return H4.CONDS.get(cond, H4.PROMPT)

def _h4_send(st: dict, a: dict, key: str, text: str, schema: dict, stop, prog, last: bool) -> tuple:
    ""
    mm = H4.MODELS[key]
    t0 = time.time()
    if key == "s":
        res = SN.call(text, schema, {**SON, "bin": ARGS.claude_bin or SON["bin"], "timeout": 900, "as_experiment": True, "max_output_tokens": A.num_predict()},
                      None if ARGS.no_stream else prog, stop)
        a.update(via=res.get("via"), version=res.get("version"), model_ids=res.get("model_ids"), effort=res.get("effort"))
        inp, extra = {"effort": SON.get("effort"), "json_schema": False, "system_prompt": "空", "max_output_tokens": A.num_predict()}, {k: res.get(k) for k in ("cost_usd", "usage", "model_ids")}
        if not res["ok"]:
            return None, None, {"cap": "stopped", "stopped": "stopped", "length": "length"}.get(res["status"], "error"), res["why"], inp, None, time.time() - t0
        c = res["content"]
        raw, dr = c if isinstance(c, str) else json.dumps(c, ensure_ascii=False), res.get("done_reason")
        return raw, dr, "", "", inp, io_output(raw, dr, **extra), time.time() - t0
    p = H4.payload(key, text, schema)
    if not last:
        p["keep_alive"] = "60s"
    got, err = ollama_chat_stream(p, prog, stop, base=h4_base(key), timeout=int(mm.get("deadline") or ARGS.timeout))
    inp = {"think": True, "options": p.get("options"), "port": "B（Qwen4 の実行系）" if key == "q" else "A"}
    if got is None:
        return None, None, "stopped" if err.startswith("止めました") else "error", err, inp, None, time.time() - t0
    a["fake"] = bool(got.get("fake")) or is_test_backend()
    raw, dr = got["message"]["content"], got.get("done_reason")
    stats = {k: got.get(k) for k in ("eval_count", "prompt_eval_count", "load_duration", "eval_duration", "total_duration")}
    return raw, dr, "", "", inp, io_output(raw, dr, stats=stats, fake=got.get("fake")), time.time() - t0

def run_h4_arm(st: dict, d: dict, key: str, cond: str = "h") -> None:
    ""
    mm, prompt = H4.MODELS[key], h4_prompt(cond)
    a = new_arm(st, f"H4|{mm['model']}" if cond == "h" else f"FIN|{mm['model']}|{prompt}", f"{mm['label']}・{H4_COND_JA[cond]}",
                "sonnet" if key == "s" else "llm", model=mm["model"], prompt=prompt,
                think="ON" if key != "s" else "切れない（effort high）", h4=key if cond == "h" else None,
                fin=key + cond if cond != "h" else None, sym=mm["sym"])
    stop = (lambda _k=a["key"]: bool(st.get("stop")) or _k in (st.get("stop_keys") or ()))
    t_all = time.time()
    a["status"] = "running"
    set_prog(a, "prep", t_start=t_all)
    prep = _h4_prep(st, d)
    if prep.get("error"):
        a.update(status="error", why=prep["error"])
        set_prog(a, "done")
        return
    parts = H4.split_rows(prep)
    n, tm = len(parts), {"r4_sec": prep["sec"], "llm_sec": 0.0, "load_sec": 0.0}
    a["h4_time"], a["parts"] = tm, {"n": n, "done": 0, "rows": H4.PART_ROWS}

    def end(status: str, why: str) -> None:
        a.update(status=status, why=why)
        set_prog(a, "stopped" if status == "stopped" else "done")

    ok, why = h4_state(key)
    if not ok or stop():
        return end("stopped", why or "止めました")
    if key == "s":
        left = int(SON.get("daily_cap", 3)) - SN.used_today()
        if n > left:
            return end("stopped", f"Sonnet を使えるのは今日あと {max(0, left)} 回です。この表には {n} 回要ります")
        set_prog(a, "wait_sonnet")
    else:
        tw = time.time()
        err = _h4_wait_turn(st, a, key, stop)
        tm["wait_sec"] = round(time.time() - tw, 1)
        if err:
            return end("stopped", err)
    raws, ios, cuts = [], [], []
    try:
        ok, why = h4_state(key)
        if not ok:
            return end("stopped", why)
        for i, part in enumerate(parts, 1):
            text, schema = H4.build(part, prompt)
            step = f"{i}／{n} 回目（{part['rd']['row_nos'][0]}〜{part['rd']['row_nos'][-1]} 行）" if n > 1 else ""
            prog = (lambda ph=None, _s=step, **kw: set_prog(a, ph, **{"step": _s or None, **kw}))
            raw, dr, bad, why, inp, out, sec = _h4_send(st, a, key, text, schema, stop, prog, i == n)
            tm["llm_sec"] = round(tm["llm_sec"] + sec, 1)
            tm["load_sec"] = round(tm["load_sec"] + ((((out or {}).get("stats") or {}).get("load_duration") or 0) / 1e9), 1)
            ios.append({"input": {"model": mm["model"], "prompt": prompt, "text_md5": md5_text(text), "schema_md5": md5_text(schema),
                                  "text_chars": len(text), "rows": [part["rd"]["row_nos"][0], part["rd"]["row_nos"][-1]], **inp},
                        "output": out, "error": why or None})
            a["io"] = {"step": f"{'Sonnet（claude -p' if key == 's' else 'LLM（ollama /api/chat'}・{mm['sym']}・指示 {prompt}）", **ios[0],
                       **({"parts": ios} if n > 1 else {})}
            head = f"{step}で、" if n > 1 else ""
            if (dr == "length" if raw is not None else bad == "length"):
                if cond != "h":
                    return end("length", head + f"途中で切れた（{h4_limit_ja(mm)}）＝結果なし")
                raw = NO_ANSWER
                cuts.append(f"{part['rd']['row_nos'][0]}〜{part['rd']['row_nos'][-1]} 行")
            if raw is None:
                return end(bad, head + why)
            raws.append(raw)
            a["parts"]["done"] = i
    finally:
        if key != "s":
            LLM_LOCK.release()
    set_prog(a, "post", step=None)
    t0 = time.time()
    try:
        raw, why = H4.merge_answers(raws)
        if raw is None:
            return end("bad_shape", why)
        if cond == "h":
            recs, cnt = H4.post(prep, raw, f"H4-{key}")
            a["cells"] = H4.to_cells(d, recs, raw, A.reg_text)
            a["h4_counts"] = cnt
            if cuts:
                a.update(status="length", cut={"n": len(cuts), "of": n, "rows": cuts},
                         why=f"AI の答えは途中で切れた（{h4_limit_ja(mm)}）。検査プログラムの指摘だけを数える" if n == 1 else
                             f"AI の答えは、{n} 回のうち {len(cuts)} 回で途中で切れた（{'・'.join(cuts)}・{h4_limit_ja(mm)}）。その行は、検査プログラムの指摘だけを数える")
            else:
                a["status"] = "ok"
        else:
            obj = H4.content_obj(raw)
            _set_llm_result(a, A.read_llm_answer(raw if obj is None else obj, "stop", d))
    except (Exception, SystemExit) as e:
        log(traceback.format_exc())
        a.update(status="error", why=f"後の段で失敗しました（{type(e).__name__}）")
    tm["post_sec"] = round(time.time() - t0, 2)
    tm["all_sec"] = round(time.time() - t_all, 1)
    a["sec"] = round(tm["all_sec"] - tm.get("wait_sec", 0), 1)
    a["h4_r4"] = {k: prep.get(k) for k in ("n_fixed", "n_und", "n_sus", "fixed")}
    set_prog(a, "done")

def run_rule_arm(st: dict, d: dict) -> None:
    ""
    a = new_arm(st, "H4|none", "AI を使わない・検査プログラムだけ", "check", h4="n")
    t0 = time.time()
    a["status"] = "running"
    set_prog(a, "check", t_start=t0)
    prep = _h4_prep(st, d)
    if prep.get("error"):
        a.update(status="error", why=prep["error"])
        return set_prog(a, "done")
    raw = json.dumps({"findings": [], "r_answers": []})
    recs, cnt = H4.post(prep, raw, "H4-n")
    a.update(status="ok", cells=H4.to_cells(d, recs, raw, A.reg_text), h4_counts=cnt, sec=round(prep["sec"] + time.time() - t0, 1) if len(st["arms"]) == 1 else round(time.time() - t0, 1),
             h4_r4={k: prep.get(k) for k in ("n_fixed", "n_und", "n_sus", "fixed")})
    set_prog(a, "done")

def run_h4_safe(st: dict, d: dict, plan: dict) -> None:
    ""
    jobs = [(k, "h") for k in plan.get("h4") or [] if k in H4_KEYS or k == "n"]
    jobs += [(k[0], k[1]) for k in plan.get("fin") or [] if isinstance(k, str) and len(k) == 2 and k[0] in H4_KEYS and k[1] in H4.CONDS]
    ths = []
    for k, cond in dict.fromkeys(jobs):
        def one(_k=k, _c=cond):
            try:
                run_rule_arm(st, d) if _k == "n" else run_h4_arm(st, d, _k, _c)
            except BaseException as e:
                log(traceback.format_exc())
                for x in st["arms"]:
                    if (x["key"] == "H4|none" if _k == "n" else x.get("prompt") == h4_prompt(_c) and x.get("model") == H4.MODELS[_k]["model"]) and x["status"] in ("running", "waiting"):
                        x.update(status="error", why=f"{H4_COND_JA[_c]}の腕で失敗しました（{type(e).__name__}）")
                        set_prog(x, "done")
        t = threading.Thread(target=one, daemon=True)
        t.start()
        ths.append(t)
        time.sleep(0.05)
    for t in ths:
        t.join()

def run_all(st: dict, d: dict, plan: dict) -> None:
    combos = plan.get("combos") or {}
    checks_on = plan.get("checks") or {}
    r = None

    if checks_on.get("R", True) or any(combos.values()) or checks_on.get("R+"):
        a = new_arm(st, "R", "R（型の検査プログラム）", "check")
        set_prog(a, "check", t_start=time.time())
        try:
            ans, outs, rec = A.arm_r(d)
            a.update(status="ok", sec=ans["sec"], cells=ans["cells"])
            r = {"arm": a, "outs": outs, "rec": rec}
        except (Exception, SystemExit) as e:
            log(traceback.format_exc())
            a.update(status="error", why=f"R が失敗しました（{type(e).__name__}）")
        set_prog(a, "done")
        if not checks_on.get("R", True):
            a["hidden"] = True
    if checks_on.get("R+"):
        a = new_arm(st, "R+", "R+（R＋自動検査 10 種）", "check")
        set_prog(a, "check" if getattr(A, "_REFS", None) else "refs", t_start=time.time())
        try:
            if r is None or r["arm"]["status"] != "ok":
                raise RuntimeError("R が無い")
            ans, _ = A.arm_rplus(d, r["arm"])
            a.update(status="ok", sec=ans["sec"], cells=ans["cells"])
        except (Exception, SystemExit) as e:
            log(traceback.format_exc())
            a.update(status="error", why=f"R+ が失敗しました（{type(e).__name__}）")
        set_prog(a, "done")
    if checks_on.get("Z"):
        a = new_arm(st, "Z", "Z（形の外れの対照）", "check")
        set_prog(a, "check", t_start=time.time())
        try:
            ans, _ = A.arm_z(d)
            a.update(status="ok", sec=ans["sec"], cells=ans["cells"])
        except (Exception, SystemExit) as e:
            log(traceback.format_exc())
            a.update(status="error", why=f"Z が失敗しました（{type(e).__name__}）")
        set_prog(a, "done")

    l_done: list[tuple[str, dict, dict]] = []

    system = bool(SON.get("rl_with_sonnet"))

    def sonnet_job() -> None:
        for p in plan.get("sonnet") or []:
            prompt = p.get("prompt", "L3P")
            cfg = {**SON, "bin": ARGS.claude_bin or SON["bin"]}
            a = new_arm(st, f"sonnet|{prompt}", f"Sonnet＋{SON_PJ.get(prompt, prompt)}（システム）", "sonnet", prompt=prompt,
                        think=f"切れない（effort {cfg.get('effort') or '既定'}）", model=SON["model"])
            son_stop = (lambda _k=a["key"]: bool(st.get("stop")) or _k in (st.get("stop_keys") or ()))

            def son_asker(q, sch, prog=None, _cfg=cfg, _stop=son_stop):
                ""
                if _stop():
                    return None, "止めました", "stopped"
                ok1, why1 = sonnet_state()
                if not ok1:
                    return None, why1, None
                res1 = SN.call(q, sch, _cfg, None if ARGS.no_stream else prog, _stop)
                if not res1["ok"]:
                    return None, res1["why"], ("stopped" if res1["status"] == "stopped" else None)
                return {"content": res1["content"], "stats": {}, "model_ids": res1["model_ids"]}, "", res1["done_reason"]

            asker_s = son_asker if system else None
            par = int(SON.get("rl_parallel", 5)) if system else 1
            ok, why = sonnet_state()
            if not ok:
                a.update(status="stopped", why=why)
                run_combos(st, d, r, a, None, combos, None, not system)
                continue
            a["status"] = "running"
            set_prog(a, "wait_sonnet", t_start=time.time())
            try:
                text, schema = A.l_prompt(d, prompt)
                res = SN.call(text, schema, cfg, None if ARGS.no_stream else (lambda ph=None, **kw: set_prog(a, ph, **kw)),
                              lambda _k=a["key"]: bool(st.get("stop")) or _k in (st.get("stop_keys") or ()))
                a.update(sec=res["sec"], via=res["via"], version=res["version"], model_ids=res["model_ids"],
                         effort=res["effort"])
                a["io"] = {"step": "Sonnet（claude -p・L の指示の文）",
                           "input": {"model": SON["model"], "prompt": prompt, "effort": cfg.get("effort"),
                                     "text_md5": md5_text(text), "schema_md5": md5_text(schema)},
                           "output": io_output(res["content"], res["done_reason"], model_ids=res["model_ids"], status=res["status"]) if res["ok"] else None,
                           "error": None if res["ok"] else res["why"]}
                if not res["ok"]:
                    a.update(status="stopped" if res["status"] in ("cap", "stopped") else "error", why=res["why"])
                    run_combos(st, d, r, a, None, combos, None, not system)
                    continue
                ans = A.read_llm_answer(res["content"], res["done_reason"], d)
                _set_llm_result(a, ans)
                rec = A.l_record(d, a["key"], ans.get("findings_raw"), SON["model"], prompt, "sonnet")

            except (Exception, SystemExit) as e:
                log(traceback.format_exc())
                a.update(status="error", why=f"Sonnet の腕で失敗しました（{type(e).__name__}）")
                rec = None
            set_prog(a, "done")
            run_combos(st, d, r, a, rec if a["status"] == "ok" else None,
                       {**combos, "R→L": combos.get("R→L") and SON.get("rl_with_sonnet", False)}, asker_s, not system, par)

    def sonnet_safe() -> None:
        try:
            sonnet_job()
        except BaseException as e:
            log(traceback.format_exc())
            for x in st["arms"]:
                if x["kind"] == "sonnet" and x["status"] in ("running", "waiting"):
                    x.update(status="error", why=f"Sonnet の腕で失敗しました（{type(e).__name__}）")
                    if "set_prog" in globals():
                        set_prog(x, "done")

    th = threading.Thread(target=sonnet_safe, daemon=True)
    th.start()

    def chat_job() -> None:
        for pr in plan.get("chat") or []:
            if pr not in CH.PRESETS:
                continue
            a = new_arm(st, f"chat|{pr}", CH.PRESETS[pr]["label"], "chat", preset=pr, model=CH.MODEL,
                        think=f"切れない（effort {CH.EFFORT}）")
            stop_f = (lambda _k=a["key"]: bool(st.get("stop")) or _k in (st.get("stop_keys") or ()))
            if stop_f():
                a.update(status="stopped", why="止めました")
                set_prog(a, "stopped")
                continue
            ok, why = sonnet_state()
            fake = bool(ARGS.claude_bin) if pr == "rule" else bool(ARGS.fake_agent)
            if ok and not fake and not ARGS.allow_sonnet:
                ok, why = False, "Sonnet は --allow-sonnet で起こした時だけ呼びます（停止）"
            if ok and pr == "self" and ARGS.claude_bin and not ARGS.fake_agent:
                ok, why = False, "試しの起こし方（偽の claude）なので、本物の Sonnet＋Web 検索＋計算は送りません"
            if not ok:
                a.update(status="stopped", why=why)
                set_prog(a, "stopped")
                continue
            a["status"] = "running"
            set_prog(a, "chat", t_start=time.time())
            try:
                SN._bump()
                res = CH.run(pr, d, A, fake_bin=ARGS.claude_bin, fake_agent=ARGS.fake_agent,
                             prog=lambda ph=None, **kw: set_prog(a, ph, **kw), should_stop=stop_f)
                a["chat"] = {k: res.get(k) for k in ("preset", "same_as", "messages", "final", "versions", "guard", "n_tool",
                                                     "num_turns", "usage", "cost", "prompt_md5", "prompt_chars", "table_md5",
                                                     "model", "effort", "fake")}
                a.update(sec=res.get("sec"), model_ids=res.get("assistant_models") or res.get("model_ids") or [],
                         fake=bool(res.get("fake")))
                a["io"] = {"step": "チャット（" + CH.PRESETS[pr]["same_as"] + "）",
                           "input": {"model": CH.MODEL, "preset": pr, "text_md5": res.get("prompt_md5")},
                           "output": io_output(res.get("final"), "stop" if res["status"] == "ok" else res["status"]),
                           "error": None if res["status"] == "ok" else res.get("why")}
                if res["status"] != "ok":
                    a.update(status={"stopped": "stopped", "length": "length", "no_result": "no_result"}.get(res["status"], "error"),
                             why=res.get("why") or "")
                else:
                    ans = CH.read_answer(res.get("final"), d, A)
                    _set_llm_result(a, ans)
            except (Exception, SystemExit) as e:
                log(traceback.format_exc())
                a.update(status="error", why=f"チャットで失敗しました（{type(e).__name__}）")
            set_prog(a, "stopped" if a["status"] == "stopped" else "done")

    def chat_safe() -> None:
        try:
            chat_job()
        except BaseException as e:
            log(traceback.format_exc())
            for x in st["arms"]:
                if x["kind"] == "chat" and x["status"] in ("running", "waiting"):
                    x.update(status="error", why=f"チャットで失敗しました（{type(e).__name__}）")
                    set_prog(x, "done")

    th_h4 = threading.Thread(target=run_h4_safe, args=(st, d, plan), daemon=True)
    th_h4.start()
    th_chat = threading.Thread(target=chat_safe, daemon=True)
    th_chat.start()

    for spec in plan.get("llm") or []:
        model, prompt, think = spec.get("model"), spec.get("prompt", "L3P"), spec.get("think", "on")
        rn = role_name(spec.get("role"))
        label = f"{LABELS.get(model, model)}・{prompt}・推論 {'ON' if think != 'off' else 'OFF'}" + (f"（{rn}）" if rn else "")
        a = new_arm(st, f"L|{model}|{prompt}|{think}", label, "llm", model=model, prompt=prompt,
                    think="ON" if think != "off" else "OFF")
        if st.get("stop") or a["key"] in (st.get("stop_keys") or ()):
            a.update(status="stopped", why="止めました")
            set_prog(a, "stopped")
            continue
        if model not in CANDS or prompt not in A.PROMPTS or think not in ("on", "off"):
            a.update(status="error", why="候補・条件の外です")
            continue
        tv = A.think_value(model, think, CANDS)
        a["status"] = "running"
        rec = None
        try:
            text, schema = A.l_prompt(d, prompt)
            t0 = time.time()
            set_prog(a, "guard", t_start=t0)
            got, err, dr = ask_local(model, text, schema, tv, lambda ph=None, **kw: set_prog(a, ph, **kw),
                                     lambda _k=a["key"]: bool(st.get("stop")) or _k in (st.get("stop_keys") or ()))
            a["sec"] = round(time.time() - t0, 1)
            a["io"] = {"step": "L の問い（ollama /api/chat）",
                       "input": {"model": model, "prompt": prompt, "think": think, "think_value": tv, "num_predict": A.num_predict(),
                                 "text_md5": md5_text(text), "schema_md5": md5_text(schema)},
                       "output": None if got is None else io_output(got["content"], dr, stats=got.get("stats", {}), fake=got["fake"]),
                       "error": err or None}
            if got is None:
                a.update(status="stopped" if dr == "stopped" else
                         ("bad_shape" if err.startswith(A.SHAPE_MSG) else "error"), why=err)
                if dr == "stopped" and err.startswith("実験中"):
                    a["paused"] = True
            else:
                a["fake"] = got["fake"] or is_test_backend()
                a["done_reason"] = dr
                ans = A.read_llm_answer(got["content"], dr, d)
                _set_llm_result(a, ans)
                if a["status"] == "ok":
                    rec = A.l_record(d, a["key"], ans.get("findings_raw"), model, prompt, think)
                    l_done.append((label, rec, a))
        except (Exception, SystemExit) as e:
            log(traceback.format_exc())
            a.update(status="error", why=f"LLM の腕で失敗しました（{type(e).__name__}）")
        set_prog(a, "stopped" if a["status"] == "stopped" else "done")

        def asker(q, sch, prog=None, _m=model, _tv=tv):
            if st.get("stop"):
                return None, "止めました", "stopped"
            return ask_local(_m, q, sch, _tv, prog, lambda: bool(st.get("stop")))
        run_combos(st, d, r, a, rec, combos, asker, False)

    th.join()
    th_chat.join()
    th_h4.join()

    if combos.get("多数決"):
        a = new_arm(st, "majority", "多数決（済んだ L の過半数）", "combo")
        if len(l_done) < 3:
            a.update(status="no_result", why=f"済んだ L が {len(l_done)} つ（3 つ以上の時だけ）")
        else:
            try:
                a["cells"] = A.combo_majority(d, [(n, rec) for n, rec, _ in l_done], [(n, x) for n, _, x in l_done])
                a["status"] = "ok"
            except (Exception, SystemExit) as e:
                log(traceback.format_exc())
                a.update(status="error", why=f"多数決の計算で失敗しました（{type(e).__name__}）")
        set_prog(a, "done")

SON_PJ = {"L3P": "ルール", "L0": "表だけ", "L3R": "決まりの原文"}

def run_mode(req: dict) -> str:
    m = req.get("mode") or (req.get("plan") or {}).get("mode")
    m = "background" if m == "bg" else m
    return m if m in ("live", "background") else "live"

def fail_open_arms(st: dict, e: BaseException, what: str) -> None:
    ""
    for x in st.get("arms", []):
        if x.get("status") in ("running", "waiting"):
            x.update(status="error", why=f"{what}（{type(e).__name__}）")
            if "set_prog" in globals():
                set_prog(x, "done")

class NeedExtOk(Exception):
    ""

def plan_goes_out(pl: dict) -> bool:
    ""
    return bool(pl.get("sonnet") or pl.get("chat") or "s" in (pl.get("h4") or []) or any(str(k).startswith("s") for k in pl.get("fin") or []))

def start_run(req: dict) -> dict:
    d = A.make_chunk(req.get("csv") or "", req.get("family") or None)
    d["exp_chunk_id"] = sample_exp_id(d)
    d["lg_code"] = sample_lg_code(d) or d["lg_code"]
    pl = req.get("plan") or {}
    if plan_goes_out(pl) and not d["exp_chunk_id"] and req.get("ext_ok") is not True:
        raise NeedExtOk("この表を外部へ送る前の確かめがありません。")
    if len(d["rows"]) > A.MAX_ROWS_OLD and (pl.get("llm") or pl.get("sonnet") or pl.get("chat")):
        raise ValueError(f"この表は {len(d['rows'])} 行あります。前の段階のやり方で点検できるのは {A.MAX_ROWS_OLD} 行までです。")
    st = {"id": uuid.uuid4().hex[:12], "t0": time.strftime("%Y-%m-%d %H:%M:%S"), "done": False, "arms": [],
          "table": {"columns": d["columns"], "rows": d["rows"]}, "family": d["family"],
          "family_name": A.rf.index().current[d["family"]].dataset_name, "table_md5": d["table_md5"],
          "num_predict": A.num_predict(), "num_predict_from": "hb_trial.NUM_PREDICT",
          "sonnet_via": SN.VIA, "sonnet_version": SON.get("version", "不明"), "sonnet_model": SON["model"],
          "test_backend": is_test_backend(), "sonnet_fake": sonnet_fake(), "sample_answers": sample_answers(d), "sample_excluded": sample_answers(d, "excluded"),
          "record_version": RECORD_VERSION,
          "mode": run_mode(req),
          "io": {"csv": req.get("csv") or "", "csv_md5": md5_text(req.get("csv") or ""), "family_req": req.get("family") or None},
          "plan": req.get("plan") or {}}
    RUNS[st["id"]] = st

    rec = sample_record(d)
    st["t38"] = bool(rec)
    picks, plan_live = FR.split_plan(st["plan"], rec) if rec else ([], st["plan"])
    if picks:
        st["fin_record"] = {"chunk_id": rec.get("chunk_id"), "arms": [n for _k, n in picks],
                            "count_source": rec.get("count_source"), "source_table": rec.get("source_table"),
                            "sec": float(CFG.get("fin_record_sec", 10))}

    def rec_job():
        try:
            FR.run(st, d, picks, rec, new_arm=new_arm, set_prog=set_prog, A=A, H4=H4, total_sec=st["fin_record"]["sec"],
                   stop=lambda: bool(st.get("stop")), log=log)
        except BaseException as e:
            log(traceback.format_exc())
            fail_open_arms(st, e, "実験の記録を読む途中で止まりました")

    def job():
        try:
            th_rec = threading.Thread(target=rec_job, daemon=True) if picks else None
            if th_rec:
                th_rec.start()
            run_all(st, d, plan_live)
            if th_rec:
                th_rec.join()
        except BaseException as e:
            log(traceback.format_exc())
            st["error"] = f"全部回すの途中で失敗しました（{type(e).__name__}）"
            fail_open_arms(st, e, "実行が途中で止まりました")
        st["t1"] = time.strftime("%Y-%m-%d %H:%M:%S")
        save_run({**st, "done": True})
        st["done"] = True
    threading.Thread(target=job, daemon=True).start()
    return {"id": st["id"]}

def save_run(st: dict) -> None:
    try:
        for a in st.get("arms", []):
            if isinstance(a.get("cells"), list):
                a["cells_md5"] = md5_text(a["cells"])
        st["code_md5"] = code_versions()
    except (Exception, SystemExit) as e:
        log(f"記録の md5 を作れませんでした: {type(e).__name__}")
    try:
        p = RUNS_DIR / st["table_md5"][:12]
        p.mkdir(parents=True, exist_ok=True)
        (p / f"{time.strftime('%Y%m%d-%H%M%S')}-{st['id']}.json").write_text(json.dumps(st, ensure_ascii=False),
                                                                           encoding="utf-8")
    except OSError as e:
        log(f"記録を書けませんでした: {type(e).__name__}")

RUN_KEY_RE = re.compile(r"[0-9a-f]{12,32}")

def runs_subdir(md5: str) -> Path | None:
    ""
    if not isinstance(md5, str) or not RUN_KEY_RE.fullmatch(md5):
        return None
    try:
        base = RUNS_DIR.resolve()
        p = (RUNS_DIR / md5[:12]).resolve()
    except (OSError, RuntimeError):
        return None
    return p if p.parent == base else None

def last_run(md5: str, rid: str = "") -> dict | None:
    ""
    p = runs_subdir(md5)
    files = sorted((f for f in p.glob("*.json") if not f.name.startswith("replay-")),
                   key=lambda f: f.stat().st_mtime_ns) if p is not None and p.is_dir() else []
    if rid:
        files = [f for f in files if f.stem.endswith("-" + rid)]
    if not files:
        return None
    st = json.loads(files[-1].read_text(encoding="utf-8"))
    if st.get("sonnet_via") == OLD_VIA:
        st["sonnet_via"] = SN.VIA
    for a in st.get("arms", []):
        if a.get("via") == OLD_VIA:
            a["via"] = SN.VIA
    st["record_file"] = files[-1].name
    return st

REC_NAME_RE = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{12}\.json")
RID_RE = re.compile(r"[0-9a-f]{12}")
EXPECT_RE = re.compile(r"[0-9a-f]{6,32}")
REPLAY_STEPS = ("記録を読む", "表の照らし", "腕を通し直す", "手順の版の照らし", "記録と照らす")

def find_record(req: dict) -> Path | None:
    ""
    f, md5, rid = req.get("file"), req.get("md5"), req.get("id")
    if f is not None:
        if not isinstance(f, str) or not REC_NAME_RE.fullmatch(f):
            return None
        dirs = [runs_subdir(md5)] if md5 is not None else \
            [runs_subdir(x.name) for x in (RUNS_DIR.iterdir() if RUNS_DIR.is_dir() else []) if x.is_dir()]
        hits = [d / f for d in dirs if d is not None and (d / f).is_file() and (d / f).resolve().parent == d]
        return hits[0] if len(hits) == 1 else None
    if not isinstance(rid, str) or not RID_RE.fullmatch(rid):
        return None
    d = runs_subdir(md5) if isinstance(md5, str) else None
    if d is None or not d.is_dir():
        return None
    hits = [x for x in d.glob(f"*-{rid}.json") if REC_NAME_RE.fullmatch(x.name) and x.resolve().parent == d]
    return hits[0] if len(hits) == 1 else None

def list_records(md5: str) -> list[dict]:
    d = runs_subdir(md5)
    if d is None or not d.is_dir():
        return []
    out = []
    for f in sorted(d.glob("*.json"), key=lambda x: x.stat().st_mtime_ns, reverse=True):
        if not REC_NAME_RE.fullmatch(f.name):
            continue
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"file": f.name, "id": r.get("id"), "t0": r.get("t0"), "t1": r.get("t1"),
                    "record_version": r.get("record_version", "2.1"), "mode": r.get("mode", "live"),
                    "n_arms": len(r.get("arms") or []),
                    "n_llm": sum(1 for a in (r.get("arms") or []) if a.get("kind") in ("llm", "sonnet"))})
    return out

def _cell_keys(cells) -> set:
    return {(c.get("row"), c.get("column")) for c in (cells or []) if isinstance(c, dict)}

def _csv_from_table(t: dict) -> str:
    buf = iomod.StringIO()
    w = csvmod.writer(buf, lineterminator="\n")
    w.writerow(t.get("columns") or [])
    for r in t.get("rows") or []:
        w.writerow(r)
    return buf.getvalue()

def _replay_arm(st: dict, ra: dict, phase: str) -> dict:
    keep = ("key", "label", "kind", "hidden", "model", "prompt", "think", "fake", "done_reason", "via", "version",
            "model_ids", "effort", "note", "partial", "h4_r4")
    a = {k: ra[k] for k in keep if k in ra}
    a.update({"status": "running", "why": "", "sec": None, "cells": [], "dropped": 0, "source": "replay",
              "orig_sec": ra.get("sec"), "match": None, "diff_cells": None, "match_why": ""})
    if isinstance(ra.get("timeline"), list):
        a["orig_timeline"] = ra["timeline"]
        a["orig_t_start"] = (ra.get("progress") or {}).get("t_start")
    set_prog(a, phase, t_start=time.time())
    st["arms"].append(a)
    return a

def _as_record(st: dict, ra: dict, why: str) -> dict:
    ""
    a = _replay_arm(st, ra, "replay_read")
    a.update(status=ra.get("status"), why=ra.get("why", ""), cells=ra.get("cells") or [], dropped=ra.get("dropped", 0),
             source="record", match=None, match_why=why, sec=0.0)
    if ra.get("cut"):
        a["cut"] = ra["cut"]
    set_prog(a, "done")
    return a

def _judge(a: dict, ra: dict, extra_ok: bool = True, extra_why: str = "") -> None:
    same = a["status"] == ra.get("status") and md5_text(a["cells"]) == md5_text(ra.get("cells") or [])
    a["diff_cells"] = len(_cell_keys(a["cells"]) ^ _cell_keys(ra.get("cells")))
    a["match"] = bool(same and extra_ok)
    if not a["match"]:
        a["match_why"] = extra_why or (f"指したセルが {a['diff_cells']} つ違う" if a["diff_cells"] else
                                       ("状態が違う（記録 " + str(ra.get("status")) + "）" if a["status"] != ra.get("status")
                                        else "セルは同じ・理由などの字が違う"))

REPLAY_CHECKS = ("R", "R+", "H4|none", "Z")

def _replay_h4(st: dict, d: dict, ra: dict) -> None:
    ""
    fin = ra.get("fin") or ""
    hk, cond = (ra["h4"], "h") if ra.get("h4") else (fin[:1], fin[1:])
    if hk not in H4_KEYS or (cond != "h" and cond not in H4.CONDS):
        _as_record(st, ra, "記録にやり方の印が無いので再現できない（記録のまま）")
        return
    if ra.get("status") not in ("ok", "length", "bad_shape"):
        _as_record(st, ra, f"記録に生の答えがそろっていない（記録の時 {ra.get('status')}）")
        return
    a = _replay_arm(st, ra, "replay_read")
    t1 = time.time()
    prep = _h4_prep(st, d)
    if prep.get("error"):
        raise RuntimeError(prep["error"])
    mm, prompt, aio = H4.MODELS[hk], h4_prompt(cond), ra["io"]
    parts, ios = H4.split_rows(prep), aio.get("parts") or [aio]
    in_ok, raw_ok, raws, cuts = len(parts) == len(ios), True, [], []
    for part, one in zip(parts, ios):
        text, schema = H4.build(part, prompt)
        inp, out = one.get("input") or {}, one.get("output")
        in_ok = in_ok and md5_text(text) == inp.get("text_md5") and md5_text(schema) == inp.get("schema_md5")
        if out is not None:
            raw_ok = raw_ok and md5_text(out["raw"]) == out.get("raw_md5")
        if out is None or out.get("done_reason") == "length":
            if ra.get("status") != "length":
                raise RuntimeError("記録に生の答えが無い塊が在る")
            raws.append(NO_ANSWER)
            cuts.append(f"{part['rd']['row_nos'][0]}〜{part['rd']['row_nos'][-1]} 行")
        else:
            raws.append(out["raw"])
    raw, bad = (None, "") if cuts and cond != "h" else H4.merge_answers(raws)
    if cuts and cond != "h":
        a.update(status="length", why=f"途中で切れた（{h4_limit_ja(mm)}）＝結果なし")
    elif raw is None:
        a.update(status="bad_shape", why=bad)
    elif cond == "h":
        a["h4_r4"] = {k: prep.get(k) for k in ("n_fixed", "n_und", "n_sus", "fixed")}
        recs, a["h4_counts"] = H4.post(prep, raw, f"H4-{hk}")
        a.update(status="length" if cuts else "ok", cells=H4.to_cells(d, recs, raw, A.reg_text))
        if cuts:
            a.update(cut={"n": len(cuts), "of": len(parts), "rows": cuts}, why=ra.get("why", ""))
    else:
        obj = H4.content_obj(raw)
        _set_llm_result(a, A.read_llm_answer(raw if obj is None else obj, "stop", d))
    a["sec"] = round(time.time() - t1, 2)
    _judge(a, ra, in_ok and raw_ok, "" if (in_ok and raw_ok) else
           ("指示の文が記録と違う（手順の版を見る）" if not in_ok else "記録の生の答えの md5 が合わない"))
    set_prog(a, "done")

def replay_run(st: dict, rec: dict) -> None:
    steps = st["steps"]

    def step(i, state, t0=None):
        steps[i] = {**steps[i], "state": state, **({"sec": round(time.time() - t0, 2)} if t0 else {})}

    rp = st["replay"]
    t = time.time()
    step(0, "done", t)
    if rp["record_md5_ok"] is False:
        st["error"] = "記録の md5 が指定と違うので再現しません"
        step(1, "error")
        return

    t = time.time()
    step(1, "running")
    io = rec.get("io") or {}
    try:
        csv_text = io["csv"] if "csv" in io else _csv_from_table(rec.get("table") or {})
        d = A.make_chunk(csv_text, io.get("family_req") or rec.get("family"))
        d["exp_chunk_id"] = sample_exp_id(d)
        d["lg_code"] = sample_lg_code(d) or d["lg_code"]
        rp["table_ok"] = d["table_md5"] == rec.get("table_md5")
    except (ValueError, KeyError, A.rf.Stop) as e:
        d, rp["table_ok"] = None, False
        log(f"再現: 表を作れない {type(e).__name__}")
    step(1, "done" if rp["table_ok"] else "error", t)

    t = time.time()
    step(2, "running")
    r = None
    l_recs: dict = {}
    l_done: list = []
    arms = rec.get("arms") or []
    for n, ra in enumerate(arms, 1):
        steps[2] = {**steps[2], "name": f"腕を通し直す（{n}／{len(arms)}）"}
        kind, key = ra.get("kind"), ra.get("key", "")
        try:
            if not rp["table_ok"]:
                _as_record(st, ra, "表が記録と違う（再現しない）")
            elif kind == "check" and key not in REPLAY_CHECKS:
                _as_record(st, ra, "知らない鍵の検査なので再現できない（記録のまま）")["unreplayable"] = True
            elif kind == "check":
                a = _replay_arm(st, ra, "check" if key != "R+" or getattr(A, "_REFS", None) else "refs")
                t1 = time.time()
                if key == "R":
                    ans, outs, r_rec = A.arm_r(d)
                    r = {"outs": outs, "rec": r_rec, "view": {**ra, "cells": ans["cells"], "status": "ok"}}
                elif key == "R+":
                    if r is None:
                        raise RuntimeError("R が無い")
                    ans, _ = A.arm_rplus(d, r["view"])
                elif key == "H4|none":
                    prep = _h4_prep(st, d)
                    if prep.get("error"):
                        raise RuntimeError(prep["error"])
                    raw = json.dumps({"findings": [], "r_answers": []})
                    recs, a["h4_counts"] = H4.post(prep, raw, "H4-n")
                    ans = {"cells": H4.to_cells(d, recs, raw, A.reg_text)}
                else:
                    ans, _ = A.arm_z(d)
                a.update(status="ok", cells=ans["cells"], sec=round(time.time() - t1, 2))
                _judge(a, ra)
                set_prog(a, "done")
            elif kind in ("llm", "sonnet"):
                aio = ra.get("io") or {}
                if not aio.get("output"):
                    _as_record(st, ra, "記録に生の答えが無い" + ("（古い記録）" if not aio else f"（記録の時 {ra.get('status')}）"))
                    continue
                if key.startswith(("H4|", "FIN|")):
                    _replay_h4(st, d, ra)
                    continue
                a = _replay_arm(st, ra, "replay_read")
                t1 = time.time()
                text, schema = A.l_prompt(d, aio["input"]["prompt"])
                in_ok = md5_text(text) == aio["input"].get("text_md5") and md5_text(schema) == aio["input"].get("schema_md5")
                raw_ok = md5_text(aio["output"]["raw"]) == aio["output"].get("raw_md5")
                got = A.read_llm_answer(aio["output"]["raw"], aio["output"].get("done_reason"), d)
                _set_llm_result(a, got)
                a["sec"] = round(time.time() - t1, 2)
                _judge(a, ra, in_ok and raw_ok, "" if (in_ok and raw_ok) else
                       ("指示の文が記録と違う（手順の版を見る）" if not in_ok else "記録の生の答えの md5 が合わない"))
                if a["status"] == "ok":
                    rr = A.l_record(d, key, got.get("findings_raw"), aio["input"].get("model"), aio["input"]["prompt"],
                                    aio["input"].get("think") if kind == "llm" else "sonnet")
                    l_recs[key] = (rr, a)
                    if kind == "llm":
                        l_done.append((a["label"], rr, a))
                set_prog(a, "done")
            elif kind == "combo" and key == "majority":
                if ra.get("status") != "ok":
                    _as_record(st, ra, "記録の時に結果なし")
                    continue
                a = _replay_arm(st, ra, "combo")
                t1 = time.time()
                a.update(status="ok", cells=A.combo_majority(d, [(nm, x) for nm, x, _ in l_done],
                                                             [(nm, y) for nm, _, y in l_done]), sec=round(time.time() - t1, 2))
                _judge(a, ra)
                set_prog(a, "done")
            elif kind == "combo":
                c, base = key.split("|", 1)
                if ra.get("status") != "ok" or base not in l_recs or r is None:
                    _as_record(st, ra, "記録の時に結果なし" if ra.get("status") != "ok" else "元の腕を再現できない")
                    continue
                a = _replay_arm(st, ra, "combo")
                t1 = time.time()
                lr, la = l_recs[base]
                name = la["label"]
                extra_ok, extra_why = True, ""
                if c in ("R∪L", "R∩L"):
                    cells = A.combo_union_inter(d, r["rec"], r["view"], lr, la, name)[c]
                elif c == "L→R":
                    cells, _ = A.combo_lr(d, lr, la, name)
                else:
                    aio = ra.get("io") or {}
                    items, _ = A.rl_items(d, r["outs"], int(aio.get("max_cells", CFG.get("rl", {}).get("max_cells", 5))))
                    ys = aio.get("items") or []
                    extra_ok = [(x["chunk_id"], x["row"], x["column"]) for x in items] == \
                               [(y["cell"]["chunk_id"], y["cell"]["row"], y["cell"]["column"]) for y in ys]
                    recs = []
                    for it, y in zip(items, ys):
                        q, _sch = A.rl_question(it)
                        extra_ok = extra_ok and md5_text(q) == y["input"].get("text_md5")
                        recs.append({"syn": {"chunk_id": it["chunk_id"], "row": it["row"], "column": it["column"]},
                                     "outcome": "error"} if y.get("output") is None else
                                    A.rl_read(it, y["output"]["raw"], y["output"].get("done_reason")))
                    cells, _ = A.combo_rl(d, r["rec"], r["view"], recs, name)
                    extra_why = "" if extra_ok else "1 セルの問いの並び・文が記録と違う"
                a.update(status="ok", cells=cells, sec=round(time.time() - t1, 2))
                _judge(a, ra, extra_ok, extra_why)
                set_prog(a, "done")
            else:
                _as_record(st, ra, "知らない種類の腕")
        except (Exception, SystemExit) as e:
            log(f"再現の腕で失敗 {type(e).__name__}\n{traceback.format_exc()}")
            a = _as_record(st, ra, f"再現の途中で失敗しました（{type(e).__name__}）")
            a["match"] = False
    step(2, "done", t)
    steps[2] = {**steps[2], "name": "腕を通し直す"}

    t = time.time()
    old = rec.get("code_md5") or {}
    cur = code_versions()
    rp["code_diff"] = sorted(k for k in set(cur) | set(old) if cur.get(k) != old.get(k)) if old else ["（記録に手順の版が無い）"]
    step(3, "done", t)
    t = time.time()
    rp["n_total"] = sum(1 for a in st["arms"] if a.get("match") is not None)
    rp["n_match"] = sum(1 for a in st["arms"] if a.get("match") is True)
    rp["n_record"] = sum(1 for a in st["arms"] if a.get("source") == "record")
    step(4, "done", t)

def start_replay(req: dict) -> dict:
    f = find_record(req)
    if f is None:
        raise LookupError("その記録はありません")
    exp = req.get("expect_md5")
    if exp is not None and (not isinstance(exp, str) or not EXPECT_RE.fullmatch(exp.lower())):
        raise ValueError("expect_md5 は 16 進 6〜32 字です")
    raw = f.read_bytes()
    rmd5 = hashlib.md5(raw).hexdigest()
    rec = json.loads(raw.decode("utf-8"))
    st = {"id": uuid.uuid4().hex[:12], "t0": time.strftime("%Y-%m-%d %H:%M:%S"), "done": False, "mode": "replay", "arms": [],
          "table": rec.get("table"), "family": rec.get("family"), "family_name": rec.get("family_name"),
          "table_md5": rec.get("table_md5"), "num_predict": rec.get("num_predict"), "num_predict_from": rec.get("num_predict_from"),
          "sonnet_via": SN.VIA, "sonnet_version": rec.get("sonnet_version"), "sonnet_model": rec.get("sonnet_model"),
          "test_backend": rec.get("test_backend"), "sonnet_fake": rec.get("sonnet_fake"), "sample_answers": rec.get("sample_answers"),
          "record_version": RECORD_VERSION, "steps": [{"name": n, "state": "waiting", "sec": None} for n in REPLAY_STEPS],
          "replay": {"record_file": f.name, "record_md5": rmd5[:12], "expect_md5": exp,
                     "record_md5_ok": None if exp is None else rmd5.startswith(exp.lower()), "record_t0": rec.get("t0"),
                     "record_version": rec.get("record_version", "2.1"), "record_id": rec.get("id"), "table_ok": None,
                     "code_diff": [], "n_match": 0, "n_total": 0}}
    RUNS[st["id"]] = st

    def job():
        try:
            replay_run(st, rec)
        except BaseException as e:
            log(traceback.format_exc())
            st["error"] = f"再現の途中で失敗しました（{type(e).__name__}）"
            fail_open_arms(st, e, "再現が途中で止まりました")
        st["t1"] = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            (f.parent / f"replay-{rec.get('id', 'x')}-{time.strftime('%Y%m%d-%H%M%S')}-{st['id']}.json").write_text(
                json.dumps({**st, "done": True}, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            log(f"再現の記録を書けませんでした: {type(e).__name__}")
        st["done"] = True
    threading.Thread(target=job, daemon=True).start()
    return {"id": st["id"]}

T51_NAME = {"LoRA 版": "Gemma 4 E4B（LoRA 版）", "Sonnet": "Claude Sonnet 5.5"}

def table51() -> list[dict]:
    ""
    try:
        with (HERE / "table5-1.csv").open(encoding="utf-8-sig", newline="") as f:
            return [{"id": r["condition_id"], "model": T51_NAME.get(r["model"], r["model"]) + ("（探索）" if r["exploratory"] else ""), "condition": r["condition"],
                     "f1": r["overall_f1"], "lo": r["ci95_low"], "hi": r["ci95_high"], "correct": r["correct"], "false_alarms": r["false_alarms"],
                     "recall": r["recall"]} for r in csvmod.DictReader(f)]
    except (OSError, KeyError, ValueError) as e:
        log(f"表5-1 の csv を読めませんでした: {type(e).__name__}")
        return []

def table51_n(rows: list[dict]) -> int | None:
    ""
    ns = {round(int(r["correct"]) / float(r["recall"])) for r in rows if float(r["recall"])}
    return ns.pop() if len(ns) == 1 else None

def sample_record(d: dict) -> dict | None:
    ""
    for s in CFG["samples"].values():
        if not s.get("record"):
            continue
        try:
            sd = A.make_chunk((HERE / s["csv"]).read_text(encoding="utf-8"), d["family"])
        except (OSError, ValueError):
            continue
        if sd["table_md5"] == d["table_md5"]:
            return FR.load(HERE / s["record"])
    return None

def sample_exp_id(d: dict) -> str | None:
    ""
    for s in CFG["samples"].values():
        try:
            if s.get("exp_chunk_id") and A.make_chunk((HERE / s["csv"]).read_text(encoding="utf-8"), d["family"])["table_md5"] == d["table_md5"]:
                return s["exp_chunk_id"]
        except (OSError, ValueError):
            continue
    return None

def sample_lg_code(d: dict) -> str | None:
    ""
    for s in CFG["samples"].values():
        try:
            if s.get("lg_code") and A.make_chunk((HERE / s["csv"]).read_text(encoding="utf-8"), d["family"])["table_md5"] == d["table_md5"]:
                return s["lg_code"]
        except (OSError, ValueError):
            continue
    return None

def sample_answers(d: dict, what: str = "cells") -> list | None:
    for s in CFG["samples"].values():
        try:
            sd = A.make_chunk((HERE / s["csv"]).read_text(encoding="utf-8"), d["family"])
        except (OSError, ValueError):
            continue
        if sd["table_md5"] == d["table_md5"] and s.get("answers"):
            return json.loads((HERE / s["answers"]).read_text(encoding="utf-8")).get(what) or []
    return None

def _csv_text(cols: list, rows: list) -> str:
    buf = iomod.StringIO()
    w = csvmod.writer(buf, lineterminator="\n")
    w.writerow(cols)
    w.writerows(rows)
    return buf.getvalue()

def apply_fixes(req: dict) -> dict:
    ""
    cols, rows, fixes = req.get("columns"), req.get("rows"), req.get("fixes")
    if not isinstance(cols, list) or not cols or not all(isinstance(c, str) for c in cols) or len(cols) > A.MAX_COLS:
        raise ValueError("表の列名が読めません。")
    if not isinstance(rows, list) or not rows or len(rows) > A.MAX_ROWS or \
            not all(isinstance(r, list) and len(r) == len(cols) and all(isinstance(v, str) for v in r) for r in rows):
        raise ValueError("表の行が読めません。")
    if not isinstance(fixes, list) or len(fixes) > A.MAX_ROWS * A.MAX_COLS:
        raise ValueError("直す値の一覧が読めません。")
    fam = req.get("family") if isinstance(req.get("family"), str) else None
    new = [list(r) for r in rows]
    changes, skipped, seen = [], [], set()
    for f in fixes:
        if not isinstance(f, dict):
            continue
        r, c, v = f.get("row"), f.get("column"), f.get("fix")
        k = (r, c)
        if not isinstance(r, int) or isinstance(r, bool) or not isinstance(c, str) or c not in cols or not 1 <= r <= len(rows):
            skipped.append({"row": r, "column": c, "why": "表に無いセル"})
            continue
        if k in seen:
            skipped.append({"row": r, "column": c, "why": "同じセルの 2 つ目の直す値（1 つ目を当てた）"})
            continue
        seen.add(k)
        j = cols.index(c)
        if not isinstance(v, str):
            skipped.append({"row": r, "column": c, "before": new[r - 1][j], "why": "直す値が無い（決められない）"})
            continue
        if new[r - 1][j] == v:
            skipped.append({"row": r, "column": c, "before": v, "why": "直す値が今の値と同じ"})
            continue
        changes.append({"row": r, "column": c, "before": new[r - 1][j], "after": v, "src": f.get("src") or ""})
        new[r - 1][j] = v
    before_csv, after_csv = _csv_text(cols, rows), _csv_text(cols, new)
    out = {"csv": after_csv, "columns": cols, "rows": new, "changes": changes, "skipped": skipped}
    try:
        d0 = A.make_chunk(before_csv, fam)
        d1 = A.make_chunk(after_csv, d0["family"])
        r0, _, _ = A.arm_r(d0)
        r1, _, _ = A.arm_r(d1)
        out["recheck"] = {"family": d1["family"], "before": len(r0["cells"]), "after": len(r1["cells"]),
                          "cells": [{k: c.get(k) for k in ("row", "column", "value", "fix", "undecided", "reasons")} for c in r1["cells"]],
                          "fixed_keys": [[c["row"], c["column"]] for c in r0["cells"]
                                         if (c["row"], c["column"]) not in {(x["row"], x["column"]) for x in r1["cells"]}],
                          "sec": round(r0["sec"] + r1["sec"], 2)}
        out["table_md5_after"] = d1["table_md5"]
    except (Exception, SystemExit) as e:
        log(traceback.format_exc())
        out["recheck"] = {"error": f"R で照らし直せませんでした（{type(e).__name__}）"}
    return out

class H(BaseHTTPRequestHandler):
    server_version = "demo/2.1"

    def log_message(self, fmt, *a):
        sys.stderr.write("%s %s\n" % (time.strftime("%H:%M:%S"), fmt % a))

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        ""
        port = self.server.server_address[1]
        return (self.headers.get("Host") or "").strip().lower() in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self):
        if not self._host_ok():
            self._json(403, {"error": "この画面は 127.0.0.1 の自分の口からだけ使えます"})
            return
        try:
            self._get()
        except (Exception, SystemExit) as e:
            log(traceback.format_exc())
            self._json(500, {"error": f"画面の server で失敗しました（{type(e).__name__}）"})

    def do_POST(self):
        if not self._host_ok():
            self._json(403, {"error": "この画面は 127.0.0.1 の自分の口からだけ使えます"})
            return
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            self._json(415, {"error": "送る中身は application/json だけです"})
            return
        try:
            self._post()
        except ValueError as e:
            self._json(400, {"error": str(e)})
        except A.rf.Stop as e:
            self._json(400, {"error": f"表を道具で読めませんでした: {e}"})
        except (Exception, SystemExit) as e:
            log(traceback.format_exc())
            self._json(500, {"error": f"画面の server で失敗しました（{type(e).__name__}）"})

    def _get(self) -> None:
        path, _, qs = self.path.partition("?")
        if path in ("/", "/index.html"):
            self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/meta":
            self._json(200, V3.out_meta({"families": A.families(), "samples": [{"id": k, "name": v["name"], "record": bool(v.get("record")),
                                                                      "rec_keys": FR.keys_of(FR.load(HERE / v["record"])) if v.get("record") else None,
                                                                      "source": v.get("source")}
                                                                     for k, v in CFG["samples"].items()],
                             "candidates": [{"model": m, "label": LABELS.get(m, m), "think_on": t} for m, t in CFG["candidates"]],
                             "stage2_default": CFG["stage2_default"], "e4b_pair": CFG["e4b_pair"], "roles": roles_view(),
                             "prompts": list(A.PROMPTS), "sonnet": {"model": SON["model"], "via": SN.VIA,
                                                                   "version": SON.get("version"), "effort": SON.get("effort"),
                                                                   "prompts": SON.get("prompts", ["L3P"])},
                             "num_predict": A.num_predict(), "test_backend": is_test_backend(), "sonnet_fake": sonnet_fake(),
                             "record_version": RECORD_VERSION, "t51": (t51 := table51()), "t51_n": table51_n(t51),
                             "h4": {"prompt": H4.PROMPT, "models": {k: {"sym": v["sym"], "label": v["label"], "model": v["model"]}
                                                                    for k, v in H4.MODELS.items()}, "versions": H4.versions()},
                             "features": {"stream": not ARGS.no_stream, "replay": True, "warm": bool(ARGS.warm),
                                          "bundle": True, "v3": True, "stop_key": True, "chat": True, "apply": True,
                                          "rl_sonnet": bool(SON.get("rl_with_sonnet"))},
                             "chat": {"presets": [{"id": k, **v, "ok": CH.state(k, bool(ARGS.claude_bin) if k == "rule" else bool(ARGS.fake_agent))[0],
                                                   "why": CH.state(k, bool(ARGS.claude_bin) if k == "rule" else bool(ARGS.fake_agent))[1]}
                                                  for k, v in CH.PRESETS.items()],
                                      "fake_rule": bool(ARGS.claude_bin), "fake_self": bool(ARGS.fake_agent),
                                      "model": CH.MODEL, "effort": CH.EFFORT}}))
        elif path.startswith("/api/sample/"):
            k = path.rsplit("/", 1)[1]
            if k not in CFG["samples"]:
                self._json(404, {"error": "見本がありません"})
            else:
                self._json(200, {"csv": (HERE / CFG["samples"][k]["csv"]).read_text(encoding="utf-8")})
        elif path == "/api/status":
            self._json(200, status())
        elif path.startswith("/api/run/"):
            st = RUNS.get(path.rsplit("/", 1)[1])
            if not st:
                self._json(404, {"error": "その実行はありません"})
                return
            for _ in range(20):
                try:
                    body = json.dumps({**V3.out_run(st), "now": time.time()}, ensure_ascii=False).encode("utf-8")
                    break
                except RuntimeError:
                    time.sleep(0.01)
            else:
                self._json(503, {"error": "状態を読めませんでした（もう 1 回）"})
                return
            self._send(200, body, "application/json; charset=utf-8")
        elif path == "/api/records":
            q = dict(x.split("=", 1) for x in qs.split("&") if "=" in x)
            self._json(200, list_records(q.get("md5", "")))
        elif path == "/api/active":
            self._json(200, [{"id": k, "mode": v.get("mode", "live"), "t0": v.get("t0"), "done": bool(v.get("done"))}
                             for k, v in sorted(RUNS.items(), key=lambda kv: kv[1].get("t0", ""), reverse=True)][:20])
        elif path == "/api/last":
            q = dict(x.split("=", 1) for x in qs.split("&") if "=" in x)
            md5, rid = q.get("md5", ""), q.get("id", "")
            st = last_run(md5, rid if rid.isalnum() else "") if len(md5) >= 12 else None
            self._json(200, V3.out_run(st)) if st else self._json(404, {"error": "この表の記録はまだありません"})
        elif path == "/api/bundle":
            self._json(200, V3.load_bundle())
        else:
            self._json(404, {"error": "not found"})

    def _post(self) -> None:
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0:
            self._json(400, {"error": "送った中身の長さが読めません。"})
            return
        if n > 2_000_000:
            self._json(413, {"error": "表が大きすぎます。"})
            return
        try:
            req = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except ValueError:
            self._json(400, {"error": "送った中身が読めません。"})
            return
        if self.path == "/api/table":
            d = A.make_chunk(req.get("csv") or "", req.get("family") or None)
            self._json(200, {"columns": d["columns"], "rows": d["rows"], "family": d["family"], "table_md5": d["table_md5"], "wide_rows": A.wide_rows(req.get("csv") or ""),
                             "family_name": A.rf.index().current[d["family"]].dataset_name})
        elif self.path == "/api/run":
            try:
                self._json(200, start_run(V3.in_plan(req)))
            except NeedExtOk as e:
                self._json(409, {"error": str(e), "need_ext_ok": True})
        elif self.path == "/api/apply":
            self._json(200, apply_fixes(req))
        elif self.path == "/api/replay":
            try:
                self._json(200, start_replay(req))
            except LookupError:
                self._json(404, {"error": "その記録はありません"})
        elif (self.path.startswith("/api/run/") and self.path.endswith("/stop") and self.path.count("/") == 4) or \
                (self.path.startswith("/api/stop/") and self.path.count("/") == 3):
            st = RUNS.get(self.path.split("/")[3])
            if not st:
                self._json(404, {"error": "その実行はありません"})
            else:
                k = req.get("key") if isinstance(req, dict) else None
                if isinstance(k, str) and 0 < len(k) <= 300:
                    st.setdefault("stop_keys", []).append(k)
                    self._json(200, {"ok": True, "id": st["id"], "key": k})
                    return
                st["stop"] = True
                self._json(200, {"ok": True, "id": st["id"]})
        else:
            self._json(404, {"error": "not found"})

def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--port", type=int, default=8770)
    a.add_argument("--ollama", default=FAKE_DEFAULT)
    a.add_argument("--ollama-q", default=None, help="Q*（Qwen4）の口（既定は --ollama の 11434 を 11435 に替えた口）")
    a.add_argument("--allow-real-llm", action="store_true")
    a.add_argument("--allow-sonnet", action="store_true")
    a.add_argument("--claude-bin", default=None, help="試しの偽の claude（本物は --allow-sonnet で config の bin）")
    a.add_argument("--fake-agent", default=None, help="試しの偽の子（チャットの Sonnet＋Web 検索＋計算・tests/fake_agent.py）")
    a.add_argument("--no-llm", action="store_true")
    a.add_argument("--timeout", type=int, default=900)
    a.add_argument("--config", default=None, help="試しの設定（既定は config.json）")
    a.add_argument("--no-stream", action="store_true", help="ローカルの LLM を流れで受けない（v2.1 の受け方・進みは経過秒だけ）")
    a.add_argument("--idle-timeout", type=int, default=120, help="流れで 1 行も来ない時間の上限（秒）")
    a.add_argument("--warm", action="store_true", help="起動の時に R+ の参照データを読んでおく")
    a.add_argument("--show-selected-names", action="store_true",
                   help="選ばれた役のモデルの名を画面に出す（config の blind.show_selected_names と同じ）")
    a.add_argument("--hide-selected-names", action="store_true",
                   help="選ばれた役のモデルの名を役の名で覆う（config が true でも覆う＝戻す道）")
    ns = a.parse_args(argv)
    if ns.config:
        global CFG, CANDS, LABELS
        CFG = json.loads(Path(ns.config).read_text(encoding="utf-8"))
        CANDS, LABELS = {m: t for m, t in CFG["candidates"]}, CFG.get("labels", {})
        SON.clear()
        SON.update(CFG["sonnet"])
    ARGS.ollama, ARGS.allow_real_llm, ARGS.allow_sonnet = ns.ollama.rstrip("/"), ns.allow_real_llm, ns.allow_sonnet

    full = lambda p: str(Path(p).expanduser().resolve()) if p and Path(p).expanduser().is_file() else p
    ARGS.claude_bin, ARGS.no_llm, ARGS.timeout = full(ns.claude_bin), ns.no_llm, ns.timeout
    ARGS.fake_agent = full(ns.fake_agent)
    ARGS.ollama_q = ns.ollama_q.rstrip("/") if ns.ollama_q else None
    ARGS.no_stream, ARGS.idle_timeout, ARGS.warm = ns.no_stream, ns.idle_timeout, ns.warm
    if ARGS.claude_bin:
        SON["bin"] = ARGS.claude_bin
    A.num_predict()
    cfg_labels = dict(LABELS)
    tl = V3.table_labels(CANDS)
    if tl:
        LABELS.update(tl)
        log(f"表の名を {len(tl)} つ読みました（labels-table.json）")
    rv = roles_view()
    V3.BL.build(rv, LABELS, cfg_labels)
    V3.set_relabel(cfg_labels, LABELS)
    V3.ALL_LABELS[:] = [dict(LABELS), cfg_labels]
    if not ns.hide_selected_names and (ns.show_selected_names or (CFG.get("blind") or {}).get("show_selected_names") is True):
        V3.BL.disable()
        log("選ばれたモデルの名を画面に出す形で起こしました（blind.show_selected_names）")
    V3.RUNS_DIR = RUNS_DIR
    if (CFG.get("roles") or {}).get("required") and rv.get("state") != "ok":
        print(f"役の表が使えないので起こしません（{rv.get('note', '')}）。config.json の roles.required を外すと候補の一覧で起こします",
              file=sys.stderr, flush=True)
        return 2
    b = SN.resolve_bin(SON["bin"])
    SON["version"] = SN.version(b) if b else "不明"
    if CFG["sonnet"].get("effort"):
        SON["effort"] = CFG["sonnet"]["effort"]
    if ARGS.warm:
        log(f"R+ の参照データを読みました（{A.load_plus_refs().get('load_sec')} 秒）")
    srv = ThreadingHTTPServer(("127.0.0.1", ns.port), H)
    print(f"http://127.0.0.1:{ns.port}  （ローカルの LLM {ARGS.ollama}{'・試験用' if is_test_backend() else ''}・"
          f"Sonnet {'偽' if sonnet_fake() else ('可' if ARGS.allow_sonnet else '停止')}・実行系の版 {SON['version']}・"
          f"出力の上限 {A.num_predict():,}）", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
