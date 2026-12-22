"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
TOOLS = (Path(__file__).resolve().parents[1] / "research/opendata-survey/tools")
sys.path.insert(0, str(TOOLS))

def level_of(code: str) -> str:
    ""
    if code.startswith("R2-"):
        return "violation"
    from conformance import checks
    if code not in checks.REG:
        return "unknown"
    return checks.reg_view(code, "f")[1]

def keeps_against_not_error(codes: list[str], level=level_of) -> bool:
    ""
    return any(level(c) in ("violation", "unknown", "ambiguous") for c in codes)

def op_rl_rk(rule_rows: list[dict], cell_answers: dict[tuple, tuple], suspects: list[dict] | None = None,
             level=level_of) -> tuple[dict, dict]:
    ""
    cells, n = {}, Counter()
    for o in rule_rows:
        k = (o["chunk_id"], o["row"], o["column"])
        v = o["value"]
        if v is None:
            got = cell_answers.get(k)
            if got is None:
                n["no_cell_run"] += 1
            elif not got[0]:
                n["cell_unmeasured"] += 1
            elif got[2] == "not_error":
                if keeps_against_not_error((o.get("tool_code") or "").split(";"), level):
                    n["not_error_kept"] += 1
                else:
                    n["not_error_dropped"] += 1
                    continue
            elif got[2] == "fix" and got[1] is not None:
                v = got[1]
                n["asked_fix"] += 1
            else:
                n["asked_undecided"] += 1
        cells[k] = v
    for s in suspects or []:
        k = (s["chunk_id"], s["row"], s["column"])
        if k in cells:
            continue
        got = cell_answers.get(k)
        if got and got[0] and got[2] == "fix" and got[1] is not None:
            cells[k] = got[1]
            n["suspect_fixed"] += 1
        else:
            n["suspect_not_pointed"] += 1
    return cells, dict(n)

def _selftest() -> int:
    lv = {"F-LGCODE-CHECKDIGIT": "violation", "V-X": "deviation"}.get
    rows = [dict(chunk_id="c", row=1, column="A", tool_code="F-LGCODE-CHECKDIGIT", value=None, undecided=True),
            dict(chunk_id="c", row=2, column="A", tool_code="V-X", value=None, undecided=True),
            dict(chunk_id="c", row=3, column="A", tool_code="F-LGCODE-CHECKDIGIT", value="131016", undecided=False),
            dict(chunk_id="c", row=4, column="A", tool_code="F-LGCODE-CHECKDIGIT", value=None, undecided=True)]
    ans = {("c", 1, "A"): (True, None, "not_error"), ("c", 2, "A"): (True, None, "not_error"),
           ("c", 4, "A"): (True, "131016", "fix"), ("c", 9, "B"): (True, "x", "fix")}
    sus = [dict(chunk_id="c", row=9, column="B"), dict(chunk_id="c", row=8, column="B")]
    cells, n = op_rl_rk(rows, ans, sus, level=lambda c: lv(c, "unknown"))
    want = {("c", 1, "A"): None, ("c", 3, "A"): "131016", ("c", 4, "A"): "131016", ("c", 9, "B"): "x"}
    ok = cells == want and n.get("not_error_kept") == 1 and n.get("not_error_dropped") == 1
    print("当たり" if ok else f"外れ: {cells} {n}")
    return 0 if ok else 1

if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        sys.exit(_selftest())
    print(__doc__)
    sys.exit(2)
