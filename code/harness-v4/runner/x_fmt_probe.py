#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import x_eout_patch

x_eout_patch.install()
import syn_plan as sp

x_eout_patch.install_conditions(sp)

def main(argv: list[str]) -> int:
    src, dst = Path(argv[0]), Path(argv[1])
    out = {}
    for line in src.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        sp.sc.validate_chunk(d)
        sp.register(d)
        fam = ((sp.lp.NEG_PROF.get(d["chunk_id"]) or {}).get("dataset") or {}).get("family") or ""
        out[d["chunk_id"]] = bool(fam)
    dst.write_text(json.dumps(out, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
