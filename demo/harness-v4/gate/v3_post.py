"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
import tempfile
from collections import Counter
from pathlib import Path

VERSION = "f557-v3post/1"
B_CODE = "L3P-r2"
NUM = re.compile(r"^-?[0-9]+(?:\.[0-9]+)?$")
DIGITS = "".join(map(str, range(10)))

def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()

def read_jsonl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

def write_jsonl(p: Path, rows: list[dict]) -> None:
    p.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8")

def cell(ch: dict, row: int, col: str) -> str:
    v = ch["rows"][ch["row_nos"].index(row)][ch["columns"].index(col)]
    return "" if v is None else str(v)

def lgcode_ok(v: str) -> bool:
    ""
    if not re.fullmatch(r"[0-9]{6}", v):
        return False
    s = sum(int(d) * w for d, w in zip(v[:5], (6, 5, 4, 3, 2)))
    return (11 - s % 11) % 10 == int(v[5])

def rm_value(v: str, fl: dict) -> str | None:
    ""
    alt = lambda xs: "|".join(map(re.escape, xs)) or r"(?!)"
    m = re.fullmatch(rf"\s*({alt(fl['prefixes'])})?\s*([0-9]+(?:\.[0-9]+)?)\s*(?:{alt(fl['units'])})?\s*({alt(fl['suffixes'])})?\s*", v)
    if not m or NUM.fullmatch(v.strip()):
        return None
    if fl.get("require_approx_word", True) and not (m.group(1) or m.group(3)):
        return None
    return m.group(2)

def rn_value(ch: dict, row: int, col: str, fl: dict) -> str | None:
    j = ch["columns"].index(col)
    vals = [("" if r[j] is None else str(r[j])) for k, r in zip(ch["row_nos"], ch["rows"]) if k != row]
    vals = [x for x in vals if x != ""]
    if not vals:
        return None
    top, n = Counter(vals).most_common(1)[0]
    if n / len(vals) >= fl["min_share"] and lgcode_ok(top) and top != cell(ch, row, col):
        return top
    return None

def ro_value(ch: dict, row: int, col: str, fl: dict) -> str | None:
    j = ch["columns"].index(col)
    v = cell(ch, row, col)
    if not NUM.fullmatch(v):
        return None
    others = [float(x) for k, r in zip(ch["row_nos"], ch["rows"]) if k != row
              for x in [("" if r[j] is None else str(r[j]))] if NUM.fullmatch(x)]
    if len(others) + 1 < fl["min_n"]:
        return None
    med = statistics.median(others + [float(v)])
    if abs(float(v) - med) < fl["min_dev_deg"]:
        return None
    near = [y for y in others if abs(y - med) < fl["min_dev_deg"]]
    if not near:
        return None
    lo, hi = min(near) - fl["margin_deg"], max(near) + fl["margin_deg"]
    cands = set()
    for p, c in enumerate(v):
        if not c.isdigit():
            continue
        for d in DIGITS:
            if d == c:
                continue
            w = v[:p] + d + v[p + 1:]
            if NUM.fullmatch(w) and lo <= float(w) <= hi:
                cands.add(w)
    return cands.pop() if len(cands) == 1 else None

def apply_v3(s53: list[dict], rule_out: list[dict], suspects: list[dict], chunks: dict, flags: dict
             ) -> tuple[list[dict], Counter]:
    n: Counter = Counter()
    rkey = {(r["chunk_id"], r["row"], r["column"]): r for r in rule_out}
    skey = {(s["chunk_id"], s["row"], s["column"]): s for s in suspects if (s["chunk_id"], s["row"], s["column"]) not in rkey}
    recs = {(r["chunk_id"], r["row"], r["column"]): dict(r) for r in s53}
    schema = next((r.get("schema") for r in s53 if r.get("schema")), "syn-rule-out/1")

    r3: set = set()
    def put(k, code, val, name):
        if k[0] not in chunks:
            n[name + "_no_chunk"] += 1
            return
        old = recs.get(k)
        recs[k] = {"chunk_id": k[0], "row": k[1], "column": k[2], "tool_code": (old or {}).get("tool_code") or code,
                   "value": val, "undecided": False, "schema": (old or {}).get("schema") or schema}
        r3.add(k)
        n[name + ("_set_over_llm_value" if old and old.get("value") not in (None, val) else
                  "_set_same" if old and old.get("value") == val else "_set_was_undecided" if old else "_set_added")] += 1
    for k, r in rkey.items():
        if r.get("value") is not None or k[0] not in chunks:
            continue
        ch = chunks[k[0]]
        if flags["Rm"]["on"] and r["tool_code"] in flags["Rm"]["codes"]:
            v = rm_value(cell(ch, k[1], k[2]), flags["Rm"])
            if v is not None:
                put(k, r["tool_code"], v, "Rm")
            else:
                n["Rm_no_value"] += 1
        if flags["Rn"]["on"] and r["tool_code"] in flags["Rn"]["codes"]:
            v = rn_value(ch, k[1], k[2], flags["Rn"])
            if v is not None:
                put(k, r["tool_code"], v, "Rn")
            else:
                n["Rn_no_value"] += 1
    for k, s in skey.items():
        if flags["Ro"]["on"] and s["code"] in flags["Ro"]["codes"] and k[0] in chunks:
            v = ro_value(chunks[k[0]], k[1], k[2], flags["Ro"])
            if v is not None:
                put(k, s["code"], v, "Ro")
            else:
                n["Ro_no_value"] += 1

    def is_b(k, r):
        return r.get("tool_code") == B_CODE and k not in rkey and k not in skey and k not in r3
    bk = [k for k, r in recs.items() if is_b(k, r)]
    col_n = Counter((k[0], k[2]) for k in bk)
    same_n = Counter((k[0], k[2], recs[k].get("value")) for k in bk if recs[k].get("value") not in (None, ""))
    drop = set()
    for k in bk:
        r, v = recs[k], recs[k].get("value")
        ch = chunks.get(k[0])
        if flags["B1"] and v in (None, ""):
            drop.add(k); n["B1_drop"] += 1; continue
        if flags["B2x"] and ch is not None and v == cell(ch, k[1], k[2]):
            drop.add(k); n["B2x_drop"] += 1; continue
        if flags["B3s"]["on"] and same_n[(k[0], k[2], v)] >= flags["B3s"]["min_rows"]:
            drop.add(k); n["B3s_drop"] += 1; continue
        if flags["B3c5"]["on"] and col_n[(k[0], k[2])] >= flags["B3c5"]["min_rows"]:
            drop.add(k); n["B3c5_drop"] += 1; continue
        n["b_kept"] += 1
    for k in list(recs):
        if k in drop or k in r3:
            continue
        r = recs[k]
        if flags["S1"] and k in skey and r.get("value") in (None, ""):
            drop.add(k); n["S1_drop"] += 1; continue
        if flags["S3"]["on"] and k in rkey and rkey[k].get("value") is None and rkey[k]["tool_code"] in flags["S3"]["codes"] \
                and r.get("value") is not None:
            r["value"], r["undecided"] = None, True
            n["S3_to_undecided"] += 1
    out = [recs[k] for k in sorted(recs, key=lambda x: str(x)) if k not in drop]
    n["out_records"] = len(out)
    n["in_records"] = len(s53)
    return out, n

def cmd_apply(a) -> int:
    flags = json.loads(a.flags.read_text(encoding="utf-8"))
    chunks = {c["chunk_id"]: c for c in read_jsonl(a.chunks)}
    sp = a.rule_out.with_name(a.rule_out.stem + ".suspect.jsonl")
    sus = read_jsonl(sp) if sp.exists() else []
    out, n = apply_v3(read_jsonl(a.s53), read_jsonl(a.rule_out), sus, chunks, flags)
    write_jsonl(a.out, out)
    head = {"schema": "f557-v3post-head/1", "version": VERSION, "script_md5": md5(Path(__file__)),
            "flags_md5": md5(a.flags), "s53_md5": md5(a.s53), "rule_out_md5": md5(a.rule_out),
            "suspect_md5": md5(sp) if sp.exists() else None, "chunks_md5": md5(a.chunks), "out_md5": md5(a.out),
            "counts": dict(sorted(n.items()))}
    a.out.with_name(a.out.stem + ".head.json").write_text(json.dumps(head, ensure_ascii=False, indent=1) + "\n",
                                                         encoding="utf-8")
    print("済（v3 の後の段）・数の種類の名:", sorted(n))
    return 0

DEFAULT_FLAGS = {
    "B1": True, "B2x": True, "B3s": {"on": True, "min_rows": 3}, "B3c5": {"on": False, "min_rows": 5}, "S1": True,
    "S3": {"on": True, "codes": ["F-ID-BLANK", "R2-QMARK"]},
    "Rm": {"on": True, "codes": ["F-NUMBER-TEXT"], "prefixes": ["約", "およそ"], "suffixes": ["程度", "前後", "頃"],
           "units": ["人", "名", "件", "台", "か所", "箇所", "ヶ所", "カ所", "円", "戸", "世帯", "基", "個"],
           "require_approx_word": True},
    "Rn": {"on": True, "codes": ["F-LGCODE-UNKNOWN"], "min_share": 0.8},
    "Ro": {"on": True, "codes": ["R2-SUSPECT-LATLON"], "min_dev_deg": 0.5, "margin_deg": 0.05, "min_n": 4},
}

def selftest() -> int:
    ch = {"chunk_id": "T1", "row_nos": [1, 2, 3, 4, 5, 6],
          "columns": ["団体コード", "人数", "経度", "名称", "ID"],
          "rows": [["131016", "10", "141.70", "あ", "a1"], ["131016", "約15", "141.71", "い", ""],
                   ["131016", "12", "141.72", "う", "a3"], ["999990", "13", "140.73", "え", "a4"],
                   ["131016", "14", "141.74", "お", "a5"], ["131016", "15", "141.75", "か", "a6"]]}
    chunks = {"T1": ch}
    ro = [{"chunk_id": "T1", "row": 2, "column": "人数", "tool_code": "F-NUMBER-TEXT", "value": None, "undecided": True},
          {"chunk_id": "T1", "row": 4, "column": "団体コード", "tool_code": "F-LGCODE-UNKNOWN", "value": None, "undecided": True},
          {"chunk_id": "T1", "row": 2, "column": "ID", "tool_code": "F-ID-BLANK", "value": None, "undecided": True},
          {"chunk_id": "T1", "row": 1, "column": "名称", "tool_code": "X", "value": "あア", "undecided": False}]
    sus = [{"chunk_id": "T1", "row": 4, "column": "経度", "code": "R2-SUSPECT-LATLON"},
           {"chunk_id": "T1", "row": 5, "column": "名称", "code": "R2-SUSPECT-KANA"}]
    s53 = [dict(r) for r in ro]
    s53[0]["value"] = "99"; s53[0]["undecided"] = False
    s53[2]["value"] = "a2"; s53[2]["undecided"] = False
    s53 += [{"chunk_id": "T1", "row": 5, "column": "名称", "tool_code": "R2-SUSPECT-KANA", "value": None, "undecided": True},
            {"chunk_id": "T1", "row": 3, "column": "名称", "tool_code": B_CODE, "value": None, "undecided": True},
            {"chunk_id": "T1", "row": 6, "column": "名称", "tool_code": B_CODE, "value": "か", "undecided": False},
            {"chunk_id": "T1", "row": 1, "column": "人数", "tool_code": B_CODE, "value": "X", "undecided": False},
            {"chunk_id": "T1", "row": 3, "column": "人数", "tool_code": B_CODE, "value": "X", "undecided": False},
            {"chunk_id": "T1", "row": 5, "column": "人数", "tool_code": B_CODE, "value": "X", "undecided": False},
            {"chunk_id": "T1", "row": 6, "column": "人数", "tool_code": B_CODE, "value": "16", "undecided": False}]
    out, n = apply_v3(s53, ro, sus, chunks, DEFAULT_FLAGS)
    got = {(r["row"], r["column"]): (r["value"], r["tool_code"]) for r in out}
    checks = [
        ("Rm が LLM の値を数で上書き（陽性）", got.get((2, "人数")) == ("15", "F-NUMBER-TEXT")),
        ("Rn が多数の検査数字の合うコードへ（陽性）", got.get((4, "団体コード")) == ("131016", "F-LGCODE-UNKNOWN")),
        ("Ro が 1 桁替えで範囲へ（陽性・s53 に無いセルを足す）", got.get((4, "経度")) == ("141.73", "R2-SUSPECT-LATLON")),
        ("S3 で ID の空欄は決められないへ（陽性）", got.get((2, "ID")) == (None, "F-ID-BLANK")),
        ("R v2 の確定は替えない（陰性）", got.get((1, "名称")) == ("あア", "X")),
        ("S1 で値の無い疑いを捨てる（陽性）", (5, "名称") not in got),
        ("B1 で値の無い (b) を捨てる（陽性）", (3, "名称") not in got),
        ("B2x で元と同じ値の (b) を捨てる（陽性）", (6, "名称") not in got),
        ("B3s で同じ値 3 行の (b) を捨てる（陽性）", all((r, "人数") not in got for r in (1, 3, 5))),
        ("値つき・連打でない (b) は残す（陰性）", got.get((6, "人数")) == ("16", B_CODE)),
        ("検査数字の式（陽性 131016・陰性 131017）", lgcode_ok("131016") and not lgcode_ok("131017")),
    ]
    rm = DEFAULT_FLAGS["Rm"]
    for s, want in [("約15", "15"), ("およそ 20", "20"), ("15程度", "15"), ("30前後", "30"), ("10頃", "10"),
                    ("約15人", "15"), ("12人程度", "12"),
                    ("100以上", None), ("5以下", None), ("3未満", None), ("10超", None), ("10～20", None),
                    ("15人", None), ("15", None), ("概ね15", None), ("約", None)]:
        checks.append((f"Rm「{s}」→ {want}", rm_value(s, rm) == want))
    out2, _ = apply_v3([dict(r) for r in s53], ro, sus, chunks, DEFAULT_FLAGS)
    checks.append(("決定的（同じ入力で同じ出力）", out == out2))
    f2 = json.loads(json.dumps(DEFAULT_FLAGS)); f2["B3c5"]["on"] = True; f2["B3c5"]["min_rows"] = 4
    out3, _ = apply_v3([dict(r) for r in s53], ro, sus, chunks, f2)
    checks.append(("B3c5 を入れると 1 列 4 行の (b) が全部消える（旗の陽性）", not any(r["column"] == "人数" and r["tool_code"] == B_CODE for r in out3)))
    f3 = json.loads(json.dumps(DEFAULT_FLAGS))
    for key in ("B1", "B2x", "S1"):
        f3[key] = False
    for key in ("B3s", "B3c5", "S3", "Rm", "Rn", "Ro"):
        f3[key]["on"] = False
    out4, _ = apply_v3([dict(r) for r in s53], ro, sus, chunks, f3)
    checks.append(("旗を全部切ると s53 の出力のまま（陰性・恒等）", sorted(json.dumps(r, sort_keys=True) for r in out4)
                   == sorted(json.dumps(r, sort_keys=True) for r in s53)))
    bad = [c for c, ok in checks if not ok]
    for c, ok in checks:
        print(("合 " if ok else "否 ") + c)
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        write_jsonl(t / "s.jsonl", s53); write_jsonl(t / "r.jsonl", ro); write_jsonl(t / "r.suspect.jsonl", sus)
        write_jsonl(t / "c.jsonl", [ch]); (t / "f.json").write_text(json.dumps(DEFAULT_FLAGS), encoding="utf-8")
        ns = argparse.Namespace(s53=t / "s.jsonl", rule_out=t / "r.jsonl", chunks=t / "c.jsonl", flags=t / "f.json",
                                out=t / "o.jsonl")
        cmd_apply(ns)
        if read_jsonl(t / "o.jsonl") != out:
            bad.append("file の道の出力が関数の出力と違う")
            print("否 file の道")
        else:
            print("合 file の道（apply）の出力が関数の出力と同じ")
    print("selftest:", "当たり" if not bad else f"外れ {len(bad)}")
    return 0 if not bad else 1

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("apply")
    for k in ("s53", "rule-out", "chunks", "flags", "out"):
        a.add_argument("--" + k, type=Path, required=True)
    sub.add_parser("selftest")
    sub.add_parser("default-flags")
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "default-flags":
        print(json.dumps(DEFAULT_FLAGS, ensure_ascii=False, indent=1))
        return 0
    return cmd_apply(a)

if __name__ == "__main__":
    sys.exit(main())
