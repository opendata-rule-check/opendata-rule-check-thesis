#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import csv
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

VERSION = "cw630-valwrap/1"
H = Path.cwd() / "code/harness-v4/not-bundled"
C0 = Path.cwd() / "code/harness-v4/score/c0_score.py"
SPEC0 = Path.cwd() / "code/harness-v4/not-bundled/spec-s3-draft.json"
MC = Path.cwd() / "code/harness-v4/machine-check/machine_check.py"
MAP1 = Path.cwd() / "code/harness-v4/machine-check/map/p1-map-v2-draft.json"
MAP2 = Path.cwd() / "code/harness-v4/machine-check/map/p1-map-v2-sens-draft.json"
MCROOT = Path.cwd() / "code/harness-v4/machine-check/map/mc-v1-frozen"

TOOLS = {
    C0: "e8c0-6700-4429-ad30-b771-6c3c-f002-a294",
    SPEC0: "b783-9808-35eb-cf4b-c06e-84ed-3b61-8960",
    Path.cwd() / "code/harness-v4/score/v1/score.py": "090b-3be3-e85c-207b-4e9d-15d2-8581-0304",
    Path.cwd() / "code/harness-v4/score/v1/aggregate.py": "4cb6-23a9-7004-5788-fcb2-ec01-0904-d03b",
    MAP1: "93c4-fdaa-7c93-32bd-9b86-4a6b-060e-19b2",
    MAP2: "ff8b-3714-6bb4-5297-de6b-01b7-cb20-6eba",
    MCROOT / "MANIFEST.tsv": "2445-9bcf-b7c9-d841-8a0c-44c9-4bb7-c3af",
    MCROOT / "REWRITES.json": "10a2-b6b3-235a-e3e2-1000-603d-0f29-90f3",
}

S0_MANIFEST_DEFAULT = Path.cwd() / "code/harness-v4/not-bundled/S0-MANIFEST.json"
EOUT_CSV_DEFAULT = Path.cwd() / "code/harness-v4/not-bundled/MANIFEST-input.csv"
S0_MD5 = "30f0-f558-24e5-f935-2d56-fc1d-483c-5f17"
S0_SHA256 = "a415-6490-b5a3-968e-5452-5deb-44f2-29ed-8863-bc2b-7e59-8cbe-a56d-b083-13d7-0745"
S0_SCHEMA = "iniad-02-s0-split/1"

SEAL_PINS = {"ein_input": "ec38-174a-300e-abb0-56a6-bd9f-4fda-ae09",
             "ein_answers": "a40a-0fc3-ec75-f1f0-2e45-0cec-a68c-4227",
             "ein_manifest": "3f64-bdbe-65a8-28a8-fc5f-d4dd-f827-5821"}
RUN5 = Path.cwd() / "code/harness-v4/not-bundled/out"
EOUT_C_HEAD = "b5b4a733"
PY_VERSION = "3.13.18"
CUTOFF = datetime.datetime(2026, 11, 30, 6, 0, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=9)))

RC_INPUT, RC_OUTSIDE, RC_STEP, RC_ANOM, RC_CUTOFF, RC_EOUT = 2, 4, 5, 6, 7, 9
V_SET = "VAL"
LISTS = {"in": "VAL-in の塊の id", "out": "VAL-out の塊の id", "all": "VAL の塊の id（VAL-in＋VAL-out）"}
S53_KEYS = ("answered", "all", "noterr")

class Stop(Exception):
    def __init__(self, msg: str, rc: int = RC_INPUT):
        super().__init__(msg)
        self.rc = rc

_U = os.environ.get("USER") or Path.home().name

def mask(s: str) -> str:
    s = s.replace(str(Path.home()), "~")
    return re.sub(r"\d{7,}", lambda m: "_".join(m.group(0)[i:i + 4] for i in range(0, len(m.group(0)), 4)), s)

def say(*a) -> None:
    print(mask(" ".join(str(x) for x in a)), flush=True)

def md5f(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def sha256f(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def dash4(h: str) -> str:
    return "-".join(h[i:i + 4] for i in range(0, len(h), 4))

def read_jsonl(p) -> list[dict]:
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]

def write_jsonl(p: Path, items) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in items), encoding="utf-8")

def chunk_of(r: dict) -> str | None:
    ""
    return (r.get("spec") or {}).get("chunk_id") or (r.get("syn") or {}).get("chunk_id") or r.get("chunk_id")

def list_sha(ids) -> str:
    return hashlib.sha256("".join(i + "\n" for i in sorted(ids)).encode("utf-8")).hexdigest()

def tools_check() -> list[str]:
    bad = []
    for p, e in TOOLS.items():
        ok = p.is_file() and md5f(p) == e.replace("-", "")
        say(("合 " if ok else "不合 ") + str(p.relative_to(H)))
        if not ok:
            bad.append(str(p.relative_to(H)))
    if MCROOT.is_symlink() or not MCROOT.is_dir():
        say("不合 mc-v1-frozen が dir でないか symlink")
        bad.append("mc-v1-frozen")
        return bad
    listed, nbad = set(), 0
    for ln in (MCROOT / "MANIFEST.tsv").read_text(encoding="utf-8").splitlines()[1:]:
        if not ln.strip():
            continue
        rel, m = ln.split("\t")[:2]
        listed.add(rel)
        q = MCROOT / "repos" / rel if not (MCROOT / rel).exists() and (MCROOT / "repos" / rel).exists() else MCROOT / rel
        if not q.is_file() or md5f(q) != m.replace("-", ""):
            nbad += 1
    extra = []
    for dp, dn, fn in os.walk(MCROOT):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fn:
            rel = os.path.relpath(os.path.join(dp, f), MCROOT)
            if rel in ("MANIFEST.tsv", "REWRITES.json"):
                continue
            r2 = rel[len("repos/"):] if rel.startswith("repos/") else rel
            if rel not in listed and r2 not in listed:
                extra.append(rel)
    say(f"mc-v1-frozen: 目録 {len(listed)} 行・md5 不合 {nbad}・目録の外 {len(extra)}")
    if nbad or extra:
        bad.append("mc-v1-frozen の目録")
    return bad

def eout_ids_csv(p: Path) -> list[str]:
    with open(p, encoding="utf-8", newline="") as f:
        return [r["chunk_id"] for r in csv.DictReader(f)]

def load_manifest(path: Path, csv_path: Path, synth: bool) -> dict:
    ""
    if not synth:
        if md5f(path) != S0_MD5.replace("-", "") or sha256f(path) != S0_SHA256.replace("-", ""):
            raise Stop("S0 の manifest の md5 か SHA-256 が登録の値と違う（族 V は作らない）")
    m = json.loads(path.read_text(encoding="utf-8"))
    if m.get("schema") != S0_SCHEMA:
        raise Stop(f"manifest の schema が {S0_SCHEMA} でない")
    sides = Counter(e["side"] for e in m["ein"])
    if set(sides) - {"DEV", "VAL"}:
        raise Stop("manifest の ein の side に DEV・VAL 以外が在る")
    vin = [e["chunk_id"] for e in m["ein"] if e["side"] == "VAL"]
    dev = [e["chunk_id"] for e in m["ein"] if e["side"] == "DEV"]
    vout = eout_ids_csv(csv_path)
    if len(set(vin)) != len(vin) or len(set(vout)) != len(vout) or set(vin) & set(vout):
        raise Stop("VAL の塊の id が重なる（VAL-in・VAL-out）")
    c = m["counts"]
    if (len(vin), len(vout), len(vin) + len(vout)) != (c["VAL-in"]["chunks"], c["VAL-out"]["chunks"], c["VAL"]["chunks"]):
        raise Stop("VAL の塊の数が manifest の counts と違う")
    for key, ids in (("in", vin), ("out", vout), ("all", vin + vout)):
        if list_sha(ids) != m["lists_sha256"][LISTS[key]].replace("-", ""):
            raise Stop(f"一覧の SHA-256 が manifest と違う: {LISTS[key]}")
    say(f"manifest 合: VAL-in {len(vin)}・VAL-out {len(vout)}・VAL {len(vin) + len(vout)}・DEV の E-in {len(dev)}"
        f"・一覧の SHA-256 3 つ合・{'（合成の試し＝登録の md5 は照らさない）' if synth else '登録の md5・SHA-256 合'}")
    return {"val_in": set(vin), "val_out": set(vout), "dev_in": set(dev), "md5": md5f(path), "sha256": sha256f(path)}

def cat_jsonl(parts, out: Path) -> dict:
    ""
    out.parent.mkdir(parents=True, exist_ok=True)
    n, outside, seen = 0, 0, set()
    with open(out, "w", encoding="utf-8") as w:
        for p, allow in parts:
            for r in read_jsonl(p):
                cid = chunk_of(r)
                if cid not in allow:
                    outside += 1
                    continue
                seen.add(cid)
                w.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
                n += 1
    if outside:
        raise Stop(f"VAL の外（その部分の塊でない）の行が {outside} 在る: {out.name}", RC_OUTSIDE)
    return {"rows": n, "chunks": len(seen)}

def check_llm(paths, allow: set, label: str) -> int:
    seen, outside = set(), 0
    for p in paths:
        for r in read_jsonl(p):
            cid = chunk_of(r)
            if cid in allow:
                seen.add(cid)
            else:
                outside += 1
    if outside:
        raise Stop(f"LLM の記録に VAL の外（その部分の塊でない）が {outside}: {label}", RC_OUTSIDE)
    return len(seen)

def pick(arms: list[dict], name: str) -> dict:
    hit = [x for x in arms if x.get("name") == name]
    if len(hit) != 1:
        raise Stop(f"arms.json に腕 {name} が {len(hit)} 本（1 本でなければ止める）")
    return hit[0]

def build_pair(key: str, pj: dict, man: dict, rd: Path) -> tuple[dict, dict, dict]:
    ""
    tag = pj["tag"]
    arms = json.loads(Path(pj["v2_arms"]).read_text(encoding="utf-8"))
    ai, ao = pick(arms, pj["v2_in"]), pick(arms, pj["v2_out"])
    for a in (ai, ao):
        if a.get("kind") != "allin" or a.get("suspect_rule") != "answered" or a.get("unreadable_rule") != "llm_zero":
            raise Stop(f"{key}: 腕 {a.get('name')} は allin・answered・llm_zero でない（主の数え方）")
    fields = ("model", "arm", "prompt", "think", "lora")
    if [ai.get(k) for k in fields] != [ao.get(k) for k in fields]:
        raise Stop(f"{key}: in と out の腕で条件の欄（{'・'.join(fields)}）が違う（1 本に合わせられない）")
    if ai.get("arm") == pj["v3_arm_label"]:
        raise Stop(f"{key}: v3 の arm の値が v2 と同じ（c0 は同じ条件で同じ塊の記録 2 本で止まる）")
    for a in (ai, ao):
        if any(k not in (a.get("s53_files") or {}) for k in S53_KEYS):
            raise Stop(f"{key}: 腕 {a.get('name')} の s53_files に {S53_KEYS} が揃わない")
    if bool(ai.get("suspects")) != bool(ao.get("suspects")):
        raise Stop(f"{key}: suspects が in と out で片方だけ")
    runs = list(ai["llm_runs"]) + list(ao["llm_runs"])
    nl_in = check_llm(ai["llm_runs"], man["val_in"], f"{key} in")
    nl_out = check_llm(ao["llm_runs"], man["val_out"], f"{key} out")
    d = rd / "in" / key
    info = {"llm_chunks_in": nl_in, "llm_chunks_out": nl_out}
    ro = cat_jsonl([(ai["r_rule_out"], man["val_in"]), (ao["r_rule_out"], man["val_out"])], d / "R.rule_out.jsonl")
    info["r_rule_out_rows"] = ro["rows"]
    sus_path = None
    if ai.get("suspects"):
        su = cat_jsonl([(ai["suspects"], man["val_in"]), (ao["suspects"], man["val_out"])], d / "R.rule_out.suspect.jsonl")
        sus_path, info["suspect_rows"] = str(d / "R.rule_out.suspect.jsonl"), su["rows"]
    v2f, v3f = {}, {}
    for k in S53_KEYS:
        v2f[k] = str(d / f"v2.s53.{k}.jsonl")
        c2 = cat_jsonl([(ai["s53_files"][k], man["val_in"]), (ao["s53_files"][k], man["val_out"])], Path(v2f[k]))
        v3f[k] = str(d / f"v3.s53.{k}.jsonl")
        for part in ("in", "out"):
            if not Path(pj["v3"][part][k]).is_file():
                raise Stop(f"{key}: v3 の出力が無い: {part}/{k}")
        c3 = cat_jsonl([(pj["v3"]["in"][k], man["val_in"]), (pj["v3"]["out"][k], man["val_out"])], Path(v3f[k]))
        info[f"s53_{k}"] = {"v2_rows": c2["rows"], "v2_chunks": c2["chunks"], "v3_rows": c3["rows"], "v3_chunks": c3["chunks"]}
    common = {"kind": "allin", "suspect_rule": "answered", "unreadable_rule": "llm_zero",
              "r_rule_out": str(d / "R.rule_out.jsonl"), "llm_runs": runs}
    if sus_path:
        common["suspects"] = sus_path
    for k in fields:
        if ai.get(k) is not None:
            common[k] = ai[k]
    a2 = dict(common, name=f"{tag}_V2", s53_files=v2f)
    a3 = dict(common, name=f"{tag}_V3", arm=pj["v3_arm_label"], s53_files=v3f)
    return a2, a3, info

def make_spec(job: dict, have_s: bool, marks: bool) -> dict:
    base = json.loads(SPEC0.read_text(encoding="utf-8"))
    spec = {k: base[k] for k in ("schema", "master_seed", "n_perm", "n_boot", "sensitivity", "n_inner") if k in base}
    if job.get("synthetic") and job.get("spec_override"):
        spec.update({k: v for k, v in job["spec_override"].items() if k in ("n_perm", "n_boot", "n_inner")})
    spec["note"] = (f"{VERSION}・族 V の spec（補い 48-9 の 3）。登録の spec（{dash4(md5f(SPEC0))}）から主の種・回数・感度の指定だけを引き、"
                    "比べを HV1・HV-S（primary・m＝2）にした。primary 以外は感度（点と区間だけ・判定に使わない）と探索（推定）。")
    g = {"set": V_SET, "metric": "comp_f1", "r_versions": ["v2"], "unit_rule": "chunk"}
    comps = [dict(g, id="HV1", family="primary", a="G_V3", b="G_V2", label="G*＋H-v3 ＞ G*＋H-v2（VAL の全部・同じ LLM の出力の上の対）"),
             dict(g, id="HV-S", family="primary", a="S_V3", b="S_V2", label="Sonnet＋H-v3 ＞ Sonnet＋H-v2（VAL の全部・同じ LLM の出力の上の対）")]
    if marks:
        comps.append(dict(g, id="HV1-ii", family="sensitivity", a="G_V3", b="G_V2", chunks_where={"val_marked": [False]},
                          label="(ii) 印の付いた塊を外す（点と区間だけ）"))
    if job.get("explore"):
        for key, a, b in (("HV1", "G_V3", "G_V2"), ("HV-S", "S_V3", "S_V2")):
            for part in ("in", "out"):
                comps.append(dict(g, id=f"E-{key}-{part}", family="estimate", a=a, b=b, chunks_where={"val_part": [part]},
                                  label=f"探索 ④ {key} の {part}"))
        comps.append(dict(g, id="E-G3-S3", family="estimate", a="G_V3", b="S_V3", label="探索 ① 同じハーネス（v3）でのモデルの差"))
    spec["comparisons"] = comps
    spec["claims"] = []
    return spec

FAM_KEYS = ("01_public_facility", "02_cultural_property", "03_evacuation_space", "04_population", "05_preschool", "06_open_data_list",
            "07_public_wireless_lan", "08_aed", "09_care_service", "10_hospital", "11_tourism", "12_event", "13_public_toilet", "14_fire_hydrant",
            "15_food_business", "16-1_school_lunch_metadata", "16-2_school_lunch", "17-1_school_district_metadata", "17-2_school_district",
            "22_support_system", "23_emergency_radio", "24_educational_institution", "25_car_park", "26_bicycle_parking", "27_polling_place",
            "28_garbage_separation", "29_baby_station", "30_garbage_collection_place", "31_tourist_attraction")

def fam_key(f: str) -> str:
    if f in FAM_KEYS:
        return f
    m = re.search(r"(\d+(?:-\d+)?)$", f or "")
    hit = [k for k in FAM_KEYS if m and k.split("_")[0] == m.group(1)]
    return hit[0] if len(hit) == 1 else ""

def shim_eout(eout_c: list[dict], eout_a: list[dict], rows_out: list[dict], O: Path, hints: str = "mapped") -> dict:
    ""
    idmap, chunks = {}, []
    for c in eout_c:
        sha = hashlib.sha256(("cw630-shim|" + c["chunk_id"]).encode("utf-8")).hexdigest()
        new = f"Tp-{sha[:12]}-00"
        idmap[c["chunk_id"]] = new
        chunks.append({"schema": "syn-chunk/2", "set": "Tp", "chunk_id": new, "base_id": f"{c['lg_code']}_{sha[:12]}", "base_sha256": sha,
                       "lg_code": c["lg_code"], "family": "" if hints == "blank" else fam_key(c["family"]), "book": c.get("book", ""), "origin": "viol0", "row_start": 1,
                       "row_nos": c["row_nos"], "columns": c["columns"], "rows": c["rows"], "n_errors": c["n_errors"], "n_decoys": c["n_decoys"],
                       "seed": 1, "generator_md5": "0" * 32, "catalog_md5": "1" * 32, "excluded_cells": [], "missing_items": [],
                       "dropped_columns": [], "selection": "primary", "partition": "unseen", "block": None})
    write_jsonl(O / "shim-eout-chunks.jsonl", chunks)
    write_jsonl(O / "shim-eout-answers.jsonl", [{"chunk_id": idmap[a["chunk_id"]], "row": a["row"], "column": a["column"], "original": a["original"]} for a in eout_a])
    write_jsonl(O / "shim-rows-val-out.jsonl", [dict(r, chunk_id=idmap[r["chunk_id"]]) for r in rows_out])
    return idmap

FLOOR_V = 7

def floor_note(resp: Path, out: Path) -> None:
    ""
    R = json.loads(resp.read_text(encoding="utf-8"))["results"]
    prim = {k: v for k, v in R.items() if v.get("family") == "primary"}
    rec, adj = {}, {}
    for k, v in prim.items():
        km = v.get("k_min")
        ok7 = isinstance(km, int) and km >= FLOOR_V
        p = v.get("p_in")
        adj[k] = p if (ok7 and isinstance(p, float)) else 1.0
        rec[k] = {"k_min": km, "floor7_ok": ok7, "c0_floor_label": v.get("floor"), "c0_tag": v.get("tag"), "c0_reject": v.get("reject"),
                  "c0_p_in": p}
    run_, m = 0.0, len(adj)
    for i, (k, p) in enumerate(sorted(adj.items(), key=lambda kv: (kv[1], kv[0]))):
        run_ = max(run_, min(1.0, (m - i) * p))
        rec[k].update(p_for_holm=p, p_adj_floor7=run_, reject_floor7=bool(run_ <= 0.05 + 1e-12))
    note = {"m": m, "floor_k": FLOOR_V, "per": rec,
            "note": "c0 は床の札を k＜9（m＝7 の値）で付け、p を 1 に直さない。登録（48-9 の 3・5 の 5）は族 V で k＜7 の比べを p＝1 で族に残す。"
                    "reject_floor7 が c0_reject と違う時は登録の字（この表）が先。点・区間・p の値は c0 の res-val.json から読む。"}
    out.write_text(json.dumps(note, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for k, r in rec.items():
        say(f"床 {k}: k_min {r['k_min']}・族 V の床（k≧7）{'届く' if r['floor7_ok'] else '届かない'}・c0 の札 {r['c0_floor_label'] or 'なし'}"
            f"・c0 の reject {r['c0_reject']}・床で直した Holm の reject {r['reject_floor7']}")

def sub(cmd: list[str], log: Path, what: str, rc_ok=(0,)) -> int:
    with open(log, "w", encoding="utf-8") as f:
        p = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, text=True)
    say(f"{what} rc={p.returncode}")
    if p.returncode not in rc_ok:
        raise Stop(f"{what} が rc {p.returncode}（log: {log.name}）", RC_STEP)
    return p.returncode

def pin(path: Path, expect: str, what: str, synth: bool) -> None:
    if synth:
        return
    if md5f(path) != expect.replace("-", ""):
        raise Stop(f"{what} の md5 が登録の値と違う")

def expand(v):
    ""
    if isinstance(v, str) and v.startswith("~/"):
        return str(Path.home() / v[2:])
    if isinstance(v, list):
        return [expand(x) for x in v]
    if isinstance(v, dict):
        return {k: expand(x) for k, x in v.items()}
    return v

def run(jobp: Path, rd: Path, synth: bool) -> int:
    job = expand(json.loads(jobp.read_text(encoding="utf-8")))
    if job.get("schema") != "cw630-val-job/1":
        raise Stop("job の schema は cw630-val-job/1")
    if bool(job.get("synthetic")) != synth:
        raise Stop("job の synthetic と --synth が合わない（合成の job は --synth・実物の job は付けない）")
    if rd.exists():
        raise Stop("run dir が在る（新しい名で）")
    if sys.version_info[:3] != tuple(int(x) for x in PY_VERSION.split(".")):
        raise Stop(f"python の版が {PY_VERSION} でない")
    say(f"== {VERSION} 開始 {datetime.datetime.now().strftime('%F %T')}（JST の実行環境の時計）load1 {os.getloadavg()[0]:.2f}" + ("・合成の試し" if synth else ""))
    bad = tools_check()
    if bad:
        raise Stop("登録の md5 が合わない: " + "・".join(bad))
    rd.mkdir(parents=True)
    (rd / "in").mkdir()
    (rd / "out").mkdir()
    if synth:
        (rd / "SYNTHETIC").write_text("合成の塊の試し（本物の VAL の出力ではない）\n", encoding="utf-8")
    O, Iv = rd / "out", rd / "in"

    man = load_manifest(Path(job["manifest"]), Path(job["eout_manifest_csv"]), synth)
    vids = man["val_in"] | man["val_out"]

    ein, eo = job["ein"], job["eout"]
    for k, role in (("input", "ein_input"), ("answers", "ein_answers"), ("manifest", "ein_manifest")):
        pin(Path(ein[k]), SEAL_PINS[role], f"E-in の {k}", synth)
    sub([sys.executable, "-I", "-B", str(C0), "ein-adapt", "--chunks", ein["input"], "--answers", ein["answers"], "--manifest", ein["manifest"],
         "--out-chunks", str(O / "ein-c.jsonl"), "--out-answers", str(O / "ein-a.jsonl")], O / "ein-adapt.log", "ein-adapt")
    sub([sys.executable, "-I", "-B", str(C0), "eout-adapt", "--input-dir", str(Path(eo["merged"]) / "input"),
         "--answer-dir", str(Path(eo["merged"]) / "answer"), "--out-chunks", str(O / "eout-c.jsonl"),
         "--out-answers", str(O / "eout-a.jsonl"), "--eout-meta", "main"], O / "eout-adapt.log", "eout-adapt")
    if not synth:
        for nm in ("ein-c", "ein-a", "eout-c", "eout-a"):
            if md5f(O / f"{nm}.jsonl") != md5f(RUN5 / f"{nm}.jsonl"):
                raise Stop(f"{nm}.jsonl が sc47 の run5 の出力と違う（同じ封から同じ adapt のはず）")
        if md5f(O / "eout-c.jsonl")[:8] != EOUT_C_HEAD:
            raise Stop("eout-c の md5 が qs539 の pin と違う")
        say("adapt の出力 4 本が sc47 の run5 とバイトで同じ・eout-c の pin 合")
        xin = Path.cwd() / "code/harness-v4/not-bundled/input"
        if subprocess.run(["diff", "-rq", str(Path(eo["merged"]) / "input/chunks"), str(xin / "chunks")], capture_output=True).returncode != 0:
            raise Stop("E-out の入力の塊が X の入力（eout-input-r1）と違う")
        if subprocess.run(["cmp", "-s", str(next(Path(eo["merged"]).glob("input/MANIFEST-input-*.csv"))), str(xin / "MANIFEST-input.csv")]).returncode != 0:
            raise Stop("E-out の入力の目録が X の入力の目録と違う")
        say("E-out の入力の塊・目録が X の入力（eout-input-r1）と同じ")
    ein_c, ein_a = read_jsonl(O / "ein-c.jsonl"), read_jsonl(O / "ein-a.jsonl")
    tp_c, tp_a = read_jsonl(ein["input"]), read_jsonl(ein["answers"])
    eout_c, eout_a = read_jsonl(O / "eout-c.jsonl"), read_jsonl(O / "eout-a.jsonl")

    if {c["chunk_id"] for c in ein_c if c["chunk_id"] in man["val_in"]} != man["val_in"]:
        raise Stop("E-in の塊に manifest の VAL-in が揃わない")
    if {c["chunk_id"] for c in eout_c} != man["val_out"]:
        raise Stop("E-out の塊の id が manifest（E-out の入力の目録）の VAL-out と違う")
    vin_c = [c for c in ein_c if c["chunk_id"] in man["val_in"]]
    vin_tp_c = [c for c in tp_c if c["chunk_id"] in man["val_in"]]
    vin_tp_a = [a for a in tp_a if a["chunk_id"] in man["val_in"]]
    lg_in, lg_out = {c["lg_code"] for c in vin_c}, {c["lg_code"] for c in eout_c}
    if lg_in & lg_out:
        raise Stop("VAL-in と VAL-out に同じ団体が在る（団体を合わせた 1 つの検定にできない）")
    cmp_in = {c["chunk_id"]: [c.get(k) for k in ("row_nos", "columns", "rows")] for c in vin_c}
    if any(cmp_in.get(c["chunk_id"]) != [c.get(k) for k in ("row_nos", "columns", "rows")] for c in vin_tp_c) or len(vin_tp_c) != len(vin_c):
        raise Stop("E-in の封の塊と ein-adapt の後の塊でセルが違う")
    marks = set()
    if job.get("marks"):
        for ln in Path(job["marks"]).read_text(encoding="utf-8").splitlines():
            t = ln.strip()
            if t and not t.startswith("#"):
                marks.add(t)
        if marks - vids:
            raise Stop("印の file に VAL の外の塊の id が在る", RC_OUTSIDE)
    chunks = [dict(c, set=V_SET, set_in_adapt=c["set"], val_part="in", val_marked=c["chunk_id"] in marks) for c in vin_c] + \
             [dict(c, set=V_SET, set_in_adapt=c["set"], val_part="out", val_marked=c["chunk_id"] in marks) for c in eout_c]
    answers = [dict(a, set=V_SET) for a in ein_a if a["chunk_id"] in man["val_in"]] + [dict(a, set=V_SET) for a in eout_a]
    write_jsonl(O / "val-chunks.jsonl", chunks)
    write_jsonl(O / "val-answers.jsonl", answers)
    write_jsonl(O / "val-in-Tp-input.jsonl", vin_tp_c)
    write_jsonl(O / "val-in-Tp-answers.jsonl", vin_tp_a)
    say(f"絞り: 塊 {len(chunks)}（in {len(vin_c)}・out {len(eout_c)}）・答え {len(answers)}・団体 in {len(lg_in)}・out {len(lg_out)}"
        f"・印 {len(marks)}・set は {V_SET} に揃えた（元の set は set_in_adapt）")

    pairs = job["pairs"]
    if "HV1" not in pairs:
        raise Stop("job に HV1 が無い")
    if "HV-S" not in pairs:
        if job.get("hvs_absent_at_cutoff") is not True:
            raise Stop("job に HV-S が無い（無くてよいのは打ち切りの後に hvs_absent_at_cutoff が true の時だけ・補い 48-9 の 5 の 5）", RC_CUTOFF)
        if not synth and datetime.datetime.now(datetime.timezone.utc) < CUTOFF:
            raise Stop("HV-S が無いまま打ち切り（11-30 06:00）の前に数えない（HV1 だけ先に判定しない・48-9 の 4）", RC_CUTOFF)
        say("HV-S の腕なし（打ち切りの後）＝比べは p＝1 で族に残る（m は 2 のまま）")
    arm_list, info = [], {}
    for key in ("HV1", "HV-S"):
        if key in pairs:
            a2, a3, inf = build_pair(key, pairs[key], man, rd)
            arm_list += [a2, a3]
            info[key] = inf
            say(f"腕 {key}: {a2['name']}・{a3['name']}（arm {a2.get('arm')}→{a3.get('arm')}）・LLM の塊 in {inf['llm_chunks_in']}・out {inf['llm_chunks_out']}"
                f"・s53 answered v2 {inf['s53_answered']['v2_rows']} 行・v3 {inf['s53_answered']['v3_rows']} 行")
    (Iv / "arms-val.json").write_text(json.dumps(arm_list, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    shown = [str(x) for x in job.get("shown") or []]
    if not shown:
        raise Stop("job の shown（X の chunks-as-shown）が空")
    sub([sys.executable, "-I", "-B", str(C0), "score", "--chunks", str(O / "val-chunks.jsonl"), "--answers", str(O / "val-answers.jsonl"),
         "--arms", str(Iv / "arms-val.json"), "--out", str(O / "rows-val.jsonl"), "--shown", *shown], O / "score.log", "score")
    meta = json.loads(Path(str(O / "rows-val.jsonl") + ".meta.json").read_text(encoding="utf-8"))
    anomalies = 0
    for nm, t in meta["read_tally_by_arm"].items():
        an = t.get("anomaly_unknown_source", 0) + t.get("anomaly_R_row_missing_in_s53", 0)
        anomalies += an
        say(f"腕 {nm}: 本 {t.get('runs', 0)}・読めない {t.get('unreadable', 0)}・出どころ不明 {t.get('anomaly_unknown_source', 0)}"
            f"・R の行が s53 に無い {t.get('anomaly_R_row_missing_in_s53', 0)}・疑いを落とした（none）{t.get('suspect_dropped_none', 0)}"
            f"・s53 の数え方の食い違い {t.get('s53_mode_mismatch', 0)}")
    if anomalies:
        raise Stop(f"腕の出どころの食い違い（anomaly）が {anomalies}・数えを止める（c0 の rows は {O.name}/ に残す）", RC_ANOM)
    rows = read_jsonl(O / "rows-val.jsonl")

    roles: dict[str, str] = {}
    for r in rows:
        nm, cd = r.get("arm_name"), r.get("cond")
        if nm is None or cd is None:
            continue
        if roles.setdefault(nm, cd) != cd:
            raise Stop(f"腕 {nm} の条件の鍵が 2 つ")
    if len(set(roles.values())) != len(roles):
        raise Stop("別々の腕が同じ条件の鍵を持つ（v2 と v3 の arm の値が同じ等）")
    (O / "roles-val.json").write_text(json.dumps(roles, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    say(f"roles: 腕 {len(roles)}・鍵は全部別")

    in_ids = man["val_in"]
    write_jsonl(O / "rows-val-in.jsonl", [r for r in rows if r["chunk_id"] in in_ids])
    write_jsonl(O / "rows-val-out.jsonl", [r for r in rows if r["chunk_id"] not in in_ids])
    sub([sys.executable, "-B", str(MC), "run", "--chunks", str(O / "val-in-Tp-input.jsonl"), "--answers", str(O / "val-in-Tp-answers.jsonl"),
         "--scores", str(O / "rows-val-in.jsonl"), "--out", str(O / "cls-in.jsonl")], O / "mc-in.log", "machine_check in")

    if job.get("eout_classes") != "shim":
        raise Stop("E-out の照らしの分けが作れない（段階2 の schema の外）。job の eout_classes を shim にすれば、schema の欄を足した写しで作る"
                   "（判断が要る・WRAP-META に名乗りを書く）", RC_EOUT)
    idmap = shim_eout(eout_c, eout_a, [r for r in rows if r["chunk_id"] not in in_ids], O)
    sub([sys.executable, "-B", str(MC), "run", "--chunks", str(O / "shim-eout-chunks.jsonl"), "--answers", str(O / "shim-eout-answers.jsonl"),
         "--scores", str(O / "shim-rows-val-out.jsonl"), "--out", str(O / "shim-cls-out.jsonl")], O / "mc-out.log", "machine_check out（写し）")
    back = {v: k for k, v in idmap.items()}
    write_jsonl(O / "cls-out.jsonl", [dict(k, chunk_id=back[k["chunk_id"]]) for k in read_jsonl(O / "shim-cls-out.jsonl")])
    (O / "classes.jsonl").write_text((O / "cls-in.jsonl").read_text(encoding="utf-8") + (O / "cls-out.jsonl").read_text(encoding="utf-8"), encoding="utf-8")

    spec = make_spec(job, "HV-S" in pairs, bool(marks))
    (O / "spec-val.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    say(f"spec: 比べ {len(spec['comparisons'])}（primary 2・m＝2）・spec-val.json md5 {dash4(md5f(O / 'spec-val.json'))}")
    rc = subprocess.run([sys.executable, "-I", "-B", str(C0), "compare", "--rows", str(O / "rows-val.jsonl"), "--chunks", str(O / "val-chunks.jsonl"),
                         "--classes", str(O / "classes.jsonl"), "--spec", str(O / "spec-val.json"), "--roles", str(O / "roles-val.json"),
                         "--p1-map", str(MAP1), str(MAP2), "--out", str(O / "res-val.json"), "--white", str(O / "white-val.tsv")],
                        stdout=open(O / "compare.log", "w", encoding="utf-8"), stderr=subprocess.STDOUT, text=True).returncode
    say(f"compare rc={rc}")
    if rc == 0:
        floor_note(O / "res-val.json", O / "FLOOR-V.json")

    wrap = {"version": VERSION, "synthetic": synth, "job_md5": md5f(jobp), "wrap_md5": md5f(Path(__file__).resolve()),
            "c0_md5": md5f(C0), "spec0_md5": md5f(SPEC0), "spec_val_md5": md5f(O / "spec-val.json"),
            "manifest_md5": man["md5"], "manifest_sha256": man["sha256"], "arms": info, "marks": len(marks),
            "when": datetime.datetime.now().strftime("%F %T"), "load1_end": os.getloadavg()[0]}
    (O / "WRAP-META.json").write_text(json.dumps(wrap, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for f in sorted(O.iterdir()):
        if f.is_file():
            say(f"md5 {dash4(md5f(f))[:19]} out/{f.name}")
    say(f"== 終わり {datetime.datetime.now().strftime('%T')}")
    return rc

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="cw630 族 V の採点の薄い包み")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("tools-check")
    m = sp.add_parser("manifest-check")
    m.add_argument("manifest", nargs="?", type=Path, default=S0_MANIFEST_DEFAULT)
    m.add_argument("csv", nargs="?", type=Path, default=EOUT_CSV_DEFAULT)
    k = sp.add_parser("mkspec")
    k.add_argument("job", type=Path)
    k.add_argument("out", type=Path)
    r = sp.add_parser("run")
    r.add_argument("job", type=Path)
    r.add_argument("run_dir", type=Path)
    r.add_argument("--synth", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "tools-check":
            bad = tools_check()
            say("rc", 1 if bad else 0)
            return 1 if bad else 0
        if a.cmd == "manifest-check":
            load_manifest(a.manifest, a.csv, synth=False)
            return 0
        if a.cmd == "mkspec":
            job = expand(json.loads(a.job.read_text(encoding="utf-8")))
            sp_ = make_spec(job, "HV-S" in job["pairs"], bool(job.get("marks")))
            a.out.write_text(json.dumps(sp_, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            say(f"spec md5 {dash4(md5f(a.out))}")
            return 0
        return run(a.job, a.run_dir, a.synth)
    except Stop as e:
        say(f"止めた: {e}")
        return e.rc

if __name__ == "__main__":
    sys.exit(main())
