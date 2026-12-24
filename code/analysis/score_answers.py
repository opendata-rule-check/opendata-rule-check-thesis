#!/usr/bin/env python3
"""返った文（eval-data/runs/answers/）を正解（eval-data/answers/）と照らして採点し、results/scores/cells.csv・runs.csv と比べるプログラム。

使い方（repo の根で）:
  python3 code/analysis/score_answers.py                                 公開している 37 問題 × 21 条件の全部
  python3 code/analysis/score_answers.py --show gemma4-e4b/table-harness P35   1 つの条件・1 つの問題の、セルごとの採点を表示する

採点の部品は、本論文の集計に使った code/harness-v4/score/c0_score.py をそのまま呼ぶ。
検査プログラムを使う条件は、検査プログラムの結果（harness/<条件>/program.jsonl・suspects.jsonl）と、後処理と採否の判定の後の指摘（harness/<条件>/final/）を合わせて採点する。
LLM の応答が途中で切れるか読めない問題は、検査プログラムの指摘だけで採点する。

final/ に在っても採点に入れない指摘が 2 種類ある（37 問題で合わせて 79 件。どの条件に何件かは、実行すると表示する）。
  1. LLM の指摘で、写したセルの値が問題の表の値と違う物（72 件）。文字の正規化（NFKC）をして空白を除いてから比べるので、全角と半角・空白だけの違いは同じとみなす。
  2. 検査プログラムが「疑い」として尋ねたセルで、LLM が「直す」とも「決められない」とも答えなかった物（7 件）。
     7 件とも、本論文に載せていない gemma4-e4b/table-intermediate-harness の指摘で、「誤りではない」と答えた物が 6 件
     （P07 の 16 行・P23 の 25 行・P27 の 5 行の経度、P08 の 24 行・P34 の 20 行の緯度、P36 の 58 行の所在地_連結表記）、答えの無い物が 1 件（P15 の 3 行の経度）。行は元の表の行の番号。

送った文の file のハッシュ値も、実験の時の記録（eval-data/runs/prompt-md5.csv）と照らす。
標準の python（3.10 以上）だけで動く。終わりの値は、全部一致なら 0、1 つでも違えば 1。
"""
import csv
import hashlib
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "eval-data/runs"


def jsonl(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def table(rel):
    with open(ROOT / rel, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_scorer():
    spec = importlib.util.spec_from_file_location("c0_score", ROOT / "code/harness-v4/score/c0_score.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def score(conditions, problems, answers, ids):
    """条件ごとに、採点の部品が読む形へ直して採点する。返すのは、セルごとの採点と、条件ごとの数え。"""
    c0 = load_scorer()
    arms = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)

        def write(name, rows):
            (tmp / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
            return str(tmp / name)

        def program(rows):
            return [{"chunk_id": ids[r["problem"]], "row": r["row"], "column": r["column"], "tool_code": r["code"], "undecided": r["undecided"], "value": r["value"]} for r in rows]
        for i, c in enumerate(conditions):
            model, kind = c.split("/")
            recs = [{"key": f"{c}|{r['problem_id']}", "outcome": "ok" if r["outcome"] == "answered" else "length", "content": r["answer"], "contaminated": False, "try": r["attempt"],
                     "syn": {"chunk_id": r["problem_id"], "model": model, "arm": kind, "prompt": kind, "think": "-", "lora": "-"}} for r in jsonl(RUNS / f"answers/{c}.jsonl")]
            arm = {"name": c, "kind": "llm", "model": model, "arm": kind, "prompt": kind, "think": "-", "lora": "-", "runs": [write(f"{i}-runs.jsonl", recs)]}
            if "harness" in kind:
                h = RUNS / "harness" / kind
                sus = [{"chunk_id": ids[r["problem"]], "row": r["row"], "column": r["column"]} for r in jsonl(h / "suspects.jsonl")]
                arm.update(kind="allin", llm_runs=arm["runs"], suspect_rule="answered", unreadable_rule="llm_zero", r_rule_out=write(f"{i}-program.jsonl", program(jsonl(h / "program.jsonl"))),
                           suspects=write(f"{i}-suspects.jsonl", sus), s53_files={"all": write(f"{i}-final.jsonl", program(jsonl(h / f"final/{model}.jsonl")))})
            arms.append(arm)
        return c0.score_arms(problems, answers, arms)


def prompts_changed():
    """送った文の file のうち、md5 が実験の時の記録と違う物。"""
    want = {r["prompt_file"]: r["prompt_md5"].replace("-", "") for r in table("eval-data/runs/prompt-md5.csv")}
    here = {str(p.relative_to(RUNS)) for p in RUNS.glob("prompts/*/*.txt")}
    return len(want), sorted((here ^ set(want)) | {f for f in here & set(want) if hashlib.md5((RUNS / f).read_bytes()).hexdigest() != want[f]})


def main():
    problems = jsonl(ROOT / "eval-data/problems/fin-in-A.jsonl")
    answers = jsonl(ROOT / "eval-data/answers/fin-in-A.jsonl")
    here = {p["chunk_id"] for p in problems}
    ids = {r["problem"]: r["problem_id"] for r in table("results/scores/problems.csv")}
    no = {v: k for k, v in ids.items()}
    col = {p["chunk_id"]: {n: str(i) for i, n in enumerate(p["columns"], 1)} for p in problems}
    conditions = [r["condition"] for r in table("results/conditions.csv")]
    show = sys.argv[2:4] if sys.argv[1:2] == ["--show"] else None
    rows, counts = score([show[0]] if show else conditions, problems, answers, ids)

    def flag(v):
        return "" if v is None else str(int(bool(v)))
    got_cells, got_runs = {}, {}
    for r in rows:
        p = no[r["chunk_id"]]
        if r["row_type"] == "run":
            got_runs[r["arm_name"], p] = (str(int(not r["unmeasured"])), str(r["n_kept"]))
        else:
            e = r["error_id"]
            got_cells[r["arm_name"], p, str(r["row"]), col[r["chunk_id"]][r["column"]]] = (
                f"{p}{e[-4:]}" if e else "", flag(r["pointed"]), flag(r["fix_ok"]), flag(r["fix_norm_ok"]), flag(r["fix_any_ok"]), flag(r["abstain_ok"]), flag(r["made_value"]),
                {"": "", "fixed": "fixed_in_base_table", "stage2-flag": "flagged_by_automatic_check"}[r["excluded_reason"]])
            if show and p == show[1]:
                print(f"{r['row']} 行 {r['column']}: " + ("誤り" if r["is_error"] else "おとり" if e else "誤りを入れていないセル") + "・" + ("指した" if r["pointed"] else "見落とし")
                      + (f"・直した値 {r['fix']!r}" if r["pointed"] else "") + ("・正しい" if (r["fix_ok"] or r["abstain_ok"]) else "") + ("・採点から除くセル" if r["excluded_reason"] else ""))
    if show:
        return 0
    keys = ("error_id", "pointed", "fix_correct", "fix_correct_normalized", "fix_correct_any_candidate", "withheld_correctly", "made_value", "excluded")
    want_cells = {(r["condition"], r["problem"], r["row"], r["column_no"]): tuple(r[k] for k in keys) for r in table("results/scores/cells.csv") if ids[r["problem"]] in here}
    want_runs = {(r["condition"], r["problem"]): (r["answer_readable"], r["cells_pointed"]) for r in table("results/scores/runs.csv") if ids[r["problem"]] in here}
    bad = [k for k in sorted(set(want_cells) | set(got_cells)) if want_cells.get(k) != got_cells.get(k)] + [k for k in sorted(set(want_runs) | set(got_runs)) if want_runs.get(k) != got_runs.get(k)]
    print(f"問題 {len(here)}・条件 {len(conditions)}・採点したセル {len(got_cells)}・条件×問題 {len(got_runs)}・記録と違う {len(bad)}")
    for k in bad[:20]:
        print("  ", *k, "記録", want_cells.get(k) or want_runs.get(k), "採点", got_cells.get(k) or got_runs.get(k))
    left = {c: (n.get("b_dropped_by_stage2_filter", 0), n.get("suspect_dropped_not_error", 0) + n.get("suspect_dropped_none", 0)) for c, n in counts.items()}
    print(f"final/ に在って採点に入れない指摘: 写したセルの値が違う {sum(a for a, _ in left.values())}・疑いのセルに「直す」「決められない」と答えていない {sum(b for _, b in left.values())}")
    for c, (a, b) in left.items():
        if a or b:
            print(f"   {c}: {a}・{b}")
    n, changed = prompts_changed()
    print(f"送った文の file {n}・実験の時の md5 と違う {len(changed)}", *changed[:5])
    return 1 if bad or changed else 0


if __name__ == "__main__":
    sys.exit(main())
