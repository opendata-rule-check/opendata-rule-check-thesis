"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

H4_MAP = {"g": "G_H4", "c": "C_H4", "q": "Q_H4", "s": "SH_VF"}
FIN_MAP = {"g0": "G_L0", "g4": "G_RO4", "c0": "C_L0", "c4": "C_RO4", "q0": "Q_L0", "q4": "Q_RO4", "s0": "SA_L0", "s4": "SB_RO"}
FIN_KEYS = tuple(FIN_MAP)
COND_JA = {"l0": "表のみ", "ro4": "表＋規則", "h4": "表＋ハーネス"}
_CACHE: dict = {}
_LOCK = threading.Lock()

def load(p: Path) -> dict | None:
    ""
    try:
        k = (str(p), p.stat().st_mtime_ns)
    except OSError:
        return None
    with _LOCK:
        if k not in _CACHE:
            try:
                _CACHE.clear()
                _CACHE[k] = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
        return _CACHE[k]

def keys_of(rec: dict | None) -> dict:
    ""
    have = {a["name"] for a in (rec or {}).get("arms") or []}
    return {"h4": [k for k, v in H4_MAP.items() if v in have], "fin": [k for k, v in FIN_MAP.items() if v in have]}

def split_plan(plan: dict, rec: dict) -> tuple[list[tuple[str, str]], dict]:
    ""
    have = {a["name"] for a in rec.get("arms") or []}
    picks, rest_h4, rest_fin = [], [], []
    for k in dict.fromkeys(plan.get("h4") or []):
        (picks.append((k, H4_MAP[k])) if H4_MAP.get(k) in have else rest_h4.append(k))
    for k in dict.fromkeys(plan.get("fin") or []):
        (picks.append((k, FIN_MAP[k])) if FIN_MAP.get(k) in have else rest_fin.append(k))
    return picks, {**plan, "h4": rest_h4, "fin": rest_fin}

def parse_obj(content):
    ""
    if not isinstance(content, str):
        return content if isinstance(content, dict) else None
    t = content.rsplit("</think>", 1)[-1].strip()
    s, e = t.find("{"), t.rfind("}")
    if s == -1 or e <= s:
        return None
    try:
        o = json.loads(t[s:e + 1])
    except ValueError:
        return None
    return o if isinstance(o, dict) else None

def label_of(ra: dict, H4) -> str:
    m = H4.MODELS[ra["model"]]
    return f"{m['label']}・{COND_JA.get(ra['cond'], ra['cond'])}"

def note_of(ra: dict) -> str:
    t = f"{ra.get('started_at', '')[:16].replace('T', ' ')}"
    return (f"実験の記録（{t} の実行・{ra.get('try')} 回目の答え）"
            + ("（AI の答えは出力の上限で切れた）" if ra.get("outcome") == "length" else ""))

def cells_of(ra: dict, d: dict, A, H4) -> tuple[str, str, list, int]:
    ""
    if ra["cond"] == "h4":
        cut = ra.get("outcome") == "length"
        return ("length" if cut else "ok", "実験の時、AI の答えが途中で切れました（検査プログラムの指摘だけを数える）" if cut else "",
                H4.to_cells(d, (ra.get("post") or {}).get("records") or [], ra.get("content"), A.reg_text), 0)
    if ra.get("outcome") == "length":
        return "length", "実験の時、AI の答えが出力の上限で切れました（読めない＝指摘 0 と数えた）", [], 0
    obj = parse_obj(ra.get("content"))
    if obj is None:
        return "bad_shape", A.SHAPE_MSG + "（実験の記録）", [], 0
    ans = A.read_llm_answer(obj, "stop", d)
    return ans["status"], ans.get("why", ""), ans.get("cells", []), ans.get("dropped", 0)

def run(st: dict, d: dict, picks: list[tuple[str, str]], rec: dict, *, new_arm, set_prog, A, H4, total_sec: float = 10.0,
        stop=None, log=print) -> None:
    ""
    by = {a["name"]: a for a in rec.get("arms") or []}
    arms = []
    for k, name in picks:
        ra = by[name]
        kind = "sonnet" if ra["model"] == "s" else "llm"
        a = new_arm(st, f"H4|{ra['model_id']}" if ra["cond"] == "h4" else f"FIN|{ra['model_id']}|{ra['prompt']}",
                    label_of(ra, H4), kind, model=ra["model_id"], prompt=ra.get("prompt"),
                    think=("ON" if ra.get("think") == "on" else str(ra.get("think") or "—")),
                    sym=H4.MODELS[ra["model"]]["sym"], fin=k if ra["cond"] != "h4" else None,
                    h4=ra["model"] if ra["cond"] == "h4" else None)
        a["source"] = "record"
        a["rec_fin"] = True
        a["rec"] = {"key": ra["key"], "source": ra["source"], "source_md5": ra.get("source_md5"), "try": ra.get("try"),
                    "n_tries": ra.get("n_tries"), "outcome": ra.get("outcome"), "started_at": ra.get("started_at"),
                    "ended_at": ra.get("ended_at"), "prompt_md5": ra.get("prompt_md5"), "arm": ra.get("arm"),
                    "post_source": (ra.get("post") or {}).get("source")}
        a["note"] = note_of(ra)
        arms.append((a, ra))
    n = max(1, len(arms))
    t0 = time.time()
    for i, (a, ra) in enumerate(arms):
        if stop and stop():
            a.update(status="stopped", why="止めました")
            set_prog(a, "stopped")
            continue
        a["status"] = "running"
        set_prog(a, "replay_read", t_start=time.time())
        until = t0 + total_sec * (i + 1) / n
        try:
            status, why, cells, dropped = cells_of(ra, d, A, H4)
            a.update(status=status, why=why, cells=cells, dropped=dropped)
            if (ra.get("r4") or {}).get("records"):
                a["h4_r4"] = {"fixed": H4.fixed_of(ra["r4"]["records"])}
            if status == "length" and ra["cond"] == "h4":
                a["cut"] = {"n": 1, "of": 1, "rows": []}
        except (Exception, SystemExit) as e:
            log(f"記録の腕で失敗 {type(e).__name__}")
            a.update(status="error", why=f"実験の記録を読めませんでした（{type(e).__name__}）")
        while time.time() < until and not (stop and stop()):
            time.sleep(0.2)
        a["sec"] = ra.get("elapsed_sec")
        a["orig_sec"] = ra.get("elapsed_sec")
        a["sec_from"] = "実験の記録（AI の答えを待った秒）"
        if ra["cond"] == "h4":
            a["h4_time"] = {"llm_sec": ra.get("elapsed_sec")}
        set_prog(a, "done")
