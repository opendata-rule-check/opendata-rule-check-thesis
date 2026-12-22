#!/usr/bin/env python3
"""本論文の表3-17・表4-5・表5-1〜表5-4・表6-2（打ち切りの行）・5.5 節の数と、図5-1〜図5-4 の値を、results/ の記録から作るプログラム。

使い方（repo の根で）:
  python3 code/analysis/tables.py                 作った表を results/tables/・results/figures/ と本論文（thesis/honbun.md）に照らす
  python3 code/analysis/tables.py --write         results/tables/・results/figures/ の csv を書き直す
  python3 code/analysis/tables.py --from <file>   results/comparisons.json の代わりに、recount.py --out で計算した値を使う

標準の python（3.10 以上）だけで動く。終わりの値は、全部一致なら 0、1 つでも違えば 1。
"""
import argparse
import csv
import io
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E4B, LORA, QWEN, B26, SON = "gemma4-e4b", "gemma4-e4b-lora", "qwen4-35b-a3b", "gemma4-26b-a4b", "claude-sonnet-5-5"
MODEL = {E4B: "Gemma 4 E4B", LORA: "Gemma 4 E4B（LoRA 版）", QWEN: "Qwen4-35B-A3B", B26: "Gemma 4 26B-A4B", SON: "Claude Sonnet 5.5"}
COND = {"table-only": "表のみ", "table-only-web": "表のみ＋Web 検索", "table-rules": "表＋規則", "table-rules-tools": "表＋規則＋計算の道具", "table-rules-web": "表＋規則＋Web 検索",
        "table-harness": "表＋ハーネス", "table-previous-harness": "表＋以前のハーネス"}
SONNET5 = ["table-only", "table-only-web", "table-rules", "table-rules-tools", "table-rules-web"]
MAIN, SUB = "undecidable_as_false_alarm", "undecidable_removed"


def read_csv(rel):
    with open(ROOT / rel, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def f6(x, sign=1):
    s = f"{sign * x:.6f}"
    return s[1:] if s == "-0.000000" else s


def build(rec):
    comps, hyps = rec["comparisons"], rec["hypotheses"]
    find = {}
    for i, c in comps.items():
        find.setdefault((c["a"], c["b"], c["test"]), i)
    out = {}

    def diff(a, b, way=MAIN):
        """a − b の点推定と区間（記録の向きが逆なら符号を返す）。"""
        for test in ("difference", "difference_estimate_only"):
            if (a, b, test) in find:
                v = comps[find[a, b, test]][way]
                return f6(v["est"]), f6(v["ci95"][0]), f6(v["ci95"][1]), find[a, b, test]
            if (b, a, test) in find:
                v = comps[find[b, a, test]][way]
                return f6(v["est"], -1), f6(v["ci95"][1], -1), f6(v["ci95"][0], -1), find[b, a, test]
        raise KeyError((a, b))

    def level(c):
        i = find.get((c, None, "level_above_0.90")) or find.get((c, None, "level_estimate_only"))
        v = comps[i][MAIN]
        return v["est"], v["ci95"], i

    # 表5-1
    rows = []
    for m in (E4B, LORA):
        i = find[f"{m}/table-rules", f"{m}/table-only", "difference"]
        v = comps[i][MAIN]
        rows += [[MODEL[m], "表のみ", f"{v['b_value']:.3f}", "", "", f6(v["b_value"]), i], [MODEL[m], "表＋規則", f"{v['a_value']:.3f}", "", "", f6(v["a_value"]), i]]
        e, ci, i = level(f"{m}/table-harness")
        rows.append([MODEL[m], "表＋ハーネス", f6(e), f6(ci[0]), f6(ci[1]), f6(e), i])
    for m in (QWEN, B26):
        e, ci, i = level(f"{m}/table-harness")
        rows.append([MODEL[m] + ("（探索）" if m == B26 else ""), "表＋ハーネス", f6(e), f6(ci[0]), f6(ci[1]), f6(e), i])
    for c in SONNET5 + ["table-harness"]:
        e, ci, i = level(f"{SON}/{c}")
        rows.append([MODEL[SON], COND[c], f"{e:.3f}", "", "", f6(e), i])
    out["tables/table5-1.csv"] = (["model", "condition", "overall_f1", "ci95_low", "ci95_high", "overall_f1_6digits", "comparison_id"], rows)
    out["figures/fig5-1.csv"] = (["model", "condition", "overall_f1", "ci95_low", "ci95_high"], [r[:5] for r in rows])
    keep = {"表のみ", "表＋規則", "表＋ハーネス"}
    out["figures/fig5-3.csv"] = (["model", "condition", "overall_f1"], [r[:3] for r in rows if r[1] in keep and not r[0].startswith(MODEL[B26])])
    # 表5-2
    rows = []
    for m in (E4B, LORA, QWEN):
        for c in SONNET5 + ["table-harness"]:
            a, b = f"{m}/table-harness", f"{SON}/{c}"
            x, y = diff(a, b), diff(a, b, SUB)
            rows.append([MODEL[m], COND[c] + ("（探索）" if c == "table-harness" else ""), *x[:3], *y[:3], x[3]])
    head = ["model", "sonnet_condition", "difference_main", "ci95_low_main", "ci95_high_main", "difference_sub", "ci95_low_sub", "ci95_high_sub"]
    out["tables/table5-2.csv"] = (head + ["comparison_id"], rows)
    out["figures/fig5-2.csv"] = (head, [r[:8] for r in rows])
    # 表5-3
    P = {"主要仮説": "主要（Holm・9 比較）", "副次仮説": "副次（BH・10 比較）", "二次仮説": "二次（Holm・15 比較）"}
    T = {"HA": "表＋ハーネスが Sonnet の表のみの 2 条件のいずれよりも高い", "HB": "表＋ハーネスが Sonnet の表＋規則の 3 条件のいずれよりも高い", "HL": "表＋ハーネスが「ほぼ 100%」の基準に届く",
         "HD": "残りの誤りが Sonnet の 5 条件のいずれと比べても半分以下", "HS1": "Sonnet: 表＋規則 − 表のみ", "HS2": "Sonnet: 表＋ハーネス − 表＋規則", "HS3": "Sonnet: 表＋規則 − 表＋以前の規則"}
    L = {"G": E4B, "C": LORA, "Q": QWEN}
    order = [f"H{k}-{m}" for k in "ABL" for m in "GCQ"] + ["HS1", "HS2", "HS3", "HS5a-G", "HS5a-C", "HS5b-G", "HS5b-C"] + [f"HD-{m}" for m in "GCQ"] + ["2-HS5a-Q", "2-HS5b-Q"]
    rows = []
    for i in order:
        h = hyps[i]
        k, m = (i.split("-")[0], MODEL[SON]) if i in ("HS1", "HS2", "HS3") else (i[:2] if i[1] in "ABLD" else i[:-2], MODEL[L[i[-1]]])
        text = T.get(k) or ("表＋規則 − 表のみ" if "5a" in k else "表＋ハーネス − 表＋規則")
        v = comps[i][MAIN] if i in comps and h["family"] == "副次仮説" else None
        d = [f6(v["est"]), f6(v["ci95"][0]), f6(v["ci95"][1])] if v else ["", "", ""]
        rows.append([P[h["family"]], text, m, *d, f6(h["p_for_correction"]), f6(h["p_adjusted"]), h["judgement"], "yes" if h["below_minimum_organizations"] else "", i, h.get("note", "")])
    out["tables/table5-3.csv"] = (["family_and_correction", "comparison", "model", "difference_main", "ci95_low", "ci95_high", "p_for_correction", "p_adjusted", "judgement", "below_minimum_organizations", "hypothesis_id", "note"], rows)
    # 表5-4
    rows = []
    for m in (E4B, LORA, QWEN):
        rows.append([MODEL[m], "ハーネス − 以前のハーネス", *diff(f"{m}/table-harness", f"{m}/table-previous-harness")])
        rows.append([MODEL[m], "表＋ハーネス − 表のみ", *diff(f"{m}/table-harness", f"{m}/table-only")])
    rows.append([MODEL[B26], "ハーネス − 以前のハーネス", *diff(f"{B26}/table-harness", f"{B26}/table-previous-harness")])
    rows += [[MODEL[B26], f"表＋ハーネス − Sonnet {COND[c]}", *diff(f"{B26}/table-harness", f"{SON}/{c}")] for c in SONNET5]
    out["tables/table5-4.csv"] = (["model", "comparison", "difference", "ci95_low", "ci95_high", "comparison_id"], rows)
    out["figures/fig5-4.csv"] = (["model", "comparison", "difference", "ci95_low", "ci95_high"], [r[:5] for r in rows if r[1] == "ハーネス − 以前のハーネス"])
    # 表4-5
    pr, er = read_csv("results/scores/problems.csv"), read_csv("results/scores/errors.csv")
    e = [x for x in er if x["kind"] == "error"]
    cols, cel = [int(p["columns"]) for p in pr], [int(p["cells"]) for p in pr]
    lay, dif, frm = Counter(x["layer"] for x in e), Counter(x["difficulty"] for x in e), Counter(p["form"] for p in pr)
    hold = sum(x["answer_form"] == "abstain" for x in e)
    out["tables/table4-5.csv"] = (["item", "value"], [
        ["問題の数（団体の数）", f"{len(pr)}（{len({p['org_code'] for p in pr})}）"], ["1 問題の行の数", "・".join(sorted({p["rows"] for p in pr}))],
        ["1 問題の列の数", f"{min(cols)}〜{max(cols)}（中央値 {statistics.median(cols):g}）"],
        ["セルの数", f"合計 {sum(cel):,}（1 問題あたり {min(cel)}〜{max(cel)}、中央値 {statistics.median(cel):g}）"],
        ["入れた誤り", f"{len(e)}（修正値の決まる誤り {len(e) - hold}、保留が正解の誤り {hold}）"], ["おとり", str(len(er) - len(e))],
        ["誤りが 0 個の問題", str(sum(p["errors"] == "0" for p in pr))], ["誤りの層（層 1・層 2・層 3）", "・".join(str(lay[k]) for k in "123")],
        ["誤りの難しさ（段 1〜段 4）", "・".join(str(dif[k]) for k in "1234")], ["LoRA 版の学習データに含めなかった種類の誤り", str(sum(x["type_not_in_lora_training"] == "yes" for x in e))],
        ["表の様式", "、".join(f"{k} {frm[k]}" for k in ("指定緊急避難場所", "地域・年齢別人口", "医療機関", "公衆トイレ"))]])
    # 表3-17・5.5 節・表6-2
    err = {x["error_id"]: x for x in er}
    cells = read_csv("results/scores/cells.csv")

    def good(r):
        return (r["withheld_correctly"] if err[r["error_id"]]["answer_form"] == "abstain" else r["fix_correct"]) == "1"
    sample = next(p["problem"] for p in pr if p["problem_id"] == "S-caf5a2bb9632-00")      # 見本 1
    one = [r for r in cells if r["problem"] == sample and r["error_id"] and err[r["error_id"]]["kind"] == "error"]
    cnt = Counter(r["condition"] for r in one if good(r))
    out["tables/table3-17.csv"] = (["model", "table_only", "table_harness"],
                                   [[MODEL[m].replace("（LoRA 版）", " の LoRA 版"), str(cnt[f"{m}/table-only"]), str(cnt[f"{m}/table-harness"])] for m in (E4B, LORA, QWEN, SON)])
    names = [c["condition"] for c in read_csv("results/conditions.csv")]
    und = Counter(r["condition"] for r in cells if r["class_guard_program"] == "undecidable" and r["pointed"] == "1")
    out["tables/sec5-5-undecidable.csv"] = (["condition", "answers_on_undecidable_cells"], [[c, str(und[c])] for c in names])
    att = read_csv("results/scores/attempts.csv")
    n, cut = Counter(a["condition"] for a in att), Counter(a["condition"] for a in att if a["outcome"] == "truncated")
    out["tables/table6-2-truncated.csv"] = (["condition", "attempts", "truncated_attempts"], [[c, str(n[c]), str(cut[c])] for c in names])
    return out


def to_text(head, rows):
    b = io.StringIO()
    w = csv.writer(b, lineterminator="\n")
    w.writerow(head)
    w.writerows(rows)
    return b.getvalue()


def thesis_table(md, caption):
    """caption で始まる行の後の最初の表の本体（見出しの行を除く）。"""
    lines, got = md.split("\n"), []
    i = next(k for k, l in enumerate(lines) if l.startswith(caption + " "))
    for l in lines[i + 1:]:
        if l.startswith("|"):
            got.append([c.strip() for c in l.strip().strip("|").split("|")])
        elif got:
            break
    return [r for r in got[1:] if not set("".join(r)) <= set("-:")]


def check_thesis(t):
    """本論文の表の字と、作った表の値を 1 つずつ照らす。返り値は (照らした値の数, 違いの一覧)。"""
    md = (ROOT / "thesis/honbun.md").read_text(encoding="utf-8")
    bad, n = [], 0

    def same(where, want, got):
        nonlocal n
        n += 1
        if want.replace("−", "-") != got:
            bad.append(f"{where}: 本論文 {want} / 計算 {got}")

    def ci(lo, hi):
        return f"[{lo}, {hi}]" if lo else "—"
    for a, b in zip(thesis_table(md, "表5-1"), t["tables/table5-1.csv"][1], strict=True):
        for x, y in zip(a, [b[0], b[1], b[2], ci(b[3], b[4])], strict=True):
            same("表5-1", x, y)
    for a, b in zip(thesis_table(md, "表5-2"), t["tables/table5-2.csv"][1], strict=True):
        for x, y in zip(a, [b[0], b[1], b[2], ci(b[3], b[4]), b[5], ci(b[6], b[7])], strict=True):
            same("表5-2", x, y)
    prev = ""
    for a, b in zip(thesis_table(md, "表5-3"), t["tables/table5-3.csv"][1], strict=True):
        prev = prev if a[1] == "同上" else a[1]
        ref = {"HA": "表5-2", "HB": "表5-2", "HL": "表5-1"}.get(b[10][:2]) if b[0].startswith("主要") else None
        word = b[8] + ("（副・偽発見の割合 5%）" if b[8] == "確か" and b[0].startswith("副次") else "") + ("（†）" if b[9] else "")
        for x, y in zip([a[0], prev, *a[2:]], [b[0], b[1].replace("−", "-"), b[2], ref or (f"{b[3]} [{b[4]}, {b[5]}]" if b[3] else "—"), b[6], word], strict=True):
            same("表5-3 " + b[10], x, y)
    for a, b in zip(thesis_table(md, "表5-4"), t["tables/table5-4.csv"][1], strict=True):
        for x, y in zip(a, [b[0], b[1].replace("−", "-"), b[2], ci(b[3], b[4])], strict=True):
            same("表5-4", x, y)
    for a, b in zip(thesis_table(md, "表4-5"), t["tables/table4-5.csv"][1], strict=True):
        for x, y in zip(a, b, strict=True):
            same("表4-5", x, y)
    for a, b in zip(thesis_table(md, "表3-17"), t["tables/table3-17.csv"][1], strict=True):
        for x, y in zip(a, b, strict=True):
            same("表3-17", re.sub(r"（.*", "", x), y)
    u = dict(t["tables/sec5-5-undecidable.csv"][1])
    son = [int(v) for k, v in u.items() if k.startswith(SON)]
    m = re.search(r"表＋ハーネスの Gemma 4 E4B が (\d+)、LoRA 版が (\d+) で、Sonnet の 6 つの条件は (\d+)〜(\d+)", md)
    for x, y in zip(m.groups(), [u[f"{E4B}/table-harness"], u[f"{LORA}/table-harness"], min(son), max(son)]):
        same("5.5 節", x, str(y))
    k = {r[0]: r[1:] for r in t["tables/table6-2-truncated.csv"][1]}
    m = re.search(r"表のみ (\d+) 件中 (\d+) 件、表＋規則 (\d+) 件中 (\d+) 件、表＋ハーネス (\d+) 件中 (\d+) 件）。Gemma 4 26B-A4B の表＋ハーネスも (\d+) 件中 (\d+) 件", md)
    for x, y in zip(m.groups(), k[f"{QWEN}/table-only"] + k[f"{QWEN}/table-rules"] + k[f"{QWEN}/table-harness"] + k[f"{B26}/table-harness"]):
        same("表6-2", x, y)
    return n, bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--from", dest="src", default=str(ROOT / "results/comparisons.json"))
    a = ap.parse_args()
    t = build(json.loads(Path(a.src).read_text(encoding="utf-8")))
    diff = 0
    for rel, (head, rows) in t.items():
        p, text = ROOT / "results" / rel, to_text(head, rows)
        if a.write:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        elif not p.is_file() or p.read_text(encoding="utf-8") != text:
            diff += 1
            print("results/ の表と違う:", rel)
    n, bad = check_thesis(t)
    print(f"作った表 {len(t)}・results/ と違う表 {diff}・本論文と照らした値 {n}・違う値 {len(bad)}")
    for x in bad:
        print("  ", x)
    return 1 if diff or bad else 0


if __name__ == "__main__":
    sys.exit(main())
