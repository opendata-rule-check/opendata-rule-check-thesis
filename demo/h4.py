"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
H = Path.home()
V4 = Path(__file__).resolve().parent / "harness-v4" / "parts-v4"
RF2 = Path(__file__).resolve().parent / "harness-v4" / "parts-v2" / "rule_fix_v2.py"
R4_PRE = V4 / "r4_pre.py"
FLAGS4 = V4 / "flags-v4-pre.json"
POST4 = Path(__file__).resolve().parent / "harness-v4" / "gate" / "post_v4.py"
PY = sys.executable

MODELS = {
    "g": {"sym": "G*", "model": "gemma4-e4b-base:q8_0", "port": "a", "label": "Gemma 4 E4B", "resident": 10.0},
    "c": {"sym": "C*", "model": "gemma4-e4b-lora-cv3-p4:q8_0", "port": "a", "label": "Gemma 4 E4B LoRA 版",
          "resident": 10.0},
    "q": {"sym": "Q*", "model": "qwen4:35b-a3b-q4_K_M", "port": "b", "label": "Qwen4-35B-A3B", "resident": 36.0,
          "num_predict": 34000, "deadline": 3600, "need_line": 31.0},
    "s": {"sym": "Sonnet", "model": "claude-sonnet-5-5", "port": None, "label": "Claude Sonnet 5.5"},
}
PROMPT = "L3P-r4-full"
CONDS = {"0": "L0", "4": "L3P-r4"}
PART_ROWS = 20
MARGIN_GIB = 4.0
PROMPT_LOCK = threading.Lock()
_MOD: dict = {}

def mods():
    ""
    if not _MOD:
        if str(V4) not in sys.path:
            sys.path.insert(0, str(V4))
        import rf229_smoke_v4 as w
        import full_v2
        _MOD.update(w=w, sp=w.sp, full_v2=full_v2)
    return _MOD

def md5_file(p: Path) -> str:
    try:
        return hashlib.md5(Path(p).read_bytes()).hexdigest()
    except OSError:
        return ""

def versions() -> dict:
    fs = {"rule_fix_v2.py": RF2, "r4_pre.py": R4_PRE, "flags-v4-pre.json": FLAGS4, "post_v4.py": POST4,
          "syn_plan_v4.py": V4 / "syn_plan_v4.py", "full_v4.py": V4 / "full_v4.py", "l3p-rules-v4.csv": V4 / "l3p-rules-v4.csv",
          "rf229_smoke_v4.py": V4 / "rf229_smoke_v4.py", "h4.py": Path(__file__)}
    return {k: md5_file(v)[:16] for k, v in fs.items()}

def research_chunk(d: dict) -> dict:
    ""
    sha = hashlib.sha256(json.dumps([d["columns"], d["rows"]], ensure_ascii=False).encode("utf-8")).hexdigest()
    lg = d.get("lg_code") or ""
    lg = lg if len(lg) == 6 and lg.isdigit() else "000000"
    z = hashlib.md5(b"dr1-demo").hexdigest()
    return {**d, "schema": "syn-chunk/1", "set": "S", "chunk_id": f"S-{sha[:12]}-01", "base_id": f"{lg}_{sha[:12]}",
            "base_sha256": sha, "lg_code": lg, "origin": "viol0", "n_errors": 0, "n_decoys": 0, "seed": 20261021,
            "generator_md5": z, "catalog_md5": z, "excluded_cells": [], "missing_items": [], "dropped_columns": [],
            "selection": "demo", "block": None}

def _jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []

def prepare(d: dict, work: Path) -> dict:
    ""
    work.mkdir(parents=True, exist_ok=True)
    rd = research_chunk({k: v for k, v in d.items() if k != "exp_chunk_id"})
    ch = work / "chunks.jsonl"
    ch.write_text(json.dumps(rd, ensure_ascii=False) + "\n", encoding="utf-8")
    t0 = time.time()
    r2 = subprocess.run([PY, "-B", str(RF2), "run", "--chunks", str(ch), "--out", str(work / "R2.rule_out.jsonl")],
                        capture_output=True, text=True, timeout=300)
    if r2.returncode != 0:
        raise RuntimeError(f"R v2 が止まりました（rc {r2.returncode}）")
    r4 = subprocess.run([PY, "-I", "-B", str(R4_PRE), "run", "--rule-out", str(work / "R2.rule_out.jsonl"), "--chunks", str(ch),
                         "--flags", str(FLAGS4), "--out", str(work / "R4.rule_out.jsonl")], capture_output=True, text=True, timeout=300)
    if r4.returncode != 0:
        raise RuntimeError(f"R v4 が止まりました（rc {r4.returncode}）")
    rows = _jsonl(work / "R4.rule_out.jsonl")
    sus = _jsonl(work / "R4.rule_out.suspect.jsonl")
    return {"rd": rd, "exp_id": d.get("exp_chunk_id"), "chunks": ch, "r4": work / "R4.rule_out.jsonl", "work": work, "sec": round(time.time() - t0, 2),
            "n_fixed": sum(1 for r in rows if r.get("value") is not None), "fixed": fixed_of(rows),
            "n_und": sum(1 for r in rows if r.get("value") is None), "n_sus": len(sus)}

def fixed_of(rows: list[dict]) -> list[list]:
    ""
    return [[r.get("row"), r.get("column")] for r in rows if r.get("value") is not None]

def split_rows(prep: dict, n: int = PART_ROWS) -> list[dict]:
    ""
    rd, exp = prep["rd"], prep.get("exp_id")
    if len(rd["rows"]) <= n and not exp:
        return [prep]
    r4, sus = _jsonl(prep["r4"]), _jsonl(prep["work"] / "R4.rule_out.suspect.jsonl")
    parts = []
    for i, s in enumerate(range(0, len(rd["rows"]), n), 1):
        nos = rd["row_nos"][s:s + n]
        cid = exp or f"{rd['chunk_id'].rsplit('-', 1)[0]}-{i:02d}"
        w = prep["work"] / f"part{i:02d}"
        w.mkdir(parents=True, exist_ok=True)
        for name, xs in (("R4.rule_out.jsonl", r4), ("R4.rule_out.suspect.jsonl", sus)):

            tmp = w / f".{name}.{threading.get_ident()}"
            tmp.write_text("".join(json.dumps({**x, "chunk_id": cid}, ensure_ascii=False) + "\n"
                                          for x in xs if x.get("row") in nos), encoding="utf-8")
            os.replace(tmp, w / name)
        parts.append({**prep, "rd": {**rd, "chunk_id": cid, "rows": rd["rows"][s:s + n], "row_nos": nos},
                      "r4": w / "R4.rule_out.jsonl", "work": w})
    return parts

def located(f) -> bool:
    ""
    try:
        return isinstance(f, dict) and isinstance(f.get("column"), str) and bool(f["column"].strip()) and int(f.get("row")) is not None
    except (TypeError, ValueError):
        return False

def answer_obj(raw) -> dict | None:
    ""
    o = content_obj(raw)
    fs = o.get("findings") if o else None
    if not isinstance(fs, list) or not all(isinstance(f, dict) for f in fs):
        return None
    ra = o.get("r_answers") if isinstance(o.get("r_answers"), list) else []
    return o if not fs or any(located(f) for f in [*fs, *ra]) else None

def merge_answers(raws: list) -> tuple[str | None, str]:
    ""
    if len(raws) == 1:
        if answer_obj(raws[0]) is None:
            return None, "AI の答えが読めませんでした"
        return (raws[0] if isinstance(raws[0], str) else json.dumps(raws[0], ensure_ascii=False)), ""
    out: dict = {"findings": [], "r_answers": []}
    for i, r in enumerate(raws, 1):
        o = answer_obj(r)
        if o is None:
            return None, f"{i} 番目の {PART_ROWS} 行の答えが読めませんでした"
        out["findings"] += o["findings"]
        out["r_answers"] += o.get("r_answers") if isinstance(o.get("r_answers"), list) else []
    return json.dumps(out, ensure_ascii=False), ""

def build(prep: dict, prompt: str = PROMPT) -> tuple[str, dict]:
    ""
    m = mods()
    sp, full_v2 = m["sp"], m["full_v2"]
    with PROMPT_LOCK:
        os.environ["RF229_R_OUT"] = str(prep["r4"])
        full_v2._R.clear()
        rd = prep["rd"]
        sp.register(rd)
        c = sp.hb_chunk(rd, sp.DEFAULT_SEED)
        text = sp.build_prompt(c, prompt)
        schema = sp.schema_for(c, prompt)
        full_v2._R.clear()
    return text, schema

def payload(key: str, text: str, schema: dict) -> dict:
    ""
    sp = mods()["sp"]
    mm = MODELS[key]
    model = mm["model"]
    fam = "qwen3.6:" if model.startswith("qwen4:") else model
    s = sp.sampling_for(fam)
    npred = int(mm.get("num_predict") or sp.hb.NUM_PREDICT)
    p = sp.client.native_chat_payload(model, text, s["temperature"], s["top_p"], npred, True)
    p["options"].update({k: s[k] for k in ("top_k", "min_p", "presence_penalty", "repeat_penalty")})
    p["options"]["num_ctx"] = sp.DEFAULT_NUM_CTX
    p["options"]["seed"] = sp.DEFAULT_SEED
    p["format"] = schema
    p["keep_alive"] = 0
    return p

def mem_gib() -> float | None:
    ""
    try:
        out = subprocess.run(["/usr/bin/vm_stat"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    ps = re.search(r"page size of (\d+) bytes", out)
    page = int(ps.group(1)) if ps else 16384
    def val(name):
        m = re.search(rf"^{re.escape(name)}:\s+(\d+)\.", out, re.M)
        return int(m.group(1)) if m else 0
    n = val("Pages free") + val("File-backed pages") + val("Pages purgeable")
    return round(n * page / 1073741824, 1)

def get_json(base: str, path: str, timeout: float = 5) -> dict | None:
    try:
        with urllib.request.urlopen(base + path, timeout=timeout) as r:
            o = json.loads(r.read().decode("utf-8"))
            return o if isinstance(o, dict) else None
    except (OSError, ValueError):
        return None

def loaded(base: str) -> list[str] | None:
    o = get_json(base, "/api/ps")
    if o is None or not isinstance(o.get("models"), list):
        return None
    return [m.get("name") for m in o["models"] if isinstance(m, dict)]

def installed(base: str) -> set | None:
    o = get_json(base, "/api/tags")
    if o is None or not isinstance(o.get("models"), list):
        return None
    return {m.get("name") for m in o["models"] if isinstance(m, dict)}

def content_obj(content) -> dict | None:
    if isinstance(content, dict):
        return content
    if not isinstance(content, str):
        return None
    t = content.rsplit("</think>", 1)[-1].strip()
    s, e = t.find("{"), t.rfind("}")
    if s == -1 or e <= s:
        return None
    try:
        o = json.loads(t[s:e + 1])
    except ValueError:
        return None
    return o if isinstance(o, dict) else None

def post(prep: dict, raw: str, tag: str) -> tuple[list[dict], dict]:
    ""
    work = prep["work"]
    lr = work / f"{tag}.L.runs.jsonl"
    lr.write_text(json.dumps({"spec": {"chunk_id": prep["rd"]["chunk_id"]}, "content": raw}, ensure_ascii=False) + "\n",
                  encoding="utf-8")
    stem = work / tag
    p = subprocess.run([PY, "-I", "-B", str(POST4), "--chunks", str(prep["chunks"]), "--rule-out", str(prep["r4"]),
                        "--l-runs", str(lr), "--out-stem", str(stem)], capture_output=True, text=True, timeout=300)
    if p.returncode != 0:
        raise RuntimeError(f"後の段が止まりました（rc {p.returncode}）")
    recs = _jsonl(Path(str(stem) + ".s53v4.jsonl"))
    cnt = {}
    cf = Path(str(stem) + ".s53v4.counts.json")
    if cf.exists():
        try:
            cnt = json.loads(cf.read_text(encoding="utf-8"))
        except ValueError:
            cnt = {}
    return recs, cnt

def to_cells(d: dict, recs: list[dict], content, reg_text) -> list[dict]:
    ""
    o = content_obj(content) or {}
    fmap, amap = {}, {}
    for f in o.get("findings") or []:
        if isinstance(f, dict):
            fmap.setdefault((f.get("row"), f.get("column")), f)
    for a in o.get("r_answers") or []:
        if isinstance(a, dict):
            amap.setdefault((a.get("row"), a.get("column")), a)
    cells = []
    for r in sorted(recs, key=lambda x: (x.get("row") or 0, d["columns"].index(x["column"]) if x.get("column") in d["columns"] else 0)):
        row, col = r.get("row"), r.get("column")
        if row not in d["row_nos"] or col not in d["columns"]:
            continue
        orig = d["rows"][d["row_nos"].index(row)][d["columns"].index(col)]
        fix = r.get("value")
        und = bool(r.get("undecided")) or fix is None
        code = str(r.get("tool_code") or "")
        f, a = fmap.get((row, col)), amap.get((row, col))
        if code.startswith("L3P") or (f is not None and not code):
            src = "AI"
            reasons = [x for x in (f"[{f.get('rule')}]" if f and f.get("rule") else "", str((f or {}).get("symptom") or ""),
                                    str((f or {}).get("cause") or "")) if x] or ["AI が決まりに反すると指した"]
        else:
            src = "R"
            reasons = [f"[{x}] {reg_text(x)}" for x in code.split(";") if x] if code else ["型の検査"]
            if a and a.get("answer"):
                reasons.append(f"AI の答え: {a.get('answer')}" + (f"（{a.get('fix')}）" if a.get("fix") else ""))
        cells.append({"row": row, "column": col, "value": orig, "fix": None if und else fix, "undecided": und,
                      "reasons": reasons, "from": src, "decision": str((f or {}).get("decision") or "")})
    return cells
