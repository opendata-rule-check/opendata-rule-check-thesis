#!/usr/bin/env python3
"""ハーネスのプログラム（code/harness-v4/）を公開の 37 問題で実行し、実験の時の記録と照らすプログラム。モデルは呼ばない。

使い方（repo の根で）:
  python3 -m pip install requests          照合の道具の部品の 1 つが使う
  python3 code/analysis/check_harness.py

照らす物:
  1. 検査プログラムと値を決める処理（処理 1・2）の指摘と疑い ↔ eval-data/runs/harness/<条件>/program.jsonl・suspects.jsonl
  2. 21 条件で組んだプロンプトの md5（処理 3）               ↔ eval-data/runs/prompt-md5.csv
  3. 返った文の記録に後処理と採否の判定（処理 4・5）を当てた指摘 ↔ eval-data/runs/harness/<条件>/final/<モデル>.jsonl
  4. 誤りを入れていないセルへの指摘の分け（machine_check.py）   ↔ results/scores/cells.csv の class
  5. 検査プログラムだけの成績の元の記録（処理 1・2 の指摘と疑い） ↔ results/scores/program-only.csv の pointed・suspect

途中の出力は一時の dir に書き、終わると消える。終わりの値は、全部一致なら 0、1 つでも違うか途中で止まれば 1。
"""
import csv
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HV = "code/harness-v4/"
SCRIPTS = HV + "research/investigations/2026-10-21-synthetic-eval-design/scripts/"
PROBLEMS, ANSWERS = "eval-data/problems/fin-in-A.jsonl", "eval-data/answers/fin-in-A.jsonl"
VERSION_OF = {"table-harness": "R4", "table-intermediate-harness": "R2", "table-previous-harness": "R1"}      # 条件 → 処理 1・2 の出力
SONNET_ARGS = {"table-only": ("G-plain", "v1"), "table-only-web": ("G-self", "v1"), "table-rules-tools": ("G-rule", "v4"), "table-rules-web": ("G-self", "v4")}
CLASS = {"a": "genuine", "b": "false_alarm", "c": "undecidable"}


class Failed(Exception):
    pass


def jsonl(p):
    with open(ROOT / p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def table(rel):
    with open(ROOT / rel, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write(p, rows):
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return p


def run(*argv, rule_out=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **({"RF229_R_OUT": str(rule_out)} if rule_out else {}))
    r = subprocess.run([sys.executable, "-B", *map(str, argv)], cwd=ROOT, env=env, capture_output=True, text=True)
    if r.returncode:
        raise Failed(f"{argv[0]} が {r.returncode} で終わった: {((r.stderr or r.stdout).strip().splitlines() or [''])[-1]}")


def main():
    ids = {r["problem"]: r["problem_id"] for r in table("results/scores/problems.csv")}
    problems = jsonl(PROBLEMS)
    columns = {p["chunk_id"]: p["columns"] for p in problems}
    conditions = table("results/conditions.csv")
    total = Counter()

    def compare(name, got, want):
        got, want = Counter(got), Counter(want)
        same, diff = sum((got & want).values()), max(sum((got - want).values()), sum((want - got).values()))      # 1 か所の違いは 1 と数える
        total.update(same=same, diff=diff)
        print(f"{'一致' if not diff else '違う'}  {name}: 合った {same}・違う {diff}", flush=True)
        for x in list((got - want))[:3]:
            print("      計算だけ", x)
        for x in list((want - got))[:3]:
            print("      記録だけ", x)

    def computed(rows):
        return [(r["chunk_id"], r["row"], r["column"], r["tool_code"], bool(r["undecided"]), r["value"]) for r in rows]

    def recorded(rel):
        return [(ids[r["problem"]], r["row"], r["column"], r["code"], bool(r["undecided"]), r["value"]) for r in jsonl(rel)]

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out = {k: tmp / f"{k}.jsonl" for k in ("R1", "R2", "R4")}
        run(SCRIPTS + "rule_fix.py", "run", "--chunks", PROBLEMS, "--out", out["R1"])
        run(HV + "parts-v2/rule_fix_v2.py", "run", "--chunks", PROBLEMS, "--out", out["R2"])
        run(HV + "parts-v4/r4_pre.py", "run", "--rule-out", out["R2"], "--chunks", PROBLEMS, "--flags", HV + "parts-v4/flags-v4-pre.json", "--out", out["R4"])
        for kind, k in VERSION_OF.items():
            compare(f"処理 1・2 の指摘 {kind}", computed(jsonl(out[k])), recorded(f"eval-data/runs/harness/{kind}/program.jsonl"))
            sus = out[k].with_name(f"{k}.suspect.jsonl")
            compare(f"処理 1・2 の疑い {kind}", [(r["chunk_id"], r["row"], r["column"]) for r in jsonl(sus)] if sus.exists() else [],
                    [(ids[r["problem"]], r["row"], r["column"]) for r in jsonl(f"eval-data/runs/harness/{kind}/suspects.jsonl")])

        alone = [r for r in table("results/scores/program-only.csv") if ids[r["problem"]] in columns]
        for name, key, path in (("指摘", "pointed", out["R4"]), ("疑い", "suspect", out["R4"].with_name("R4.suspect.jsonl"))):
            compare(f"検査プログラムだけの{name}", [(r["chunk_id"], str(r["row"]), str(columns[r["chunk_id"]].index(r["column"]) + 1)) for r in jsonl(path)],
                    [(ids[r["problem"]], r["row"], r["column_no"]) for r in alone if r[key] == "1"])

        want = {}
        for r in table("eval-data/runs/prompt-md5.csv"):
            want.setdefault(r["condition"], set()).add((ids[r["problem"]], r["prompt_md5"].replace("-", "")))
        for c in conditions:
            name, kind = c["condition"], c["condition"].split("/")[1]
            d = tmp / name.replace("/", "-")
            d.mkdir()
            rule_out = out[VERSION_OF[kind]] if kind in VERSION_OF else None
            sonnet = name.startswith("claude-")
            if sonnet and kind in SONNET_ARGS:                      # Agent SDK で呼ぶ条件は、1 問題ずつ計画を作る
                got, (cond, rules) = [], SONNET_ARGS[kind]
                for i, p in enumerate(problems):
                    run(HV + "runner-sonnet-fin/c/x_gx_wrap_fin1.py", "plan", "--chunk", write(d / f"{i}.jsonl", [p]), "--cond", cond, "--rules", rules, "--name", "check", "--out", d / f"{i}.json")
                    got += [(r["chunk_id"], r["prompt_md5"]) for r in json.loads((d / f"{i}.json").read_text(encoding="utf-8"))["runs"]]
            else:
                if sonnet:
                    wrapper = [HV + "runner-sonnet-fin/c/x_sonnet_wrap_fin1.py", HV + "runner-sonnet-v4/x_sonnet_wrap_v4.py", "syn"]
                    arm = {"prompt": "L3P-r4-full" if rule_out else "L3P-r4", "think": "default", "role": "ref", "effort": "high"}
                else:
                    argv = next(a for a in json.loads((ROOT / c["settings_file"]).read_text(encoding="utf-8"))["arms"] if a["name"].startswith("F1_"))["exec"]["argv"]
                    wrapper = [argv[argv.index("--wrapper") + 1]]
                    arm = {"prompt": argv[argv.index("--prompt") + 1], "think": argv[argv.index("--think") + 1] == "on"}
                (d / "condition.json").write_text(json.dumps({"name": "check", "set": problems[0]["set"], "arms": [{"model": c["model_id"], **arm}]}, ensure_ascii=False), encoding="utf-8")
                run(*wrapper, "plan", "--chunks", PROBLEMS, "--conditions", d / "condition.json", "--out", d / "plan.json", rule_out=rule_out)
                got = [(r["chunk_id"], r["prompt_md5"]) for r in json.loads((d / "plan.json").read_text(encoding="utf-8"))["runs"]]
            compare(f"処理 3 のプロンプト {name}", got, want[name])

        for c in conditions:
            model, kind = c["condition"].split("/")
            if kind not in VERSION_OF:
                continue
            last = {r["problem_id"]: r["answer"] for r in jsonl(f"eval-data/runs/answers/{c['condition']}.jsonl")}      # 実行し直した問題は 2 回目を使う
            runs = write(tmp / "answers.jsonl", [{"spec": {"chunk_id": k}, "content": v} for k, v in sorted(last.items())])
            stem, common = tmp / f"post-{model}-{kind}", ("--chunks", PROBLEMS, "--rule-out", out[VERSION_OF[kind]], "--l-runs", runs)
            if kind == "table-harness":
                run(HV + "gate/post_v4.py", *common, "--out-stem", stem)
                made = Path(f"{stem}.s53v4.sens-all.jsonl")
            else:
                run(HV + ("post/rf229_full.py" if kind == "table-intermediate-harness" else "parts-v1/bin/rf253_full_v1.py"), "s53", *common, "--out", f"{stem}.s53.jsonl")
                made = Path(f"{stem}.s53.sens-all.jsonl")
            compare(f"処理 4・5 の後の指摘 {c['condition']}", computed(jsonl(made)), recorded(f"eval-data/runs/harness/{kind}/final/{model}.jsonl"))

        want = {(ids[r["problem"]], int(r["row"]), columns[ids[r["problem"]]][int(r["column_no"]) - 1], r["class"]) for r in table("results/scores/cells.csv") if r["class"] and ids[r["problem"]] in columns}
        cells = write(tmp / "cells.jsonl", [{"chunk_id": a, "row": b, "column": col} for a, b, col, _ in sorted(want)])
        run(HV + "machine-check/machine_check.py", "run", "--chunks", PROBLEMS, "--answers", ANSWERS, "--cells", cells, "--out", tmp / "class.jsonl")
        compare("指摘の分け", [(r["chunk_id"], r["row"], r["column"], CLASS[r["cls_main"]]) for r in jsonl(tmp / "class.jsonl")], want)
    print(f"問題 {len(problems)}・合った {total['same']}・違う {total['diff']}")
    return 1 if total["diff"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Failed as e:
        print("止まった:", e)
        sys.exit(1)
