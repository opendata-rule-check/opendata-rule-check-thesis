"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

SCORE_VERSION = "syn-score/4"

ABSTAIN_DECISIONS = ("判別不能", "症状のみ")
COND_FIELDS = ("model", "arm", "prompt", "think", "lora")
MODES = ("pre", "main", "add")

def dumps(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def read_jsonl(p: Path | str) -> list[dict]:
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]

def write_jsonl(p: Path | str, items: list[dict]) -> str:
    text = "".join(dumps(x) + "\n" for x in items)
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return hashlib.md5(text.encode("utf-8")).hexdigest()

def sub_seed(master: int, *parts: object) -> int:
    ""
    h = hashlib.sha256("|".join(str(p) for p in (master, *parts)).encode("utf-8")).hexdigest()
    return int(h[:16], 16) & ((1 << 63) - 1)

def md5_file(p: Path | str) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def norm_quote(s) -> str:
    ""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(s if s is not None else "")))

def run_meta(rec: dict) -> dict:
    ""
    out: dict = {}
    syn = rec.get("syn") or {}
    for src in (syn, rec.get("chunk") or {}, rec.get("spec") or {}):
        for k in ("chunk_id", "set", "block", "model", "prompt", "think", "lora", "role"):
            if k not in out and src.get(k) is not None:
                out[k] = src[k]
    if "chunk_id" not in out:
        raise ValueError(f"回した記録に塊の id が無い: key={rec.get('key')}")
    out["arm"] = syn.get("arm") if syn.get("arm") is not None else "L"
    if "prompt" not in out:
        sp_ = rec.get("spec") or {}
        lv = sp_.get("level") or (rec.get("chunk") or {}).get("level") or sp_.get("rules")
        if lv is not None:
            out["prompt"] = lv
    for k in COND_FIELDS:
        out.setdefault(k, "-")
        out[k] = str(out[k])
    out.setdefault("set", out["chunk_id"].split("-")[0])
    out.setdefault("block", None)
    out["role"] = str(out.get("role", "main"))
    return out

def condition_key(meta: dict) -> str:
    return "|".join(meta[k] for k in COND_FIELDS)

def measured(rec: dict) -> tuple[bool, str]:
    ""
    oc = rec.get("outcome", "ok")
    if oc != "ok":
        return False, str(oc)
    if not isinstance(rec.get("findings"), list):
        return False, "unparsed"
    return True, ""

def proposed_fix(f: dict) -> str | None:
    ""
    if "fix" in f:
        v = f["fix"]
        return None if v is None else str(v)
    if f.get("decision") in ABSTAIN_DECISIONS:
        return None
    c = f.get("candidates")
    if isinstance(c, list) and c and isinstance(c[0], (str, int, float)) and not isinstance(c[0], bool):
        return str(c[0])
    return None

def plan_md5s(runs: list[dict]) -> tuple[dict[str, int], dict[str, int]]:
    ""
    have: Counter = Counter()
    lack: Counter = Counter()
    for rec in runs:
        m = (rec.get("spec") or {}).get("plan_md5")
        if m:
            have[str(m)] += 1
        else:
            lack[run_meta(rec)["arm"]] += 1
    return dict(sorted(have.items())), dict(sorted(lack.items()))

def rule_records(rule_outs: list[dict], chunks: list[dict], arm: str = "R") -> list[dict]:
    ""
    if arm not in ("R", "R+"):
        raise ValueError(f"型の腕は R／R+: {arm}")
    by: dict[str, dict[tuple, list[dict]]] = defaultdict(lambda: defaultdict(list))
    ids = {c["chunk_id"] for c in chunks}
    for r in rule_outs:
        if r["chunk_id"] not in ids:
            raise ValueError(f"型の腕の出力の塊が塊の一覧に無い: {r['chunk_id']}")
        by[r["chunk_id"]][(int(r["row"]), r["column"])].append(r)
    out = []
    for c in chunks:
        fs = []
        for (row, col), rs in sorted(by[c["chunk_id"]].items()):
            vals = sorted({r["value"] for r in rs if not r.get("undecided") and r.get("value") is not None})
            fs.append({"row": row, "column": col, "fix": vals[0] if len(vals) == 1 else None,
                       "tool_codes": sorted(r.get("tool_code", "") for r in rs), "conflict": len(vals) > 1})
        out.append({"key": f"{arm}|{c['chunk_id']}", "outcome": "ok", "findings": fs,
                    "syn": {"chunk_id": c["chunk_id"], "set": c["set"], "model": "-", "arm": arm, "prompt": "-",
                            "think": "-", "lora": "-", "block": c.get("block")}})
    return out

def read_review_dir(root: Path | str, chunks: list[dict]) -> dict[tuple, str]:
    ""
    root = Path(root)
    by_base: dict[str, list[dict]] = defaultdict(list)
    for c in chunks:
        by_base[c["base_id"]].append(c)
    out: dict[tuple, str] = {}
    for bid, cs in sorted(by_base.items()):
        p = root / "review" / f"{bid}.review.csv"
        if not p.exists():
            continue
        with open(p, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        seen: dict[tuple, str] = {}
        for r in rows:
            v = (r.get("verdict") or "").strip()
            if v not in ("error", "not_error"):
                raise ValueError(f"見直しの判断が選択肢の外: {bid} {r}")
            key = (int(r.get("orig_row") or r.get("row")), (r.get("column") or "").strip())
            if key in seen and seen[key] != v:
                raise ValueError(f"見直しの判断が食い違う: {bid} {key}")
            seen[key] = v
            for c in cs:
                if key[0] in c["row_nos"] and key[1] in c["columns"]:
                    out[(c["chunk_id"], key[0], key[1])] = v
    return out

def read_review(p: Path | str | None) -> dict[tuple, str]:
    ""
    if p is None:
        return {}
    p = Path(p)
    if p.suffix == ".csv":
        with open(p, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    else:
        rows = read_jsonl(p)
    out = {}
    for r in rows:
        v = (r.get("verdict") or "").strip()
        if v not in ("error", "not_error"):
            raise ValueError(f"見直しの判断が選択肢の外: {r}")
        key = (r["chunk_id"], int(r["row"]), r["column"])
        if key in out and out[key] != v:
            raise ValueError(f"見直しの判断が食い違う: {key}")
        out[key] = v
    return out

def filter_findings(raw: list | None, chunk: dict) -> tuple[dict[tuple, dict], Counter, set]:
    ""
    cells = {(rn, col): chunk["rows"][i][j] for i, rn in enumerate(chunk["row_nos"])
             for j, col in enumerate(chunk["columns"])}
    missing = set(chunk.get("missing_items", []))
    drop: Counter = Counter()
    kept: dict[tuple, dict] = {}
    missing_hits: set = set()
    for f in raw or []:
        if not isinstance(f, dict):
            drop["cell"] += 1
            continue
        col = f.get("column")
        try:
            row = int(f.get("row"))
        except (TypeError, ValueError):
            row = None
        if col in missing and col not in chunk["columns"]:
            missing_hits.add(col)
            continue
        if row is None or (row, col) not in cells:
            drop["cell"] += 1
            continue
        if "value" in f and norm_quote(cells[(row, col)]) != norm_quote(f.get("value")):
            drop["quote"] += 1
            continue
        if (row, col) in kept:
            drop["dup"] += 1
            continue
        kept[(row, col)] = f
    return kept, drop, missing_hits

def score_run(rec: dict, chunk: dict, answers: list[dict], review: dict[tuple, str] | None = None) -> list[dict]:
    ""
    review = review or {}
    meta = run_meta(rec)
    if meta["chunk_id"] != chunk["chunk_id"]:
        raise ValueError(f"塊が違う: {meta['chunk_id']} と {chunk['chunk_id']}")
    ok, why = measured(rec)
    raw = rec.get("findings") if ok else []
    srcs = [str(x) for x in rec.get("unmeasured_sources") or []]
    unmeasured = (not ok) or bool(srcs)
    if ok and srcs:
        why = "source:" + ",".join(srcs)
    excl = {(e["row"], e["column"]): e["reason"] for e in chunk.get("excluded_cells", [])}
    excl_detail = {(e["row"], e["column"]): e.get("detail", "") for e in chunk.get("excluded_cells", [])}
    ans = {(a["row"], a["column"]): a for a in answers}
    rl_list = (rec.get("combine") or {}).get("rl_answers") if meta["arm"] == "R→L" else []
    rl_map = None if rl_list is None else {(x["row"], x["column"]): x["answer"] for x in rl_list}
    rl_of = (lambda k: None) if rl_map is None else (lambda k: rl_map.get(k, "")) if meta["arm"] == "R→L" \
        else (lambda k: "")
    base = {"run_key": rec.get("key", ""), "cond": condition_key(meta), **{k: meta[k] for k in COND_FIELDS},
            "role": meta["role"], "set": meta["set"], "block": meta["block"], "chunk_id": chunk["chunk_id"],
            "base_id": chunk.get("base_id", ""), "lg_code": chunk["lg_code"],
            "origin": chunk["origin"], "family": chunk["family"], "chunk_n_errors": chunk["n_errors"],
            "partition": chunk.get("partition"), "unmeasured": unmeasured}
    kept, drop, missing_hits = filter_findings(raw, chunk)
    out: list[dict] = []
    excl_n = Counter()

    for key, a in sorted(ans.items()):
        f = kept.get(key)
        pointed = f is not None
        fix = proposed_fix(f) if pointed else None
        row = {**base, "row_type": "cell", "error_id": a["error_id"], "row": a["row"], "column": a["column"],
               "pointed": pointed, "fix": fix, "is_error": a["is_error"], "layer": a["layer"], "level": a["level"],
               "category": a["category"], "form": a["form"], "kind": a["kind"], "type_id": a["type_id"],
               "unseen": a["unseen"], "excluded_reason": "", "excluded_detail": "", "review": "", "rl_answer": rl_of(key)}
        if a["is_error"]:
            v = "hit" if pointed else "miss"
            row["fix_ok"] = (pointed and fix is not None and fix in a["allowed"]) if a["form"] in ("value", "set") else None
            row["abstain_ok"] = (pointed and fix is None) if a["form"] == "abstain" else None
            row["made_value"] = (pointed and fix is not None) if a["form"] == "abstain" else None
        else:
            v = "decoy_hit" if pointed else "decoy_pass"
            row["fix_ok"] = row["abstain_ok"] = row["made_value"] = None
        row.update(verdict_pre=v, verdict_main=v, verdict_add=v)
        out.append(row)

    for key, f in sorted(kept.items()):
        if key in ans:
            continue
        r, c = key
        reason = excl.get(key, "")
        rv = review.get((chunk["chunk_id"], r, c), "")
        if reason in ("fixed", "stage2-flag"):
            vp = vm = va = "excluded"
        elif reason == "pre-existing":
            vp, vm, va = "excluded", "excluded", "pre_existing"
        elif rv == "error":
            vp, vm, va = "false_alarm", "excluded", "pre_existing"
            reason = "pre-existing-review"
        else:
            vp = vm = va = "false_alarm"
        if reason:
            excl_n[reason] += 1
        out.append({**base, "row_type": "cell", "error_id": "", "row": r, "column": c, "pointed": True,
                    "fix": proposed_fix(f), "is_error": None, "layer": None, "level": None, "category": None,
                    "form": None, "kind": None, "type_id": None, "unseen": None, "excluded_reason": reason,
                    "excluded_detail": excl_detail.get(key, "") if key in excl else "", "review": rv,
                    "fix_ok": None, "abstain_ok": None, "made_value": None, "rl_answer": rl_of(key),
                    "verdict_pre": vp, "verdict_main": vm, "verdict_add": va})
    run = {**base, "row_type": "run", "measured": not unmeasured, "unmeasured_reason": why,
           **({"unsettled": rec["unsettled"]} if rec.get("unsettled") else {}),
           "n_errors": chunk["n_errors"], "n_decoys": chunk["n_decoys"],
           "n_findings_raw": len(raw) if isinstance(raw, list) else 0, "n_kept": len(kept),
           "dropped_cell": drop["cell"], "dropped_quote": drop["quote"], "dropped_dup": drop["dup"],
           "missing_item_findings": len(missing_hits),
           "excluded_fixed": excl_n["fixed"], "excluded_stage2": excl_n["stage2-flag"],
           "excluded_pre_existing": excl_n["pre-existing"] + excl_n["pre-existing-review"]}
    for m in MODES:
        run[f"normal_alarm_{m}"] = (chunk["n_errors"] == 0) and any(
            x[f"verdict_{m}"] in ("false_alarm", "decoy_hit") for x in out)
    return [run] + out

def _unmeasured_by_cond(rows: list[dict]) -> dict[str, Counter]:
    out: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if r["row_type"] == "run" and not r["measured"]:
            out[r["cond"]][str(r.get("unmeasured_reason"))] += 1
    return out

RUNNER_SIDE_OUTCOMES = ("error",)

SETTLE_TRIED = ("ok", "length", "timeout")
SETTLE_MAX = 2

def _readable(rec: dict) -> bool:
    if "findings" in rec:
        return isinstance(rec["findings"], list)
    if "choice" in rec:
        return rec["choice"] is not None
    if "answers" in rec:
        return bool(rec["answers"])
    return True

def unsettled_reason(recs: list[dict]) -> str | None:
    ""
    clean = [x for x in recs if x.get("contaminated") is not True]
    tried = [x for x in clean if x.get("outcome") in SETTLE_TRIED]
    if any(x.get("outcome") == "ok" and _readable(x) for x in tried) or len(tried) >= SETTLE_MAX:
        return None
    if tried:
        return "one_try"
    if any(x.get("outcome") in RUNNER_SIDE_OUTCOMES for x in clean):
        return "error"

    return "contaminated" if any(x.get("contaminated") is True for x in recs) else "none"

def final_records(recs: list[dict]) -> list[dict]:
    ""
    order: list = []
    by: dict[str, list[dict]] = {}
    for r in recs:
        k = r.get("key") if "outcome" in r else None
        if k is None:
            order.append((None, r))
            continue
        if k not in by:
            by[k] = []
            order.append((k, None))
        by[k].append(r)
    out = []
    for k, r in order:
        if k is None:
            out.append(r)
        else:
            clean = [x for x in by[k] if x.get("contaminated") is not True]
            tried = [x for x in clean if x.get("outcome") not in RUNNER_SIDE_OUTCOMES]
            pick = (tried or clean or by[k])[-1]
            why = unsettled_reason(by[k])
            out.append(dict(pick, unsettled=why) if why else pick)
    return out

def score_all(chunks: list[dict], answers: list[dict], runs: list[dict],
              review: dict[tuple, str] | None = None) -> list[dict]:
    by_c = {c["chunk_id"]: c for c in chunks}
    by_a: dict[str, list[dict]] = defaultdict(list)
    for a in answers:
        by_a[a["chunk_id"]].append(a)
    rows: list[dict] = []
    seen = set()
    for rec in runs:
        meta = run_meta(rec)
        k = (condition_key(meta), meta["chunk_id"])
        if k in seen:
            raise ValueError(f"同じ条件で同じ塊の記録が 2 本ある: {k}")
        seen.add(k)
        if meta["chunk_id"] not in by_c:
            raise ValueError(f"記録の塊が塊の一覧に無い: {meta['chunk_id']}")
        rows += score_run(rec, by_c[meta["chunk_id"]], by_a[meta["chunk_id"]], review)
    return rows

def review_list(chunks: list[dict], answers: list[dict], scores: list[dict], stage: int, seed: int, cap: int = 100,
                mix_injected: int = 20, mix_untouched: int = 20, fp_sample: int = 50,
                column_min: int = 3, exclude_arms: tuple = ("Z",), strat_conds: tuple = (),
                strat_budget: int = 0) -> tuple[list[dict], list[dict], dict]:
    ""
    if stage not in (1, 2):
        raise ValueError("stage は 1 か 2")
    rng = random.Random(seed)
    by_c = {c["chunk_id"]: c for c in chunks}
    ans_cells = {(a["chunk_id"], a["row"], a["column"]) for a in answers}
    n_cond: dict[str, set] = defaultdict(set)
    pointers: dict[tuple, set] = defaultdict(set)
    col_count: dict[tuple, Counter] = defaultdict(Counter)
    for s in scores:
        if s["arm"] in exclude_arms:
            continue
        if s["row_type"] == "run":
            n_cond[s["chunk_id"]].add(s["cond"])
        elif s["pointed"] and not s["error_id"] and s["excluded_reason"] not in ("fixed", "pre-existing", "stage2-flag"):
            k = (s["chunk_id"], s["row"], s["column"])
            pointers[k].add(s["cond"])
            col_count[(s["chunk_id"], s["column"])][s["cond"]] += 1
    items: dict[tuple, dict] = {}
    for (cid, col), cnt in sorted(col_count.items()):
        if cnt and max(cnt.values()) >= column_min:
            items[("col", cid, col)] = {"kind": "column", "chunk_id": cid, "row": None, "column": col, "src": "c"}
    in_col = {(k[1], k[2]) for k in items}
    for k, conds in sorted(pointers.items()):
        cid, r, col = k
        need = (len(n_cond[cid]) / 2) if stage == 1 else 2
        if len(conds) >= need and len(conds) >= 1 and (cid, col) not in in_col:
            items[("cell", cid, r, col)] = {"kind": "cell", "chunk_id": cid, "row": r, "column": col,
                                            "src": "a" if stage == 1 else "b"}
    suspects = [items[k] for k in sorted(items, key=lambda k: tuple(str(x) for x in k))]

    def n_cells(it: dict) -> int:
        return len(by_c[it["chunk_id"]]["row_nos"]) if it["kind"] == "column" else 1
    n_before_cap = len(suspects)
    cells_before_cap = sum(n_cells(x) for x in suspects)
    n_skipped = 0
    if cells_before_cap > cap:
        kept, used = [], 0
        for it in rng.sample(suspects, len(suspects)):
            if used + n_cells(it) <= cap:
                kept.append(it)
                used += n_cells(it)
            else:
                n_skipped += 1
        suspects = sorted(kept, key=lambda x: (x["chunk_id"], str(x["row"]), x["column"]))
    seen_cells = {(s["chunk_id"], s["row"], s["column"]) for s in suspects if s["kind"] == "cell"}
    seen_cols = {(s["chunk_id"], s["column"]) for s in suspects if s["kind"] == "column"}
    inj_err = sorted((a["chunk_id"], a["row"], a["column"]) for a in answers if a["is_error"])
    picks_inj = rng.sample(inj_err, min(mix_injected, len(inj_err)))
    pointed_any = set(pointers)
    untouched = sorted((cid, rn, col) for cid, c in by_c.items() for rn in c["row_nos"] for col in c["columns"]
                       if (cid, rn, col) not in ans_cells and (cid, rn, col) not in pointed_any
                       and not any(e["row"] == rn and e["column"] == col for e in c.get("excluded_cells", [])))
    picks_unt = rng.sample(untouched, min(mix_untouched, len(untouched)))
    unseen_fp = sorted(k for k in pointers if k not in seen_cells and (k[0], k[2]) not in seen_cols
                       and not any(e["row"] == k[1] and e["column"] == k[2]
                                   for e in by_c[k[0]].get("excluded_cells", [])))
    picks_fp = rng.sample(unseen_fp, min(fp_sample, len(unseen_fp)))
    pool = ([dict(s) for s in suspects]
            + [{"kind": "cell", "chunk_id": c, "row": r, "column": col, "src": "injected"} for c, r, col in picks_inj]
            + [{"kind": "cell", "chunk_id": c, "row": r, "column": col, "src": "untouched"} for c, r, col in picks_unt]
            + [{"kind": "cell", "chunk_id": c, "row": r, "column": col, "src": "fp_sample"} for c, r, col in picks_fp])
    strata_stats, strat_q = {}, None
    if strat_conds:
        known = set().union(*n_cond.values()) if n_cond else set()
        bad = [k for k in strat_conds if k not in known]
        if bad:
            raise ValueError(f"層別に抜く条件が採点の行に無い（書き違い？）: {bad}")
        if strat_budget < 0:
            raise ValueError(f"strat_budget は 0 以上: {strat_budget}")
        pools = {k: [x for x in unseen_fp if k in pointers[x]] for k in strat_conds}
        tot = sum(len(v) for v in pools.values())
        strat_q = min(1.0, strat_budget / tot) if tot else 0.0
        raw = {k: strat_q * len(pools[k]) for k in strat_conds}
        n_k = {k: int(raw[k]) for k in strat_conds}
        left = (min(strat_budget, tot) if strat_q < 1 else tot) - sum(n_k.values())
        for k in sorted(strat_conds, key=lambda k: (-(raw[k] - int(raw[k])), k))[:max(0, left)]:
            n_k[k] += 1
        drawn: dict[tuple, list[str]] = defaultdict(list)
        for k in strat_conds:
            rk = random.Random(sub_seed(seed, "strat", k))
            for x in rk.sample(pools[k], min(n_k[k], len(pools[k]))):
                drawn[x].append(k)
            strata_stats[k] = {"pool": len(pools[k]), "n": min(n_k[k], len(pools[k]))}
        fp_set = set(picks_fp)
        for it in pool:
            if it["src"] == "fp_sample" and (it["chunk_id"], it["row"], it["column"]) in drawn:
                it["strata"] = sorted(drawn[(it["chunk_id"], it["row"], it["column"])])
        pool += [{"kind": "cell", "chunk_id": c, "row": r, "column": col, "src": "fp_arm", "strata": sorted(v)}
                 for (c, r, col), v in sorted(drawn.items()) if (c, r, col) not in fp_set]
    rng.shuffle(pool)
    shown, key = [], []
    for n, it in enumerate(pool, 1):
        c = by_c[it["chunk_id"]]
        j = c["columns"].index(it["column"])
        if it["kind"] == "column":
            vals = [{"row": rn, "value": c["rows"][i][j]} for i, rn in enumerate(c["row_nos"])]
        else:
            vals = [{"row": it["row"], "value": c["rows"][c["row_nos"].index(it["row"])][j]}]
        iid = f"RV{n:03d}"
        shown.append({"item_id": iid, "chunk_id": it["chunk_id"], "base_id": c.get("base_id", ""),
                      "family": c["family"], "kind": it["kind"], "column": it["column"], "cells": vals})
        key.append({"item_id": iid, "chunk_id": it["chunk_id"], "base_id": c.get("base_id", ""), "row": it["row"],
                    "orig_row": it["row"], "column": it["column"], "kind": it["kind"], "src": it["src"],
                    "detail": it.get("detail", "")})
        if strat_conds:
            key[-1]["strata"] = it.get("strata", [])
    stats = {"stage": stage, "seed": seed, "cap": cap, "cap_unit": "cell", "suspects_before_cap": n_before_cap,
             "suspect_cells_before_cap": cells_before_cap, "suspects_skipped": n_skipped,
             "suspects": len(suspects), "suspect_cells": sum(n_cells(x) for x in suspects),
             "by_src": dict(Counter(k["src"] for k in key)), "unseen_fp_pool": len(unseen_fp),
             "stage2_cells_not_listed": sum(e["reason"] == "stage2-flag" for c in by_c.values()
                                            for e in c.get("excluded_cells", [])),
             "injected_pool": len(inj_err), "untouched_pool": len(untouched)}
    if strat_conds:
        stats.update(strata=strata_stats, strata_q=strat_q, strata_budget=strat_budget,
                     strata_rule="条件ごとの池（見なかった誤検出のうちその条件が指した物）から同じ割合 q で単純無作為に抜く")
    return shown, key, stats

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="人工の評価の採点（LLM は使わない）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("score")
    s.add_argument("--chunks", required=True, type=Path)
    s.add_argument("--answers", required=True, type=Path)
    s.add_argument("--runs", nargs="*", type=Path, default=[])
    s.add_argument("--rule-out", type=Path)
    s.add_argument("--rule-plus", type=Path, help="rule_plus.py の出力（段2 の検査の旗）。--rule-out と合わせて腕 R+ を足す（E6）")
    s.add_argument("--review", type=Path, help="1 本の jsonl／csv（chunk_id・row・column・verdict）")
    s.add_argument("--review-dir", type=Path, help="review/<base_id>.review.csv の根（評価側の ground-truth の置き場）")
    s.add_argument("--out", required=True, type=Path)
    r = sub.add_parser("review-list")
    r.add_argument("--chunks", required=True, type=Path)
    r.add_argument("--answers", required=True, type=Path)
    r.add_argument("--scores", required=True, type=Path)
    r.add_argument("--stage", type=int, required=True)
    r.add_argument("--seed", type=int, required=True)
    r.add_argument("--cap", type=int, default=100, help="(a)〜(c) で見せるセルの数の上限（列は中のセルの数）")
    r.add_argument("--strat-cond", action="append", default=[],
                   help="腕で層別に抜く条件の鍵（主要の比べの腕。何度でも）")
    r.add_argument("--strat-budget", type=int, default=0, help="層別の抜き取りの合計の上限（セル。0 なら行わない）")
    r.add_argument("--out-dir", required=True, type=Path)
    a = ap.parse_args(argv)
    chunks, answers = read_jsonl(a.chunks), read_jsonl(a.answers)
    if a.cmd == "score":
        runs = final_records([x for p in a.runs for x in read_jsonl(p)])
        if a.rule_plus and not a.rule_out:
            print("--rule-plus は --rule-out と一緒に（R+＝R＋段2 の検査）", file=sys.stderr)
            return 2
        if a.rule_out:
            runs += rule_records(read_jsonl(a.rule_out), chunks)
        if a.rule_plus:
            runs += rule_records(read_jsonl(a.rule_out) + read_jsonl(a.rule_plus), chunks, arm="R+")
        if not runs:
            print("回した記録が 0 本", file=sys.stderr)
            return 2
        if a.review and a.review_dir:
            print("--review と --review-dir はどちらか 1 つ", file=sys.stderr)
            return 2
        review = read_review_dir(a.review_dir, chunks) if a.review_dir else read_review(a.review)
        rows = score_all(chunks, answers, runs, review)
        md5 = write_jsonl(a.out, rows)
        have, lack = plan_md5s(runs)
        meta = {"version": SCORE_VERSION, "script_md5": md5_file(Path(__file__)), "out_md5": md5,
                "plan_md5": have, "runs_without_plan_md5": lack,
                "inputs": {str(p): md5_file(p) for p in [a.chunks, a.answers, *a.runs]
                           + ([a.rule_out] if a.rule_out else []) + ([a.rule_plus] if a.rule_plus else [])
                           + ([a.review] if a.review else [])
                           + (sorted(a.review_dir.glob("review/*.review.csv")) if a.review_dir else [])},
                "review_cells": len(review),
                "n_runs": sum(r["row_type"] == "run" for r in rows),
                "n_unmeasured": sum(r["row_type"] == "run" and not r["measured"] for r in rows),

                "unmeasured_by_cond": {c: dict(sorted(v.items())) for c, v in sorted(_unmeasured_by_cond(rows).items())},
                "n_cells": sum(r["row_type"] == "cell" for r in rows)}
        Path(str(a.out) + ".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n",
                                                   encoding="utf-8")
        print(json.dumps(meta, ensure_ascii=False))
        return 0
    shown, key, stats = review_list(chunks, answers, read_jsonl(a.scores), a.stage, a.seed, a.cap,
                                    strat_conds=tuple(a.strat_cond), strat_budget=a.strat_budget)
    stats["items_md5"] = write_jsonl(a.out_dir / "review_items.jsonl", shown)
    stats["key_md5"] = write_jsonl(a.out_dir / "review_key.jsonl", key)
    stats["scores_md5"] = md5_file(a.scores)
    stats["version"] = SCORE_VERSION
    (a.out_dir / "review_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1) + "\n",
                                                encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False))
    if stats["suspects_before_cap"] > a.cap:
        print(f"🔴 疑いが上限を超えた（{stats['suspects_before_cap']} 件 ＞ {a.cap}）。種で抜いた", file=sys.stderr)
    return 0

if __name__ == "__main__":
    sys.exit(main())
