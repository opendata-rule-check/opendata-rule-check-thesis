"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLAN_DIR = HERE.parent
MOD = HERE.parents[2]
sys.path.insert(0, str(MOD / "investigations" / "2026-10-05-llm-eval-design" / "scripts"))
sys.path.insert(0, str(MOD / "opendata-survey" / "tools"))
import hb_trial as hb
import client
import ollama_log
import run as varrun

SEED = 20261016
OUT = PLAN_DIR / "output"
GUIDE = MOD / "opendata-survey" / "guidelines"
FIXPROF = MOD / "opendata-survey" / "profiles" / "fixtures.jsonl"

NEG_FILES = ["itabashi_aed.csv", "itabashi_aed.csv", "suginami_hinanjo.csv", "nisshin_aichi_aed.csv",
             "itabashi_bousai_hinanjo.csv", "kita_hinan_shinsai.csv", "kita_hinan_suigai.csv", "oshu_iwate_aed.csv",
             "meguro_aed.csv", "tome_miyagi_aed.csv"]
HINT_L1F = "特に、住所を表す列（列名に「所在地」または「住所」を含む列）を1列ずつ見てください。"
RULE_L3 = "所在地_番地以下に「M月N日」「月名-数字（例 Jun-50）」「5桁の数」の形の値があれば、それは番地が表計算ソフトで日付に化けたものです。"
SUPPRESS = ("次の「決まり」に反する値だけを、1つずつ挙げてください。決まりに無いこと（地名と施設名の対応、分類の当否、好みの書き方など）では挙げないでください。"
            "任意・推奨の項目の空欄と、理由が書かれている条件つきの項目の空欄は挙げないでください。確かでなければ挙げないでください。")
REQ = {"required": "必須", "recommended": "推奨", "optional": "任意", "conditional": "条件つき"}
KIND_RULES = {"dow": ["DA-MSODS-COM-DOW", "DA-GIF-441-02"], "time": ["DA-MSODS-COM-TIME", "DA-GIF-441-03"],
              "date": ["DA-MSODS-COM-DATE", "DA-GIF-441-01"], "vocab": ["DA-MSODS-COM-YESNO"], "id": ["DA-MSODS-COM-ID"],
              "lgcode": ["DA-MSODS-COM-ID-CODE"], "latlon": ["DA-MSODS-COM-LATLON"], "tel": ["DA-GIF-445-01"],
              "postal": ["DA-GIF-443-01"], "houjin": ["NTA-HOUJIN-01"]}
COMMON = ["DA-MSODS-COM-01", "DA-MSODS-COM-02", "DA-MSODS-COM-03", "DA-MSODS-COM-04"]

NUM_CTX = {"g17": 24576, "g20": hb.NUM_CTX, "g22": hb.NUM_CTX, "l3r": 24576}
_CTX = [hb.NUM_CTX]

NEG_SEL: list[dict] = []
NEG_DATA: dict[str, tuple] = {}
NEG_PROF: dict[str, dict] = {}

def load_neg(tsv: Path, latlon: str) -> int:
    ""
    want = ("使う", "G17-1 が「数えない」" if latlon == "ok" else "G17-1 が「数える」")
    rows = [r for r in csv.DictReader(open(tsv, encoding="utf-8"), delimiter="\t") if r["use"].startswith(want)]
    cells: dict[str, dict] = defaultdict(dict)
    heads: dict[str, dict] = defaultdict(dict)
    for c in csv.DictReader(open(tsv.with_name("neg-cells.tsv"), encoding="utf-8"), delimiter="\t"):
        cells[c["name"]].setdefault(int(c["row"]), {})[int(c["col"])] = c["value"]
        heads[c["name"]][int(c["col"])] = c["column"]
    cols: dict[str, list] = defaultdict(list)
    fam: dict[str, str] = {}
    for c in csv.DictReader(open(tsv.with_name("neg-columns.tsv"), encoding="utf-8"), delimiter="\t"):
        cols[c["name"]].append({"name": c["column"], "item": c["item"] or None, "checks": [x for x in c["checks"].split(";") if x]})
        fam[c["name"]] = c["family"]
    NEG_SEL[:] = rows
    for r in rows:
        n, st = r["name"], int(r["start"])
        if not n.startswith("g14:"):
            c = hb.make_chunk(n, st, list(hb.DECISIONS), keep_ren=True)
            got = {(no, k): v for no, row in zip(c.row_nos, c.rows) for k, v in enumerate(row)}
            exp = {(int(x["row"]), int(x["col"])): x["value"] for x in csv.DictReader(open(tsv.with_name("neg-cells.tsv"), encoding="utf-8"), delimiter="\t")
                   if x["name"] == n and c.row_nos[0] <= int(x["row"]) <= c.row_nos[-1]}
            if got != exp:
                raise SystemExit(f"手元の表の値が TSV と違う: {n} {st}")
            continue
        h = [heads[n][k] for k in sorted(heads[n])]
        body = [[""] * len(h) for _ in range(st)] + [[cells[n][no][k] for k in sorted(heads[n])] for no in sorted(cells[n])]
        if len(body) != st + hb.CHUNK:
            raise SystemExit(f"塊の行の数が違う: {n}")
        NEG_DATA[n] = (h, body)
        NEG_PROF[n] = {"dataset": {"family": fam[n]}, "columns": cols[n]}
    base = hb.load
    if not getattr(base, "_neg", False):
        def load(name: str):
            return NEG_DATA[name] if name in NEG_DATA else base(name)
        load._neg = True
        hb.load = load
    return len(rows)

def neg_picks(seed: int = SEED) -> list[tuple[str, int, list[str]]]:
    ""
    rng = random.Random(seed)
    if NEG_SEL:
        return [(r["name"], int(r["start"]), rng.sample(hb.DECISIONS, len(hb.DECISIONS))) for r in NEG_SEL]
    out, used = [], defaultdict(set)
    for name in NEG_FILES:
        _, body = hb.load(name)
        full = range(0, max(len(body) - hb.CHUNK, 0) + 1, hb.CHUNK)
        starts = [s for s in full if s not in used[name]]
        s = rng.choice(starts)
        used[name].add(s)
        out.append((name, s, rng.sample(hb.DECISIONS, len(hb.DECISIONS))))
    return out

def old_picks() -> list[tuple[str, int, list[str]]]:
    ""
    return hb.main_picks()

def plan(name: str) -> tuple[list, list]:
    ""
    rng = random.Random(SEED + {"g17": 17, "g20": 20, "g22": 22, "l3r": 31}[name])
    S = hb.Spec
    if name == "g17":
        picks = old_picks()[:20] + neg_picks()
        neg = range(20, 30)
        specs = [S("ON#r1", i, "L0", "E0") for i in neg]
        specs += [S(f"ON#r{k}", i, "L3S", "E0") for k in (1, 2, 3) for i in neg]
        specs += [S(f"OFF#r{k}", i, "L3S", "E0") for k in (1, 2, 3) for i in neg]
        specs += [S("ON#r1", i, "L3S", "E0") for i in range(20)] + [S("OFF#r1", i, "L3S", "E0") for i in range(20)]
        rng.shuffle(specs)
        return picks, specs
    if name == "l3r":
        picks = old_picks()[:20] + neg_picks()
        specs = [S(f"ON#r{k}", i, "L3R", "E0") for k in (1, 2, 3) for i in range(20, 30)]
        specs += [S("ON#r1", i, "L3R", "E0") for i in range(20)]
        rng.shuffle(specs)
        return picks, specs
    picks = old_picks() if not NEG_SEL else old_picks()[:20] + neg_picks()
    if name == "g20":
        specs = []
        for i in range(len(picks)):
            pair = [S("ON#r1", i, "L1", "E-REN"), S("ON#r1", i, "L1F", "E-REN")]
            rng.shuffle(pair)
            specs.append(pair)
        rng.shuffle(specs)
        specs = [s for p in specs for s in p]
        rep = sorted(rng.sample(range(20), 5))
        extra = [S("ON#r2", i, lv, "E-REN") for i in rep for lv in ("L1", "L1F")]
        rng.shuffle(extra)
        return picks, specs + extra
    if name == "g22":
        specs = [S("ON#r1", i, "L3", cx) for i in range(len(picks)) for cx in ("E0", "E-REN")]
        rng.shuffle(specs)
        rep = sorted(rng.sample(range(20), 5))
        extra = [S("ON#r2", i, "L3", cx) for i in rep for cx in ("E0", "E-REN")]
        rng.shuffle(extra)
        return picks, specs + extra
    raise SystemExit(f"計画が無い: {name}")

SETTING = {("g17", "L0", "ON"): "G17-C0", ("g17", "L3S", "ON"): "G17-C1", ("g17", "L3S", "OFF"): "G17-C3考えない",
           ("g20", "L1", "ON"): "G20-元の文", ("g20", "L1F", "ON"): "G20-直した文", ("g22", "L3", "ON"): "G22-段3",
           ("l3r", "L3R", "ON"): "L3R-決まりだけ"}
MAJORITY = {"G17-C1": "G17-C2多数決", "L3R-決まりだけ": "L3R-多数決"}
RULE_LEVELS = ("L3S", "L3R")

@lru_cache(maxsize=None)
def _rules_csv() -> dict[str, dict]:
    rules, last = {}, ""
    for r in csv.DictReader(open(GUIDE / "rules.csv", encoding="utf-8-sig")):
        if r["document"].startswith("同上"):
            r = dict(r, document=last + r["document"][2:])
        else:
            last = r["document"]
        rules[r["rule_id"]] = r
    return rules

@lru_cache(maxsize=None)
def _items(family: str) -> dict[str, dict]:
    for m in csv.DictReader(open(GUIDE / "schemas" / "_datasets.csv", encoding="utf-8-sig")):
        if m["dataset_id"] == family:
            return {r["item_name"]: r for r in csv.DictReader(open(GUIDE / "schemas" / m["path"], encoding="utf-8-sig"))}
    return {}

def _profile(file: str) -> dict:
    return NEG_PROF.get(file) or _profile_fix(file)

@lru_cache(maxsize=None)
def _profile_fix(file: str) -> dict:
    for line in open(FIXPROF, encoding="utf-8"):
        r = json.loads(line)
        if r["path"].endswith("/" + file):
            return r
    return {}

def rule_table(c: hb.Chunk, banchi: bool = True) -> list[tuple[str, str, str]]:
    ""
    from conformance.schema_index import norm_exact
    prof = _profile(c.file)
    fam = (prof.get("dataset") or {}).get("family") or ""
    items = _items(fam)
    cols = {cc["name"]: cc for cc in prof.get("columns") or []}
    out, kinds = [], set()
    for h in c.header:
        cc = cols.get(norm_exact(h)) or {}
        it = items.get(cc.get("item") or "")
        kinds |= set(cc.get("checks") or [])
        if not it:
            continue
        tx = f"列「{h}」: {it['description'][:110]} 形式: {it['format_raw']}。{REQ.get(it['requirement'], it['requirement'])}"
        if it.get("notes_cited"):
            tx += f"（{it['notes_cited'][:80]}）"
        out.append((f"R{len(out) + 1}", it["rule_id"], tx))
    rules = _rules_csv()
    ids = COMMON + [x for k in sorted(kinds) for x in KIND_RULES.get(k, [])]
    for i, rid in enumerate(dict.fromkeys(ids), 1):
        if rid in rules:
            out.append((f"C{i}", rid, rules[rid]["rule"][:140]))
    if banchi:
        out.append(("B1", "ll1-G22-L3", RULE_L3))
    return out

def build_prompt(c: hb.Chunk, level: str) -> str:
    if level in ("L0", "L1", "L2"):
        return hb.build_prompt(c, level)
    if level == "L1F":
        return hb.build_prompt(c, "L1").replace(hb.HINT_L1, HINT_L1F, 1)
    if level == "L3":
        return hb.build_prompt(c, "L2").replace(hb.HINT_L2, hb.HINT_L2 + "\n" + RULE_L3, 1)
    if level in RULE_LEVELS:
        rt = rule_table(c, banchi=(level == "L3S"))
        return "\n".join([
            "以下は、ある自治体が公開しているオープンデータの表の一部です（列名つき。先頭の「行」は行の番号）。",
            SUPPRESS, "おかしなところが無ければ findings を空の配列にしてください。", "", "決まり:",
            *[f"[{k}] {t}" for k, _, t in rt], "", hb.table_text(c),
            '出力は次の形の JSON だけ: {"findings": [{"row": 行の番号, "column": "列名", "value": "そのセルの値をそのまま写す", '
            '"rule": "決まりの番号（R1・C2 など）", "symptom": "何がおかしいか", "cause": "考えられる原因", '
            '"candidates": ["直した後の値の案"], "decision": "' + " / ".join(c.order) + ' のどれか"}]}',
        ])
    raise ValueError(level)

def schema(c: hb.Chunk, level: str) -> dict:
    s = hb.schema(c)
    if level in RULE_LEVELS:
        it = s["properties"]["findings"]["items"]
        it["properties"]["value"] = {"type": "string"}
        it["properties"]["rule"] = {"type": "string", "enum": [k for k, _, _ in rule_table(c, banchi=(level == "L3S"))]}
        it["required"] = it["required"] + ["value", "rule"]
    return s

def payload(spec: hb.Spec, c: hb.Chunk) -> dict:
    think = False if spec.arm.startswith("OFF") else hb.THINK_ON
    p = client.native_chat_payload(hb.MODEL, build_prompt(c, spec.level), hb.TEMPERATURE, hb.TOP_P, hb.NUM_PREDICT, think)
    p["options"]["num_ctx"] = _CTX[0]
    p["options"]["seed"] = SEED
    p["format"] = schema(c, spec.level)
    p["logprobs"] = True
    p["top_logprobs"] = hb.TOP_LOGPROBS
    return p

def configure(name: str) -> None:
    ""
    picks, specs = plan(name)
    hb.MAIN = True
    hb.PLAN = f"ll1-{name}"
    hb.main_picks = lambda seed=None: picks
    hb.specs_main = lambda n, seed=None: specs
    hb.payload = payload
    _CTX[0] = NUM_CTX[name]
    neg = {p[0] for p in neg_picks()} if name in ("g17", "l3r") or NEG_SEL else set()
    hb.CLEAN_CSV = list(dict.fromkeys(list(hb.CLEAN_CSV) + sorted(neg)))

HB1_COLS = ["seq", "level", "ctx", "chunk", "file", "start", "control", "n_rows", "n_labeled", "started_at", "elapsed_sec",
            "outcome", "prompt_tokens", "completion_tokens", "thinking_chars", "parsed", "n_findings", "hits", "proposal_true",
            "wrong_fix_labeled", "wrong_fix_normal", "flag_normal_banchi", "other_column", "out_of_range", "sure_findings",
            "sampler_status", "foreign_requests", "raw_path"]
EXTRA = ["setting", "n_findings_raw", "dropped_quote", "dropped_rule", "repeat", "seed"]

def _norm(s) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(s or "")))

def post_filter(rec: dict, c: hb.Chunk) -> tuple[list[dict], int, int]:
    ""
    fs = rec.get("findings") or []
    level = rec["chunk"]["level"]
    if level not in RULE_LEVELS:
        return fs, 0, 0
    allowed = {k for k, _, _ in rule_table(c, banchi=(level == "L3S"))}
    rows = dict(zip(c.row_nos, c.rows))
    keep, dq, dr = [], 0, 0
    for f in fs:
        try:
            r = rows.get(int(f.get("row")))
        except (TypeError, ValueError):
            r = None
        col = f.get("column")
        cell = r[c.header.index(col)] if (r is not None and col in c.header) else None
        if cell is None or _norm(cell) != _norm(f.get("value")):
            dq += 1
            continue
        if f.get("rule") not in allowed:
            dr += 1
            continue
        keep.append(f)
    return keep, dq, dr

MAJ_SAME = ("level", "ctx", "chunk", "file", "start", "control", "n_rows", "n_labeled", "setting", "seed")

def _maj_sum(rws: list[dict], key: str, nd: int | None = None):
    ""
    v = [rw[key] for rw in rws]
    if any(y is None or y == "" for y in v):
        return None
    s = sum(v)
    return round(s, nd) if nd is not None else s

def majority_row(runs: list[tuple[dict, list[dict]]], c: hb.Chunk, setting: str = "G17-C2多数決") -> dict:
    ""
    rws = [rw for rw, _ in runs]
    for k in MAJ_SAME:
        if len({repr(rw[k]) for rw in rws}) != 1:
            raise SystemExit(f"多数決の行: 塊 {rws[0]['chunk']} の {k} が回で違う")
    per = [{(x.get("row"), x.get("column")): x for x in keep} for _, keep in runs]
    seen = Counter(k for d in per for k in d)
    major = [k for k, v in seen.items() if v >= 2]
    fs = []
    for k in major:
        sure = sum(1 for d in per if k in d and d[k].get("decision") == "確定") >= 2
        fs.append(dict(next(d[k] for d in per if k in d), decision="確定" if sure else None))
    sc = hb.score(c, fs)
    st = [rw["sampler_status"] for rw in rws]
    row = {k: rws[0][k] for k in MAJ_SAME}
    row.update(seq="", outcome="majority", repeat=f"1-{len(runs)}", started_at=min(rw["started_at"] for rw in rws),
               elapsed_sec=round(sum(rw["elapsed_sec"] or 0 for rw in rws), 2),
               prompt_tokens=_maj_sum(rws, "prompt_tokens"), completion_tokens=_maj_sum(rws, "completion_tokens"),
               thinking_chars=_maj_sum(rws, "thinking_chars"), parsed=all(rw["parsed"] for rw in rws), n_findings=len(major),
               hits=sc["hits"], proposal_true=sc["proposal_true"], wrong_fix_labeled=sc["wrong_fix_labeled"],
               wrong_fix_normal=sc["wrong_fix_normal"], flag_normal_banchi=sc["flag_normal_banchi"],
               other_column=sc["other_column"], out_of_range=sc["out_of_range"],
               sure_findings=sum(1 for f in fs if f["decision"] == "確定"),
               sampler_status=st[0] if len(set(st)) == 1 else ";".join(str(s) for s in st),
               foreign_requests=_maj_sum(rws, "foreign_requests"), raw_path=";".join(rw["raw_path"] for rw in rws),
               n_findings_raw=sum(rw["n_findings_raw"] for rw in rws), dropped_quote=_maj_sum(rws, "dropped_quote"),
               dropped_rule=_maj_sum(rws, "dropped_rule"))
    row["setting"] = setting
    missing = [k for k in HB1_COLS + EXTRA if k not in row]
    if missing:
        raise SystemExit(f"多数決の行: 作っていない列がある {missing}")
    return row

def summary(name: str, out_dir: Path, tsv: Path) -> Counter:
    ""
    picks, _ = plan(name)
    chunks = [hb.make_chunk(n, s, o) for n, s, o in picks]
    chunks_ren = [hb.make_chunk(n, s, o, keep_ren=True) for n, s, o in picks]
    st = varrun.Store(out_dir, f"ll1-{name}")
    st.load()
    rows, cnt = [], Counter()
    maj: dict[tuple[str, int], list] = defaultdict(list)
    for r in st.records:
        sp = r["spec"]
        c = (chunks_ren if sp["ctx"] == "E-REN" else chunks)[sp["chunk"]]
        keep, dq, dr = post_filter(r, c)
        sc = hb.score(c, keep if r["score"]["parsed"] else None)
        arm, _, rep = sp["arm"].partition("#")
        setting = SETTING[(name, sp["level"], arm)]
        row = {"seq": r["seq"], "level": sp["level"], "ctx": sp["ctx"], "chunk": sp["chunk"], "file": c.file, "start": c.start,
               "control": r["chunk"]["control"], "n_rows": r["chunk"]["n_rows"], "n_labeled": r["chunk"]["n_labeled"],
               "started_at": r["started_at"], "elapsed_sec": r["elapsed_sec"], "outcome": r["outcome"],
               "prompt_tokens": r["prompt_tokens"], "completion_tokens": r["completion_tokens"],
               "thinking_chars": r["thinking_chars"], "parsed": r["score"]["parsed"], "n_findings": len(keep),
               "hits": sc["hits"], "proposal_true": sc["proposal_true"], "wrong_fix_labeled": sc["wrong_fix_labeled"],
               "wrong_fix_normal": sc["wrong_fix_normal"], "flag_normal_banchi": sc["flag_normal_banchi"],
               "other_column": sc["other_column"], "out_of_range": sc["out_of_range"],
               "sure_findings": sum(1 for f in keep if f.get("decision") == "確定"),
               "sampler_status": (r.get("logcheck") or {}).get("sampler_status"),
               "foreign_requests": (r.get("logcheck") or {}).get("foreign_requests"), "raw_path": r["raw_path"],
               "setting": setting, "n_findings_raw": len(r.get("findings") or []), "dropped_quote": dq, "dropped_rule": dr,
               "repeat": rep.lstrip("r") or "1", "seed": SEED}
        rows.append(row)
        cnt[setting] += 1
        if setting in MAJORITY and r["chunk"]["control"]:
            maj[(setting, sp["chunk"])].append((row, keep))
    for (setting, ch), runs in sorted(maj.items()):
        if len(runs) < 3:
            continue
        rows.append(majority_row(runs, (chunks_ren if runs[0][0]["ctx"] == "E-REN" else chunks)[ch], MAJORITY[setting]))
        cnt[MAJORITY[setting]] += 1
    tsv.parent.mkdir(parents=True, exist_ok=True)
    with open(tsv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HB1_COLS + EXTRA, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow({k: ("" if v is None else v) for k, v in row.items()})
    return cnt

def negsheet(html: Path, template: Path) -> int:
    sys.path.insert(0, str(HERE))
    from g19_sample import script_json
    items = []
    for k, (n, s, o) in enumerate(neg_picks(), 1):
        c = hb.make_chunk(n, s, o)
        items.append({"id": f"NEG-{k:02d}", "type": "NEG", "file": n, "row": f"{c.row_nos[0]}〜{c.row_nos[-1]}",
                      "column": "（表全体）", "value": f"{len(c.rows)}行 × {len(c.header)}列",
                      "table": {"header": ["行"] + c.header, "rows": [[no] + r for no, r in zip(c.row_nos, c.rows)]},
                      "question": "この表（LLM に渡すものと同じ列）に、国の定義書の決まりに反する値や、同じ行の中の食い違いがあるか。あれば行と列をメモに。",
                      "rules": [{"id": rid, "text": t, "src": k2} for k2, rid, t in rule_table(c)]})
    data = {"sheet": "g17-negative", "title": "G17 の陰性対照の確認",
            "lead": "G17（正常な表で指摘 0）の陰性対照の候補 10塊（各 20行まで）。壊れが無いと確かめたものだけを陰性対照に使います。",
            "choices": {"*": [{"v": "clean", "label": "壊れは無い（陰性対照に使ってよい）"},
                              {"v": "broken", "label": "壊れがある（行・列をメモに）"},
                              {"v": "undecided", "label": "決められない"}]},
            "type_label": {"NEG": "陰性対照の候補"}, "items": items, "default_filter": "all"}
    t = template.read_text(encoding="utf-8")
    html.parent.mkdir(parents=True, exist_ok=True)
    html.write_text(t.replace("__TITLE__", data["title"]).replace("/*__DATA__*/null", script_json(data)), encoding="utf-8")
    return len(items)

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("dry-run", "run", "summary"):
        a = sub.add_parser(cmd)
        a.add_argument("--plan", required=True, choices=["g17", "g20", "g22", "l3r"])
        a.add_argument("--out-dir", default=str(OUT))
        a.add_argument("--neg", default="", help="陰性対照の TSV（judge/neg-selection.tsv）。付けなければ今までの組")
        a.add_argument("--neg-latlon", choices=["ok", "defect"], default="", help="G17-1 の答え（ok＝5桁を数えない・defect＝数える）。--neg のとき必須")
        if cmd == "run":
            a.add_argument("--log-path", default=ollama_log.DEFAULT_LOG)
            a.add_argument("--load-limit", type=float, default=None, help="cell_plan.py run と同じ（呼び出し前と開始時の load1 の上限。既定 8）")
            a.add_argument("--load-abort", type=float, default=None, help="cell_plan.py run と同じ（呼び出し中の監視の上限。既定 12）")
            a.add_argument("--swap-step", type=int, default=0, help="cell_plan.py run と同じ（呼び出しごとに許す swapouts の増分。既定 0）")
        if cmd == "summary":
            a.add_argument("--tsv", required=True)
    a = sub.add_parser("negsheet")
    a.add_argument("--html", required=True)
    a.add_argument("--template", default=str(HERE / "sheet_template.html"))
    a = ap.parse_args(argv)
    if getattr(a, "neg", ""):
        if not a.neg_latlon:
            raise SystemExit("--neg には --neg-latlon（ok か defect）が要る")
        print(f"陰性対照: {a.neg} から {load_neg(Path(a.neg), a.neg_latlon)} 塊")
    if a.cmd == "negsheet":
        print(negsheet(Path(a.html), Path(a.template)))
        return 0
    if a.cmd == "summary":
        print(dict(summary(a.plan, Path(a.out_dir), Path(a.tsv))))
        return 0
    configure(a.plan)
    if a.cmd == "dry-run":
        picks, specs = plan(a.plan)
        print(f"計画 {a.plan}: 塊 {len(picks)}・本数 {len(specs)}・key の重なり {len(specs) - len({s.key() for s in specs})}")
        print(dict(Counter((s.level, s.ctx, s.arm.split('#')[0]) for s in specs)))
        c = hb.make_chunk(*picks[specs[0].chunk])
        p = build_prompt(c, specs[0].level)
        print(f"--- 1本目 {specs[0].key()} の指示の文字数 {len(p)} ---")
        print("\n".join(p.splitlines()[:6]))
        return 0
    deps = varrun.real_deps(a.log_path)
    if a.load_limit is not None or a.load_abort is not None or a.swap_step:
        import cell_plan
        deps = cell_plan.relax_gates(deps, a.load_limit, a.load_abort, a.swap_step)
        varrun.Store(Path(a.out_dir), hb.PLAN).event("gates", load_limit=cell_plan.gate.LOAD_LIMIT, load_abort=cell_plan.gate.LOAD_ABORT, swap_step=a.swap_step)
    return hb.run_trial(Path(a.out_dir), deps)

if __name__ == "__main__":
    sys.exit(main())
