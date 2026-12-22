"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
H = Path.home()
RF229_FULL = Path(__file__).resolve().parents[1] / "post/rf229_full.py"
V3_POST = (Path(__file__).resolve().parents[1] / "research/investigations"
           / "2026-10-21-synthetic-eval-design/loop/v3/v3_post.py")
FLAGS_V3 = Path(__file__).resolve().parents[1] / "gate/flags-v3.json"
PINS = {RF229_FULL: "492c2090", V3_POST: "8568f446", FLAGS_V3: "40aa4731"}
MODES = ("", ".sens-all", ".sens-noterr")

def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()

def pins_ok() -> list[str]:
    return [p.name for p, h in PINS.items() if not p.exists() or md5(p)[:8] != h]

def run(a) -> int:
    bad = pins_ok()
    if bad:
        print("止め（rc 6）: 凍結の版と md5 が違う: " + ", ".join(bad), file=sys.stderr)
        return 6
    stem = str(a.out_stem)
    r = subprocess.run([sys.executable, "-B", str(RF229_FULL), "s53", "--chunks", str(a.chunks), "--rule-out", str(a.rule_out),
                        "--l-runs", str(a.l_runs), "--out", stem + ".s53.jsonl"])
    if r.returncode != 0:
        print(f"止め（rc {r.returncode}）: s53", file=sys.stderr)
        return r.returncode
    for m in MODES:
        r = subprocess.run([sys.executable, "-I", "-B", str(V3_POST), "apply", "--s53", stem + ".s53" + m + ".jsonl",
                            "--rule-out", str(a.rule_out), "--chunks", str(a.chunks), "--flags", str(FLAGS_V3),
                            "--out", stem + ".s53v4" + m + ".jsonl"])
        if r.returncode != 0:
            print(f"止め（rc {r.returncode}）: v3_post {m or 'main'}", file=sys.stderr)
            return r.returncode
    print("済（H-v4 の後の段）")
    return 0

def selftest() -> int:
    ok = True
    def t(name, cond):
        nonlocal ok
        print(("ok  " if cond else "NG  ") + name)
        ok = ok and bool(cond)
    t("凍結の 3 つの md5 の頭が合う", not pins_ok())
    spec = importlib.util.spec_from_file_location("v3post_frozen", V3_POST)
    v3 = importlib.util.module_from_spec(spec); spec.loader.exec_module(v3)
    fl = json.loads(FLAGS_V3.read_text(encoding="utf-8"))
    ch = {"chunk_id": "c1", "columns": ["人数", "緯度"], "row_nos": [1, 2, 3],
          "rows": [["約120人", "35.10"], ["100以上", "35.11"], ["80", "35.12"]]}
    r4 = [{"chunk_id": "c1", "row": 1, "column": "人数", "tool_code": "F-NUMBER-TEXT", "value": "120", "undecided": False},
          {"chunk_id": "c1", "row": 2, "column": "人数", "tool_code": "F-NUMBER-TEXT", "value": None, "undecided": True}]
    s53 = [dict(r4[0]), dict(r4[1]),
           {"chunk_id": "c1", "row": 3, "column": "人数", "tool_code": "L3P-r2", "value": "80", "undecided": False}]
    out, n = v3.apply_v3(s53, r4, [], {"c1": ch}, fl)
    t("R v4 の rule_out では v3_post の R v3 の段が何も置かない（_set の数が 0）",
      not any(k.startswith(("Rm_set", "Rn_set", "Ro_set")) for k in n))
    got = {(r["row"], r["column"]): r["value"] for r in out}
    t("R v4 の確定の値はそのまま残る", got.get((1, "人数")) == "120")
    t("門は効く（(b) で元の値と同じ値は B2x で捨てる）", (3, "人数") not in got and n.get("B2x_drop") == 1)
    print("selftest", "ok" if ok else "NG")
    return 0 if ok else 1

def main() -> int:
    if sys.argv[1:] == ["selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("chunks", "rule-out", "l-runs", "out-stem"):
        ap.add_argument("--" + k, type=Path, required=True)
    return run(ap.parse_args())

if __name__ == "__main__":
    sys.exit(main())
