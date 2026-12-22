"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import unicodedata
from collections import Counter
from pathlib import Path

SHAPE_VERSION = "shape-arm/1"
SIGNATURES = ("seq", "set")
EMPTY = "∅"

def char_class(ch: str) -> str:
    ""
    o = ord(ch)
    if "0" <= ch <= "9":
        return "9"
    if 0xFF10 <= o <= 0xFF19:
        return "９"
    if ("a" <= ch <= "z") or ("A" <= ch <= "Z"):
        return "a"
    if (0xFF21 <= o <= 0xFF3A) or (0xFF41 <= o <= 0xFF5A):
        return "ａ"
    if 0x3041 <= o <= 0x309F:
        return "あ"
    if ((0x30A1 <= o <= 0x30FF) and ch != "・") or (0x31F0 <= o <= 0x31FF):
        return "ア"
    if 0xFF66 <= o <= 0xFF9F:
        return "ｱ"
    if ch in "々〆ヶ" or (0x4E00 <= o <= 0x9FFF) or (0x3400 <= o <= 0x4DBF) or (0xF900 <= o <= 0xFAFF) \
            or (0x20000 <= o <= 0x3FFFF):
        return "漢"
    if ch == " ":
        return "␣"
    if ch == "　":
        return "□"
    if ch in "\r\n\t\v\f" or unicodedata.category(ch) in ("Zl", "Zp"):
        return "↵"
    return ch

def shape(value: str, signature: str = "seq") -> str:
    ""
    if signature not in SIGNATURES:
        raise ValueError(f"signature は {SIGNATURES} のどれか: {signature}")
    if value == "":
        return EMPTY
    out: list[str] = []
    for ch in value:
        k = char_class(ch)
        if not out or out[-1] != k:
            out.append(k)
    if signature == "set":
        return "{" + "".join(sorted(set(out))) + "}"
    return "".join(out)

def majority(shapes: list[str], min_share: float = 0.5) -> str | None:
    ""
    if not shapes:
        return None
    cnt = Counter(shapes).most_common()
    top, n = cnt[0]
    if len(cnt) > 1 and cnt[1][1] == n:
        return None
    return top if n / len(shapes) > min_share else None

def flag_chunk(chunk: dict, signature: str = "seq", min_share: float = 0.5) -> list[dict]:
    ""
    if not 0.0 <= min_share < 1.0:
        raise ValueError(f"min_share は 0 以上 1 未満: {min_share}")
    cols, rows, row_nos = chunk["columns"], chunk["rows"], chunk["row_nos"]
    out: list[dict] = []
    per_col: dict[int, tuple[list[str], str | None]] = {}
    for j in range(len(cols)):
        sh = [shape(r[j], signature) for r in rows]
        per_col[j] = (sh, majority(sh, min_share))
    for i, rn in enumerate(row_nos):
        for j, col in enumerate(cols):
            sh, maj = per_col[j]
            if maj is not None and sh[i] != maj:
                out.append({"row": rn, "column": col, "value": rows[i][j]})
    return out

def run_record(chunk: dict, signature: str = "seq", min_share: float = 0.5) -> dict:
    ""
    return {
        "key": f"Z|{signature}|{chunk['chunk_id']}",
        "syn": {"chunk_id": chunk["chunk_id"], "set": chunk["set"], "model": "-", "arm": "Z", "prompt": "-",
                "think": "-", "lora": "-"},
        "outcome": "ok", "finish_reason": "stop",
        "findings": flag_chunk(chunk, signature, min_share),
        "shape": {"version": SHAPE_VERSION, "signature": signature, "min_share": min_share},
    }

def _md5_file(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="形の外れだけの対照 Z（LLM・決まり・道具を使わない）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="塊の jsonl → Z の回した記録の jsonl")
    r.add_argument("--chunks", required=True, type=Path)
    r.add_argument("--out", required=True, type=Path)
    r.add_argument("--signature", choices=SIGNATURES, default="seq")
    r.add_argument("--min-share", type=float, default=0.5)
    a = ap.parse_args(argv)
    chunks = [json.loads(x) for x in a.chunks.read_text(encoding="utf-8").splitlines() if x.strip()]
    if not chunks:
        print(f"塊が 0 件: {a.chunks}", file=sys.stderr)
        return 2
    recs = [run_record(c, a.signature, a.min_share) for c in chunks]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n" for x in recs)
    a.out.write_text(text, encoding="utf-8")
    meta = {"version": SHAPE_VERSION, "signature": a.signature, "min_share": a.min_share,
            "chunks_md5": _md5_file(a.chunks), "script_md5": _md5_file(Path(__file__)),
            "out_md5": hashlib.md5(text.encode("utf-8")).hexdigest(), "n_chunks": len(recs),
            "n_findings": sum(len(x["findings"]) for x in recs)}
    print(json.dumps(meta, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
