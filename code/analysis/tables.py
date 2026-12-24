#!/usr/bin/env python3
"""本論文の表と図の値を results/ の記録から作り、本論文（thesis/honbun.md）の表の字と照らすプログラム。

使い方（repo の根で）:
  python3 code/analysis/tables.py                 作った表を results/tables/・results/figures/ と本論文に照らす
  python3 code/analysis/tables.py --write         results/tables/・results/figures/ の csv を書き直す
  python3 code/analysis/tables.py --from <file>   results/comparisons.json の代わりに、recount.py --out で計算した値を使う

標準の python（3.10 以上）だけで動く。終わりの値は、全部一致なら 0、1 つでも違えば 1。

照らし方
  表の番号は NUMBER、図の番号は FIGURE の 1 か所にある。番号が替わったら、ここを直して --write を打つ。
  本論文の表の列は、位置ではなく見出しの名で引く。行も、モデルや条件の名で引く。照らし方を決めていない列や行があれば、違いとして名を出す。
  理由の分かっている違いは、理由と一緒に毎回表示する（KNOWN）。
"""
import argparse
import csv
import io
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

from recount import Scores, evaluate, quantile, read_csv, resamples

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "results"
NUMBER = {"f1": "5-1", "sonnet": "5-2", "primary": "5-3", "secondary": "5-4", "program": "5-5", "detect": "5-6", "types": "5-7", "runs": "5-8", "data": "4-6"}      # 表の番号
FIGURE = {"f1": "5-1", "sonnet": "5-2", "order": "5-3"}      # 図の番号
E4B, LORA, QWEN, B26, SON, PO = "gemma4-e4b", "gemma4-e4b-lora", "qwen4-35b-a3b", "gemma4-26b-a4b", "claude-sonnet-5-5", "none/program-only"
MODEL = {E4B: "Gemma 4 E4B", LORA: "LoRA 版", QWEN: "Qwen4-35B-A3B", B26: "Gemma 4 26B-A4B", SON: "Sonnet", "none": "LLM なし"}
COND = {"table-only": "表のみ", "table-only-web": "表のみ＋Web 検索", "table-rules": "表＋規則", "table-rules-tools": "表＋規則＋計算の道具", "table-rules-web": "表＋規則＋Web 検索",
        "table-harness": "表＋ハーネス", "table-previous-harness": "表＋改善の前のハーネス", "program-only": "検査プログラムだけ"}
SONNET5 = ["table-only", "table-only-web", "table-rules", "table-rules-tools", "table-rules-web"]
OPEN3, HARNESS5 = [E4B, LORA, QWEN], [E4B, LORA, QWEN, B26, SON]
CONDITIONS = [f"{m}/{c}" for m in OPEN3 for c in ("table-only", "table-rules", "table-harness")] + [f"{B26}/table-harness"] + [f"{SON}/{c}" for c in [*SONNET5, "table-harness"]] + [PO]      # 表5-1 の 17 行
EXPLORATORY = {f"{B26}/table-harness", PO}
MAIN, SUB = "undecidable_as_false_alarm", "undecidable_removed"
# 判定の語の対応（本論文の語 → 事前登録の文書と results/ の語）。語の対応はここだけに置き、make_dashboard.py もこれを使う。
JUDGEMENT = {"支持された": "確か", "支持されなかった": "確かとは言えない", "判定できない": "判定できない"}
# 登録と異なる扱いを含む比較の、本論文の書き方（判定の字, p の字の後ろに付く字）。判定の値は comparisons.json の note と一緒に読む。
SPECIAL = {"HS2": ("支持された（注）", "")}
PRIMARY = {"HA": "表＋ハーネスが Sonnet の表のみの 2 条件のいずれよりも高い", "HB": "表＋ハーネスが Sonnet の表＋規則の 3 条件のいずれよりも高い", "HL": "表＋ハーネスが 0.95 の基準に届く"}
SECONDARY = [("表＋規則 − 表のみ", [("HS1", SON), ("HS5a-G", E4B), ("HS5a-C", LORA), ("2-HS5a-Q", QWEN)]), ("表＋ハーネス − 表＋規則", [("HS2", SON), ("HS5b-G", E4B), ("HS5b-C", LORA), ("2-HS5b-Q", QWEN)]),
             ("表＋規則 − 表＋改善の前の規則", [("HS3", SON)]), ("残りの誤りが Sonnet の 5 条件の半分以下", [("HD-G", E4B), ("HD-C", LORA), ("HD-Q", QWEN)])]


# ---------------------------------------------------------------- 字
def registered(cell):
    """本論文の判定の字の頭の語を、事前登録の語に戻す。括弧の中と、もともと登録の語で書いた字はそのまま返す。"""
    word, bracket, rest = cell.partition("（")
    return JUDGEMENT.get(word, word) + bracket + rest


def f3(x):
    return f"{x:.3f}"


def d3(x):
    return "0.000" if abs(x) < 5e-4 else f"{x:+.3f}".replace("-", "−")


def level(r, name="overall_f1"):
    return f3(r[name])


def interval(r, name="ci95", f=f3):
    return f"[{f(r[name + '_low'])}, {f(r[name + '_high'])}]"


def both(r, est, ci, f=f3):
    return f"{f(r[est])} {interval(r, ci, f)}"


def p4(x):
    return "1.00" if x == 1 else f"{x:.4f}"


def label(cond):
    m, c = cond.split("/")
    return COND[c] if cond == PO else f"{MODEL[m]} {COND[c]}"


def names(cond):
    m, c = cond.split("/")
    return {"model": MODEL[m], "condition": COND[c], "condition_id": cond}


# ---------------------------------------------------------------- 数え
def key_of(r):
    return r["problem"], r["row"], r["column_no"]


class Data:
    """採点の記録。検査プログラムだけの記録（program-only.csv）を、1 つの条件として足す。"""

    def __init__(self, rec):
        self.rec = rec
        s = self.s = Scores(RES / "scores")
        self.program = read_csv(RES / "scores/program-only.csv")
        s.cells[PO] = [r for r in self.program if r["error_id"] or r["pointed"] == "1"]
        s.problems[PO] = set(s.org)
        for r in s.cells[PO]:
            if not r["error_id"] and not r["excluded"]:
                s.pointed_by[key_of(r)].add(PO)
        self.errors = {k: e for k, e in s.err.items() if e["kind"] == "error"}
        b = rec["bootstrap"]
        self.picks = resamples(len(s.org), b["replicates"], b["registered_seed_hex"])

    @staticmethod
    def guard(cond):
        """1 つの条件の値に使う分けの欄。オープンモデルの表のみと表＋規則は cells.csv の class、ほかは class_guard_program。"""
        return "none" if cond.split("/")[1] in ("table-only", "table-rules") and not cond.startswith(SON) else "program"

    def units(self, cond, guard=None, way="count"):
        return self.s.by_org(cond, self.s.removed(way, cond, None, guard or self.guard(cond)))

    def ratio(self, top, bottom):
        """団体ごとの数の比と、その 95% 信頼区間。"""
        v = [sum(p(top)) / sum(p(bottom)) for p in self.picks if sum(p(bottom))]
        return sum(top) / sum(bottom), quantile(v, 0.025), quantile(v, 0.975)

    def f1(self, cond, guard=None, way="count"):
        u = self.units(cond, guard, way)
        return self.ratio([2 * x[0] for x in u], [2 * x[1] + x[2] + x[3] for x in u])

    def right(self, r):
        return (r["withheld_correctly"] if self.errors[r["error_id"]]["answer_form"] == "abstain" else r["fix_correct"]) == "1"

    def fixes(self, cond):
        """団体ごとの（正しい修正値の数, 修正値を出した指摘の数）。採点から除くセルと、元の表に残っていた誤りは数えない。"""
        gone, n = self.s.removed("count", cond, None, "program"), {o: [0, 0] for o in self.s.org.values()}
        for r in self.s.cells[cond]:
            if r["pointed"] == "1" and not r["excluded"] and key_of(r) not in gone and r["gave_fix"] == "1":
                u, e = n[self.s.org[r["problem"]]], self.errors.get(r["error_id"])
                u[1] += 1
                u[0] += bool(e) and e["answer_form"] != "abstain" and r["fix_correct"] == "1"
        return [n[o] for o in sorted(n)]

    def difference(self, a, b, way):
        gone = self.s.removed(way, a, b, "program")
        v = evaluate("difference_estimate_only", self.s.by_org(a, gone), self.s.by_org(b, gone), self.picks)
        return v["est"], *v["ci95"]

    def readable_difference(self, a, b, needed):
        """needed の条件の全部で答えが読めた問題だけの、a − b の差と区間。返り値の頭は問題の数。"""
        runs = [r for r in read_csv(RES / "scores/runs.csv") if r["condition"] in needed and r["answer_readable"] == "1"]
        orgs = {self.s.org[p] for p, n in Counter(r["problem"] for r in runs).items() if n == len(needed)}
        at = [i for i, o in enumerate(sorted(self.s.org.values())) if o in orgs]
        gone, b0 = self.s.removed("count", a, b, "program"), self.rec["bootstrap"]
        ua, ub = ([self.s.by_org(c, gone)[i] for i in at] for c in (a, b))
        v = evaluate("difference_estimate_only", ua, ub, resamples(len(at), b0["replicates"], b0["registered_seed_hex"]))
        return len(at), v["est"], *v["ci95"]


def spread(name, v, ci="ci95"):
    return {name: v[0], ci + "_low": v[1], ci + "_high": v[2]}


def build(d):
    """表の名 → 行（dict）の一覧。"""
    s, comps, hyps, t = d.s, d.rec["comparisons"], d.rec["hypotheses"], {}
    find = {}
    for i, c in comps.items():
        find.setdefault((c["a"], c["b"], c["test"]), i)

    def diff(a, b, way=MAIN):
        """a − b の点推定と区間（記録の向きが逆なら符号を返す）と、比較の番号。"""
        for test in ("difference", "difference_estimate_only"):
            if (a, b, test) in find:
                v = comps[find[a, b, test]][way]
                return (v["est"], *v["ci95"]), find[a, b, test]
            if (b, a, test) in find:
                v = comps[find[b, a, test]][way]
                return tuple(0.0 - x for x in (v["est"], v["ci95"][1], v["ci95"][0])), find[b, a, test]
        raise KeyError((a, b))

    # 総合 F1 値
    rows = []
    for c in CONDITIONS:
        ok, det, fa, _ = (sum(x[i] for x in d.units(c)) for i in range(4))
        rows.append({**names(c), "exploratory": "yes" if c in EXPLORATORY else "", "correct": ok, "pointed_errors": det, "false_alarms": fa, "precision": ok / (det + fa), "recall": ok / len(d.errors),
                     **spread("overall_f1", d.f1(c)), **spread("overall_f1_undecidable_removed", d.f1(c, way="remove"), "ci95_undecidable_removed")})
        i = find.get((c, None, "level_above_0.90")) or find.get((c, None, "level_estimate_only"))
        if i:                                              # recount.py が照らす値と同じになる事
            v = comps[i][MAIN]
            assert [round(rows[-1][k], 6) for k in ("overall_f1", "ci95_low", "ci95_high")] == [v["est"], *v["ci95"]], c
    t["f1"] = rows
    t["figure f1"] = [{k: r[k] for k in ("model", "condition", "overall_f1", "ci95_low", "ci95_high")} for r in rows]
    keep = [*(COND[c] for c in ("table-only", "table-rules", "table-harness")), COND["program-only"]]
    t["figure order"] = [{k: r[k] for k in ("model", "condition", "overall_f1")} for r in rows if r["condition"] in keep and r["model"] != MODEL[B26]]
    # Sonnet の各条件との差
    rows = []
    for m in OPEN3:
        for c in [*SONNET5, "table-harness"]:
            a, b = f"{m}/table-harness", f"{SON}/{c}"
            rows.append({"model": MODEL[m], "sonnet_condition": COND[c], "exploratory": "yes" if c == "table-harness" else "", **spread("difference_main", diff(a, b)[0], "ci95_main"), **spread("difference_sub", diff(a, b, SUB)[0], "ci95_sub"), "comparison_id": diff(a, b)[1]})
    t["sonnet"], t["figure sonnet"] = rows, [{k: v for k, v in r.items() if k not in ("exploratory", "comparison_id")} for r in rows]

    # 判定
    def verdict(i, **extra):
        h = hyps[i]
        return {**extra, "p_for_correction": h["p_for_correction"], "p_adjusted": h["p_adjusted"], "judgement": h["judgement"], "below_minimum_organizations": "yes" if h["below_minimum_organizations"] else "", "not_run": "yes" if h["not_run"] else "", "hypothesis_id": i, "note": h.get("note", "")}
    t["primary"] = [verdict(f"{k}-{x}", family="主要", correction="Holm・9 比較", comparison=text, model=MODEL[m]) for k, text in PRIMARY.items() for m, x in zip(OPEN3, "GCQ")]
    fam = {"副次仮説": ("副次", "Benjamini–Hochberg・10 比較"), "二次仮説": ("追加", "Holm・15 比較")}
    rows = []
    for text, items in SECONDARY:
        for i, m in items:
            c = comps.get(hyps[i]["parts"][0]) if len(hyps[i]["parts"]) == 1 and not hyps[i]["not_run"] else None
            v = (c[MAIN]["est"], *c[MAIN]["ci95"]) if c else ("", "", "")
            rows.append(verdict(i, family=fam[hyps[i]["family"]][0], correction=fam[hyps[i]["family"]][1], comparison=text, model=MODEL[m], **spread("difference_main", v)))
    t["secondary"] = rows
    # 検査プログラムだけの成績と、LLM を加えた時の違い
    base = {key_of(r) for r in s.cells[PO] if r["pointed"] == "1"}
    rows = []
    for c in [PO, *(f"{m}/table-harness" for m in HARNESS5)]:
        ok, _, fa, _ = (sum(x[i] for x in d.units(c, "program")) for i in range(4))
        r = {**names(c), "correct": ok, "false_alarms": fa, "added_cells": "", "added_cells_not_scored": "", "added_correct": "", **spread("difference_main", ("",) * 3, "ci95_main"), **spread("difference_sub", ("",) * 3, "ci95_sub")}
        if c != PO:
            mine = {key_of(x): x for x in s.cells[c] if x["pointed"] == "1"}
            final = RES.parent / f"eval-data/runs/harness/table-harness/final/{c.split('/')[0]}.jsonl"
            columns = {p["problem"]: p for p in PROBLEMS()}
            left = {(x["problem"], str(x["row"]), str(columns[x["problem"]]["columns"].index(x["column"]) + 1)) for x in jsonl(final)}
            add = [x for k, x in mine.items() if k not in base]
            r.update(added_cells=len(add), added_cells_not_scored=len(left - set(mine)), added_correct=sum(d.right(x) for x in add if x["error_id"] in d.errors),
                     **spread("difference_main", d.difference(c, PO, "count"), "ci95_main"), **spread("difference_sub", d.difference(c, PO, "remove"), "ci95_sub"))
        rows.append(r)
    t["program"] = rows
    # 見つける力と直す力
    hold, rows = [k for k, e in d.errors.items() if e["answer_form"] == "abstain"], []
    for c in [PO, *(x for x in CONDITIONS if x != PO)]:
        u, f, at = d.units(c, "program"), d.fixes(c), {r["error_id"]: r for r in s.cells[c] if r["error_id"]}
        rows.append({**names(c), **spread("detection_f1", d.ratio([2 * x[1] for x in u], [2 * x[1] + x[2] + x[3] for x in u]), "ci95_detection"), **spread("handled_correctly", d.ratio([x[0] for x in u], [x[1] for x in u]), "ci95_handled"),
                     **spread("fix_precision", d.ratio([x[0] for x in f], [x[1] for x in f]), "ci95_fix"), "withheld": sum(at[k]["withheld_correctly"] == "1" for k in hold), "made_value": sum(at[k]["made_value"] == "1" for k in hold),
                     "missed": sum(at[k]["pointed"] != "1" for k in hold), "undecidable_cells_pointed": sum(r["pointed"] == "1" and not r["error_id"] and not r["excluded"] and r["class_guard_program"] == "undecidable" for r in s.cells[c])})
    t["detect"] = rows
    # 誤りの種類ごと
    kinds, sus = {r["error_type"]: r for r in read_csv(RES / "scores/error-types.csv")}, {r["error_id"] for r in d.program if r["suspect"] == "1"}
    count = Counter(e["error_type"] for e in d.errors.values())
    every, by = [], defaultdict(lambda: [0, 0])
    for c in CONDITIONS:
        for r in s.cells[c]:
            if r["error_id"] in d.errors and r["pointed"] == "1":
                u = by[c, d.errors[r["error_id"]]["error_type"]]
                u[0] += 1
                u[1] += d.right(r)
        for k, n in count.items():
            every.append({**names(c), "error_type": k, "name": kinds[k]["name"], "layer": kinds[k]["layer"], "errors": n, "pointed": by[c, k][0], "correct": by[c, k][1],
                          "suspects_given_to_llm": sum(d.errors[e]["error_type"] == k for e in sus if e in d.errors) if c == PO else ""})
    t["all types"] = every
    hard = [k for k in kinds if k in count and by[PO, k][1] < count[k]]      # 検査プログラムだけでは正しく扱えない誤りが残った種類
    sets = [(kinds[k]["name"], [k]) for k in sorted(hard, key=lambda k: -count[k])] + [(f"ほかの {len([k for k in count if k not in hard])} 種類", [k for k in count if k not in hard]), ("計", list(count))]
    t["types"] = [{"name": n, "errors": sum(count[k] for k in ks), **names(c), "pointed": sum(by[c, k][0] for k in ks), "correct": sum(by[c, k][1] for k in ks)} for n, ks in sets for c in CONDITIONS]
    # 実行の状況
    att, readable, rows = read_csv(RES / "scores/attempts.csv"), {(r["condition"], r["problem"]): r["answer_readable"] for r in read_csv(RES / "scores/runs.csv")}, []
    for c in [x["condition"] for x in read_csv(RES / "conditions.csv")]:
        a, sec = [x for x in att if x["condition"] == c], defaultdict(float)
        for x in a:
            sec[x["problem"]] += float(x["elapsed_sec"])
        days = sorted(x["ended_at"][:10] for x in a)
        rows.append({"model": MODEL[c.split("/")[0]], "condition": COND.get(c.split("/")[1], "表＋改善の前のハーネスと最終版の間の版"), "condition_id": c, "in_thesis": "yes" if c in CONDITIONS else "", "first_day": days[0], "last_day": days[-1],
                     "first_attempt_truncated": sum(x["attempt"] == "1" and x["outcome"] == "truncated" for x in a), "counted_as_no_answer": sum(v == "0" for (k, _), v in readable.items() if k == c),
                     "median_seconds": round(statistics.median(sec.values()), 2), "attempts": len(a), "truncated_attempts": sum(x["outcome"] == "truncated" for x in a)})
    t["runs"] = rows
    # 本論文に表の無い探索の比較
    pairs = [(m, "table-harness", m, "table-previous-harness") for m in (E4B, LORA, QWEN, B26)] + [(m, "table-harness", m, "table-only") for m in (E4B, LORA, QWEN)] + [(B26, "table-harness", SON, c) for c in SONNET5]
    t["exploratory"] = [{"a": label(f"{m}/{a}"), "b": label(f"{n}/{b}"), **spread("difference_main", diff(f"{m}/{a}", f"{n}/{b}")[0], "ci95_main"), **spread("difference_sub", diff(f"{m}/{a}", f"{n}/{b}", SUB)[0], "ci95_sub"), "comparison_id": diff(f"{m}/{a}", f"{n}/{b}")[1]} for m, a, n, b in pairs]
    # 確証用データの内訳
    pr, e = read_csv(RES / "scores/problems.csv"), list(d.errors.values())
    cols, cel = [int(p["columns"]) for p in pr], [int(p["cells"]) for p in pr]
    lay, dif, frm = Counter(x["layer"] for x in e), Counter(x["difficulty"] for x in e), Counter(p["form"] for p in pr)
    t["data"] = [{"item": a, "value": b} for a, b in [
        ("問題の数（団体の数）", f"{len(pr)}（{len({p['org_code'] for p in pr})}）"), ("1 問題の行の数", "・".join(sorted({p["rows"] for p in pr}))), ("1 問題の列の数", f"{min(cols)}〜{max(cols)}（中央値 {statistics.median(cols):g}）"),
        ("セルの数", f"合計 {sum(cel):,}（1 問題あたり {min(cel)}〜{max(cel)}、中央値 {statistics.median(cel):g}）"), ("入れた誤り", f"{len(e)}（修正値の決まる誤り {len(e) - len(hold)}、保留が正解の誤り {len(hold)}）"), ("おとり", str(len(s.err) - len(e))),
        ("誤りが 0 個の問題", str(sum(p["errors"] == "0" for p in pr))), ("誤りの層（層 1・層 2・層 3）", "・".join(str(lay[k]) for k in "123")), ("誤りの難易度（1〜4）", "・".join(str(dif[k]) for k in "1234")),
        ("LoRA 版の学習データに含めなかった種類の誤り", str(sum(x["type_not_in_lora_training"] == "yes" for x in e))), ("表の様式", "、".join(f"{k} {frm[k]}" for k in ("指定緊急避難場所", "地域・年齢別人口", "医療機関", "公衆トイレ")))]]
    return t


def jsonl(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def PROBLEMS(memo=[]):
    if not memo:
        ids = {r["problem_id"]: r["problem"] for r in read_csv(RES / "scores/problems.csv")}
        memo += [{"problem": ids[p["chunk_id"]], "columns": p["columns"]} for p in jsonl(RES.parent / "eval-data/problems/fin-in-A.jsonl")]
    return memo


# ---------------------------------------------------------------- csv
OTHER = {"all types": "error-types-by-condition", "exploratory": "exploratory-differences"}      # 本論文に同じ形の表が無い物


def path_of(name):
    if name.startswith("figure "):
        return f"figures/fig{FIGURE[name[7:]]}.csv"
    return f"tables/{OTHER[name]}.csv" if name in OTHER else f"tables/table{NUMBER[name]}.csv"


def to_text(rows):
    def cell(x):
        s = f"{x:.6f}" if isinstance(x, float) else str(x)
        return s[1:] if s == "-0.000000" else s
    b = io.StringIO()
    w = csv.writer(b, lineterminator="\n")
    w.writerow(rows[0])
    w.writerows([cell(x) for x in r.values()] for r in rows)
    return b.getvalue()


# ---------------------------------------------------------------- 本論文との照らし
def plain(s):
    """見出しや名の終わりの括弧を外す（例: 「総合 F1 値（主）」→「総合 F1 値」）。"""
    return re.sub(r"（[^（）]*）$", "", s).strip()


def thesis_table(md, number):
    """表の題の後の最初の表の（見出し, 行）。空いた升と「同上」は、先頭の列に限り上の行の字で埋める。"""
    lines = md.split("\n")
    at = [k for k, x in enumerate(lines) if x.startswith(f"表{number} ") and any(y.startswith("|") for y in lines[k + 1:k + 4])]
    if len(at) != 1:
        raise SystemExit(f"本論文に、すぐ下に表のある「表{number}」の題が {len(at)} 個ある（1 個のはず。番号は tables.py の NUMBER）")
    got = []
    for x in lines[at[0] + 1:]:
        if x.startswith("|"):
            got.append([c.strip() for c in x.strip().strip("|").split("|")])
        elif got:
            break
    head, body, last = got[0], [r for r in got[1:] if not set("".join(r)) <= set("-:")], ""
    for r in body:
        r[0] = last = last if r[0] in ("", "同上") else r[0]
    return head, body


def day(r):
    (_, m, a), (_, n, b) = (r[k].split("-") for k in ("first_day", "last_day"))
    x = f"{int(m)}月{int(a)}日"
    return x if (m, a) == (n, b) else f"{x}〜{int(b)}日" if m == n else f"{x}〜{int(n)}月{int(b)}日"


def number(x):
    return "—" if x == "" else str(x)


def diff_cell(r, side):
    return "—" if r[f"difference_{side}"] == "" else both(r, f"difference_{side}", f"ci95_{side}", d3)


def verdict_cell(r):
    return SPECIAL[r["hypothesis_id"]][0] if r["hypothesis_id"] in SPECIAL else next(k for k, v in JUDGEMENT.items() if v == r["judgement"])


def specs(t):
    """表の名 → (行を引く列, 行の鍵 → 記録の行, 列の名 → 記録の行から字を作る関数)。関数が無い列は、照らし方の無い列として名を出す。"""
    by = lambda name, *ks: {tuple(r[k] for k in ks): r for r in t[name]}
    one = lambda name: {(label(r["condition_id"]),): r for r in t[name]}
    primary, types = by("primary", "comparison", "model"), {(r["name"], label(r["condition_id"])): r for r in t["types"]}
    return {
        "f1": (["モデル", "条件"], by("f1", "model", "condition"), {"正しく扱った誤り": lambda r: str(r["correct"]), "適合率": lambda r: f3(r["precision"]), "再現率": lambda r: f3(r["recall"]), "総合 F1 値": level, "95% 信頼区間": interval}),
        "sonnet": (["モデル", "Sonnet の条件"], by("sonnet", "model", "sonnet_condition"), {"決定不能セルを誤検出に含める値": lambda r: diff_cell(r, "main"), "決定不能セルを除く値": lambda r: diff_cell(r, "sub")}),
        "primary": (["仮説"], {(x,): x for x in PRIMARY.values()}, {m: (lambda x, m=m: f"{verdict_cell(primary[x, m])}（p＝{p4(primary[x, m]['p_for_correction'])}）") for m in (MODEL[k] for k in OPEN3)}),
        "secondary": (["比較", "モデル"], by("secondary", "comparison", "model"), {"区分": lambda r: r["family"], "差と 95% 信頼区間": lambda r: "実行せず" if r["not_run"] else "—" if r["difference_main"] == "" else both(r, "difference_main", "ci95", d3),
                      "p": lambda r: p4(r["p_for_correction"]) + SPECIAL.get(r["hypothesis_id"], ("", ""))[1], "判定": verdict_cell}),
        "program": (["条件"], one("program"), {"正しく扱った誤り": lambda r: str(r["correct"]), "誤検出": lambda r: str(r["false_alarms"]), "LLM が足したセル": lambda r: number(r["added_cells"]), "うち正しく扱えた誤り": lambda r: number(r["added_correct"]),
                    "検査プログラムだけとの差（決定不能セルを含める）": lambda r: diff_cell(r, "main"), "同（決定不能セルを除く）": lambda r: diff_cell(r, "sub")}),
        "detect": (["条件"], one("detect"), {"検出 F1 値": lambda r: both(r, "detection_f1", "ci95_detection"), "修正の正しさ": lambda r: both(r, "handled_correctly", "ci95_handled"), "修正の適合率": lambda r: both(r, "fix_precision", "ci95_fix"),
                   "保留・作成・見落とし": lambda r: f"{r['withheld']}・{r['made_value']}・{r['missed']}", "決定不能セルを指した数": lambda r: str(r["undecidable_cells_pointed"])}),
        "types": (["誤りの種類"], {(n,): n for n, _ in types}, {"個数": lambda n: str(types[n, COND["program-only"]]["errors"]), **{x: (lambda n, x=x: f"{types[n, x]['correct']}/{types[n, x]['pointed']}") for x in map(label, CONDITIONS)}}),
        "runs": (["モデル", "条件"], {k: r for k, r in by("runs", "model", "condition").items() if r["in_thesis"]}, {"実行した日": day, "1 回目の応答が上限で切れた問題": lambda r: str(r["first_attempt_truncated"]), "指摘 0 と数えた問題": lambda r: str(r["counted_as_no_answer"]),
                 "応答を待った時間の中央値": lambda r: str(round(r["median_seconds"]))}),
        "data": (["項目"], by("data", "item"), {"値": lambda r: r["value"]}),
    }


def known(name, row, column, want, got, t):
    """理由の分かっている違いなら、その理由。
    LLM が足したセルの数え: 本論文は、写した値が表と違うので採点の前に落ちた指摘も数える。cells.csv には採点した指摘だけがある。
    落ちた数は、公開の 37 問題の最後の指摘（eval-data/runs/harness/table-harness/final/）のうち、cells.csv に無い物の数。"""
    if (name, column) == ("program", "LLM が足したセル"):
        r = next(x for x in t["program"] if label(x["condition_id"]) == row[0])
        if r["added_cells_not_scored"] and want == str(r["added_cells"] + r["added_cells_not_scored"]):
            return f"採点の前に落ちた指摘が {r['added_cells_not_scored']} つある（採点した {got} ＋ 落ちた {r['added_cells_not_scored']} ＝ {want}）"
    return None


def sentences(d, t):
    """表に無い値を書いた文。(所, 文の形, 計算した値)。"""
    po = {r["error_id"]: r for r in d.program if r["error_id"] in d.errors}
    n = Counter("pointed" if r["pointed"] == "1" else "suspect" if r["suspect"] == "1" else "none" for r in po.values())
    lay = {k: [sum(f(po[i]) for i, e in d.errors.items() if e["layer"] == k) for f in (lambda r: 1, lambda r: r["pointed"] == "1", d.right)] for k in "123"}
    ok, det, fa, miss = (sum(x[i] for x in d.units(PO, "program")) for i in range(4))
    extra = sum(r["pointed"] == "1" and not r["error_id"] for r in d.program)
    cells = {k: d.s.klass[k]["none"] for k, by in d.s.pointed_by.items() if by & set(CONDITIONS)}
    kl = Counter(cells.values())
    a, b = (d.difference(f"{SON}/table-harness", f"{SON}/table-only", w) for w in ("count", "remove"))
    iv = lambda v: [d3(x) for x in v]
    rule, full = f"{QWEN}/table-rules", f"{QWEN}/table-harness"
    r1, r2 = d.readable_difference(full, rule, [rule]), d.readable_difference(full, rule, [rule, full])
    num = r"([+−]?[0-9.]+)"
    return [
        ("検査プログラムだけの指摘の内訳", r"誤り (\d+) 個のうち、検査プログラムだけで指摘になったのは (\d+) 個、疑いとして LLM に渡したのは (\d+) 個、どちらの印も付かなかったのは (\d+) 個", [len(po), n["pointed"], n["suspect"], n["none"]]),
        ("層ごとの数", r"層2 の (\d+) 個のうち (\d+) 個を指して (\d+) 個を正しく扱い、層3 の (\d+) 個のうち (\d+) 個を指して (\d+) 個を正しく扱った", [*lay["2"], *lay["3"]]),
        ("除くセルを誤検出に数えた値", r"この (\d+) つを誤検出に数えると、総合 F1 値は ([0-9.]+) になる", [extra, f3(2 * ok / (2 * det + fa + extra + miss))]),
        ("Gemma 4 E4B の表のみの別の値", r"採点から除くセルの決め方が変わり（[^）]*）、([0-9.]+) になる", [f3(d.f1(f"{E4B}/table-only", "program")[0])]),
        ("誤りを入れていないセルの分け", r"実行の前に採点から除くと決めたセルのほかに (\d+) 個あった。内訳は、決定不能セルが (\d+) 個、誤検出が (\d+) 個、元の表に残っていた誤りが (\d+) 個", [len(cells), kl["undecidable"], kl["false_alarm"], kl["genuine"]]),
        ("Qwen4-35B-A3B の答えが読めた問題だけの差", rf"答えが読めた (\d+) 問題だけの差は {num} \[{num}, {num}\]、両方の答えが読めた (\d+) 問題だけの差は {num} \[{num}, {num}\]", [r1[0], *iv(r1[1:]), r2[0], *iv(r2[1:])]),
        ("Sonnet の表＋ハーネス − 表のみ", rf"表＋ハーネス − 表のみの差は {num} \[{num}, {num}\]（決定不能セルを除くと {num} \[{num}, {num}\]）", [*iv(a), *iv(b)]),
    ]


def check_thesis(d, t):
    """本論文の字と、作った値を 1 つずつ照らす。返り値は (照らした値の数, 違いの一覧, 理由の分かっている違いの一覧)。"""
    md = (ROOT / "thesis/honbun.md").read_text(encoding="utf-8")
    n, bad, why = Counter(), [], []
    for name, (keys, rows, columns) in specs(t).items():
        no = "表" + NUMBER[name]
        head, body = thesis_table(md, NUMBER[name])
        if [k for k in keys if k not in head]:
            bad.append(f"{no}: 行を引く列 {keys} が見出しに無い（{head}）")
            continue
        seen = Counter()
        body = [dict(zip(head, c, strict=True)) for c in body]
        if name == "secondary":      # 本論文が 3 比較をまとめた 1 行は、3 つの記録の行と 1 つずつ照らす
            body = [x for r in body for x in ([{**r, "モデル": MODEL[m]} for m in OPEN3] if r["モデル"] == "3 つのオープンモデルのそれぞれ（3 比較）" else [r])]
        for r in body:
            k = tuple(plain(r[x]) if (plain(r[x]),) in rows or len(keys) > 1 else r[x] for x in keys)
            seen[k] += 1
            if k not in rows:
                bad.append(f"{no}: 照らし方の無い行 {'・'.join(k)}")
                continue
            for h in (x for x in head if x not in keys):
                make = columns.get(h) or columns.get(plain(h))
                if not make:
                    bad.append(f"{no}: 照らし方の無い列「{h}」")
                    continue
                got = make(rows[k])
                n[no] += 1
                if r[h] != got:
                    reason = known(name, k, plain(h), r[h], got, t)
                    (why if reason else bad).append(f"{no} {'・'.join(k)}・{h}: 本論文 {r[h]} / 計算 {got}" + (f"。{reason}" if reason else ""))
        optional = {("LoRA 版の学習データに含めなかった種類の誤り",)}
        bad += [f"{no}: 本論文に無い行 {'・'.join(k)}" for k in rows if k not in seen and k not in optional] + [f"{no}: 2 回ある行 {'・'.join(k)}" for k, c in seen.items() if c > 1]
    for where, form, got in sentences(d, t):
        m = re.findall(form, md)
        if len(m) != 1:
            bad.append(f"文「{where}」が {len(m)} か所に当たる（言い回しが替わったら tables.py の sentences を直す）")
            continue
        for x, y in zip(m[0] if isinstance(m[0], tuple) else m, got, strict=True):
            n["文"] += 1
            if x != str(y):
                bad.append(f"文「{where}」: 本論文 {x} / 計算 {y}")
    return n, list(dict.fromkeys(bad)), why


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--from", dest="src", default=str(RES / "comparisons.json"))
    a = ap.parse_args()
    d = Data(json.loads(Path(a.src).read_text(encoding="utf-8")))
    t = build(d)
    text, stale = {path_of(k): to_text(rows) for k, rows in t.items()}, []
    for rel, s in text.items():
        p = RES / rel
        if a.write:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(s, encoding="utf-8")
        elif not p.is_file() or p.read_text(encoding="utf-8") != s:
            stale.append(f"results/ の表と違う: {rel}")
    stale += [f"このプログラムが作らない表が残っている: {p.relative_to(RES)}" for x in ("tables", "figures") for p in sorted((RES / x).glob("*.csv")) if str(p.relative_to(RES)) not in text]
    n, bad, why = check_thesis(d, t)
    print(f"作った表 {len(t)}・results/ と違う表 {len(stale)}・本論文と照らした値 {sum(n.values())}（{'・'.join(f'{k} {v}' for k, v in n.items())}）・違う値 {len(bad)}・理由の分かっている違い {len(why)}")
    for x in [*stale, *bad]:
        print("  ", x)
    for x in why:
        print("   理由の分かっている違い:", x)
    return 1 if stale or bad else 0


if __name__ == "__main__":
    sys.exit(main())
