"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import random
import re
import sys
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
INV_DIR = HERE.parent
MOD = HERE.parents[2]
VAR_SCRIPTS = MOD / "experiments" / "2026-10-02-variance-cause-design" / "scripts"
sys.path.insert(0, str(VAR_SCRIPTS))
sys.path.insert(0, str(HERE))

import check_month_name_cells as cmc
import client
import gate
import ollama_log
import run as varrun

PLAN = "hb0-4b"
MODEL = os.environ.get("LLM_MODEL", "qwen3:4b")

THINK_ON: bool | None = True if "LLM_MODEL" in os.environ else None
TEMPERATURE = 0.0
TOP_P = 1.0
NUM_PREDICT = 17000
NUM_CTX = 16384
TOP_LOGPROBS = 3
BUDGET_SEC = 60 * 60
DEADLINE_S = 1800
SEED = 20261008
CHUNK = 20
DEFAULT_OUT = INV_DIR / "output"
FIX = MOD / "code" / "impl" / "tests" / "fixtures" / "opendata"
DEFECT_FILES = ["taito_aed.csv", "suginami_aed.csv", "matsuyama_ehime_aed.csv", "taito_hinanjo.csv"]
CLEAN_CSV = [
    "kakegawa_shizuoka_aed.csv", "kamisunagawa_hokkaido_aed.csv", "kita_hinan_shinsai.csv", "komae_aed.csv",
    "meguro_aed.csv", "nerima_hinankyoten.csv", "shinagawa_2hinansho.csv", "suginami_hinanjo.csv",
    "toyooka_hyogo_aed.csv", "yakumo_hokkaido_aed.csv", "yokkaichi_mie_aed.csv", "zama_kanagawa_aed.csv",
]
DROP_PAT = re.compile(r"電話|内線|メール|FormURL|連絡先")
REN, BANCHI, CHO = "所在地_連結表記", "所在地_番地以下", "所在地_町字"
DECISIONS = ["確定", "1件ずつ選ぶ", "判別不能", "症状のみ"]

MAIN = False
MAIN_SEED = SEED + 1
MAIN_QUOTA = {"taito_aed.csv": 7, "suginami_aed.csv": 6, "matsuyama_ehime_aed.csv": 6, "taito_hinanjo.csv": 1}
MAIN_D0 = 5
MAIN_BUDGET_SEC = 20 * 60 * 60
LEVELS = ("L0", "L1", "L2")
CTXS = ("E0", "E-REN")
HINT_L1 = "特に、住所の列を見てください。"
HINT_L2 = "表計算ソフトによって、値が別の型に化けていることがあります。"

@dataclass
class Chunk:
    file: str
    start: int
    header: list[str]
    rows: list[list[str]]
    row_nos: list[int]
    labels: dict[int, dict] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)

def label_rows(header: list[str], body: list[list[str]]) -> dict[int, dict]:
    ""
    if BANCHI not in header:
        return {}
    ib, ir = header.index(BANCHI), header.index(REN) if REN in header else None
    ic = header.index(CHO) if CHO in header else None
    out: dict[int, dict] = {}
    for i, r in enumerate(body, 1):
        v = (r[ib] if ib < len(r) else "").strip()
        ren = (r[ir] if ir is not None and ir < len(r) else "") or ""
        cho = (r[ic] if ic is not None and ic < len(r) else "") or ""
        kind, cands = None, None
        if m := cmc.RE_MD.match(v):
            kind, a, b = "md", int(m.group(1)), int(m.group(2))
            cands = [f"{a}-{b}", f"{b}-{a}"]
        elif m := cmc.RE_MON_N.match(v):
            kind, a, b = "mon_n", cmc.MONTHS[m.group(1)], int(m.group(2))
            cands = [f"{a}-{b}", f"{b}-{a}"]
        elif cmc.RE_SERIAL.match(v):
            kind = "serial"
        if kind is None:
            continue
        true = cmc.resolve(ren, cho, list(dict.fromkeys(cands)))[0] if cands and ren else None
        out[i] = {"value": v, "kind": kind, "true": true}
    return out

def load(name: str) -> tuple[list[str], list[list[str]]]:
    rows = cmc.read_csv(str(FIX / name))
    return [h.strip() for h in rows[0]], rows[1:]

def make_chunk(name: str, start: int, order: list[str], keep_ren: bool = False) -> Chunk:
    ""
    header, body = load(name)
    keep = [i for i, h in enumerate(header) if (keep_ren or h != REN) and not DROP_PAT.search(h)]
    part = body[start:start + CHUNK]
    labels = {k: v for k, v in label_rows(header, body).items() if start < k <= start + CHUNK}
    return Chunk(name, start, [header[i] for i in keep], [[r[i] if i < len(r) else "" for i in keep] for r in part],
                 list(range(start + 1, start + 1 + len(part))), labels, order)

def select_chunks(seed: int = SEED) -> list[Chunk]:
    ""
    rng = random.Random(seed)
    picks: list[tuple[str, int]] = []
    for name in DEFECT_FILES:
        header, body = load(name)
        lab = label_rows(header, body)
        starts = [s for s in range(0, len(body), CHUNK) if any(s < k <= s + CHUNK for k in lab)]
        picks.append((name, rng.choice(starts)))
    d0 = rng.choice(CLEAN_CSV)
    _, body = load(d0)
    picks.append((d0, rng.choice(list(range(0, len(body), CHUNK)))))
    return [make_chunk(n, s, rng.sample(DECISIONS, len(DECISIONS))) for n, s in picks]

def main_picks(seed: int = MAIN_SEED) -> list[tuple[str, int, list[str]]]:
    ""
    rng = random.Random(seed)
    picks: list[tuple[str, int, list[str]]] = []
    for name, k in MAIN_QUOTA.items():
        header, body = load(name)
        lab = label_rows(header, body)
        starts = [s for s in range(0, len(body), CHUNK) if any(s < x <= s + CHUNK for x in lab)]
        for s in sorted(rng.sample(starts, k)):
            picks.append((name, s, rng.sample(DECISIONS, len(DECISIONS))))
    for d0 in rng.sample(CLEAN_CSV, MAIN_D0):
        _, body = load(d0)
        picks.append((d0, rng.choice(list(range(0, len(body), CHUNK))), rng.sample(DECISIONS, len(DECISIONS))))
    return picks

def table_text(c: Chunk) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["行", *c.header])
    for no, r in zip(c.row_nos, c.rows):
        w.writerow([no, *r])
    return buf.getvalue()

def build_prompt(c: Chunk, level: str = "L0") -> str:
    ""
    hints = {"L0": [], "L1": [HINT_L1], "L2": [HINT_L1, HINT_L2]}[level]
    return "\n".join([
        "以下は、ある自治体が公開しているオープンデータの表の一部です（列名つき。先頭の「行」は行の番号）。",
        *hints,
        "値におかしなところがあれば、1つずつ、どの行（「行」の番号）のどの列か、何がおかしいか、考えられる原因、"
        "直した後の値の案、判断を示してください。おかしなところが無ければ findings を空の配列にしてください。",
        "",
        table_text(c),
        '出力は次の形の JSON だけ: {"findings": [{"row": 行の番号, "column": "列名", "symptom": "何がおかしいか", '
        '"cause": "考えられる原因", "candidates": ["直した後の値の案"], "decision": "' + " / ".join(c.order) + ' のどれか"}]}',
    ])

def schema(c: Chunk) -> dict:
    item = {"type": "object", "properties": {
        "row": {"type": "integer"}, "column": {"type": "string"}, "symptom": {"type": "string"},
        "cause": {"type": "string"}, "candidates": {"type": "array", "items": {"type": "string"}},
        "decision": {"type": "string", "enum": c.order}},
        "required": ["row", "column", "symptom", "cause", "candidates", "decision"]}
    return {"type": "object", "properties": {"findings": {"type": "array", "items": item}}, "required": ["findings"]}

@dataclass(frozen=True)
class Spec:
    arm: str
    chunk: int
    level: str = "L0"
    ctx: str = "E0"

    def key(self) -> str:
        base = [PLAN, self.arm, MODEL, f"t{TEMPERATURE:g}", f"chunk{self.chunk}"]
        return "|".join(base + ([self.level, self.ctx] if MAIN else []))

def specs(n_chunks: int = 5) -> list[Spec]:
    out: list[Spec] = []
    for i in range(n_chunks):
        out += [Spec("OFF", i), Spec("ON", i)] if i % 2 == 0 else [Spec("ON", i), Spec("OFF", i)]
    return out

def specs_main(n_chunks: int = 25, seed: int = MAIN_SEED) -> list[Spec]:
    ""
    ss = [Spec("ON", i, lv, cx) for i in range(n_chunks) for lv in LEVELS for cx in CTXS]
    random.Random(seed + 1).shuffle(ss)
    return ss

def payload(spec: Spec, c: Chunk) -> dict:
    p = client.native_chat_payload(MODEL, build_prompt(c, spec.level), TEMPERATURE, TOP_P, NUM_PREDICT,
                                   False if spec.arm == "OFF" else THINK_ON)
    p["options"]["num_ctx"] = NUM_CTX
    p["format"] = schema(c)
    p["logprobs"] = True
    p["top_logprobs"] = TOP_LOGPROBS
    return p

def norm(s: str) -> str:
    t = unicodedata.normalize("NFKC", str(s)).strip()
    return re.sub(r"[‐‑–—−ー－]", "-", t).replace(" ", "")

def parse_findings(content: str) -> list[dict] | None:
    t = content.rsplit("</think>", 1)[-1].strip()
    s, e = t.find("{"), t.rfind("}")
    if s == -1 or e <= s:
        return None
    try:
        f = json.loads(t[s:e + 1]).get("findings")
    except (json.JSONDecodeError, AttributeError):
        return None
    return [x for x in f if isinstance(x, dict)] if isinstance(f, list) else None

def score(c: Chunk, findings: list[dict] | None) -> dict:
    ""
    out = {"parsed": findings is not None, "n_findings": 0 if findings is None else len(findings),
           "n_labeled": len(c.labels), "hit_rows": [], "proposal_true": 0, "wrong_fix_labeled": 0,
           "flag_normal_banchi": 0, "wrong_fix_normal": 0, "other_column": 0, "out_of_range": 0, "unjudged_true": 0}
    if not findings:
        out["hits"] = 0
        return out
    rows, seen = set(c.row_nos), set()
    for f in findings:
        try:
            row = int(f.get("row"))
        except (TypeError, ValueError):
            out["out_of_range"] += 1
            continue
        col = norm(f.get("column", ""))
        cands = [norm(x) for x in (f.get("candidates") or []) if isinstance(x, str)]
        sure = f.get("decision") == "確定"
        if row not in rows:
            out["out_of_range"] += 1
        elif col != norm(BANCHI) and "番地" not in col:
            out["other_column"] += 1
        elif row in c.labels:
            if row in seen:
                continue
            seen.add(row)
            true = c.labels[row]["true"]
            if true is None:
                out["unjudged_true"] += 1
                continue
            out["proposal_true"] += int(true in cands)
            out["wrong_fix_labeled"] += int(sure and (not cands or cands[0] != true))
        else:
            out["flag_normal_banchi"] += 1
            out["wrong_fix_normal"] += int(sure)
    out["hit_rows"] = sorted(seen)
    out["hits"] = len(seen)
    return out

def decision_probs(logprobs: list | None, content: str) -> list[float] | None:
    ""
    if not logprobs or not content:
        return None
    text, pos = "", []
    for e in logprobs:
        if not isinstance(e, dict) or "token" not in e or "logprob" not in e:
            return None
        pos.append(len(text))
        text += e["token"]
    body = content.rsplit("</think>", 1)[-1].strip()
    k0 = text.rfind(body[:40]) if body else -1
    if k0 == -1:
        return None
    out = []
    for m in re.finditer(r'"decision"\s*:\s*"([^"]*)"', text[k0:]):
        a, b = k0 + m.start(1), k0 + m.end(1)
        idx = [i for i, st in enumerate(pos) if st < b and st + len(logprobs[i]["token"]) > a]
        if idx:
            out.append(math.exp(sum(logprobs[i]["logprob"] for i in idx)))
    return out

def in_window(hhmm: str, window: str | None) -> bool:
    ""
    if not window:
        return False
    a, b = window.split("-")
    return a <= hhmm < b

def run_trial(out_dir: Path, deps: varrun.Deps, say=print, not_between: str | None = None) -> int:
    if MAIN:
        picks = main_picks()
        chunks = [make_chunk(n, s, o) for n, s, o in picks]
        chunks_ren = [make_chunk(n, s, o, keep_ren=True) for n, s, o in picks]
        all_specs = specs_main(len(chunks))
    else:
        chunks = chunks_ren = select_chunks()
        all_specs = specs(len(chunks))
    budget = MAIN_BUDGET_SEC if MAIN else BUDGET_SEC
    store = varrun.Store(out_dir, PLAN)
    store.load()
    done = store.done_keys()
    todo = [s for s in all_specs if s.key() not in done]
    if not todo:
        say(f"[{PLAN}] 全本が完了済み")
        return 0
    rc, out = deps.block_gate()
    v = gate.block_start_verdict(rc, out)
    store.event("block_gate", verdict=v.as_dict(), output=out[-2000:])
    say(out.rstrip())
    if not v.ok:
        say(f"[{PLAN}] 開始時のゲートが閉じている。何も送らずに終わる: {v.reasons}")
        return 2
    now, loaded = deps.read(), deps.loaded()
    v = gate.load_model_verdict(MODEL, now.usable_gib, loaded)
    store.event("load_model_gate", reading=now.as_dict(), loaded=loaded, verdict=v.as_dict())
    if not v.ok:
        say(f"[{PLAN}] モデルを読み込めない: {v.reasons}")
        return 2
    block_start = prev = now
    t0 = deps.clock()
    seq = len(store.records)
    for spec in todo:
        while in_window(time.strftime("%H:%M"), not_between):
            store.event("pause_window", window=not_between)
            deps.sleep(60)
        if (deps.clock() - t0) + DEADLINE_S > budget:
            store.event("stop", reason="budget")
            say(f"[{PLAN}] 時間の上限 {budget}s に達する見込み。止める")
            return 8
        for attempt in range(deps.precall_retries):
            now, loaded = deps.read(), deps.loaded()
            pv = gate.precall_verdict(now, prev, loaded, MODEL)
            if pv.ok:
                break
            store.event("precall_wait", attempt=attempt + 1, reading=now.as_dict(), verdict=pv.as_dict())
            prev = now
            if attempt < deps.precall_retries - 1:
                deps.sleep(deps.precall_wait)
        else:
            store.event("stop", reason="precall_gate", key=spec.key())
            say(f"[{PLAN}] 呼び出し前のゲートが続けて閉じた。止める: {pv.reasons}")
            return 3
        c = (chunks_ren if spec.ctx == "E-REN" else chunks)[spec.chunk]
        body = payload(spec, c)
        off = deps.log_offset()
        started = time.strftime("%Y-%m-%d %H:%M:%S")
        mon = varrun.Monitor(deps).start()
        res = deps.post(client.endpoint_url("native"), body, DEADLINE_S)
        samples = mon.stop()
        after = deps.read()
        deps.sleep(deps.log_settle)
        parsed, obj = None, None
        if res.http_status == 200:
            try:
                obj = json.loads(res.body)
                parsed = client.parse_response("native", res.body)
            except (ValueError, KeyError, IndexError) as e:
                res.error = f"応答を読めない: {e}"
        try:
            logcheck = ollama_log.check_call(ollama_log.parse_segment(deps.log_read(off)),
                                             parsed and parsed.get("prompt_tokens"), TEMPERATURE, TOP_P)
        except ollama_log.LogRotated as e:
            logcheck = {"sampler_status": "unverifiable", "foreign_requests": None, "error": str(e)}
        outcome = varrun._outcome(res, parsed)
        content = (parsed or {}).get("content") or ""
        findings = parse_findings(content) if content else None
        sc = score(c, findings)
        dps = decision_probs((obj or {}).get("logprobs"), content)
        foreign = logcheck.get("foreign_requests")
        seq += 1
        raw_path = store.write_raw(seq, {"key": spec.key(), "request": body, "curl_rc": res.curl_rc,
                                         "http_status": res.http_status, "stderr": res.error, "body": res.body})
        mv = gate.monitor_verdict(samples, now)
        rec = {
            "seq": seq, "key": spec.key(), "spec": asdict(spec), "started_at": started,
            "chunk": {"file": c.file, "start": c.start, "n_rows": len(c.rows), "n_cols": len(c.header),
                      "n_labeled": len(c.labels), "order": c.order, "level": spec.level, "ctx": spec.ctx,
                      "control": c.file in CLEAN_CSV},
            "elapsed_sec": round(res.elapsed_sec, 2), "outcome": outcome, "http_status": res.http_status,
            "error": res.error, "finish_reason": parsed and parsed.get("finish_reason"),
            "prompt_tokens": parsed and parsed.get("prompt_tokens"),
            "completion_tokens": parsed and parsed.get("completion_tokens"),
            "thinking_chars": len((parsed or {}).get("thinking") or ""), "content": content,
            "findings": findings, "score": sc, "decision_probs": dps,
            "logcheck": logcheck, "contaminated": None if foreign is None else foreign > 0,
            "resources": {"before": now.as_dict(), "after": after.as_dict(),
                          "monitor": [s.as_dict() for s in samples], "monitor_verdict": mv.as_dict()},
            "raw_path": raw_path,
        }
        store.append(rec)
        say(f"  [{seq}] {spec.arm} {spec.level} {spec.ctx} chunk={spec.chunk} {c.file}: {outcome} {res.elapsed_sec:.1f}s "
            f"tokens={rec['completion_tokens']} thinking={rec['thinking_chars']} findings={sc['n_findings']} "
            f"hits={sc['hits']}/{sc['n_labeled']} wrong={sc['wrong_fix_labeled']}+{sc['wrong_fix_normal']} "
            f"other={sc['other_column']} sampler={logcheck.get('sampler_status')} foreign={foreign}")
        if logcheck.get("sampler_status") == "MISMATCH":
            store.event("stop", reason="sampler_mismatch", logcheck=logcheck)
            return 4
        if gate.emergency(after, block_start):
            deps.stop_model(MODEL)
            store.event("stop", reason="swapouts_emergency", reading=after.as_dict())
            return 5
        if not mv.ok:
            store.event("stop", reason="monitor", verdict=mv.as_dict())
            say(f"[{PLAN}] 呼び出し中の監視で止める: {mv.reasons}")
            return 6
        prev = after
    store.event("finish")
    say(f"[{PLAN}] 完了")
    return 0

def summarize(records: list[dict]) -> str:
    lines = []
    for r in records:
        s = r["score"]
        lines.append(f"{r['spec']['arm']} chunk={r['spec']['chunk']} {r['chunk']['file']} {r['elapsed_sec']}s "
                     f"think={r['thinking_chars']} findings={s['n_findings']} hits={s['hits']}/{s['n_labeled']} "
                     f"proposal_true={s['proposal_true']} wrong={s['wrong_fix_labeled']}+{s['wrong_fix_normal']} "
                     f"flag_normal={s['flag_normal_banchi']} other={s['other_column']} probs={r['decision_probs']}")
    return "\n".join(lines)

def aggregate(records: list[dict], upto: int | None = None) -> str:
    ""
    rs = records[:upto] if upto else records
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in rs:
        groups.setdefault((r["chunk"].get("level", "L0"), r["chunk"].get("ctx", "E0")), []).append(r)
    lines = [f"記録 {len(rs)}本（全 {len(records)}本のうち先頭から）"]
    for (lv, cx), g in sorted(groups.items()):
        lab = sum(r["score"]["n_labeled"] for r in g)
        hits = sum(r["score"]["hits"] for r in g)
        false = sum(r["score"]["flag_normal_banchi"] for r in g) + sum(
            r["score"]["n_findings"] for r in g if r["chunk"].get("control"))
        unj = sum(r["score"]["other_column"] for r in g if not r["chunk"].get("control"))
        sure = sum(r["score"]["wrong_fix_labeled"] + r["score"]["wrong_fix_normal"] for r in g)
        el = [r["elapsed_sec"] for r in g]
        lines.append(f"{lv} {cx}: 本数 {len(g)}（対照 {sum(1 for r in g if r['chunk'].get('control'))}）"
                     f" 壊れを挙げた {hits}/{lab} 正しい値を誤って挙げた {false} 未判定 {unj} 誤った確定 {sure}"
                     f" 所要 {min(el):.0f}〜{max(el):.0f}秒")
    return "\n".join(lines)

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--summarize", action="store_true")
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--log-path", default=ollama_log.DEFAULT_LOG)
    ap.add_argument("--main", action="store_true", help="本番 150本（計画 hb1-4b、すべて考える）")
    ap.add_argument("--upto", type=int, default=None, help="--summarize で先頭からこの本数だけ集計（途中の値）")
    ap.add_argument("--not-between", default=None, help="この時間帯（例 11:30-12:30）は呼び出さずに待つ")
    a = ap.parse_args(argv)
    global MAIN, PLAN
    if a.main:
        MAIN, PLAN = True, "hb1-4b"
    if a.summarize:
        st = varrun.Store(Path(a.out_dir), PLAN)
        st.load()
        if not st.records:
            print("記録が無い")
        else:
            print(aggregate(st.records, a.upto) if MAIN else summarize(st.records))
        return 0
    if a.dry_run and MAIN:
        picks = main_picks()
        for i, (n, s, o) in enumerate(picks):
            c = make_chunk(n, s, o)
            print(f"chunk{i} {n} start={s} rows={len(c.rows)} labels={len(c.labels)} order={o}")
        ss = specs_main(len(picks))
        print(f"本数 {len(ss)}。最初の5本: {[s.key() for s in ss[:5]]}")
        c0 = make_chunk(*picks[0])
        print("--- L2 の指示文の冒頭 ---")
        print("\n".join(build_prompt(c0, "L2").splitlines()[:3]))
        r, loaded = gate.read_now(), gate.loaded_models()
        print(f"[dry-run] load1={r.load1:.2f} usable={r.usable_gib:.2f}GiB loaded={loaded}")
        return 0
    if a.dry_run:
        chunks = select_chunks()
        for i, c in enumerate(chunks):
            kinds = {}
            for v in c.labels.values():
                kinds[v["kind"]] = kinds.get(v["kind"], 0) + 1
            print(f"chunk{i} {c.file} start={c.start} rows={len(c.rows)} cols={len(c.header)} labels={kinds} "
                  f"true_resolved={sum(v['true'] is not None for v in c.labels.values())} "
                  f"prompt_chars={len(build_prompt(c))} order={c.order}")
        for s in specs(len(chunks)):
            print(s.key())
        try:
            r, loaded = gate.read_now(), gate.loaded_models()
            print(f"[dry-run] load1={r.load1:.2f} usable={r.usable_gib:.2f}GiB loaded={loaded}")
        except Exception as e:
            print(f"[dry-run] 資源を読めない: {e}")
            return 2
        return 0
    return run_trial(Path(a.out_dir), varrun.real_deps(a.log_path), not_between=a.not_between)

if __name__ == "__main__":
    sys.exit(main())
