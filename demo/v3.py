"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUNDLE = HERE / "results-bundle.json"
BUNDLE_FAKE = HERE / "results-bundle.fake.json"

ROLE_PREFIX_JA = {"top1": "ローカル 1 位", "top2": "ローカル 2 位", "top3": "ローカル 3 位"}
BLIND_PREFIXES = tuple(ROLE_PREFIX_JA)
ROLE_TOKEN = "role:"
LONG_DIGITS = re.compile(r"\d{7,}")
MASK_DIGITS = "（伏せた数）"

WORDS = [
    ("回せない", "実行できない"), ("回せる", "実行できる"), ("回さない", "実行しない"), ("回さず", "実行せず"),
    ("回します", "実行します"), ("回しています", "実行しています"), ("回している", "実行している"), ("回していない", "実行していない"),
    ("回しました", "実行しました"), ("回した", "実行した"), ("回して", "実行して"), ("回し直し", "実行し直し"), ("回し", "実行し"),
    ("回す", "実行する"), ("回っている", "実行中の"), ("回る", "動く"),
    ("腕ごと", "条件ごと"), ("腕", "条件"), ("塊", "問題"), ("区画", "ブロック"), ("本数", "実行回数"),
    ("考えている", "推論している"), ("考えのトークン", "推論のトークン"),
    ("型の検査プログラム", "ルールベースの検査プログラム"), ("R+段2 の", "R+・段階2 の"), ("段2 の", "段階2 の"),
    ("Sonnet 5.5・L3P", "Sonnet 5.5・確定ルールつき（L3P）"), ("Sonnet 5.5・L0", "Sonnet 5.5・表だけ（L0）"),
    ("・L3P・", "・確定ルールつき（L3P）・"), ("・L0・", "・表だけ（L0）・"), ("推論 ON", "推論モード ON"), ("推論 OFF", "推論モード OFF"),
]
_WORD_RE = re.compile("|".join(re.escape(a) for a, _ in WORDS))
_WORD_MAP = dict(WORDS)

def plain(s: str) -> str:
    return _WORD_RE.sub(lambda m: _WORD_MAP[m.group(0)], s)

def role_ja(role: str | None) -> str:
    pre = (role or "").rsplit("-", 1)[0]
    return ROLE_PREFIX_JA.get(pre, "")

def mask_name(role: str) -> str:
    return f"{role_ja(role)}のモデル"

class Blind:
    def __init__(self) -> None:
        self.by_model: dict[str, str] = {}
        self.pairs: list[tuple[str, str]] = []
        self.role_model: dict[str, str] = {}
        self.state = "none"

    def build(self, rv: dict, labels: dict, *more: dict) -> None:
        self.by_model, self.role_model, pairs = {}, {}, {}
        self.state = rv.get("state", "none")
        if self.state != "ok":
            self.pairs = []
            return
        for e in rv.get("all") or []:
            r = e.get("role") or ""
            if r.rsplit("-", 1)[0] in BLIND_PREFIXES and e.get("model"):
                self.role_model[r] = e["model"]
                self.by_model.setdefault(e["model"], mask_name(r))
        for r in ("top1-L3P", "top2-L3P", "top3-L3P"):
            m = self.role_model.get(r)
            if m:
                self.by_model[m] = mask_name(r)
        for m, nm in self.by_model.items():
            pairs[m] = nm
            for lb in (labels, *more):
                lab = lb.get(m)
                if lab:
                    pairs[lab] = nm
        self.pairs = sorted(pairs.items(), key=lambda kv: -len(kv[0]))

    def disable(self) -> None:
        ""
        self.pairs, self.by_model, self.state = [], {}, "shown"

    def words(self) -> list[str]:
        ""
        return [a for a, _ in self.pairs]

    def mask_str(self, s: str, models: set[str] | None = None) -> str:
        for a, b in self.pairs:
            if models is not None and a not in models:
                continue
            if a in s:
                s = s.replace(a, b)
        return s

BL = Blind()

def _walk(x, f):
    if isinstance(x, str):
        return f(x)
    if isinstance(x, list):
        return [_walk(v, f) for v in x]
    if isinstance(x, dict):
        return {k: _walk(v, f) for k, v in x.items()}
    return x

PLAIN_KEYS = {"why", "phase_ja", "note", "label", "think", "match_why", "name", "what_ja", "msg", "message", "state_ja"}

def _walk_run(x, mask, key=None):
    if isinstance(x, str):
        y = mask(x)
        return plain(y) if key in PLAIN_KEYS else y
    if isinstance(x, list):
        return [_walk_run(v, mask, key) for v in x]
    if isinstance(x, dict):
        return {k: _walk_run(v, mask, k) for k, v in x.items()}
    return x

def _run_models(st: dict) -> set[str] | None:
    ""
    if not BL.pairs:
        return set()
    plan = st.get("plan")
    if st.get("mode") == "replay" or st.get("replay"):
        plan = _record_plan(st)
        if plan is None:
            return None
    ms = set()
    for e in ((plan or {}).get("llm") or []):
        if isinstance(e, dict) and (e.get("role") or "").rsplit("-", 1)[0] in BLIND_PREFIXES and e.get("model") in BL.by_model:
            ms.add(e["model"])
    if not ms:
        return set()
    out = set()
    for a, b in BL.pairs:
        for m in ms:
            if a == m or b == BL.by_model[m]:
                out.add(a)
    return out

RUNS_DIR: Path | None = None
_REC_NAME = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{12}\.json")
_PLAN_CACHE: dict[str, dict | None] = {}

def _record_plan(st: dict) -> dict | None:
    rp = st.get("replay") or {}
    f, md5 = rp.get("record_file"), str(st.get("table_md5") or "")
    if not RUNS_DIR or not isinstance(f, str) or not _REC_NAME.fullmatch(f) or not re.fullmatch(r"[0-9a-f]{12,32}", md5):
        return None
    key = md5[:12] + "/" + f
    if key not in _PLAN_CACHE:
        try:
            _PLAN_CACHE[key] = json.loads((RUNS_DIR / md5[:12] / f).read_text(encoding="utf-8")).get("plan") or {}
        except (OSError, ValueError):
            _PLAN_CACHE[key] = None
    return _PLAN_CACHE[key]

RELABEL: list[tuple[str, str]] = []

def relabel(s: str) -> str:
    for a, b in RELABEL:
        if a in s and b not in s:
            s = s.replace(a, b)
    return s

def set_relabel(cfg_labels: dict, labels: dict) -> None:
    RELABEL[:] = sorted(((cfg_labels[k], labels[k]) for k in cfg_labels if k in labels and labels[k] != cfg_labels[k]),
                        key=lambda kv: -len(kv[0]))

ALL_LABELS: list[dict] = []

def _light_pairs(st: dict) -> list[tuple[str, str]]:
    ""
    if BL.state == "shown":
        return []
    plan = _record_plan(st) if (st.get("mode") == "replay" or st.get("replay")) else st.get("plan")
    ms = [e.get("model") for e in ((plan or {}).get("llm") or []) if isinstance(e, dict) and e.get("light")]
    pairs = []
    for i, m in enumerate(dict.fromkeys(x for x in ms if isinstance(x, str))):
        nm = f"軽いローカルのモデル {i + 1}"
        pairs.append((m, nm))
        for lb in ALL_LABELS:
            if lb.get(m):
                pairs.append((lb[m], nm))
    return sorted(pairs, key=lambda kv: -len(kv[0]))

def _mask_pairs(s: str, pairs) -> str:
    for a, b in pairs:
        if a in s:
            s = s.replace(a, b)
    return s

def out_run(st: dict) -> dict:
    ms = _run_models(st)
    lp = _light_pairs(st)
    if ms == set():
        return _walk_run(st, lambda s: relabel(_mask_pairs(s, lp)))
    return _walk_run(st, lambda s: relabel(BL.mask_str(_mask_pairs(s, lp), ms)))

def out_meta(meta: dict) -> dict:
    ""
    m = dict(meta)
    rv = dict(m.get("roles") or {})
    for k in ("selected", "all"):
        xs = []
        for e in rv.get(k) or []:
            e = dict(e)
            r = e.get("role") or ""
            if r.rsplit("-", 1)[0] in BLIND_PREFIXES and BL.state != "shown":
                e["model"] = ROLE_TOKEN + r
                e["label"] = mask_name(r)
                e["masked"] = True
            xs.append(e)
        if k in rv:
            rv[k] = xs
    if BL.state != "shown" and "combo" in rv:
        rv["combo_hidden"] = rv.get("combo") is not None
        rv["combo"] = None
    if rv.get("state") == "ok":
        rv.pop("md5", None)
        rv.pop("file", None)
        rv["note"] = ("役の表を読みました（選ばれたモデルの名と組み合わせを出します）" if BL.state == "shown"
                      else "役の表を読みました（選ばれたモデルの名は盲の間は伏せ、役の名で出します）")
    m["roles"] = rv
    m["blind"] = {"state": BL.state, "n": len(BL.by_model)}
    return _walk_run(m, lambda s: s)

def in_plan(req: dict) -> dict:
    ""
    plan = req.get("plan")
    if not isinstance(plan, dict) or not isinstance(plan.get("llm"), list):
        return req
    llm = []
    for e in plan["llm"]:
        if isinstance(e, dict) and isinstance(e.get("model"), str) and e["model"].startswith(ROLE_TOKEN):
            r = e["model"][len(ROLE_TOKEN):]
            m = BL.role_model.get(r)
            if not m:
                raise ValueError("その役は役の表にありません")
            e = {**e, "model": m, "role": e.get("role") or r}
        llm.append(e)
    return {**req, "plan": {**plan, "llm": llm}}

STAGE_KEYS = {"id": str, "title": str, "purpose": str, "premises": (str, list), "settings": list, "content": (str, list),
              "status": str, "timeline": list, "outcomes": list, "tables": list, "comparisons": list, "can_say": list,
              "cannot_say": list, "notes": list, "source_ids": list}
TOP_KEYS = {"version": (str, int, float), "generated_at": str, "sources": list, "glossary": list, "stages": list}
MD5_12 = re.compile(r"[0-9a-f]{12}")

def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)

def check_bundle(b) -> list[str]:
    ""
    p: list[str] = []
    if not isinstance(b, dict):
        return ["束が JSON の object ではない"]
    for k, t in TOP_KEYS.items():
        if k not in b:
            p.append(f"上の鍵 {k} が無い")
        elif not isinstance(b[k], t):
            p.append(f"上の鍵 {k} の型が違う")
    src_ids = set()
    for i, s in enumerate(b.get("sources") or []):
        if not isinstance(s, dict) or not isinstance(s.get("path"), str) or not isinstance(s.get("md5_12"), str):
            p.append(f"sources[{i}] の形（path・md5_12）")
            continue
        if not MD5_12.fullmatch(s["md5_12"]):
            p.append(f"sources[{i}] の md5_12 が 16 進 12 字でない")
        src_ids.add(s.get("id") or s["path"])
        src_ids.add(str(i))
        src_ids.add(s["path"])
    for i, g in enumerate(b.get("glossary") or []):
        if not isinstance(g, dict) or not isinstance(g.get("term"), str) or not isinstance(g.get("def"), str):
            p.append(f"glossary[{i}] の形（term・def）")
    seen = set()
    for i, st in enumerate(b.get("stages") or []):
        if not isinstance(st, dict):
            p.append(f"stages[{i}] が object でない")
            continue
        sid = st.get("id", f"#{i}")
        if sid in seen:
            p.append(f"段 {sid} の id が重なる")
        seen.add(sid)
        for k, t in STAGE_KEYS.items():
            if k not in st:
                p.append(f"段 {sid}: {k} が無い")
            elif not isinstance(st[k], t):
                p.append(f"段 {sid}: {k} の型が違う")
        for j, kv in enumerate(st.get("settings") or []):
            if not isinstance(kv, dict) or "k" not in kv or "v" not in kv:
                p.append(f"段 {sid}: settings[{j}] の形（k・v）")
        for j, kv in enumerate(st.get("outcomes") or []):
            if not isinstance(kv, dict) or "k" not in kv or "v" not in kv:
                p.append(f"段 {sid}: outcomes[{j}] の形（k・v）")
        for j, ev in enumerate(st.get("timeline") or []):
            if not isinstance(ev, dict) or "at" not in ev or "event" not in ev:
                p.append(f"段 {sid}: timeline[{j}] の形（at・event）")
        for j, tb in enumerate(st.get("tables") or []):
            if not isinstance(tb, dict) or not isinstance(tb.get("columns"), list) or not isinstance(tb.get("rows"), list):
                p.append(f"段 {sid}: tables[{j}] の形（title・columns・rows）")
                continue
            for r, row in enumerate(tb["rows"]):
                if not isinstance(row, list) or len(row) != len(tb["columns"]):
                    p.append(f"段 {sid}: tables[{j}] の {r + 1} 行目の欄の数が列の数と違う")
                    break
        for j, c in enumerate(st.get("comparisons") or []):
            if not isinstance(c, dict):
                p.append(f"段 {sid}: comparisons[{j}] が object でない")
                continue
            for k in ("label", "a", "b", "point", "lo", "hi", "reading"):
                if k not in c:
                    p.append(f"段 {sid}: comparisons[{j}] に {k} が無い")
            pt, lo, hi = c.get("point"), c.get("lo"), c.get("hi")
            if pt is not None and not _num(pt):
                p.append(f"段 {sid}: comparisons[{j}] の point が数でない")
            if all(_num(x) for x in (pt, lo, hi)) and not (lo <= pt <= hi):
                p.append(f"段 {sid}: comparisons[{j}] の区間が点を含まない（lo ≤ point ≤ hi でない）")
        for j, sref in enumerate(st.get("source_ids") or []):
            if src_ids and str(sref) not in src_ids:
                p.append(f"段 {sid}: source_ids[{j}] が sources に無い")
    return p

def blind_scan(obj) -> list[str]:
    ""
    hits: list[str] = []
    words = BL.words()

    def go(x, path):
        if isinstance(x, str):
            if LONG_DIGITS.search(x):
                hits.append(f"{path}: 7 桁以上の数字")
            if any(w in x for w in words):
                hits.append(f"{path}: 選ばれたモデルの名")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                go(v, f"{path}[{i}]")
        elif isinstance(x, dict):
            for k, v in x.items():
                go(v, f"{path}.{k}")
        elif _num(x) and isinstance(x, int) and abs(x) >= 1_000_000:
            hits.append(f"{path}: 7 桁以上の数")
    go(obj, "$")
    return hits

def table_labels(cands: dict) -> dict:
    ""
    f = HERE / "labels-table.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if k in cands and isinstance(v, str) and v.strip()} if isinstance(d, dict) else {}

HALF_FRACTION = re.compile(r"\d+\s*/\s*\d+")
READ_COUNT = re.compile(r"読めた問題\s*[：:（(]?\s*\d")

def hidden_scan(b) -> list[str]:
    ""
    out: list[str] = []

    def go(x, path):
        if isinstance(x, str):
            if READ_COUNT.search(x):
                out.append(f"{path}: 「読めた問題」の数")
            if HALF_FRACTION.search(x):
                out.append(f"{path}: 半角の分数")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                go(v, f"{path}[{i}]")
        elif isinstance(x, dict):
            for k, v in x.items():
                go(v, f"{path}.{k}")
    stages = (b.get("stages") or []) if isinstance(b, dict) else []
    go(stages, "$.stages")
    for st in stages:
        for j, tb in enumerate(st.get("tables") or []):
            if any("読めた問題" in str(c) for c in tb.get("columns") or []):
                out.append(f"段 {st.get('id')}: tables[{j}] の列名に「読めた問題」")
    return out

def load_bundle() -> dict:
    ""
    f = BUNDLE if BUNDLE.is_file() else BUNDLE_FAKE
    fake = f is BUNDLE_FAKE
    try:
        raw = f.read_bytes()
        b = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError) as e:
        return {"ok": False, "fake": fake, "file": f.name, "error": f"結果の束を読めませんでした（{type(e).__name__}）",
                "problems": [], "bundle": None}
    problems = check_bundle(b)
    hits = blind_scan(b) if BL.state != "shown" else [x for x in blind_scan(b) if "7 桁" in x]
    problems = problems + hidden_scan(b)

    def fix(s: str) -> str:
        return LONG_DIGITS.sub(MASK_DIGITS, plain(BL.mask_str(s)))
    shown = _walk(b, fix)
    h = hashlib.md5(raw).hexdigest()
    part = "尾" if LONG_DIGITS.search(h[:12]) else "頭"
    m12 = h[-12:] if part == "尾" else h[:12]
    if LONG_DIGITS.search(m12):
        m12 = "—"
    return {"ok": not problems, "fake": fake, "file": f.name, "md5_12": m12, "md5_part": part,
            "problems": problems, "blind_hits": hits, "bundle": shown}
