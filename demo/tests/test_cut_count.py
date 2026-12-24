"""卒業研究のデモ・研究の部品（公開版）。"""
import csv, io, json, os, sys, tempfile, time
from pathlib import Path
os.environ["DEMO_RUNS_DIR"] = tempfile.mkdtemp(prefix="cut_runs_")
T = Path(__file__).resolve().parent; D = T.parent; sys.path[:0] = [str(D), str(T)]; ARGV, sys.argv = sys.argv[1:], sys.argv[:1]
import app, ui_kit as K, test_ng_screens as NG
A, H4 = app.A, app.H4; chk = K.Tally()
W = Path(os.environ.get("EXP_OUT", "no-exp-out"))   # 実験の出力の dir（在れば 1 の試しも打つ）
SAY = {"raw": "", "dr": "length", "only": None, "n": 0}
def fake(p, prog=None, stop=None, base=None, timeout=0):
    SAY["n"] += 1; cut = SAY["only"] in (None, SAY["n"])
    return {"message": {"content": SAY["raw"] if cut else '{"findings": [], "r_answers": []}'}, "done_reason": "length" if cut else "stop", "load_duration": 0}, ""
real_state, real_wait, real_stream, real_son = app.h4_state, app._h4_wait_turn, app.ollama_chat_stream, app.SN.call
app.ollama_chat_stream, app.h4_state = fake, lambda k: (True, "")
app._h4_wait_turn = lambda st, a, key, stop: (app.LLM_LOCK.acquire(), "")[1]
def arm(d, key="q", cond="h", raw="", only=None):
    SAY.update(raw=raw, only=only, n=0); st = {"id": f"t{time.time_ns()}", "arms": []}; app.run_h4_arm(st, d, key, cond); return st["arms"][0]
def f1(cells, truth, exc=()):
    cells = [c for c in cells if (c["row"], c["column"]) not in exc]
    right = lambda c: (c["fix"] is None) if truth[c["row"], c["column"]] is None else c["fix"] in truth[c["row"], c["column"]]
    hc = sum((c["row"], c["column"]) in truth and right(c) for c in cells); return hc, len(cells), len(truth)
F = lambda h, p, t: 2 * h / (p + t) if p + t else None
def experiment():
    if not (W / "rows-in.jsonl").exists(): print("-- 1 は打っていない（実験の記録がこの機体に無い）"); return
    rd = lambda n: (json.loads(x) for x in (W / n).open(encoding="utf-8"))
    run, cell = {}, {}
    for o in rd("rows-in.jsonl"):
        if o["arm_name"] != "Q_H4": continue
        if o["row_type"] == "run":
            if o["unmeasured"]: run[o["chunk_id"]] = o
        else: cell.setdefault(o["chunk_id"], []).append(o)
    chk(len(run) == 18, f"実験で切れた問題 {len(run)}（論文の表5-8 は 18）")
    truth = {c: {} for c in run}
    for a in rd("fin-answers.jsonl"):
        if a["chunk_id"] in run and a["is_error"]: truth[a["chunk_id"]][a["row"], a["column"]] = a["allowed"] or None
    tot, texp, same = [0, 0, 0], [0, 0, 0], 0
    for d in rd("fin-chunks.jsonl"):
        c = d["chunk_id"]
        if c not in run: continue
        b = io.StringIO(); csv.writer(b).writerows([d["columns"], *d["rows"]]); no = dict(zip(d["row_nos"], range(1, len(d["rows"]) + 1)))
        a = arm(A.make_chunk(b.getvalue(), d["family"])); ce = cell.get(c, []); exc = {(no[o["row"]], o["column"]) for o in ce if o["excluded_reason"]}
        exp = (sum(bool(o["is_error"] and o["pointed"] and o["fix_ok"]) for o in ce), sum(bool(o["pointed"] and not o["excluded_reason"]) for o in ce), run[c]["n_errors"])
        got = f1(a["cells"], {(no[r], k): v for (r, k), v in truth[c].items()}, exc); same += got == exp and a["status"] == "length" and bool(a.get("cut"))
        if got != exp: print("   違う", c, "デモ", got, "実験", exp, a["status"], a["why"][:80])
        tot = [x + y for x, y in zip(tot, got)]; texp = [x + y for x, y in zip(texp, exp)]
    chk(same == 18, f"18 問のうち {same} 問で、正しく直した数・指した数・誤りの数が実験と同じ")
    chk(tot == texp, f"18 問の合計: デモ {tot}・F1 {F(*tot):.4f}／実験の記録 {texp}・F1 {F(*texp):.4f}（切れを指摘 0 と数えると 0.0000）")
def server():
    cf = json.loads((D / "config.json").read_text(encoding="utf-8"))["samples"]["evac2"]; s2 = (D / cf["csv"]).read_text(encoding="utf-8"); d = A.make_chunk(s2, "03_evacuation_space")
    ans = json.loads((D / cf["answers"]).read_text(encoding="utf-8")); tr = {(c["row"], c["column"]): c["allowed"] or None for c in ans["cells"]}; ex = {(c["row"], c["column"]) for c in ans.get("excluded") or []}
    st = {"id": "rv", "arms": []}; app.run_rule_arm(st, d); rv = st["arms"][0]; g = f1(rv["cells"], tr, ex); val = lambda a: sorted((c["row"], c["column"], c["fix"]) for c in a["cells"])
    for k, w in (("q", "文脈の長さの上限 24,576"), ("g", "出力の上限 17,000")):
        a = arm(d, k); chk(a["status"] == "length" and val(a) == val(rv) and "AI の答えは途中で切れた" in a["why"] and w in a["why"], f"見本 2・{k}: 検査プログラムだけの指摘 {len(rv['cells'])} 件が残る・F1 {F(*f1(a['cells'], tr, ex)):.4f}・{a['why']}")
    a = arm(d, "g", raw=json.dumps({"findings": [{"row": 2, "column": "名称", "value": "x", "rule": "C1", "symptom": "", "cause": "", "candidates": ["y"], "decision": "確定"}], "r_answers": []}, ensure_ascii=False)); chk(val(a) == val(rv), "切れたのに読める形の答えも、AI の指摘は数えない")
    for c in ("0", "4"): a = arm(d, "g", c); chk(a["status"] == "length" and not a["cells"] and not a.get("cut") and "結果なし" in a["why"], f"{app.H4_COND_JA[c]}: 今までどおり結果なし")
    import mk45
    d45 = A.make_chunk(mk45.make(45), "03_evacuation_space"); st = {"id": "rv45", "arms": []}; app.run_rule_arm(st, d45)
    a = arm(d45, "g", only=2); chk(SAY["n"] == 3 and a["cut"] == {"n": 1, "of": 3, "rows": ["21〜40 行"]} and val(a) == val(st["arms"][0]), f"45 行・2 回目だけ切れた: 3 回とも送る・{a['why']}")
    app.SN.call = lambda *x, **k: {"ok": False, "status": "length", "why": "切れた", "content": None}; app.SN.used_today = lambda: 0
    a = arm(d, "s"); chk(a["status"] == "length" and val(a) == val(rv), f"Sonnet が上限で切れた時も同じ・{a['why']}")
    chk(app.LLM_LOCK.acquire(timeout=1), "順番の錠が残らない"); app.LLM_LOCK.release()
    return F(*g), len(rv["cells"])
def screen(size, sh, f, n):
    from playwright.sync_api import sync_playwright
    s = NG.Srv(["--mode", "length_bad"])
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, channel="chrome"); u = K.UI(b, s, size=size); u.sample(2)
            NG.go(u, ["f0g", "h4g", "rv"]); u.g.locator("[data-a47=cmp]").first.click(); u.w(2500)
            row = lambda w: u.js("w => { const r = [...document.querySelectorAll('#scoreBox table.rank tbody tr')].find(r => r.innerText.includes(w)); return r ? r.innerText.replace(/\\s+/g, ' ') : ''; }", w)
            h, z, r = row("表＋ハーネス"), row("表のみ"), row("検査プログラムだけ"); chk(f"{f:.3f}" in h and "AI の答えは途中で切れた（検査プログラムの指摘は数える）" in h, f"比べ・表＋ハーネス: {h[:150]}")
            chk(f"{f:.3f}" in r, f"比べ・AI を使わない（同じ値）: {r[:90]}"); chk("0.000" in z and "答えが途中で切れた（指摘 0 と数える）" in z, f"比べ・表のみは今のまま: {z[:120]}")
            if sh: u.g.screenshot(path=str(sh / f"cut-cmp-{size[0]}.png"), full_page=True)
            chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close(); u = K.UI(b, s, size=size); u.js("ez40Open()"); u.w(800)
            u.js("() => document.querySelectorAll('#ezPane-run input').forEach(x => { x.checked = (x.name === 'd' && x.value === 'evac2') || (x.name === 'c' && ['f0g', 'h4g', 'rv'].includes(x.value)); })"); u.js("ez40Run()"); u.g.wait_for_function("!EZ40.busy", timeout=90000); u.w(600)
            t = u.js("[...document.querySelectorAll('#ezDmTable tbody tr')].map(r => r.innerText.replace(/\\s+/g, ' '))"); x = next((q for q in t if "表＋ハーネス" in q), ""); y = next((q for q in t if "表のみ" in q), "")
            chk("途中で切れた" in x and f"{n} か所" in x, f"まとめて走らせる・表＋ハーネス: {x[:120]}"); q = u.js("(() => { const e = document.querySelector('#ezDmTable').parentElement; return e.scrollWidth - e.clientWidth; })()"); print("-- まとめて走らせるの表のはみ出し（横に送れる）", q, "px"); chk("結果なし" in y and "長すぎて途中で切れました" in y, f"まとめて走らせる・表のみ: {y[:120]}")
            if sh: u.g.screenshot(path=str(sh / f"cut-batch-{size[0]}.png"))
            chk(not u.errs, f"JS の誤り {u.errs[:2]}"); b.close()
    finally: s.close()
if __name__ == "__main__":
    a = ARGV; NG.APP = D; size = tuple(map(int, (a[0] if a else "1280x720").split("x"))); sh = Path(a[1]) if len(a) > 1 and a[1] != "-" else None
    experiment(); f, n = server(); screen(size, sh, f, n); print("NG の数", chk.ng); sys.exit(1 if chk.ng else 0)
