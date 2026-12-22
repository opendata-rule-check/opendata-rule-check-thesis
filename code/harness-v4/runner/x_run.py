#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

VERSION = "rx279-x/0.5"
SCHEMA_ARMS = "rx249-x-arms/1"
SCHEMA_PLAN = "rx249-x-plan/1"
JST = dt.timezone(dt.timedelta(hours=9))
OUTCOMES = ("ok", "length", "timeout", "error")
MODEL_SIDE = ("ok", "length", "timeout")
SHOWN_KEYS = ("set", "chunk_id", "lg_code", "row_nos", "columns", "rows", "block")
SEVEN = re.compile(r"\d{7,}")
RC_OK, RC_ARG, RC_INPUT, RC_RUNNER, RC_STOP, RC_CUTOFF, RC_HOLD, RC_PAUSE, RC_MC, RC_TOOL = 0, 2, 4, 8, 9, 12, 20, 21, 30, 31
RC_LOCK, RC_CANARY, RC_QUOTA, RC_CLOSURE = 11, 32, 23, 33
HERE = Path(__file__).resolve().parent

SEALED_ROOTS = (Path.cwd() / "code/harness-v4/not-bundled/dir", Path.cwd() / "code/harness-v4/not-bundled/dir")

class Stop(Exception):
    def __init__(self, rc: int, msg: str):
        super().__init__(msg)
        self.rc = rc

def now() -> dt.datetime:
    return dt.datetime.now(JST)

def stamp(t: dt.datetime | None = None) -> str:
    return (t or now()).strftime("%m-%d %H:%M:%S")

def parse_time(s: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=JST)

def md5_bytes(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()

def file_hashes(p: Path) -> tuple[str, str]:
    m, s = hashlib.md5(), hashlib.sha256()
    with open(p, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            m.update(blk)
            s.update(blk)
    return m.hexdigest(), s.hexdigest()

def head12(h: str) -> str:
    ""
    h = h.replace("-", "")[:12]
    return "-".join(h[i:i + 4] for i in range(0, len(h), 4))

def grouped(h: str) -> str:
    h = h.replace("-", "")
    return "-".join(h[i:i + 4] for i in range(0, len(h), 4))

def dumps(d) -> str:
    return json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]

def append_jsonl(p: Path, rec: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())

class Masker:
    ""
    def __init__(self):
        self.n = 0

    def __call__(self, s: str) -> str:
        out, k = SEVEN.subn("[7桁以上]", s)
        self.n += k
        return out

MASK = Masker()

def say(msg: str) -> None:
    print(MASK(msg), flush=True)

def log_line(p: Path, rec: dict) -> None:
    ""
    p.parent.mkdir(parents=True, exist_ok=True)
    line = MASK(json.dumps(rec, ensure_ascii=False, sort_keys=True))
    with open(p, "a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()
        os.fsync(f.fileno())

def swapouts() -> int:
    ""
    out = subprocess.run(["/usr/bin/vm_stat"], capture_output=True, text=True, check=True).stdout
    for ln in out.splitlines():
        if ln.startswith("Swapouts:"):
            return int(ln.split(":")[1].strip().rstrip("."))
    raise Stop(RC_INPUT, "vm_stat に Swapouts の行が無い")

def load1() -> float:
    out = subprocess.run(["/usr/sbin/sysctl", "-n", "vm.loadavg"], capture_output=True, text=True, check=True).stdout
    return float(out.strip().strip("{}").split()[0])

def parse_obj(content: str):
    t = content.rsplit("</think>", 1)[-1].strip()
    s, e = t.find("{"), t.rfind("}")
    if s == -1 or e <= s:
        return None
    try:
        return json.loads(t[s:e + 1])
    except json.JSONDecodeError:
        return None

def readable(content) -> bool:
    if not isinstance(content, str):
        return False
    o = parse_obj(content)
    return isinstance(o, dict) and isinstance(o.get("findings"), list)

def settle(lines: list[dict]) -> tuple[bool, int, int]:
    ""
    model_n = err_n = 0
    for x in lines:
        if x.get("contaminated") or x.get("outcome") == "error":
            err_n += 1
            continue
        if x.get("outcome") in MODEL_SIDE:
            model_n += 1
            if x["outcome"] == "ok" and readable(x.get("content")):
                return True, model_n, err_n
    return model_n >= 2, model_n, err_n

def seed_str(main_hex: str) -> str:
    h = main_hex.replace("-", "").lower()
    if h.startswith("0x"):
        h = h[2:]
    if not re.fullmatch(r"[0-9a-f]{16}", h):
        raise Stop(RC_ARG, "主の種は 16 進 16 字（「-」は除いて読む）")
    return h

def rng_for(main_hex: str, tag: str, stage: str, ident: str) -> random.Random:
    ""
    s = f"{seed_str(main_hex)}|{tag}|{stage}|{ident}"
    return random.Random(int(hashlib.sha256(s.encode("utf-8")).hexdigest(), 16))

def arm_order(main_hex: str, stage: str, chunk_id: str, fixed: list[str]) -> list[str]:
    xs = list(fixed)
    rng_for(main_hex, "arm-order", stage, chunk_id).shuffle(xs)
    return xs

def chunk_order(main_hex: str, stage: str, set_name: str, block, ids: list[str]) -> list[str]:
    ""
    xs = sorted(ids)
    rng_for(main_hex, "chunk-order", stage, f"{set_name}|{block}").shuffle(xs)
    return xs

def shown(d: dict) -> dict:
    return {k: d.get(k) for k in SHOWN_KEYS}

def load_ein(p: Path) -> list[dict]:
    xs = read_jsonl(p)
    for x in xs:
        for k in ("chunk_id", "row_nos", "columns", "rows"):
            if k not in x:
                raise Stop(RC_INPUT, f"E-in の塊に欄 {k} が無い")
        if len(x["rows"]) != len(x["row_nos"]) or any(len(r) != len(x["columns"]) for r in x["rows"]):
            raise Stop(RC_INPUT, "E-in の塊の行・列の数がそろわない")
    if len({x["chunk_id"] for x in xs}) != len(xs):
        raise Stop(RC_INPUT, "E-in の塊の id が重なる")
    return xs

def load_eout(input_dir: Path, check_manifest: bool = True) -> list[dict]:
    ""
    man = {}
    mp = input_dir / "MANIFEST-input.csv"
    if check_manifest:
        if not mp.exists():
            raise Stop(RC_INPUT, "E-out の MANIFEST-input.csv が無い")
        with open(mp, encoding="utf-8", newline="") as f:
            man = {r["chunk_id"]: r for r in csv.DictReader(f)}
    files = sorted((input_dir / "chunks").glob("*.csv"))
    if not files:
        raise Stop(RC_INPUT, "E-out の input/chunks に csv が無い")
    out = []
    for fp in files:
        cid = fp.stem
        if check_manifest:
            m = man.get(cid)
            if m is None:
                raise Stop(RC_INPUT, "E-out の塊が MANIFEST-input.csv に無い")
            md5, sha = file_hashes(fp)
            if md5 != m["md5"] or sha != m["sha256"]:
                raise Stop(RC_INPUT, "E-out の塊の md5・SHA-256 が MANIFEST-input.csv と違う（予備の持ち手の判じへ）")
        if fp.read_bytes()[:3] == b"\xef\xbb\xbf":
            raise Stop(RC_INPUT, "E-out の塊の csv に BOM が在る（回さない・予備の持ち手の判じへ）")
        with open(fp, encoding="utf-8", newline="") as f:
            rd = list(csv.reader(f))
        if not rd:
            raise Stop(RC_INPUT, "E-out の塊の csv が空")
        hdr, body = rd[0], rd[1:]
        if not body or any(len(r) != len(hdr) for r in body):
            raise Stop(RC_INPUT, "E-out の塊の列の数がそろわない（予備の持ち手の判じへ）")
        out.append({"set": "Eout", "chunk_id": cid, "lg_code": "", "row_nos": list(range(1, len(body) + 1)),
                    "columns": hdr, "rows": body, "block": 0})
    if check_manifest and set(man) != {x["chunk_id"] for x in out}:
        raise Stop(RC_INPUT, "MANIFEST-input.csv と input/chunks の塊がそろわない")
    return out

def to_tool(x: dict) -> dict:
    ""
    if x.get("set") != "Eout":
        return x
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import x_eout_patch
    return x_eout_patch.tool_form(x)

def no_manifest_refusal(p: Path, arms_doc: dict) -> str | None:
    ""
    rp = p.expanduser().resolve()
    for root in SEALED_ROOTS:
        try:
            rp.relative_to(root.resolve())
            return "封の置き場の下の入力"
        except ValueError:
            pass
    if (rp / "MANIFEST-input.csv").exists():
        return "MANIFEST-input.csv が在る（目録で照らす）"
    if arms_doc.get("production"):
        return "腕の表が本番（production）"
    return None

def load_arms(p: Path) -> dict:
    d = json.loads(Path(p).read_text(encoding="utf-8"))
    if d.get("schema") != SCHEMA_ARMS:
        raise Stop(RC_INPUT, f"腕の表の schema が {SCHEMA_ARMS} ではない")
    seed_str(d["main_seed_hex"])
    names = [a["name"] for a in d["arms"]]
    pairs = [(a["set"], a["name"]) for a in d["arms"]]
    if len(set(pairs)) != len(pairs):
        raise Stop(RC_INPUT, "同じ組に同じ名の腕が 2 つ（名は組の中で 1 つ。組が違えば同じ名でよい＝C0 では 1 つの腕）")
    keys = [(a["set"], tuple((a.get("syn") or {}).get(k) for k in ("model", "arm", "prompt", "think", "lora")))
            for a in d["arms"] if a.get("gran", "chunk") == "chunk"]
    if len(set(keys)) != len(keys):
        raise Stop(RC_INPUT, "同じ条件の鍵（model|arm|prompt|think|lora）の腕が同じ組に 2 つ（C0 が止まる）")
    for a in d["arms"]:
        if a.get("gran", "chunk") not in ("chunk", "set"):
            raise Stop(RC_INPUT, f"腕 {a['name']}: gran は chunk か set")
        for n in a.get("needs", []):
            if n not in names:
                raise Stop(RC_INPUT, f"腕 {a['name']}: needs の {n} が表に無い")
    return d

def stage_slots(arms_doc: dict, sets: dict[str, list[dict]]) -> list[dict]:
    ""
    main = arms_doc["main_seed_hex"]
    arms = arms_doc["arms"]
    slots = []
    for ent in arms_doc["schedule"]:
        st, sn = ent["stage"], ent["set"]
        if sn not in sets:
            continue
        a_here = [a for a in arms if a["stage"] == st and a["set"] == sn]
        if not a_here:
            continue
        chunks = sets[sn]
        blk = ent.get("block")
        ids = [c["chunk_id"] for c in chunks if blk is None or c.get("block") == blk]
        set_level = [a for a in a_here if a.get("gran") == "set"]
        per_chunk = [a for a in a_here if a.get("gran", "chunk") == "chunk"]
        for a in set_level:
            slots.append({"stage": st, "set": sn, "block": blk, "chunk_id": "*", "arm": a["name"], "key": f"{a['name']}|*{sn}"})
        if not per_chunk or not ids:
            continue
        order_ids = chunk_order(main, st, sn, blk, ids) if ent.get("shuffle_chunks", False) else sorted(ids)
        fixed = [a["name"] for a in per_chunk]
        if ent.get("mode", "chunk-major") == "chunk-major":
            for cid in order_ids:
                names = arm_order(main, st, cid, fixed) if ent.get("shuffle", True) else fixed
                for n in names:
                    slots.append({"stage": st, "set": sn, "block": blk, "chunk_id": cid, "arm": n, "key": f"{n}|{cid}"})
        else:
            for n in fixed:
                for cid in order_ids:
                    slots.append({"stage": st, "set": sn, "block": blk, "chunk_id": cid, "arm": n, "key": f"{n}|{cid}"})
    seen = set()
    for i, s in enumerate(slots):
        if s["key"] in seen:
            raise Stop(RC_INPUT, "計画の key が重なった（schedule に同じ段・組・区画が 2 回）")
        seen.add(s["key"])
        s["pos"] = i
    return slots

def tool_files(arms_doc: dict) -> list[str]:
    fs = {str(Path(__file__).resolve()), str(HERE / "x_eout_patch.py"), str(HERE / "x_fmt_probe.py")}
    for a in arms_doc["arms"]:
        for t in (a.get("exec") or {}).get("tools", []):
            fs.add(str(Path(t).expanduser()))
        for t in (a.get("post") or {}).get("tools", []):
            fs.add(str(Path(t).expanduser()))
    return sorted(fs)

def cmd_plan(a) -> int:
    arms_doc = load_arms(a.arms)
    out = Path(a.out_dir)
    sets: dict[str, list[dict]] = {}
    inputs = {}
    if a.ein:
        sets["Ein"] = load_ein(Path(a.ein))
        inputs["Ein"] = {"kind": "jsonl", "path": str(Path(a.ein).resolve())}
    if a.eout:
        if a.no_manifest:
            why = no_manifest_refusal(Path(a.eout), arms_doc)
            if why:
                raise Stop(RC_ARG, f"--no-manifest は使えない: {why}（試しの偽の束だけ・F-6）")
        sets["Eout"] = load_eout(Path(a.eout), check_manifest=not a.no_manifest)
        inputs["Eout"] = {"kind": "csvdir", "path": str(Path(a.eout).resolve()), "manifest_checked": not a.no_manifest}
    if not sets:
        raise Stop(RC_ARG, "--ein か --eout が要る")
    files = {}
    fmt: dict = {}
    for sn, xs in sets.items():
        p = out / sn / "chunks-as-shown.jsonl"
        if p.exists():
            md5_old = file_hashes(p)[0]
            body = "".join(json.dumps(shown(x), ensure_ascii=False) + "\n" for x in xs)
            if md5_bytes(body.encode("utf-8")) != md5_old:
                raise Stop(RC_INPUT, f"{sn} の chunks-as-shown.jsonl が在り、今の入力から作る物と違う（別の置き場で作る）")
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                for x in xs:
                    f.write(json.dumps(shown(x), ensure_ascii=False) + "\n")
        m, s = file_hashes(p)
        files[sn] = {"path": str(p), "md5": m, "sha256": s, "n": len(xs)}

        cd = out / sn / "chunk-in"
        cd.mkdir(parents=True, exist_ok=True)
        if sn == "Eout":
            allp = out / sn / "chunks-input.jsonl"
            body = "".join(json.dumps(to_tool(x), ensure_ascii=False) + "\n" for x in xs)
            if allp.exists() and allp.read_text(encoding="utf-8") != body:
                raise Stop(RC_INPUT, "chunks-input.jsonl が今の入力と違う（別の置き場で作る）")
            if not allp.exists():
                allp.write_text(body, encoding="utf-8")
            fp = out / sn / "fmt-detected.json"
            if not fp.exists():
                boot = [os.environ["X_BOOT"]] if os.environ.get("X_BOOT") else []
                rc = subprocess.run([arms_doc.get("python", sys.executable), "-I", "-B", *boot, str(HERE / "x_fmt_probe.py"), str(allp),
                                     str(fp)], capture_output=True).returncode
                if rc != 0 or not fp.exists():
                    raise Stop(RC_INPUT, f"様式の判じ（x_fmt_probe）が rc {rc}（E-out の塊が包みの照らしを通らない？）")
            fmt[sn] = json.loads(fp.read_text(encoding="utf-8"))
        for x in xs:
            q = cd / f"{x['chunk_id']}.jsonl"
            body = json.dumps(to_tool(x), ensure_ascii=False) + "\n"
            if q.exists() and q.read_text(encoding="utf-8") != body:
                raise Stop(RC_INPUT, "chunk-in の file が今の入力と違う（別の置き場で作る）")
            if not q.exists():
                q.write_text(body, encoding="utf-8")
    slots = stage_slots(arms_doc, sets)
    tools = {}
    for t in tool_files(arms_doc):
        if not Path(t).exists():
            raise Stop(RC_INPUT, f"道具の file が無い: {Path(t).name}")
        tools[t] = file_hashes(Path(t))[0]
    mc = arms_doc.get("mc") or {}
    plan = {"schema": SCHEMA_PLAN, "version": VERSION, "made_at": now().isoformat(timespec="seconds"),
            "arms_file": str(Path(a.arms).resolve()), "arms_md5": file_hashes(Path(a.arms))[0],
            "main_seed_hex": arms_doc["main_seed_hex"], "inputs": inputs, "shown": files,
            "chunk_index": {sn: {x["chunk_id"]: i + 1 for i, x in enumerate(xs)} for sn, xs in sets.items()},
            "blocks": {sn: {x["chunk_id"]: x.get("block") for x in xs} for sn, xs in sets.items()},
            "tools_md5": tools, "mc": mc, "fmt_detected": fmt, "slots": slots}
    plan["plan_md5"] = md5_bytes(dumps(plan).encode("utf-8"))
    pp = out / "x-plan.json"
    if pp.exists():
        old = json.loads(pp.read_text(encoding="utf-8"))
        if old.get("slots") != slots or old.get("shown") != files:
            raise Stop(RC_INPUT, "x-plan.json が在り、順か見せる塊が違う（別の置き場で作る）")
        say(f"[X] 計画は前と同じ（{len(slots)} 本の枠）。書き直さない")
        return RC_OK
    pp.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    say(f"[X] 計画を書いた: 枠 {len(slots)}・段 {len({s['stage'] for s in slots})}・plan_md5 {head12(plan['plan_md5'])}")
    return RC_OK

def load_plan(out: Path) -> dict:
    pp = out / "x-plan.json"
    if not pp.exists():
        raise Stop(RC_INPUT, "x-plan.json が無い（plan を先に）")
    plan = json.loads(pp.read_text(encoding="utf-8"))
    body = {k: v for k, v in plan.items() if k != "plan_md5"}
    if md5_bytes(dumps(body).encode("utf-8")) != plan.get("plan_md5"):
        raise Stop(RC_INPUT, "x-plan.json の中身が plan_md5 と合わない（手で替えた？）")
    return plan

def verify_mc(mc: dict) -> str | None:
    ""
    if not mc:
        return "腕の表に mc（mc-v1-frozen の dir と目録の hash）が無い"
    dest = Path(mc["dest"]).expanduser()
    if dest.is_symlink() or dest.resolve() != Path(mc.get("dest_frozen", mc["dest"])).expanduser().resolve():
        return "写しの dir が凍結の path に無い（動いた・別の名で指した）"
    man = dest / "MANIFEST.tsv"
    if not man.exists():
        return "目録 MANIFEST.tsv が無い"
    m, s = file_hashes(man)
    if m != mc["manifest_md5"].replace("-", "") or s != mc["manifest_sha256"].replace("-", ""):
        return "目録 MANIFEST.tsv の md5・SHA-256 が凍結の値と違う"
    with open(man, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    if not rows or not {"rel", "md5", "sha256"} <= set(rows[0]):
        return "目録の欄が rel・md5・sha256 ではない"
    listed = set()
    for r in rows:
        fp = dest / r["rel"]
        listed.add(fp.resolve())
        if not fp.is_file():
            return "目録の file が写しの dir に無い"
        fm, fs = file_hashes(fp)
        if fm != r["md5"] or fs != r["sha256"]:
            return "写しの file の md5・SHA-256 が目録と違う"
    allow = {(dest / "MANIFEST.tsv").resolve()}
    rw = dest / "REWRITES.json"
    if rw.exists():
        if file_hashes(rw)[0] != (mc.get("rewrites_md5") or "").replace("-", ""):
            return "REWRITES.json の md5 が凍結の値と違う（か、凍結の値が無い）"
        allow.add(rw.resolve())
    for fp in dest.rglob("*"):
        if fp.is_file() and fp.resolve() not in listed and fp.resolve() not in allow:
            return "目録に無い file が写しの dir に在る"
    if mc.get("k_verify"):
        rc = subprocess.run(mc["k_verify"], capture_output=True, text=True).returncode
        if rc != 0:
            return "K の verify が rc 0 ではない"
    return None

def load_closure(cl: dict | None) -> list[dict] | None:
    ""
    if not cl:
        return None
    p = Path(cl["file"]).expanduser()
    if not p.is_file() or file_hashes(p)[0] != cl["md5"].replace("-", ""):
        raise Stop(RC_CLOSURE, "閉包の目録が無いか、md5 が腕の表の値と違う（回していない）")
    with open(p, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    if not rows or not {"path", "md5", "kind"} <= set(rows[0]):
        raise Stop(RC_CLOSURE, "閉包の目録の欄が path・md5・kind ではない")
    return rows

def verify_closure(rows: list[dict] | None) -> str | None:
    ""
    for r in rows or []:
        p = Path(r["path"]).expanduser()
        if not p.is_file():
            return f"閉包の file が無い: {p.name}"
        if grouped(file_hashes(p)[0]) != r["md5"]:
            return f"閉包の file の md5 が目録と違う: {p.name}（{r['kind']}）"
    return None

def verify_tools(plan: dict) -> str | None:
    for t, h in plan["tools_md5"].items():
        p = Path(t)
        if not p.exists():
            return f"道具の file が無い: {p.name}"
        if file_hashes(p)[0] != h:
            return f"道具の file の md5 が計画と違う: {p.name}"
    return None

def expand(x, env: dict[str, str]):
    if isinstance(x, str):
        for k, v in env.items():
            x = x.replace("{" + k + "}", v)
        return os.path.expanduser(x)
    if isinstance(x, list):
        return [expand(y, env) for y in x]
    if isinstance(x, dict):
        return {k: expand(v, env) for k, v in x.items()}
    return x

def run_stub(arm: dict, chunk: dict, attempt_no: int, workdir: Path) -> list[dict]:
    ""
    st = arm["exec"].get("stub") or {}
    time.sleep(float(st.get("sleep", 0)))
    if st.get("replay"):
        rp = json.loads(Path(st["replay"]).expanduser().read_text(encoding="utf-8"))
        return [{"outcome": "ok", "content": rp[st.get("replay_arm", arm["name"])][chunk["chunk_id"]], "elapsed_sec": 0.01}]
    seq = (st.get("script") or {}).get(chunk["chunk_id"]) or ["ok"]
    oc = seq[min(attempt_no - 1, len(seq) - 1)]
    if oc == "unreadable":
        return [{"outcome": "ok", "content": "<think>…</think>読めない字です", "elapsed_sec": 0.01}]
    if oc in ("length", "timeout", "error"):
        return [{"outcome": oc, "content": "", "elapsed_sec": 0.01}]
    if oc == "crash":
        raise RuntimeError("偽の口が落ちた（試し）")
    fs = []
    for t in (st.get("truth") or {}).get(chunk["chunk_id"], []):
        fs.append({"row": int(t["row"]) + int(st.get("shift", 0)), "column": t["column"], "value": t["value"],
                   "decision": "確定", "candidates": [t["fix"]]})
    body = {"findings": fs}
    if st.get("allin"):
        body = {"r_answers": [], "findings": fs}
    return [{"outcome": "ok", "content": "<think>偽</think>" + json.dumps(body, ensure_ascii=False), "elapsed_sec": 0.01}]

def run_cmd(arm: dict, chunk: dict | None, attempt_no: int, workdir: Path, env_vars: dict[str, str],
            timeout: float) -> tuple[int, list[dict], dict]:
    ""
    ex = arm["exec"]
    argv = expand(ex["argv"], env_vars)
    env = dict(os.environ)
    env.update(expand(ex.get("env") or {}, env_vars))
    workdir.mkdir(parents=True, exist_ok=True)
    with open(workdir / "cmd.stdout", "wb") as so, open(workdir / "cmd.stderr", "wb") as se:
        try:
            rc = subprocess.run(["/usr/bin/nice", "-n", "19", *argv], stdout=so, stderr=se, env=env,
                                timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            return 124, [{"outcome": "error", "content": "", "elapsed_sec": timeout, "extra": {"x_note": "口の時間切れ"}}], {}
    rp = workdir / "result.json"
    if ex.get("result") == "rc-only":
        return rc, [], {}
    if not rp.exists():
        return rc, [{"outcome": "error", "content": "", "elapsed_sec": 0.0, "extra": {"x_note": "result.json が無い"}}], {}
    res = json.loads(rp.read_text(encoding="utf-8"))
    atts = res.get("attempts") or []
    for x in atts:
        if x.get("outcome") not in OUTCOMES:
            raise Stop(RC_INPUT, "実行の口の outcome が ok・length・timeout・error のどれでもない")
    return rc, atts, res.get("info") or {}

class Runner:
    def __init__(self, a):
        self.a = a
        self.out = Path(a.out_dir)
        self.plan = load_plan(self.out)
        self.arms_doc = load_arms(Path(self.plan["arms_file"]))
        if file_hashes(Path(self.plan["arms_file"]))[0] != self.plan["arms_md5"]:
            raise Stop(RC_INPUT, "腕の表が計画の後に替わった")
        self.arms = {(x["set"], x["name"]): x for x in self.arms_doc["arms"]}
        py = self.arms_doc.get("python", sys.executable)
        try:
            pv = subprocess.run([py, "-I", "-c", "import sys;print(sys.version.split()[0])"], capture_output=True,
                                text=True, timeout=60).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pv = "測れない"
        self.py_ver = {"python": py, "python_version": pv}
        self.ledger = self.out / "x-ledger.jsonl"
        self.events = self.out / "x-events.jsonl"
        self.inflight = self.out / "x-inflight.json"

        self.overlay: dict[tuple, list[dict]] = {}
        slots_by_key = {x["key"]: x for x in self.plan["slots"]}
        for of in getattr(a, "overlay", None) or []:
            op = Path(of).expanduser()
            for r in read_jsonl(op):
                sl = slots_by_key.get(r.get("key"))
                if sl is None or not (r.get("x") or {}).get("reinterp") or r.get("contaminated"):
                    raise Stop(RC_INPUT, f"重ねの行が計画の枠に無い・読み替えの札が無い・汚れている: {op.name}")
                self.overlay.setdefault((sl["set"], sl["arm"]), []).append(r)
        self.overlay_md5 = {Path(of).name: grouped(file_hashes(Path(of).expanduser())[0]) for of in (getattr(a, "overlay", None) or [])}

        self.windows = []
        rel = {parse_time(h) for h in (a.released or [])}
        for h in a.hold or []:
            if parse_time(h) not in rel:
                self.windows.append((parse_time(h), None))
        for hf in a.hold_file or []:
            for ln in Path(hf).expanduser().read_text(encoding="utf-8").splitlines():
                tok = ln.split("#", 1)[0].split()
                if not tok or "済み" in tok:
                    continue
                st = parse_time(tok[0])
                en = parse_time(tok[1]) if len(tok) > 1 and tok[1] != "-" else None
                if en is not None and en <= st:
                    raise Stop(RC_ARG, "HOLD の窓の終わりが始めより前")
                if st not in rel:
                    self.windows.append((st, en))
        self.windows.sort(key=lambda w: w[0])
        self.cutoff = parse_time(a.cutoff) if a.cutoff else None
        self.shown = {sn: {x["chunk_id"]: x for x in read_jsonl(Path(f["path"]))} for sn, f in self.plan["shown"].items()}
        if self.arms_doc.get("production") and not self.arms_doc.get("closure"):
            raise Stop(RC_CLOSURE, "本番の腕の表に閉包の目録（closure）が無い")
        self.closure = load_closure(self.arms_doc.get("closure"))

    def ev(self, kind: str, **kw) -> None:
        log_line(self.events, {"t": stamp(), "ev": kind, **kw})

    def runs_path(self, arm: dict) -> Path:
        return self.out / arm["set"] / f"{arm['name']}.runs.jsonl"

    def key_lines(self, arm: dict, key: str) -> list[dict]:
        own = [x for x in read_jsonl(self.runs_path(arm)) if x.get("key") == key]
        ov = [x for x in self.overlay.get((arm["set"], arm["name"]), []) if x.get("key") == key]
        if own and ov:
            raise Stop(RC_INPUT, f"重ねの key が X の runs にも在る（{arm['name']}）")
        return own + ov

    def settled(self, slot: dict) -> bool:
        arm = self.arms[(slot["set"], slot["arm"])]
        if arm.get("gran") == "set":
            return any(x.get("key") == slot["key"] and x.get("rc") == 0 for x in read_jsonl(self.ledger))
        return settle(self.key_lines(arm, slot["key"]))[0]

    def tools_heads(self, arm: dict) -> dict:
        names = [str(Path(__file__).resolve())] + [str(Path(t).expanduser()) for t in (arm.get("exec") or {}).get("tools", [])]
        return {Path(n).name: head12(self.plan["tools_md5"][n]) for n in names if n in self.plan["tools_md5"]}

    def gates(self, slot: dict, arm: dict) -> None:
        if (self.out / "STOP").exists():
            raise Stop(RC_STOP, "STOP の file が在る（改名すれば続きから）")
        guard = dt.timedelta(seconds=float(arm.get("hold_guard_sec", arm.get("max_sec", 1800))))
        t = now()
        if self.cutoff and t + guard > self.cutoff:
            raise Stop(RC_CUTOFF, "打ち切りの時刻の前に 1 本が終わらない見込み（新しい本を始めない）")
        self.hold_check(t, guard)
        if arm.get("machine") == "local":
            for pf in self.a.pause_file or []:
                if Path(pf).expanduser().exists():
                    raise Stop(RC_PAUSE, "一時停止の file が在る（ローカルの腕を始めない）")
        why = verify_mc(self.plan.get("mc") or {})
        if why:
            Path(self.out / "HALT-mc.txt").write_text(f"{stamp()} {why}\n", encoding="utf-8")
            raise Stop(RC_MC, f"mc-v1-frozen: {why}。回さずに止めた")
        want = (self.arms_doc.get("python_version_frozen") or "").strip()
        if want and self.py_version_now() != want:
            Path(self.out / "HALT-python.txt").write_text(f"{stamp()} python の版が凍結の版と違う\n", encoding="utf-8")
            raise Stop(RC_MC, "python の版が凍結の版と違う。回さずに止めた")
        why = verify_tools(self.plan)
        if why:
            Path(self.out / "HALT-tools.txt").write_text(f"{stamp()} {why}\n", encoding="utf-8")
            raise Stop(RC_TOOL, f"{why}。回さずに止めた")
        why = verify_closure(self.closure)
        if why:
            Path(self.out / "HALT-closure.txt").write_text(f"{stamp()} {why}\n", encoding="utf-8")
            self.ev("closure-mismatch", pos=slot["pos"], why=why)
            raise Stop(RC_CLOSURE, f"{why}。回さずに止めた")
        if arm.get("mem_guard"):
            self.mem_wait(slot, guard)
        if arm.get("load_gate", True) is False:
            return
        lim = float(self.a.load_max)
        waited = False
        while True:
            l1 = load1()
            if l1 < lim:
                break
            if not waited:
                self.ev("load-wait", pos=slot["pos"], lim=lim)
                waited = True
            time.sleep(float(self.a.load_poll))
            t = now()
            self.hold_check(t, guard)
            if self.cutoff and t + guard > self.cutoff:
                raise Stop(RC_CUTOFF, "打ち切りの時刻（load を待つ間に）")
            if (self.out / "STOP").exists():
                raise Stop(RC_STOP, "STOP の file が在る")
        if waited:
            self.ev("load-ok", pos=slot["pos"])

    def mem_wait(self, slot: dict, guard: dt.timedelta) -> None:
        waited = False
        while True:
            a0 = swapouts()
            time.sleep(float(self.a.mem_window))
            if swapouts() <= a0:
                break
            if not waited:
                self.ev("mem-wait", pos=slot["pos"])
                waited = True
            time.sleep(float(self.a.load_poll))
            t = now()
            self.hold_check(t, guard)
            if self.cutoff and t + guard > self.cutoff:
                raise Stop(RC_CUTOFF, "打ち切りの時刻（記憶の守りで待つ間に）")
            if (self.out / "STOP").exists():
                raise Stop(RC_STOP, "STOP の file が在る")
        if waited:
            self.ev("mem-ok", pos=slot["pos"])
        t = now()
        self.hold_check(t, guard)
        if self.cutoff and t + guard > self.cutoff:
            raise Stop(RC_CUTOFF, "打ち切りの時刻（記憶の守りの窓の後に）")
        if (self.out / "STOP").exists():
            raise Stop(RC_STOP, "STOP の file が在る")

    def py_version_now(self) -> str:
        py = self.arms_doc.get("python", sys.executable)
        try:
            return subprocess.run([py, "-I", "-B", "-c", "import sys;print(sys.version.split()[0])"], capture_output=True,
                                  text=True, timeout=60).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return "測れない"

    def canary(self, arm: dict, slot: dict) -> None:
        ""
        if not arm.get("canary"):
            return
        done = [x for x in read_jsonl(self.ledger) if x.get("arm") == arm["name"] and x.get("set") == arm["set"]]
        if done:
            return
        lines = self.key_lines(arm, slot["key"])
        if not any(x.get("outcome") == "ok" and readable(x.get("content")) for x in lines):
            self.ev("canary-unreadable", arm=arm["name"], pos=slot["pos"])
            raise Stop(RC_CANARY, f"腕 {arm['name']} の最初の 1 本の形が読めない（逸脱として記録）")

    def hold_check(self, t: dt.datetime, guard: dt.timedelta) -> None:
        ""
        for st, en in self.windows:
            if st - guard <= t and (en is None or t < en):
                tail = en.strftime("%m-%d %H:%M") if en else "「済み」にするまで"
                self.ev("hold-window", start=st.strftime("%m-%d %H:%M"), end=tail, act="終わる")
                raise Stop(RC_HOLD, f"HOLD の窓 {st.strftime('%m-%d %H:%M')}〜{tail} の中（新しい本を始めない・終わる）")

    def recover_inflight(self) -> None:
        if not self.inflight.exists():
            return
        try:
            d = json.loads(self.inflight.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError:
            d = {"broken": True}
        if d:
            wd = Path(d.get("workdir", ""))
            n = 1
            if wd.exists():
                while wd.with_name(wd.name + f".abandoned-{n}").exists():
                    n += 1
                wd.rename(wd.with_name(wd.name + f".abandoned-{n}"))
            self.ev("abandoned", pos=d.get("pos"), arm=d.get("arm"), started=d.get("t"))
            say(f"[X] 途中で止まった 1 本（枠 {d.get('pos')}）を捨てた。回し直す")
        self.inflight.write_text("{}", encoding="utf-8")

    def chunk_env(self, slot: dict, arm: dict, workdir: Path) -> dict[str, str]:
        sn = arm["set"]
        return {"chunk": str(self.out / sn / "chunk-in" / f"{slot['chunk_id']}.jsonl"),
                "chunks_all": str(self.out / sn / "chunks-input.jsonl") if (self.out / sn / "chunks-input.jsonl").exists()
                else self.plan["inputs"].get(sn, {}).get("path", ""),
                "shown": self.plan["shown"][sn]["path"], "workdir": str(workdir), "out": str(self.out),
                "setdir": str(self.out / sn), "set": sn, "arm": arm["name"], "chunk_id": slot["chunk_id"],
                "key": slot["key"], "py": self.arms_doc.get("python", sys.executable)}

    def one_slot(self, slot: dict) -> int:
        arm = self.arms[(slot["set"], slot["arm"])]
        for n in arm.get("needs", []):
            need = self.arms.get((arm["set"], n))
            if need is None:
                raise Stop(RC_INPUT, f"腕 {arm['name']} の needs の {n} が同じ組に無い")
            nk = f"{n}|*{arm['set']}" if need.get("gran") == "set" else f"{n}|{slot['chunk_id']}"
            ns = next((s for s in self.plan["slots"] if s["key"] == nk), None)
            if ns is None or not self.settled(ns):
                raise Stop(RC_INPUT, f"腕 {arm['name']} の前に要る {n} が済んでいない（順の表の誤り）")
        sn = arm["set"]
        t0 = now()
        errs = 0
        rc_last = 0
        info_last: dict = {}
        tries_this = 0
        gate_sec = 0.0
        while True:
            if arm.get("gran") != "set":
                done, model_n, _e = settle(self.key_lines(arm, slot["key"]))
                if done:
                    break
            g0 = time.monotonic()
            self.gates(slot, arm)
            gate_sec += time.monotonic() - g0
            tries_this += 1
            wd = self.out / "work" / sn / arm["name"] / (slot["chunk_id"].replace("/", "_")) / f"x{tries_this}"
            n = 1
            while wd.exists():
                wd = wd.with_name(f"x{tries_this}-{n}")
                n += 1
            self.inflight.write_text(json.dumps({"pos": slot["pos"], "arm": arm["name"], "t": stamp(),
                                                 "workdir": str(wd)}, ensure_ascii=False), encoding="utf-8")
            ex_t0 = now()
            ex = arm.get("exec") or {}
            if ex.get("type") == "stub":
                wd.mkdir(parents=True, exist_ok=True)
                chunk = self.shown[sn][slot["chunk_id"]]
                n_prev = len(self.key_lines(arm, slot["key"]))
                atts, rc, info = run_stub(arm, chunk, n_prev + 1, wd), 0, {}
            elif ex.get("type") == "cmd":
                rc, atts, info = run_cmd(arm, None, tries_this, wd, self.chunk_env(slot, arm, wd),
                                         float(arm.get("max_sec", 1800)) * float(ex.get("timeout_factor", 3)))
            else:
                self.inflight.write_text("{}", encoding="utf-8")
                raise Stop(RC_INPUT, f"腕 {arm['name']} の実行の口が無い（exec.type {ex.get('type')!r}）")
            ex_t1 = now()
            rc_last, info_last = rc, info
            if rc in ex.get("stop_rcs", [4]) and ex.get("type") == "cmd":
                self.inflight.write_text("{}", encoding="utf-8")
                xr = int((ex.get("rc_map") or {}).get(str(rc), RC_INPUT))
                self.ev("mouth-stop", pos=slot["pos"], arm=arm["name"], rc=rc, x_rc=xr)
                raise Stop(xr, f"腕 {arm['name']} の実行の口が止まった（口の rc {rc}・{wd.name}）")
            if arm.get("gran") == "set":
                self.inflight.write_text("{}", encoding="utf-8")
                if rc != 0:
                    errs += 1
                    self.ev("set-job-fail", pos=slot["pos"], arm=arm["name"], rc=rc)
                    if errs >= int(self.a.max_errors):
                        raise Stop(RC_RUNNER, f"腕 {arm['name']} の組の仕事が {errs} 回続けて失敗（人が見る）")
                    continue
                break
            seen = {x.get("rid") for x in self.key_lines(arm, slot["key"]) if x.get("rid")}
            prev = self.key_lines(arm, slot["key"])
            k = settle(prev)[1]
            for i, x in enumerate(atts):
                rid = x.get("rid")
                if rid and rid in seen:
                    continue
                if x["outcome"] in MODEL_SIDE and not x.get("contaminated"):
                    k += 1
                rec = {"key": slot["key"], "outcome": x["outcome"], "content": x.get("content", ""),
                       "contaminated": bool(x.get("contaminated", False)), "try": k if x["outcome"] in MODEL_SIDE else None,
                       "syn": {"chunk_id": slot["chunk_id"], "set": sn, "block": self.plan["blocks"][sn].get(slot["chunk_id"]),
                               **{f: (arm.get("syn") or {}).get(f) for f in ("model", "arm", "prompt", "think", "lora")},
                               "role": arm["name"]},
                       "started_at": ex_t0.isoformat(timespec="seconds"), "ended_at": ex_t1.isoformat(timespec="seconds"),
                       "elapsed_sec": x.get("elapsed_sec"), "x": {"version": VERSION, "plan_md5": self.plan["plan_md5"],
                                                                 "pos": slot["pos"], "stage": slot["stage"]}}
                if rid:
                    rec["rid"] = rid
                if x.get("extra"):
                    rec["runner"] = x["extra"]

                rec["spec"] = dict((x.get("extra") or {}).get("spec") or {}, chunk_id=slot["chunk_id"])
                append_jsonl(self.runs_path(arm), rec)
            self.inflight.write_text("{}", encoding="utf-8")
            done, model_n, err_n = settle(self.key_lines(arm, slot["key"]))
            if done:
                break
            if not atts or all(x["outcome"] == "error" or x.get("contaminated") for x in atts):
                errs += 1
                if errs >= int(self.a.max_errors):
                    raise Stop(RC_RUNNER, f"腕 {arm['name']} の 1 本で回す側の失敗が {errs} 回続いた（人が見る）")
            if ex.get("self_retry") and model_n >= 1 and not atts:
                raise Stop(RC_RUNNER, f"腕 {arm['name']}: 自分で回し直す口が記録を返さなかった")
        if arm.get("gran") != "set":
            self.canary(arm, slot)
        t1 = now()
        row = {"t0": stamp(t0), "t1": stamp(t1), "pos": slot["pos"], "stage": slot["stage"], "set": sn,
               "block": slot.get("block"), "arm": arm["name"],
               "chunk_no": self.plan["chunk_index"][sn].get(slot["chunk_id"]) if slot["chunk_id"] != "*" else "*",
               "chunk_h": head12(md5_bytes(slot["chunk_id"].encode("utf-8"))) if slot["chunk_id"] != "*" else "*",
               "key": slot["key"] if arm.get("gran") == "set" else None,
               "rc": rc_last, "sec": round((t1 - t0).total_seconds(), 1), "gate_sec": round(gate_sec, 1),
               "tools": self.tools_heads(arm), "mc": head12(self.plan["mc"].get("manifest_md5", "")) if self.plan.get("mc") else None,
               "versions": {**(arm.get("versions") or {}), "x": VERSION, "model": (arm.get("syn") or {}).get("model"),
                            **self.py_ver},
               "info": {k: v for k, v in (info_last or {}).items() if k in ("runner_version", "cli", "sdk", "account")}}
        fd = (self.plan.get("fmt_detected") or {}).get(sn)
        if fd is not None and slot["chunk_id"] in fd:
            row["fmt_detected"] = bool(fd[slot["chunk_id"]])
        if self.plan["inputs"].get(sn, {}).get("manifest_checked") is False:
            row["no_manifest"] = True
        log_line(self.ledger, row)
        return rc_last

    def run(self) -> int:
        self.recover_inflight()
        self.ev("start", version=VERSION, plan=head12(self.plan["plan_md5"]), load_max=float(self.a.load_max),
                **({"overlay": self.overlay_md5} if self.overlay_md5 else {}))
        todo = [s for s in self.plan["slots"] if not self.settled(s)]
        if self.a.only_stage:
            todo = [s for s in todo if s["stage"] in self.a.only_stage]
        if self.a.max_slots is not None:
            todo = todo[: int(self.a.max_slots)]
        say(f"[X] 残りの枠 {len(todo)}（計画の枠 {len(self.plan['slots'])}）")
        try:
            for s in todo:
                if self.settled(s):
                    continue
                self.one_slot(s)
        except Stop as e:
            self.ev("stop", rc=e.rc, why=str(e))
            say(f"[X] 止めた rc={e.rc}: {e}")
            return e.rc
        finally:
            if MASK.n:
                self.ev("masked", n=MASK.n)
        self.ev("end", rc=0)
        say("[X] 計画の枠は全部済んだ（または選んだ段・本数の分だけ済んだ）")
        return RC_OK

def cmd_run(a) -> int:
    ""
    import fcntl
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    fh = open(out / "x-run.lock", "a+")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        say("[X] 同じ置き場で別の X が走っている（錠）。何もしない")
        fh.close()
        return RC_LOCK
    try:
        return Runner(a).run()
    finally:
        fcntl.flock(fh, fcntl.LOCK_UN)
        fh.close()

def cmd_status(a) -> int:
    out = Path(a.out_dir)
    plan = load_plan(out)
    led = {x.get("pos") for x in read_jsonl(out / "x-ledger.jsonl")}
    by = {}
    for s in plan["slots"]:
        by.setdefault((s["stage"], s["set"]), [0, 0])
        by[(s["stage"], s["set"])][1] += 1
        if s["pos"] in led:
            by[(s["stage"], s["set"])][0] += 1
    secs = [x.get("sec") or 0 for x in read_jsonl(out / "x-ledger.jsonl")]
    for (st, sn), (d, n) in by.items():
        say(f"{st}\t{sn}\t済んだ割合 {d / n:.2f}")
    say(f"回した時間の和 {sum(secs) / 3600:.2f} 時間")
    return RC_OK

def cmd_check_order(a) -> int:
    ""
    out = Path(a.out_dir)
    plan = load_plan(out)
    st = {s["pos"]: (s["stage"], s["set"], s["block"]) for s in plan["slots"]}
    led = [x["pos"] for x in read_jsonl(out / "x-ledger.jsonl")]
    bad = sum(1 for i in range(1, len(led)) if led[i] < led[i - 1])
    last: dict = {}
    inner = 0
    for p in led:
        g = st.get(p)
        if g in last and p < last[g]:
            inner += 1
        last[g] = max(p, last.get(g, -1))
    say(f"順の照らし: 段・組・区画の中で計画より前の枠へ戻った所 {inner}（0 なら計画の順のまま）・"
        f"段をまたいで戻った所 {bad}（--only-stage の選びの記録）")
    return RC_OK if inner == 0 else 1

def cmd_order(a) -> int:
    print(json.dumps(arm_order(a.seed, a.stage, a.chunk_id, a.arms), ensure_ascii=False))
    return RC_OK

def cmd_arms(a) -> int:
    out = Path(a.out_dir)
    plan = load_plan(out)
    arms_doc = load_arms(Path(plan["arms_file"]))
    xs, files = [], {}
    for arm in arms_doc["arms"]:
        c0 = arm.get("c0")
        if not c0:
            continue
        why = not_done(out, arms_doc, arm)
        if why:
            say(f"[X] arms: {arm['name']} は出さない（{why}）")
            continue
        if arm.get("post"):
            why = post_stale(out, arms_doc, arm)
            if why:
                raise Stop(RC_INPUT, f"腕 {arm['name']} の {why}（post を回し直す）")
        env = {"out": str(out), "setdir": str(out / arm["set"]), "set": arm["set"], "arm": arm["name"]}
        d = {"name": arm["name"], **expand(c0, env)}
        if d.get("kind") == "llm":
            d.setdefault("runs", [str(out / arm["set"] / f"{arm['name']}.runs.jsonl")])
        if d.get("kind") == "allin":
            d.setdefault("llm_runs", [str(out / arm["set"] / f"{arm['name']}.runs.jsonl")])
        if d.get("kind") == "ruleout" and "chunk_ids_file" in d:
            cf = Path(d.pop("chunk_ids_file"))
            if not cf.is_file():
                raise Stop(RC_INPUT, f"腕 {arm['name']} の chunk_ids の file が無い（post を先に回す）")
            ids = json.loads(cf.read_text(encoding="utf-8"))
            if not isinstance(ids, list) or any(not isinstance(x, str) for x in ids):
                raise Stop(RC_INPUT, f"腕 {arm['name']} の chunk_ids の file の形が違う")
            m, s = file_hashes(cf)
            files[str(cf)] = {"md5": grouped(m), "sha256": grouped(s)}
            if not ids:
                say(f"[X] 腕 {arm['name']}: 組んだ塊が 0。arms に出さない")
                continue
            d["chunk_ids"] = ids
        if d.get("kind") == "ruleout":
            d.setdefault("chunk_ids", list(plan["chunk_index"].get(arm["set"], {})))
        for k in ("model", "arm", "prompt", "think", "lora"):
            if k not in d and (arm.get("syn") or {}).get(k) is not None:
                d[k] = arm["syn"][k]
        prev = next((x for x in xs if x["name"] == arm["name"]), None)
        if prev is not None:
            for k in ("runs", "llm_runs"):
                if k in d:
                    prev[k] = prev.get(k, []) + [p for p in d[k] if p not in prev.get(k, [])]
            if {k: v for k, v in prev.items() if k not in ("runs", "llm_runs", "s53_files", "r_rule_out", "suspects",
                                                          "rule_out")} != \
               {k: v for k, v in d.items() if k not in ("runs", "llm_runs", "s53_files", "r_rule_out", "suspects", "rule_out")}:
                raise Stop(RC_INPUT, f"同じ名の腕 {arm['name']} の条件の鍵が組で違う")
            d = prev
        else:
            xs.append(d)
        for var in arm.get("c0_variants") or []:
            if any(x["name"] == var["name"] for x in xs):
                raise Stop(RC_INPUT, f"c0_variants の名 {var['name']} が重なる")
            xs.append({**d, **expand(var, env)})
        for v in list(d.values()):
            for p in (v if isinstance(v, list) else list(v.values()) if isinstance(v, dict) else [v]):
                if isinstance(p, str) and p.startswith("/") and Path(p).is_file():
                    m, s = file_hashes(Path(p))
                    files[p] = {"md5": grouped(m), "sha256": grouped(s)}
    for sn, f in plan["shown"].items():
        m, s = file_hashes(Path(f["path"]))
        files[f["path"]] = {"md5": grouped(m), "sha256": grouped(s)}
    (out / "arms.json").write_text(json.dumps(xs, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "arms-files.json").write_text(json.dumps(files, ensure_ascii=False, indent=1), encoding="utf-8")
    m, s = file_hashes(out / "arms.json")
    say(f"[X] arms.json（腕 {len(xs)}・file {len(files)}）md5 {head12(m)}")
    return RC_OK

def not_done(out: Path, arms_doc: dict, arm: dict) -> str | None:
    ""
    led = read_jsonl(out / "x-ledger.jsonl")
    done = {x.get("key") for x in led if x.get("key") and x.get("rc") == 0}
    by = {(a["set"], a["name"]): a for a in arms_doc["arms"]}
    for n in ([arm["name"]] if arm.get("gran") == "set" else []) + list(arm.get("needs", [])):
        a = by.get((arm["set"], n))
        if a is not None and a.get("gran") == "set" and f"{n}|*{arm['set']}" not in done:
            return f"組の枠 {n} が済んでいない"
    if arm.get("post") and arm.get("gran", "chunk") != "set" and \
       not any(x.get("arm") == arm["name"] and x.get("set") == arm["set"] for x in led):
        return "塊の枠が 1 つも済んでいない"
    return None

def post_wd(out: Path, arm: dict) -> Path:
    return out / "work" / arm["set"] / arm["name"] / "post"

def post_state(out: Path, arms_doc: dict, arm: dict) -> str:
    ""
    names = {arm["name"], *arm.get("needs", [])}
    rows = sorted((x.get("arm"), x.get("pos"), x.get("t1"), x.get("rc")) for x in read_jsonl(out / "x-ledger.jsonl")
                  if x.get("arm") in names and x.get("set") == arm["set"])
    runs = {}
    for n in sorted(names):
        p = out / arm["set"] / f"{n}.runs.jsonl"
        runs[n] = file_hashes(p)[0] if p.is_file() else None
    return md5_bytes(dumps({"rows": rows, "runs": runs}).encode("utf-8"))

def post_stale(out: Path, arms_doc: dict, arm: dict) -> str | None:
    p = post_wd(out, arm) / "post-done.json"
    if not p.is_file():
        return "post が回っていない"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return "post の記録（post-done.json）が読めない"
    if d.get("rc") != 0:
        return "post が rc 0 で済んでいない（途中で止まった・失敗した）"
    if d.get("state") != post_state(out, arms_doc, arm):
        return "post の後に枠の記録が替わった"
    return None

def final_records(lines: list[dict]) -> list[dict]:
    ""
    by: dict[str, list[dict]] = {}
    for x in lines:
        by.setdefault(x["key"], []).append(x)
    out = []
    for k, xs in by.items():
        ok = [x for x in xs if not x.get("contaminated") and x.get("outcome") == "ok" and readable(x.get("content"))]
        ms = [x for x in xs if not x.get("contaminated") and x.get("outcome") in MODEL_SIDE]
        if ok:
            out.append(ok[0])
        elif ms:
            out.append(ms[-1])
    return out

def cmd_post(a) -> int:
    out = Path(a.out_dir)
    plan = load_plan(out)
    arms_doc = load_arms(Path(plan["arms_file"]))
    rc_all = 0
    for why, rc_bad in ((verify_tools(plan), RC_TOOL), (verify_closure(load_closure(arms_doc.get("closure"))), RC_CLOSURE)):
        if why:
            Path(out / "HALT-post.txt").write_text(f"{stamp()} {why}\n", encoding="utf-8")
            say(f"[X] post を回さない: {why}")
            return rc_bad
    for arm in arms_doc["arms"]:
        post = arm.get("post")
        if not post or (a.arm and arm["name"] not in a.arm):
            continue
        why = not_done(out, arms_doc, arm)
        if why:
            log_line(out / "x-events.jsonl", {"t": stamp(), "ev": "post-skip", "arm": arm["name"], "why": why})
            say(f"[X] post {arm['name']} は回さない（{why}）")
            continue
        env = {"out": str(out), "setdir": str(out / arm["set"]), "set": arm["set"], "arm": arm["name"],
               "shown": plan["shown"][arm["set"]]["path"], "py": arms_doc.get("python", sys.executable),
               "runs": str(out / arm["set"] / f"{arm['name']}.runs.jsonl"),
               "chunks_all": str(out / arm["set"] / "chunks-input.jsonl") if (out / arm["set"] / "chunks-input.jsonl").exists()
               else plan["inputs"].get(arm["set"], {}).get("path", "")}
        fin = out / arm["set"] / f"{arm['name']}.final.jsonl"
        with open(fin, "w", encoding="utf-8") as f:
            for x in final_records(read_jsonl(out / arm["set"] / f"{arm['name']}.runs.jsonl")):
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
        env["final"] = str(fin)
        wd = post_wd(out, arm)
        wd.mkdir(parents=True, exist_ok=True)
        state = post_state(out, arms_doc, arm)
        done_p = wd / "post-done.json"
        done_p.write_text(json.dumps({"t": stamp(), "rc": None, "state": None, "x": VERSION}) + "\n", encoding="utf-8")
        argv = expand(post["argv"], env)
        with open(wd / "post.stdout", "wb") as so, open(wd / "post.stderr", "wb") as se:
            rc = subprocess.run(["/usr/bin/nice", "-n", "19", *argv], stdout=so, stderr=se,
                                env={**os.environ, **expand(post.get("env") or {}, env)}).returncode
        if post_state(out, arms_doc, arm) != state:
            rc = rc or RC_INPUT
        done_p.write_text(json.dumps({"t": stamp(), "rc": rc, "state": state, "x": VERSION}) + "\n", encoding="utf-8")
        log_line(out / "x-events.jsonl", {"t": stamp(), "ev": "post", "arm": arm["name"], "rc": rc,
                                          "stderr_bytes": (wd / "post.stderr").stat().st_size})
        say(f"[X] post {arm['name']} rc={rc}")
        rc_all = rc_all or rc
    return rc_all

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="x_run.py", description="段階3 の走らせ手 X（rx249）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--arms", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--ein")
    p.add_argument("--eout", help="E-out の入力の束の input の dir（chunks/ と MANIFEST-input.csv）")
    p.add_argument("--no-manifest", action="store_true", help="試しだけ（偽の E-out に MANIFEST が無い時）")
    r = sub.add_parser("run")
    r.add_argument("--out-dir", required=True)
    r.add_argument("--hold", action="append", help="HOLD の時刻（ISO・JST）。その前に新しい 1 本を始めない。何度でも")
    r.add_argument("--hold-file", action="append", help="HOLD の時刻の file（1 行に 1 つ・ISO・JST）")
    r.add_argument("--released", action="append", help="人が解いた HOLD の時刻（ISO・JST）。解くまでは時刻の後も始めない")
    r.add_argument("--cutoff", help="打ち切りの時刻（ISO・JST）")
    r.add_argument("--load-max", default="8", help="load1 の門（これ未満で始める。既定 8＝段階2 の各本の前の門）")
    r.add_argument("--load-poll", default="60")
    r.add_argument("--mem-window", default="10", help="記憶の守りの窓の秒（mem_guard の腕・この間に swapouts が増えれば待つ）")
    r.add_argument("--pause-file", action="append", help="在ればローカルの腕を始めない（Qwen の窓の合図など）")
    r.add_argument("--max-errors", default="3")
    r.add_argument("--only-stage", action="append")
    r.add_argument("--max-slots", type=int)
    r.add_argument("--overlay", action="append", help="🆕 0.5: 読み替えの行の file（x_reinterp.py e5-rows・確定の判じだけに読む・書かない）")
    for n in ("status", "check-order", "arms"):
        q = sub.add_parser(n)
        q.add_argument("--out-dir", required=True)
    q = sub.add_parser("post")
    q.add_argument("--out-dir", required=True)
    q.add_argument("--arm", action="append")
    o = sub.add_parser("order")
    o.add_argument("--seed", required=True)
    o.add_argument("--stage", required=True)
    o.add_argument("--chunk-id", required=True)
    o.add_argument("--arms", nargs="+", required=True)
    a = ap.parse_args(argv)
    try:
        return {"plan": cmd_plan, "run": cmd_run, "status": cmd_status, "check-order": cmd_check_order,
                "arms": cmd_arms, "post": cmd_post, "order": cmd_order}[a.cmd](a)
    except Stop as e:
        say(f"[X] rc={e.rc}: {e}")
        return e.rc

if __name__ == "__main__":
    sys.exit(main())
