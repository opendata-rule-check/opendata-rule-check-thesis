"""卒業研究のデモ・研究の部品（公開版）。"""
import csv, hashlib, io, json, os, sys, tempfile, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import ui_kit as K
APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent; ONLY = sys.argv[2] if len(sys.argv) > 2 else ""; chk = K.Tally()
RUNS = Path(tempfile.mkdtemp(prefix="conc_")); os.environ["DEMO_RUNS_DIR"] = str(RUNS); sys.path.insert(0, str(APP)); sys.argv = sys.argv[:1]; import app
A, H4 = app.A, app.H4; on = lambda k: not ONLY or k in ONLY
md5 = lambda x: hashlib.md5(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
def par(n, xs, f):
    def g(x):
        try: return f(x)
        except Exception as e: print("  落ちた:", type(e).__name__, str(e)[:80], flush=True)
    with ThreadPoolExecutor(n) as p: return list(p.map(g, xs))
if on("①"):
    t = list(csv.reader(io.StringIO(K.own_csv(APP)))); cols, rows = t[0], t[1:]
    fx = [(2, "名称_カナ", "タメシイヒロバ"), (3, "想定収容人数", "103"), (5, "名称", rows[4][cols.index("名称")].strip()), (7, "所在地_連結表記", "福岡県みやま市高田町123")]
    req = {"columns": cols, "rows": rows, "family": None, "fixes": [{"row": r, "column": c, "fix": f} for r, c, f in fx]}; Q = [req, req, {**req, "fixes": []}]
    sv = ThreadingHTTPServer(("127.0.0.1", 0), app.H); threading.Thread(target=sv.serve_forever, daemon=True).start(); url = f"http://127.0.0.1:{sv.server_address[1]}/api/apply"
    def post(i):
        o = json.load(urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(Q[i % 3]).encode(), headers={"Content-Type": "application/json"}), timeout=300))["recheck"]
        return o.get("error") or [o["before"], sorted([c["row"], c["column"]] for c in o["cells"]), sorted(o["fixed_keys"])]
    base = [post(i) for i in range(3)]; k = [len(b[1]) for b in base]; chk(k == [0, 0, 4], f"① 1 つずつ: 直した表に残る所 {k[0]}・直さない表に残る所 {k[2]}（望む 0・4）")
    for n, m in ((2, 24), (4, 24), (8, 40)): r = par(n, range(m), post); ok = sum(v == base[i % 3] for i, v in enumerate(r)); chk(ok == m, f"① 照合し直しを {n} つ同時: 正しい {ok}／{m}")
    sv.shutdown()
def table(i):
    t = list(csv.reader(io.StringIO(K.own_csv(APP, tag="甲乙丙丁戊己庚辛"[i])))); keep = ("名称", "名称_カナ", "想定収容人数", "所在地_連結表記", "ID"); j = [n for n, c in enumerate(t[0]) if c not in keep][i]
    b = io.StringIO(); csv.writer(b, lineterminator="\n").writerows([r[:j] + r[j + 1:] for r in t]); return b.getvalue()
CSV = [table(i) for i in range(8)]; cold = lambda: A.sp.lp.NEG_PROF.clear()
if on("②"):
    D = [A.make_chunk(c, None) for c in CSV]; P = [H4.prepare(d, RUNS / f"p{i}") for i, d in enumerate(D)]
    J = {"検査": lambda i: md5(A.arm_r(D[i])[0]["cells"]), "前のやり方の指示": lambda i: md5(A.l_prompt(D[i], "L3P")), **{f"指示 {n}": lambda i, n=n: md5(H4.build(P[i], n)) for n in ("L0", "L3P-r4", "L3P-r4-full")}}
    W = [(j, i) for _ in range(3) for i in range(8) for j in J]; cold(); r = par(4, W, lambda x: J[x[0]](x[1])); cold(); one = {(j, i): J[j](i) for i in range(8) for j in J}
    chk(len(set(one.values())) == len(one), f"② 1 つずつ: 表ごと・種類ごとに答えが違う＝取り違えれば分かる（{len(set(one.values()))}／{len(one)}）")
    for j in J: v = [a == one[w] for w, a in zip(W, r) if w[0] == j]; chk(all(v) and len(v) == 24, f"② 4 つ同時・{j}: 1 つずつと同じ {sum(v)}／{len(v)}")
if on("③"):
    held, lk = [], threading.Lock(); E = {"findings": [], "r_answers": []}
    def wait(text):
        for n in ("PROMPT_LOCK", "CHECK_LOCK"):
            o = getattr(A, n, None); got = o is None or o.acquire(timeout=60); held.append(not got)
            if o is not None and got: o.release()
        time.sleep(0.05)
    def ollama(p, prog=None, stop=None, base=None, timeout=0): wait(p); return {"message": {"content": json.dumps(E)}, "done_reason": "stop"}, ""
    def sonnet(text, schema, cfg, prog=None, stop=None): wait(text); return {"ok": True, "status": "ok", "why": "", "content": E, "done_reason": "stop", "sec": 0.1, "via": "", "version": "", "model_ids": [], "effort": "high"}
    app.ollama_chat_stream, app.SN.call, app.SN.used_today, app.h4_state, app.sonnet_state, app._h4_wait_turn = ollama, sonnet, lambda: 0, lambda k: (True, ""), lambda: (True, ""), lambda st, a, key, stop: (app.LLM_LOCK.acquire(), "")[1]
    PLAN = {"checks": {"R": True}, "h4": ["g", "s", "n"], "fin": ["g0", "s4"], "sonnet": [{"prompt": "L3P"}]}
    def run(i):
        s = app.RUNS[app.start_run({"csv": CSV[i], "plan": PLAN, "ext_ok": True})["id"]]; t0 = time.time()
        while not s["done"] and time.time() - t0 < 300: time.sleep(0.1)
        return {a["key"]: (a["status"], ((a.get("io") or {}).get("input") or {}).get("text_md5"), md5([[c["row"], c["column"], c["fix"]] for c in a.get("cells") or []])) for a in s["arms"]} if s["done"] else None
    W = [i for _ in range(3) for i in range(8)]; cold(); r = par(4, W, run); cold(); one = [run(i) for i in range(8)]
    chk(all(o and len(o) == 7 and all(v[0] == "ok" for v in o.values()) for o in one), f"③ 1 つずつ: やり方の数 {sorted({len(o or {}) for o in one})}・状態 {sorted({v[0] for o in one for v in (o or {}).values()})}")
    x = [(one[i][k], (o or {}).get(k) or (None,) * 3) for i, o in zip(W, r) for k in one[i]]; s = [(a, b) for a, b in x if a[1]]
    chk(len(s) == 24 * 5 and all(a[1] == b[1] for a, b in s), f"③ 走り 4 つ同時×24: 送る文が同じ {sum(a[1] == b[1] for a, b in s)}／{len(s)}"); chk(len(x) == 24 * 7 and all(a[0] == b[0] and a[2] == b[2] for a, b in x), f"③ 走り 4 つ同時×24: 結果のセルが同じ {sum(a[0] == b[0] and a[2] == b[2] for a, b in x)}／{len(x)}")
    chk(held and not any(held), f"③ AI の答えを待つ間に、錠を持っていない（見た回数 {len(held)}）")
print("NG の数", chk.ng); sys.exit(1 if chk.ng else 0)
