"""卒業研究のデモ・研究の部品（公開版）。"""
import csv, io, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import ui_kit as K
APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent; SIZES = sys.argv[2:3] or ["1280x720", "1920x1080"]; SH = Path(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3] != "-" else None; ONLY = sys.argv[4] if len(sys.argv) > 4 else ""; chk = K.Tally()
NOTE = "直した後の値を確かめられなかったので、直す値を出していない。"; BADTX = "書き方に合わない"

HOOK = """window.T = {mode: 'ok', n: 0, now: 0, max: 0}; { const f = window.fetch; window.fetch = async (u, o) => { if (!String(u).endsWith('/api/apply')) return f(u, o); T.max = Math.max(T.max, ++T.now); try { return await g(u, o); } finally { T.now--; } }; const g = async (u, o) => { const k = ++T.n, m = T.mode, J = (x, s) => new Response(JSON.stringify(x), {status: s, headers: {'Content-Type': 'application/json'}});
  if (m === '500' || (m === 'once' && k === 1)) return J({error: '試しの失敗'}, 500);
  if (m.startsWith('slow')) await new Promise(r => setTimeout(r, 2000));
  const r = await f(u, o); if (m !== 'norc' && m !== 'slowbad') return r; const j = await r.json(), b = JSON.parse(o.body).fixes[0]; if (m === 'norc') delete j.recheck; else j.recheck.cells.push({row: b.row, column: b.column}); return J(j, 200); }; }"""
SEE = """() => ({n: EZ.cur.length, vals: document.querySelectorAll('#ez47Rev tr.ez47-it .dz-val--new').length, wait: [...document.querySelectorAll('#ez47Rev tr.ez47-it')].filter(r => r.textContent.includes('確かめ中')).length, calls: T.n, on: EZ.applied.size, note: document.querySelectorAll('#ez53Na').length, tx: document.getElementById('ez47Rev').innerText,
  bulk: (document.querySelector("#ez47Rev [data-a47='fixrest']") || {textContent: ''}).textContent, fix: document.querySelectorAll("#ez47Rev [data-a47='fix'], #ez47Rev [data-a47='gfix']").length, hand: document.querySelectorAll("#ez48Detail [data-a47='self'], #ez48Detail [data-a47='keep']").length})"""
for size in SIZES:
    W, H = map(int, size.split("x"))
    with K.ui(APP) as (A, B):
        def start(mode, auto=False, sel=("rv",), settle=True):
            u = K.UI(B, A, size=(W, H)); u.g.set_default_timeout(5000); u.js(HOOK); u.own()
            if auto: u.g.click("#ez41Tg"); u.w(500); u.g.click("#ez48sSb-ez411Apply-auto"); u.w(300); u.shut(); assert u.js("EZ411.apply") == "auto"
            u.js("([m, s]) => { T.mode = m; EZ.sel = s; ezReady(); ezGo(); }", [mode, list(sel)]); u.g.wait_for_function("EZ.picks && EZ.picks.length && !EZ.running", timeout=90000); u.w(300)
            if settle: u.g.wait_for_function("EZ47.vstate !== 'wait'", timeout=20000); u.w(400)
            return u
        def part(name, f):
            try: f(f"{size} {name}")
            except Exception as e: chk(False, f"{size} {name}: 途中で止まった {type(e).__name__} {str(e).splitlines()[0][:120]}")
        def closed(u, w):
            s = u.js(SEE); chk(s["n"] >= 3 and s["vals"] == 0 and s["fix"] == 0 and s["bulk"] == "", f"{w}: 候補 {s['n']} 件に、直した後の値 {s['vals']}・「直す」の釦 {s['fix']}・まとめて直す釦「{s['bulk']}」（どれも無い）")
            chk(s["note"] == 1 and s["tx"].count(NOTE) == 1 and BADTX not in s["tx"], f"{w}: 知らせは 1 か所・「書き方に合わない」とは言わない（知らせ {s['tx'].count(NOTE)}）"); chk(s["hand"] == 2 and "「直す」を 1 件でも" not in s["tx"], f"{w}: 「自分で直す」「そのまま」は選べる・無い釦を案内しない")
            chk(s["calls"] == 2, f"{w}: 打ち直しは 1 回だけ（打った回数 {s['calls']}）"); return s
        def again(u): u.g.click("#ez47Rev [data-a47='vagain']"); u.g.wait_for_function("EZ47.vstate !== 'wait'", timeout=20000); u.w(500)
        def end(u, w): chk(not u.errs, f"{w}: JS の誤り {u.errs[:2]}"); u.g.close()

        def p1(w):
            u = start("500"); s = closed(u, w); SH and u.g.screenshot(path=str(SH / f"recheck-{W}-fail.png"))
            u.js("() => { ezApplyAll(); ezToggle(0); }"); u.w(200); chk(u.js("EZ.applied.size") == 0, f"{w}: 前の層の「全部直す」「直す」からも当たらない"); u.g.click("#ez48Detail [data-a47='self']"); u.g.fill("#ez48Detail .ez47-in", "テスト"); u.g.click("#ez48Detail [data-a47='selfok']"); u.w(300)
            again(u); chk(u.js(SEE)["note"] == 1, f"{w}: もう一度確かめてまた失敗なら、知らせが残る"); u.js("T.mode = 'ok'"); again(u); t = u.js(SEE); m = u.js("EZ.cur.filter(canFix).length")
            chk(t["note"] == 0 and t["vals"] >= m and t["bulk"] == f"まだ決めていない {m - 1} 件をまとめて「直す」", f"{w}: もう一度確かめて通ると、値が出て、まとめて直せる「{t['bulk']}」"); chk(t["on"] == 1 and "テスト" in t["tx"], f"{w}: 自分で入れた値は残る"); end(u, w)
        def p2(w):
            u = start("norc", auto=True); s = closed(u, w); chk(s["on"] == 0, f"{w}: すぐ直すでも、確かめていない値は当てない（当てた {s['on']} 件）")
            k = u.js("() => { const c = EZ.cur[EZ47.sel]; return EZK(c.row, c.column); }"); u.g.click("#ez48Detail [data-a47='keep']"); u.w(200); u.js("T.mode = 'ok'"); again(u); m = u.js("EZ.cur.filter(ez411Sure).length"); o = u.js("k => [EZ.applied.size, EZ.applied.has(k), EZ47.keep.has(k)]", k)
            chk(o == [m - 1, False, True], f"{w}: 確かめ直せた時にすぐ直す。先に「そのまま」にした所は替えない {o}（望む {m - 1} 件）"); end(u, w)
        def p3(w):
            u = start("once"); s = u.js(SEE); m = u.js("EZ.cur.filter(canFix).length"); chk(s["calls"] == 2 and s["note"] == 0 and s["vals"] == m and s["bulk"] == f"まだ決めていない {m} 件をまとめて「直す」", f"{w}: 打ち直して通れば、ふだんと同じ画面（打った回数 {s['calls']}・値 {s['vals']}／{m}）")
            u.fixall(); u.js("() => { T.mode = '500'; EZ47.vkey = ''; EZ47.render(); }"); u.g.wait_for_function("EZ47.vstate === 'na'", timeout=20000); u.w(300); s = u.js(SEE); chk(s["on"] == m and s["vals"] == m, f"{w}: 確かめて当てた後の失敗では、表に入っている値を出したまま（{s['vals']}／{m}）"); end(u, w)
        def p4(w):
            u = start("slow", auto=True, settle=False); s = u.js(SEE); m = u.js("EZ.cur.filter(ez411Sure).length"); chk(u.js("EZ47.vstate") == "wait" and s["on"] == 0 and s["wait"] == u.js("EZ.cur.filter(canFix).length"), f"{w}: 確かめ直しの間は、まだ当てない（当てた {s['on']} 件・「確かめ中」{s['wait']} 件）")
            u.g.wait_for_function("EZ47.vstate !== 'wait'", timeout=20000); u.w(400); s = u.js(SEE); chk(s["on"] == m > 0 and s["calls"] == 1, f"{w}: 終わると、通った {m} 件を当てる（当てた {s['on']} 件・打った回数 {s['calls']}）"); end(u, w)
        def p5(w):
            u = start("slowbad", auto=True); s = u.js(SEE); m = u.js("EZ.cur.filter(ez411Sure).length"); b = u.js("() => { const c = EZ.cur.find(canFix); return [c.row, c.column, c.value, EZ.applied.has(EZK(c.row, c.column))]; }"); chk(s["on"] == m - 1 and not b[3], f"{w}: 決まりに合わない案は当てない（当てた {s['on']} 件・望む {m - 1} 件）")
            u.js("() => { EZ47.sel = EZ.cur.findIndex(canFix); EZ47.render(); }"); u.w(200); s = u.js(SEE); chk(BADTX in s["tx"] and s["note"] == 0, f"{w}: 合わない案の説明は前のまま・失敗の知らせは出さない"); u.js("T.mode = 'ok'")
            with u.g.expect_download() as d: u.g.click("#ez47Save")
            t = list(csv.DictReader(io.StringIO(Path(d.value.path()).read_text(encoding="utf-8-sig")))); chk(t[b[0] - 1][b[1]] == b[2], f"{w}: 保存した表でも、その所は元の値"); end(u, w)
        def p6(w):
            u = start("slow", auto=True, sel=("rv", "h4q"), settle=False); a = u.js("EZ.armId"); u.js("() => { ezShowOne('rv'); ezAfterChange(); }"); u.g.wait_for_function("EZ47.vstate === 'ok'", timeout=20000); u.w(400)
            o = u.js("() => [EZ.applied.size === EZ.cur.filter(ez411Sure).length && EZ.applied.size > 0, [...EZ.applied.values()].every(e => e.mid === 'rv')]"); chk(a == "h4q" and o == [True, True], f"{w}: 待つ間にやり方を替えると、開いている結果の、通った値だけを当てる {o}"); end(u, w)
            u = start("slow", auto=True, settle=False); u.js("ezResetResult()"); u.w(2600); chk(u.js("EZ.applied.size") == 0, f"{w}: 待つ間に結果を閉じると、何も当てない"); end(u, w)
        CMP = """() => { const e = document.getElementById('own49'), b = [...e.querySelectorAll('tbody tr')].map(r => [...r.cells].map(c => c.innerText.replace(/\\s+/g, ' ').trim())); return {tx: e.innerText, all: document.getElementById('sec6').innerText, val: b.flat().filter(x => x.startsWith('→')).length, wait: b.flat().filter(x => x === '確かめ中…').length, none: b.flat().filter(x => x === '指した（直す値なし）').length, kind: b.slice(0, -2).map(x => x[2]), foot: b[b.length - 1].slice(1), calls: T.n}; }"""
        def cmpv(mode):
            u = start("ok", sel=("rv", "h4q")); u.js("m => { T.mode = m; T.n = 0; }", mode); u.g.locator("[data-a47=cmp]").first.click(); u.g.wait_for_selector("#own49", timeout=15000); return u
        def done(u): u.g.wait_for_function("!document.getElementById('own49').innerText.includes('確かめ中')", timeout=20000); u.w(300); return u.js(CMP)
        def p7(w):
            u = cmpv("slowbad"); u.w(500); s = u.js(CMP); chk(s["val"] == 0 and s["wait"] > 0, f"{w}: 待つ間は「確かめ中」で、値を出さない（値 {s['val']}・確かめ中 {s['wait']}）"); s = done(u); v = u.js("EZ.cur.find(canFix).fix")
            chk(s["val"] == 6 and s["none"] == 2 and s["foot"] == ["3", "3"], f"{w}: 合わない案だけ「指した（直す値なし）」（値 {s['val']}・直す値なし {s['none']}・直す値のある所 {s['foot']}）"); chk(v not in s["all"], f"{w}: 比べの画面のどこにも、合わない値「{v}」が出ない"); chk(s["kind"] == ["直す値なし"] + ["✓ 同じ案"] * 3 and u.g.locator("#own49Na").count() == 0, f"{w}: 比べの印 {s['kind']}")
            SH and u.g.screenshot(path=str(SH / f"recheck-{W}-cmp-bad.png")); u.g.click("#cmp23Back"); u.w(500); u.g.locator("[data-a47=cmp]").first.click(); u.g.wait_for_selector("#own49", timeout=15000); u.w(600); t = u.js(CMP); chk(s["calls"] == t["calls"] == 2 and t["val"] == 6, f"{w}: 確かめるのはやり方ごとに 1 回だけ・開き直しても打たない（打った回数 {t['calls']}）")
            u.g.locator("#own49 [data-use49='rv']").click(); u.g.wait_for_function("EZ47.vstate === 'ok' && EZ.armId === 'rv'", timeout=20000); chk(u.js("document.body.dataset.view") == "easy", f"{w}: 「この結果で直す」は前のまま動く"); chk(u.js("T.max") == 1, f"{w}: 確かめ直しは 1 つずつ頼む（同時に頼むと server の答えが揺れる。同時の数 {u.js('T.max')}）"); end(u, w)
        def p8(w):
            u = cmpv("500"); u.w(700); s = done(u); chk(s["val"] == 0 and s["none"] == 8 and s["foot"] == ["0", "0"], f"{w}: 直す値を 1 つも出さない（値 {s['val']}・直す値なし {s['none']}）"); chk(s["tx"].count(NOTE) == 1 and s["calls"] == 4, f"{w}: 一覧と同じ知らせが 1 か所・打ち直しは 1 回だけ（打った回数 {s['calls']}＝やり方 2 つ × 2）"); chk(s["kind"] == ["比べられない"] * 4, f"{w}: 確かめられなかった案を「同じ」「違う」と言わない {s['kind']}"); SH and u.g.screenshot(path=str(SH / f"recheck-{W}-cmp-fail.png"))
            u.js("T.mode = 'ok'"); u.g.click("[data-own49again]"); s = done(u); chk(s["val"] == 8 and s["foot"] == ["4", "4"] and NOTE not in s["tx"], f"{w}: もう一度確かめて通ると、値が出る（値 {s['val']}）"); end(u, w)
        for n, f in (("①失敗", p1), ("②欠けた返り", p2), ("③1回目だけ失敗", p3), ("④遅い返り", p4), ("④合わない案", p5), ("⑤待つ間の替え", p6), ("⑥比べの表・合わない案", p7), ("⑦比べの表・失敗", p8)): part(n, f) if not ONLY or n[0] in ONLY else None
        chk(A.sent() == 0, f"{size}: 外部の AI を呼んだ回数 {A.sent()}")
print("NG の数", chk.ng); sys.exit(1 if chk.ng else 0)
