"""卒業研究のデモ・研究の部品（公開版）。"""
import csv, io, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import ui_kit as K
APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent; W, H = map(int, (sys.argv[2] if len(sys.argv) > 2 else "1280x720").split("x")); SH = Path(sys.argv[3]) if len(sys.argv) > 3 else None
chk = K.Tally(); rd = lambda t: list(csv.reader(io.StringIO(t.lstrip("\ufeff"))))
def diff(a, b): a, b = rd(a), rd(b); return {(i, a[0][j]): (x, y) for i, (p, q) in enumerate(zip(a, b)) if i for j, (x, y) in enumerate(zip(p, q)) if x != y}
PLAN = """id => { const p = EZ.picks.find(x => x.id === id), cs = p.a.cells || [], cols = EZ.data.table.columns; return cs.filter(c => canFix(c)).map(c => [c.row, c.column, c.fix]); }"""
with K.ui(APP) as (A, B):
    def run(sel, text=None, sid=0):
        u = K.UI(B, A, size=(W, H))
        if sid: u.js("n => document.querySelectorAll('#ezSamples button')[n - 1].click()", sid); u.w(1500)
        else: u.own(text=text)
        u.js("s => { EZ.sel = s; ezReady(); ezGo(); }", sel); u.w(700)
        if u.dlg(): u.ans(True)
        u.wait(); return u
    def cmp(u): u.g.locator("[data-a47=cmp]").first.click(); u.g.wait_for_selector("[data-use49], .use49 button", timeout=15000); u.w(700)
    btn = lambda u, i: u.g.locator(f"[data-use49='{i}']")
    def save(u):
        with u.g.expect_download(timeout=15000) as d: u.g.click("#ez47Save")
        return Path(d.value.path()).read_text(encoding="utf-8-sig")
    shot = lambda u, n: SH and u.g.screenshot(path=str(SH / f"use-{W}-{n}.png"))
    src = K.own_csv(APP)

    u = run(["f0g", "f0s"]); first = u.js("EZ.armId"); chk(first == "f0g", f"最初に開く結果 {first}"); cmp(u); shot(u, "own")
    chk(u.g.locator(".use49 button:visible").count() == 2 and btn(u, "f0s").is_enabled(), "列の頭に、やり方ごとの釦が在る")
    btn(u, "f0s").click(); u.w(900); chk(u.g.locator("#use49Ask").count() == 0, "決めた所が無ければ聞かない"); chk(u.js("[EZ.armId, document.body.dataset.view, document.body.dataset.cmp23 || '']") == ["f0s", "easy", ""] and u.g.locator("#ez47Rev .ez47-items").is_visible(), "点検結果の画面へ戻り、選んだ結果が出る"); shot(u, "back")
    pl = u.js(PLAN, "f0s"); u.js("() => ezApplyAll()"); u.w(500); got = diff(src, save(u)); u.w(600)
    ok = {(r, c): f for r, c, f in pl}; bad = u.js("[...EZ47.bad]"); want = {k: v for k, v in ok.items() if f"{k[0]}\u0001{k[1]}" not in bad}
    chk(len(got) > 0 and {k: v[1] for k, v in got.items()} == want, f"保存した file の直しは、選んだやり方の案と同じ {got}")

    cmp(u); btn(u, "f0g").click(); u.w(500); chk(u.g.locator("#use49Ask").count() == 1, "決めた所が在れば、1 度聞く"); shot(u, "ask"); t = u.g.locator("#use49Ask").inner_text(); chk("Claude Sonnet 5.5・表のみ" in t and "Gemma 4 E4B・表のみ" in t, "窓に、前と次のやり方の名が出る")
    u.g.click("#use49Ask [data-x='']"); u.w(500); chk(u.js("[EZ.armId, EZ.applied.size > 0, document.body.dataset.cmp23]") == ["f0s", True, "1"], "「やめる」では何も替わらない")
    btn(u, "f0g").click(); u.w(400); u.g.click("#use49Ask [data-x=clear]"); u.w(1000); chk(u.js("[EZ.armId, EZ.applied.size, EZ47.keep.size, EZ.saved]") == ["f0g", 0, 0, False], "「外して替える」で、前の決めが全部外れる"); chk(u.g.locator("#ez47Rev [data-a47=self]").count() > 0, "保存した後でも、直す釦がまた出る")
    pl = {(r, c): f for r, c, f in u.js(PLAN, "f0g")}; u.js("() => ezApplyAll()"); u.w(500); bad = u.js("[...EZ47.bad]")
    if u.js("EZ.applied.size"): got = {k: v[1] for k, v in diff(src, save(u)).items()}; chk(got == {k: v for k, v in pl.items() if f"{k[0]}\u0001{k[1]}" not in bad}, f"保存した file に、前のやり方の直しが混ざらない {got}")
    else: chk(len(bad) == len(pl), f"案が全部この列の書き方に合わないので、当てる物が無い（{len(bad)}／{len(pl)}）")

    u.g.close(); u = run(["f0g", "f0s"]); cmp(u); btn(u, "f0s").click(); u.w(900); u.js("() => ezApplyAll()"); u.w(400); n = u.js("EZ.applied.size"); cmp(u); btn(u, "f0g").click(); u.w(400); u.g.click("#use49Ask [data-x=keep]"); u.w(900)
    chk(n > 0 and u.js("[EZ.armId, EZ.applied.size]") == ["f0g", n], f"「残したまま替える」で、前の直し {n} 件が残る"); cmp(u); btn(u, "f0g").click(); u.w(700); chk(u.g.locator("#use49Ask").count() == 0 and u.js("document.body.dataset.view") == "easy", "いま出ている結果と同じ物を押した時は、聞かずに戻る")
    chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()

    r = K.rows(APP)[:0]; u = run(["f0g", "f0s"], K.own_csv(APP).replace("１０３", "103").replace("１２３", "123").replace("広場 ", "広場")); cmp(u)
    chk(btn(u, "f0s").is_disabled() and btn(u, "f0g").is_enabled() and "直す所なし" in u.g.locator("#own49").inner_text(), "直す所が 0 のやり方は、押せない形で訳が出る"); shot(u, "zero"); u.g.close()

    u = run(["f0q", "h4q", "f0s", "h4s"], sid=1); cmp(u); shot(u, "sample"); x = btn(u, "h4s"); chk(x.count() == 1 and x.is_enabled(), "見本の表の列の頭にも釦が在る"); chk("答えが途中で切れた" in u.g.locator("#scoreBox").inner_text() and u.g.locator(".use49 button:disabled:visible").count() == 1, "途中で切れたやり方は、押せない形で訳が出る")
    x.click(); u.w(900); chk(u.js("[EZ.armId, document.body.dataset.view]") == ["h4s", "easy"], "見本でも、選んだ結果で直す画面へ移る"); base = u.js("EZ.csv"); u.js("() => ezApplyAll()"); u.w(500); pl = {(r, c): f for r, c, f in u.js(PLAN, "h4s")}; bad = u.js("[...EZ47.bad]"); got = {k: v[1] for k, v in diff(base, save(u)).items()}; chk(got == {k: v for k, v in pl.items() if f"{k[0]}\u0001{k[1]}" not in bad} and got, f"見本でも、保存した file は選んだ案どおり（{len(got)} か所）")
    over = u.js("document.documentElement.scrollWidth - document.documentElement.clientWidth"); chk(over <= 0, f"横へはみ出さない {over}"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()

    u = K.UI(B, A, "?sample=evac&light=1#demo", size=(W, H)); u.w(4000); chk(u.g.locator(".use49:visible").count() == 0, "研究用の画面を直に開いた時は、釦を出さない"); u.g.close()

    for nm, text in (("CRLF", K.own_csv(APP)), ("LF", K.own_csv(APP).replace("\r\n", "\n"))):
        u = run(["f0g", "f0s"], text); u.js("() => ezApplyAll()"); u.w(500)
        with u.g.expect_download(timeout=15000) as d: u.g.click("#ez47Save")
        raw = Path(d.value.path()).read_bytes(); c, n = raw.count(b"\r\n"), raw.count(b"\n")
        chk(n > 0 and c == (n if nm == "CRLF" else 0), f"{nm} の表を直して保存: 行の数 {n}・うち CRLF {c}")
        if nm == "CRLF": chk(u.js("() => ezEol('a\\r\\nb', 'x,\"1\\n2\"\\ny\\n')") == 'x,"1\n2"\r\ny\r\n', "セルの中の改行は、替えない")
        u.g.close()
print("NG の数", chk.ng); sys.exit(1 if chk.ng else 0)
