#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "v1"))
import score as s2

VERSION = "score-c0/7"

V1_MD5 = {"score.py": "090b3be3e85c207b4e9d15d285810304"}
NAN = float("nan")
EPS = 1e-12
ALPHA = 0.05
FLOOR_K = 9
CORNERS = (("a", "keep"), ("a", "drop"), ("b", "keep"), ("b", "drop"))
EXCL_REASONS = ("fixed", "stage2-flag", "pre-existing")
RC_STOP, RC_GAP = 2, 8
FAMILIES = ("primary", "secondary", "estimate", "sensitivity", "claim")

class Stop(Exception):
    def __init__(self, msg: str, rc: int = RC_STOP):
        super().__init__(msg)
        self.rc = rc

def read_jsonl(p) -> list[dict]:
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]

def dumps(d) -> str:
    return json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def write_jsonl(p, items) -> str:
    text = "".join(dumps(x) + "\n" for x in items)
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(text, encoding="utf-8")
    return hashlib.md5(text.encode("utf-8")).hexdigest()

def hash_file(p, algo: str = "md5") -> str:
    h = hashlib.new(algo)
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def seed_str(seed: int) -> str:
    ""
    h = f"{int(seed):016x}"
    return "-".join(h[i:i + 4] for i in range(0, len(h), 4))

def master_seed_of(v) -> int:
    ""
    if isinstance(v, bool):
        raise Stop("master_seed は整数か 16 進の字")
    if isinstance(v, str):
        t = v.strip().lower().replace("-", "")
        t = t[2:] if t.startswith("0x") else t
        if not re.fullmatch(r"[0-9a-f]{1,16}", t):
            raise Stop("master_seed の 16 進の字が読めない")
        v = int(t, 16)
    v = int(v)
    if v == 0:
        raise Stop("master_seed が仮の 0 のまま（凍結の補いの値に置き換える）")
    return v

def sub_seed(master: int, *parts) -> int:
    ""
    h = hashlib.sha256("|".join(str(p) for p in (master, *parts)).encode("utf-8")).hexdigest()
    return int(h[:16], 16) & ((1 << 63) - 1)

def content_obj(content) -> dict | None:
    ""
    if not isinstance(content, str):
        return None
    t = content.rsplit("</think>", 1)[-1].strip()
    s, e = t.find("{"), t.rfind("}")
    if s == -1 or e <= s:
        return None
    try:
        o = json.loads(t[s:e + 1])
    except json.JSONDecodeError:
        return None
    return o if isinstance(o, dict) else None

def parse_findings(content) -> list[dict] | None:
    ""
    o = content_obj(content)
    f = o.get("findings") if o is not None else None
    return [x for x in f if isinstance(x, dict)] if isinstance(f, list) else None

def settle_view(rec: dict) -> dict:
    ""
    if not isinstance(rec.get("findings"), list) and isinstance(rec.get("content"), str):
        return dict(rec, findings=parse_findings(rec["content"]), _from_content=True)
    return rec

def normalize_record(rec: dict, tally: Counter) -> dict:
    ""
    tally["runs"] += 1
    oc = rec.get("outcome", "ok")
    has_f = isinstance(rec.get("findings"), list)
    if rec.get("_from_content"):
        rec = {k: v for k, v in rec.items() if k != "_from_content"}
        tally["from_content"] += 1
    elif isinstance(rec.get("content"), str):
        got = parse_findings(rec["content"])
        if has_f:
            if got is None or len(got) != sum(isinstance(x, dict) for x in rec["findings"]):
                tally["field_content_mismatch"] += 1
        else:
            rec = dict(rec, findings=got)
            tally["from_content"] += 1
    if oc != "ok":
        tally["unmeasured_outcome"] += 1
    elif not isinstance(rec.get("findings"), list):
        tally["unreadable"] += 1
    return rec

_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?:\D|$))")

def norm_fix(v) -> str:
    ""
    t = unicodedata.normalize("NFKC", str(v)).strip()
    return _THOUSANDS.sub("", t)

def candidates_of(f: dict | None) -> list[str]:
    if not f:
        return []
    out = []
    if f.get("fix") is not None:
        out.append(str(f["fix"]))
    c = f.get("candidates")
    if isinstance(c, list):
        out += [str(x) for x in c if isinstance(x, (str, int, float)) and not isinstance(x, bool)]
    return out

def cond_meta(arm: dict, chunk: dict) -> dict:
    return {"chunk_id": chunk["chunk_id"], "set": chunk["set"], "block": chunk.get("block"),
            "model": arm.get("model", "-"), "arm": arm["arm"], "prompt": arm.get("prompt", "-"),
            "think": arm.get("think", "-"), "lora": arm.get("lora", "-"), "role": arm.get("role", "main")}

def ruleout_map(rows: list[dict]) -> dict[tuple, dict]:
    ""
    by: dict[tuple, list] = defaultdict(list)
    for r in rows:
        by[(r["chunk_id"], int(r["row"]), r["column"])].append(r)
    out = {}
    for k, rs in by.items():
        vals = sorted({r["value"] for r in rs if not r.get("undecided") and r.get("value") is not None})
        out[k] = {"value": vals[0] if len(vals) == 1 else None, "tool_code": rs[0].get("tool_code", ""),
                  "conflict": len(vals) > 1}
    return out

def r_answers_of(obj: dict | None) -> dict[tuple, str] | None:
    ""
    if obj is None or not isinstance(obj.get("r_answers"), list):
        return None
    kinds = {"直す": "fix", "決められない": "undecided", "誤りではない": "not_error"}
    out = {}
    for x in obj["r_answers"]:
        if not isinstance(x, dict):
            continue
        try:
            k = (int(x.get("row")), x.get("column"))
        except (TypeError, ValueError):
            continue
        kind = kinds.get(x.get("answer") or "")
        if kind == "fix" and not (isinstance(x.get("fix"), str) and x.get("fix")):
            kind = "undecided"
        out.setdefault(k, kind or "unknown")
    return out

SUSPECT_RULES = {
    "answered": ("fix", "undecided"),
    "noterr": ("fix", "undecided", "none"),
    "all": ("fix", "undecided", "none", "not_error"),
}
UNREADABLE_RULES = ("llm_zero", "arm_zero")

def allin_runs(arm: dict, chunks: dict, tally: Counter) -> list[dict]:
    ""
    rule = arm.get("suspect_rule")
    if rule not in SUSPECT_RULES:
        raise Stop(f"全部入りの腕 {arm.get('name')} の suspect_rule は {'／'.join(SUSPECT_RULES)}（凍結で決める）")
    urule = arm.get("unreadable_rule", "llm_zero")
    if urule not in UNREADABLE_RULES:
        raise Stop(f"全部入りの腕 {arm.get('name')} の unreadable_rule は {'／'.join(UNREADABLE_RULES)}")
    files = arm.get("s53_files") or {}
    src_file = files.get("all") or arm.get("s53_out")
    if not src_file:
        raise Stop(f"全部入りの腕 {arm.get('name')}: s53 の all の出力（s53_files.all）が要る")
    s53 = defaultdict(list)
    for r in read_jsonl(src_file):
        s53[r["chunk_id"]].append(r)
    mode_cells = None
    if files.get(rule):
        mode_cells = defaultdict(set)
        for r in read_jsonl(files[rule]):
            mode_cells[r["chunk_id"]].add((int(r["row"]), r["column"]))
    R = ruleout_map(read_jsonl(arm["r_rule_out"]))
    sus = {(s["chunk_id"], int(s["row"]), s["column"]) for s in read_jsonl(arm["suspects"])} if arm.get("suspects") else set()
    llm = {}
    for rec in s2.final_records([settle_view(x) for p in arm["llm_runs"] for x in read_jsonl(p)]):
        cid = (rec.get("spec") or {}).get("chunk_id") or (rec.get("syn") or {}).get("chunk_id") or rec.get("chunk_id")
        if cid in llm:
            raise Stop(f"全部入りの LLM の記録が同じ塊に 2 本: {cid}")
        llm[cid] = rec
    keep_ans = SUSPECT_RULES[rule]
    out = []
    for cid in sorted(set(s53) | set(llm)):
        if cid not in chunks:
            raise Stop(f"全部入りの記録の塊が塊の一覧に無い: {cid}")
        ch = chunks[cid]
        rec = llm.get(cid)
        tally["runs"] += 1
        obj = content_obj(rec.get("content")) if rec else None
        ok_llm = bool(rec) and rec.get("outcome", "ok") == "ok" and obj is not None
        ra = r_answers_of(obj) if ok_llm else None
        fb = obj.get("findings") if ok_llm else None
        srcs = ["L"] if not ok_llm else ([] if ra is not None else ["L-a"]) + ([] if isinstance(fb, list) else ["L-b"])
        if srcs:
            tally["unreadable"] += 1
            tally["unreadable_" + "_".join(srcs)] += 1
        kept_b, _drop, _miss = s2.filter_findings([x for x in fb if isinstance(x, dict)] if isinstance(fb, list) else [], ch)
        fs = []
        for r in s53.get(cid, []):
            k = (int(r["row"]), r["column"])
            gk = (cid, *k)
            if gk in R and R[gk]["value"] is not None:
                src = "R_fixed"
            elif gk in R:
                src = "R_undecided:" + ((ra or {}).get(k) or "none")
            elif gk in sus:
                ans = (ra or {}).get(k) or "none"
                ans = "none" if ans == "unknown" else ans
                src = "suspect:" + ans
                if ans not in keep_ans:
                    tally[f"suspect_dropped_{ans}"] += 1
                    continue
            elif r.get("tool_code") == arm.get("b_code", "L3P-r2"):
                src = "b"
                if k not in kept_b:
                    tally["b_dropped_by_stage2_filter"] += 1
                    continue
            else:
                tally["anomaly_unknown_source"] += 1
                src = "unknown"
            f = {"row": k[0], "column": k[1], "fix": r.get("value") if not r.get("undecided") else None, "src": src}
            if src == "b":
                f["candidates"] = (kept_b[k].get("candidates") if isinstance(kept_b[k].get("candidates"), list) else [])
                f["decision"] = kept_b[k].get("decision")
            fs.append(f)
        for gk in R:
            if gk[0] == cid and not any((int(r["row"]), r["column"]) == gk[1:] for r in s53.get(cid, [])):
                tally["anomaly_R_row_missing_in_s53"] += 1
        if mode_cells is not None:
            theirs = mode_cells.get(cid, set())
            mine_rs = {(x["row"], x["column"]) for x in fs if x["src"] != "b"}
            their_rs = {k for k in theirs if (cid, *k) in R or (cid, *k) in sus}
            mine_b = {(x["row"], x["column"]) for x in fs if x["src"] == "b"}
            if mine_rs != their_rs or not mine_b <= (theirs - their_rs):
                tally["s53_mode_mismatch"] += 1
        if srcs and urule == "arm_zero":
            fs = []
        meta = cond_meta(arm, ch)
        run = {"key": f"{arm['name']}|{cid}", "outcome": "ok", "findings": fs, "syn": meta}
        if srcs:
            run["unmeasured_sources"] = srcs
        if rec and rec.get("unsettled"):
            run["unsettled"] = rec["unsettled"]
        out.append(run)
    return out

def ruleout_runs(arm: dict, chunks: dict, tally: Counter) -> list[dict]:
    ""
    rows = read_jsonl(arm["rule_out"])
    R = ruleout_map(read_jsonl(arm["r_rule_out"])) if arm.get("r_rule_out") else {}
    mp = ruleout_map(rows)
    for k in mp:
        if k[0] not in chunks:
            raise Stop(f"rule_out の塊が塊の一覧に無い: {k[0]}")
    by = defaultdict(list)
    for (cid, row, col), v in sorted(mp.items(), key=lambda x: str(x[0])):
        src = "R_fixed" if (cid, row, col) in R and R[(cid, row, col)]["value"] is not None else (
            "R" if arm["arm"] == "R" else "LLM")
        by[cid].append({"row": row, "column": col, "fix": v["value"], "src": src})
    out = []
    for cid in sorted(arm.get("chunk_ids") or chunks):
        tally["runs"] += 1
        out.append({"key": f"{arm['name']}|{cid}", "outcome": "ok", "findings": by.get(cid, []),
                    "syn": cond_meta(arm, chunks[cid])})
    return out

def llm_runs(arm: dict, chunks: dict, tally: Counter) -> list[dict]:
    ""
    raw = [x for p in arm["runs"] for x in read_jsonl(p)]
    sel = arm.get("select") or {}
    if sel:
        raw = [x for x in raw if all(s2.run_meta(x).get(k) == v for k, v in sel.items())]
        if not raw:
            raise Stop(f"select に合う記録が 0: {arm.get('name')}")
    recs = s2.final_records([settle_view(x) for x in raw])
    out = []
    for rec in recs:
        rec = normalize_record(rec, tally)
        cid = (rec.get("spec") or {}).get("chunk_id") or (rec.get("syn") or {}).get("chunk_id") or rec.get("chunk_id")
        if cid not in chunks:
            raise Stop(f"記録の塊が塊の一覧に無い: {cid}")
        out.append(dict(rec, syn=cond_meta(arm, chunks[cid])))
    return out

def augment(rows: list[dict], rec: dict, chunk: dict, answers: list[dict]) -> list[dict]:
    ""
    ok, _ = s2.measured(rec)
    kept, _d, _m = s2.filter_findings(rec.get("findings") if ok else [], chunk)
    ans = {(a["row"], a["column"]): a for a in answers}
    for r in rows:
        if r["row_type"] != "cell":
            continue
        k = (r["row"], r["column"])
        f = kept.get(k) if r["pointed"] else None
        r["src"] = (f or {}).get("src", "")
        r["fix_out"] = r["pointed"] and r["fix"] is not None
        a = ans.get(k) if r["error_id"] else None
        if a is not None and a["is_error"] and a["form"] in ("value", "set") and r["pointed"]:
            allowed = [str(x) for x in a["allowed"]]
            abst = f is not None and f.get("decision") in s2.ABSTAIN_DECISIONS
            cands = [] if abst else candidates_of(f)
            r["fix_any_ok"] = bool(r["fix_ok"]) or any(c in allowed for c in cands)
            r["fix_norm_ok"] = r["fix"] is not None and norm_fix(r["fix"]) in {norm_fix(x) for x in allowed}
        else:
            r["fix_any_ok"] = r["fix_norm_ok"] = None
    return rows

SHOWN_KEYS = ("row_nos", "columns", "rows")

def check_shown(chunks_l: list[dict], shown_rows: list[dict]) -> set:
    ""
    mine = {c["chunk_id"]: c for c in chunks_l}
    seen: dict = {}
    for s in shown_rows:
        cid = s.get("chunk_id")
        if cid not in mine:
            raise Stop(f"見せた塊が C0 の塊の一覧に無い: {cid}")
        view = [s.get(k) for k in SHOWN_KEYS]
        if cid in seen:
            if seen[cid] != view:
                raise Stop(f"見せた塊の同じ id に違う中身が 2 つ: {cid}")
            continue
        for k, v in zip(SHOWN_KEYS, view):
            if v != mine[cid].get(k):
                raise Stop(f"見せた塊と C0 の塊が {k} で違う: {cid}（X-input-spec §1: 行の番号・列・セルの字を替えない）")
        seen[cid] = view
    if not seen:
        raise Stop("見せた塊の file が空")
    return set(seen)

EIN_BUNDLE_SET = "Tp"
EIN_SELECTIONS = ("primary", "second-table")
EIN_LAYERS = ("E1", "E2", "E3", "E4")

def ein_adapt(chunks_l: list[dict], answers: list[dict], manifest: dict) -> tuple[list[dict], list[dict]]:
    ""
    sel = {m["chunk_id"]: m.get("selection") for m in manifest.get("chunks") or []}
    lay = manifest.get("ein_layers") or {}
    out_c = []
    for c in chunks_l:
        cid = c["chunk_id"]
        if c.get("set") != EIN_BUNDLE_SET:
            raise Stop(f"E-in の塊の set が {EIN_BUNDLE_SET} でない: {cid}")
        if sel.get(cid) not in EIN_SELECTIONS:
            raise Stop(f"manifest の chunks に塊の selection が無い・字が違う: {cid}")
        if "selection" in c and c["selection"] != sel[cid]:
            raise Stop(f"塊の selection が manifest と違う: {cid}")
        if lay.get(cid) not in EIN_LAYERS:
            raise Stop(f"manifest の ein_layers に塊の層が無い・字が違う: {cid}")
        out_c.append(dict(c, set="Ein", set_in_bundle=c["set"], selection=sel[cid], ein_layer=lay[cid]))
    ids = {c["chunk_id"] for c in out_c}
    if len(ids) != len(out_c):
        raise Stop("E-in の塊の id が重なる")
    if set(sel) != ids or set(lay) != ids:
        raise Stop("manifest の塊と塊の一覧が違う（別の束の manifest？）")
    out_a = []
    for a in answers:
        if a.get("chunk_id") not in ids or a.get("set") != EIN_BUNDLE_SET:
            raise Stop(f"E-in の答えの塊・set が塊の一覧と合わない: {a.get('chunk_id')}")
        out_a.append(dict(a, set="Ein"))
    return out_c, out_a

def refuse_blank_meta(chunks_l) -> None:
    ""
    if any(c.get("eout_meta") == "blank" for c in chunks_l):
        raise Stop("eout_meta＝blank の塊は machine_check の入力だけ（採点・数えに渡すと団体の lg が空になる）。主の eout-adapt の塊を渡す")

def blank_view(classes: dict, blank: dict, chunk_by: dict) -> dict:
    ""
    bad = sorted({k[0] for k in blank if (chunk_by.get(k[0]) or {}).get("set") != "Eout"})
    if bad:
        raise Stop(f"--classes-blank に E-out でない塊のセルがある（{len(bad)} 塊）。E-out の塊だけの分けを渡す")
    view = {k: v for k, v in classes.items() if (chunk_by.get(k[0]) or {}).get("set") != "Eout"}
    view.update(blank)
    return view

def score_arms(chunks_l: list[dict], answers: list[dict], arms: list[dict], shown: set | None = None) -> tuple[list[dict], dict]:
    ""
    refuse_blank_meta(chunks_l)
    chunks = {c["chunk_id"]: c for c in chunks_l}
    shown_sets = {chunks[c]["set"] for c in shown} if shown else set()
    by_a = defaultdict(list)
    for a in answers:
        by_a[a["chunk_id"]].append(a)
    rows, tallies, seen = [], {}, set()
    for arm in arms:
        t = Counter()
        kind = arm.get("kind")
        if kind == "llm":
            runs = llm_runs(arm, chunks, t)
        elif kind == "allin":
            runs = allin_runs(arm, chunks, t)
        elif kind == "ruleout":
            runs = ruleout_runs(arm, chunks, t)
        else:
            raise Stop(f"腕の種類は llm／allin／ruleout: {arm.get('name')} {kind}")
        if shown and kind in ("llm", "allin"):
            lack = {s2.run_meta(r)["chunk_id"] for r in runs} - shown
            lack = {c for c in lack if chunks[c]["set"] in shown_sets}
            if lack:
                raise Stop(f"腕 {arm.get('name')}: LLM の記録の在る塊が見せた塊に無い（{len(lack)}）")
        for rec in runs:
            meta = s2.run_meta(rec)
            k = (s2.condition_key(meta), meta["chunk_id"])
            if k in seen:
                raise Stop(f"同じ条件で同じ塊の記録が 2 本: {k}")
            seen.add(k)
            ch = chunks[meta["chunk_id"]]
            rs = s2.score_run(rec, ch, by_a[meta["chunk_id"]], {})
            for r in rs:
                r["arm_name"] = arm["name"]
            rows += augment(rs, rec, ch, by_a[meta["chunk_id"]])
        tallies[arm["name"]] = dict(sorted(t.items()))
    return rows, tallies

EOUT_META = ("main", "blank")
EOUT_BLANK_NOTE = ("感度・空の分け: E-out の塊の lg_code・family・book を空にして（回す側の R と同じ手がかり）回し直した machine_check の"
                   "分けで、L・U の端を数え直した（点・区間・補正しない p だけ・札・族・主張・床に入れない・model は呼ばない）")

def eout_adapt(input_dir: Path, answer_dir: Path, meta: str = "main") -> tuple[list[dict], list[dict]]:
    ""
    if meta not in EOUT_META:
        raise Stop(f"--eout-meta は {EOUT_META} のどれか")
    with open(answer_dir / "chunk-source.csv", encoding="utf-8", newline="") as f:
        src = {r["chunk_id"]: r for r in csv.DictReader(f)}
    chunks = []
    with open(answer_dir / "answers.csv", encoding="utf-8", newline="") as f:
        ans_rows = list(csv.DictReader(f))
    per = Counter()
    for r in ans_rows:
        per[(r["chunk_id"], r["decoy"] == "True")] += 1
    for cid in sorted(src):
        with open(input_dir / "chunks" / f"{cid}.csv", encoding="utf-8", newline="") as f:
            text = f.read()
        if text.startswith("\ufeff"):
            raise Stop(f"E-out の塊の csv が BOM で始まる: {cid}（X も回さない）")
        rd = list(csv.reader(text.splitlines(keepends=True)))
        if not rd:
            raise Stop(f"E-out の塊の csv が空: {cid}")
        hdr, body = rd[0], rd[1:]
        if not body:
            raise Stop(f"E-out の塊の csv の本体が 0 行（見出しだけ）: {cid}（X も回さない）")
        if any(len(r) != len(hdr) for r in body):
            raise Stop(f"E-out の塊の csv に列の数が見出しと違う行（空の行を含む）が在る: {cid}（X も回さない）")
        s = src[cid]
        chunks.append({"set": "Eout", "chunk_id": cid, "base_id": cid, "lg_code": s["lg"],
                       "family": s.get("current_sheet") or s.get("dataset", ""), "book": s.get("book", ""),
                       "origin": "E-out", "row_nos": list(range(1, len(body) + 1)), "columns": hdr, "rows": body,
                       "n_errors": per[(cid, False)], "n_decoys": per[(cid, True)], "excluded_cells": [],
                       "missing_items": [], "block": 0, "partition": None, "version": s.get("version", "")})
        if meta == "blank":
            chunks[-1].update(lg_code="", family="", book="", eout_meta="blank")
    answers = []
    for r in ans_rows:
        dec, l4 = r["decoy"] == "True", r["l4"] == "True"
        form = "abstain" if l4 else r["form"]
        answers.append({"set": "Eout", "chunk_id": r["chunk_id"], "error_id": f"{r['chunk_id']}:{r['row']}:{r['column']}",
                        "row": int(r["row"]), "column": r["column"], "original": r["orig_value"],
                        "injected": r["input_value"], "type_id": r["func"], "in_catalog": False, "kind": r["kind"],
                        "layer": None, "level": "", "category": r["part"], "form": form,
                        "allowed": [] if l4 else json.loads(r["allowed"]), "rule_ids": [], "is_error": not dec,
                        "unseen": None, "version": r.get("version", "")})
    return chunks, answers

def load_classes(p) -> dict[tuple, dict]:
    return {(k["chunk_id"], int(k["row"]), k["column"]): k for k in read_jsonl(p)}

def p1_codes(p1_map: dict | None, versions) -> set:
    ""
    out = set()
    for v in versions or ():
        for codes in ((p1_map or {}).get(v) or {}).values():
            out |= set(codes)
    return out

def cell_class(k: dict, p1: bool, same_codes: set) -> str:
    ""
    m = k["cls_main"]
    if not p1 or m != "a":
        return m
    if "indep" in k:
        return "a" if [x for x in k["indep"] if x not in same_codes] else "c"
    if same_codes:
        raise Stop("照らしの分けに indep が無いので、R v2 の対応表を当てられない（machine_check の出力を渡す）")
    return k["cls_p1"]

def pointers(rows: list[dict]) -> dict[tuple, set]:
    ""
    out = defaultdict(set)
    for r in rows:
        if r["row_type"] == "cell" and r["pointed"] and not r["error_id"] and r["excluded_reason"] not in EXCL_REASONS:
            out[(r["chunk_id"], int(r["row"]), r["column"])].add(r["cond"])
    return out

def excluded_cells(ptr: dict, classes: dict, variant: tuple, a: str, b: str | None, p1: bool, same_codes: set) -> set:
    ""
    out = set()
    for key, by in ptr.items():
        if a not in by and (b is None or b not in by):
            continue
        if key not in classes:
            raise Stop("照らしの分けの無い指されたセルがある（machine_check を同じ採点の行で回し直す）")
        c = cell_class(classes[key], p1, same_codes)
        if c == "a":
            out.add(key)
        elif c == "c":
            if variant[0] == "U":
                out.add(key)
            elif variant[0] == "corner":
                ina, inb = a in by, (b in by) if b is not None else False
                me, other = (ina, inb) if variant[1] == "a" else (inb, ina)
                if (me and not other) or (me and other and variant[2] == "drop"):
                    out.add(key)
    return out

KEYS = ("tp", "fp", "fn", "hc", "hc_any", "hc_norm", "hc_abst", "fix_ok", "fix_n", "fixhit_n", "abstain_ok",
        "made_value", "abstain_n", "decoy_hit", "decoy_n", "fo_n", "fo_ok", "tp_R", "hc_R", "tp_L", "hc_L",
        "chunks", "unmeasured", "normal_chunks", "normal_alarm")

def zero() -> dict:
    return dict.fromkeys(KEYS, 0)

def add(x: dict, y: dict) -> dict:
    return {k: x[k] + y[k] for k in KEYS}

def chunk_counts(rows: list[dict], excl: set, conds, drop_err=frozenset()) -> dict[str, dict[str, dict]]:
    ""
    conds = set(conds)
    out: dict = defaultdict(dict)
    for r in rows:
        if r["row_type"] != "run" or r["cond"] not in conds:
            continue
        if r["chunk_id"] in out[r["cond"]]:
            raise Stop(f"同じ条件で同じ塊の run の行が 2 つ: {r['cond']} {r['chunk_id']}")
        c = zero()
        c["chunks"] = 1
        c["unmeasured"] = int(bool(r["unmeasured"]))
        if r["n_errors"] == 0:
            c["normal_chunks"] = 1
        out[r["cond"]][r["chunk_id"]] = {"lg": r["lg_code"], "block": r.get("block"), "unsettled": r.get("unsettled"),
                                         "c": c, "alarm": False}
    for r in rows:
        if r["row_type"] != "cell" or r["cond"] not in conds:
            continue
        slot = out[r["cond"]].get(r["chunk_id"])
        if slot is None:
            continue
        c = slot["c"]
        if r["error_id"] and r["error_id"] in drop_err:
            continue
        if r["error_id"]:
            if r["is_error"]:
                if r["pointed"]:
                    c["tp"] += 1
                    good = bool(r["fix_ok"]) if r["form"] in ("value", "set") else bool(r["abstain_ok"])
                    c["hc"] += good
                    c["hc_any"] += bool(r["fix_any_ok"]) if r["form"] in ("value", "set") else good
                    c["hc_norm"] += bool(r["fix_norm_ok"]) if r["form"] in ("value", "set") else good
                    c["hc_abst"] += good or r["fix"] is None
                    side = "R" if r.get("src") in ("R_fixed", "R") else "L"
                    c["tp_" + side] += 1
                    c["hc_" + side] += good
                    if r["fix_out"]:
                        c["fo_n"] += 1
                        c["fo_ok"] += bool(r["fix_ok"]) if r["form"] in ("value", "set") else 0
                else:
                    c["fn"] += 1
                if r["form"] in ("value", "set"):
                    c["fix_n"] += 1
                    c["fix_ok"] += bool(r["fix_ok"])
                    c["fixhit_n"] += bool(r["pointed"])
                elif r["form"] == "abstain":
                    c["abstain_n"] += 1
                    c["abstain_ok"] += bool(r["abstain_ok"])
                    c["made_value"] += bool(r["made_value"])
            else:
                c["decoy_n"] += 1
                if r["pointed"]:
                    c["decoy_hit"] += 1
                    c["fp"] += 1
                    slot["alarm"] = True
                    c["fo_n"] += bool(r["fix_out"])
        else:
            if r["excluded_reason"] in EXCL_REASONS or (r["chunk_id"], int(r["row"]), r["column"]) in excl:
                continue
            c["fp"] += 1
            slot["alarm"] = True
            c["fo_n"] += bool(r["fix_out"])
    for m in out.values():
        for slot in m.values():
            slot["c"]["normal_alarm"] = int(slot["c"]["normal_chunks"] == 1 and slot["alarm"])
    return out

def _div(a, b) -> float:
    return a / b if b else NAN

def _f(n, tp, fp, fn) -> float:
    d = 2 * tp + fp + fn
    return NAN if d == 0 else 2 * n / d

METRICS = {
    "det_f1": (lambda c: _f(c["tp"], c["tp"], c["fp"], c["fn"]), ("tp", "fp", "fn")),
    "comp_f1": (lambda c: _f(c["hc"], c["tp"], c["fp"], c["fn"]), ("hc", "tp", "fp", "fn")),
    "comp_f1_any": (lambda c: _f(c["hc_any"], c["tp"], c["fp"], c["fn"]), ("hc_any", "tp", "fp", "fn")),
    "comp_f1_norm": (lambda c: _f(c["hc_norm"], c["tp"], c["fp"], c["fn"]), ("hc_norm", "tp", "fp", "fn")),
    "comp_f1_abst": (lambda c: _f(c["hc_abst"], c["tp"], c["fp"], c["fn"]), ("hc_abst", "tp", "fp", "fn")),
    "precision": (lambda c: _div(c["tp"], c["tp"] + c["fp"]), ("tp", "fp")),
    "recall": (lambda c: _div(c["tp"], c["tp"] + c["fn"]), ("tp", "fn")),
    "q": (lambda c: _div(c["hc"], c["tp"]), ("hc", "tp")),
    "q_r": (lambda c: _div(c["hc_R"], c["tp_R"]), ("hc_R", "tp_R")),
    "q_l": (lambda c: _div(c["hc_L"], c["tp_L"]), ("hc_L", "tp_L")),
    "e2e": (lambda c: _div(c["fix_ok"], c["fix_n"]), ("fix_ok", "fix_n")),
    "hitfix": (lambda c: _div(c["fix_ok"], c["fixhit_n"]), ("fix_ok", "fixhit_n")),
    "fixprec": (lambda c: _div(c["fo_ok"], c["fo_n"]), ("fo_ok", "fo_n")),
    "made_value": (lambda c: _div(c["made_value"], c["abstain_n"]), ("made_value", "abstain_n")),
    "abstain_rate": (lambda c: _div(c["abstain_ok"], c["abstain_n"]), ("abstain_ok", "abstain_n")),
    "decoy_rate": (lambda c: _div(c["decoy_hit"], c["decoy_n"]), ("decoy_hit", "decoy_n")),
    "normal_alarm_rate": (lambda c: _div(c["normal_alarm"], c["normal_chunks"]), ("normal_alarm", "normal_chunks")),
}
REVIEW_DEP = {"det_f1", "comp_f1", "comp_f1_any", "comp_f1_norm", "comp_f1_abst", "precision", "fixprec",
              "normal_alarm_rate"}
PROPORTIONS = {"made_value": ("made_value", "abstain_n"), "decoy_rate": ("decoy_hit", "decoy_n"),
               "abstain_rate": ("abstain_ok", "abstain_n"), "e2e": ("fix_ok", "fix_n")}

def total(xs) -> dict:
    t = zero()
    for x in xs:
        t = add(t, x)
    return t

def perm_test(ua, ub, metric: str, n_perm: int, seed: int) -> dict:
    fn, keys = METRICS[metric]
    nk, n_u = len(keys), len(ua)
    if n_u == 0 or len(ub) != n_u:
        raise Stop("団体の数が 0 か、2 条件で違う")
    sa, sb = total(ua), total(ub)
    obs = fn(sa) - fn(sb)
    d = [tuple(ub[g][k] - ua[g][k] for k in keys) for g in range(n_u)]
    base = tuple(sa[k] for k in keys)
    tot = tuple(sa[k] + sb[k] for k in keys)
    kdiff = sum(1 for x in d if any(x))

    def stat(mask) -> float:
        acc = list(base)
        for g in mask:
            for i in range(nk):
                acc[i] += d[g][i]
        ca = dict(zero(), **dict(zip(keys, acc)))
        cb = dict(zero(), **dict(zip(keys, [t - x for t, x in zip(tot, acc)])))
        return fn(ca) - fn(cb)

    if math.isnan(obs):
        return {"stat": NAN, "p": NAN, "k_units_diff": kdiff, "method": "定まらない（量が 0/0）", "n_units": n_u}
    k = n_nan = 0
    if (1 << n_u) <= n_perm:
        n = 1 << n_u
        for m in range(n):
            s = stat(g for g in range(n_u) if (m >> g) & 1)
            if math.isnan(s):
                n_nan += 1
            elif abs(s) >= abs(obs) - EPS:
                k += 1
        p, method = k / n, f"団体ごとの入れ替え・両側・全部の 2^{n_u} 通り（正確）"
    else:
        rng = random.Random(seed)
        n = n_perm
        for _ in range(n):
            bits = rng.getrandbits(n_u)
            s = stat(g for g in range(n_u) if (bits >> g) & 1)
            if math.isnan(s):
                n_nan += 1
            elif abs(s) >= abs(obs) - EPS:
                k += 1
        p, method = (k + 1) / (n + 1), f"団体ごとの入れ替え・両側・{n} 回・p＝(k＋1)/({n}＋1)・種 {seed_str(seed)}"
    return {"stat": obs, "p": p, "n_perm": n, "n_nan": n_nan, "k_units_diff": kdiff, "method": method,
            "n_units": n_u, "seed": seed_str(seed)}

def _sd1(xs) -> float:
    if len(xs) < 2:
        return NAN
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))

def studentized_perm_test(ua, ub, metric: str, n_perm: int, n_inner: int, seed: int, boot_seed: int) -> dict:
    ""
    fn0, keys = METRICS[metric]
    n_u, nk = len(ua), len(keys)
    if n_u == 0 or len(ub) != n_u:
        raise Stop("団体の数が 0 か、2 条件で違う")
    fn = lambda vals: fn0(dict(zero(), **dict(zip(keys, vals))))
    va = [tuple(u[k] for k in keys) for u in ua]
    vb = [tuple(u[k] for k in keys) for u in ub]
    obs = fn0(total(ua)) - fn0(total(ub))
    brng = random.Random(boot_seed)
    weights = []
    for _ in range(n_inner):
        w = [0] * n_u
        for _ in range(n_u):
            w[brng.randrange(n_u)] += 1
        weights.append(w)
    exact = (1 << n_u) <= n_perm
    if exact:
        n = 1 << n_u
        masks = (tuple(g for g in range(n_u) if (m >> g) & 1) for m in range(n))
    else:
        n = n_perm
        rng = random.Random(seed)
        masks = (tuple(g for g in range(n_u) if (bits >> g) & 1) for bits in (rng.getrandbits(n_u) for _ in range(n)))
    d = [tuple(vb[g][j] - va[g][j] for j in range(nk)) for g in range(n_u)]
    base = [sum(v[j] for v in va) for j in range(nk)]
    tot = [base[j] + sum(v[j] for v in vb) for j in range(nk)]
    n_r = len(weights)
    wa = [sum(w[g] * va[g][j] for g in range(n_u)) for w in weights for j in range(nk)]
    wt = [sum(w[g] * (va[g][j] + vb[g][j]) for g in range(n_u)) for w in weights for j in range(nk)]
    wd = [[w[g] * d[g][j] for w in weights for j in range(nk)] for g in range(n_u)]

    def t_of(mask) -> float:
        acc, accw = list(base), wa
        for g in mask:
            dg = d[g]
            acc = [acc[j] + dg[j] for j in range(nk)]
            accw = [x + y for x, y in zip(accw, wd[g])]
        dp = fn(acc) - fn([tot[j] - acc[j] for j in range(nk)])
        ds = []
        for r in range(n_r):
            a = accw[r * nk:(r + 1) * nk]
            x = fn(a) - fn([t - y for t, y in zip(wt[r * nk:(r + 1) * nk], a)])
            if not math.isnan(x):
                ds.append(x)
        se = _sd1(ds)
        return dp / se if se > 0 and not math.isnan(dp) else NAN

    t_obs = t_of(())
    ts = [t_of(m) for m in masks]
    out = {"stat": obs, "t": t_obs, "n_perm": n, "n_inner": n_inner, "n_units": n_u,
           "seed": seed_str(seed), "boot_seed": seed_str(boot_seed)}
    if math.isnan(t_obs):
        return dict(out, p=NAN, k=None, n_nan=None, method="studentized permutation・定まらない（観測の差の SD が 0 か定まらない）")
    k = sum(1 for t in ts if not math.isnan(t) and abs(t) >= abs(t_obs) - EPS)
    p = k / n if exact else (k + 1) / (n + 1)
    how = f"全部の 2^{n_u} 通り（正確）" if exact else f"{n} 回・p＝(k＋1)/({n}＋1)"
    return dict(out, p=p, k=k, n_nan=sum(1 for t in ts if math.isnan(t)),
                method=f"studentized permutation（団体ごとの入れ替え・差を団体の bootstrap {n_inner} 回の SD で割る）・両側・{how}")

def quantile(xs, q) -> float:
    if not xs:
        return NAN
    s = sorted(xs)
    pos = (len(s) - 1) * q
    lo = math.floor(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)

def boot_ci(ua, ub, metric: str, n_boot: int, seed: int, levels=(0.95,)) -> dict:
    fn, keys = METRICS[metric]
    n_u, nk = len(ua), len(keys)
    if n_u == 0 or (ub is not None and len(ub) != n_u):
        raise Stop("団体の数が 0 か、2 条件で違う")
    est = fn(total(ua)) - (fn(total(ub)) if ub is not None else 0.0)
    va = [tuple(u[k] for k in keys) for u in ua]
    vb = [tuple(u[k] for k in keys) for u in ub] if ub is not None else None
    rng = random.Random(seed)
    vals, n_nan = [], 0
    for _ in range(n_boot):
        idx = [rng.randrange(n_u) for _ in range(n_u)]
        acc_a, acc_b = [0] * nk, [0] * nk
        for i in idx:
            for j in range(nk):
                acc_a[j] += va[i][j]
            if vb is not None:
                for j in range(nk):
                    acc_b[j] += vb[i][j]
        v = fn(dict(zero(), **dict(zip(keys, acc_a)))) - (
            fn(dict(zero(), **dict(zip(keys, acc_b)))) if vb is not None else 0.0)
        if math.isnan(v):
            n_nan += 1
        else:
            vals.append(v)
    out = {"est": est, "n_boot": n_boot, "n_nan": n_nan, "seed": seed_str(seed), "n_units": n_u,
           "method": f"団体の bootstrap・百分位（線形補間）・{n_boot} 回・種 {seed_str(seed)}"}
    for lv in levels:
        a = (1 - lv) / 2
        out[f"ci{lv:g}"] = [quantile(vals, a), quantile(vals, 1 - a)]
    return out

def holm(pv: dict, alpha=ALPHA) -> dict:
    items = sorted(pv.items(), key=lambda kv: (kv[1], kv[0]))
    m, run, out = len(items), 0.0, {}
    for i, (k, p) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        out[k] = {"p_adj": run, "reject": run <= alpha + EPS, "method": f"Holm（m＝{m}・α＝{alpha}）"}
    return out

def bh(pv: dict, alpha=ALPHA, c_m: float = 1.0, name="Benjamini–Hochberg") -> dict:
    items = sorted(pv.items(), key=lambda kv: (kv[1], kv[0]))
    m = len(items)
    q, run = [0.0] * m, math.inf
    for i in range(m - 1, -1, -1):
        run = min(run, c_m * m * items[i][1] / (i + 1))
        q[i] = min(1.0, run)
    return {k: {"p_adj": q[i], "reject": q[i] <= alpha + EPS, "method": f"{name}（m＝{m}・α＝{alpha}）"}
            for i, (k, _) in enumerate(items)}

def by(pv: dict, alpha=ALPHA) -> dict:
    m = len(pv)
    return bh(pv, alpha, sum(1.0 / i for i in range(1, m + 1)), "Benjamini–Yekutieli（感度）")

def _z(conf: float) -> float:
    from statistics import NormalDist
    return NormalDist().inv_cdf(1 - (1 - conf) / 2)

def wilson(x: int, n: int, conf=0.95) -> tuple[float, float]:
    if n <= 0:
        return (NAN, NAN)
    z = _z(conf)
    ph = x / n
    den = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / den
    h = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / den
    return (0.0 if x == 0 else max(0.0, c - h), 1.0 if x == n else min(1.0, c + h))

def binom_cdf(x: int, n: int, p: float) -> float:
    if x < 0:
        return 0.0
    if x >= n:
        return 1.0
    if p <= 0:
        return 1.0
    if p >= 1:
        return 0.0
    return min(1.0, sum(math.exp(math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1)
                                 + j * math.log(p) + (n - j) * math.log1p(-p)) for j in range(x + 1)))

def cp_upper(x: int, n: int, alpha=ALPHA) -> float:
    ""
    if n <= 0:
        return NAN
    if x >= n:
        return 1.0
    if x == 0:
        return 1 - alpha ** (1 / n)
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if binom_cdf(x, n, mid) > alpha:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2

def side(x) -> int:
    if x is None:
        return 0
    if isinstance(x, (list, tuple)):
        if len(x) != 2 or any(v is None or (isinstance(v, float) and math.isnan(v)) for v in x):
            return 0
        return 1 if x[0] > 0 else (-1 if x[1] < 0 else 0)
    if isinstance(x, float) and math.isnan(x):
        return 0
    return 1 if x > 0 else (-1 if x < 0 else 0)

def complete_blocks(rows: list[dict], chunks: list[dict], cond: str, set_name: str) -> set:
    ""
    want = defaultdict(set)
    for c in chunks:
        if c["set"] == set_name:
            want[c.get("block")].add(c["chunk_id"])
    have, bad = set(), set()
    for r in rows:
        if r["row_type"] == "run" and r["cond"] == cond and r.get("set") == set_name:
            (bad if r.get("unsettled") else have).add(r["chunk_id"])
    return {b for b, cs in want.items() if cs <= have and not (cs & bad)}

def units(cc: dict, a: str, b: str | None, chunk_ids: set, unmeasured: str = "zero") -> tuple[list, list, list | None]:
    ""
    by_u: dict = {}
    for cid in sorted(chunk_ids):
        sa = cc[a][cid]
        sb = cc[b][cid] if b is not None else None
        if unmeasured == "drop" and (sa["c"]["unmeasured"] or (sb is not None and sb["c"]["unmeasured"])):
            continue
        u = sa["lg"]
        if sb is not None and sb["lg"] != u:
            raise Stop(f"同じ塊の団体が条件で違う: {cid}")
        x = by_u.setdefault(u, [zero(), zero()])
        by_u[u] = [add(x[0], sa["c"]), add(x[1], sb["c"]) if sb is not None else x[1]]
    names = sorted(by_u)
    return names, [by_u[u][0] for u in names], ([by_u[u][1] for u in names] if b is not None else None)

def scope_chunks(rows, chunks, cc_any: dict, comp: dict) -> tuple[set, dict]:
    ""
    st, a, b = comp["set"], comp["a"], comp.get("b")
    arms = [x for x in (a, b) if x is not None]
    info = {}
    if comp.get("unit_rule", "block") == "chunk":
        in_set = {c["chunk_id"] for c in chunks if c["set"] == st}
        sets = [{cid for cid, s in cc_any.get(x, {}).items() if not s["unsettled"] and cid in in_set} for x in arms]
        ids = set.intersection(*sets) if sets else set()
        info["rule"] = "両方の腕が確定した塊（E-out・F-11）"
        return ids, info
    bl = set.intersection(*[complete_blocks(rows, chunks, x, st) for x in arms]) if arms else set()
    ids = {c["chunk_id"] for c in chunks if c["set"] == st and c.get("block") in bl}
    for x in arms:
        lack = ids - set(cc_any.get(x, {}))
        if lack:
            raise Stop(f"比べ {comp['id']}: 数える区画の塊が腕 {x} に無い（{len(lack)}）", RC_GAP)
    info.update(rule="2 つの腕が両方済んだ区画（§6-4 の 2）", blocks=sorted(bl, key=str),
                excluded_blocks=sorted({c.get("block") for c in chunks if c["set"] == st} - bl, key=str))
    return ids, info

def where_filter(ids: set, chunk_by: dict, where) -> set:
    ""
    if not isinstance(where, dict) or not where or not all(isinstance(v, list) and v for v in where.values()):
        raise Stop("chunks_where は {欄: [値, …]}（空でない）")
    out = set()
    for cid in ids:
        c = chunk_by[cid]
        miss = [k for k in where if k not in c]
        if miss:
            raise Stop(f"塊 {cid} に欄 {miss} が無い（E-in は ein-adapt・E-out は eout-adapt の後の塊を渡す）")
        if all(c[k] in v for k, v in where.items()):
            out.add(cid)
    return out

def check_sens_map(main: dict | None, sens: dict | None) -> None:
    ""
    if sens is None:
        return
    if main is None:
        raise Stop("守りの感度の表だけが渡された（--p1-map は 主 感度 の順に 2 つ）")
    for v, m in main.items():
        for k, codes in (m or {}).items():
            if not set(codes) <= set(((sens.get(v) or {}).get(k)) or []):
                raise Stop(f"守りの感度の表が主の表の道を含まない: {v} {k}")

def load_marks(p) -> set:
    ""
    out = set()
    for x in Path(p).read_text(encoding="utf-8").splitlines():
        x = x.strip()
        if not x or x.startswith("#"):
            continue
        out.add(json.loads(x)["error_id"] if x.startswith("{") else x)
    return out

COST_RULE = ("§3-1 の C（費用の重み・推定・判定に使わない・凍結の補い F-5 (9)）: 得点＝(総合の当たり − a·誤報 − b·誤った直し − c·見逃し)"
             "／入れた誤り（tp＋fn）。誤った直し＝値を出して外した当たり（L4 で値を出した物を含む）＝tp − hc_abst。L4 でない控えは 0。"
             "L・U の両端。格子の点ごとに点と順位（同点は同じ順位）だけで、区間・p は出さない（検定ではない）。数える塊は、格子に挙げた"
             "腕の全部が済んだ区画の交わり。腕は外さない: 挙げた腕のうち 1 つでも済んだ区画が 0（記録が無い腕を含む）なら、その格子は"
             "「計算しない」と名乗り、腕を減らして数え直さない。交わりが 1 区画でも在ればその交わりで数え、区画の数を添える。"
             "require_complete の腕（Q* の 2 腕）のどれかが済んだ区画 0 なら、その格子は出さない")
COST_STATE = {"done": "計算した", "arm0": "計算しない（済んだ区画が 0 の腕がある・腕は外さない）",
              "none": "計算しない（交わりの区画が 0）", "req0": "出さない（require_complete の腕に済んだ区画が 0）"}
COST_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,11}$")

def cost_entries(cs) -> list[dict]:
    ""
    ents = [cs] if isinstance(cs, dict) else list(cs)
    if not ents or not all(isinstance(e, dict) for e in ents):
        raise Stop("cost は格子の dict か、dict の list")
    ids = [e.get("id") for e in ents]
    if not all(isinstance(i, str) and COST_ID_RE.match(i) for i in ids) or len(set(ids)) != len(ids):
        raise Stop("cost の id は英字で始まる 12 字までで、重ならないこと")
    for e in ents:
        lab = e.get("label") or ""
        if not isinstance(lab, str) or len(lab) > 16 or any(ch in lab for ch in "\t\n:"):
            raise Stop(f"cost {e['id']} の label は 16 字までの字（タブ・改行・: を含まない）")
    return ents

def cost_state_name(o: dict) -> str:
    s = COST_STATE[o["state"]]
    return f"{s}（{o['label']}）" if o["state"] == "done" and o.get("label") else s

def cost_score(t: dict, a: float, b: float, c: float) -> float:
    n = t["tp"] + t["fn"]
    return NAN if n == 0 else (t["hc"] - a * t["fp"] - b * (t["tp"] - t["hc_abst"]) - c * t["fn"]) / n

def rank_desc(scores: dict) -> dict:
    ""
    ok = {k: v for k, v in scores.items() if not math.isnan(v)}
    return {k: (1 + sum(1 for w in ok.values() if w > ok[k] + EPS)) if k in ok else None for k in scores}

def cost_grid(rows, chunks, classes, cs: dict, roles, p1_map, ptr, known) -> dict:
    st = cs.get("set", "Ein")
    if cs.get("scope", "common") != "common":
        raise Stop("cost の scope は common だけ")
    A, B, c = [float(x) for x in cs.get("a") or ()], [float(x) for x in cs.get("b") or ()], float(cs.get("c", 1))
    if not A or not B or not cs.get("arms"):
        raise Stop("cost には a・b の格子と arms が要る")
    if len({f"{x:g}" for x in A}) != len(A) or len({f"{x:g}" for x in B}) != len(B):
        raise Stop(f"cost {cs.get('id')} の a・b の格子に重なる値（格子の名が重なり黙って上書きになる）")
    spec_arms = []
    for x in cs["arms"]:
        x = x if isinstance(x, dict) else {"a": x}
        spec_arms.append((x["a"], (roles or {}).get(x["a"], x["a"]), list(x.get("r_versions") or [])))
    names = [r for r, _, _ in spec_arms]
    if len(set(names)) != len(names) or len({k for _, k, _ in spec_arms}) != len(names):
        raise Stop(f"cost {cs['id']} の腕が重なる（同じ名か同じ条件の鍵）")
    req = list(cs.get("require_complete") or [])
    if set(req) - set(names):
        raise Stop(f"cost {cs['id']} の require_complete に arms に無い腕: {sorted(set(req) - set(names))}")

    blocks_of = {r: (complete_blocks(rows, chunks, k, st) if k in known else set()) for r, k, _ in spec_arms}
    out = {"id": cs["id"], "label": cs.get("label") or "", "rule": COST_RULE, "set": st, "c": c, "a_grid": A, "b_grid": B,
           "arms": names, "require_complete": req, "missing": [r for r, k, _ in spec_arms if k not in known],
           "no_complete_block": [r for r in names if not blocks_of[r]], "blocks": [], "n_blocks": 0, "grid": {}}
    if any(not blocks_of[r] for r in req):
        out["state"] = "req0"
        return out
    if out["no_complete_block"]:
        out["state"] = "arm0"
        return out
    bl = set.intersection(*[blocks_of[r] for r in names])
    ids = {ch["chunk_id"] for ch in chunks if ch["set"] == st and ch.get("block") in bl}
    if not ids:
        out["state"] = "none"
        return out
    out["blocks"], out["n_blocks"] = sorted(bl, key=str), len(bl)
    tot = {}
    for r, k, vers in spec_arms:
        for end in ("L", "U"):
            ex = excluded_cells(ptr, classes, (end,), k, None, bool(vers), p1_codes(p1_map, vers))
            cc = chunk_counts(rows, ex, [k])[k]
            if ids - set(cc):
                raise Stop(f"cost: 数える区画の塊が腕 {r} に無い", RC_GAP)
            tot[(r, end)] = total(cc[cid]["c"] for cid in ids)
    for a in A:
        for b in B:
            g = {}
            for end in ("L", "U"):
                sc = {r: cost_score(tot[(r, end)], a, b, c) for r in names}
                rk = rank_desc(sc)
                g[end] = {r: {"score": sc[r], "rank": rk[r]} for r in sc}
            out["grid"][f"a{a:g}_b{b:g}"] = g
    out["state"] = "done"
    return out

def end_result(cc, comp, ids, metric, n_perm, n_boot, seed, fam_level, sb_inner=None) -> dict:
    unm = comp.get("unmeasured", "zero")
    if unm not in ("zero", "drop"):
        raise Stop(f"比べ {comp['id']} の unmeasured は zero／drop")
    names, ua, ub = units(cc, comp["a"], comp.get("b"), ids, unm)
    if not names:
        return {"error": "団体が 0", "n_units": 0}
    sd = sub_seed(seed, comp["id"])
    levels = (0.95,) + ((fam_level,) if fam_level else ())
    bt = boot_ci(ua, ub, metric, n_boot, sub_seed(sd, "boot"), levels)
    fn = METRICS[metric][0]
    res = {"metric": metric, "a_value": fn(total(ua)), "n_units": len(names), "n_chunks": len(ids),
           "est": bt["est"], "ci95": bt["ci0.95"], "boot_nan": bt["n_nan"], "boot_method": bt["method"]}
    if fam_level:
        res["ci_fam"] = bt[f"ci{fam_level:g}"]
    if ub is None and metric in PROPORTIONS:
        xk, nk = PROPORTIONS[metric]
        t = total(ua)
        if all(u[nk] <= 1 for u in ua):
            res["wilson95"] = list(wilson(t[xk], t[nk]))
            res["prop_ci_rule"] = "1 団体に 1 つ＝Wilson（ci95 は団体の bootstrap）"
        else:
            res["prop_ci_rule"] = "1 団体に 2 つ以上＝団体の bootstrap（ci95）"
        if t[xk] == 0 and t[nk] > 0:
            res["cp_upper95_one_sided"] = cp_upper(0, t[nk])
    if ub is not None and comp["family"] == "estimate":
        res.update(b_value=fn(total(ub)), p_note="推定だけ＝p を出さない")
        return res
    if ub is not None:
        pt = perm_test(ua, ub, metric, n_perm, sub_seed(sd, "perm"))
        res.update(b_value=fn(total(ub)), p=pt["p"], p_method=pt["method"], perm_nan=pt.get("n_nan", 0),
                   k_units_diff=pt["k_units_diff"])
        if sb_inner and comp["family"] == "primary":
            sb = studentized_perm_test(ua, ub, metric, n_perm, sb_inner, sub_seed(sd, "perm"), sub_seed(sd, "studentized"))
            res["sB"] = {k: sb[k] for k in ("t", "p", "k", "n_nan", "n_perm", "n_inner", "seed", "boot_seed", "method")}
    return res

def run_compare(rows, chunks, classes, spec, roles=None, p1_map=None, p1_map_sens=None, marks=None,
                classes_blank=None) -> dict:
    ""
    check_sens_map(p1_map, p1_map_sens)
    refuse_blank_meta(chunks)
    marks = marks or {}
    chunk_by = {c["chunk_id"]: c for c in chunks}
    cls_blank = blank_view(classes, classes_blank, chunk_by) if classes_blank is not None else None
    sets_present = {c["set"] for c in chunks}
    allow_absent = bool(spec.get("allow_absent_sets"))
    err_in_rows = {r["error_id"] for r in rows if r["row_type"] == "cell" and r["error_id"]}
    for nm, m in marks.items():
        if m and not (m & err_in_rows):
            raise Stop(f"答えの印 {nm} が採点の行の答えに 1 つも当たらない（別の束の file？）")
    seed = master_seed_of(spec["master_seed"])
    n_perm, n_boot = int(spec.get("n_perm", 10000)), int(spec.get("n_boot", 10000))
    sens = list(spec.get("sensitivity") or [])
    if set(sens) - {"sB"}:
        raise Stop(f"spec の sensitivity は sB だけ（ほかの感度は比べの欄で書く）: {sens}")
    sb_inner = int(spec.get("n_inner", 200)) if "sB" in sens else None
    comps = [dict(c) for c in spec["comparisons"]]
    claims_spec = [dict(c) for c in spec.get("claims") or []]
    comps += claim_comparisons(claims_spec, {c["id"] for c in comps})
    for c in comps:
        for s in ("a", "b"):
            if c.get(s) is not None and roles and c[s] in roles:
                c[s + "_role"], c[s] = c[s], roles[c[s]]
    seen_claim, claim_alias, kept = {}, {}, []
    for c in comps:
        if c["family"] == "claim":
            k = (c["claim"], c["b"])
            if k in seen_claim:
                claim_alias[c["id"]] = seen_claim[k]
                continue
            seen_claim[k] = c["id"]
        kept.append(c)
    comps = kept
    m_primary = sum(c["family"] == "primary" for c in comps)
    fam_level = 1 - ALPHA / m_primary if m_primary else None
    ptr = pointers(rows)
    known = {r["cond"] for r in rows if r["row_type"] == "run"}
    out = {"version": VERSION, "seed": seed_str(seed), "n_perm": n_perm, "n_boot": n_boot, "m_primary": m_primary,
           "family_level": fam_level, "results": {},
           "answer_marks": {nm: {"n": len(m), "in_rows": len(m & err_in_rows)} for nm, m in marks.items()}}
    for comp in comps:
        res = {"id": comp["id"], "family": comp["family"], "a": comp["a"], "b": comp.get("b"),
               "metric": comp["metric"], "set": comp["set"]}
        res.update({k: comp[k] for k in ("a_role", "b_role", "label", "of") if k in comp})
        if comp["family"] not in FAMILIES:
            raise Stop(f"比べ {comp['id']} の family は {FAMILIES} のどれか")
        if comp.get("fixed_p1"):
            res.update(p_in=1.0, tag="作れない（p＝1 で族に残す）", why=comp["fixed_p1"])
            out["results"][comp["id"]] = res
            continue
        drop = frozenset()
        if comp.get("drop_answers"):
            nm = comp["drop_answers"]
            if nm not in marks:
                if comp["family"] in ("estimate", "sensitivity"):
                    res.update(skipped=f"答えの印 {nm} の file が無い（--answer-marks {nm}=FILE）")
                    out["results"][comp["id"]] = res
                    continue
                raise Stop(f"比べ {comp['id']}: 答えの印 {nm} の file が無い")
            drop = frozenset(marks[nm])
            res["drop_answers"] = nm
        miss = [x for x in (comp["a"], comp.get("b")) if x is not None and x not in known]
        if miss:
            if comp["family"] in ("estimate", "sensitivity"):
                res.update(skipped=f"腕が無い: {miss}")
                out["results"][comp["id"]] = res
                continue
            res.update(p_in=1.0, tag="済んでいない（腕が無い＝p＝1）", why=f"腕が無い: {miss}")
            out["results"][comp["id"]] = res
            continue
        if comp["set"] not in sets_present and not allow_absent:
            raise Stop(f"比べ {comp['id']} の set {comp['set']} の塊が塊の一覧に無い（在る set: {sorted(sets_present)}・"
                       "E-in は ein-adapt の後の塊を渡す）")
        arms = [x for x in (comp["a"], comp.get("b")) if x is not None]
        p1 = bool(comp.get("r_versions"))
        same = p1_codes(p1_map, comp.get("r_versions"))
        cc0 = chunk_counts(rows, set(), arms)
        try:
            ids, sinfo = scope_chunks(rows, chunks, cc0, comp)
        except Stop as e:
            if comp["family"] in ("estimate", "sensitivity"):
                res.update(skipped=str(e))
                out["results"][comp["id"]] = res
                continue
            raise
        if comp.get("chunks_where") is not None:
            ids = where_filter(ids, chunk_by, comp["chunks_where"])
            sinfo = dict(sinfo, where=comp["chunks_where"])
        res["scope"] = sinfo
        if not ids:
            if comp["family"] in ("estimate", "sensitivity"):
                res.update(skipped="数える塊が 0")
            else:
                res.update(p_in=1.0, tag="済んでいない（数える塊が 0＝p＝1）")
            out["results"][comp["id"]] = res
            continue
        fl = fam_level if comp["family"] == "primary" else None
        metric = comp["metric"]

        def run_variant(v, sb=None, same_codes=same, cls=classes):
            ex = excluded_cells(ptr, cls, v, comp["a"], comp.get("b"), p1, same_codes) if metric in REVIEW_DEP else set()
            return end_result(chunk_counts(rows, ex, arms, drop), comp, ids, metric, n_perm, n_boot, seed, fl, sb)

        res["p1"] = p1
        res["L"] = run_variant(("L",), sb_inner)
        res["U"] = run_variant(("U",), sb_inner)
        if (p1_map_sens is not None and p1 and metric in REVIEW_DEP
                and comp["family"] in ("primary", "secondary", "estimate")):
            ss = p1_codes(p1_map_sens, comp.get("r_versions"))
            res["p1_sens"] = {"L": run_variant(("L",), None, ss), "U": run_variant(("U",), None, ss),
                              "note": "守りの感度の対応表で L・U の端を数え直した（点・区間・補正しない p だけ・判定に使わない）"}
        if (cls_blank is not None and comp["set"] == "Eout" and metric in REVIEW_DEP
                and comp["family"] in ("primary", "secondary", "estimate")):
            res["blank_sens"] = {"L": run_variant(("L",), None, same, cls_blank), "U": run_variant(("U",), None, same, cls_blank),
                                 "label": "感度・空の分け", "note": EOUT_BLANK_NOTE}
        if comp.get("b") is None or comp["family"] in ("estimate", "sensitivity"):
            out["results"][comp["id"]] = res
            continue
        L, U = res["L"], res["U"]
        if metric not in REVIEW_DEP:
            if any(abs((L.get(k) or 0) - (U.get(k) or 0)) > 1e-12 for k in ("est", "p")):
                raise Stop(f"見直しに依らない比べ {comp['id']} が L と U で違う")
            res.update(p_in=L["p"] if not math.isnan(L.get("p", NAN)) else 1.0, p_src="端の p（見直しに依らない）",
                       judge=[L], k_min=L.get("k_units_diff"))
        else:
            sL, sU = side(L.get("est")), side(U.get("est"))
            if sL == 0 or sU == 0 or sL != sU:
                res.update(p_in=1.0, p_src="篩: 両端で点の向きが割れた＝角を回さない", tag="判定できない",
                           k_min=min(L.get("k_units_diff", 0), U.get("k_units_diff", 0)))
            elif not (L.get("p", 1) < ALPHA and U.get("p", 1) < ALPHA):
                res.update(p_in=1.0, p_src="篩: 片方でも p≥0.05＝角を回さない", tag="確かとは言えない",
                           k_min=min(L.get("k_units_diff", 0), U.get("k_units_diff", 0)))
            else:
                cs = {f"{f}-{bk}": run_variant(("corner", f, bk)) for f, bk in CORNERS}
                res["corners"] = cs
                res.update(p_in=max(c["p"] for c in cs.values()), p_src="4 つの角の最大の p", judge=list(cs.values()),
                           k_min=min(c.get("k_units_diff", 0) for c in cs.values()))
        out["results"][comp["id"]] = res
    for fam, adj in (("primary", holm), ("secondary", bh)):
        ps = {k: v["p_in"] for k, v in out["results"].items() if v["family"] == fam and "p_in" in v}
        if not ps:
            continue
        for k, a in adj(ps).items():
            out["results"][k].update(p_adj=a["p_adj"], reject=a["reject"], adj_method=a["method"])
        if fam == "secondary":
            for k, a in by(ps).items():
                out["results"][k].update(p_adj_by=a["p_adj"], reject_by=a["reject"])
    for v in out["results"].values():
        if "tag" in v or "p_in" not in v:
            if "k_min" in v and v["k_min"] is not None and v["k_min"] < FLOOR_K and v["family"] != "estimate":
                v["floor"] = "床で検定できない（差が無いとは言わない）"
            continue
        js = v["judge"]
        sides = [side(j.get("est")) for j in js]
        if sides and sides[0] != 0 and len(set(sides)) == 1:
            v["dir"] = sides[0]
        if v["family"] == "claim":
            v["claim_ok"] = v.get("dir", 0) > 0 and v["p_in"] < ALPHA
            v["tag"] = "補正なしの α 0.05 で a が上（角が全部同じ側）" if v["claim_ok"] else "満たさない"
            continue
        if v["metric"] in REVIEW_DEP and (any(s == 0 for s in sides) or len(set(sides)) > 1):
            v["tag"] = "判定できない"
        else:
            s0 = sides[0]
            ok = s0 != 0 and all(side(j.get("ci95")) == s0 for j in js)
            if v["family"] == "primary":
                ok = ok and all(side(j.get("ci_fam")) == s0 for j in js)
            v["tag"] = "確か" if (v.get("reject") and ok) else "確かとは言えない"
        if v.get("k_min") is not None and v["k_min"] < FLOOR_K and v["family"] != "estimate":
            v["floor"] = "床で検定できない（差が無いとは言わない）"
    out["claims"] = judge_claims(claims_spec, out["results"], claim_alias)
    if spec.get("cost"):
        out["cost"] = []
        for cs in cost_entries(spec["cost"]):
            cost_known = [x for x in cs.get("arms") or [] if (roles or {}).get(x["a"] if isinstance(x, dict) else x,
                                                                             x["a"] if isinstance(x, dict) else x) in known]
            if cost_known and cs.get("set", "Ein") not in sets_present and not allow_absent:
                raise Stop(f"cost {cs['id']} の set {cs.get('set', 'Ein')} の塊が塊の一覧に無い")
            out["cost"].append(cost_grid(rows, chunks, classes, cs, roles, p1_map, ptr, known))
    return out

CLAIM_RULE_ALL = ("§6-3: 挙げた比べが全部「確か」で a が上の時だけ「全てで上がった」と書く（交わりの主張＝追加の補正なし）。"
                  "区画が min_blocks に満たない比べがあれば「全て」とは書かない。そうでなければ per を並べる")
CLAIM_RULE_BEST = ("§6-3: requires が「確か」で a が上、かつ versus の腕との 1 対 1 の比べが全部、補正なしの α 0.05（角の最大の p）で"
                   "全部の角の点が a の上の側の時だけ「最も良い」と書く（交わり・各比べは補正なしで妥当）。回っていない腕があれば満たさない")

def claim_comparisons(claims: list[dict], ids: set) -> list[dict]:
    ""
    out = []
    for cl in claims:
        if cl.get("kind") not in ("all", "best") or not cl.get("id"):
            raise Stop("主張の kind は all／best・id が要る")
        if cl["kind"] != "best":
            continue
        for vs in cl.get("versus") or []:
            vs = vs if isinstance(vs, dict) else {"b": vs}
            c = {"id": f"{cl['id']}:{vs['b']}", "family": "claim", "set": cl.get("set", "Ein"), "a": cl["a"], "b": vs["b"],
                 "metric": cl.get("metric", "comp_f1"), "claim": cl["id"]}
            for k in ("r_versions", "unit_rule", "unmeasured"):
                if vs.get(k) is not None:
                    c[k] = vs[k]
            if c["id"] in ids:
                raise Stop(f"主張の比べの id が重なる: {c['id']}")
            ids.add(c["id"])
            out.append(c)
    return out

def judge_claims(claims: list[dict], results: dict, alias: dict | None = None) -> dict:
    ""
    alias = alias or {}
    out = {}
    for cl in claims:
        if cl["kind"] == "all":
            per, ok = {}, True
            for cid in cl["ids"]:
                r = results.get(cid)
                if r is None:
                    raise Stop(f"主張 {cl['id']} の比べ {cid} が一覧に無い")
                nb = len((r.get("scope") or {}).get("blocks") or [])
                need = int((cl.get("min_blocks") or {}).get(cid, 1))
                good = r.get("tag") == "確か" and r.get("dir", 0) > 0 and nb >= need
                per[cid] = {"tag": r.get("tag"), "dir": r.get("dir", 0), "blocks": nb, "min_blocks": need, "ok": good}
                ok = ok and good
            out[cl["id"]] = {"kind": "all", "holds": ok, "per": per, "rule": CLAIM_RULE_ALL}
        else:
            req = results.get(cl["requires"])
            if req is None:
                raise Stop(f"主張 {cl['id']} の requires {cl['requires']} が一覧に無い")
            req_ok = req.get("tag") == "確か" and req.get("dir", 0) > 0
            per = {}
            for vs in cl.get("versus") or []:
                b = vs["b"] if isinstance(vs, dict) else vs
                cid0 = f"{cl['id']}:{b}"
                r = results[alias.get(cid0, cid0)]
                per[b] = {"tag": r.get("tag"), "p_in": r.get("p_in"), "ok": bool(r.get("claim_ok"))}
                if cid0 in alias:
                    per[b]["same_as"] = alias[cid0]
            holds = req_ok and bool(per) and all(x["ok"] for x in per.values())
            write = "最も良い" if holds else (cl.get("fallback", "requires の比べの字だけ") if req_ok else "書けない（requires が確かでない）")
            out[cl["id"]] = {"kind": "best", "holds": holds, "requires": {cl["requires"]: req_ok}, "per": per,
                             "write": write, "rule": CLAIM_RULE_BEST}
    return out

WHITE_RE = re.compile(r"^[^\t\n]{1,60}\t[a-z0-9_]{1,24}\t(-?[01]\.[0-9]{3}|NA)\t(-?[01]\.[0-9]{3}|NA)\t(-?[01]\.[0-9]{3}|NA)$")

def fmt3(x) -> str:
    return "NA" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.3f}"

COST_RE = re.compile(r"^cost:[^\t\n]{1,56}\t(cost\t-?[0-9]{1,3}\.[0-9]{3}|cost_rank\t[0-9]{1,2}|cost\tNA|cost_rank\tNA"
                     r"|cost_state\tNA)\tNA\tNA$")

def white_lines(res: dict) -> list[str]:
    out, cost = [], []
    for cid, v in res["results"].items():
        for tag, src in (("", v), ("p1s:", v.get("p1_sens") or {}), ("感度・空の分け:", v.get("blank_sens") or {})):
            for end in ("L", "U"):
                e = src.get(end)
                if not isinstance(e, dict) or "est" not in e:
                    continue
                lo, hi = e.get("ci95") or (None, None)
                out.append(f"{cid}:{tag}{end}\t{v['metric']}\t{fmt3(e['est'])}\t{fmt3(lo)}\t{fmt3(hi)}")
    for cid, c in (res.get("claims") or {}).items():
        out.append(f"claim:{cid}\tholds\t{'1.000' if c['holds'] else '0.000'}\tNA\tNA")
    for o in res.get("cost") or []:
        cost.append(f"cost:{o['id']}:{cost_state_name(o)}\tcost_state\tNA\tNA\tNA")
        for key, g in (o.get("grid") or {}).items():
            for end in ("L", "U"):
                for arm, x in g[end].items():
                    cost.append(f"cost:{o['id']}:{key}:{end}:{arm}\tcost\t{fmt3(x['score'])}\tNA\tNA")
                    cost.append(f"cost:{o['id']}:{key}:{end}:{arm}\tcost_rank\t{x['rank'] if x['rank'] is not None else 'NA'}\tNA\tNA")
    bad = [x for x in out if not WHITE_RE.match(x)] + [x for x in cost if not COST_RE.match(x)]
    if bad:
        raise Stop(f"白い一覧の形に合わない行が {len(bad)}（書かない）")
    return out + cost

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="段階3 の採点と集計（C0・LLM は使わない）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("score")
    s.add_argument("--chunks", required=True, type=Path)
    s.add_argument("--answers", required=True, type=Path)
    s.add_argument("--arms", required=True, type=Path, help="腕の一覧（JSON の list）")
    s.add_argument("--out", required=True, type=Path)
    s.add_argument("--shown", nargs="+", type=Path, help="sc250: X の chunks-as-shown.jsonl（照らして違えば止める）")
    c = sub.add_parser("compare")
    c.add_argument("--rows", required=True, nargs="+", type=Path)
    c.add_argument("--chunks", required=True, nargs="+", type=Path)
    c.add_argument("--classes", required=True, type=Path)
    c.add_argument("--spec", required=True, type=Path)
    c.add_argument("--roles", type=Path)
    c.add_argument("--p1-map", nargs="+", type=Path, help="守りの対応表（主）と、sc250: 2 つ目に感度の表")
    c.add_argument("--answer-marks", nargs="+", default=[], help="sc250: 名=FILE（error_id の一覧・(10b)）")
    c.add_argument("--classes-blank", type=Path, help="score: 感度・空の分け（E-out の塊の lg_code・family・book を空にした machine_check の分け）")
    c.add_argument("--out", required=True, type=Path)
    c.add_argument("--white", required=True, type=Path)
    e = sub.add_parser("eout-adapt")
    e.add_argument("--input-dir", required=True, type=Path)
    e.add_argument("--answer-dir", required=True, type=Path)
    e.add_argument("--out-chunks", required=True, type=Path)
    e.add_argument("--out-answers", required=True, type=Path)
    e.add_argument("--eout-meta", choices=EOUT_META, default="main",
                   help="score: main＝lg_code・family・book を chunk-source で埋める（主）／blank＝空（感度・空の分けの machine_check の入力だけ）")
    n = sub.add_parser("ein-adapt")
    n.add_argument("--chunks", required=True, type=Path)
    n.add_argument("--answers", required=True, type=Path)
    n.add_argument("--manifest", required=True, type=Path)
    n.add_argument("--out-chunks", required=True, type=Path)
    n.add_argument("--out-answers", required=True, type=Path)
    k = sub.add_parser("check-shown")
    k.add_argument("--chunks", required=True, nargs="+", type=Path)
    k.add_argument("--shown", required=True, nargs="+", type=Path)
    a = ap.parse_args(argv)
    me = Path(__file__).resolve()
    try:
        if hash_file(HERE / "v1" / "score.py") != V1_MD5["score.py"]:
            raise Stop("bin/v1/score.py の md5 が凍結の値と違う")
        if a.cmd == "score":
            chunks, answers = read_jsonl(a.chunks), read_jsonl(a.answers)
            arms = json.loads(a.arms.read_text(encoding="utf-8"))
            shown = check_shown(chunks, [x for p in a.shown for x in read_jsonl(p)]) if a.shown else None
            rows, tallies = score_arms(chunks, answers, arms, shown)
            md5 = write_jsonl(a.out, rows)
            meta = {"version": VERSION, "script_md5": hash_file(me), "script_sha256": hash_file(me, "sha256"),
                    "out_md5": md5, "read_tally_by_arm": tallies,
                    "shown_check": ({"files": {str(p): hash_file(p) for p in a.shown}, "mismatch": 0}
                                    if a.shown else "なし（--shown を渡していない）"),
                    "inputs": {str(p): hash_file(p) for p in (a.chunks, a.answers, a.arms)}}
            Path(str(a.out) + ".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n",
                                                       encoding="utf-8")
            for name, t in tallies.items():
                print(f"腕 {name}: 本 {t.get('runs', 0)}・読めない {t.get('unreadable', 0)}・"
                      f"出力の失敗 {t.get('unmeasured_outcome', 0)}・取り出しの食い違い {t.get('field_content_mismatch', 0)}")
            return 0
        if a.cmd == "check-shown":
            check_shown([x for p in a.chunks for x in read_jsonl(p)], [x for p in a.shown for x in read_jsonl(p)])
            print("済（見せた塊と C0 の塊が row_nos・columns・rows で一致）")
            return 0
        if a.cmd == "ein-adapt":
            ch, an = ein_adapt(read_jsonl(a.chunks), read_jsonl(a.answers),
                               json.loads(a.manifest.read_text(encoding="utf-8")))
            write_jsonl(a.out_chunks, ch)
            write_jsonl(a.out_answers, an)
            print("済（E-in の塊と答えの set を Ein にし、selection と ein_layer を塊に写した）")
            return 0
        if a.cmd == "eout-adapt":
            ch, an = eout_adapt(a.input_dir, a.answer_dir, a.eout_meta)
            write_jsonl(a.out_chunks, ch)
            write_jsonl(a.out_answers, an)
            print("済（E-out を段階2 の形に写した）" if a.eout_meta == "main" else
                  "済（E-out を段階2 の形に写した・lg_code・family・book は空＝machine_check の入力だけ・採点には渡さない）")
            return 0
        rows = [x for p in a.rows for x in read_jsonl(p)]
        chunks = [x for p in a.chunks for x in read_jsonl(p)]
        spec = json.loads(a.spec.read_text(encoding="utf-8"))
        roles = json.loads(a.roles.read_text(encoding="utf-8")) if a.roles else None
        maps = [json.loads(p.read_text(encoding="utf-8")) for p in (a.p1_map or [])]
        if len(maps) > 2:
            raise Stop("--p1-map は 主 と 感度 の 2 つまで")
        marks, mark_files = {}, []
        for x in a.answer_marks:
            nm, _, fp = x.partition("=")
            if not nm or not fp or nm in marks:
                raise Stop("--answer-marks は 名=FILE（名は重ならない）")
            marks[nm] = load_marks(fp)
            mark_files.append(Path(fp))
        res = run_compare(rows, chunks, load_classes(a.classes), spec, roles, maps[0] if maps else None,
                          maps[1] if len(maps) > 1 else None, marks,
                          load_classes(a.classes_blank) if a.classes_blank else None)
        res["script_md5"] = hash_file(me)
        res["inputs"] = {str(p): hash_file(p) for p in [*a.rows, *a.chunks, a.classes, a.spec]
                         + ([a.roles] if a.roles else []) + list(a.p1_map or []) + mark_files
                         + ([a.classes_blank] if a.classes_blank else [])}
        a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
        a.white.write_text("\n".join(white_lines(res)) + "\n", encoding="utf-8")
        print("済（結果と白い一覧を書いた）")
        return 0
    except Stop as e:
        print(f"[c0] 止めた: {e}", file=sys.stderr)
        return e.rc

if __name__ == "__main__":
    sys.exit(main())
