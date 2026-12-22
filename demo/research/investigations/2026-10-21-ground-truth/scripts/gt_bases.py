#!/usr/bin/env python3
"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
GT = HERE.parent
MOD = HERE.parents[2]
REPO = MOD.parents[1]
SURV = MOD / "opendata-survey"
TOOLS = SURV / "tools"
LL1S = MOD / "investigations" / "2026-10-16-ll1-llm-plan" / "scripts"
CD1S = MOD / "investigations" / "2026-10-16-cd1-checker-fix" / "scripts"
MD3S = MOD / "investigations" / "2026-10-19-model-selection" / "scripts"
CANDS = GT / "ground-truth-candidates-20261021.csv"
FINAL = SURV / "profiles" / "corpus-all" / "rc-f-20261019" / "final"
FILES = FINAL / "reports" / "f" / "files.csv"
INPUTS = FINAL / "inputs.txt"
FILE_DATES = FINAL / "file-dates.csv"
RELIDX = SURV / "catalog" / "release-index" / "all-files"
G14_STAGE = SURV / "profiles" / "corpus-all" / "g14-bprime-20261016" / "stage"
OUT = MOD / "runs" / "ground-truth"
GSI_CSV = SURV / "authority" / "gsi" / "mergeFromCity_2.csv"
ABR_DIR = SURV / "authority" / "abr"
MEXT_XLSX = SURV / "guidelines" / "originals" / "mext_school-code-list_20260529.xlsx"
SELECT_CSV = "MANIFEST-select-v1.csv"
SELECT_JSON = "select-v1.json"
SELECT_MD = "SELECT-v1.md"

for _p in (TOOLS, LL1S):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

csv.field_size_limit(10**9)

SEED = "gt-bases-v1-20261021"
SPLIT_SEED = "20261021-ec2"
EVAL_TARGET = 240
EVAL_CAP_FRAC = 0.15
EVAL_MAX_TABLES_PER_LG = 2
DEV_N = 200
MIN_ROWS = {"eval": 20, "trainval": 20, "train": 10}
DENY_FAMILIES_FALLBACK = {"15_food_business"}
SELECT_RULES = [
    "R1 目録: 由来 viol0＝候補 CSV の T1・T2・行 10 以上／reqmiss＝files.csv で見方 f の違反が M-REQUIRED-MISSING の 1 種だけ・"
    "食い違い 0・行 10 以上／fixed＝見方 f の違反 1〜3 種・食い違い 0・行 10 以上・max_diff D1 か D2・違反の code が全部 FIXERS にある",
    "R2 外す: 営業者の名前の様式（DENY_FAMILIES）・確度 低・逸脱が T3／X（MECH の外・BROKEN・見方 f で増えた逸脱。由来 fixed は"
    " MECH に FIX_DERIVED〈直す違反から出る逸脱〉を足す）・照合の記録が引けない",
    "R3 組: 評価の資産の団体→評価（既存）・LoRA の 25 団体→学習（LoRA）・残りは sha256(SPLIT_SEED＋団体コード) mod 10（0〜4 評価・5〜7 学習・8〜9 学習の検証）",
    "R4 行: 評価の側と学習の検証は 20 行以上・学習の側は 10 行以上",
    "R5 1 団体×様式 1 表: 由来の順（viol0→reqmiss→fixed）→ 層（T1→T2）→ sha256(SEED＋pick＋sha256) の順で先頭",
    "R6 団体が単位: 団体の表を由来の順 → 層 → sha256(SEED＋lgpick＋base_id) で並べ（lg_base_rank）、団体の層＝(側, 先頭の表の様式)。"
    "層の中の団体の順（差し替えの順）は sha256(SEED＋stratum＋側＋団体コード)",
    "R7 側の中の団体の引く順: (層の中の順 − 0.5)/層の大きさ（どの先頭の部分も様式の割合に比例）→ sha256(SEED＋draw＋側＋団体コード)",
    "R8 評価の側の要る数: 団体を引く順に回り、その団体の表を lg_base_rank の順に見て様式が floor(CAP×TARGET) に達していない最初の表を取る。"
    "1 周目は 1 団体 1 表・足りなければ 2 周目で 1 団体 2 表まで（同じ表から複数の塊は取らない）・TARGET 表まで",
    "R9 学習の検証の側は団体を引く順に DEV_N 表までを開発用（wave=dev）。学習の側は全部を wave=train（確かめの後）",
    "R10 差し替え: verify で落ちた評価の側の表は、同じ層の中の順の次の、まだ使っていない団体の、lg_base_rank で最初の表（様式の上限の内）を機械的に取る",
]

MECH = {"H-LEGACY", "H-NORMALIZED", "H-ORDER", "V-TRAILING-SPACE", "E-ENC-UTF16", "E-NEWLINE-MIX", "S-EMPTY-ROW",
        "S-TITLE-ROWS", "V-FORMULA", "S-MULTISHEET", "S-HIDDEN-ROWCOL", "H-NONSTD"}
BROKEN = {"V-LATLON-OUT-OF-RANGE", "V-LATLON-SWAPPED", "V-DATE-COERCED", "V-DATE-SERIAL", "V-EXP-NOTATION", "V-ADDR-SERIAL",
          "V-NONNUM-IN-NUMCOL", "S-DUP-ROW"}

FIX_DERIVED = {"V-WIDTH-MIX", "V-LATLON-NONNUM", "V-TIME-FORMAT-MIX", "V-TEL-FORMAT-MIX", "V-THOUSAND-SEP"}
ORIGINS = ("viol0", "reqmiss", "fixed")
SPLIT_DIR = {"評価（既存の評価の資産）": "eval-assets", "評価": "eval", "学習（LoRA の 25 団体）": "train-lora", "学習": "train",
             "学習の検証": "trainval"}
SIDE = {"評価（既存の評価の資産）": "eval", "評価": "eval", "学習（LoRA の 25 団体）": "train", "学習": "train",
        "学習の検証": "trainval"}
KEEP_LEVELS = {"exact", "sample_variant", "conflict_variant", "normalized", "legacy"}
DROP_LEVELS = {"unmatched", "empty_header"}

LEGACY_JOINS = {"地方公共団体名": ("都道府県名", "市区町村名")}
JOIN_REASON = "H-LEGACY-JOIN"

SEL_COLS = ["base_id", "origin", "side", "split", "family", "family_name", "book", "pref", "lg_code", "lg", "in_eval_assets",
            "in_lora25", "tier", "source", "conf", "container", "encoding", "n_rows", "n_cols", "n_dev_f", "dev_codes",
            "viol_codes_f", "req_missing_names", "license_class", "sha256", "path", "url", "release_bundle", "orig_bytes",
            "local_copy", "n_alt", "lg_base_rank", "stratum", "stratum_n", "stratum_rank", "draw_rank", "eval_plan", "eval_order",
            "wave",
            "rec_src", "header_row", "ext", "header_masked", "base_path"]
STATE_STAGES = ("fetch", "normalize", "fix", "check", "verify")

def hkey(*parts: str) -> int:
    return int(hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest(), 16)

def sha256_of(p: Path | str) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def md5_of(p: Path | str) -> str:
    return hashlib.md5(Path(p).read_bytes()).hexdigest()

def read_csv(p: Path | str) -> list[dict]:
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def write_csv(p: Path | str, cols: list[str], rows: list[dict]) -> None:
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

def _md3():
    ""
    if str(MD3S) not in sys.path:
        sys.path.insert(0, str(MD3S))
    import lora_train_data as ltd
    return ltd

def deny_families() -> set[str]:
    try:
        return set(_md3().DENY_FAMILIES)
    except Exception:
        return set(DENY_FAMILIES_FALLBACK)

def split_of(lg: str, evlg: set[str], lora: set[str], seed: str = SPLIT_SEED) -> str:
    ""
    if lg in evlg:
        return "評価（既存の評価の資産）"
    if lg in lora:
        return "学習（LoRA の 25 団体）"
    x = int(hashlib.sha256((seed + lg).encode()).hexdigest(), 16) % 10
    return "評価" if x <= 4 else ("学習" if x <= 7 else "学習の検証")

def dev_tier(devs: list[str], n_dev_f: int, mech: set[str] = MECH) -> str:
    ""
    devs = list(devs)
    if n_dev_f > len(devs):
        devs.append("(見方fで増えた逸脱)")
    if set(devs) & BROKEN:
        return "X"
    if not devs and n_dev_f == 0:
        return "T1"
    if set(devs) <= mech:
        return "T2"
    return "T3"

def eval_assets() -> tuple[dict[str, set[str]], set[str]]:
    ""
    ev: dict[str, set[str]] = defaultdict(set)
    with open(SURV / "profiles" / "fixtures.jsonl", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                if r.get("lg_code"):
                    ev["fixtures"].add(str(r["lg_code"]))
    judge = MOD / "investigations" / "2026-10-16-ll1-llm-plan" / "judge"
    with open(judge / "neg-selection.tsv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r.get("lg_code"):
                ev["neg-selection"].add(str(r["lg_code"]))
    s = (judge / "g19-gold.html").read_text(encoding="utf-8")
    i = s.find('"items": [')
    items, _ = json.JSONDecoder().raw_decode(s, i + len('"items": '))
    gsha = {it["sha256"] for it in items if it.get("sha256")}
    with open(SURV / "profiles" / "corpus-all" / "g19-20261016" / "selection.jsonl", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("sha256") in gsha and r.get("lg_code"):
                ev["g19-gold"].add(str(r["lg_code"]))
    man = json.loads((MOD / "runs" / "lora-data" / "manifest.json").read_text(encoding="utf-8"))
    lora = {str(t["lg_code"]) for t in man["tables"]}
    return dict(ev), lora

def record_order(inputs: Path = INPUTS) -> list[Path]:
    ""
    toks = shlex.split(Path(inputs).read_text(encoding="utf-8"))
    out, take = [], False
    for t in toks:
        if t in ("--first", "--corpus"):
            take = True
            continue
        if t.startswith("--"):
            take = False
            continue
        if take:
            p = Path(t) if os.path.isabs(t) else (TOOLS / t)
            out.append(p.resolve())
    return out

def load_records(paths: list[Path], want: set[str]) -> dict[str, dict]:
    ""
    got: dict[str, dict] = {}
    key = b'"path": "'
    for fn in paths:
        with open(fn, "rb") as f:
            for line in f:
                i = line.find(key)
                if i < 0:
                    continue
                j = line.find(b'"', i + len(key))
                try:
                    p = json.loads(line[i + len(key) - 1:j + 1])
                except Exception:
                    continue
                if p not in want or p in got:
                    continue
                r = json.loads(line)
                if r.get("status") != "profiled":
                    continue
                got[p] = {"src": f"{fn.parent.name}/{fn.name}", "sha256": r.get("sha256"), "header_row": r.get("header_row"),
                          "ext": r.get("ext"), "header_masked": bool(r.get("header_masked")), "n_rows": r.get("n_rows"),
                          "n_cols": r.get("n_cols"), "book": (r.get("dataset") or {}).get("book"),
                          "family": (r.get("dataset") or {}).get("family"),
                          "columns": [{"name": c.get("name"), "item": c.get("item"), "level": c.get("level"),
                                       "checks": c.get("checks") or [], "requirement": c.get("requirement")}
                                      for c in (r.get("columns") or [])],
                          "issues": [{k: e.get(k) for k in ("code", "level", "column", "count", "difficulty", "item", "note",
                                                            "parts", "kahi", "denom")} for e in r.get("issues", [])]}
    return got

def view_f(rec: dict, file_date: str | None) -> list[dict]:
    from conformance import checks as ck
    iss = [{k: v for k, v in e.items() if v is not None} for e in rec["issues"]]
    return ck.treat_issues(iss, rec.get("book"), "f", file_date)

def read_file_dates(p: Path = FILE_DATES) -> dict[str, str]:
    if not Path(p).exists():
        return {}
    return {r["sha256"]: r["date"] for r in read_csv(p)}

def release_locations(want: set[str], relidx: Path = RELIDX) -> dict[str, tuple[str, int, str]]:
    ""
    loc: dict[str, tuple[str, int, str]] = {}
    for mf in sorted(relidx.glob("files-*.tsv.gz")):
        with gzip.open(mf, "rt", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r["kind"] == "orig" and r["path"] in want:
                    loc.setdefault(r["path"], (r["bundle"], int(r["bytes"]), r["sha256"]))
    return loc

def bundle_bytes(relidx: Path = RELIDX) -> dict[str, int]:
    return {r["bundle"]: int(r["raw_bytes"] or 0) for r in csv.DictReader(open(relidx / "bundles-all.tsv", encoding="utf-8"),
                                                                           delimiter="\t")}

def choose_bases(catalog: list[dict], seed: str = SEED) -> list[dict]:
    ""
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in catalog:
        groups[(r["lg_code"], r["family"])].append(r)
    out = []
    for _, grp in sorted(groups.items()):
        grp = sorted(grp, key=lambda r: (ORIGINS.index(r["origin"]), r["tier"], hkey(seed, "pick", r["sha256"])))
        b = dict(grp[0])
        b["n_alt"] = len(grp) - 1
        b["base_id"] = f"{b['lg_code']}_{b['sha256'][:12]}"
        out.append(b)
    return out

def rank_strata(bases: list[dict], seed: str = SEED) -> None:
    ""
    by_lg: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for b in bases:
        by_lg[(b["side"], b["lg_code"])].append(b)
    lead = {}
    for k, grp in by_lg.items():
        grp.sort(key=lambda b: (ORIGINS.index(b["origin"]), b["tier"], hkey(seed, "lgpick", b["base_id"])))
        for i, b in enumerate(grp, 1):
            b["lg_base_rank"] = i
        lead[k] = grp[0]
    strata: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for k, b0 in lead.items():
        strata[(k[0], b0["family"])].append(k)
    lgr: dict[tuple[str, str], tuple[str, int, int]] = {}
    for (side, fam), ks in strata.items():
        ks.sort(key=lambda k: hkey(seed, "stratum", k[0], k[1]))
        for i, k in enumerate(ks, 1):
            lgr[k] = (f"{side}|{fam}", i, len(ks))
    draw = {}
    for side in {k[0] for k in lead}:
        ks = sorted((k for k in lead if k[0] == side),
                    key=lambda k: ((lgr[k][1] - 0.5) / lgr[k][2], hkey(seed, "draw", k[0], k[1])))
        for i, k in enumerate(ks, 1):
            draw[k] = i
    for b in bases:
        k = (b["side"], b["lg_code"])
        b["stratum"], b["stratum_rank"], b["stratum_n"] = lgr[k]
        b["draw_rank"] = draw[k]

def _lg_bases(bases: list[dict], side: str) -> dict[str, list[dict]]:
    by: dict[str, list[dict]] = defaultdict(list)
    for b in bases:
        if b["side"] == side:
            by[b["lg_code"]].append(b)
    for grp in by.values():
        grp.sort(key=lambda b: int(b["lg_base_rank"]))
    return by

def plan_eval(bases: list[dict], target: int = EVAL_TARGET, cap_frac: float = EVAL_CAP_FRAC,
              max_tables_per_lg: int = EVAL_MAX_TABLES_PER_LG) -> dict:
    ""
    cap = math.floor(cap_frac * target)
    by = _lg_bases(bases, "eval")
    for grp in by.values():
        for b in grp:
            b["eval_plan"], b["eval_order"] = "", ""
    order = sorted(by, key=lambda lg: int(by[lg][0]["draw_rank"]))
    used_lg: Counter = Counter()
    fam: Counter = Counter()
    taken: list[dict] = []
    skipped_cap = 0
    for pas in range(1, max_tables_per_lg + 1):
        for lg in order:
            if len(taken) >= target:
                break
            if used_lg[lg] != pas - 1:
                continue
            b = next((x for x in by[lg] if not x["eval_plan"] and fam[x["family"]] < cap), None)
            if b is None:
                skipped_cap += 1
                continue
            used_lg[lg] += 1
            fam[b["family"]] += 1
            b["eval_plan"] = f"p{pas}"
            taken.append(b)
            b["eval_order"] = len(taken)
    n_assets_out = len({b["lg_code"] for b in taken if not b["in_eval_assets"]})
    lead_taken = sum(1 for b in taken if int(b["lg_base_rank"]) == 1)
    return {"target": target, "cap_per_family": cap, "taken": len(taken), "short": max(0, target - len(taken)),
            "by_pass": dict(Counter(b["eval_plan"] for b in taken)), "lg": len(used_lg),
            "lg_outside_assets": n_assets_out, "by_family": dict(sorted(fam.items())),
            "by_origin": dict(Counter(b["origin"] for b in taken)), "lead_base_taken": lead_taken,
            "skipped_by_cap": skipped_cap}

def plan_waves(bases: list[dict], dev_n: int = DEV_N) -> None:
    ""
    for b in bases:
        b["wave"] = ""
        if b["side"] == "eval" and b.get("eval_plan"):
            b["wave"] = "eval"
        elif b["side"] == "train":
            b["wave"] = "train"
    tv = sorted([b for b in bases if b["side"] == "trainval"], key=lambda b: (int(b["draw_rank"]), int(b["lg_base_rank"])))
    for b in tv[:dev_n]:
        b["wave"] = "dev"

def replacement_for(bases: list[dict], failed: dict, used_ids: set[str], lg_count: Counter, fam_count: Counter,
                    cap: int, bad_ids: set[str] | None = None) -> dict | None:
    ""
    fam = Counter(fam_count)
    fam[failed["family"]] -= 1
    by = _lg_bases(bases, failed["side"])
    lgs = sorted({b["lg_code"] for b in bases if b["side"] == failed["side"] and b["stratum"] == failed["stratum"]
                  and int(b["stratum_rank"]) > int(failed["stratum_rank"]) and lg_count[b["lg_code"]] == 0},
                 key=lambda lg: int(by[lg][0]["stratum_rank"]))
    for lg in lgs:
        b = next((x for x in by[lg] if x["base_id"] not in used_ids and x["base_id"] not in (bad_ids or set())
                  and fam[x["family"]] < cap), None)
        if b is not None:
            return b
    return None

def second_table_for(bases: list[dict], failed: dict, used_ids: set[str], lg_count: Counter, fam_count: Counter,
                     cap: int, bad_ids: set[str] | None = None,
                     max_tables_per_lg: int = EVAL_MAX_TABLES_PER_LG) -> dict | None:
    ""
    fam = Counter(fam_count)
    fam[failed["family"]] -= 1
    by = _lg_bases(bases, failed["side"])
    lgs = sorted((lg for lg in by if lg != failed["lg_code"] and 0 < lg_count[lg] < max_tables_per_lg),
                 key=lambda lg: int(by[lg][0]["draw_rank"]))
    for lg in lgs:
        b = next((x for x in by[lg] if x["base_id"] not in used_ids and x["base_id"] not in (bad_ids or set())
                  and fam[x["family"]] < cap), None)
        if b is not None:
            return b
    return None

def r10_status(verify: dict[str, dict], normalize: dict[str, dict], fix: dict[str, dict]) -> dict[str, str]:
    ""
    st = {k: v.get("status", "") for k, v in verify.items()}
    for d in (normalize, fix):
        for k, v in d.items():
            if v.get("status") == "fail":
                st[k] = "fail"
    return st

def effective_plan(sel: list[dict], verify_status: dict[str, str], cap: int) -> list[dict]:
    ""
    plan = [r for r in sel if r["eval_plan"]]
    used = {r["base_id"] for r in plan}
    lgc = Counter(r["lg_code"] for r in plan)
    famc = Counter(r["family"] for r in plan)
    bad = {k for k, v in verify_status.items() if v == "fail"}
    out = []
    for r in sorted(plan, key=lambda r: int(r["eval_order"])):
        cur = r
        while verify_status.get(cur["base_id"]) == "fail":
            nb, rule = replacement_for(sel, cur, used, lgc, famc, cap, bad), "R10"
            if nb is None:
                nb, rule = second_table_for(sel, cur, used, lgc, famc, cap, bad), "second-table"
            if nb is None:
                rule = "none"
            out.append({"failed": cur["base_id"], "replacement": nb["base_id"] if nb else "",
                        "eval_plan": "p2" if rule == "second-table" else r["eval_plan"],
                        "eval_order": r["eval_order"], "stratum": cur["stratum"], "rule": rule})
            famc[cur["family"]] -= 1
            lgc[cur["lg_code"]] -= 1
            if nb is None:
                break
            used.add(nb["base_id"])
            lgc[nb["lg_code"]] += 1
            famc[nb["family"]] += 1
            cur = nb
    return out

def apply_replacements(rows: list[dict], reps: list[dict]) -> None:
    ""
    by = {r["base_id"]: r for r in rows}
    for r in rows:
        r.setdefault("replaced_by", "")
        r.setdefault("replaces", "")
    for x in reps:
        f = by.get(x["failed"])
        if f is None:
            continue
        f["eval_plan"], f["eval_order"], f["replaced_by"] = "", "", x["replacement"]
        nb = by.get(x["replacement"]) if x["replacement"] else None
        if nb is not None:
            nb["eval_plan"], nb["eval_order"], nb["wave"], nb["replaces"] = x["eval_plan"], x["eval_order"], "eval", x["failed"]

def base_path(b: dict) -> str:
    return f"bases/{SPLIT_DIR[b['split']]}/{b['family']}/{b['base_id']}.csv"

def build_catalog(cands: list[dict], files_rows: list[dict], records: dict[str, dict], file_dates: dict[str, str],
                  evlg: set[str], lora: set[str], deny: set[str], loc: dict[str, tuple], st: Counter) -> list[dict]:
    ""
    cat = []

    def add(r: dict, origin: str, tier: str, rec: dict, viol: list[str]) -> None:
        split = split_of(r["lg_code"], evlg, lora)
        side = SIDE[split]
        if int(r["n_rows"] or 0) < MIN_ROWS[side]:
            st[f"drop:{origin}:rows<{MIN_ROWS[side]}"] += 1
            return
        parent = r["path"].split("#", 1)[0]
        if r.get("source") in ("fixtures", "domain-expansion"):
            bundle, nbytes, local = "（手元）", (REPO / parent).stat().st_size if (REPO / parent).exists() else "", 1
        else:
            hit = loc.get(parent)
            if not hit:
                st[f"drop:{origin}:no-release"] += 1
                return
            bundle, nbytes = hit[0], hit[1]
            local = int((G14_STAGE / bundle.removesuffix(".tar.zst") / parent).exists())
        cat.append({
            "origin": origin, "side": side, "split": split, "family": r["family"], "family_name": r.get("family_name", ""),
            "book": r.get("book") or rec.get("book") or "", "pref": r.get("pref", ""), "lg_code": r["lg_code"],
            "lg": r.get("lg", ""), "in_eval_assets": int(r["lg_code"] in evlg), "in_lora25": int(r["lg_code"] in lora),
            "tier": tier, "source": r.get("source", ""), "conf": r.get("conf", ""), "container": r.get("container", ""),
            "encoding": r.get("encoding", ""), "n_rows": int(r["n_rows"] or 0), "n_cols": int(r["n_cols"] or 0),
            "n_dev_f": r.get("n_dev_f", r.get("n_dev", "")), "dev_codes": r.get("dev_codes", ""), "viol_codes_f": ";".join(viol),
            "req_missing_names": r.get("req_missing_names", ""), "license_class": r.get("license_class", ""),
            "sha256": rec["sha256"], "path": r["path"], "url": r.get("url", ""), "release_bundle": bundle,
            "orig_bytes": nbytes, "local_copy": local, "rec_src": rec["src"], "header_row": rec["header_row"],
            "ext": rec["ext"], "header_masked": int(rec["header_masked"])})

    for r in cands:
        t = r["tier"][:2]
        if t not in ("T1", "T2") or r["rows_ge10"] != "1":
            continue
        if r["family"] in deny:
            st["drop:viol0:deny-family"] += 1
            continue
        rec = records.get(r["path"])
        if not rec:
            st["drop:viol0:no-record"] += 1
            continue
        add(r, "viol0", t, rec, [])

    for r in files_rows:
        rec = records.get(r["path"])
        origin = r["_origin"]
        if r["family"] in deny:
            st[f"drop:{origin}:deny-family"] += 1
            continue
        if not rec:
            st[f"drop:{origin}:no-record"] += 1
            continue
        iss = view_f(rec, file_dates.get(rec["sha256"] or "") or None)
        viol = sorted({e["code"] for e in iss if e["level"] == "violation"})
        amb = {e["code"] for e in iss if e["level"] == "ambiguous"}
        devs = sorted({e["code"] for e in iss if e["level"] == "deviation"})
        if amb:
            st[f"drop:{origin}:ambiguous"] += 1
            continue
        tier = dev_tier(devs, int(r["n_dev"] or 0), MECH | FIX_DERIVED if origin == "fixed" else MECH)
        if tier not in ("T1", "T2"):
            st[f"drop:{origin}:tier-{tier}"] += 1
            continue
        if origin == "reqmiss" and viol != ["M-REQUIRED-MISSING"]:
            st["drop:reqmiss:viol-not-reqmissing-only"] += 1
            continue
        if origin == "fixed" and (not viol or set(viol) - set(FIXERS)):
            st["drop:fixed:viol-not-fixable"] += 1
            continue
        r2 = dict(r, n_dev_f=r["n_dev"], dev_codes=";".join(devs))
        add(r2, origin, tier, rec, viol)
    return cat

def files_targets(files_csv: Path, cand_paths: set[str]) -> list[dict]:
    ""
    out = []
    with open(files_csv, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["status"] != "profiled" or r["conf"] not in ("high", "medium") or r["path"] in cand_paths:
                continue
            nv, na = int(r["n_viol_f"] or 0), int(r["n_amb_f"] or 0)
            if na or int(r["n_rows"] or 0) < 10 or not nv:
                continue
            if nv == 1 and int(r["req_missing"] or 0) > 0:
                r["_origin"] = "reqmiss"
            elif nv <= 3 and r["max_diff"] in ("D1", "D2"):
                r["_origin"] = "fixed"
            else:
                continue
            out.append({k: r[k] for k in ("source", "pref", "lg_code", "lg", "family", "family_name", "conf", "container",
                                          "encoding", "n_rows", "n_cols", "n_dev", "req_missing_names", "path", "url",
                                          "_origin")})
    return out

def license_of(urls: set[str]) -> dict[str, str]:
    ""
    p = (SURV / "catalog" / "url-license.csv.gz")
    if not p.exists():
        return {}
    ok = {"CC BY 4.0", "CC BY 2.1 JP", "CC BY（版なし）", "CC BY（版が食い違う）", "PDL1.0", "CC0"}
    cond = {"CC の条件つき（NC・ND・SA）", "CC 以外の公開ライセンス（GFDL・ODC-By）"}
    dsub = {"html:www.pref.ehime.jp": "D1", "html:data.city.yokohama.lg.jp": "D1", "html:data.city.kyoto.lg.jp": "D2",
            "html:www.pref.fukushima.lg.jp": "D3", "html:www.city.okayama.jp": "D3", "html:www.city.asaka.lg.jp": "D4",
            "html:www.town.horonobe.lg.jp": "D4", "tokyo_api:spec.api.metro.tokyo.lg.jp": "D5"}

    def verdict(cl: str, src: str) -> str:
        if cl in ok:
            return "A"
        if cl.startswith("書いていない（欄が空）") and src == "ckan:opendata.pref.chiba.lg.jp":
            return "A'"
        if cl in cond:
            return "B"
        if cl == "欄なし":
            return dsub.get(src, "D6")
        return "C"
    out = {}
    with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["url"] in urls and r["照合した表"] != "0":
                out[r["url"]] = verdict(r["分類"], r["公開の場所"])
    return out

def cmd_select(a) -> int:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    st: Counter = Counter()
    cands = read_csv(a.candidates)
    cand_paths = {r["path"] for r in cands}
    ft = files_targets(Path(a.files), cand_paths)
    st.update(f"files:{r['_origin']}" for r in ft)
    want = cand_paths | {r["path"] for r in ft}
    order = record_order(Path(a.inputs))
    missing = [str(p) for p in order if not p.exists()]
    if missing:
        print(f"🔴 照合の記録が無い: {missing}", file=sys.stderr)
        return 2
    records = load_records(order, want)
    lic = license_of({r["url"] for r in ft})
    for r in ft:
        r["license_class"] = lic.get(r["url"], "")
    loc = release_locations({r["path"].split("#", 1)[0] for r in cands + ft if r.get("source") == "corpus"}, Path(a.relidx))
    ev, lora = eval_assets()
    evlg = set().union(*ev.values())
    deny = deny_families()
    fdates = read_file_dates(Path(a.file_dates))
    cat = build_catalog(cands, ft, records, fdates, evlg, lora, deny, loc, st)
    bases = choose_bases(cat, a.seed)
    rank_strata(bases, a.seed)
    ev_plan = plan_eval(bases)
    plan_waves(bases)
    asset_tag = {lg: ";".join(k for k, v in sorted(ev.items()) if lg in v) for lg in evlg}
    for b in bases:
        b["in_eval_assets"] = asset_tag.get(b["lg_code"], "")
        b["base_path"] = base_path(b)
    bases.sort(key=lambda b: (b["side"], b["draw_rank"], b["lg_base_rank"]))

    with open(out / "records.jsonl", "w", encoding="utf-8") as f:
        for b in bases:
            f.write(json.dumps({"base_id": b["base_id"], **records[b["path"]]}, ensure_ascii=False) + "\n")
    bb = bundle_bytes(Path(a.relidx))
    waves = {}
    for w in ("dev", "eval", "train"):
        wb = [b for b in bases if b["wave"] == w]
        need = {b["release_bundle"] for b in wb if not b["local_copy"]}
        waves[w] = {"tables": len(wb), "local": sum(1 for b in wb if b["local_copy"]), "bundles": len(need),
                    "bundle_bytes": sum(bb.get(x, 0) for x in need), "by_origin": dict(Counter(b["origin"] for b in wb)),
                    "lg": len({b["lg_code"] for b in wb})}
    cand_pick = {r["sha256"] for r in cands if r["base_pick"] == "1"}
    summary = {
        "version": "select-v1", "at": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "seed": a.seed,
        "script": {"path": os.path.relpath(__file__, REPO), "md5": md5_of(__file__),
                   "git_head": subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True,
                                              text=True).stdout.strip()},
        "split_seed": SPLIT_SEED, "rules": SELECT_RULES,
        "params": {"EVAL_TARGET": EVAL_TARGET, "EVAL_CAP_FRAC": EVAL_CAP_FRAC, "EVAL_MAX_TABLES_PER_LG": EVAL_MAX_TABLES_PER_LG,
                   "DEV_N": DEV_N, "MIN_ROWS": MIN_ROWS, "DENY_FAMILIES": sorted(deny), "FIXERS": sorted(FIXERS)},
        "inputs": {"candidates": {"path": os.path.relpath(a.candidates, REPO), "md5": md5_of(a.candidates)},
                   "files_csv": {"path": os.path.relpath(a.files, REPO), "bytes": Path(a.files).stat().st_size},
                   "records": [os.path.relpath(p, REPO) for p in order], "eval_assets_lg": {k: len(v) for k, v in ev.items()},
                   "eval_assets_union": len(evlg), "lora25": len(lora)},
        "counts": dict(sorted(st.items())), "catalog": len(cat),
        "catalog_by_origin": dict(Counter(r["origin"] for r in cat)), "bases": len(bases),
        "bases_by_side_origin": {f"{s}|{o}": n for (s, o), n in sorted(Counter((b["side"], b["origin"]) for b in bases).items())},
        "lg_by_side": {s: len({b["lg_code"] for b in bases if b["side"] == s}) for s in ("eval", "train", "trainval")},
        "eval_plan": ev_plan, "waves": waves,
        "same_as_cand_base_pick": sum(1 for b in bases if b["sha256"] in cand_pick),
    }
    write_csv(out / SELECT_CSV, SEL_COLS, bases)
    (out / SELECT_JSON).write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if a.repo_copy:
        write_csv(GT / SELECT_CSV, SEL_COLS, bases)
        (GT / SELECT_MD).write_text(select_md(summary, md5_of(GT / SELECT_CSV), md5_of(out / SELECT_JSON), bases, bb),
                                    encoding="utf-8")
    write_manifest(out)
    print(json.dumps({k: summary[k] for k in ("catalog", "catalog_by_origin", "bases", "bases_by_side_origin", "lg_by_side",
                                              "eval_plan", "waves")}, ensure_ascii=False))
    return 0

def select_md(s: dict, csv_md5: str, json_md5: str, bases: list[dict], bb: dict[str, int]) -> str:
    ""
    def gb(n: int) -> str:
        return f"{n / 1e9:.1f} GB"

    def union(ws: set[str]) -> tuple[int, int]:
        need = {b["release_bundle"] for b in bases if b["wave"] in ws and not b["local_copy"]}
        return len(need), sum(bb.get(x, 0) for x in need)
    ep = s["eval_plan"]
    lines = ["---", "type: investigation", "status: active", "priority: high", f"last_updated: {s['at'][:10]}", "---", "",
             "# 土台の選びの版 select-v1（落とす前に commit する版）", "",
             f"作った時刻 {s['at']}・台本 `{s['script']['path']}`（md5 {s['script']['md5']}・HEAD {s['script']['git_head'][:9]}）・"
             f"主の種 `{s['seed']}`・組の種 `{s['split_seed']}`。原本は開いていない（照合の記録の列名・code と索引だけを読んだ）。",
             f"一覧 `{SELECT_CSV}`（md5 {csv_md5}・{len(bases)} 行・セルの値なし）。全部の数は repo の外の `{SELECT_JSON}`（md5 {json_md5}）。",
             "", "## 規則（回す前に決めた。変えるなら版を上げる）", ""]
    lines += [f"- {r}" for r in s["rules"]]
    lines += ["", "## 数", "", f"- 目録 {s['catalog']} 表（由来ごと {s['catalog_by_origin']}）→ 土台（1 団体×様式 1 表）{s['bases']} 表",
              f"- 側×由来 {s['bases_by_side_origin']}", f"- 団体 {s['lg_by_side']}",
              f"- 評価の側の要る数（R8）: 目標 {ep['target']}・様式の上限 {ep['cap_per_family']}・取った {ep['taken']}"
              f"（不足 {ep['short']}・周ごと {ep['by_pass']}・団体 {ep['lg']}・うち評価の資産の外 {ep['lg_outside_assets']}・"
              f"団体の先頭の表 {ep['lead_base_taken']}・上限で飛ばした {ep['skipped_by_cap']}）",
              f"- 評価の側の由来 {ep['by_origin']}", f"- 評価の側の様式 {ep['by_family']}", "",
              "| wave | 表 | 手元 | 落とす束 | 束の大きさ（展開前） |", "|---|---:|---:|---:|---:|"]
    for w, v in s["waves"].items():
        lines.append(f"| {w} | {v['tables']} | {v['local']} | {v['bundles']} | {gb(v['bundle_bytes'])} |")
    for ws in (("dev", "eval"), ("dev", "eval", "train")):
        n, b = union(set(ws))
        lines.append(f"| {'+'.join(ws)}（束の重なりを除く） | | | {n} | {gb(b)} |")
    lines += ["", "## 外した数（R1・R2・R4）", "", f"- {s['counts']}",
              f"- 候補 CSV の base_pick と同じ表を選んだ土台: {s['same_as_cand_base_pick']}", ""]
    return "\n".join(lines) + "\n"

def load_select(out: Path) -> list[dict]:
    return read_csv(out / SELECT_CSV)

def load_effective(out: Path) -> list[dict]:
    ""
    rows = load_select(out)
    rp = out / "replacements.csv"
    apply_replacements(rows, read_csv(rp) if rp.exists() else [])
    return rows

def state(out: Path, stage: str) -> dict[str, dict]:
    p = out / "state" / f"{stage}.jsonl"
    d: dict[str, dict] = {}
    if p.exists():
        with open(p, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                d[r["base_id"]] = r
    return d

def put_state(out: Path, stage: str, rec: dict) -> None:
    p = out / "state" / f"{stage}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = dict(rec, at=dt.datetime.now().astimezone().isoformat(timespec="seconds"))
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")

def write_manifest(out: Path) -> None:
    ""
    rows = load_select(out)
    st = {s: state(out, s) for s in STATE_STAGES}
    cols = SEL_COLS + [f"{s}_status" for s in STATE_STAGES] + ["n_changes", "n_fixed", "n_flags", "verify_reason",
                                                             "replaced_by", "replaces"]
    rp = out / "replacements.csv"
    apply_replacements(rows, read_csv(rp) if rp.exists() else [])
    for r in rows:
        for s in STATE_STAGES:
            r[f"{s}_status"] = st[s].get(r["base_id"], {}).get("status", "")
        r["n_changes"] = st["normalize"].get(r["base_id"], {}).get("n_changes", "")
        r["n_fixed"] = st["fix"].get(r["base_id"], {}).get("n_fixed", "")
        r["n_flags"] = st["check"].get(r["base_id"], {}).get("n_flags", "")
        r["verify_reason"] = st["verify"].get(r["base_id"], {}).get("reason", "")
    write_csv(out / "MANIFEST.csv", cols, rows)

def records_of(out: Path) -> dict[str, dict]:
    with open(out / "records.jsonl", encoding="utf-8") as f:
        return {r["base_id"]: r for r in map(json.loads, f)}

def stage_roots(out: Path) -> list[Path]:
    return [G14_STAGE] + sorted(out.glob("fetch-*/stage"))

def locate(row: dict, out: Path) -> Path | None:
    parent = row["path"].split("#", 1)[0]
    if row["source"] in ("fixtures", "domain-expansion") or row["release_bundle"].startswith("（"):
        p = REPO / parent
        return p if p.exists() else None
    for root in stage_roots(out):
        p = root / row["release_bundle"].removesuffix(".tar.zst") / parent
        if p.exists():
            return p
    return None

def cmd_fetch(a) -> int:
    out = Path(a.out)
    rows = [r for r in load_effective(out) if r["wave"] in a.wave.split(",")]
    todo = [r for r in rows if locate(r, out) is None]
    bb = bundle_bytes(Path(a.relidx))
    per: dict[str, list] = defaultdict(list)
    loc = release_locations({r["path"].split("#", 1)[0] for r in todo}, Path(a.relidx))
    for r in todo:
        parent = r["path"].split("#", 1)[0]
        hit = loc.get(parent)
        if hit and all(x["path"] != parent for x in per[hit[0]]):
            per[hit[0]].append({"path": parent, "bytes": hit[1], "sha256": hit[2]})
    work = out / f"fetch-{a.wave.replace(',', '-')}"
    work.mkdir(parents=True, exist_ok=True)
    bundles = {b: {"bytes": bb.get(b, 0), "prio": 0, "rows": per[b]} for b in sorted(per)}
    (work / "bundles.json").write_text(json.dumps(bundles, ensure_ascii=False), encoding="utf-8")
    (work / "targets.jsonl").touch()
    s = {"wave": a.wave, "tables": len(rows), "already_local": len(rows) - len(todo), "to_fetch": len(todo),
         "bundles": len(bundles), "bundle_bytes": sum(v["bytes"] for v in bundles.values()),
         "want_bytes": sum(x["bytes"] for v in bundles.values() for x in v["rows"]), "go": bool(a.go)}
    print(json.dumps(s, ensure_ascii=False))
    if not a.go or not bundles:
        return 0
    if os.getloadavg()[0] >= 7.5:
        print("🔴 load1 ≥ 7.5。待ってからやり直す（負荷の門）", file=sys.stderr)
        return 2
    cmd = ["nice", "-n", "19", sys.executable, str(CD1S / "g14_bprime.py"), "fetch", "--work", str(work), "--no-profile",
           "--max-load", "8", "--jobs", str(a.jobs)]
    rc = subprocess.run(cmd, cwd=str(SURV), env=dict(os.environ, G14_SURVEY_ROOT=str(SURV))).returncode
    for r in rows:
        put_state(out, "fetch", {"base_id": r["base_id"], "status": "ok" if locate(r, out) else "missing"})
    write_manifest(out)
    return rc

def read_original(row: dict, out: Path, td: str) -> tuple[list[str], list[list[str]]] | str:
    ""
    import g19_sample as g19
    from conformance import readers
    from conformance.schema_index import norm_exact
    p = locate(row, out)
    if p is None:
        return "原本が無い（まだ落としていない）"
    member = row["path"].partition("#")[2]
    if member:
        p = g19._member(p, member, td)
        if p is None:
            return "ZIP の中に無い"
    if sha256_of(p) != row["sha256"]:
        return "sha256 が記録と違う"
    sel = {"ext": row["ext"], "header_row": int(row["header_row"]), "header_masked": row["header_masked"] in ("1", 1, True),
           "n_rows": int(row["n_rows"]), "n_cols": int(row["n_cols"])}
    got = g19.read_like_profile(Path(p), sel, readers, norm_exact)
    if isinstance(got, str):
        return got
    header, rows = got
    w = len(header)
    return header, [[("" if v is None else str(v)) for v in (list(r) + [""] * (w - len(r)))[:w]] for r in rows]

def legacy_joins(header: list[str], rec_cols: list[dict]) -> dict[int, int]:
    ""
    if len(rec_cols) != len(header):
        return {}
    out = {}
    for item, (first, second) in LEGACY_JOINS.items():
        hit = [i for i, c in enumerate(rec_cols) if c.get("item") == item and (c.get("level") or "") in KEEP_LEVELS]
        if len(hit) != 2 or any((rec_cols[i].get("level") or "") != "legacy" for i in hit):
            continue
        by_name = {(header[i] or ""): i for i in hit}
        if set(by_name) == {first, second}:
            out[by_name[second]] = by_name[first]
    return out

def column_map(header: list[str], rec_cols: list[dict], item_order: dict[str, int] | None = None
               ) -> tuple[list[tuple[int, str]], list[str]] | str:
    ""
    if len(rec_cols) != len(header):
        return f"記録の列の数が違う（{len(rec_cols)}/{len(header)}）"
    joined_first = set(legacy_joins(header, rec_cols).values())
    keep, dropped, seen = [], [], set()
    for i, (h, c) in enumerate(zip(header, rec_cols, strict=True)):
        if (c.get("name") or "") != (h or ""):
            return f"記録の列名と読んだ列名が違う（列 {i}）"
        if i in joined_first:
            continue
        lvl = c.get("level") or ("empty_header" if not h else "unmatched")
        if lvl in DROP_LEVELS or not c.get("item"):
            dropped.append(h)
            continue
        if lvl not in KEEP_LEVELS:
            return f"整えられない列の対応（{lvl}）"
        if c["item"] in seen:
            return "同じ項目に 2 列が当たる"
        seen.add(c["item"])
        keep.append((i, c["item"]))
    if not keep:
        return "標準の列が無い"
    if item_order:
        keep.sort(key=lambda x: (item_order.get(x[1], 10**6), x[0]))
    return keep, dropped

def item_order_of(family: str, index) -> dict[str, int]:
    out = {}
    for k, it in enumerate(index.current[family].items):
        n = str(it.item_no)
        out[it.name] = int(n) if n.isdigit() else 10**5 + k
    return out

def normalize_rows(header: list[str], rows: list[list[str]], keep: list[tuple[int, str]],
                   joins: dict[int, int] | None = None) -> tuple[list[str], list[list[str]], list[dict]]:
    ""
    joins = joins or {}
    out_h = ["orig_row"] + [name for _, name in keep]
    out_rows, changes = [], []
    for ri, r in enumerate(rows, 1):
        o = [str(ri)]
        for ci, name in keep:
            v = r[ci] if ci < len(r) else ""
            if ci in joins:
                w = (r[joins[ci]] if joins[ci] < len(r) else "") + v
                s = w.strip()
                if s != v:
                    changes.append({"orig_row": ri, "column": name, "before": v, "after": s,
                                    "reason": JOIN_REASON if w != v else "V-TRAILING-SPACE", "stage": "normalize"})
                o.append(s)
                continue
            s = v.strip()
            if s != v:
                changes.append({"orig_row": ri, "column": name, "before": v, "after": s, "reason": "V-TRAILING-SPACE",
                                "stage": "normalize"})
            o.append(s)
        out_rows.append(o)
    return out_h, out_rows, changes

JOIN_STAT_KEYS = ("rows", "both_empty", "first_empty", "second_empty", "second_starts_with_first", "space_at_junction")

def join_stats(header: list[str], rows: list[list[str]], joins: dict[int, int], changes: list[dict]) -> list[dict]:
    ""
    out = []
    for ci, fi in sorted(joins.items()):
        c = Counter({k: 0 for k in JOIN_STAT_KEYS})
        for r in rows:
            f, s = (r[fi] if fi < len(r) else ""), (r[ci] if ci < len(r) else "")
            c["rows"] += 1
            if not f.strip() and not s.strip():
                c["both_empty"] += 1
                continue
            c["first_empty"] += not f.strip()
            c["second_empty"] += not s.strip()
            c["second_starts_with_first"] += bool(f.strip()) and s.strip().startswith(f.strip())
            c["space_at_junction"] += f != f.rstrip() or s != s.lstrip()
        out.append({"first": header[fi], "second": header[ci], "first_index": fi, "second_index": ci,
                    "method": "結合（sdsconverter_v12.xlsm と同じ: 1 つ目＋2 つ目をそのまま足す）",
                    "changed_cells": sum(1 for x in changes if x["reason"] == JOIN_REASON), **dict(c)})
    return out

CHANGE_COLS = ["orig_row", "column", "before", "after", "reason", "stage"]
FLAG_COLS = ["orig_row", "column", "check", "reason", "detail"]

def paths_of(out: Path, row: dict) -> dict[str, Path]:
    base = out / row["base_path"]
    return {"base": base, "meta": base.with_suffix(".meta.json"), "changes": base.with_suffix(".changes.csv"),
            "flags": out / "flags" / f"{row['base_id']}.flags.csv"}

def read_base(p: Path) -> tuple[list[str], list[list[str]]]:
    with open(p, encoding="utf-8", newline="") as f:
        rd = list(csv.reader(f))
    return rd[0], rd[1:]

def write_base(p: Path, header: list[str], rows: list[list[str]]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)

def selected_rows(out: Path, wave: str | None) -> list[dict]:
    rows = load_effective(out)
    if wave:
        rows = [r for r in rows if r["wave"] in wave.split(",")]
    return rows

def cmd_normalize(a) -> int:
    out = Path(a.out)
    recs = records_of(out)
    try:
        drop_pat = _md3().DROP_COLS
    except Exception as e:
        print(f"🔴 lora_train_data の DROP_COLS が読めない: {e}", file=sys.stderr)
        return 2
    from conformance.schema_index import SchemaIndex
    index = SchemaIndex()
    c = Counter()
    with tempfile.TemporaryDirectory(prefix="gtb_") as td:
        for row in selected_rows(out, a.wave):
            got = read_original(row, out, td)
            if isinstance(got, str):
                c["missing" if got.startswith("原本が無い") else "fail"] += 1
                if not got.startswith("原本が無い"):
                    put_state(out, "normalize", {"base_id": row["base_id"], "status": "fail", "reason": got})
                continue
            header, rows = got
            cm = column_map(header, recs[row["base_id"]]["columns"], item_order_of(row["family"], index))
            if isinstance(cm, str):
                put_state(out, "normalize", {"base_id": row["base_id"], "status": "fail", "reason": cm})
                c["fail"] += 1
                continue
            keep, dropped = cm
            joins = legacy_joins(header, recs[row["base_id"]]["columns"])
            oh, orows, changes = normalize_rows(header, rows, keep, joins)
            pth = paths_of(out, row)
            write_base(pth["base"], oh, orows)
            write_csv(pth["changes"], CHANGE_COLS, changes)
            meta = {"base_id": row["base_id"], "origin": row["origin"], "split": row["split"], "family": row["family"],
                    "lg_code": row["lg_code"], "sha256": row["sha256"], "path": row["path"], "url": row["url"],
                    "license_class": row["license_class"], "record_src": row["rec_src"],
                    "columns": [{"orig_index": i, "orig_name": header[i], "name": n} for i, n in keep],
                    "dropped_columns": dropped, "chunk_drop_columns": [n for _, n in keep if drop_pat.search(n)],
                    "required_missing": [x for x in row["req_missing_names"].split(";") if x],
                    "n_rows": len(orows), "n_changes_normalize": len(changes),
                    "legacy_joins": join_stats(header, rows, joins, changes),
                    "stages": {"normalize": dt.datetime.now().astimezone().isoformat(timespec="seconds")}}
            pth["meta"].write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            put_state(out, "normalize", {"base_id": row["base_id"], "status": "ok", "n_changes": len(changes),
                                         "n_join_cells": sum(1 for x in changes if x["reason"] == JOIN_REASON)})
            c["ok"] += 1
            c["legacy_join"] += bool(joins)
    write_manifest(out)
    print(json.dumps(dict(c), ensure_ascii=False))
    return 0

_FW = {chr(c): chr(c - 0xFEE0) for c in list(range(0xFF10, 0xFF1A)) + list(range(0xFF21, 0xFF3B)) + list(range(0xFF41, 0xFF5B))}
_HW_KANA_RUN = re.compile(r"[\uFF61-\uFF9F]+")
_ENV = re.compile(r"[①-⓿Ⅰ-ⅿ㈀-㏿❶-➓]")
_DASHES = "‐‑‒–—―−－ー"

def _fw_alnum(s: str) -> str:
    return "".join(_FW.get(ch, ch) for ch in s)

def _date_slash(s: str) -> str:
    m = re.fullmatch(r"([0-9]{4})/([0-9]{1,2})/([0-9]{1,2})", s)
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else s

def _date_hyphen(s: str) -> str:
    return re.sub(rf"(?<=[0-9])[{_DASHES}](?=[0-9])", "-", s)

def _time(s: str) -> str:
    t = s.replace("：", ":")
    m = re.fullmatch(r"([0-9]{1,2}):([0-9]{2})", t)
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else t

def _lgcode5(s: str) -> str:
    from conformance import checks as ck
    return s + ck.lgcode_checkdigit(s) if re.fullmatch(r"[0-9]{5}", s) else s

def _lgcode_zero(s: str) -> str:
    return "0" + s if re.fullmatch(r"[0-9]{5}", s) else s

def _number(s: str) -> str:
    t = _fw_alnum(s)
    return t.replace(",", "") if re.fullmatch(r"-?[0-9]{1,3}(,[0-9]{3})+(\.[0-9]+)?", t) else t

def _tel_char(s: str) -> str:
    t = s.replace("（", "(").replace("）", ")")
    return re.sub(rf"(?<=[0-9])[{_DASHES}\s　](?=[0-9])", "-", t)

FIXERS = {
    "F-FULLWIDTH-ALNUM": _fw_alnum,
    "F-HALFWIDTH-KANA": lambda s: _HW_KANA_RUN.sub(lambda m: unicodedata.normalize("NFKC", m.group(0)), s),
    "F-ENV-CHAR": lambda s: _ENV.sub(lambda m: unicodedata.normalize("NFKC", m.group(0)), s),
    "F-DATE-SLASH": _date_slash,
    "F-DATE-HYPHEN-CHAR": _date_hyphen,
    "F-TIME": _time,
    "F-ID-UPPER-NEW": str.lower,
    "F-ID-UPPER-CD": str.lower,
    "F-LGCODE-5DIGIT": _lgcode5,
    "F-LGCODE-LEADING-ZERO": _lgcode_zero,
    "F-NUMBER": _number,
    "F-TEL-CHAR": _tel_char,
    "F-KANA": lambda s: "".join(chr(ord(ch) + 0x60) if "ぁ" <= ch <= "ゖ" else ch for ch in s),
    "F-MACHIAZA-HYPHEN": lambda s: s.replace("-", "") if re.fullmatch(r"[0-9]{4}-?[0-9]{3}", s) else s,
}
FIX_ORDER = list(FIXERS)

class CellChecker:
    ""

    def __init__(self, family: str, book: str, lg_code: str | None, file_date: str | None, index=None):
        from conformance import checks as ck
        from conformance.schema_index import SchemaIndex
        self.ck = ck
        self.index = index or SchemaIndex()
        self.T = self.index.current[family]
        self.by_name = {it.name: it for it in self.T.items}
        self.book, self.lg, self.fd = book or self.T.book, lg_code, file_date

    def violations(self, colname: str, v: str) -> set[str]:
        ck = self.ck
        acc = ck.Acc()
        it = self.by_name.get(colname)
        if it is not None:
            ck.check_column(colname, it, [v], self.book, self.index, acc, set(), {"checked": 0, "bad": 0}, lg_publisher=self.lg)
        dateish = any(k in colname for k in ("日", "年月", "date", "Date", "更新", "時点"))
        ck.check_generic(colname, [v], acc, set(), dateish)
        return {e["code"] for e in ck.treat_issues(acc.out(), self.book, "f", self.fd) if e["level"] == "violation"}

def fix_cells(header: list[str], rows: list[list[str]], codes: set[str], violations) -> tuple[list[list[str]], list[dict], Counter]:
    ""
    out = [list(r) for r in rows]
    changes, st = [], Counter()
    for ci, name in enumerate(header):
        if name == "orig_row":
            continue
        for r in out:
            v = r[ci]
            if not v:
                continue
            bad = violations(name, v)
            if not bad:
                continue
            st["cells_bad"] += 1
            if bad - codes - set(FIXERS):
                st["cells_unfixable"] += 1
                continue
            t = v
            for code in FIX_ORDER:
                if code in bad:
                    t = FIXERS[code](t)
            if t != v and not violations(name, t):
                r[ci] = t
                changes.append({"orig_row": int(r[0]), "column": name, "before": v, "after": t,
                                "reason": "FIX:" + "+".join(c for c in FIX_ORDER if c in bad), "stage": "fix"})
                st["cells_fixed"] += 1
            else:
                st["cells_not_fixed"] += 1
    return out, changes, st

def cmd_fix(a) -> int:
    out = Path(a.out)
    fd = read_file_dates(Path(a.file_dates))
    from conformance.schema_index import SchemaIndex
    index = SchemaIndex()
    c = Counter()
    for row in selected_rows(out, a.wave):
        if row["origin"] != "fixed" or state(out, "normalize").get(row["base_id"], {}).get("status") != "ok":
            continue
        pth = paths_of(out, row)
        header, rows = read_base(pth["base"])
        chk = CellChecker(row["family"], row["book"], row["lg_code"], fd.get(row["sha256"]) or None, index)
        new, ch, st = fix_cells(header, rows, set(row["viol_codes_f"].split(";")), chk.violations)
        write_base(pth["base"], header, new)
        old = read_csv(pth["changes"])
        write_csv(pth["changes"], CHANGE_COLS, old + ch)
        ok = st["cells_unfixable"] == 0 and st["cells_not_fixed"] == 0
        put_state(out, "fix", {"base_id": row["base_id"], "status": "ok" if ok else "fail", "n_fixed": st["cells_fixed"],
                               "reason": "" if ok else f"直らないセル {st['cells_unfixable'] + st['cells_not_fixed']}"})
        c["ok" if ok else "fail"] += 1
    write_manifest(out)
    print(json.dumps(dict(c), ensure_ascii=False))
    return 0

def _nfkc(s: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or ""))

def _col(header: list[str], *names: str) -> int | None:
    for n in names:
        if n in header:
            return header.index(n)
    return None

def _num(s: str) -> float | None:
    try:
        return float(unicodedata.normalize("NFKC", s).replace(",", ""))
    except (ValueError, AttributeError):
        return None

def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    d = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(min(1.0, d)))

def chk1_shape(header, rows, ctx) -> list[dict]:
    ""
    from conformance import checks as ck
    out = []
    for ci, name in enumerate(header[1:], 1):
        vals = [(r[0], r[ci]) for r in rows if r[ci]]
        if len(vals) < ctx.get("shape_min_n", 10):
            continue
        shp = Counter(ck.shape(v) for _, v in vals)
        top, n = shp.most_common(1)[0]
        if n / len(vals) < ctx.get("shape_major", 0.8) or n == len(vals):
            continue
        out += [{"orig_row": ro, "column": name, "check": 1, "reason": "shape-outlier", "detail": f"major={n}/{len(vals)}"}
                for ro, v in vals if ck.shape(v) != top]
    return out

def _latlon(header, rows) -> list[tuple[str, float, float]]:
    la, lo = _col(header, "緯度"), _col(header, "経度")
    if la is None or lo is None:
        return []
    pts = []
    for r in rows:
        a, b = _num(r[la]), _num(r[lo])
        if a is not None and b is not None:
            pts.append((r[0], a, b))
    return pts

def chk2_coord(header, rows, ctx) -> list[dict]:
    ""
    pts = _latlon(header, rows)
    if len(pts) < 3:
        return []
    med = (sorted(p[1] for p in pts)[len(pts) // 2], sorted(p[2] for p in pts)[len(pts) // 2])
    km = ctx.get("coord_km", 50.0)
    return [{"orig_row": ro, "column": "緯度", "check": 2, "reason": "far-from-median", "detail": f"{_km(med, (a, b)):.0f}km"}
            for ro, a, b in pts if _km(med, (a, b)) > km]

def load_gsi(p: Path) -> dict[str, list[tuple[str, float | None, float | None]]]:
    ""
    d: dict[str, list] = defaultdict(list)
    for r in read_csv(p):
        d[_nfkc(r["都道府県名及び市町村名"])].append((_nfkc(r["施設・場所名"]), _num(r["緯度"]), _num(r["経度"])))
    return d

def chk3_gsi(header, rows, ctx) -> list[dict]:
    ""
    if not ctx["family"].startswith("03") or ctx.get("gsi") is None:
        return []
    key = _nfkc(ctx.get("pref_name", "") + ctx.get("lg_name", ""))
    ref = ctx["gsi"].get(key)
    if not ref:
        return []
    by_name = defaultdict(list)
    for n, la, lo in ref:
        by_name[n].append((la, lo))
    ni, la_i, lo_i = _col(header, "名称"), _col(header, "緯度"), _col(header, "経度")
    out = []
    if ni is None:
        return []
    for r in rows:
        n = _nfkc(r[ni])
        if not n:
            continue
        if n not in by_name:
            out.append({"orig_row": r[0], "column": "名称", "check": 3, "reason": "gsi-name-not-found", "detail": ""})
            continue
        if la_i is not None and lo_i is not None:
            a, b = _num(r[la_i]), _num(r[lo_i])
            cand = [p for p in by_name[n] if p[0] is not None and p[1] is not None]
            if a is not None and b is not None and cand:
                d = min(_km((a, b), p) for p in cand)
                if d > ctx.get("gsi_km", 0.5):
                    out.append({"orig_row": r[0], "column": "緯度", "check": 3, "reason": "gsi-coord-differs",
                                "detail": f"{d * 1000:.0f}m"})
    return out

ADDR_COLS = ("所在地_連結表記", "住所", "教育機関_学校所在地_連結表記")

def chk4_addr_pref(header, rows, ctx) -> list[dict]:
    ""
    ai = _col(header, *ADDR_COLS)
    prefs = ctx.get("pref_names") or []
    if ai is None or not prefs:
        return []
    pn, ln, kind = ctx.get("pref_name", ""), ctx.get("lg_name", ""), ctx.get("lg_kind", "")
    out = []
    for r in rows:
        s = _nfkc(r[ai])
        if not s:
            continue
        hit = next((p for p in prefs if s.startswith(_nfkc(p))), None)
        if hit and pn and hit != pn:
            out.append({"orig_row": r[0], "column": header[ai], "check": 4, "reason": "other-prefecture", "detail": ""})
        elif hit and kind and kind != "都道府県" and ln and not s[len(_nfkc(hit)):].startswith(_nfkc(ln)):
            out.append({"orig_row": r[0], "column": header[ai], "check": 4, "reason": "other-municipality", "detail": ""})
    return out

_KAN = {c: i for i, c in enumerate("〇一二三四五六七八九")}

def _kan2num(s: str) -> str:
    ""
    def conv(m):
        t = m.group(0)
        if "十" in t:
            a, _, b = t.partition("十")
            return str((_KAN.get(a, 1) if a else 1) * 10 + (_KAN.get(b, 0) if b else 0))
        return "".join(str(_KAN[c]) for c in t)
    return re.sub(r"[〇一二三四五六七八九十]+", conv, s)

def abr_index(rows, lg_code: str, lg_name: str) -> dict[str, set[tuple[str, str]]]:
    ""
    d: dict[str, set] = defaultdict(set)
    for r in rows:
        if r["lg_code"] != lg_code and not (lg_name and r["city"] == lg_name and r["ward"]):
            continue
        town = _kan2num(_nfkc(r["ward"] + r["oaza_cho"] + r["chome"] + r["koaza"]))
        d[town].add((r["blk_num"], r["rsdt_num"]))
        m = re.fullmatch(r"(\d+)丁目", _kan2num(_nfkc(r["chome"])))
        if m and not r["koaza"]:
            d[_kan2num(_nfkc(r["ward"] + r["oaza_cho"])) + m.group(1) + "-"].add((r["blk_num"], r["rsdt_num"]))
    return d

def load_abr(lg_code: str, lg_name: str = "", abr_dir: Path | None = None) -> dict[str, set[tuple[str, str]]] | None:
    ""
    import zipfile
    p = (abr_dir or ABR_DIR) / f"mt_rsdtdsp_rsdt_pref{lg_code[:2]}.csv.zip"
    if not p.exists():
        return None
    with zipfile.ZipFile(p) as z, z.open(z.namelist()[0]) as f:
        return abr_index(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")), lg_code, lg_name)

def chk5_abr(header, rows, ctx) -> list[dict]:
    ""
    ai = _col(header, *ADDR_COLS)
    abr = ctx.get("abr")
    if ai is None or not abr:
        return []
    head = _nfkc(ctx.get("pref_name", "") + ctx.get("lg_name", ""))
    names = sorted(abr, key=len, reverse=True)
    out = []
    for r in rows:
        s = _kan2num(_nfkc(r[ai]))
        s = s[len(head):] if s.startswith(head) else s
        town = next((n for n in names if n and s.startswith(n)), None)
        if town is None:
            continue
        m = re.match(r"(\d+)(?:番|-)(\d+)", s[len(town):])
        if not m:
            continue
        if (m.group(1), m.group(2)) not in abr[town]:
            out.append({"orig_row": r[0], "column": header[ai], "check": 5, "reason": "abr-rsdt-not-found", "detail": ""})
    return out

def chk6_lgcode(header, rows, ctx) -> list[dict]:
    ""
    ci = _col(header, "全国地方公共団体コード")
    lg = ctx.get("lg_code")
    if ci is None or not lg:
        return []
    return [{"orig_row": r[0], "column": header[ci], "check": 6, "reason": "lgcode-other", "detail": ""}
            for r in rows if r[ci] and re.fullmatch(r"[0-9]{6}", r[ci]) and r[ci] != lg]

def chk7_neardup(header, rows, ctx) -> list[dict]:
    ""
    ni, ai = _col(header, "名称", "学校名"), _col(header, *ADDR_COLS)
    if ni is None or ai is None:
        return []
    g = defaultdict(list)
    for r in rows:
        k = (_nfkc(r[ni]), _nfkc(r[ai]))
        if all(k):
            g[k].append(r[0])
    return [{"orig_row": ro, "column": header[ni], "check": 7, "reason": "near-duplicate", "detail": f"n={len(L)}"}
            for L in g.values() if len(L) > 1 for ro in L]

_PAIRS = (("開始日", "終了日"), ("開始日時", "終了日時"), ("開始時間", "終了時間"), ("開館時間", "閉館時間"),
          ("開始時刻", "終了時刻"), ("受付開始時間", "受付終了時間"))

def chk8_datetime(header, rows, ctx) -> list[dict]:
    ""
    asof = ctx.get("asof", "2026-10-21")
    out = []
    for ci, name in enumerate(header[1:], 1):
        if "日" not in name and "年月" not in name:
            continue
        for r in rows:
            m = re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", r[ci])
            if not m:
                continue
            if r[ci] > asof:
                out.append({"orig_row": r[0], "column": name, "check": 8, "reason": "future-date", "detail": ""})
            elif m.group(1) < "1900":
                out.append({"orig_row": r[0], "column": name, "check": 8, "reason": "before-1900", "detail": ""})
    for a_name, b_name in _PAIRS:
        for h in header:
            b = h[: -len(a_name)] + b_name if h.endswith(a_name) else None
            ai, bi = header.index(h), (_col(header, b) if b else None)
            if bi is None:
                continue
            for r in rows:
                x, y = r[ai], r[bi]
                if x and y and len(x) == len(y) and re.fullmatch(r"[0-9:\-T ]+", x + y) and x > y:
                    out.append({"orig_row": r[0], "column": h, "check": 8, "reason": "start-after-end", "detail": b})
    return out

def chk9_population(header, rows, ctx) -> list[dict]:
    ""
    if not ctx["family"].startswith("04"):
        return []
    ti, mi, fi = _col(header, "総人口"), _col(header, "男性"), _col(header, "女性")
    age_m = [i for i, h in enumerate(header) if re.fullmatch(r"\d+(-\d+)?歳(以上)?の男性", h)]
    age_f = [i for i, h in enumerate(header) if re.fullmatch(r"\d+(-\d+)?歳(以上)?の女性", h)]
    out = []
    for r in rows:
        nums = {i: _num(r[i]) for i in range(1, len(header)) if r[i]}
        for i, v in nums.items():
            if v is not None and v < 0 and header[i] in {"総人口", "男性", "女性"} | {header[j] for j in age_m + age_f}:
                out.append({"orig_row": r[0], "column": header[i], "check": 9, "reason": "negative", "detail": ""})
        t, m_, f_ = (nums.get(ti) if ti is not None else None, nums.get(mi) if mi is not None else None,
                     nums.get(fi) if fi is not None else None)
        if None not in (t, m_, f_) and abs(t - (m_ + f_)) > 1e-9:
            out.append({"orig_row": r[0], "column": "総人口", "check": 9, "reason": "total!=male+female", "detail": ""})
        for idx, tot_i, lab in ((age_m, mi, "男性"), (age_f, fi, "女性")):
            full = idx and tot_i is not None and all(nums.get(i) is not None for i in idx) and nums.get(tot_i) is not None
            if full and abs(sum(nums[i] for i in idx) - nums[tot_i]) > 1e-9:
                out.append({"orig_row": r[0], "column": lab, "check": 9, "reason": "age-sum!=total", "detail": ""})
    return out

def load_mext(p: Path) -> dict[str, str]:
    ""
    import openpyxl
    wb = openpyxl.load_workbook(p, read_only=True)
    d = {}
    for ws in wb.worksheets:
        hdr = None
        for row in ws.iter_rows(values_only=True):
            if hdr is None:
                if row and row[0] == "学校コード":
                    hdr = list(row)
                continue
            if row and row[0]:
                d[str(row[0]).strip()] = _nfkc(str(row[hdr.index("学校名")] or ""))
    return d

def chk10_school(header, rows, ctx) -> list[dict]:
    ""
    if not ctx["family"].startswith("24") or not ctx.get("mext"):
        return []
    ci, ni = _col(header, "学校コード"), _col(header, "学校名")
    if ci is None:
        return []
    ref, out = ctx["mext"], []
    for r in rows:
        code = r[ci].strip()
        if not code:
            continue
        if code not in ref:
            out.append({"orig_row": r[0], "column": "学校コード", "check": 10, "reason": "school-code-not-found", "detail": ""})
        elif ni is not None and r[ni] and _nfkc(r[ni]) != ref[code]:
            out.append({"orig_row": r[0], "column": "学校名", "check": 10, "reason": "school-name-differs", "detail": ""})
    return out

CHECKS = [chk1_shape, chk2_coord, chk3_gsi, chk4_addr_pref, chk5_abr, chk6_lgcode, chk7_neardup, chk8_datetime,
          chk9_population, chk10_school]

def run_checks(header: list[str], rows: list[list[str]], ctx: dict) -> list[dict]:
    flags = []
    for f in CHECKS:
        flags += f(header, rows, ctx)
    return sorted(flags, key=lambda x: (int(x["orig_row"]), x["column"], x["check"]))

def cmd_check(a) -> int:
    out = Path(a.out)
    from conformance.schema_index import SchemaIndex
    index = SchemaIndex()
    gsi = load_gsi(GSI_CSV) if GSI_CSV.exists() else None
    mext = load_mext(MEXT_XLSX) if MEXT_XLSX.exists() else None
    abr_cache: dict[str, dict | None] = {}
    c = Counter()
    for row in selected_rows(out, a.wave):
        if state(out, "normalize").get(row["base_id"], {}).get("status") != "ok":
            continue
        pth = paths_of(out, row)
        header, rows = read_base(pth["base"])
        info = index.lg_info(row["lg_code"])
        if row["lg_code"] not in abr_cache:
            abr_cache[row["lg_code"]] = load_abr(row["lg_code"], info.get("name", "")) if _col(header, *ADDR_COLS) else None
        ctx = {"family": row["family"], "lg_code": row["lg_code"], "lg_name": info.get("name", ""),
               "pref_name": info.get("pref_name", ""), "lg_kind": info.get("kind", ""),
               "pref_names": sorted(set(index.pref_names.values())), "gsi": gsi, "mext": mext,
               "abr": abr_cache[row["lg_code"]], "asof": a.asof}
        flags = run_checks(header, rows, ctx)
        write_csv(pth["flags"], FLAG_COLS, flags)
        by = Counter(f["check"] for f in flags)
        refs = {"gsi": bool(gsi and ctx["family"].startswith("03") and gsi.get(_nfkc(ctx["pref_name"] + ctx["lg_name"]))),
                "abr": bool(ctx["abr"]), "mext": bool(mext and ctx["family"].startswith("24"))}
        cells = {(f["orig_row"], f["column"]) for f in flags}
        nonblank = sum(1 for r in rows for v in r[1:] if v)
        put_state(out, "check", {"base_id": row["base_id"], "status": "ok", "n_flags": len(flags),
                                 "by_check": {str(k): v for k, v in sorted(by.items())}, "refs": refs,
                                 "flag_cells": len(cells), "nonblank_cells": nonblank,
                                 "flag_cells_by_check": {str(k): len({(f["orig_row"], f["column"]) for f in flags
                                                                      if f["check"] == k}) for k in sorted(by)}})
        c["tables"] += 1
        c["flags"] += len(flags)
        c.update(f"check{k}" for k in by.elements())
    write_manifest(out)
    summ = flags_summary(load_effective(out), state(out, "check"))
    write_csv(out / "flags-summary.csv", FLAG_SUMMARY_COLS, summ)
    print(json.dumps(dict(c), ensure_ascii=False))
    return 0

FLAG_SUMMARY_COLS = ["side", "family", "check", "tables", "flag_cells", "nonblank_cells", "share"]

def flags_summary(rows: list[dict], chk: dict[str, dict]) -> list[dict]:
    ""
    agg: dict[tuple[str, str, str], Counter] = defaultdict(Counter)
    for r in rows:
        s = chk.get(r["base_id"])
        if not s or s.get("status") != "ok":
            continue
        for fam in (r["family"], "（全部）"):
            for k, v in [("all", s.get("flag_cells", 0))] + list((s.get("flag_cells_by_check") or {}).items()):
                a = agg[(r["side"], fam, k)]
                a["flag_cells"] += v
            for k in ["all"] + [str(i) for i in range(1, 11)]:
                a = agg[(r["side"], fam, k)]
                a["tables"] += 1
                a["nonblank_cells"] += s.get("nonblank_cells", 0)
    out = []
    for (side, fam, k), a in sorted(agg.items(), key=lambda x: (x[0][0], x[0][1], x[0][2] != "all", x[0][2].zfill(2))):
        if k != "all" and not a["flag_cells"]:
            continue
        out.append({"side": side, "family": fam, "check": k, "tables": a["tables"], "flag_cells": a["flag_cells"],
                    "nonblank_cells": a["nonblank_cells"],
                    "share": f"{a['flag_cells'] / a['nonblank_cells']:.4f}" if a["nonblank_cells"] else ""})
    return out

def reprofile(header: list[str], rows: list[list[str]], row: dict, file_date: str | None, index=None) -> dict:
    ""
    from conformance import checks as ck
    from conformance import profile_files as pfm
    from conformance.schema_index import SchemaIndex
    index = index or SchemaIndex()
    with tempfile.TemporaryDirectory(prefix="gtv_") as td:
        p = Path(td) / f"{row['base_id']}.csv"
        write_base(p, header[1:], [r[1:] for r in rows])
        e = {"abspath": str(p), "path": row["base_path"], "source": "corpus", "lg_code": row["lg_code"],
             "hints": [row["family"]], "hint_source": "catalog-title", "lg_method": "manifest"}
        rec = pfm.profile_one(index, e)
    iss = ck.treat_issues(rec.get("issues", []), (rec.get("dataset") or {}).get("book"), "f", file_date)
    return {"family": (rec.get("dataset") or {}).get("family"), "status": rec.get("status"), "n_rows": rec.get("n_rows"),
            "viol": sorted({i["code"] for i in iss if i["level"] == "violation"}),
            "amb": sorted({i["code"] for i in iss if i["level"] == "ambiguous"}),
            "dev": sorted({i["code"] for i in iss if i["level"] == "deviation"})}

def judge_reprofile(rp: dict, row: dict) -> str:
    ""
    allowed = {"M-REQUIRED-MISSING"} if row["origin"] == "reqmiss" else set()
    why = []
    if rp["status"] != "profiled" or rp["family"] != row["family"]:
        why.append(f"様式が違う（{rp['family']}）")
    if set(rp["viol"]) - allowed:
        why.append("違反 " + ";".join(sorted(set(rp["viol"]) - allowed)))
    if rp["amb"]:
        why.append("食い違い " + ";".join(rp["amb"]))
    left = set(rp["dev"]) & (MECH | FIX_DERIVED)
    if left:
        why.append("整えるはずの逸脱 " + ";".join(sorted(left)))
    return "・".join(why)

def diff_against_original(orig_header: list[str], orig_rows: list[list[str]], meta_cols: list[dict],
                          base_header: list[str], base_rows: list[list[str]], changes: list[dict]) -> dict:
    ""
    ch = {(int(c["orig_row"]), c["column"]): c for c in changes}
    first_before = {}
    for c in changes:
        first_before.setdefault((int(c["orig_row"]), c["column"]), c["before"])
    pos = {n: i for i, n in enumerate(base_header)}
    unexplained = phantom = 0
    seen = set()
    for br in base_rows:
        ro = int(br[0])
        orow = orig_rows[ro - 1] if 0 < ro <= len(orig_rows) else None
        if orow is None:
            unexplained += 1
            continue
        for mc in meta_cols:
            ov, bv = orow[mc["orig_index"]], br[pos[mc["name"]]]
            k = (ro, mc["name"])
            if k in ch:
                seen.add(k)
                if first_before[k] != ov or ch[k]["after"] != bv or ov == bv:
                    phantom += 1
            elif ov != bv:
                unexplained += 1
    phantom += len(set(ch) - seen)
    rows_ok = sorted(int(r[0]) for r in base_rows) == list(range(1, len(orig_rows) + 1))
    return {"unexplained": unexplained, "phantom": phantom, "rows_ok": rows_ok,
            "n_orig": len(orig_rows), "n_base": len(base_rows)}

_CORRUPT = (lambda s: _to_fw(s), lambda s: s + "ｱ", lambda s: s + "①")

def _to_fw(s: str) -> str:
    return "".join(chr(ord(ch) + 0xFEE0) if ch.isascii() and ch.isalnum() else ch for ch in s)

def positive_control(header: list[str], rows: list[list[str]], row: dict, seed: str, prof) -> str:
    ""
    cells = [(ri, ci) for ri, r in enumerate(rows) for ci in range(1, len(header)) if r[ci]]
    if not cells:
        return "no-cell"
    ri, ci = cells[hkey(seed, "pc", row["base_id"]) % len(cells)]
    base_viol = set(prof(header, rows)["viol"])
    for k, f in enumerate(_CORRUPT):
        bad = [list(r) for r in rows]
        bad[ri][ci] = f(bad[ri][ci])
        if bad[ri][ci] == rows[ri][ci]:
            continue
        if set(prof(header, bad)["viol"]) - base_viol:
            return f"ok:{k}"
    return "not-detected"

def cmd_verify(a) -> int:
    out = Path(a.out)
    from conformance.schema_index import SchemaIndex
    index = SchemaIndex()
    fd = read_file_dates(Path(a.file_dates))
    sel = load_select(out)
    norm, fixs = state(out, "normalize"), state(out, "fix")
    c = Counter()
    with tempfile.TemporaryDirectory(prefix="gtb_") as td:
        for row in selected_rows(out, a.wave):
            if norm.get(row["base_id"], {}).get("status") != "ok":
                continue
            if row["origin"] == "fixed" and fixs.get(row["base_id"], {}).get("status") != "ok":
                put_state(out, "verify", {"base_id": row["base_id"], "status": "fail", "reason": "fix が済んでいない・直らない"})
                c["fail"] += 1
                continue
            pth = paths_of(out, row)
            meta = json.loads(pth["meta"].read_text(encoding="utf-8"))
            header, rows = read_base(pth["base"])
            file_date = fd.get(row["sha256"]) or None
            why = []
            rp = reprofile(header, rows, row, file_date, index)
            j = judge_reprofile(rp, row)
            if j:
                why.append("①" + j)
            got = read_original(row, out, td)
            if isinstance(got, str):
                why.append("⑤" + got)
            else:
                d = diff_against_original(got[0], got[1], meta["columns"], header, rows, read_csv(pth["changes"]))
                if d["unexplained"] or d["phantom"]:
                    why.append(f"②changes に無い違い {d['unexplained']}・違いの無い changes {d['phantom']}")
                if not d["rows_ok"]:
                    why.append(f"③行 {d['n_base']}/{d['n_orig']}")
            pc = positive_control(header, rows, row, SEED,
                                  lambda h, r, row=row, fd_=file_date: reprofile(h, r, row, fd_, index))
            if not pc.startswith("ok"):
                why.append("④" + pc)
            st = "ok" if not why else "fail"
            put_state(out, "verify", {"base_id": row["base_id"], "status": st, "reason": "／".join(why), "pc": pc})
            c[st] += 1

    ver = state(out, "verify")
    rep = effective_plan(sel, r10_status(ver, norm, fixs), math.floor(EVAL_CAP_FRAC * EVAL_TARGET))
    for x in rep:
        why = ver.get(x["failed"], {}).get("reason", "")
        for s, d in (("normalize", norm), ("fix", fixs)):
            if not why and d.get(x["failed"], {}).get("status") == "fail":
                why = f"{s}: {d[x['failed']].get('reason', '')}"
        x["reason"] = why
    write_csv(out / "replacements.csv", ["failed", "replacement", "eval_plan", "eval_order", "stratum", "rule", "reason"],
              rep)
    write_manifest(out)
    print(json.dumps({**dict(c), "replacements": len(rep), "by_rule": dict(Counter(x["rule"] for x in rep))},
                     ensure_ascii=False))
    return 0

def cmd_pack(a) -> int:
    out = Path(a.out)
    names = ["MANIFEST.csv", SELECT_CSV, SELECT_JSON, "bases", "flags", "state", "replacements.csv"]
    names = [n for n in names if (out / n).exists()]
    files = [p for n in names for p in ([out / n] if (out / n).is_file() else sorted((out / n).rglob("*")))
             if p.is_file()]
    s = {"files": len(files), "bytes": sum(p.stat().st_size for p in files), "go": bool(a.go)}
    if a.go:
        stamp = dt.datetime.now().strftime("%Y%m%dT%H%M")
        dst = out / "pack" / f"gt-bases-{stamp}.tar.zst"
        dst.parent.mkdir(parents=True, exist_ok=True)
        rc = subprocess.run(["tar", "--zstd", "-cf", str(dst), "-C", str(out), *names]).returncode
        if rc:
            return rc
        s.update(pack=str(dst), pack_bytes=dst.stat().st_size, sha256=sha256_of(dst))
    print(json.dumps(s, ensure_ascii=False))
    return 0

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, wave=True):
        p.add_argument("--out", default=str(OUT))
        if wave:
            p.add_argument("--wave", default="", help="dev・eval・train（, で並べる。空なら全部）")
        p.add_argument("--file-dates", default=str(FILE_DATES))
        p.add_argument("--relidx", default=str(RELIDX))
    s = sub.add_parser("select")
    common(s, wave=False)
    s.add_argument("--candidates", default=str(CANDS))
    s.add_argument("--files", default=str(FILES))
    s.add_argument("--inputs", default=str(INPUTS))
    s.add_argument("--seed", default=SEED)
    s.add_argument("--repo-copy", action="store_true", help="選びの版を repo のこのフォルダにも書く（commit する版）")
    f = sub.add_parser("fetch")
    common(f, wave=False)
    f.add_argument("--wave", default="dev")
    f.add_argument("--jobs", type=int, default=2)
    f.add_argument("--go", action="store_true", help="本当に落とす（無ければ数えるだけ）。確かめの後に")
    for name in ("normalize", "fix", "verify"):
        common(sub.add_parser(name))
    c = sub.add_parser("check")
    common(c)
    c.add_argument("--asof", default="2026-10-21", help="未来の日付の基準（回す前に決めた日）")
    p = sub.add_parser("pack")
    common(p, wave=False)
    p.add_argument("--go", action="store_true")
    a = ap.parse_args(argv)
    return {"select": cmd_select, "fetch": cmd_fetch, "normalize": cmd_normalize, "fix": cmd_fix, "check": cmd_check,
            "verify": cmd_verify, "pack": cmd_pack}[a.cmd](a)

if __name__ == "__main__":
    sys.exit(main())
