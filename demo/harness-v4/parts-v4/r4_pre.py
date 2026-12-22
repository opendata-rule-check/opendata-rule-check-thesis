"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
VERSION = "v4b602-r4pre/1"
V3_POST = (Path(__file__).resolve().parents[1] / "research/investigations"
           / "2026-10-21-synthetic-eval-design/loop/v3/v3_post.py")
V3_POST_MD5_HEAD = "8568f446ebc68831"
RX2_CODE = "R2-SUSPECT-ADDR-HYPHEN"

class Stop(Exception):
    def __init__(self, rc: int, msg: str):
        super().__init__(msg)
        self.rc = rc

def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()

def load_v3(path: Path = V3_POST):
    if not path.exists():
        raise Stop(6, f"v3_post が無い: {path.name}")
    if md5(path)[:16] != V3_POST_MD5_HEAD:
        raise Stop(6, "v3_post の md5 が凍結の版と違う")
    spec = importlib.util.spec_from_file_location("v3post_frozen", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def rx2_value(v: str, dashes: str) -> str | None:
    ""
    if v is None:
        return None
    cls = "[" + re.escape(dashes) + "]"
    if re.search(r"[0-9]-[0-9]", v) and re.search(r"[0-9]" + cls + r"[0-9]", v):
        return re.sub(r"(?<=[0-9])" + cls + r"(?=[0-9])", "-", v)
    return None

def r4(rows: list[dict], sus: list[dict], chunks: dict, fl: dict, v3) -> tuple[list[dict], list[dict], Counter]:
    n: Counter = Counter()
    rows = [dict(r) for r in rows]
    schema = next((r.get("schema") for r in rows if r.get("schema")), "syn-rule-out/1")
    for r in rows:
        if r["value"] is not None or r["chunk_id"] not in chunks:
            continue
        c, v, name = chunks[r["chunk_id"]], None, None
        if fl["Rm"]["on"] and r["tool_code"] in fl["Rm"]["codes"]:
            v, name = v3.rm_value(v3.cell(c, r["row"], r["column"]), fl["Rm"]), "Rm"
        elif fl["Rn"]["on"] and r["tool_code"] in fl["Rn"]["codes"]:
            v, name = v3.rn_value(c, r["row"], r["column"], fl["Rn"]), "Rn"
        if name:
            n[name if v is not None else name + "_none"] += 1
        if v is not None:
            r["value"], r["undecided"] = v, False
    have = {(r["chunk_id"], r["row"], r["column"]) for r in rows}
    keep = []
    for s in sus:
        k = (s["chunk_id"], s["row"], s["column"])
        c, v, name = chunks.get(s["chunk_id"]), None, None
        if c is not None and k not in have:
            if fl["Ro"]["on"] and s["code"] in fl["Ro"]["codes"]:
                v, name = v3.ro_value(c, s["row"], s["column"], fl["Ro"]), "Ro"
            elif fl["Rx2"]["on"] and s["code"] in fl["Rx2"]["codes"]:
                v, name = rx2_value(v3.cell(c, s["row"], s["column"]), fl["Rx2"]["dashes"]), "Rx2"
            if name:
                n[name if v is not None else name + "_none"] += 1
        elif k in have:
            n["suspect_on_pointed_cell"] += 1
        if v is not None:
            rows.append({"chunk_id": k[0], "row": k[1], "column": k[2], "tool_code": s["code"], "value": v,
                         "undecided": False, "schema": schema})
            have.add(k)
        else:
            keep.append(s)
    rows.sort(key=lambda r: (r["chunk_id"], r["row"], r["column"]))
    n["out_rows"], n["out_suspects"] = len(rows), len(keep)
    return rows, keep, n

def check_flags(fl: dict) -> None:
    for k in ("Rm", "Rn", "Ro", "Rx2"):
        if k not in fl or "on" not in fl[k] or "codes" not in fl[k]:
            raise Stop(2, f"旗の file に {k} の on・codes が無い")
    if fl["Rx2"]["on"] and not fl["Rx2"].get("dashes"):
        raise Stop(2, "Rx2 の dashes が空")
    if "-" in fl["Rx2"].get("dashes", ""):
        raise Stop(2, "Rx2 の dashes に半角の「-」を入れない")

def cmd_run(a) -> int:
    v3 = load_v3()
    fl = json.loads(a.flags.read_text(encoding="utf-8"))
    check_flags(fl)
    chunks = {c["chunk_id"]: c for c in v3.read_jsonl(a.chunks)}
    sp = a.rule_out.with_name(a.rule_out.stem + ".suspect.jsonl")
    sus = v3.read_jsonl(sp) if sp.exists() else []
    rows, keep, n = r4(v3.read_jsonl(a.rule_out), sus, chunks, fl, v3)
    if a.out.resolve() == a.rule_out.resolve():
        raise Stop(2, "--out が入力と同じ")
    osp = a.out.with_name(a.out.stem + ".suspect.jsonl")
    v3.write_jsonl(a.out, rows)
    v3.write_jsonl(osp, keep)
    head = {"schema": "v4b602-r4pre-head/1", "version": VERSION, "script_md5": md5(Path(__file__)),
            "v3_post_md5": md5(V3_POST), "flags_md5": md5(a.flags), "rule_out_md5": md5(a.rule_out),
            "suspect_md5": md5(sp) if sp.exists() else None, "chunks_md5": md5(a.chunks),
            "out_md5": md5(a.out), "out_suspect_md5": md5(osp), "counts": dict(sorted(n.items()))}
    a.out.with_name(a.out.stem + ".head.json").write_text(json.dumps(head, ensure_ascii=False, indent=1) + "\n",
                                                         encoding="utf-8")
    print("済（R v4 の前の段）・数の種類の名:", sorted(n))
    return 0

def selftest() -> int:
    ""
    v3 = load_v3()
    fl = json.loads((Path(__file__).resolve().parent / "flags-v4-pre.json").read_text(encoding="utf-8"))
    check_flags(fl)
    ok = True
    def t(name, cond):
        nonlocal ok
        print(("ok  " if cond else "NG  ") + name)
        ok = ok and bool(cond)
    D = fl["Rx2"]["dashes"]
    t("Rx2 陽性: 混ざる", rx2_value("1丁目2-3" + D[0] + "4", D) == "1丁目2-3-4")
    t("Rx2 陰性: 全角だけ（混ざらない）", rx2_value("2" + D[0] + "3", D) is None)
    t("Rx2 陰性: 半角だけ", rx2_value("2-3-4", D) is None)
    t("Rx2 陰性: 長音の「ー」は数字の間でもダッシュに数えない", rx2_value("2-3ー4", D) is None)
    t("Rx2 陰性: 空", rx2_value("", D) is None)
    ch = {"chunk_id": "c1", "columns": ["人数", "住所", "緯度"], "row_nos": [1, 2, 3, 4, 5],
          "rows": [["約120人", "本町2-3" + D[0] + "4", "35.10"], ["100以上", "本町1-1", "35.11"],
                   ["80", "本町1-2", "35.12"], ["90", "本町1-3", "45.13"], ["70", "本町1-4", "35.14"]]}
    rows = [{"chunk_id": "c1", "row": 1, "column": "人数", "tool_code": "F-NUMBER-TEXT", "value": None, "undecided": True,
             "schema": "syn-rule-out/1"},
            {"chunk_id": "c1", "row": 2, "column": "人数", "tool_code": "F-NUMBER-TEXT", "value": None, "undecided": True,
             "schema": "syn-rule-out/1"}]
    sus = [{"chunk_id": "c1", "row": 1, "column": "住所", "code": RX2_CODE, "reason": "x"},
           {"chunk_id": "c1", "row": 4, "column": "緯度", "code": "R2-SUSPECT-LATLON", "reason": "x"},
           {"chunk_id": "c1", "row": 2, "column": "住所", "code": RX2_CODE, "reason": "x"}]
    out, keep, n = r4(rows, sus, {"c1": ch}, fl, v3)
    got = {(r["row"], r["column"]): r["value"] for r in out}
    t("Rm 陽性: 約120人 → 120", got.get((1, "人数")) == "120")
    t("Rm 陰性: 100以上 は決めない", got.get((2, "人数")) is None)
    t("Rx2 の行が rule_out へ移る", got.get((1, "住所")) == "本町2-3-4")
    t("Rx2 陰性の疑いは疑いに残る", any(s["row"] == 2 and s["column"] == "住所" for s in keep))
    vv = v3.ro_value(ch, 4, "緯度", fl["Ro"])
    t("Ro は v3_post.ro_value と同じ値（決まらなければ疑いに残る）",
      got.get((4, "緯度")) == vv if vv is not None else any(s["row"] == 4 for s in keep))
    t("入力の rows を替えない", rows[0]["value"] is None)
    out2, keep2, _ = r4(rows, sus, {"c1": ch}, fl, v3)
    t("決定性: 2 回で同じ", json.dumps(out, sort_keys=True) == json.dumps(out2, sort_keys=True) and keep == keep2)
    v3fl = dict(v3.DEFAULT_FLAGS)
    v3fl.update({k: fl[k] for k in ("Rm", "Rn", "Ro")})
    v3out, _ = v3.apply_v3([], rows, [s for s in sus if s["code"] != RX2_CODE], {"c1": ch}, v3fl)
    v3vals = {(r["row"], r["column"]): r["value"] for r in v3out if r["value"] is not None}
    mine = {k: v for k, v in got.items() if v is not None and k != (1, "住所")}
    t("Rm・Rn・Ro の値が v3_post.apply_v3 と同じ", v3vals == mine)
    with tempfile.TemporaryDirectory() as td:
        bad = Path(td) / "v3_post.py"
        bad.write_text("# 違う版\n", encoding="utf-8")
        try:
            load_v3(bad)
            t("陰性の対照: v3_post の md5 の外れで止まる", False)
        except Stop as e:
            t("陰性の対照: v3_post の md5 の外れで止まる", e.rc == 6)
    try:
        check_flags({"Rm": {"on": 1, "codes": []}, "Rn": {"on": 1, "codes": []}, "Ro": {"on": 1, "codes": []},
                     "Rx2": {"on": True, "codes": [RX2_CODE], "dashes": "-"}})
        t("陰性の対照: dashes に半角の「-」で止まる", False)
    except Stop as e:
        t("陰性の対照: dashes に半角の「-」で止まる", e.rc == 2)
    print("selftest", "ok" if ok else "NG")
    return 0 if ok else 1

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    for k in ("rule-out", "chunks", "flags", "out"):
        r.add_argument("--" + k, type=Path, required=True)
    sub.add_parser("selftest")
    a = ap.parse_args()
    try:
        return cmd_run(a) if a.cmd == "run" else selftest()
    except Stop as e:
        print(f"止め（rc {e.rc}）: {e}", file=sys.stderr)
        return e.rc

if __name__ == "__main__":
    sys.exit(main())
