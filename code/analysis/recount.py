#!/usr/bin/env python3
"""セルごとの採点の記録（results/scores/）から、本論文の表5-1〜表5-4 の値を計算し直すプログラム。

使い方（repo の根で）:
  python3 code/analysis/recount.py                 計算して、記録してある値（results/comparisons.json）と照らす
  python3 code/analysis/recount.py --out <dir>     計算した値を <dir>/comparisons.json にも書く
  python3 code/analysis/recount.py --fast          ブートストラップを省き、点推定だけを照らす

読む file: results/scores/{runs,errors,cells}.csv と、results/comparisons.json の比較の定義（どの条件とどの条件を比べるか）。
標準の python（3.10 以上）だけで動く。終わりの値は、全部一致なら 0、1 つでも違えば 1。

数え方（本論文の 4.5 節・4.6 節）
  総合 F1 値 = 2 × 正解の指摘 ÷（2 × 検出した誤り ＋ 誤検出 ＋ 見落とし）。38 問題の数を合計してから計算する。
  正解の指摘: 値の誤りは許容する修正値に直した指摘、修正値の決まらない誤りは値を出さずに保留した指摘。
  誤検出: 誤りを入れていないセル（おとりを含む）への指摘。採点から外すセル（excluded の欄）と、
          見直しで元の表の本物の誤りと分かったセル（class の欄が genuine）は数えない。
  決定不能セル（class の欄が undecidable）への指摘は、誤検出に数える（主）か、除く（副）。
  検査プログラムを使う条件を含む比較では、class_guard_program の欄（以前のハーネスと表のみの比較では
  class_guard_previous_program の欄）を使う。検査プログラムと同じ照合だけを根拠に genuine とされたセルを、
  決定不能に移した分けである（検査プログラムを使う条件を有利にしないため）。比較ごとの欄は、比較の定義の guard にある。
"""
import argparse
import csv
import hashlib
import json
import math
import random
import sys
from collections import defaultdict
from operator import itemgetter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALPHA = 0.05
MIN_ORGS = 9            # 差の出た団体の数の下限（比較の数から事前に定めた。本論文 4.6.2 節）
WAYS = [("a", "keep"), ("a", "drop"), ("b", "keep"), ("b", "drop")]


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- 数え
class Scores:
    def __init__(self, folder):
        self.org = {r["problem"]: r["org_code"] for r in read_csv(folder / "problems.csv")}
        self.err = {r["error_id"]: r for r in read_csv(folder / "errors.csv")}
        self.problems = defaultdict(set)
        for r in read_csv(folder / "runs.csv"):
            self.problems[r["condition"]].add(r["problem"])
        self.cells = defaultdict(list)
        self.pointed_by = defaultdict(set)      # 誤りを入れていないセル → 指した条件
        self.klass = {}
        for r in read_csv(folder / "cells.csv"):
            self.cells[r["condition"]].append(r)
            if not r["error_id"] and not r["excluded"]:
                key = (r["problem"], r["row"], r["column_no"])
                self.pointed_by[key].add(r["condition"])
                self.klass[key] = {"none": r["class"], "program": r["class_guard_program"], "previous_program": r["class_guard_previous_program"]}

    def removed(self, way, a, b, guard):
        """誤検出に数えないセル。way: "count"＝決定不能を誤検出に数える（主）／"remove"＝除く（副）／
        (有利にする側, 両方が指したセルの扱い)＝4 通り。"""
        out = set()
        for key, by in self.pointed_by.items():
            in_a, in_b = a in by, b is not None and b in by
            if not (in_a or in_b):
                continue
            k = self.klass[key][guard]
            if k == "genuine":
                out.add(key)
            elif k == "undecidable":
                if way == "remove":
                    out.add(key)
                elif isinstance(way, tuple):
                    me, other = (in_a, in_b) if way[0] == "a" else (in_b, in_a)
                    if (me and not other) or (me and other and way[1] == "drop"):
                        out.add(key)
        return out

    def by_org(self, cond, removed):
        """団体ごとの (正解の指摘, 検出した誤り, 誤検出, 見落とし)。団体は団体コードの昇順。"""
        n = {self.org[p]: [0, 0, 0, 0] for p in self.problems[cond]}
        for r in self.cells[cond]:
            u, e = n[self.org[r["problem"]]], self.err.get(r["error_id"])
            if e and e["kind"] == "error":
                if r["pointed"] == "1":
                    u[1] += 1
                    u[0] += (r["withheld_correctly"] if e["answer_form"] == "abstain" else r["fix_correct"]) == "1"
                else:
                    u[3] += 1
            elif e:
                u[2] += r["pointed"] == "1"
            elif not r["excluded"] and (r["problem"], r["row"], r["column_no"]) not in removed:
                u[2] += 1
        return [n[o] for o in sorted(n)]


# ---------------------------------------------------------------- ブートストラップ
def resamples(n_orgs, replicates, seed_hex):
    """団体の番号を復元抽出した一覧。種は、登録した 16 進の字から sha256 で作る。全ての比較で同じ一覧を使う。"""
    master = int(seed_hex.replace("-", ""), 16)
    seed = int(hashlib.sha256(f"{master}|boot".encode()).hexdigest()[:16], 16) & ((1 << 63) - 1)
    rng = random.Random(seed)
    return [itemgetter(*[rng.randrange(n_orgs) for _ in range(n_orgs)]) for _ in range(replicates)]


def quantile(xs, q):
    s = sorted(xs)
    pos = (len(s) - 1) * q
    lo = math.floor(pos)
    return s[lo] + (s[min(lo + 1, len(s) - 1)] - s[lo]) * (pos - lo)


def evaluate(test, ua, ub, picks):
    """1 つの数え方での点推定・95% 区間・p。大小の比べは整数の掛け算で行う（丸めで同点が割れないように）。"""
    na, da = [2 * u[0] for u in ua], [2 * u[1] + u[2] + u[3] for u in ua]
    nb, db = ([2 * u[0] for u in ub], [2 * u[1] + u[2] + u[3] for u in ub]) if ub else (None, None)

    def value(xa, ya, xb, yb):
        if ya == 0 or (ub and yb == 0):
            return None
        if test == "half_of_remaining_error":
            return (1 - xa / ya) - 0.5 * (1 - xb / yb)
        return xa / ya - (xb / yb if ub else 0.0)

    def sign(xa, ya, xb, yb):
        if test == "half_of_remaining_error":
            v = 2 * (ya - xa) * yb - (yb - xb) * ya
        elif ub:
            v = xa * yb - xb * ya
        else:
            v = xa * 10 - 9 * ya                    # 総合 F1 値 − 0.90 の符号
        return (v > 0) - (v < 0)

    total = (sum(na), sum(da)) + ((sum(nb), sum(db)) if ub else (None, None))
    out = {"est": value(*total), "a_value": total[0] / total[1], "n_units": len(ua)}
    if ub:
        out["b_value"] = total[2] / total[3]
        out["k_units_diff"] = sum(x != y for x, y in zip(ua, ub))
    if picks is None:
        return out
    observed, count, vals = sign(*total), 0, []
    for pick in picks:
        x = (sum(pick(na)), sum(pick(da))) + ((sum(pick(nb)), sum(pick(db))) if ub else (None, None))
        v = value(*x)
        if v is None:
            continue
        vals.append(v)
        s = sign(*x)
        if test == "difference":
            count += s <= 0 if observed > 0 else s >= 0
        elif test == "level_above_0.90":
            count += s <= 0
        elif test == "half_of_remaining_error":
            count += s >= 0
    low = (1 - 0.95) / 2
    out["ci95"] = [quantile(vals, low), quantile(vals, 1 - low)]
    if test == "difference":
        out["p"] = 1.0 if observed == 0 else min(1.0, 2 * (count + 1) / (len(vals) + 1))
        out["p_num"], out["p_den"] = (None if observed == 0 else count + 1), len(vals) + 1
    elif not test.endswith("estimate_only"):
        out["p"], out["p_num"], out["p_den"] = (count + 1) / (len(vals) + 1), count + 1, len(vals) + 1
    out["_sign"] = observed
    return out


def compare(scores, d, picks):
    """1 つの比較。主・副・4 通りの値と、補正に入れる p を返す。"""
    a, b, test, guard = d["a"], d["b"], d["test"], d["guard"]

    def run(way):
        gone = scores.removed(way, a, b, guard)
        return evaluate(test, scores.by_org(a, gone), scores.by_org(b, gone) if b else None, picks)

    res = {"undecidable_as_false_alarm": run("count"), "undecidable_removed": run("remove")}
    main, sub = res["undecidable_as_false_alarm"], res["undecidable_removed"]
    if b:
        res["four_ways"] = {f"{f}-{k}": run((f, k)) for f, k in WAYS}
    if picks is None or test.endswith("estimate_only"):
        return res
    if test == "level_above_0.90":
        res["p_for_correction"] = main["p"]
        return res
    four = list(res["four_ways"].values())
    same = main["_sign"] == sub["_sign"] != 0 and (test == "difference" or main["_sign"] == -1)
    if same and main["p"] < ALPHA and sub["p"] < ALPHA:
        res["p_for_correction"] = max(x["p"] for x in four)
        ks = four
    else:
        res["p_for_correction"] = 1.0               # 主と副で向きが割れたか、どちらかの p が 0.05 以上
        ks = [main, sub]
    res["organizations_with_difference_min"] = min(x["k_units_diff"] for x in ks)
    return res


# ---------------------------------------------------------------- 補正と判定
def holm(ps):
    items, run, out = sorted(ps.items(), key=lambda kv: (kv[1], kv[0])), 0.0, {}
    for i, (k, p) in enumerate(items):
        run = max(run, min(1.0, (len(items) - i) * p))
        out[k] = run
    return out


def benjamini_hochberg(ps):
    items, run, out = sorted(ps.items(), key=lambda kv: (kv[1], kv[0])), math.inf, {}
    m = len(items)
    for i in range(m - 1, -1, -1):
        run = min(run, 1.0 * m * items[i][1] / (i + 1))
        out[items[i][0]] = min(1.0, run)
    return out


def split(res):
    es = [x["est"] for x in res.get("four_ways", {}).values()]
    return any(e > 0 for e in es) and any(e < 0 for e in es)


def settled(res, want):
    """4 通りの全てで、点推定と 95% 区間が仮説の向きの側にあるか。"""
    return all((x["est"] > 0 and x["ci95"][0] > 0) if want > 0 else (x["est"] < 0 and x["ci95"][1] < 0) for x in res["four_ways"].values())


def judge(hyps, comps, defs):
    ps = {}
    for i, h in hyps.items():
        ps.setdefault(h["family"], {})[i] = 1.0 if h["not_run"] else max(comps[c]["p_for_correction"] for c in h["parts"])
    adj = {}
    for fam, d in ps.items():
        adj.update(benjamini_hochberg(d) if fam == "副次仮説" else holm(d))
    out = {}
    for i, h in hyps.items():
        parts = [] if h["not_run"] else [comps[c] for c in h["parts"]]
        rejected = adj[i] <= ALPHA + 1e-12
        tests = {defs[c]["test"] for c in h["parts"]}
        if any(split(x) for x in parts):
            word = "判定できない"
        elif not rejected or not parts:
            word = "確かとは言えない"
        elif tests == {"level_above_0.90"}:
            word = "確か" if all(x["undecidable_as_false_alarm"]["est"] >= 0.95 and x["undecidable_as_false_alarm"]["ci95"][0] >= 0.90 for x in parts) else "確かとは言えない"
        else:
            word = "確か" if all(settled(x, -1 if tests == {"half_of_remaining_error"} else 1) for x in parts) else "確かとは言えない"
        ks = [x["organizations_with_difference_min"] for x in parts if "organizations_with_difference_min" in x]
        out[i] = {"family": h["family"], "parts": h["parts"], "p_for_correction": ps[h["family"]][i], "p_adjusted": adj[i], "rejected": rejected, "judgement": word,
                  "organizations_with_difference_min": min(ks) if ks else None, "below_minimum_organizations": bool(ks) and min(ks) < MIN_ORGS, "not_run": h["not_run"], **({"note": h["note"]} if "note" in h else {})}
    return out


# ---------------------------------------------------------------- 照らし
def rounded(x):
    if isinstance(x, float):
        return round(x, 6) + 0.0
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    return [rounded(v) for v in x] if isinstance(x, list) else x


def differences(want, got, path=""):
    """記録の値（小数第 6 位まで）と計算した値の違い。"""
    if isinstance(want, dict):
        return [x for k, v in want.items() for x in differences(v, (got or {}).get(k), f"{path}/{k}")]
    if isinstance(want, list) and isinstance(got, list) and len(want) == len(got):
        return [x for i, (v, g) in enumerate(zip(want, got)) for x in differences(v, g, f"{path}[{i}]")]
    return [] if want == got else [f"{path}: 記録 {want} / 計算 {got}"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--fast", action="store_true")
    a = ap.parse_args()
    rec = json.loads((ROOT / "results/comparisons.json").read_text(encoding="utf-8"))
    scores = Scores(ROOT / "results/scores")
    defs = rec["comparisons"]
    picks = None if a.fast else resamples(len(scores.org), rec["bootstrap"]["replicates"], rec["bootstrap"]["registered_seed_hex"])
    comps = {i: {**{k: d[k] for k in ("family", "test", "a", "b", "guard")}, **compare(scores, d, picks)} for i, d in defs.items()}
    result = {"bootstrap": rec["bootstrap"], "comparisons": comps, "hypotheses": {} if a.fast else judge(rec["hypotheses"], comps, defs)}
    for c in comps.values():
        for v in [c["undecidable_as_false_alarm"], c["undecidable_removed"], *c.get("four_ways", {}).values()]:
            v.pop("_sign", None)
    result = rounded(result)
    if a.fast:
        keep = ("est", "a_value", "b_value", "k_units_diff", "n_units")
        want = {i: {w: {k: v for k, v in d[w].items() if k in keep} for w in ("undecidable_as_false_alarm", "undecidable_removed")} for i, d in defs.items()}
        bad = differences(want, result["comparisons"])
    else:
        bad = differences({"comparisons": defs, "hypotheses": rec["hypotheses"]}, result)
    if a.out:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        (Path(a.out) / "comparisons.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"比較 {len(comps)}・仮説 {len(result['hypotheses'])}・記録と違う値 {len(bad)}" + ("（点推定だけ）" if a.fast else ""))
    for x in bad[:20]:
        print("  ", x)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
