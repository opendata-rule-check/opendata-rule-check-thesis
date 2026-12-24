"""卒業研究のデモ・研究の部品（公開版）。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import ui_kit as K
HERE = Path(__file__).resolve().parent; APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HERE.parent; W, H = map(int, (sys.argv[2] if len(sys.argv) > 2 else "1280x720").split("x")); SH = Path(sys.argv[3]) if len(sys.argv) > 3 else None; chk = K.Tally()
HOOK = (HERE / "test_recheck_fail.py").read_text(encoding="utf-8").split('HOOK = """')[1].split('"""')[0]

SEE = """() => { const tx = document.body.innerText, row = c => [...document.querySelectorAll('#ez47Rev tr.ez47-it')].find(r => EZ.cur[+r.dataset.i47] === c); return {tx, all: EZ.cur.filter(canFix).map(c => { const r = row(c); return [c.fix, !!EZ47.fixOk(c), r && r.offsetHeight ? [...r.querySelectorAll('.dz-val--new')].filter(e => e.offsetHeight && e.innerText.trim() === c.fix).length : 0, tx.split(c.fix).length - 1, ezAiUse(c) === 'fix', !!r && r.offsetHeight > 0 && r.innerText.includes('AI の案')]; })}; }"""
with K.ui(APP) as (A, B):
    def paper(u, what):
        u.js("() => window.dispatchEvent(new Event('beforeprint'))"); u.g.emulate_media(media="print"); u.w(400); o = u.js(SEE)
        if SH: u.g.screenshot(path=str(SH / f"print-{W}-{what}.png"), full_page=True)
        u.g.emulate_media(media="screen"); u.js("() => window.dispatchEvent(new Event('afterprint'))"); u.w(200); return o
    for mode, want in (("ok", 4), ("slowbad", 3), ("500", 0)):
        u = K.UI(B, A, size=(W, H)); u.js(HOOK); u.own(); u.js("m => { T.mode = m; EZ.sel = ['rv']; ezReady(); ezGo(); }", mode); u.g.wait_for_function("EZ.picks && EZ.picks.length && !EZ.running && EZ47.vstate !== 'wait'", timeout=90000); u.w(500); o = paper(u, mode)
        good, bad = [x for x in o["all"] if x[1]], [x for x in o["all"] if not x[1] and x[0] != "試し中広場"]
        chk(len(o["all"]) == 4 and len(good) == want and all(x[2] == 1 for x in good), f"{mode}: 通った値 {len(good)} 件（望む {want}）は、どれも紙に 1 回ずつ出る"); chk(all(x[2] == 0 for x in o["all"] if not x[1]) and all(x[3] == 0 for x in bad), f"{mode}: 通っていない値 {4 - len(good)} 件は、紙のどこにも出ない {[x[0] for x in bad if x[3]] or ''}"); chk(not u.errs, f"{mode}: JS の誤り {u.errs[:2]}"); u.g.close()
    u = K.UI(B, A, size=(W, H)); u.js("() => document.querySelectorAll('#ezSamples button')[0].click()"); u.w(1500); u.js("() => { EZ.sel = ['h4q']; ezReady(); ezGo(); }"); u.w(700)
    if u.dlg(): u.ans(True)
    u.wait(); u.g.wait_for_function("EZ47.vstate !== 'wait'", timeout=20000); o = paper(u, "s1"); chk(sum(x[4] for x in o["all"]) == 1 and all(x[4] == x[5] for x in o["all"]), f"見本 1・Qwen4 の表＋ハーネス: 「AI の案」の札は、AI の答えを使った {sum(x[4] for x in o['all'])} 件だけに付く")
    u.fixall(); o = paper(u, "s1fixed"); chk("直す" in o["tx"] and all(x[2] == 1 for x in o["all"]), f"見本 1: まとめて直した後も、直した値が 1 回ずつ出る（{len(o['all'])} 件）"); chk(A.sent() == 0, f"外部の AI を呼んだ回数 {A.sent()}"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
print("NG の数", chk.ng); sys.exit(1 if chk.ng else 0)
