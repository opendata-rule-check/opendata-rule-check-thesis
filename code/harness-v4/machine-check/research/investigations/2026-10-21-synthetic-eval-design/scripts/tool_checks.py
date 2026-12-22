"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import inject as inj
import schema as sc

TOOL_CHECKS_VERSION = "syn-toolchecks/1"
NEED_KEYS = ("chunk_id", "row", "column", "value")

class Stop(Exception):
    pass

def check_one(d: dict, n: dict, td: str) -> dict:
    ""
    if n["row"] not in d["row_nos"] or n["column"] not in d["columns"]:
        raise Stop(f"need の行・列が塊に無い: {n}")
    c = sc.Chunk.from_dict(d)
    i, j = d["row_nos"].index(n["row"]), d["columns"].index(n["column"])
    rows = [list(r) for r in d["rows"]]
    rows[i][j] = n["value"]
    _, f1, _ = inj._profile_rows(c, rows, td)
    r2 = copy.deepcopy(rows)
    r2[i][j] = ""
    _, f2, _ = inj._profile_rows(c, r2, td)
    c1, c2 = inj._counts(f1), inj._counts(f2)
    codes = sorted({f"{k[0]}:{k[2]}" for k, m in c1.items() if k[2] in inj.FLAG_LEVELS and c2.get(k, 0) < m})
    return {**n, "violates": bool(codes), "codes": codes}

def tool_checks(chunks: list[dict], need: list[dict]) -> list[dict]:
    by_c = {c["chunk_id"]: c for c in chunks}
    out = []
    with tempfile.TemporaryDirectory(prefix="toolchk_") as td:
        for n in need:
            miss = [k for k in NEED_KEYS if k not in n]
            if miss:
                raise Stop(f"need の行に欄が無い {miss}: {n}")
            if n.get("chunk_id") not in by_c:
                raise Stop(f"need の塊が塊のファイルに無い: {n.get('chunk_id')}")
            out.append(check_one(by_c[n["chunk_id"]], n, td))
    return out

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="L→R の道具の判定（combine.py run --checks に渡す）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--chunks", required=True, type=Path)
    r.add_argument("--need", required=True, type=Path)
    r.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    try:
        out = tool_checks(sc.read_chunks(a.chunks), sc.read_jsonl(a.need))
    except Stop as e:
        print(f"[toolchk] 止めた: {e}", file=sys.stderr)
        return 2
    md5 = sc.write_jsonl(a.out, out)
    meta = {"version": TOOL_CHECKS_VERSION, "script_md5": sc.md5_file(Path(__file__)),
            "inject_md5": sc.md5_file(Path(inj.__file__)), "out_md5": md5,
            "inputs": {str(p): sc.md5_file(p) for p in (a.chunks, a.need)},
            "n": len(out), "violates": sum(o["violates"] for o in out)}
    Path(str(a.out) + ".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: meta[k] for k in ("n", "violates", "out_md5")}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
