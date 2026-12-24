"""卒業研究のデモ・研究の部品（公開版）。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import ui_kit as K
APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent; W, H = map(int, (sys.argv[2] if len(sys.argv) > 2 else "1280x720").split("x")); SH = Path(sys.argv[3]) if len(sys.argv) > 3 else None
chk = K.Tally()

HEADS = "() => [...document.querySelector('#scoreBox table').tHead.rows[0].cells].filter(c => c.querySelector('[data-mk]')).map(c => [c.querySelector('[data-mk]').dataset.mk, !!c.querySelector('.mk-fake')])"
RANK = "() => [...document.querySelectorAll('#scoreBox table.rank tbody tr')].map(r => [r.querySelector('[data-mk]').dataset.mk, !!r.querySelector('.mk-fake')])"
ARMS = "() => [...document.querySelectorAll('#armTbl tbody tr[data-uid]')].map(r => [r.querySelector('[data-mk]').dataset.mk, !!r.querySelector('.mk-fake'), r.dataset.uid.split(':')[1]])"
FOOT = "() => document.querySelector('#ezFoot').textContent"
META_TXT = "() => document.querySelector('#runMeta').textContent"
with K.ui(APP) as (A, B):
    def run(sid, sel):
        u = K.UI(B, A, size=(W, H)); u.js("n => document.querySelectorAll('#ezSamples button')[n - 1].click()", sid); u.w(1500)
        u.js("s => { EZ.sel = s; ezReady(); ezGo(); }", sel); u.w(700)
        if u.dlg(): u.ans(True)
        u.wait(); return u
    def cmp(u): u.g.locator("[data-a47=cmp]").first.click(); u.g.wait_for_selector("#scoreBox table.rank", state="attached", timeout=15000); u.w(900)
    shot = lambda u, n: SH and u.g.screenshot(path=str(SH / f"fake-{W}-{n}.png"))
    fake_marks = lambda xs: [x[1] for x in xs]
    def again(u, how):
        u.js("() => { document.querySelector('#csv').value = EZ.csv; SLOTS.live = null; SLOTS.record = null; SLOTS.replay = null; }")
        u.js("how => how === 'last' ? fromRecord() : replay()", how)
        u.g.wait_for_function("k => SLOTS[k] && SLOTS[k].data && SLOTS[k].data.done", arg="record" if how == "last" else "replay", timeout=60000); u.w(900)

    u = run(1, ["rv", "h4g", "f0s"]); cmp(u); shot(u, "s1-cmp")
    heads, rank = u.js(HEADS), u.js(RANK); rec = [x for x in heads if x[0] == "record"]
    chk(len(rec) == 2 and not any(fake_marks(rec)), f"見本 1 の比べ: 実験の記録の 2 列に札が無い {heads}")
    chk(len([x for x in rank if x[0] == "record"]) == 2 and not any(fake_marks(rank)), f"見本 1 の順位の表: 札が無い {rank}")
    arms = u.js(ARMS); chk([x[0] for x in arms].count("record") == 2 and not any(fake_marks(arms)), f"見本 1 の研究用の表: 札が無い {arms}")
    meta = u.js(META_TXT); chk("試験用" not in meta and "偽物" not in meta, f"見本 1 の表の上の注に、試験用・偽物の字が無い")
    chk(u.js(FOOT) == "", "見本 1 の結果の足に、試しの接続の文が無い")
    txt = u.js("() => document.body.textContent.includes('実験で回した AI の答えの記録')"); chk(txt and not u.js("() => [...document.querySelectorAll('#ez47Rev, .ez47-chips, #ez47Main')].some(e => e.textContent.includes('AI（見本の答え）'))"), "見本 1 の点検の条件は、実験の記録と書く（見本の答えと書かない）")
    for how, ja in (("last", "前回の結果"), ("replay", "記録の再現")):
        again(u, how); arms = u.js(ARMS); ai = [x for x in arms if x[2].startswith(("H4|", "FIN|")) and x[2] != "H4|none"]
        chk(len(ai) == 2 and not any(fake_marks(ai)), f"見本 1 を{ja}で出し直しても、実験の記録の列に札が無い {arms}")
    u.g.locator("#ez47FkB").hover(); u.g.wait_for_selector(".ez48t-tip, #ez48Tip:not([hidden])", state="visible", timeout=8000); u.w(400); shot(u, "s1-tip")
    tip = u.js("() => [...document.querySelectorAll('.ez48t-tip, #ez48Tip')].filter(e => e.getClientRects().length).map(e => e.textContent).join(' / ')")
    chk("「記録」の列は、本物の実験の答えです。" in tip, f"「見本の答えで動作中」の吹き出しに、記録の列は本物と書いてある: {tip}")
    chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()

    u = run(2, ["rv", "f0g", "f0s"]); cmp(u); shot(u, "s2-cmp")
    heads, rank = u.js(HEADS), u.js(RANK); live = [x for x in heads if x[0] == "live"]
    chk(sorted(fake_marks(live)) == [False, True, True], f"見本 2 の比べ: 偽の口で実行した AI の 2 列に札が在り、検査プログラムの列には無い {heads}")
    chk(sum(fake_marks(rank)) == 2, f"見本 2 の順位の表: 札が 2 つ {rank}")
    meta = u.js(META_TXT); chk("試験用" in meta and "偽物" in meta, "見本 2 の表の上の注に、試験用・偽物の字が在る")
    chk("試しの接続" in u.js(FOOT), "見本 2 の結果の足の文は、そのまま残る")
    for how, ja in (("last", "前回の結果"), ("replay", "記録の再現")):
        again(u, how); arms = u.js(ARMS); ai = [x for x in arms if x[2].startswith(("H4|", "FIN|")) and x[2] != "H4|none"]
        chk(len(ai) == 2 and all(fake_marks(ai)), f"偽の口の結果を{ja}で出し直すと、札は残る {arms}")
        if how == "last":
            son = [x for x in arms if x[2].startswith("FIN|claude-sonnet")]; flag = u.js("() => SLOTS.record.data.arms.filter(a => a.kind === 'sonnet').map(a => a.fake ?? null)")
            chk(len(son) == 1 and son[0][0] == "record" and son[0][1], f"偽の口で実行した Sonnet を「前回の結果を表示」で出すと、札が残る（この腕の a.fake={flag}）{son}")
    chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
print("NG の数", chk.ng); sys.exit(1 if chk.ng else 0)
