"""卒業研究のデモ・研究の部品（公開版）。"""
import csv, io
from pathlib import Path
D = Path(__file__).resolve().parent.parent
def make(n: int = 45) -> str:
    rows = []
    for f in ("fin1-caf5a2bb9632.csv", "fin2-dabe04b7fd75.csv"):
        rs = list(csv.DictReader(io.StringIO((D / "samples" / f).read_text(encoding="utf-8-sig")))); rows += rs
    cols = [c for c in rs[0] if all(c in r for r in rows)]
    base, k = list(rows), 0
    while len(rows) < n:
        r = dict(base[k % len(base)]); r["名称"] += f"別館{k + 1}"; r["名称_カナ"] += "ベッカン"; rows.append(r); k += 1
    b = io.StringIO(); w = csv.writer(b, lineterminator="\r\n"); w.writerow(cols)
    for i, r in enumerate(rows[:n], 1):
        w.writerow([str(i) if c == "ID" else r[c] for c in cols])
    return b.getvalue()
if __name__ == "__main__":
    import sys
    sys.stdout.write(make(int(sys.argv[1]) if len(sys.argv) > 1 else 45))
