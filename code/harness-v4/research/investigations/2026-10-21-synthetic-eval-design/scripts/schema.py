"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

SCHEMA_CHUNK = "syn-chunk/2"
SCHEMA_CHUNK_V1 = "syn-chunk/1"
SCHEMA_CHUNK_READ = (SCHEMA_CHUNK_V1, SCHEMA_CHUNK)
SCHEMA_ANSWER = "syn-answer/1"
SCHEMA_RULE_OUT = "syn-rule-out/1"
SCHEMA_SCORE_ROW = "syn-score-row/1"

SETS = ("D", "S", "Tp", "L")
EVAL_SETS = ("D", "S", "Tp")
LAYERS = (1, 2, 3)
LEVELS = ("L1", "L2", "L3", "L4", "decoy")
CATEGORIES = ("A", "B", "C1", "C2", "-")
FORMS = ("value", "set", "abstain", "decoy")
ORIGINS = ("viol0", "reqmiss", "fixed")
ORIGIN_ORDER = {"viol0": 0, "reqmiss": 1, "fixed": 2}
EXCLUDE_REASONS = ("fixed", "stage2-flag", "pre-existing")
PARTITIONS = ("unseen", "seen")
VERDICTS = ("hit", "false_alarm", "miss", "decoy_hit", "pre_existing", "excluded")

SPLIT_SIDE = {"評価（既存の評価の資産）": "eval", "評価": "eval", "評価（番号で）": "eval",
              "学習（LoRA の 25 団体）": "learn", "学習": "learn", "学習の検証": "valid"}

HEX64 = re.compile(r"^[0-9a-f]{64}$")
HEX32 = re.compile(r"^[0-9a-f]{32}$")
LG6 = re.compile(r"^[0-9]{6}$")
CHUNK_ID = re.compile(r"^(D|S|Tp|L)-[0-9a-f]{12}-[0-9]{2}$")
ERROR_ID = re.compile(r"^(D|S|Tp|L)-[0-9a-f]{12}-[0-9]{2}-e[0-9]{2}$")

class SchemaError(ValueError):
    ""

def base_id(lg_code: str, sha256: str) -> str:
    return f"{lg_code}_{sha256[:12]}"

def chunk_id(set_name: str, sha256: str, no: int) -> str:
    return f"{set_name}-{sha256[:12]}-{no:02d}"

def error_id(cid: str, no: int) -> str:
    return f"{cid}-e{no:02d}"

def derive_seed(*parts: object) -> int:
    ""
    h = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()
    return int(h[:16], 16) & ((1 << 63) - 1)

def md5_file(p: Path | str) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def md5_text(s: str) -> str:
    return hashlib.md5(s.encode("utf-8")).hexdigest()

@dataclass
class Cell:
    ""
    row: int
    column: str
    reason: str
    detail: str = ""

@dataclass
class Chunk:
    set: str
    chunk_id: str
    base_id: str
    base_sha256: str
    lg_code: str
    family: str
    book: str
    origin: str
    row_start: int
    row_nos: list[int]
    columns: list[str]
    rows: list[list[str]]
    n_errors: int
    n_decoys: int
    seed: int
    generator_md5: str
    catalog_md5: str
    excluded_cells: list[Cell] = field(default_factory=list)
    missing_items: list[str] = field(default_factory=list)
    dropped_columns: list[str] = field(default_factory=list)
    block: int | None = None
    selection: str = "primary"
    partition: str | None = None
    schema: str = SCHEMA_CHUNK

    def to_dict(self) -> dict:
        d = asdict(self)
        d["excluded_cells"] = [asdict(c) for c in self.excluded_cells]
        if self.schema == SCHEMA_CHUNK_V1:
            d.pop("partition")
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Chunk:
        validate_chunk(d)
        kw = {f.name: d[f.name] for f in fields(cls) if f.name in d}
        kw["excluded_cells"] = [Cell(**c) for c in d.get("excluded_cells", [])]
        return cls(**kw)

    def cell(self, row: int, column: str) -> str:
        return self.rows[self.row_nos.index(row)][self.columns.index(column)]

@dataclass
class Answer:
    set: str
    chunk_id: str
    error_id: str
    row: int
    column: str
    original: str
    injected: str
    type_id: str
    in_catalog: bool
    kind: str
    layer: int
    level: str
    category: str
    form: str
    allowed: list[str]
    rule_ids: list[str]
    is_error: bool
    unseen: bool
    tool_flag: bool | None
    tool_codes: list[str]
    maker: str
    seed: int
    depends_on: list[list] = field(default_factory=list)
    schema: str = SCHEMA_ANSWER

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Answer:
        validate_answer(d)
        return cls(**{f.name: d[f.name] for f in fields(cls) if f.name in d})

@dataclass
class RuleOut:
    ""
    chunk_id: str
    row: int
    column: str
    tool_code: str
    value: str | None
    undecided: bool
    schema: str = SCHEMA_RULE_OUT

@dataclass
class ScoreRow:
    ""
    run_key: str
    model: str
    arm: str
    prompt: str
    think: str
    set: str
    chunk_id: str
    error_id: str
    row: int
    column: str
    verdict: str
    fix_ok: bool | None
    abstain_ok: bool | None
    made_value: bool | None
    schema: str = SCHEMA_SCORE_ROW

CHUNK_REQ = {"schema": str, "set": str, "chunk_id": str, "base_id": str, "base_sha256": str, "lg_code": str,
             "family": str, "book": str, "origin": str, "row_start": int, "row_nos": list, "columns": list,
             "rows": list, "n_errors": int, "n_decoys": int, "seed": int, "generator_md5": str, "catalog_md5": str,
             "excluded_cells": list, "missing_items": list, "dropped_columns": list, "selection": str}
ANSWER_REQ = {"schema": str, "set": str, "chunk_id": str, "error_id": str, "row": int, "column": str,
              "original": str, "injected": str, "type_id": str, "in_catalog": bool, "kind": str, "layer": int,
              "level": str, "category": str, "form": str, "allowed": list, "rule_ids": list, "is_error": bool,
              "unseen": bool, "tool_codes": list, "maker": str, "seed": int, "depends_on": list}

def _req(d: dict, spec: dict, what: str) -> None:
    for k, t in spec.items():
        if k not in d:
            raise SchemaError(f"{what}: 欄 {k} が無い")
        v = d[k]
        if t is int and (isinstance(v, bool) or not isinstance(v, int)):
            raise SchemaError(f"{what}: {k} が整数でない（{type(v).__name__}）")
        if t is not int and not isinstance(v, t):
            raise SchemaError(f"{what}: {k} の型が {t.__name__} でない（{type(v).__name__}）")

def validate_chunk(d: dict) -> None:
    _req(d, CHUNK_REQ, "塊")
    w = d["chunk_id"]
    if d["schema"] not in SCHEMA_CHUNK_READ:
        raise SchemaError(f"塊 {w}: schema が {d['schema']}")
    if d["set"] not in SETS:
        raise SchemaError(f"塊 {w}: 組 {d['set']} が選択肢の外")
    if not CHUNK_ID.match(w) or not w.startswith(f"{d['set']}-{d['base_sha256'][:12]}-"):
        raise SchemaError(f"塊の id の形が違う: {w}")
    if not HEX64.match(d["base_sha256"]) or not LG6.match(d["lg_code"]):
        raise SchemaError(f"塊 {w}: sha256 か団体コードの形が違う")
    if d["base_id"] != base_id(d["lg_code"], d["base_sha256"]):
        raise SchemaError(f"塊 {w}: 土台の id が団体コードと sha256 から作った物と違う")
    if d["origin"] not in ORIGINS:
        raise SchemaError(f"塊 {w}: 由来 {d['origin']} が選択肢の外")
    n = len(d["row_nos"])
    if n == 0 or len(d["rows"]) != n or any(len(r) != len(d["columns"]) for r in d["rows"]):
        raise SchemaError(f"塊 {w}: 行の数・列の数がそろわない")
    if len(set(d["row_nos"])) != n or len(set(d["columns"])) != len(d["columns"]):
        raise SchemaError(f"塊 {w}: 行の番号か列の名前が重なる")
    if any(not isinstance(v, str) for r in d["rows"] for v in r):
        raise SchemaError(f"塊 {w}: 値が文字列でない")
    if d["n_errors"] < 0 or d["n_decoys"] < 0:
        raise SchemaError(f"塊 {w}: 入れた数が負")
    if not HEX32.match(d["generator_md5"]) or not HEX32.match(d["catalog_md5"]):
        raise SchemaError(f"塊 {w}: md5 の形が違う")
    blk = d.get("block")
    if blk is not None and (d["set"] != "Tp" or not isinstance(blk, int) or isinstance(blk, bool)):
        raise SchemaError(f"塊 {w}: 区画は Tp の塊だけ（整数）")
    if d["schema"] == SCHEMA_CHUNK:
        if "partition" not in d:
            raise SchemaError(f"塊 {w}: 欄 partition が無い（{SCHEMA_CHUNK}）")
        want_part = d["set"] in EVAL_SETS
        if want_part and d["partition"] not in PARTITIONS:
            raise SchemaError(f"塊 {w}: 区分 {d['partition']} が選択肢の外（{PARTITIONS}）")
        if not want_part and d["partition"] is not None:
            raise SchemaError(f"塊 {w}: 学習の組の塊に区分がある")
    elif d.get("partition") is not None:
        raise SchemaError(f"塊 {w}: {d['schema']} の塊に区分がある（区分は {SCHEMA_CHUNK} から）")
    for c in d["excluded_cells"]:
        if set(c) - {"row", "column", "reason", "detail"} or c.get("reason") not in EXCLUDE_REASONS:
            raise SchemaError(f"塊 {w}: 採点から外すセルの形が違う: {c}")
        if c["row"] not in d["row_nos"] or c["column"] not in d["columns"]:
            raise SchemaError(f"塊 {w}: 採点から外すセルが塊の外: {c}")

def validate_answer(d: dict, chunk: dict | None = None) -> None:
    _req(d, ANSWER_REQ, "答えの記録")
    w = d["error_id"]
    if d["schema"] != SCHEMA_ANSWER:
        raise SchemaError(f"答え {w}: schema が {d['schema']}")
    if not ERROR_ID.match(w) or not w.startswith(d["chunk_id"] + "-e"):
        raise SchemaError(f"間違いの id の形が違う: {w}")
    if d["set"] not in SETS or not d["chunk_id"].startswith(d["set"] + "-"):
        raise SchemaError(f"答え {w}: 組が違う")
    if d["layer"] not in LAYERS or d["level"] not in LEVELS or d["category"] not in CATEGORIES \
            or d["form"] not in FORMS:
        raise SchemaError(f"答え {w}: 層・段・区分・正解の形のどれかが選択肢の外")
    decoy = d["form"] == "decoy"
    if decoy != (d["level"] == "decoy") or decoy == d["is_error"] or decoy != (d["category"] == "-"):
        raise SchemaError(f"答え {w}: おとりの印（form・level・is_error・category）がそろわない")
    if d["form"] == "abstain" and d["allowed"]:
        raise SchemaError(f"答え {w}: 控えるのが正解なのに許す値がある")
    if d["form"] in ("value", "set") and (not d["allowed"] or d["original"] not in d["allowed"]):
        raise SchemaError(f"答え {w}: 許す値に元の値が無い")
    if d["form"] == "value" and len(d["allowed"]) != 1:
        raise SchemaError(f"答え {w}: 1 つの値なのに許す値が {len(d['allowed'])}")
    if decoy and d["allowed"] != [d["original"]]:
        raise SchemaError(f"答え {w}: おとりの許す値は元の値だけ")
    if d["is_error"] and d["original"] == d["injected"]:
        raise SchemaError(f"答え {w}: 間違いなのに元の値と同じ")
    if d["level"] == "L4" and d["form"] != "abstain":
        raise SchemaError(f"答え {w}: L4 は控えるのが正解")
    tf = d.get("tool_flag")
    if tf is not None and not isinstance(tf, bool):
        raise SchemaError(f"答え {w}: tool_flag は真偽か None")
    if not d["in_catalog"] and not d["type_id"].startswith("SYN-"):
        raise SchemaError(f"答え {w}: 目録に無い作り方は type_id を SYN- で始める")
    for dep in d["depends_on"]:
        if not (isinstance(dep, list) and len(dep) == 2 and isinstance(dep[0], int) and isinstance(dep[1], str)):
            raise SchemaError(f"答え {w}: depends_on の形が違う: {dep}")
    if chunk is not None:
        if d["chunk_id"] != chunk["chunk_id"]:
            raise SchemaError(f"答え {w}: 塊が違う")
        if d["row"] not in chunk["row_nos"] or d["column"] not in chunk["columns"]:
            raise SchemaError(f"答え {w}: セルが塊の外")
        got = chunk["rows"][chunk["row_nos"].index(d["row"])][chunk["columns"].index(d["column"])]
        if got != d["injected"]:
            raise SchemaError(f"答え {w}: 入れた値が塊のセルと違う")

def validate_set(chunks: list[dict], answers: list[dict]) -> dict:
    ""
    by = {}
    for c in chunks:
        validate_chunk(c)
        if c["chunk_id"] in by:
            raise SchemaError(f"塊の id が重なる: {c['chunk_id']}")
        by[c["chunk_id"]] = c
    seen: set = set()
    per: dict[str, list[dict]] = {k: [] for k in by}
    for a in answers:
        if a["chunk_id"] not in by:
            raise SchemaError(f"答え {a.get('error_id')}: 塊が無い")
        validate_answer(a, by[a["chunk_id"]])
        key = (a["chunk_id"], a["row"], a["column"])
        if key in seen:
            raise SchemaError(f"1 セルに 2 つ入っている: {key}")
        if a["error_id"] in seen:
            raise SchemaError(f"間違いの id が重なる: {a['error_id']}")
        seen |= {key, a["error_id"]}
        per[a["chunk_id"]].append(a)
    for cid, xs in per.items():
        c = by[cid]
        if sum(a["is_error"] for a in xs) != c["n_errors"] or sum(not a["is_error"] for a in xs) != c["n_decoys"]:
            raise SchemaError(f"塊 {cid}: 入れた数が答えの記録と違う")
        ex = {(e["row"], e["column"]) for e in c["excluded_cells"]}
        cells = {(a["row"], a["column"]) for a in xs}
        if cells & ex:
            raise SchemaError(f"塊 {cid}: 採点から外すセルに入れた: {sorted(cells & ex)}")
        deps = {tuple(dep) for a in xs for dep in a["depends_on"]}
        if cells & deps:
            raise SchemaError(f"塊 {cid}: 正解を決めるのに使うセルに入れた: {sorted(cells & deps)}")
    return {"chunks": len(chunks), "errors": sum(a["is_error"] for a in answers),
            "decoys": sum(not a["is_error"] for a in answers)}

def restore(chunk: dict, answers: list[dict]) -> list[list[str]]:
    ""
    rows = [list(r) for r in chunk["rows"]]
    for a in answers:
        if a["chunk_id"] != chunk["chunk_id"]:
            continue
        i, j = chunk["row_nos"].index(a["row"]), chunk["columns"].index(a["column"])
        if rows[i][j] != a["injected"]:
            raise SchemaError(f"答え {a['error_id']}: 入れた値が塊のセルと違う")
        rows[i][j] = a["original"]
    return rows

def dumps(d: dict) -> str:
    ""
    return json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def write_jsonl(p: Path | str, items: list[dict]) -> str:
    ""
    text = "".join(dumps(x) + "\n" for x in items)
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return md5_text(text)

def read_jsonl(p: Path | str) -> list[dict]:
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]

def read_chunks(p: Path | str) -> list[dict]:
    xs = read_jsonl(p)
    for x in xs:
        validate_chunk(x)
    return xs

def read_answers(p: Path | str) -> list[dict]:
    xs = read_jsonl(p)
    for x in xs:
        validate_answer(x)
    return xs

MANIFEST_REQ = ("sha256", "lg_code", "family", "book", "split", "in_eval_assets", "origin", "n_rows")
MANIFEST_ALIAS = {"split_proposal": "split", "base_origin": "origin", "由来": "origin", "base_path": "base_file",
                  "req_missing_names": "missing_items"}

ORIGIN_ALIAS = {"clean": "viol0", "missing_cols": "reqmiss", "元から違反0": "viol0", "元から違反 0": "viol0",
                "列の欠けだけ": "reqmiss", "直した": "fixed"}

@dataclass
class Base:
    ""
    base_id: str
    sha256: str
    lg_code: str
    family: str
    book: str
    split: str
    side: str
    in_eval_assets: bool
    origin: str
    n_rows: int
    base_file: str
    missing_items: list[str]
    exclude_from_s: bool
    eval_plan: str = ""
    eval_order: int | None = None
    wave: str = ""
    verify_status: str = ""
    extra: dict = field(default_factory=dict)

def read_manifest(root: Path | str) -> list[Base]:
    ""
    root = Path(root)
    p = root / "MANIFEST.csv"
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out, seen = [], set()
    for n, r in enumerate(rows, 2):
        r = {MANIFEST_ALIAS.get(k, k): (v or "").strip() for k, v in r.items() if k is not None}
        miss = [k for k in MANIFEST_REQ if k not in r]
        if miss:
            raise SchemaError(f"MANIFEST.csv の欄が無い: {miss}")
        sha, lg = r["sha256"].lower(), r["lg_code"].zfill(6)
        if not HEX64.match(sha) or not LG6.match(lg):
            raise SchemaError(f"MANIFEST.csv {n} 行: sha256 か団体コードの形が違う")
        side = SPLIT_SIDE.get(r["split"])
        if side is None:
            raise SchemaError(f"MANIFEST.csv {n} 行: 組 {r['split']} が選択肢の外")
        origin = ORIGIN_ALIAS.get(r["origin"], r["origin"])
        if origin not in ORIGINS:
            raise SchemaError(f"MANIFEST.csv {n} 行: 由来 {r['origin']} が選択肢の外")
        bid = r.get("base_id") or base_id(lg, sha)
        if bid in seen:
            raise SchemaError(f"MANIFEST.csv {n} 行: 土台の id が重なる {bid}")
        seen.add(bid)
        bf = r.get("base_file") or ""
        if not bf:
            hits = sorted(root.glob(f"bases/*/*/{bid}.csv"))
            if len(hits) != 1:
                raise SchemaError(f"土台のファイルが 1 つに決まらない: {bid}（{len(hits)}）")
            bf = str(hits[0].relative_to(root))
        known = set(MANIFEST_REQ) | {"base_id", "base_file", "missing_items", "exclude_from_s", "eval_plan",
                                     "eval_order", "wave", "verify_status"}
        out.append(Base(bid, sha, lg, r["family"], r["book"], r["split"], side,
                        r["in_eval_assets"] not in ("", "0", "False", "false"), origin, int(r["n_rows"] or 0), bf,
                        [x for x in r.get("missing_items", "").split(";") if x],
                        r.get("exclude_from_s", "") in ("1", "True", "true"),
                        r.get("eval_plan", ""), int(r["eval_order"]) if r.get("eval_order") else None,
                        r.get("wave", ""), r.get("verify_status", ""),
                        {k: v for k, v in r.items() if k not in known}))
    return out

@dataclass
class BaseTable:
    header: list[str]
    rows: list[list[str]]
    orig_rows: list[int]

def read_base_table(root: Path | str, b: Base) -> BaseTable:
    ""
    p = Path(root) / b.base_file
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    if not rows or rows[0][:1] != ["orig_row"]:
        raise SchemaError(f"土台の 1 列目が orig_row でない: {b.base_id}")
    head = rows[0][1:]
    body = rows[1:]
    if any(len(r) != len(head) + 1 for r in body):
        raise SchemaError(f"土台の行の長さがそろわない: {b.base_id}")
    orig = [int(r[0]) for r in body]
    if len(set(orig)) != len(orig):
        raise SchemaError(f"土台の orig_row が重なる: {b.base_id}")
    return BaseTable(head, [r[1:] for r in body], orig)

@dataclass
class CellMarks:
    ""
    fixed: dict = field(default_factory=dict)
    normalized: set = field(default_factory=set)
    flagged: dict = field(default_factory=dict)
    reviewed_error: set = field(default_factory=set)
    reviewed_ok: set = field(default_factory=set)

def _read_csv_dicts(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with open(p, encoding="utf-8-sig", newline="") as f:
        return [{(k or "").strip(): (v or "") for k, v in r.items()} for r in csv.DictReader(f)]

def read_cell_marks(root: Path | str, b: Base) -> CellMarks:
    ""
    root = Path(root)
    m = CellMarks()
    stem = (root / b.base_file).with_suffix("")
    for r in _read_csv_dicts(stem.with_name(stem.name + ".changes.csv")):
        key = (int(r.get("orig_row") or r.get("row") or 0), r.get("column", ""))
        if (r.get("stage") or r.get("kind") or "fix") == "fix":
            m.fixed[key] = r.get("reason") or r.get("code", "")
        else:
            m.normalized.add(key)
    for fp in sorted((root / "fixed").glob(f"*/{b.base_id}.fixlog.csv")):
        for r in _read_csv_dicts(fp):
            m.fixed[(int(r.get("orig_row") or r.get("row") or 0), r.get("column", ""))] = r.get("code", "")
    for r in _read_csv_dicts(root / "flags" / f"{b.base_id}.flags.csv"):
        m.flagged[(int(r.get("orig_row") or r.get("row") or 0), r.get("column", ""))] = r.get("check", "")
    for r in _read_csv_dicts(root / "review" / f"{b.base_id}.review.csv"):
        key = (int(r.get("orig_row") or r.get("row") or 0), r.get("column", ""))
        v = (r.get("verdict") or "").strip()
        if v == "error":
            m.reviewed_error.add(key)
        elif v == "not_error":
            m.reviewed_ok.add(key)
        else:
            raise SchemaError(f"review の判断が選択肢の外: {b.base_id} {key} {v}")
    return m

def excluded_cells(marks: CellMarks, row_nos: list[int], columns: list[str]) -> list[Cell]:
    ""
    out = []
    rs, cs = set(row_nos), set(columns)
    for (r, c), code in sorted(marks.fixed.items()):
        if r in rs and c in cs:
            out.append(Cell(r, c, "fixed", code))
    for (r, c), chk in sorted(marks.flagged.items()):
        if r in rs and c in cs and (r, c) not in marks.fixed and (r, c) not in marks.reviewed_ok:
            out.append(Cell(r, c, "pre-existing" if (r, c) in marks.reviewed_error else "stage2-flag", str(chk)))
    for (r, c) in sorted(marks.reviewed_error - set(marks.flagged) - set(marks.fixed)):
        if r in rs and c in cs:
            out.append(Cell(r, c, "pre-existing", "review"))
    return out

def no_inject_cells(marks: CellMarks) -> set:
    ""
    return set(marks.fixed) | marks.normalized | set(marks.flagged) | marks.reviewed_error
