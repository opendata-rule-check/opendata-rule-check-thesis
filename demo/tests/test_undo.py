"""卒業研究のデモ・研究の部品（公開版）。"""
import csv, io, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import ui_kit as K
APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent; W, H = map(int, (sys.argv[2] if len(sys.argv) > 2 else "1280x720").split("x")); chk = K.Tally()
CNT = "document.querySelector('#ez47SaveBox .ez47-sm').innerText.replace(/\\s+/g, ' ')"; ST = "() => [[...EZ.applied.keys()].sort().join('｜'), [...EZ47.keep].sort().join('｜')].join(' / ')"
with K.ui(APP) as (A, B):
    def new(text=None): u = K.UI(B, A, size=(W, H)); u.own(text=text or K.own_csv(APP)); u.go(); return u
    def act(u, a, i=None):
        if i is not None: u.js("i => { EZ47.sel = i; EZ47.edit = null; EZ47.render(); }", i); u.w(150)
        u.g.click(f"#ez48Detail [data-a47={a}]"); u.w(300)
    def selfv(u, i, v): act(u, "self", i); u.g.fill("#ez48Detail .ez47-in", v); u.g.click("#ez48Detail [data-a47=selfok]"); u.w(300)
    st = lambda u: (u.js(ST), u.js(CNT)); undo = lambda u: (u.g.click("[data-a47=undo]"), u.w(300))
    def steps(u, w, fs):
        log = [st(u)]
        for f in fs: f(); log.append(st(u))
        for n in range(len(fs) - 1, -1, -1):
            if not u.g.locator("[data-a47=undo]").count(): chk(False, f"{w}: {n + 1} 番目を戻す釦が無い"); return
            undo(u); now = st(u); chk(now == log[n], f"{w}: {n + 1} 番目を戻すと、決める前と同じ {now[1]}" + ("" if now == log[n] else f"（前 {log[n]}・今 {now}）"))
        chk(u.g.locator("[data-a47=undo]").count() == 0, f"{w}: 全部戻すと、戻す釦は無い")
    u = new(); n = u.js("EZ.cur.length"); fx = u.js("EZ.cur.map((c, i) => ezPlanBad || c ? [i, c.fix != null && !c.undecided] : 0).filter(x => x[1]).map(x => x[0])") if u.js("typeof ezPlanBad !== 'undefined'") else u.js("EZ.cur.map((c, i) => [i, c.fix != null && !c.undecided]).filter(x => x[1]).map(x => x[0])"); chk(n >= 3, f"直す所 {n}・案の在る所 {fx}")
    steps(u, "直す → 別の所をそのまま", [lambda: act(u, "fix", fx[0]), lambda: act(u, "keep", fx[1])])
    steps(u, "直す → 同じ所をそのまま", [lambda: act(u, "fix", fx[0]), lambda: act(u, "keep", fx[0])])
    steps(u, "そのまま → 同じ所を直す", [lambda: act(u, "keep", fx[0]), lambda: act(u, "fix", fx[0])])
    steps(u, "そのままだけ", [lambda: act(u, "keep", fx[0])])
    steps(u, "自分で直す → そのまま → ほかを直す", [lambda: selfv(u, fx[0], "試し1"), lambda: act(u, "keep", fx[0]), lambda: act(u, "fix", fx[1])])
    cur = u.js("i => ezOrig(EZ.cur[i].row, EZ.cur[i].column)", fx[0]); steps(u, "自分で直すに今の値を入れる（＝そのまま）", [lambda: act(u, "fix", fx[1]), lambda: selfv(u, fx[0], cur)])
    act(u, "keep", fx[0]); act(u, "keep", fx[0]); a = st(u); undo(u); chk(u.js("EZ47.keep.size") == 0, f"「そのまま」を 2 回押しても、1 回で戻る {a} → {st(u)}")
    s0 = st(u); act(u, "fix", fx[0]); act(u, "keep", fx[0]); s1 = st(u); mod = "Control"; u.g.keyboard.press(f"{mod}+z"); u.w(300); u.g.keyboard.press(f"{mod}+z"); u.w(300); chk(st(u) == s0, f"Ctrl＋Z でも同じ {st(u)}"); u.g.keyboard.press(f"{mod}+y"); u.w(300); u.g.keyboard.press(f"{mod}+y"); u.w(300); chk(st(u) == s1, f"Ctrl＋Y で、「そのまま」の印もやり直せる {st(u)}")
    chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()

    u = new(); act(u, "keep", fx[0]); u.fixall(); a = u.js("EZ.applied.size"); undo(u); chk(u.js("EZ.applied.size") == 0 and u.js("EZ47.keep.size") == 1, f"まとめて直す（{a}）を戻すと、前の「そのまま」は残る"); undo(u); chk(u.js("EZ47.keep.size") == 0, "もう 1 つ戻すと「そのまま」も消える")
    act(u, "fix", fx[0]); act(u, "keep", fx[1]); undo(u); base, want = u.js("EZ.csv"), u.js("i => [EZ.cur[i].row, EZ.cur[i].column, EZ.cur[i].fix]", fx[0])
    with u.g.expect_download(timeout=15000) as d: u.g.click("#ez47Save")
    rd = lambda t: list(csv.reader(io.StringIO(t.lstrip("\ufeff")))); p, q = rd(base), rd(Path(d.value.path()).read_text(encoding="utf-8-sig")); got = [[i, p[0][j], y] for i, (r, s) in enumerate(zip(p, q)) if i for j, (x, y) in enumerate(zip(r, s)) if x != y]; chk(got == [want], f"戻した後に保存した file は、直した 1 か所だけが替わる {got}")
    chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()

    u = K.UI(B, A, size=(W, H)); u.own(); u.js("() => { EZ.sel = ['h4g', 'rv']; ezReady(); }"); u.w(400); u.go(); act(u, "fix", 0); act(u, "keep", 1); s0 = st(u)[0]; u.g.locator("[data-a47=cmp]").first.click(); u.g.wait_for_selector("[data-use49=rv]", timeout=15000); u.w(700); u.g.click("[data-use49=rv]"); u.w(500); u.g.click("#use49Ask [data-x=clear]"); u.w(1000)
    chk(st(u)[0] == " / ", f"外すと、直しも印も無い {st(u)}"); u.g.keyboard.press("Control+z"); u.w(400); chk(st(u)[0] == s0, f"戻すと、両方が戻る {st(u)}"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
print("NG の数", chk.ng); sys.exit(1 if chk.ng else 0)
