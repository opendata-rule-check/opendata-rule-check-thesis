#!/usr/bin/env python3
"""ID が空の誤り 7 個の扱いを替えた時に、総合 F1 値がどう替わるかを数えるプログラム（本論文 6.2 節）。

結果を見た後に決めた数え方なので、事前登録した判定には使わない。登録した数え方の値は recount.py が計算する。

使い方（repo の根で）:
  python3 code/analysis/sensitivity_id_blank.py           計算して、results/sensitivity/ の記録と照らす
  python3 code/analysis/sensitivity_id_blank.py --write   計算した値を results/sensitivity/ に書く

確証用データの ID が空の誤り（F-ID-BLANK）は 7 個あり、7 個とも前後の行の連番から決まる値が正解である。
規則の文は「値を決めてはいけない場合」の例に ID の空欄を挙げるので、規則に従って保留した答えは、登録した数え方では正しい扱いに数えない。
この食い違いの影響を、次の 3 つの数え方を並べて示す。
  as_registered         登録した数え方のまま
  excluded              7 個を採点から除く（当たりにも見落としにも数えない。誤りは 76 個から 69 個になる）
  withholding_accepted  連番の値に加えて、値を出さない保留も正しい扱いに数える（違う値を出した答えは、誤った扱いのまま）
ほかの数え方・団体の抽出・乱数の種は recount.py と同じ。標準の python（3.10 以上）だけで動く。終わりの値は、全部一致なら 0、1 つでも違えば 1。
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recount as rc

ROOT = rc.ROOT
OUT = ROOT / "results/sensitivity"
TYPE = "F-ID-BLANK"
COUNTINGS = ("as_registered", "excluded", "withholding_accepted")
OPEN = ["gemma4-e4b", "gemma4-e4b-lora", "qwen4-35b-a3b"]
B26, SONNET = "gemma4-26b-a4b", "claude-sonnet-5-5"


def scores_for(counting):
    """数え方を替えた採点の記録。"""
    s = rc.Scores(ROOT / "results/scores")
    ids = {i for i, e in s.err.items() if e["error_type"] == TYPE}
    if len(ids) != 7 or any(s.err[i]["answer_form"] != "value" for i in ids):
        raise SystemExit("ID が空の誤りが 7 個でないか、値が正解でない物がある")
    for cond, cells in s.cells.items():
        if counting == "excluded":
            s.cells[cond] = [r for r in cells if r["error_id"] not in ids]
        elif counting == "withholding_accepted":
            s.cells[cond] = [dict(r, fix_correct="1") if r["error_id"] in ids and r["pointed"] == "1" and r["gave_fix"] == "0" else r for r in cells]
    if counting == "excluded":
        s.err = {i: e for i, e in s.err.items() if i not in ids}
    return s, ids


def guard_of(cond):
    """誤検出の分けに使う欄。オープンモデルの表のみ・表＋規則は、検査プログラムを使う条件と比べない時の欄（表5-1 と同じ）。"""
    model, kind = cond.split("/")
    return "none" if model != SONNET and kind in ("table-only", "table-rules") else "program"


def pairs():
    for m in OPEN + [SONNET]:
        yield f"{m}/table-rules", f"{m}/table-only", "none"
    for m in OPEN + [SONNET]:
        yield f"{m}/table-harness", f"{m}/table-rules", "none" if m == SONNET else "program"
    for m in OPEN + [B26]:
        yield f"{m}/table-harness", f"{m}/table-previous-harness", "program"
    for m in OPEN + [B26]:
        yield f"{m}/table-harness", f"{SONNET}/table-harness", "program"


def six(v):
    return f"{round(v, 6) + 0.0:.6f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    rec = json.loads((ROOT / "results/comparisons.json").read_text(encoding="utf-8"))
    with open(ROOT / "results/conditions.csv", encoding="utf-8", newline="") as f:
        conditions = [r["condition"] for r in csv.DictReader(f)]
    picks = None
    levels, diffs, answers = [], [], []
    for counting in COUNTINGS:
        s, ids = scores_for(counting)
        picks = picks or rc.resamples(len(s.org), rec["bootstrap"]["replicates"], rec["bootstrap"]["registered_seed_hex"])

        def run(x, y, guard):
            out = []
            for way in ("count", "remove"):
                gone = s.removed(way, x, y, guard)
                v = rc.evaluate("difference" if y else "level_estimate_only", s.by_org(x, gone), s.by_org(y, gone) if y else None, picks)
                out += [six(v["est"]), six(v["ci95"][0]), six(v["ci95"][1])]
            return out

        levels += [[c, counting, *run(c, None, guard_of(c)), guard_of(c)] for c in conditions]
        diffs += [[x, y, counting, *run(x, y, g), g] for x, y, g in pairs()]
        if counting == "as_registered":
            for c in conditions:
                rows = [r for r in s.cells[c] if r["error_id"] in ids]
                hit = [r for r in rows if r["pointed"] == "1"]
                right, held = sum(r["fix_correct"] == "1" for r in hit), sum(r["gave_fix"] == "0" for r in hit)
                answers.append([c, len(rows), right, held, len(hit) - right - held, len(rows) - len(hit)])
    order = {c: i for i, c in enumerate(conditions)}
    levels.sort(key=lambda r: (order[r[0]], COUNTINGS.index(r[1])))
    place = {(x, y): i for i, (x, y, _) in enumerate(pairs())}
    diffs.sort(key=lambda r: (place[r[0], r[1]], COUNTINGS.index(r[2])))
    value = ["{}_main", "ci95_low_main", "ci95_high_main", "{}_sub", "ci95_low_sub", "ci95_high_sub"]
    tables = {"id-blank-conditions.csv": (["condition", "counting", *[h.format("overall_f1") for h in value], "class_column"], levels),
              "id-blank-differences.csv": (["a", "b", "counting", *[h.format("a_minus_b") for h in value], "class_column"], diffs),
              "id-blank-answers.csv": (["condition", "id_blank_errors", "correct_value", "withheld", "other_value", "not_pointed"], answers)}

    # 登録した数え方の値が、本論文の比較の記録と同じかを照らす
    known, bad = 0, []
    base = {(r[0], None): r[2:8] for r in levels if r[1] == "as_registered"} | {(r[0], r[1]): r[3:9] for r in diffs if r[2] == "as_registered"}
    guards = {(c, None): guard_of(c) for c in conditions} | {(x, y): g for x, y, g in pairs()}
    for i, d in rec["comparisons"].items():
        for key, sign in (((d["a"], d["b"]), 1), ((d["b"], d["a"]), -1)):
            if key in base and guards[key] == d["guard"] and d["test"] != "half_of_remaining_error":
                m, u = d["undecidable_as_false_alarm"], d["undecidable_removed"]
                want = [x for v in (m, u) for x in (v["est"], *v["ci95"])] if sign == 1 else [-x for v in (m, u) for x in (v["est"], v["ci95"][1], v["ci95"][0])]
                known += 1
                bad += [f"{i}: 記録 {six(w)} / 計算 {g}" for w, g in zip(want, base[key]) if abs(w - float(g)) > 1.5e-6]
    print(f"条件 {len(conditions)}・差 {len(place)}・数え方 {len(COUNTINGS)}・比較の記録と照らした {known} 本・違い {len(bad)}")

    OUT.mkdir(parents=True, exist_ok=True)
    for name, (head, rows) in tables.items():
        got = [head] + [[str(x) for x in r] for r in rows]
        if a.write:
            with open(OUT / name, "w", encoding="utf-8", newline="") as f:
                csv.writer(f, lineterminator="\n").writerows(got)
            continue
        with open(OUT / name, encoding="utf-8", newline="") as f:
            want = list(csv.reader(f))
        n = sum(x != y for x, y in zip(want, got)) + abs(len(want) - len(got))
        print(f"  {name}: {len(rows)} 行・記録と違う行 {n}")
        bad += [name] * n
    for x in bad[:20]:
        print("  ", x)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
