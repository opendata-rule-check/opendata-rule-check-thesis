#!/usr/bin/env python3
"""確証用データの乱数の種を、対象の団体コードの一覧から計算する。使い方: python3 code/eval-data/make_seed.py <団体コードを 1 行に 1 つ書いた file>"""
import csv, hashlib, sys
from pathlib import Path
P = Path(sys.argv[1])
with open(P, encoding="utf-8", newline="") as f:
    lgs = sorted(x.strip().zfill(6) for x in f if x.strip())
text = "iniad-02-fin-v1|" + "\n".join(lgs)
h = hashlib.sha256(text.encode("utf-8")).hexdigest()
print(f"団体 {len(lgs)}・つないだ字の SHA-256 頭 16 字 {h[:16]}・SHA-256 頭 8 字 {h[:8]}・種 {int(h[:8], 16)}")
