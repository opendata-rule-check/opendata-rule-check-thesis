"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOD = HERE.parents[2]
GT_SCRIPTS = MOD / "investigations" / "2026-10-21-ground-truth" / "scripts"
sys.path[:0] = [str(HERE), str(GT_SCRIPTS)]
import gt_bases as gt

RULE_PLUS_VERSION = "2"
ASOF = "2026-10-21"

def tool_code(flag: dict) -> str:
    return f"S2-{flag['check']}-{flag['reason']}"

def chunk_table(chunk: dict) -> tuple[list[str], list[list[str]]]:
    ""
    header = ["orig_row"] + list(chunk["columns"])
    rows = [[str(no)] + ["" if v is None else str(v) for v in vals]
            for no, vals in zip(chunk["row_nos"], chunk["rows"], strict=True)]
    return header, rows

def chunk_flags(chunk: dict, ref: dict, lg_info=None, abr_loader=None, asof: str = ASOF) -> tuple[list[dict], int]:
    ""
    header, rows = chunk_table(chunk)
    info = lg_info(chunk["lg_code"]) if lg_info else {}
    abr = None
    if abr_loader and gt._col(header, *gt.ADDR_COLS) is not None:
        abr = abr_loader(chunk["lg_code"], info.get("name", ""))
    ctx = {"family": chunk["family"], "lg_code": chunk["lg_code"], "lg_name": info.get("name", ""),
           "pref_name": info.get("pref_name", ""), "lg_kind": info.get("kind", ""),
           "pref_names": ref.get("pref_names", []), "gsi": ref.get("gsi"), "mext": ref.get("mext"), "abr": abr,
           "asof": asof}
    cols = set(chunk["columns"])
    out, off = [], 0
    for f in gt.run_checks(header, rows, ctx):
        if f["column"] not in cols:
            off += 1
            continue
        out.append({"chunk_id": chunk["chunk_id"], "row": int(f["orig_row"]), "column": f["column"],
                    "tool_code": tool_code(f), "value": None, "undecided": True, "check": int(f["check"]),
                    "reason": f["reason"]})
    return out, off

def _md5(p: Path) -> str | None:
    return hashlib.md5(p.read_bytes()).hexdigest() if p.exists() else None

def _sha256(p: Path) -> str | None:
    if not p.exists():
        return None
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def abr_zip_path(lg_code: str, abr_dir: Path | None = None) -> Path:
    ""
    return (abr_dir or gt.ABR_DIR) / f"mt_rsdtdsp_rsdt_pref{lg_code[:2]}.csv.zip"

def load_refs() -> tuple[dict, object, object, dict]:
    ""
    from conformance.schema_index import SchemaIndex
    index = SchemaIndex()
    ref = {"gsi": gt.load_gsi(gt.GSI_CSV) if gt.GSI_CSV.exists() else None,
           "mext": gt.load_mext(gt.MEXT_XLSX) if gt.MEXT_XLSX.exists() else None,
           "pref_names": sorted(set(index.pref_names.values()))}
    cache: dict = {}

    def abr_loader(lg: str, name: str):
        if lg not in cache:
            z = abr_zip_path(lg)
            if z.exists():
                abr_loader.read.add(z)
            cache[lg] = gt.load_abr(lg, name)
        return cache[lg]
    abr_loader.read = set()
    have = {"gsi": ref["gsi"] is not None, "mext": ref["mext"] is not None, "abr_dir": gt.ABR_DIR.exists()}
    return ref, index.lg_info, abr_loader, have

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="R+＝R＋段2 の検査 10 種の旗（推定だけ）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--chunks", required=True, type=Path)
    r.add_argument("--out", required=True, type=Path)
    r.add_argument("--asof", default=ASOF)
    a = ap.parse_args(argv)
    chunks = [json.loads(x) for x in a.chunks.read_text(encoding="utf-8").splitlines() if x.strip()]
    if not chunks:
        print("塊が 0", file=sys.stderr)
        return 2
    ref, lg_info, abr_loader, have = load_refs()
    out, off = [], 0
    for c in chunks:
        fs, n_off = chunk_flags(c, ref, lg_info, abr_loader, a.asof)
        out += fs
        off += n_off
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in out), encoding="utf-8")
    meta = {"version": RULE_PLUS_VERSION, "asof": a.asof, "chunks": len(chunks), "flags": len(out),
            "dropped_off_chunk_column": off,
            "by_check": dict(sorted(Counter(x["check"] for x in out).items())),
            "refs_loaded": have,
            "md5": {"rule_plus.py": _md5(Path(__file__)), "gt_bases.py": _md5(GT_SCRIPTS / "gt_bases.py"),
                    "chunks": _md5(a.chunks), "gsi": _md5(gt.GSI_CSV), "mext": _md5(gt.MEXT_XLSX)},
            "sha256": {"gsi": _sha256(gt.GSI_CSV) if have.get("gsi") else None,
                       "mext": _sha256(gt.MEXT_XLSX) if have.get("mext") else None,
                       "abr": {z.name: _sha256(z) for z in sorted(getattr(abr_loader, "read", ()))}}}
    Path(str(a.out) + ".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"flags": len(out), "chunks": len(chunks), "refs_loaded": have}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
