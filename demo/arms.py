"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import csv
import io
import json
import functools
import re
import sys
import threading
import time
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPTS = (Path(__file__).resolve().parent / "research" / "investigations"
           / "2026-10-21-synthetic-eval-design/scripts")
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import syn_plan as sp
import rule_fix as rf
import shape_arm as za
import combine as cb
import tool_checks as tc
import syn_cell as scell
import cell_plan
import h0_probe as h0
from conformance import checks
from conformance.schema_index import norm_exact
from h4 import PROMPT_LOCK

sc = cb.sc

CHECK_LOCK = threading.Lock()

def _one_by_one(fn):
    @functools.wraps(fn)
    def f(*a, **k):
        with CHECK_LOCK:
            return fn(*a, **k)
    return f

rf.profile_rows = _one_by_one(rf.profile_rows)
tc.inj._profile_rows = _one_by_one(tc.inj._profile_rows)
NUM_CTX = sp.DEFAULT_NUM_CTX
SEED = sp.DEFAULT_SEED
RULES = sp.load_l3p(sp.DEFAULT_L3P)
PROMPTS = ("L0", "L3R", "L3P")
MAX_ROWS, MAX_COLS = 300, 80
MAX_ROWS_OLD = 100

def num_predict() -> int:
    ""
    v = sp.hb.NUM_PREDICT
    if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
        raise SystemExit(f"[demo] hb_trial.NUM_PREDICT が正の整数でない: {v!r}")
    return v

def parse_csv(text: str) -> tuple[list[str], list[list[str]]]:
    text = text.lstrip("﻿")
    if not text.strip():
        raise ValueError("表が空です。")
    sample = text[:4096]
    delim = "\t" if sample.count("\t") > sample.count(",") else ","
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise ValueError("1 行目の列名と、1 行以上のデータが要ります。")
    hdr = [h.strip() for h in rows[0]]
    if len(hdr) > MAX_COLS:
        raise ValueError(f"列が多すぎます（{len(hdr)} 列。上限 {MAX_COLS}）。")
    body = rows[1:]
    if len(body) > MAX_ROWS:
        raise ValueError(f"この表は {len(body)} 行あります。点検できるのは {MAX_ROWS} 行までです。")
    w = len(hdr)
    return hdr, [(r + [""] * w)[:w] for r in body]

def wide_rows(text: str) -> list[list]:
    ""
    text = text.lstrip("\ufeff")
    sample = text[:4096]
    delim = "\t" if sample.count("\t") > sample.count(",") else ","
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    w = len(rows[0]) if rows else 0
    return [[i, r[w:]] for i, r in enumerate(rows[1:], 1) if any(c.strip() for c in r[w:])]

def families() -> list[dict]:
    return [{"id": f, "name": t.dataset_name} for f, t in sorted(rf.index().current.items())]

def guess_family(hdr: list[str]) -> str | None:
    names = {norm_exact(h) for h in hdr}
    best, score = None, 0
    for f, t in rf.index().current.items():
        s = sum(1 for it in t.items if norm_exact(it.name) in names)
        if s > score:
            best, score = f, s
    return best if score >= 3 else None

LG_OLD_COLS = ("市区町村コード", "都道府県コード又は市区町村コード", "都道府県コードまたは市区町村コード")

def guess_lg(hdr: list[str], body: list[list[str]]) -> str:
    if "全国地方公共団体コード" in hdr:
        j = hdr.index("全国地方公共団体コード")
        c = Counter(r[j].strip() for r in body if re.fullmatch(r"\d{6}", r[j].strip()))
        if c:
            return c.most_common(1)[0][0]
    elif col := next((n for n in LG_OLD_COLS if n in hdr), None):
        j = hdr.index(col)
        c = Counter(r[j].strip() for r in body if re.fullmatch(r"[0-9]{6}", r[j].strip()))
        if c:
            return c.most_common(1)[0][0]
    return ""

def make_chunk(csv_text: str, family: str | None) -> dict:
    hdr, body = parse_csv(csv_text or "")
    fam = family or guess_family(hdr)
    if not fam:
        raise ValueError("データの種類が分かりませんでした。「データの種類」で選んでください。")
    ix = rf.index()
    if fam not in ix.current:
        raise ValueError(f"知らないデータの種類です: {fam}")
    import hashlib
    h = hashlib.md5(json.dumps([hdr, body], ensure_ascii=False).encode()).hexdigest()
    return {"chunk_id": f"demo-{h[:12]}", "set": "demo", "block": None, "columns": hdr, "rows": body,
            "row_nos": list(range(1, len(body) + 1)), "row_start": 0, "lg_code": guess_lg(hdr, body),
            "family": fam, "book": ix.current[fam].book, "table_md5": h}

def cell_of(d: dict, row: int, col: str) -> str:
    return d["rows"][d["row_nos"].index(row)][d["columns"].index(col)]

RULE_JA = {
    "R2-LG-CODE-NAME": "全国地方公共団体コードと、地方公共団体名が合わない",
    "R2-TIME-12H": "時刻が 24 時間の書き方でない",
    "R2-TOTAL": "総人口が、男性と女性を足した数と合わない",
    "R2-ADDR-PREFIX": "所在地が、都道府県と市区町村の名から始まっていない",
    "R2-QMARK": "字が「?」に化けている",
    "R2-ADDR-HYPHEN": "番地の区切りの横線が、半角の「-」でない",
    "R2-SUSPECT-ADDR-HYPHEN": "番地の区切りの横線が、1 つのマスの中でそろっていない",
    "R2-SUSPECT-KANA": "同じ読み（カナ）に、違う名称が付いている",
    "R2-SUSPECT-LATLON": "緯度・経度が、ほかの行の場所から大きく離れている",
}

def reg_text(code: str) -> str:
    r = checks.REG.get(code)
    return r[4] if r else RULE_JA.get(code, code)

def arm_r(d: dict) -> tuple[dict, list[dict], dict]:
    ""
    t0 = time.time()
    res = rf.fix_chunk(d)
    outs = rf.rule_outs(d, res)
    cells = []
    for c in sorted(res.cells, key=lambda c: (c.i, c.j)):
        cells.append({"row": d["row_nos"][c.i], "column": d["columns"][c.j], "value": d["rows"][c.i][c.j],
                      "fix": c.value, "undecided": c.value is None,
                      "reasons": [f"[{x}] {reg_text(x)}" for x in c.codes], "note": c.reason or ""})
    rec = {"key": f"R|{d['chunk_id']}", "outcome": "ok", "syn": {"chunk_id": d["chunk_id"], "arm": "R"},
           "findings": [{"row": x["row"], "column": x["column"], "value": x["value"], "fix": x["fix"]} for x in cells]}
    return {"status": "ok", "sec": round(time.time() - t0, 2), "cells": cells}, outs, rec

_REFS: dict = {}

def load_plus_refs() -> dict:
    ""
    if not _REFS:
        import rule_plus as rp
        t0 = time.time()
        ref, lg_info, abr_loader, have = rp.load_refs()
        _REFS.update({"rp": rp, "ref": ref, "lg_info": lg_info, "abr_loader": abr_loader, "have": have,
                      "load_sec": round(time.time() - t0, 1)})
    return {"have": _REFS["have"], "load_sec": _REFS["load_sec"]}

def arm_rplus(d: dict, r_ans: dict) -> tuple[dict, dict]:
    ""
    load_plus_refs()
    rp = _REFS["rp"]
    t0 = time.time()
    lg = (lambda code: _REFS["lg_info"](code) or {}) if d.get("lg_code") else None
    flags, off = rp.chunk_flags(d, _REFS["ref"], lg, _REFS["abr_loader"] if d.get("lg_code") else None)
    by = {(c["row"], c["column"]): dict(c) for c in r_ans["cells"]}
    for f in flags:
        k = (f["row"], f["column"])
        if k not in by:
            by[k] = {"row": f["row"], "column": f["column"], "value": cell_of(d, *k), "fix": None, "undecided": True,
                     "reasons": [], "note": ""}
        by[k]["reasons"] = by[k]["reasons"] + [f"[段2 の検査 {f['check']}] {f['reason']}"]
    cells = [by[k] for k in sorted(by, key=lambda k: (k[0], d["columns"].index(k[1])))]
    rec = {"key": f"R+|{d['chunk_id']}", "outcome": "ok", "syn": {"chunk_id": d["chunk_id"], "arm": "R+"},
           "findings": [{"row": x["row"], "column": x["column"], "value": x["value"], "fix": x["fix"]} for x in cells]}
    return {"status": "ok", "sec": round(time.time() - t0, 2), "cells": cells, "off_table_flags": off}, rec

def arm_z(d: dict) -> tuple[dict, dict]:
    t0 = time.time()
    fs = za.flag_chunk(d)
    cells = [{"row": f["row"], "column": f["column"], "value": f["value"], "fix": None, "undecided": True,
              "reasons": ["列の中で多数の形と違う（形の外れ）"], "note": ""} for f in fs]
    rec = {"key": f"Z|{d['chunk_id']}", "outcome": "ok", "syn": {"chunk_id": d["chunk_id"], "arm": "Z"}, "findings": fs}
    return {"status": "ok", "sec": round(time.time() - t0, 2), "cells": cells}, rec

def l_prompt(d: dict, prompt: str) -> tuple[str, dict]:
    ""
    if prompt not in PROMPTS:
        raise ValueError(f"知らない条件: {prompt}")
    with PROMPT_LOCK:
        sp.register(d)
        c = sp.hb_chunk(d, SEED)
        return sp.build_prompt(c, prompt, RULES), sp.schema_for(c, prompt, RULES)

def think_value(model: str, think: str, candidates: dict):
    ""
    if think == "off":
        return False
    return candidates[model]

def ollama_payload(model: str, text: str, schema: dict, think) -> dict:
    s = sp.sampling_for(model)
    p = sp.client.native_chat_payload(model, text, s["temperature"], s["top_p"], num_predict(), think)
    p["options"].update({k: s[k] for k in ("top_k", "min_p", "presence_penalty", "repeat_penalty")})
    p["options"]["num_ctx"] = NUM_CTX
    p["options"]["seed"] = SEED
    p["format"] = schema
    p["keep_alive"] = 0
    return p

SHAPE_MSG = "モデルの答えの形が読めませんでした"
LENGTH_MSG = "途中で切れた（出力の上限 {n:,}）＝結果なし"

def read_llm_answer(content, done_reason: str | None, d: dict) -> dict:
    ""
    if done_reason == "length":
        return {"status": "length", "why": LENGTH_MSG.format(n=num_predict()), "findings_raw": None, "cells": []}
    try:
        obj = json.loads(content) if isinstance(content, str) else content
    except ValueError:
        return {"status": "bad_shape", "why": f"{SHAPE_MSG}（本文が JSON でない）", "findings_raw": None, "cells": []}
    if not isinstance(obj, dict):
        return {"status": "bad_shape", "why": f"{SHAPE_MSG}（本文が JSON の object でない）", "findings_raw": None, "cells": []}
    fs = obj.get("findings")
    if not isinstance(fs, list):
        return {"status": "bad_shape", "why": f"{SHAPE_MSG}（findings が配列でない）", "findings_raw": None, "cells": []}
    if any(not isinstance(f, dict) for f in fs):
        return {"status": "bad_shape", "why": f"{SHAPE_MSG}（指摘が object でない）", "findings_raw": None, "cells": []}
    for f in fs:
        if not isinstance(f.get("column"), str) or any(k in f and not isinstance(f[k], (str, type(None)))
                                                         for k in ("value", "rule", "symptom", "cause", "decision")) \
                or ("candidates" in f and not isinstance(f["candidates"], list)):
            return {"status": "bad_shape", "why": f"{SHAPE_MSG}（指摘の欄の型が違う）", "findings_raw": None, "cells": []}
    if fs and all(f.get("row") is None for f in fs):
        return {"status": "bad_shape", "why": f"{SHAPE_MSG}（どの指摘にも行が無い）", "findings_raw": None, "cells": []}
    safe = fs
    try:
        kept, drop, _ = sc.filter_findings(safe, d)
    except Exception as e:
        return {"status": "bad_shape", "why": f"{SHAPE_MSG}（{type(e).__name__}）", "findings_raw": None, "cells": []}
    cells = []
    for (row, col), f in sorted(kept.items(), key=lambda kv: (kv[0][0], d["columns"].index(kv[0][1]))):
        fix = sc.proposed_fix(f)
        rule = f.get("rule") if isinstance(f.get("rule"), str) else ""
        cand = [str(x) for x in f.get("candidates")] if isinstance(f.get("candidates"), list) else []
        cells.append({"row": row, "column": col, "value": cell_of(d, row, col), "fix": fix, "undecided": fix is None,
                      "reasons": [x for x in (f"[{rule}]" if rule else "", str(f.get("symptom") or ""),
                                              str(f.get("cause") or "")) if x],
                      "candidates": cand, "decision": str(f.get("decision") or "")})
    n_drop = sum(drop.values()) + (len(fs) - len(safe))
    return {"status": "ok", "why": "", "findings_raw": safe, "cells": cells, "dropped": n_drop}

def l_record(d: dict, label: str, raw: list | None, model: str, prompt: str, think) -> dict:
    return {"key": label, "outcome": "ok" if raw is not None else "unparsed", "findings": raw,
            "syn": {"chunk_id": d["chunk_id"], "arm": "L", "model": model, "prompt": prompt, "think": str(think)}}

def _cells_view(d: dict, cells: dict, base: dict[tuple, dict]) -> list[dict]:
    out = []
    for (row, col), v in sorted(cells.items(), key=lambda kv: (kv[0][0], d["columns"].index(kv[0][1]))):
        b = base.get((row, col)) or {}
        out.append({"row": row, "column": col, "value": cell_of(d, row, col), "fix": v, "undecided": v is None,
                    "reasons": b.get("reasons", []), "from": b.get("from", "")})
    return out

def _base(*answers: tuple[str, dict]) -> dict[tuple, dict]:
    base: dict[tuple, dict] = {}
    for name, ans in answers:
        for c in ans.get("cells", []):
            k = (c["row"], c["column"])
            b = base.setdefault(k, {"reasons": [], "from": []})
            b["reasons"] += [f"{name}: {r}" for r in c.get("reasons", [])]
            b["from"].append(name)
    for b in base.values():
        b["from"] = "・".join(b["from"])
    return base

def combo_union_inter(d: dict, r_rec: dict, r_ans: dict, l_rec: dict, l_ans: dict, l_name: str) -> dict:
    R, L = cb.Source(r_rec, d, "R"), cb.Source(l_rec, d, l_name)
    base = _base(("R", r_ans), (l_name, l_ans))
    return {"R∪L": _cells_view(d, cb.op_union(R, L), base), "R∩L": _cells_view(d, cb.op_inter(R, L), base)}

def _check_one(d: dict, n: dict, td: str) -> dict:
    ""
    import copy
    from types import SimpleNamespace
    inj = tc.inj
    c = SimpleNamespace(chunk_id=d["chunk_id"], columns=d["columns"], lg_code=d["lg_code"], family=d["family"],
                        book=d["book"])
    i, j = d["row_nos"].index(n["row"]), d["columns"].index(n["column"])
    rows = [list(r) for r in d["rows"]]
    rows[i][j] = n["value"]
    _, f1, _ = inj._profile_rows(c, rows, td)
    r2 = copy.deepcopy(rows)
    r2[i][j] = ""
    _, f2, _ = inj._profile_rows(c, r2, td)
    c1, c2 = inj._counts(f1), inj._counts(f2)
    codes = sorted({f"{k[0]}:{k[2]}" for k, m in c1.items() if k[2] in inj.FLAG_LEVELS and c2.get(k, 0) < m})
    return {**n, "violates": bool(codes), "codes": codes}

def combo_lr(d: dict, l_rec: dict, l_ans: dict, l_name: str) -> tuple[list[dict], dict]:
    ""
    import tempfile
    L = cb.Source(l_rec, d, l_name)
    need = cb.need_checks([d], [l_rec])
    with tempfile.TemporaryDirectory(prefix="demo_lr_") as td:
        chk = cb.read_checks([_check_one(d, n, td) for n in need]) if need else {}
    cells, n = cb.op_lr(d, L, chk)
    return _cells_view(d, cells, _base((l_name, l_ans))), n

def rl_items(d: dict, r_outs: list[dict], max_cells: int) -> tuple[list[dict], int]:
    ""
    und = [ro for ro in r_outs if ro.get("undecided")]
    items = [scell.make_item(d, ro, "L3P", RULES) for ro in und[:max_cells]]
    return items, max(0, len(und) - max_cells)

def rl_question(item: dict) -> tuple[str, dict]:
    return scell.prompt(item), cell_plan.schema(item)

def rl_read(item: dict, content, done_reason: str | None) -> dict:
    ""
    base = {"syn": {"chunk_id": item["chunk_id"], "row": item["row"], "column": item["column"]}}
    if done_reason == "length":
        return {**base, "outcome": "length"}
    try:
        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        choice = h0.parse_choice(text)
        fix = scell.parse_fix(text)
    except Exception:
        return {**base, "outcome": "unparsed"}
    if choice is None:
        return {**base, "outcome": "unparsed"}
    return {**base, "outcome": "ok", "choice": choice, "fix": fix}

def combo_rl(d: dict, r_rec: dict, r_ans: dict, cell_recs: list[dict], l_name: str) -> tuple[list[dict], dict]:
    R = cb.Source(r_rec, d, "R")
    ans = cb.read_cell_answers(cell_recs)
    cells, n = cb.op_rl(R, ans, d["chunk_id"])
    base = _base(("R", r_ans))
    for (cid, row, col), (ok, v, kind) in ans.items():
        if (row, col) in base:
            base[(row, col)]["reasons"].append(f"{l_name}（1 セルの問い）: {kind}" + (f"→{v}" if v else ""))
    return _cells_view(d, cells, base), n

def combo_majority(d: dict, l_recs: list[tuple[str, dict]], answers: list[tuple[str, dict]]) -> list[dict]:
    Ls = [cb.Source(rec, d, name) for name, rec in l_recs]
    return _cells_view(d, cb.op_majority(Ls), _base(*answers))
