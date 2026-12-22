"""基盤表の一覧（MANIFEST.csv と bases/）から、問題（chunks）・正解（answers）・索引（manifest.json）を作る。使い方は README.md。"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import sys
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import inject as inj
import schema as sc

SCHEMA_MANIFEST = "syn-evalset-manifest/1"
N_D, N_S, N_T, BLOCKS = 40, 60, 180, 4
FAMILY_CAP = 0.15
UNSEEN_CHUNK_SHARE = 0.4
MAX_TABLES_PER_LG = 2
SET_ORDER = ("D", "S", "Tp", "L")
TOOL_FILES = ("checks.py", "profile_files.py", "readers.py", "schema_index.py")
Stop = inj.Stop

def _rank(seed: int, *parts: object) -> int:
    return sc.derive_seed(seed, *parts)

def _tables_by_lg(bases: list[sc.Base], seed: int) -> dict[str, list[sc.Base]]:
    out: dict[str, list[sc.Base]] = defaultdict(list)
    for b in bases:
        out[b.lg_code].append(b)
    for lg in out:
        out[lg].sort(key=lambda b: (sc.ORIGIN_ORDER[b.origin], _rank(seed, "table", b.sha256)))
    return dict(out)

def pick(bases: list[sc.Base], n: int, set_name: str, seed: int, cap: float, used_lg: set[str],
         log: dict, max_per_lg: int = MAX_TABLES_PER_LG) -> list[tuple[sc.Base, str]]:
    ""
    lim = max(1, math.floor(cap * n))
    by_lg = _tables_by_lg([b for b in bases if b.lg_code not in used_lg], seed)
    order = sorted(by_lg, key=lambda lg: _rank(seed, "lg", set_name, lg))
    fam: Counter = Counter()
    got: list[tuple[sc.Base, str]] = []
    per_lg: dict[str, list[sc.Base]] = defaultdict(list)
    for lg in order:
        if len(got) >= n:
            break
        b = next((x for x in by_lg[lg] if fam[x.family] < lim), None)
        if b is None:
            log["skipped"]["団体の表が全部 様式の上限"] += 1
            continue
        if b is not by_lg[lg][0]:
            log["skipped"]["由来の順の先頭が様式の上限で 2 番目以後を取った"] += 1
        got.append((b, "primary"))
        fam[b.family] += 1
        per_lg[lg].append(b)
    for lg in order:
        if len(got) >= n:
            break
        if lg not in per_lg or len(per_lg[lg]) >= max_per_lg:
            continue
        have = {x.family for x in per_lg[lg]}
        b = next((x for x in by_lg[lg] if x.family not in have and fam[x.family] < lim and x not in per_lg[lg]), None)
        if b is not None:
            got.append((b, "second-table"))
            fam[b.family] += 1
            per_lg[lg].append(b)
    if len(got) < n:
        raise Stop(3, f"{set_name}: 土台が足りない（{len(got)}/{n}・団体 {len(order)}・様式の上限 {lim}）")
    used_lg |= {b.lg_code for b, _ in got}
    log["family"][set_name] = dict(sorted(fam.items()))
    log["rules"][set_name] = dict(Counter(r for _, r in got))
    return got

def _has_col(root: Path, col: str) -> bool:
    with open(Path(root) / "MANIFEST.csv", encoding="utf-8-sig", newline="") as f:
        return col in (f.readline().strip().split(","))

def from_plan(bases: list[sc.Base], n_s: int, n_t: int, s_ok: set[str], used_lg: set[str],
              log: dict) -> tuple[list, list]:
    ""
    pl = sorted([b for b in bases if b.eval_plan and b.lg_code not in used_lg],
                key=lambda b: (b.eval_order if b.eval_order is not None else 10 ** 9, b.base_id))
    by_lg: dict[str, list[sc.Base]] = defaultdict(list)
    order: list[str] = []
    for b in pl:
        if b.lg_code not in by_lg:
            order.append(b.lg_code)
        by_lg[b.lg_code].append(b)

    def take(n: int, ok, name: str) -> list[tuple[sc.Base, str]]:
        got: list[tuple[sc.Base, str]] = []
        for lg in order:
            if len(got) >= n:
                break
            if lg in used_lg or not ok(lg) or len(got) + len(by_lg[lg]) > n:
                continue
            got += [(b, "primary" if b.eval_plan == "p1" else "second-table") for b in by_lg[lg]]
            used_lg.add(lg)
        if len(got) < n:
            raise Stop(3, f"{name}: 評価側の選びの版（eval_plan）の表が足りない（{len(got)}/{n}）")
        log["family"][name] = dict(sorted(Counter(b.family for b, _ in got).items()))
        log["rules"][name] = dict(Counter(r for _, r in got))
        return got

    s = take(n_s, lambda lg: lg in s_ok, "S")
    t = take(n_t, lambda lg: True, "Tp")
    return s, t

def assign_partitions(chunk_ids: list[str], blocks: list[int | None], set_name: str, seed: int,
                      share: float = UNSEEN_CHUNK_SHARE) -> list[str]:
    ""
    if not 0.0 <= share <= 1.0:
        raise Stop(4, f"見せない区分の割合は 0〜1: {share}")
    n = len(chunk_ids)
    if len(blocks) != n or len(set(chunk_ids)) != n:
        raise Stop(4, "区分を決める塊の id が重なるか、区画の並びと長さが違う")
    rng = random.Random(_rank(seed, "partition", set_name))
    n_u = inj.quota(n, [share, 1.0 - share], rng)[0] if n else 0
    groups: dict = defaultdict(list)
    for i, b in enumerate(blocks):
        groups[b].append(i)
    keys = sorted(groups, key=lambda b: (b is None, b if b is not None else 0))
    per = dict(zip(keys, inj.quota(n_u, [float(len(groups[b])) for b in keys], rng), strict=True)) if keys else {}
    out = ["seen"] * n
    for b in keys:
        if per[b] > len(groups[b]):
            raise Stop(4, f"区画 {b} に配る見せない区分の数 {per[b]} が区画の塊の数を超える")
        order = sorted(groups[b], key=lambda i: _rank(seed, "partition", set_name, chunk_ids[i]))
        for i in order[:per[b]]:
            out[i] = "unseen"
    return out

def windows(n_rows: int, rows: int, k: int, seed: int, sha: str) -> list[int]:
    starts = list(range(0, n_rows - rows + 1, rows))
    rng = random.Random(_rank(seed, "window", sha))
    return sorted(rng.sample(starts, min(k, len(starts))))

def build(a) -> int:
    root = Path(a.ground_truth)
    if not (root / "MANIFEST.csv").exists():
        raise Stop(4, f"MANIFEST.csv が無い: {root}")
    out = Path(a.out)
    if out.exists() and any(out.iterdir()):
        raise Stop(4, f"出力が既にある（消さない。別のフォルダを指す）: {out}")
    cat, cmd5 = inj.load_catalog(a.catalog)
    bases_all = sc.read_manifest(root)
    has_verify = _has_col(root, "verify_status")
    log: dict = {"skipped": Counter(), "family": {}, "rules": {}, "source": {}}
    sets = [x for x in SET_ORDER if x in a.sets.split(",")]
    bases = []
    for b in bases_all:
        if b.family in inj.ltd.DENY_FAMILIES:
            log["skipped"]["個人の名前が入りうる様式"] += 1
        elif b.n_rows < a.min_rows:
            log["skipped"][f"行が {a.min_rows} 未満"] += 1
        elif b.verify_status == "fail":
            log["skipped"]["評価側の verify で落ちた"] += 1
        elif a.require_verified and has_verify and b.verify_status != "ok":
            log["skipped"]["評価側の verify がまだ"] += 1
        else:
            bases.append(b)
    side = defaultdict(list)
    for b in bases:
        side[b.side].append(b)
    s_ok = {b.lg_code for b in side["eval"]} - {b.lg_code for b in side["eval"] if b.in_eval_assets or b.exclude_from_s}
    valid = side["valid"]
    if any(b.wave for b in valid):
        valid = [b for b in valid if b.wave == "dev"]
    learn = side["learn"]
    if any(b.wave for b in learn):
        learn = [b for b in learn if b.wave == "train"]
    plan_mode = any(b.eval_plan for b in side["eval"])
    used: set[str] = set()
    plan: dict = {}
    if "D" in sets:
        plan["D"] = pick(valid, a.n_d, "D", a.seed, a.family_cap, used, log)
        log["source"]["D"] = "seed"
    if "S" in sets or "Tp" in sets:
        if plan_mode:
            plan["S"], plan["Tp"] = from_plan(side["eval"], a.n_s, a.n_t, s_ok, used, log)
            log["source"]["S"] = log["source"]["Tp"] = "eval_plan"
        else:
            plan["S"] = pick([b for b in side["eval"] if b.lg_code in s_ok], a.n_s, "S", a.seed, a.family_cap, used, log)
            plan["Tp"] = pick(side["eval"], a.n_t, "Tp", a.seed, a.family_cap, used, log)
            log["source"]["S"] = log["source"]["Tp"] = "seed"
    if "L" in sets:
        learn = sorted(learn, key=lambda b: _rank(a.seed, "learn", b.sha256))
        plan["L"] = [(b, "primary") for b in (learn[:a.n_learn] if a.n_learn else learn)]
        log["source"]["L"] = "seed"
    sets = [x for x in sets if x in plan]
    hidden = inj.hidden_kinds(a.seed, a.unseen_ratio)
    spec = inj.Spec(clean_ratio=a.clean_ratio, count_weights=tuple(a.count_weights), l4_share=a.l4_share,
                  decoy_ratio=a.decoy_ratio, min_per_kind=a.min_per_kind, max_redraws=a.max_redraws)
    part = out / ".partial"
    part.mkdir(parents=True, exist_ok=True)
    man: dict = {"schema": SCHEMA_MANIFEST, "seed": a.seed, "params": _params(a), "hidden_kinds": hidden,
                 "md5": {"generator": inj.GENERATOR_MD5, "schema": sc.md5_file(HERE / "schema.py"),
                         "build_evalset": sc.md5_file(__file__), "catalog": cmd5,
                         "ground_truth_manifest": sc.md5_file(root / "MANIFEST.csv"),
                         "tool": {f: sc.md5_file(inj.MOD / "opendata-survey" / "tools" / "conformance" / f)
                                  for f in TOOL_FILES}},
                 "sets": {}, "chunks": []}
    for st in sets:
        chunks, answers, rep = make_set(root, plan[st], st, a, cmd5, cat, hidden, spec, log)
        man["sets"][st] = dict(rep, chunks_md5=sc.write_jsonl(part / "chunks" / f"{st}.jsonl", chunks),
                               answers_md5=sc.write_jsonl(part / "answers" / f"{st}.jsonl", answers),
                               lg=len({c["lg_code"] for c in chunks}),
                               origin=dict(sorted(Counter(c["origin"] for c in chunks).items())),
                               selection=dict(sorted(Counter(c["selection"] for c in chunks).items())))
        man["chunks"] += [{k: c[k] for k in ("chunk_id", "set", "base_id", "base_sha256", "lg_code", "family", "book",
                                              "origin", "row_start", "row_nos", "columns", "n_errors", "n_decoys",
                                              "seed", "block", "selection", "partition")} for c in chunks]
    man["built_sets"] = sets
    man["family_cap_basis"] = "T" if log["source"].get("S") == "eval_plan" else "set"
    if "S" in sets and "Tp" in sets:
        man["sets"]["T"] = {"chunk_ids": sorted(c["chunk_id"] for c in man["chunks"] if c["set"] in ("S", "Tp"))}
    man["selection"] = {"skipped": dict(sorted(log["skipped"].items())), "family": log["family"],
                        "rules": log["rules"], "source": log["source"]}
    with open(part / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    res = check_dir(part, root)
    for name in ("chunks", "answers", "manifest.json"):
        os.replace(part / name, out / name)
    shutil.rmtree(part)
    print(json.dumps(res, ensure_ascii=False))
    return 0

def _params(a) -> dict:
    keys = ("n_d", "n_s", "n_t", "n_learn", "blocks", "family_cap", "rows", "min_rows", "chunks_per_table", "clean_ratio",
            "count_weights", "l4_share", "decoy_ratio", "unseen_ratio", "min_per_kind", "sets", "require_verified",
            "max_redraws", "unseen_chunk_share")
    return {k: getattr(a, k) for k in keys}

def make_set(root, picked, st, a, cmd5, cat, hidden, spec, log):
    domain = "learn" if st == "L" else "eval"
    ctxs, k = [], (a.chunks_per_table if st == "L" else 1)
    for b, rule in picked:
        t = sc.read_base_table(root, b)
        if len(t.rows) < a.min_rows:
            raise Stop(3, f"{st}: 土台の行が MANIFEST と違い {a.min_rows} 未満: {b.base_id}")
        rows_eff = min(a.rows, len(t.rows))
        marks = sc.read_cell_marks(root, b)
        for no, start in enumerate(windows(len(t.rows), rows_eff, k, a.seed, b.sha256)):
            c, ni = inj.base_chunk(b, t, marks, st, no, start, sc.derive_seed(a.seed, domain, st, b.sha256, no), cmd5,
                                 rows_eff, rule)
            ctxs.append(inj.make_ctx(c, ni))
    if st == "Tp":
        order = sorted(range(len(ctxs)), key=lambda x: _rank(a.seed, "block", ctxs[x].chunk.chunk_id))
        for rank, x in enumerate(order):
            ctxs[x].chunk.block = rank * a.blocks // len(ctxs)
    if st == "L":
        for c in ctxs:
            inj.set_partition(c.chunk, None)
        sp = inj.Spec(**{**asdict(spec), "exclude_kinds": tuple(hidden)})
        chunks, answers, rep = inj.inject_set(ctxs, st, a.seed, cat, hidden, sp)
    else:
        parts = assign_partitions([c.chunk.chunk_id for c in ctxs], [c.chunk.block for c in ctxs], st, a.seed,
                                  a.unseen_chunk_share)
        chunks, answers, rep = inj.inject_partitions(ctxs, parts, st, a.seed, cat, hidden, spec)
    if st == "Tp":
        rep["blocks"] = dict(sorted(Counter(c["block"] for c in chunks).items()))
    return chunks, answers, rep

def check_dir(d: Path, root: Path | None = None) -> dict:
    ""
    d = Path(d)
    with open(d / "manifest.json", encoding="utf-8") as f:
        man = json.load(f)
    built = man.get("built_sets", list(SET_ORDER))
    data = {}
    for st in built:
        cp, ap = d / "chunks" / f"{st}.jsonl", d / "answers" / f"{st}.jsonl"
        if sc.md5_file(cp) != man["sets"][st]["chunks_md5"] or sc.md5_file(ap) != man["sets"][st]["answers_md5"]:
            raise Stop(2, f"{st}: ファイルの md5 が manifest と違う")
        try:
            ch, an = sc.read_chunks(cp), sc.read_answers(ap)
            sc.validate_set(ch, an)
        except sc.SchemaError as e:
            raise Stop(2, f"{st}: {e}") from e
        if any(c["set"] != st for c in ch):
            raise Stop(2, f"{st}: ほかの組の塊が入っている")
        data[st] = (ch, an)
    sets_lg = {st: {c["lg_code"] for c in data[st][0]} for st in built}
    sets_sha = {st: {c["base_sha256"] for c in data[st][0]} for st in built}
    seeds = [c["seed"] for st in built for c in data[st][0]]
    for x in range(len(built)):
        for y in range(x + 1, len(built)):
            p, q = built[x], built[y]
            if sets_lg[p] & sets_lg[q] or sets_sha[p] & sets_sha[q]:
                raise Stop(2, f"組 {p} と {q} で団体か土台が重なる")
    if len(set(seeds)) != len(seeds):
        raise Stop(2, "塊の種が重なる")
    hidden = set(man["hidden_kinds"])
    if any(a["unseen"] != (a["kind"] in hidden) for st in built for a in data[st][1]):
        raise Stop(2, "見せない種類の印が manifest と違う")
    for st in built:
        _check_partitions(st, data[st][0], data[st][1], man)
    if "L" in data and any(a["kind"] in hidden for a in data["L"][1]):
        raise Stop(2, "学習の組に見せない種類が入っている")
    p = man["params"]
    for st, n in (("D", p["n_d"]), ("S", p["n_s"]), ("Tp", p["n_t"])):
        if st not in data:
            continue
        ch = data[st][0]
        if len(ch) != n or len({c["base_sha256"] for c in ch}) != n:
            raise Stop(2, f"{st}: 塊の数が {len(ch)}（{n} のはず）か、同じ表から 2 塊")
        per_lg = Counter(c["lg_code"] for c in ch)
        if max(per_lg.values()) > MAX_TABLES_PER_LG:
            raise Stop(2, f"{st}: 1 団体から {MAX_TABLES_PER_LG} 表を超えた")
        lim = max(1, math.floor(p["family_cap"] * n))
        per_set = man.get("family_cap_basis") != "T" or st == "D"
        if per_set and max(Counter(c["family"] for c in ch).values()) > lim:
            raise Stop(2, f"{st}: 様式の上限 {lim} を超えた")
        errs = [a for a in data[st][1] if a["is_error"]]
        want = man["sets"][st]["n_layer"]
        got = Counter(a["layer"] for a in errs)
        if {int(k): v for k, v in want.items() if v} != dict(got):
            raise Stop(2, f"{st}: 層ごとの数が割り付けと違う（{dict(got)} / {want}）")
        exact = [len(errs) * r for r in (0.5, 0.25, 0.25)]
        if any(abs(got[lyr] - e) >= 1 for lyr, e in zip(sc.LAYERS, exact, strict=True)):
            raise Stop(2, f"{st}: 層の割合が 5：2.5：2.5 から 1 個以上ずれた（{dict(got)}）")
    if man.get("family_cap_basis") == "T" and "S" in data and "Tp" in data:
        both = data["S"][0] + data["Tp"][0]
        lim = max(1, math.floor(p["family_cap"] * len(both)))
        if max(Counter(c["family"] for c in both).values()) > lim:
            raise Stop(2, f"T: 様式の上限 {lim} を超えた")
    if "Tp" in data:
        blk = Counter(c["block"] for c in data["Tp"][0])
        if sorted(blk) != list(range(p["blocks"])) or max(blk.values()) - min(blk.values()) > 1:
            raise Stop(2, f"Tp の区画が {dict(blk)}")
    if any(c["block"] is not None for st in ("D", "S", "L") if st in data for c in data[st][0]):
        raise Stop(2, "Tp の外の塊に区画がある")
    if root is not None:
        _roundtrip(data, Path(root))
    return {st: {"chunks": len(data[st][0]), "errors": sum(a["is_error"] for a in data[st][1]),
                 "decoys": sum(not a["is_error"] for a in data[st][1]), "lg": len(sets_lg[st])} for st in built}

def _check_partitions(st: str, ch: list[dict], an: list[dict], man: dict) -> None:
    ""
    if any(c["schema"] != sc.SCHEMA_CHUNK for c in ch):
        raise Stop(2, f"{st}: 区分の前の版の塊（{sc.SCHEMA_CHUNK} でない）。作り直す")
    if st == "L":
        if any(c.get("partition") is not None for c in ch):
            raise Stop(2, "学習の組の塊に区分がある")
        return
    p = man["params"]
    if "unseen_chunk_share" not in p:
        raise Stop(2, f"{st}: manifest に区分の割合（unseen_chunk_share）が無い（区分の前の版）。作り直す")
    want = assign_partitions([c["chunk_id"] for c in ch], [c["block"] for c in ch], st, man["seed"],
                             p["unseen_chunk_share"])
    if [c["partition"] for c in ch] != want:
        raise Stop(2, f"{st}: 塊の区分が種から作り直した区分と違う")
    rep = man["sets"][st]
    if rep.get("partition") != dict(Counter(want)) | {x: 0 for x in sc.PARTITIONS if x not in want}:
        raise Stop(2, f"{st}: manifest の区分の数が塊と違う")
    part_of = {c["chunk_id"]: c["partition"] for c in ch}
    for x in sc.PARTITIONS:
        cs = [c for c in ch if c["partition"] == x]
        if sum(c["n_errors"] == 0 for c in cs) != round(len(cs) * p["clean_ratio"]):
            raise Stop(2, f"{st}: 区分 {x} の 0 個の塊の数が割り付けと違う")
        errs = [a for a in an if a["is_error"] and part_of[a["chunk_id"]] == x]
        if any(a["unseen"] != (x == "unseen") for a in errs):
            raise Stop(2, f"{st}: 区分 {x} に違う側の種類の間違いがある")
        got = Counter(a["layer"] for a in errs)
        nl = {int(k): v for k, v in rep["partition_layers"][x].items() if v}
        if nl != dict(got):
            raise Stop(2, f"{st}: 区分 {x} の層の数が割り付けと違う（{dict(got)} / {nl}）")

def _roundtrip(data, root: Path) -> None:
    ""
    bases = {b.base_id: b for b in sc.read_manifest(root)}
    for st in data:
        ch, an = data[st]
        by = defaultdict(list)
        for x in an:
            by[x["chunk_id"]].append(x)
        for c in ch:
            b = bases.get(c["base_id"])
            if b is None or b.sha256 != c["base_sha256"]:
                raise Stop(2, f"{c['chunk_id']}: 土台が MANIFEST に無い")
            t = sc.read_base_table(root, b)
            keep = [t.header.index(h) for h in c["columns"]]
            n = len(c["row_nos"])
            want = [[r[k] for k in keep] for r in t.rows[c["row_start"]:c["row_start"] + n]]
            if t.orig_rows[c["row_start"]:c["row_start"] + n] != c["row_nos"] or sc.restore(c, by[c["chunk_id"]]) != want:
                raise Stop(2, f"{c['chunk_id']}: 元に戻した値が土台と違う")
            ni = sc.no_inject_cells(sc.read_cell_marks(root, b))
            hit = {(x["row"], x["column"]) for x in by[c["chunk_id"]]} & ni
            if hit:
                raise Stop(2, f"{c['chunk_id']}: 入れないセルに入れた {sorted(hit)}")

def check(a) -> int:
    print(json.dumps(check_dir(Path(a.out), Path(a.ground_truth) if a.ground_truth else None), ensure_ascii=False))
    return 0

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--ground-truth", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--catalog", default=str(inj.CATALOG))
    b.add_argument("--seed", type=int, default=inj.SEED)
    b.add_argument("--n-d", type=int, default=N_D)
    b.add_argument("--n-s", type=int, default=N_S)
    b.add_argument("--n-t", type=int, default=N_T, help="T′（T から S を除いた本番）の塊の数")
    b.add_argument("--n-learn", type=int, default=0, help="学習の組の表の数（0 は学習の側の全部）")
    b.add_argument("--blocks", type=int, default=BLOCKS)
    b.add_argument("--family-cap", type=float, default=FAMILY_CAP)
    b.add_argument("--rows", type=int, default=inj.CHUNK_ROWS)
    b.add_argument("--min-rows", type=int, default=10, help="使う表の行の下限")
    b.add_argument("--chunks-per-table", type=int, default=1, help="学習の組だけ。評価の組は 1 表 1 塊")
    b.add_argument("--clean-ratio", type=float, default=inj.CLEAN_RATIO)
    b.add_argument("--count-weights", type=float, nargs="+", default=list(inj.COUNT_WEIGHTS))
    b.add_argument("--l4-share", type=float, default=inj.L4_SHARE)
    b.add_argument("--decoy-ratio", type=float, default=inj.DECOY_RATIO)
    b.add_argument("--unseen-ratio", type=float, default=inj.UNSEEN_RATIO)
    b.add_argument("--min-per-kind", type=int, default=inj.MIN_PER_KIND)
    b.add_argument("--sets", default=",".join(SET_ORDER), help="作る組（例 D だけ: --sets D）")
    b.add_argument("--unseen-chunk-share", type=float, default=UNSEEN_CHUNK_SHARE,
                   help="評価の組（D・S・Tp）で見せない種類だけを入れる塊の割合（決定 26。既定 0.4）")
    b.add_argument("--max-redraws", type=int, default=inj.MAX_REDRAWS,
                   help="割り付けの行き止まりを副の種で引き直す上限（0 なら引き直さない＝前の版の止まり方）")
    b.add_argument("--allow-unverified", dest="require_verified", action="store_false",
                   help="評価側の verify_status が ok でない土台も使う（開発だけ。既定は verify の列があれば ok だけ）")
    c = sub.add_parser("check")
    c.add_argument("--out", required=True)
    c.add_argument("--ground-truth")
    a = ap.parse_args(argv)
    try:
        return {"build": build, "check": check}[a.cmd](a)
    except Stop as x:
        print(f"止めた（rc {x.rc}）: {x.msg}", file=sys.stderr)
        return x.rc
    except sc.SchemaError as x:
        print(f"止めた（rc 2）: {x}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    sys.exit(main())
