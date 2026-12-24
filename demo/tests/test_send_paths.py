"""卒業研究のデモ・研究の部品（公開版）。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import ui_kit as K
APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
chk = K.Tally(); IN, OUT, REC = "このパソコンの中だけ", "外部のサービスへ送る", "送らない（実験の記録を読む）"
with K.ui(APP) as (A, B):
    def done(q="", fix=True):
        u = K.UI(B, A, q); u.own(); chk(u.sel() == "h4g" and IN in u.dest(), f"自分の表の初め: {u.sel()}・{u.dest()}"); u.go()
        if fix: u.fixall()
        u.step(1); return u

    for n, sel, d in ((1, "f0q,h4q,f0s,h4s", REC), (2, "h4g,h4s", OUT)):
        u = done(); u.sample(n); chk(u.g.locator("#ez48gSwap:visible").count() == 1, f"見本 {n}: 決めが消える前に聞く"); u.g.click("#ez48gSwapGo"); u.w(1500)
        chk(u.sel() == sel and d in u.dest(), f"直した後に「替える」→ 見本 {n}: {u.sel()}・{u.dest()}"); u.g.close()

    u = done(); n0 = A.sent(); u.sample(2); u.g.click("#ez48gSwapNo"); u.w(800); d = u.dest(); chk(u.sel() == "h4g" and IN in d, f"見本 2 を「やめる」: {u.sel()}・{d}")
    u.go(False); x = u.dlg(); u.w(3000); chk(not x and A.sent() == n0, f"そのまま点検し直しても、外へは送らない（窓 {x}・送った数 {A.sent() - n0}）"); u.g.close()

    u = done(fix=False); n0 = A.sent(); u.ai("s"); u.shut(); chk("h4s" in u.sel() and OUT in u.dest(), f"外部の AI を足した後の 1・2 の画面: {u.sel()}・{u.dest()}")
    u.go(False); chk(u.dlg() == 1, "点検し直す前に、確かめの窓が出る"); u.ans(False); u.w(1500); chk(A.sent() == n0, f"「送らない」では送らない（{A.sent() - n0}）"); chk(IN in u.dest(), f"前の結果の画面では、前に回した先を出す: {u.dest()}"); u.g.close()

    u = done(fix=False); u.step(3); n0 = A.sent(); u.ai("s"); u.g.locator("#ez48sRerun:visible").first.click(); u.w(900); chk(u.dlg() == 1, "板の中の「この設定で点検し直す」でも、確かめの窓が出る"); u.ans(True); u.wait(); chk(A.sent() == n0 + 1 and OUT in u.dest(), f"「送って点検する」では 1 回送り、結果の画面の送り先も替わる（{A.sent() - n0}）{u.dest()}"); u.g.close()

    u = K.UI(B, A, "#demo"); u.g.set_input_files("#file", str(u.file("自分の表.csv", K.own_csv(APP)))); u.w(900); n0 = A.sent()
    chk(u.js("[...document.querySelectorAll('.sp, .cp')].filter(e => e.checked).length") == 0 and u.js("document.querySelectorAll('.sp').length") > 0, "詳しい画面: 外部へ送る印は、初めはどれも外れている")
    live = lambda: u.g.wait_for_function("SLOTS.live && SLOTS.live.data && SLOTS.live.data.done", timeout=90000)
    u.g.click("#btnRun"); u.w(700); x = u.dlg(); live(); chk(not x and A.sent() == n0, f"詳しい画面: 何も替えずに「全部実行する」では送らない（{A.sent() - n0}）"); u.g.close()
    for nm, q in (("Sonnet", ".sp"), ("チャット", ".cp[value=rule]")):
        u = K.UI(B, A, "#demo"); u.g.set_input_files("#file", str(u.file("自分の表.csv", K.own_csv(APP)))); u.w(900); n0 = A.sent()
        u.js("q => { document.querySelectorAll('.sp, .cp').forEach(e => { e.checked = false; }); const e = document.querySelector(q); e.checked = true; e.dispatchEvent(new Event('change', {bubbles: true})); }", q)
        u.g.click("#btnRun"); u.w(1500); chk(u.dlg() == 1, f"詳しい画面の {nm}: 送る前に確かめの窓が出る")
        if u.dlg(): u.ans(False); u.w(1500); chk(A.sent() == n0, f"詳しい画面の {nm}: 「送らない」では送らない"); u.g.click("#btnRun"); u.w(1500); u.ans(True); live(); chk(A.sent() > n0, f"詳しい画面の {nm}: 「送って点検する」で送る（{A.sent() - n0}）")
        u.g.close()

import os, tempfile, urllib.request
os.environ["DEMO_RUNS_DIR"] = tempfile.mkdtemp(prefix="guard_")
sys.path.insert(0, str(APP)); import app
asked, keep = [], (urllib.request.urlopen, app.H4.installed, app.G.experiment_running)
def no_net(rq, *a, **k): asked.append(getattr(rq, "full_url", rq)); raise OSError("試し: 繋がない")
urllib.request.urlopen = no_net
app.H4.installed = lambda base: asked.append(base) or {m["model"] for m in app.H4.MODELS.values()}
app.G.experiment_running = lambda *a: (False, [])
F, Q, stop = "http://127.0.0.1:18434", "http://127.0.0.1:18435", "--allow-real-llm"
for o, q, real in ((F, None, False), (F, Q, False), (F, "http://127.0.0.1:11435", True), (F, "http://127.0.0.1:11434", True), ("http://127.0.0.1:11434", F, True),
                   ("http://127.0.0.1:11435", None, True), (F, "http://example.invalid:9000", True), (F, "http://127.0.0.1", True)):
    app.ARGS.ollama, app.ARGS.ollama_q, app.ARGS.allow_real_llm = o, q, False; asked.clear()
    st, ls = [app.h4_state(k) for k in ("g", "c", "q")], app.local_state()
    if real: chk(not any(ok for ok, _ in st) and all(stop in w for _, w in st) and not ls[0] and stop in ls[1] and not asked, f"守り: --ollama {o}・--ollama-q {q} は、--allow-real-llm 無しでは止まる（口へ問うた数 {len(asked)}）")
    else: chk(all(ok for ok, _ in st) and stop not in ls[1] and asked, f"守り: --ollama {o}・--ollama-q {q} は偽の口＝止めない")
urllib.request.urlopen, app.H4.installed, app.G.experiment_running = keep
print("NG の数", chk.ng); sys.exit(1 if chk.ng else 0)
