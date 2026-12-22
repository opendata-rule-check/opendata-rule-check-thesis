"""卒業研究のハーネス v4 の部品（公開版）。"""
import csv
import json
import os
import re

D = "02-thesis/municipal-opendata/code/impl/tests/fixtures/opendata"
FILES = ["taito_aed", "suginami_aed", "matsuyama_ehime_aed", "taito_hinanjo"]
OUT = "02-thesis/municipal-opendata/investigations/2026-10-05-llm-eval-design/month_name_cells.json"
MONTHS = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}
MON = "|".join(MONTHS)
RE_MD = re.compile(r"^(\d{1,2})月(\d{1,2})日$")
RE_MON_N = re.compile(rf"^({MON})-(\d{{1,4}})$")
RE_N_MON = re.compile(rf"^(\d{{1,4}})-({MON})$")
RE_SERIAL = re.compile(r"^\d{5}$")

def read_csv(path):
    for enc in ("utf-8-sig", "cp932", "utf-8", "shift_jis"):
        try:
            with open(path, encoding=enc, newline="") as f:
                return list(csv.reader(f))
        except (UnicodeDecodeError, csv.Error):
            continue
    raise RuntimeError(f"読めない: {path}")

def first_pair(tail):
    m = re.match(r"^\D{0,3}(\d{1,4})-(\d{1,4})", tail)
    return f"{int(m.group(1))}-{int(m.group(2))}" if m else None

def rightmost(ren, pat):
    idxs = [mm.start() for mm in re.finditer(r"(?<!\d)" + re.escape(pat) + r"(?!\d)", ren)]
    return idxs[-1] if idxs else -1

def resolve(ren, cho, cands):
    ""
    for label, key in (("a_cho_as_is", cho), ("b_cho_no_chome", cho.replace("丁目", "") if cho else cho)):
        if label == "b_cho_no_chome" and (not key or key == cho):
            continue
        if key and key in ren:
            got = first_pair(ren.split(key, 1)[1])
            if got in cands:
                return got, label
    pos = {c: rightmost(ren, c) for c in cands}
    best = max(cands, key=lambda c: pos[c])
    if pos[best] == -1:
        return None, "unresolved"
    return best, "c_rightmost"

def main():
    table, cells = {}, []
    for fname in FILES:
        rows = read_csv(f"{D}/{fname}.csv")
        hdr, body = rows[0], rows[1:]
        ib, ir, ic = hdr.index("所在地_番地以下"), hdr.index("所在地_連結表記"), hdr.index("所在地_町字")
        t = {"rows_nonempty": 0, "md": 0, "mon_n": 0, "n_mon": 0, "serial": 0,
             "mon_n_resolved": 0, "mon_n_as_m_n": 0, "mon_n_as_n_m": 0, "mon_n_n_gt_31": 0}
        for i, r in enumerate(body):
            if len(r) <= max(ib, ir, ic):
                continue
            raw = r[ib].strip()
            if not raw:
                continue
            t["rows_nonempty"] += 1
            if RE_MD.match(raw):
                t["md"] += 1
            elif RE_N_MON.match(raw):
                t["n_mon"] += 1
            elif RE_SERIAL.match(raw):
                t["serial"] += 1
            m = RE_MON_N.match(raw)
            if not m:
                continue
            t["mon_n"] += 1
            mon, n = MONTHS[m.group(1)], int(m.group(2))
            t["mon_n_n_gt_31"] += n > 31
            c_mn, c_nm = f"{mon}-{n}", f"{n}-{mon}"
            cands = [c_mn] if c_mn == c_nm else [c_mn, c_nm]
            tv, how = resolve(r[ir].strip(), r[ic].strip(), cands)
            if tv is not None:
                t["mon_n_resolved"] += 1
                t["mon_n_as_m_n" if tv == c_mn else "mon_n_as_n_m"] += 1
            cells.append({"file": fname, "row_index_0based_in_body": i, "display": raw,
                          "month": mon, "number": n, "candidates": cands,
                          "true_value": tv, "method": how})
        table[fname] = t

    keys = list(next(iter(table.values())).keys())
    print("file".ljust(22) + " ".join(k.rjust(9) for k in keys))
    for f, t in table.items():
        print(f.ljust(22) + " ".join(str(t[k]).rjust(9) for k in keys))
    tot = {k: sum(t[k] for t in table.values()) for k in keys}
    print("TOTAL".ljust(22) + " ".join(str(tot[k]).rjust(9) for k in keys))
    methods = {}
    for c in cells:
        methods[c["method"]] = methods.get(c["method"], 0) + 1
    print("methods", methods)
    for c in cells:
        if c["true_value"] is None:
            print("unresolved", c["file"], c["row_index_0based_in_body"], c["display"])
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"per_file": table, "total": tot, "methods": methods, "cells": cells},
                  f, ensure_ascii=False, indent=1)
    print("書き込み:", OUT)

if __name__ == "__main__":
    main()
