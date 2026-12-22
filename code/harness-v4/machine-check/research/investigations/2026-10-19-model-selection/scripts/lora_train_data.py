"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import shutil
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOD = HERE.parents[2]
TOOLS = MOD / "opendata-survey" / "tools"
LL1 = MOD / "investigations" / "2026-10-16-ll1-llm-plan"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(LL1 / "scripts"))
import llm_plan
import g19_sample as g19
from conformance import readers
from conformance.schema_index import norm_exact

hb = llm_plan.hb
SEED = 20261021
N_TRAIN = 20
N_VALID = 5
CLEAN_RATIO = 0.2
MAX_TOKENS = 6000
ROWS_TRY = (hb.CHUNK, 15, 10)
CONFIDENCE = ("high", "medium")
DENY_FAMILIES = {"15_food_business"}

DROP_COLS = re.compile(r"電話|内線|FAX|ＦＡＸ|ファクス|メール|FormURL|連絡先|備考|担当|URL|ＵＲＬ|画像|氏名|代表者|営業者|申請者|開設者|主催者|所有者")
KIND_RULE = {"zenkaku": ("DA-MSODS-COM-01",), "newline": ("DA-MSODS-COM-04",),
             "date": ("DA-MSODS-COM-DATE", "DA-GIF-441-01")}
TEXT = {
    "zenkaku": ("英数字が全角で書かれている", "入力のときに全角で打たれた、または全角に変換された"),
    "newline": ("セルの中に改行がある", "入力のときにセルの中で改行された"),
    "date": ("日付が YYYY-MM-DD の形になっていない", "表計算ソフトの日付の表示の形のまま書き出された"),
}
DECIDED = "確定"
ASCII_ALNUM = re.compile(r"[0-9A-Za-z]")
ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")

PRE_EXISTING = re.compile(r"[０-９Ａ-Ｚａ-ｚｦ-ﾟ①-⓿Ⅰ-ⅿ㈀-㏿]|[\r\n]")
TRAIN_LEAD = [
    "次の表は、自治体が公開しているオープンデータから取り出した一部です（1 行目は列名、先頭の「行」は行の番号です）。",
    "下の「決まり」に反しているセルだけを、1 件ずつ挙げてください。決まりに書かれていないこと（地名と施設名の対応、分類の当否、"
    "書き方の好みなど）は挙げないでください。任意・推奨の項目の空欄と、理由が書かれた条件つきの項目の空欄も挙げないでください。"
    "確かでないものは挙げないでください。",
    "反しているセルが無ければ、findings を空の配列にしてください。",
]

EVAL = {
    "fixtures": MOD / "opendata-survey" / "profiles" / "fixtures.jsonl",
    "neg-selection": LL1 / "judge" / "neg-selection.tsv",
    "g19-gold": LL1 / "judge" / "g19-gold.html",
}

class Stop(SystemExit):
    ""

    def __init__(self, rc: int, msg: str):
        super().__init__(rc)
        self.rc, self.msg = rc, msg

@dataclass
class EvalSet:
    lg: set = field(default_factory=set)
    sha: set = field(default_factory=set)
    sources: dict = field(default_factory=dict)
    unresolved: set = field(default_factory=set)

def _read_list(p: Path) -> list[dict]:
    ""
    if p.suffix == ".jsonl":
        return [json.loads(x) for x in open(p, encoding="utf-8") if x.strip()]
    return list(csv.DictReader(open(p, encoding="utf-8-sig"), delimiter="\t"))

def _g19_sha(p: Path) -> set[str]:
    s = open(p, encoding="utf-8").read()
    i = s.find('"items": [')
    if i < 0:
        raise Stop(4, f"G19 のページに items が無い: {p}")
    items, _ = json.JSONDecoder().raw_decode(s, i + len('"items": '))
    return {it["sha256"] for it in items if it.get("sha256")}

def load_eval(extra: list[Path], sha_to_lg: dict[str, str], builtin: dict[str, Path] | None = None) -> EvalSet:
    ev = EvalSet()
    lists = [(k, p) for k, p in (EVAL if builtin is None else builtin).items()] + [(f"extra:{p.name}", p) for p in extra]
    pending: set[str] = set()
    for name, p in lists:
        if not Path(p).exists():
            raise Stop(4, f"評価の一覧が無い: {name} {p}")
        if name == "g19-gold":
            shas, lgs = _g19_sha(Path(p)), set()
        else:
            rows = _read_list(Path(p))
            shas = {r["sha256"] for r in rows if r.get("sha256")}
            lgs = {str(r["lg_code"]) for r in rows if r.get("lg_code")}
            for r in rows:
                if r.get("sha256") and r.get("lg_code"):
                    sha_to_lg.setdefault(r["sha256"], str(r["lg_code"]))
        ev.sources[name] = {"lg": len(lgs), "sha": len(shas)}
        ev.lg |= lgs
        ev.sha |= shas
        pending |= shas
    for s in pending:
        if s in sha_to_lg:
            ev.lg.add(sha_to_lg[s])
        else:
            ev.unresolved.add(s)
    return ev

def iter_records(paths: list[Path]):
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    yield json.loads(line)

def is_candidate(r: dict) -> str | None:
    ""
    if r.get("status") != "profiled":
        return "profiled でない"
    if r.get("container") != "text":
        return "CSV（text）でない"
    ds = r.get("dataset") or {}
    if ds.get("confidence") not in CONFIDENCE:
        return "種類の確度が低い"
    fam = ds.get("family") or ""
    if fam in DENY_FAMILIES:
        return "個人の名前が入りうる種類"
    if not llm_plan._items(fam):
        return "定義書の項目が無い"
    if any(i.get("level") == "violation" for i in r.get("issues") or []):
        return "旗がある"
    if (r.get("n_rows") or 0) < min(ROWS_TRY):
        return "行が少ない"
    if r.get("header_masked"):
        return "列名が伏せてある"
    if not r.get("lg_code"):
        return "団体が無い"
    return None

def keep_columns(header: list[str]) -> tuple[list[int], list[str]]:
    ""
    out = [h == hb.REN or bool(hb.DROP_PAT.search(h)) or bool(DROP_COLS.search(h)) for h in header]
    return [i for i, x in enumerate(out) if not x], [h for h, x in zip(header, out) if x]

def make_chunk(name: str, header: list[str], rows: list[list[str]], start: int, n: int, keep: list[int],
               order: list[str]) -> hb.Chunk:
    part = rows[start:start + n]
    return hb.Chunk(name, start, [header[i] for i in keep], [[(r[i] if i < len(r) else "") for i in keep] for r in part],
                    list(range(start + 1, start + 1 + len(part))), {}, order)

def has_pre_existing(c: hb.Chunk) -> bool:
    return any(PRE_EXISTING.search(v or "") for r in c.rows for v in r)

def zenkaku(v: str) -> str:
    return "".join(chr(ord(ch) + 0xFEE0) if ASCII_ALNUM.fullmatch(ch) else ch for ch in v)

def _date_alt(v: str, rng: random.Random) -> str:
    y, m, d = ISO_DATE.match(v).groups()
    return rng.choice([f"{y}/{int(m)}/{int(d)}", f"{y}年{int(m)}月{int(d)}日", f"{y}.{m}.{d}"])

def candidates_for(kind: str, c: hb.Chunk, checks: dict[str, list[str]]) -> list[tuple[int, int]]:
    ""
    out = []
    for i, r in enumerate(c.rows):
        for j, v in enumerate(r):
            v = v or ""
            ck = checks.get(c.header[j], [])
            if kind == "zenkaku" and len(ASCII_ALNUM.findall(v)) >= 2 and not {"date", "time"} & set(ck):
                out.append((i, j))
            elif kind == "newline" and len(v) >= 4 and v == v.strip() and not v.isascii():
                out.append((i, j))
            elif kind == "date" and "date" in ck and ISO_DATE.match(v):
                out.append((i, j))
    return out

def corrupt(kind: str, v: str, rng: random.Random) -> str:
    if kind == "zenkaku":
        return zenkaku(v)
    if kind == "newline":
        k = rng.randrange(1, len(v))
        return v[:k] + "\n" + v[k:]
    if kind == "date":
        return _date_alt(v, rng)
    raise ValueError(kind)

def finding_keys(c: hb.Chunk) -> list[str]:
    return list(llm_plan.schema(c, "L3R")["properties"]["findings"]["items"]["properties"])

def build_prompt(c: hb.Chunk, style: str) -> str:
    if style == "l3r":
        return llm_plan.build_prompt(c, "L3R")
    ev = llm_plan.build_prompt(c, "L3R").split("\n")
    i = ev.index("決まり:")
    return "\n".join(TRAIN_LEAD + [""] + ev[i:])

def validate(obj: dict, c: hb.Chunk) -> None:
    ""
    s = llm_plan.schema(c, "L3R")["properties"]["findings"]["items"]
    if set(obj) != {"findings"}:
        raise ValueError("findings 以外の鍵")
    for f in obj["findings"]:
        if list(f) != list(s["properties"]) or set(s["required"]) - set(f):
            raise ValueError(f"鍵の順か必須が違う: {list(f)}")
        for k, spec in s["properties"].items():
            if "enum" in spec and f[k] not in spec["enum"]:
                raise ValueError(f"{k} が選択肢に無い: {f[k]}")
        if f["row"] not in c.row_nos or f["column"] not in c.header:
            raise ValueError("行か列が表に無い")
        if c.rows[c.row_nos.index(f["row"])][c.header.index(f["column"])] != f["value"]:
            raise ValueError("値の写しが表と違う")

def count_tokens(text: str, tok) -> int:
    return len(tok.encode(text).ids) if tok is not None else len(text)

@dataclass
class Sample:
    split: str
    rec: dict
    chunk: hb.Chunk
    findings: list[dict]
    corruptions: list[dict]
    dropped: list[str]
    messages: list[dict]
    tokens: int

def make_sample(split: str, rec: dict, header: list[str], rows: list[list[str]], n_corrupt: int, seed: int,
                style: str, tok, max_tokens: int) -> Sample | str:
    ""
    rng = random.Random(f"{seed}:{rec['sha256']}:{split}")
    keep, dropped = keep_columns(header)
    if len(keep) < 2:
        return "残る列が 2 つ未満"
    name = f"lora:{rec['sha256'][:12]}:{os.path.basename(rec['path'])}"
    llm_plan.NEG_PROF[name] = {"dataset": {"family": rec["dataset"]["family"]}, "columns": rec.get("columns") or []}
    checks = {cc["name"]: list(cc.get("checks") or []) for cc in rec.get("columns") or []}
    order = rng.sample(hb.DECISIONS, len(hb.DECISIONS))
    reason = "塊が作れない"
    for n in ROWS_TRY:
        if len(rows) < n:
            continue
        starts = list(range(0, len(rows) - n + 1, n))
        rng.shuffle(starts)
        for st in starts:
            c = make_chunk(name, header, rows, st, n, keep, order)
            if has_pre_existing(c):
                reason = "前からある COM-01〜04 の形"
                continue
            if sum(1 for r in c.rows for v in r if (v or "").strip()) < n:
                reason = "値の少ない塊"
                continue
            rt = {rid: short for short, rid, _ in llm_plan.rule_table(c, banchi=False)}
            kinds = [k for k in KIND_RULE if any(r in rt for r in KIND_RULE[k]) and candidates_for(k, c, checks)]
            if n_corrupt and not kinds:
                reason = "入れられる壊れが無い"
                continue
            rng.shuffle(kinds)
            used, found, corr = set(), [], []
            for t in range(n_corrupt):
                k = kinds[t % len(kinds)] if t < len(kinds) else rng.choice(kinds)
                cells = [x for x in candidates_for(k, c, checks) if x not in used]
                if not cells:
                    continue
                i, j = rng.choice(cells)
                used.add((i, j))
                old = c.rows[i][j]
                new = corrupt(k, old, rng)
                c.rows[i][j] = new
                rule = next(rt[r] for r in KIND_RULE[k] if r in rt)
                sym, cause = TEXT[k]
                f = {"row": c.row_nos[i], "column": c.header[j], "symptom": sym, "cause": cause, "candidates": [old],
                     "decision": DECIDED, "value": new, "rule": rule}
                found.append({key: f[key] for key in finding_keys(c)})
                corr.append({"row": c.row_nos[i], "column": c.header[j], "kind": k, "rule_id": next(r for r in KIND_RULE[k] if r in rt),
                             "rule": rule})
            if n_corrupt and not found:
                reason = "壊れを入れるセルが無い"
                continue
            order_cols = {h: x for x, h in enumerate(c.header)}
            found.sort(key=lambda f: (f["row"], order_cols[f["column"]]))
            answer = {"findings": found}
            validate(answer, c)
            user = build_prompt(c, style)
            asst = json.dumps(answer, ensure_ascii=False)
            ntok = count_tokens(user, tok) + count_tokens(asst, tok)
            if ntok > max_tokens:
                reason = f"長すぎる（{n} 行で {ntok}）"
                break
            return Sample(split, rec, c, found, corr, dropped,
                          [{"role": "user", "content": user}, {"role": "assistant", "content": asst}], ntok)
    return reason

def _roots(roots: list[Path], stages: list[Path]) -> list[Path]:
    out = list(roots)
    for s in stages:
        out += sorted(p for p in s.iterdir() if p.is_dir())
    return out

def load_table(rec: dict, roots: list[Path]) -> tuple[list[str], list[list[str]]] | str:
    p = g19._locate(rec["path"], roots)
    if p is None:
        return "原本が無い"
    if g19.sha256_of(p) != rec["sha256"]:
        return "sha256 が記録と違う"
    got = g19.read_like_profile(p, rec, readers, norm_exact)
    return got

def plan_counts(n: int, clean_ratio: float, rng: random.Random) -> list[int]:
    ""
    n_clean = round(n * clean_ratio)
    ks = [0] * n_clean + [rng.choice((1, 2, 3)) for _ in range(n - n_clean)]
    rng.shuffle(ks)
    return ks

def select(recs_by_fam: dict[str, list[dict]], roots: list[Path], ev: EvalSet, n_train: int, n_valid: int,
           seed: int, clean_ratio: float, style: str, tok, max_tokens: int) -> tuple[list[Sample], Counter]:
    rng = random.Random(seed)
    fams = sorted(recs_by_fam)
    pools = {f: sorted(recs_by_fam[f], key=lambda r: r["sha256"]) for f in fams}
    for f in fams:
        rng.shuffle(pools[f])
    rng.shuffle(fams)
    st: Counter = Counter()
    out: list[Sample] = []
    used_lg: set[str] = set()
    for split, n in (("train", n_train), ("valid", n_valid)):
        ks = plan_counts(n, clean_ratio, rng)
        got = 0
        while got < n:
            progressed = False
            for f in fams:
                if got >= n:
                    break
                while pools[f]:
                    r = pools[f].pop()
                    if r["lg_code"] in used_lg or r["lg_code"] in ev.lg or r["sha256"] in ev.sha:
                        st["skip:団体が使用済みか評価"] += 1
                        continue
                    t = load_table(r, roots)
                    if isinstance(t, str):
                        st[f"skip:{t[:20]}"] += 1
                        continue
                    s = make_sample(split, r, *t, ks[got], seed, style, tok, max_tokens)
                    if isinstance(s, str):
                        st[f"skip:{s[:20]}"] += 1
                        continue
                    out.append(s)
                    used_lg.add(r["lg_code"])
                    got += 1
                    progressed = True
                    break
            if not progressed:
                raise Stop(3, f"候補が足りない: {split} {got}/{n}（{dict(st)}）")
    return out, st

def write_out(out: Path, samples: list[Sample], meta: dict) -> Path:
    part = out / ".partial"
    part.mkdir(parents=True, exist_ok=True)
    for split in ("train", "valid"):
        with open(part / f"{split}.jsonl", "w", encoding="utf-8") as f:
            for s in samples:
                if s.split == split:
                    f.write(json.dumps({"messages": s.messages}, ensure_ascii=False) + "\n")
    tables = [{"split": s.split, "sha256": s.rec["sha256"], "path": s.rec["path"], "lg_code": s.rec["lg_code"],
               "family": s.rec["dataset"]["family"], "start": s.chunk.start, "n_rows": len(s.chunk.rows),
               "n_cols": len(s.chunk.header), "dropped_columns": s.dropped, "corruptions": s.corruptions,
               "tokens": s.tokens} for s in samples]
    json.dump(dict(meta, tables=tables), open(part / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return part

def check(d: Path, ev: EvalSet, n_train: int | None = None, n_valid: int | None = None) -> dict:
    ""
    man = json.load(open(d / "manifest.json", encoding="utf-8"))
    tabs = man["tables"]
    bad = [t for t in tabs if t["lg_code"] in ev.lg or t["sha256"] in ev.sha]
    if bad:
        raise Stop(2, f"評価と重なった: {len(bad)} 表（団体 {sorted({t['lg_code'] for t in bad})}）")
    for t in tabs:
        m = re.match(r"corpus/\d{2}/(\d{6})/", t["path"])
        if m and m.group(1) != t["lg_code"]:
            raise Stop(2, f"path の団体が記録と違う: {t['path']}")
    tr = {t["lg_code"] for t in tabs if t["split"] == "train"}
    va = {t["lg_code"] for t in tabs if t["split"] == "valid"}
    if tr & va or len(tr) != sum(t["split"] == "train" for t in tabs) or len(va) != sum(t["split"] == "valid" for t in tabs):
        raise Stop(2, "学習と検証の団体が重なる、または 1 団体に 2 表")
    lines = {s: [json.loads(x) for x in open(d / f"{s}.jsonl", encoding="utf-8")] for s in ("train", "valid")}
    want = {"train": n_train, "valid": n_valid}
    for s, rows in lines.items():
        if want[s] is not None and len(rows) != want[s]:
            raise Stop(2, f"{s} の件数が {len(rows)}（{want[s]} のはず）")
        if len(rows) != sum(t["split"] == s for t in tabs):
            raise Stop(2, f"{s} の件数が manifest と違う")
    for t, row in zip([t for t in tabs if t["split"] == "train"] + [t for t in tabs if t["split"] == "valid"],
                      lines["train"] + lines["valid"]):
        roles = [m["role"] for m in row["messages"]]
        if roles != ["user", "assistant"]:
            raise Stop(2, f"messages の形が違う: {roles}")
        ans = json.loads(row["messages"][1]["content"])
        head, cells = table_from_prompt(row["messages"][0]["content"])
        got = sorted((f["row"], f["column"]) for f in ans["findings"])
        if got != sorted((c["row"], c["column"]) for c in t["corruptions"]):
            raise Stop(2, "答えのセルと入れた壊れのセルが違う")
        for f in ans["findings"]:
            if f["column"] not in head or cells.get(f["row"], [None] * len(head))[head.index(f["column"])] != f["value"]:
                raise Stop(2, f"壊した値が表のセルと違う: 行 {f['row']} 列 {f['column']}")
            if f["value"] in f["candidates"]:
                raise Stop(2, "壊した値と直した値の案が同じ")
    return {"train": len(lines["train"]), "valid": len(lines["valid"]), "tables": len(tabs), "lg": len(tr | va),
            "eval_lg": len(ev.lg), "eval_sha": len(ev.sha), "overlap": 0}

def table_from_prompt(text: str) -> tuple[list[str], dict[int, list[str]]]:
    ""
    lines = text.split("\n")
    i = next(k for k, x in enumerate(lines) if x.startswith("行,"))
    j = next(k for k in range(len(lines) - 1, i, -1) if lines[k].startswith("出力は"))
    rows = list(csv.reader(("\n".join(lines[i:j]) + "\n").splitlines(keepends=True)))
    return rows[0][1:], {int(r[0]): r[1:] for r in rows[1:] if r}

def _tokenizer(p: Path | None):
    if p is None:
        return None
    from tokenizers import Tokenizer
    return Tokenizer.from_file(str(p))

def build(args) -> int:
    prof = [Path(p) for p in args.profiles]
    if not prof or not all(p.exists() for p in prof):
        raise Stop(4, f"profile の記録が無い: {args.profiles}")
    out = Path(args.out)
    for name in ("train.jsonl", "valid.jsonl", "manifest.json", ".partial"):
        if (out / name).exists():
            raise Stop(4, f"出力が既にある（消さない。別のフォルダを指す）: {out / name}")
    sha_to_lg: dict[str, str] = {}
    by_fam: dict[str, list[dict]] = defaultdict(list)
    seen: set[str] = set()
    why: Counter = Counter()
    for r in iter_records(prof):
        sha = r.get("sha256")
        if not sha or sha in seen:
            continue
        seen.add(sha)
        if r.get("lg_code"):
            sha_to_lg[sha] = str(r["lg_code"])
        x = is_candidate(r)
        if x:
            why[x] += 1
            continue
        r["lg_code"] = str(r["lg_code"])
        by_fam[r["dataset"]["family"]].append(r)
    ev = load_eval([Path(p) for p in args.eval_list], sha_to_lg)
    if ev.unresolved:
        raise Stop(2, f"評価の sha256 のうち団体が引けないものが {len(ev.unresolved)}（--eval-list で団体を渡す）")
    n_cand = sum(len(v) for v in by_fam.values())
    tok = _tokenizer(Path(args.tokenizer) if args.tokenizer else None)
    samples, st = select(by_fam, _roots([Path(p) for p in args.root], [Path(p) for p in args.stage]), ev,
                         args.n_train, args.n_valid, args.seed, args.clean_ratio, args.prompt_style, tok, args.max_tokens)
    meta ={"seed": args.seed, "n_train": args.n_train, "n_valid": args.n_valid, "clean_ratio": args.clean_ratio,
            "prompt_style": args.prompt_style, "max_tokens": args.max_tokens,
            "tokens_by": "tokenizer" if tok is not None else "字数（1 字 1 トークンと置いた推測）",
            "profiles": [str(p) for p in prof], "records": len(seen), "candidates": n_cand,
            "excluded": dict(why), "skipped": dict(st),
            "eval": {"lg": len(ev.lg), "sha": len(ev.sha), "sources": ev.sources},
            "kinds": dict(Counter(c["kind"] for s in samples for c in s.corruptions)),
            "clean_samples": sum(1 for s in samples if not s.corruptions)}
    part = write_out(out, samples, meta)
    res = check(part, ev, args.n_train, args.n_valid)
    for name in ("train.jsonl", "valid.jsonl", "manifest.json"):
        os.replace(part / name, out / name)
    part.rmdir()
    print(json.dumps(dict(res, kinds=meta["kinds"], clean=meta["clean_samples"],
                          tokens_max=max(s.tokens for s in samples), tokens_min=min(s.tokens for s in samples)),
                     ensure_ascii=False))
    return 0

SYN = MOD / "investigations" / "2026-10-21-synthetic-eval-design"
CATALOG_CSV = MOD / "investigations" / "2026-10-21-error-catalog" / "error-catalog.csv"
SYN_VALID_SHARE = 0.1
SYN_MAX_TOKENS = 7675
SYN_TEMPLATE_MARGIN = 64
SYN_SYMPTOM = {"SYN-LATLON-OUTLIER": "緯度・経度がほかの行から大きく離れている",
               "SYN-LG-CODE-MISMATCH": "全国地方公共団体コードが同じ表のほかの値と合わない",
               "SYN-LG-NAME-MISMATCH": "地方公共団体名が同じ表のほかの値と合わない",
               "SYN-TIME-ORDER": "時刻の前後が合わない"}
SYN_SYMPTOM_DEFAULT = "決まりに反する値"
SYN_CAUSE = "作るときか書き出すときに、決まりに合わない値が入った"
SYN_UNDECIDED = "判別不能"
EVAL_SPLITS = ("評価", "評価（既存の評価の資産）", "評価（番号で）")
SYN_KEYS_OUT = ("row", "column", "symptom", "cause", "candidates", "decision", "value", "rule")

def _syn_mods():
    ""
    if str(SYN / "scripts") not in sys.path:
        sys.path.insert(0, str(SYN / "scripts"))
    import schema as sc
    import syn_plan as sp
    return sp, sc

def _md5(p: Path) -> str:
    import hashlib
    return hashlib.md5(Path(p).read_bytes()).hexdigest()

def syn_symptoms(p: Path = CATALOG_CSV) -> dict[str, str]:
    ""
    with open(p, encoding="utf-8-sig", newline="") as f:
        return {r["id"]: (r.get("種類の名前") or "").split("（")[0].strip() for r in csv.DictReader(f) if r.get("id")}

def syn_finding(a: dict, c: hb.Chunk, rt: list[tuple[str, str, str]], names: dict[str, str]) -> tuple[dict, str] | None:
    ""
    if not a["is_error"]:
        return None
    ids = set(a["rule_ids"])
    rule, via = next(((k, "id") for k, rid, _ in rt if rid in ids), (None, ""))
    if rule is None:
        rule, via = next(((k, "column") for k, _, t in rt if k.startswith("R") and t.startswith(f"列「{a['column']}」")), (None, ""))
    if rule is None:
        rule, via = rt[0][0], "first"
    if a["form"] == "abstain":
        cands, decision = [], SYN_UNDECIDED
    else:
        cands, decision = [a["original"]], DECIDED
    sym = names.get(a["type_id"]) if a["in_catalog"] else SYN_SYMPTOM.get(a["type_id"])
    f = {"row": a["row"], "column": a["column"], "symptom": sym or SYN_SYMPTOM_DEFAULT, "cause": SYN_CAUSE,
         "candidates": cands, "decision": decision, "value": a["injected"], "rule": rule}
    keys = finding_keys(c)
    if tuple(keys) != SYN_KEYS_OUT:
        raise Stop(2, f"L3P の schema の鍵の順が想定と違う（llm_plan が変わった？）: {keys}")
    return {k: f[k] for k in keys}, via

def lead_swap(text: str) -> str:
    ""
    ev = text.split("\n")
    i = ev.index("決まり:")
    if i != len(TRAIN_LEAD) + 1 or ev[i - 1] != "":
        raise Stop(2, "評価の指示の前置きの形が想定（3 行＋空行）と違う（llm_plan が変わった？）")
    return "\n".join(TRAIN_LEAD + [""] + ev[i:])

def syn_sample(d: dict, answers: list[dict], rules, names: dict[str, str], seed: int, style: str, tok,
               max_tokens: int) -> dict | str:
    ""
    sp, _ = _syn_mods()
    sp.register(d)
    c = sp.hb_chunk(d, seed)
    with sp._rule_table_as(rules):
        rt = llm_plan.rule_table(c, banchi=False)
        if not rt:
            raise Stop(2, f"決まりの表が空の塊: {d['chunk_id']}")
        got = [syn_finding(a, c, rt, names) for a in answers]
        found = [g for g in got if g is not None]
        order_cols = {h: x for x, h in enumerate(c.header)}
        found.sort(key=lambda g: (g[0]["row"], order_cols[g[0]["column"]]))
        answer = {"findings": [f for f, _ in found]}
        validate(answer, c)
    prompt = sp.build_prompt(c, "L3P", rules)
    user = lead_swap(prompt) if style == "paraphrase" else prompt
    asst = json.dumps(answer, ensure_ascii=False)
    ntok = count_tokens(user, tok) + count_tokens(asst, tok) + (SYN_TEMPLATE_MARGIN if tok is not None else 0)
    if ntok > max_tokens:
        return f"長すぎる（{ntok}）"
    return {"messages": [{"role": "user", "content": user}, {"role": "assistant", "content": asst}],
            "findings": len(answer["findings"]), "tokens": ntok, "rule_via": Counter(v for _, v in found),
            "decoys": sum(1 for a in answers if not a["is_error"]),
            "undecided": sum(1 for f, _ in found if f["decision"] == SYN_UNDECIDED)}

def syn_split(lgs: set[str], seed: int, share: float) -> set[str]:
    ""
    _, sc = _syn_mods()
    if len(lgs) < 2:
        raise Stop(3, f"団体が {len(lgs)} 個（学習と検証に分けられない）")
    order = sorted(lgs, key=lambda g: (sc.derive_seed(seed, "lora-valid", g), g))
    n = min(len(lgs) - 1, max(1, round(len(lgs) * share)))
    return set(order[:n])

@dataclass
class EvalIds:
    ""
    lg: set = field(default_factory=set)
    sha: set = field(default_factory=set)
    chunk: set = field(default_factory=set)
    seed: set = field(default_factory=set)
    sources: dict = field(default_factory=dict)

def load_eval_sets(paths: list[Path]) -> tuple[dict[str, dict], EvalIds]:
    ""
    per: dict[str, dict] = {}
    ids = EvalIds()
    for p in paths:
        if not Path(p).exists():
            raise Stop(4, f"評価の組の manifest が無い: {p}")
        man = json.load(open(p, encoding="utf-8"))
        for ch in man.get("chunks") or []:
            st = ch["set"]
            if st == "L":
                continue
            x = per.setdefault(st, {"chunk": set(), "lg": set(), "sha": set(), "seed": set(), "files": set()})
            if ch["chunk_id"] in x["chunk"]:
                continue
            x["chunk"].add(ch["chunk_id"])
            x["lg"].add(str(ch["lg_code"]))
            x["sha"].add(ch["base_sha256"])
            x["seed"].add(ch["seed"])
            x["files"].add(str(p))
    for st, x in per.items():
        ids.lg |= x["lg"]
        ids.sha |= x["sha"]
        ids.chunk |= x["chunk"]
        ids.seed |= x["seed"]
        ids.sources[f"set:{st}"] = {"chunks": len(x["chunk"]), "lg": len(x["lg"]), "sha": len(x["sha"])}
    return per, ids

def check_sets(per: dict[str, dict]) -> dict:
    ""
    names = sorted(per)
    if len(names) < 2:
        raise Stop(4, f"比べる組が 2 つ未満: {names}")
    pairs = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            n = {k: len(per[a][k] & per[b][k]) for k in ("chunk", "lg", "sha", "seed")}
            pairs[f"{a}-{b}"] = n
            if any(n.values()):
                raise Stop(2, f"評価の組 {a} と {b} が重なる: {n}")
    return {"sets": {k: len(per[k]["chunk"]) for k in names}, "pairs": pairs, "overlap": 0}

def syn_same_making(lman: dict, eval_manifests: list[Path]) -> dict:
    ""
    want = {"seed": lman.get("seed"), "hidden_kinds": sorted(lman.get("hidden_kinds") or []),
            "generator": (lman.get("md5") or {}).get("generator"), "catalog": (lman.get("md5") or {}).get("catalog")}
    n = 0
    for p in eval_manifests:
        m = json.load(open(p, encoding="utf-8"))
        got = {"seed": m.get("seed"), "hidden_kinds": sorted(m["hidden_kinds"]) if "hidden_kinds" in m else None,
               "generator": (m.get("md5") or {}).get("generator"), "catalog": (m.get("md5") or {}).get("catalog")}
        bad = [k for k in want if want[k] is not None and got[k] is not None and want[k] != got[k]]
        if bad:
            raise Stop(2, f"学習の組と評価の組の作りが違う（{', '.join(bad)}）: {p}")
        n += sum(1 for k in want if want[k] is not None and got[k] is not None)
    return {"compared": n, "manifests": len(eval_manifests), "hidden_kinds": len(want["hidden_kinds"])}

def load_eval_syn(a) -> EvalIds:
    ""
    sha_to_lg: dict[str, str] = {}
    gt_rows: list[dict] = []
    for p in a.eval_gt_manifest:
        if not Path(p).exists():
            raise Stop(4, f"評価側の MANIFEST.csv が無い: {p}")
        with open(p, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        for r in rows:
            if r.get("sha256") and r.get("lg_code"):
                sha_to_lg.setdefault(r["sha256"], str(r["lg_code"]))
        gt_rows += [r for r in rows if r.get("split") in EVAL_SPLITS]
    for r in iter_records([Path(p) for p in a.profiles]):
        if r.get("sha256") and r.get("lg_code"):
            sha_to_lg.setdefault(r["sha256"], str(r["lg_code"]))
    ev = load_eval([Path(p) for p in a.eval_list], sha_to_lg, getattr(a, "builtin_eval", None))
    if ev.unresolved:
        raise Stop(2, f"評価の sha256 のうち団体が引けないものが {len(ev.unresolved)}（--profiles か --eval-gt-manifest で団体を渡す）")
    ids = EvalIds(lg=set(ev.lg), sha=set(ev.sha), sources=dict(ev.sources))
    if a.eval_gt_manifest:
        ids.lg |= {str(r["lg_code"]) for r in gt_rows if r.get("lg_code")}
        ids.sha |= {r["sha256"] for r in gt_rows if r.get("sha256")}
        ids.sources["gt-manifest:eval"] = {"lg": len({r["lg_code"] for r in gt_rows if r.get("lg_code")}),
                                           "sha": len({r["sha256"] for r in gt_rows if r.get("sha256")})}
    per, sets = load_eval_sets([Path(p) for p in a.eval_set_manifest])
    ids.lg |= sets.lg
    ids.sha |= sets.sha
    ids.chunk |= sets.chunk
    ids.seed |= sets.seed
    ids.sources.update(sets.sources)
    if not ids.lg or not ids.sha:
        raise Stop(4, "評価の側が空（渡し忘れ）")
    return ids

def build_syn(a) -> int:
    sp, sc = _syn_mods()
    src, out = Path(a.learn), Path(a.out)
    for name in ("train.jsonl", "valid.jsonl", "manifest.json", ".partial"):
        if (out / name).exists():
            raise Stop(4, f"出力が既にある（消さない。別のフォルダを指す）: {out / name}")
    man_p = src / "manifest.json"
    if not man_p.exists():
        raise Stop(4, f"学習の組の manifest が無い: {man_p}")
    lman = json.load(open(man_p, encoding="utf-8"))
    if "L" not in (lman.get("built_sets") or []):
        raise Stop(4, "manifest に学習の組 L が無い（build_evalset の --sets L で作った物を渡す）")
    cp, ap_ = src / "chunks" / "L.jsonl", src / "answers" / "L.jsonl"
    if _md5(cp) != lman["sets"]["L"]["chunks_md5"] or _md5(ap_) != lman["sets"]["L"]["answers_md5"]:
        raise Stop(2, "学習の組のファイルの md5 が manifest と違う")
    chunks, answers = sc.read_chunks(cp), sc.read_answers(ap_)
    if not chunks:
        raise Stop(3, "学習の組の塊が 0")
    if any(ch["set"] != "L" for ch in chunks) or any(x["set"] != "L" for x in answers):
        raise Stop(2, "学習の組の外の塊・答えが入っている")
    by: dict[str, list[dict]] = defaultdict(list)
    cid = {ch["chunk_id"]: ch for ch in chunks}
    for x in answers:
        if x["chunk_id"] not in cid:
            raise Stop(2, "答えの記録の塊が学習の組に無い")
        sc.validate_answer(x, cid[x["chunk_id"]])
        by[x["chunk_id"]].append(x)
    hidden = set(lman.get("hidden_kinds") or [])
    if any(x["unseen"] or x["kind"] in hidden for x in answers):
        raise Stop(2, "学習の組に見せない種類が入っている")
    same = syn_same_making(lman, [Path(p) for p in a.eval_set_manifest])
    ev = load_eval_syn(a)
    rules = sp.load_l3p(a.l3p_rules or sp.DEFAULT_L3P)
    names = syn_symptoms(Path(a.catalog))
    tok = _tokenizer(Path(a.tokenizer) if a.tokenizer else None)
    seed = int(lman["seed"])
    valid_lg = syn_split({str(ch["lg_code"]) for ch in chunks}, seed, a.valid_share)
    rows, skipped, via, kinds, kinds_tr = {"train": [], "valid": []}, Counter(), Counter(), Counter(), Counter()
    tables = []
    for ch in sorted(chunks, key=lambda x: x["chunk_id"]):
        s = syn_sample(ch, by.get(ch["chunk_id"], []), rules, names, seed, a.prompt_style, tok, a.max_tokens)
        if isinstance(s, str):
            skipped[s.split("（")[0]] += 1
            continue
        split = "valid" if str(ch["lg_code"]) in valid_lg else "train"
        rows[split].append({"messages": s["messages"]})
        via.update(s["rule_via"])
        ks = [x["kind"] for x in by.get(ch["chunk_id"], []) if x["is_error"]]
        kinds.update(ks)
        if split == "train":
            kinds_tr.update(ks)
        tables.append({"split": split, "chunk_id": ch["chunk_id"], "base_sha256": ch["base_sha256"], "lg_code": str(ch["lg_code"]),
                       "seed": ch["seed"], "family": ch["family"], "findings": s["findings"], "decoys": s["decoys"],
                       "undecided": s["undecided"], "tokens": s["tokens"]})
    part = out / ".partial"
    part.mkdir(parents=True, exist_ok=True)
    for split in ("train", "valid"):
        with open(part / f"{split}.jsonl", "w", encoding="utf-8", newline="\n") as f:
            for r in rows[split]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    meta = {"schema": "lora-syn/1", "seed": seed, "valid_share": a.valid_share, "max_tokens": a.max_tokens,
            "template_margin": SYN_TEMPLATE_MARGIN if tok is not None else 0, "prompt_style": a.prompt_style,
            "tokens_by": "tokenizer" if tok is not None else "字数（1 字 1 トークンと置いた推測）",
            "source": {"learn_manifest": str(man_p), "learn_manifest_md5": _md5(man_p),
                       "chunks_md5": lman["sets"]["L"]["chunks_md5"], "answers_md5": lman["sets"]["L"]["answers_md5"],
                       "l3p_rules": str(a.l3p_rules or sp.DEFAULT_L3P), "l3p_rules_md5": _md5(Path(a.l3p_rules or sp.DEFAULT_L3P)),
                       "catalog_md5": _md5(Path(a.catalog)), "lora_train_data_md5": _md5(Path(__file__)),
                       "syn_plan_md5": _md5(SYN / "scripts" / "syn_plan.py"), "llm_plan_md5": _md5(LL1 / "scripts" / "llm_plan.py")},
            "same_making": same,
            "eval": {"lg": len(ev.lg), "sha": len(ev.sha), "chunks": len(ev.chunk), "seeds": len(ev.seed), "sources": ev.sources,
                     "set_manifests": [str(p) for p in a.eval_set_manifest],
                     "gt_manifests": [str(p) for p in a.eval_gt_manifest], "lists": [str(p) for p in a.eval_list]},
            "counts": {"chunks": len(chunks), "answers": len(answers), "used": len(tables), "skipped": dict(skipped),
                       "train": len(rows["train"]), "valid": len(rows["valid"]),
                       "findings": sum(t["findings"] for t in tables), "decoys_not_listed": sum(t["decoys"] for t in tables),
                       "undecided": sum(t["undecided"] for t in tables),
                       "clean_chunks": sum(1 for t in tables if t["findings"] == 0), "rule_via": dict(via),
                       "kinds": dict(sorted(kinds.items())), "kinds_train": dict(sorted(kinds_tr.items()))},
            "tables": tables}
    with open(part / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
        f.write("\n")
    res = check_syn(part, ev)
    for name in ("train.jsonl", "valid.jsonl", "manifest.json"):
        os.replace(part / name, out / name)
    part.rmdir()
    print(json.dumps(dict(res, skipped=dict(skipped), rule_via=dict(via),
                          tokens_max=max((t["tokens"] for t in tables), default=0)), ensure_ascii=False))
    return 0

def check_syn(d: Path, ev: EvalIds) -> dict:
    ""
    man = json.load(open(d / "manifest.json", encoding="utf-8"))
    tabs = man["tables"]
    if not tabs:
        raise Stop(3, "使えた塊が 0")
    n = {"lg": sum(1 for t in tabs if t["lg_code"] in ev.lg), "sha": sum(1 for t in tabs if t["base_sha256"] in ev.sha),
         "chunk": sum(1 for t in tabs if t["chunk_id"] in ev.chunk), "seed": sum(1 for t in tabs if t["seed"] in ev.seed)}
    if any(n.values()):
        raise Stop(2, f"評価の側と重なった（塊の数）: {n}")
    if any(not t["chunk_id"].startswith("L-") for t in tabs):
        raise Stop(2, "学習の組（L-）でない塊がある")
    tr = {t["lg_code"] for t in tabs if t["split"] == "train"}
    va = {t["lg_code"] for t in tabs if t["split"] == "valid"}
    if tr & va or not tr or not va:
        raise Stop(2, "学習と検証の団体が重なる、または片方が空")
    lines = {s: [json.loads(x) for x in open(d / f"{s}.jsonl", encoding="utf-8") if x.strip()] for s in ("train", "valid")}
    for s, rows in lines.items():
        if len(rows) != sum(t["split"] == s for t in tabs) or len(rows) != man["counts"][s]:
            raise Stop(2, f"{s} の件数が manifest と違う")
    keys = list(SYN_KEYS_OUT)
    order = [t for t in tabs if t["split"] == "train"] + [t for t in tabs if t["split"] == "valid"]
    for t, row in zip(order, lines["train"] + lines["valid"]):
        if [m["role"] for m in row["messages"]] != ["user", "assistant"]:
            raise Stop(2, "messages の形が違う")
        ans = json.loads(row["messages"][1]["content"])
        if set(ans) != {"findings"} or len(ans["findings"]) != t["findings"]:
            raise Stop(2, "答えの形か指摘の数が manifest と違う")
        head, cells = table_from_prompt(row["messages"][0]["content"])
        for f in ans["findings"]:
            if list(f) != keys:
                raise Stop(2, f"指摘の鍵の順が L3P の schema と違う: {list(f)}")
            if f["column"] not in head or cells.get(f["row"], [None] * len(head))[head.index(f["column"])] != f["value"]:
                raise Stop(2, "指摘の値の写しが表のセルと違う")
            if f["decision"] not in hb.DECISIONS or (f["decision"] == SYN_UNDECIDED) != (f["candidates"] == []):
                raise Stop(2, "判断と値の案の組み合わせが違う（控えるのは「判別不能」で案なし）")
            if f["value"] in f["candidates"]:
                raise Stop(2, "入れた値と直した値の案が同じ")
        if t["tokens"] > man["max_tokens"]:
            raise Stop(2, "上限を越えた件がある")
    return {"train": len(lines["train"]), "valid": len(lines["valid"]), "chunks": len(tabs), "lg": len(tr | va),
            "lg_valid": len(va), "eval_lg": len(ev.lg), "eval_sha": len(ev.sha), "eval_chunks": len(ev.chunk), "overlap": 0}

def _add_eval_args(p) -> None:
    p.add_argument("--eval-set-manifest", nargs="*", default=[], help="build_evalset の manifest.json（D・S・T′）")
    p.add_argument("--eval-gt-manifest", nargs="*", default=[], help="評価側の MANIFEST.csv（評価の側の行を使う）")
    p.add_argument("--eval-list", nargs="*", default=[])
    p.add_argument("--profiles", nargs="*", default=[], help="sha256 → 団体を引く profile の記録（G19 の sha256 のため）")

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--profiles", nargs="+", required=True)
    b.add_argument("--root", nargs="*", default=[])
    b.add_argument("--stage", nargs="*", default=[])
    b.add_argument("--out", required=True)
    b.add_argument("--eval-list", nargs="*", default=[])
    b.add_argument("--n-train", type=int, default=N_TRAIN)
    b.add_argument("--n-valid", type=int, default=N_VALID)
    b.add_argument("--seed", type=int, default=SEED)
    b.add_argument("--clean-ratio", type=float, default=CLEAN_RATIO)
    b.add_argument("--max-tokens", type=int, default=MAX_TOKENS)
    b.add_argument("--tokenizer")
    b.add_argument("--prompt-style", choices=("paraphrase", "l3r"), default="paraphrase")
    c = sub.add_parser("check")
    c.add_argument("--out", required=True)
    c.add_argument("--profiles", nargs="*", default=[])
    c.add_argument("--eval-list", nargs="*", default=[])
    bs = sub.add_parser("build-syn", help="🆕 本番の学習の組 L（build_evalset の出力）→ chat")
    bs.add_argument("--learn", required=True, help="build_evalset の出力のフォルダ（manifest.json・chunks/L.jsonl・answers/L.jsonl）")
    bs.add_argument("--out", required=True)
    _add_eval_args(bs)
    bs.add_argument("--tokenizer")
    bs.add_argument("--l3p-rules")
    bs.add_argument("--catalog", default=str(CATALOG_CSV))
    bs.add_argument("--valid-share", type=float, default=SYN_VALID_SHARE)
    bs.add_argument("--max-tokens", type=int, default=SYN_MAX_TOKENS)
    bs.add_argument("--prompt-style", choices=("paraphrase", "l3p"), default="paraphrase")
    cs = sub.add_parser("check-syn", help="🆕 build-syn の出力を読み直して確かめる")
    cs.add_argument("--out", required=True)
    _add_eval_args(cs)
    ce = sub.add_parser("check-sets", help="🆕 評価の組どうし（D と S・T′ など）の重なり 0")
    ce.add_argument("--eval-set-manifest", nargs="+", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "build":
            return build(a)
        if a.cmd == "build-syn":
            return build_syn(a)
        if a.cmd == "check-syn":
            print(json.dumps(check_syn(Path(a.out), load_eval_syn(a)), ensure_ascii=False))
            return 0
        if a.cmd == "check-sets":
            per, _ = load_eval_sets([Path(p) for p in a.eval_set_manifest])
            print(json.dumps(check_sets(per), ensure_ascii=False))
            return 0
        sha_to_lg = {r["sha256"]: str(r["lg_code"]) for r in iter_records([Path(p) for p in a.profiles])
                     if r.get("sha256") and r.get("lg_code")}
        ev = load_eval([Path(p) for p in a.eval_list], sha_to_lg)
        if ev.unresolved:
            raise Stop(2, f"評価の sha256 のうち団体が引けないものが {len(ev.unresolved)}")
        print(json.dumps(check(Path(a.out), ev), ensure_ascii=False))
        return 0
    except Stop as e:
        print(f"止めた（rc {e.rc}）: {e.msg}", file=sys.stderr)
        return e.rc

if __name__ == "__main__":
    sys.exit(main())
