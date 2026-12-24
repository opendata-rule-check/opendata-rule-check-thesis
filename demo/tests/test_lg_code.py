"""卒業研究のデモ・研究の部品（公開版）。"""
import csv, io, json, os, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
D = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
G = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else D.parent / "eval-data"
T = Path(tempfile.mkdtemp(prefix="lgcode_")); os.environ.update(DEMO_RUNS_DIR=str(T / "runs"), FAKE_CLAUDE_ARGV=str(T / "argv.jsonl"))
sys.path.insert(0, str(D)); import app, arms as A, h4 as H
ng = 0
def chk(ok, w):
    global ng
    ng += not ok; print("OK" if ok else "NG", w, flush=True)
def text(cols, rows): b = io.StringIO(); w = csv.writer(b, lineterminator="\n"); w.writerow(cols); w.writerows(rows); return b.getvalue()
if not (G / "problems/fin-in-A.jsonl").exists(): print("測れない: 公開の問題（eval-data）が無い", G); sys.exit(2)
P = {p["chunk_id"]: p for p in map(json.loads, (G / "problems/fin-in-A.jsonl").open(encoding="utf-8"))}
NAME = {r["problem_id"]: r["problem"] for r in csv.DictReader((G.parent / "results/scores/problems.csv").open(encoding="utf-8"))}
CONDS = (("表のみ", "table-only", "L0"), ("表＋規則", "table-rules", "L3P-r4"), ("表＋ハーネス", "table-harness", "L3P-r4-full"))
want = lambda cid, dn: (G / f"runs/prompts/{dn}/{NAME[cid]}.txt").read_text(encoding="utf-8")

for k, s in app.CFG["samples"].items():
    tb = list(csv.DictReader(io.StringIO((D / s["csv"]).read_text(encoding="utf-8-sig")))); cid = s.get("exp_chunk_id")
    w = P[cid]["lg_code"] if cid in P else tb[0].get("全国地方公共団体コード")
    chk(bool(w) and s.get("lg_code") == w, f"見本 {k} の団体コード {s.get('lg_code')}（元の値 {w}）")

sent = []
def fake(t, schema, cfg, prog=None, stop=None): sent.append(t); return {"ok": True, "status": "ok", "content": {"findings": [], "r_answers": []}, "done_reason": "stop", "cost_usd": 0.0}
app.SN.call = fake; app.SN.used_today = lambda: 0; app.h4_state = lambda k: (True, "")
def run(csv_text, plan, fam="03_evacuation_space"):
    sent.clear(); i = app.start_run({"csv": csv_text, "family": fam, "plan": {"checks": {"R": False}, **plan}, "ext_ok": True})["id"]; t = time.time()
    while not app.RUNS[i]["done"] and time.time() - t < 120: time.sleep(0.1)
    ch = Path(os.environ["DEMO_RUNS_DIR"]) / "h4work" / i / "chunks.jsonl"; return app.RUNS[i], json.loads(ch.read_text(encoding="utf-8"))["lg_code"]
for nm, cid in (("見本 1（川崎町）", "S-caf5a2bb9632-00"), ("多久市 P35", "S-dc02a795a19a-00"), ("みやま市", "S-dabe04b7fd75-00")):
    p = P[cid]; f = T / f"{cid}.csv"; f.write_text(text(p["columns"], p["rows"]), encoding="utf-8"); keep = app.CFG["samples"]
    s = next((dict(x) for x in keep.values() if x.get("exp_chunk_id") == cid), {"csv": str(f), "exp_chunk_id": cid, "lg_code": p["lg_code"]}); s.pop("record", None)
    app.CFG["samples"] = {"t": s}; st, lg = run((D / s["csv"]).read_text(encoding="utf-8"), {"fin": ["s0", "s4"], "h4": ["s"]}); got = list(sent); app.CFG["samples"] = keep
    chk(len(got) == 3 and lg == p["lg_code"], f"{nm}: 3 つの条件を 1 回ずつ送る（{len(got)}）・検査プログラムに渡る団体コード {lg}")
    for ja, dn, _pr in CONDS: chk(got.count(want(cid, dn)) == 1, f"{nm}・{ja}: 送る文が、実験の文と 1 字も違わない（{len(want(cid, dn))} 字）")

N, O = "全国地方公共団体コード", "市区町村コード"; g = lambda c, *v: A.guess_lg(c, [list(x) for x in v])
chk(g([O], ["412040"], ["412040"], ["412041"]) == "412040", "旧版の列だけ: 最も多い 6 桁を使う")
chk(g([O, N], ["412040", "402290"], ["412040", "402290"]) == "402290", "2 つの列が在れば、全国地方公共団体コードを使う（前と同じ）")
chk(g([O], ["16381"], ["16381"]) == "", "先頭の 0 が落ちた 5 桁は、直して使わない"); chk(g([O], ["16381"], ["16381"], ["016381"]) == "016381", "5 桁に 6 桁が混ざれば、6 桁だけを数える")
chk(g([O], [""], [""]) == "" and g(["名称"], ["x"]) == "", "値が空・どちらの列も無い時は、前と同じ（コード無し）"); chk(g([O], ["４１２０４０"], ["41204a"]) == "", "全角の数字・字の混ざった値は使わない")
chk(g([O, N], ["412040", ""], ["412040", "92037"]) == "", "全国地方公共団体コードの列が在って 6 桁が無い時は、前と同じ")
p = P["S-dc02a795a19a-00"]; j, u = p["columns"].index("想定収容人数") if "想定収容人数" in p["columns"] else len(p["columns"]) - 1, [list(r) for r in p["rows"]]; u[0][j] = "77"
st, lg = run(text(p["columns"], u), {"h4": ["n"]}); w = json.dumps(st["arms"][-1].get("cells"), ensure_ascii=False); chk(app.sample_exp_id(A.make_chunk(text(p["columns"], u), p["family"])) is None and lg == "412040", f"見本でない旧版の表: 検査プログラムに団体コードが渡る {lg}")

for L in ("都道府県コード又は市区町村コード", "都道府県コードまたは市区町村コード"):
    chk(g([L], ["412040"], ["412040"], ["412041"]) == "412040", f"{L} の列だけ: 最も多い 6 桁を使う")
    chk(g([L], ["16381"], [""], ["４１２０４０"], ["佐賀県"], ["41"]) == "", f"{L} の列に 6 桁が無い時は、コード無し")
    chk(g([L, N], ["412040", "402290"]) == "402290", f"{L} と全国地方公共団体コードが在れば、全国の方")
    chk(g([L, O], ["412040", "402290"]) == "402290", f"{L} と市区町村コードが在れば、市区町村コードの方")
    if O in p["columns"]:
        st, lg = run(text([L if c == O else c for c in p["columns"]], p["rows"]), {"h4": ["n"]}); chk(lg == "412040", f"見本 2 の列名を「{L}」に替えた表: 検査プログラムに団体コードが渡る {lg}")
    else: chk(False, f"見本 2 の表に列「{O}」が無い＝この場面を測れない")

def one(cid):
    p = P[cid]; d = dict(A.make_chunk(text(p["columns"], p["rows"]), p["family"])); gs = d["lg_code"]; d.update(exp_chunk_id=cid, lg_code=p["lg_code"]); out = []
    same = d["row_nos"] == p["row_nos"]
    for tag, x in [("画面のまま", d)] + ([] if same else [("番号を合わせる", {**d, "row_nos": p["row_nos"], "row_start": p["row_start"]})]):
        part = H.split_rows(H.prepare(x, T / "p37" / f"{cid}-{len(tag)}"))[0]; out.append((tag, [H.build(part, pr)[0] == want(cid, dn) for _j, dn, pr in CONDS]))
    return cid, gs, same, out
H.mods()
with ThreadPoolExecutor(4) as ex: R = list(ex.map(one, P))
chk(len(R) == 37, f"公開の問題 {len(R)}"); bad = [(NAME[c], o) for c, _g, _s, o in R if not all(o[-1][1])]
chk(not bad, f"37 問 × 3 条件＝{3 * len(R)} の文が、行の番号を除いて実験と同じ（違う問題 {bad}）"); a, b = sum(s for _c, _g, s, _o in R), sum(all(o[0][1]) for *_x, o in R)
chk(b == a == 23, f"行の番号も同じ問題は {b}（1 行目から取った問題 {a}）"); miss = [(NAME[c], P[c]["lg_code"], gs) for c, gs, _s, _o in R if gs != P[c]["lg_code"]]
print("参考: 見本として登録していない時、表の列だけで団体コードが決まる問題", len(R) - len(miss), "／", len(R), "・決まらないか違う問題", miss)
print("NG の数", ng); sys.exit(1 if ng else 0)
