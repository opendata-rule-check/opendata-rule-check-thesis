"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import math
import re

EXAMPLE_VALUES = ("18-9", "1-25")
_MD = re.compile(r"^(\d{1,2})月(\d{1,2})日$")

def naive(dateified: str) -> str:
    m = _MD.match(dateified)
    if not m:
        raise ValueError(f"X月Y日 の形でない: {dateified!r}")
    return f"{int(m.group(1))}-{int(m.group(2))}"

def swap(dateified: str) -> str:
    x, y = naive(dateified).split("-")
    return f"{y}-{x}"

def classify_call(answers: list[dict]) -> str:
    ""
    n = len(answers)
    if n == 0:
        raise ValueError("答えが0件")
    cands = [set(a["candidates"].split(";")) for a in answers]
    got = [a["normalized_answer"] for a in answers]
    copied = any(g in EXAMPLE_VALUES and g not in c for g, c in zip(got, cands))
    off = sum(1 for g, c, a in zip(got, cands, answers) if g not in c and g != swap(a["dateified"]))
    if copied or off >= max(1, round(0.15 * n)):
        return "X"
    need = math.ceil(0.9 * n)
    if sum(1 for g, a in zip(got, answers) if g == naive(a["dateified"])) >= need:
        return "N"
    if sum(1 for g, a in zip(got, answers) if g == swap(a["dateified"])) >= need:
        return "S"
    return "other"
