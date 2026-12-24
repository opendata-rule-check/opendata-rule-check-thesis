"""卒業研究のデモ・研究の部品（公開版）。"""
import subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent))
import test_ng_screens as NG
from test_ng_screens import K, SC, chk, go, h2, main, one, own, shot, stay, with_srv
SC.clear()
def fake_up(s, up, *oa):
    if up: s.f = subprocess.Popen([sys.executable, "-I", "-B", str(NG.T / "fake_ollama2.py"), "--port", str(s.op), "--extra-tags", K.EXTRA, *oa], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); s.kids.append(s.f); time.sleep(1.2)
    else: s.f.terminate(); s.f.wait(20)
@with_srv(["--mode", "noloc"])
def 場所の無い指摘だけの答え(s, new):
    u = new(); u.own(text=own())
    for k in ("h4g", "f0g", "f4g"): go(u, [k]); chk(stay(u)[0] == "err" and "AI の答えが読めなかったので、結果を出していません" in main(u), f"{k}: 済みと出さず、読めない答えとして止める {stay(u)}")
    one(u, "場所の無い答え"); shot(u, "v410-noloc"); go(u, ["h4g", "rv"]); chk(stay(u)[0] == "res" and "結果を出せなかった（答えが読めなかった）" in main(u), "ほかのやり方の結果は出て、出せなかった方の訳が 1 行で出る"); u.g.close()
@with_srv()
def 一瞬使えない時(s, new):
    u = new(); u.own(text=own()); u.ai("c"); u.shut(); chk(u.sel() == "h4g,h4c", f"自分で 2 つ選ぶ {u.sel()}"); fake_up(s, 0); go(u); t = main(u)
    chk(u.sel() == "h4g,h4c" and h2(u) == "点検を始められませんでした" and "いまは使えません（AI とつながらない）" in t and "選び方は替えていません" in t, f"始める時に使えない: 選びは残り、訳を言う {u.sel()}・{h2(u)}"); one(u, "使えない時"); shot(u, "v410-busy")
    go(u); chk(u.sel() == "h4g,h4c" and not u.js("EZ.running"), "もう一度押しても、ほかの物で始まらない")
    u.g.click("#ez41Tg"); u.w(500); st = u.js("() => [...document.querySelectorAll('[data-t23]')].map(b => [b.id.replace('ez48sT-', ''), b.getAttribute('aria-checked'), b.getAttribute('aria-disabled') || String(b.disabled)].join(':'))"); chk(any(x.startswith("m-s:false:false") for x in st), f"使えない物を選んだままでも、外部の AI を足せる {st}")
    u.js("() => document.querySelector('#ez48sT-m-s').click()"); u.w(400); chk("h4g" in u.sel() and "h4s" in u.sel(), f"足しても、元の選びは残る {u.sel()}"); u.js("() => document.querySelector('#ez48sT-m-s').click()"); u.w(300); u.shut(); chk(u.sel() == "h4g,h4c", f"元へ戻せる {u.sel()}")
    fake_up(s, 1); go(u); chk(stay(u)[0] == "res" and u.js("EZ.picks.map(p => p.id + (p.a ? '' : '×')).join()") == "h4g,h4c", f"戻ったら、選んだ 2 つで結果が出る {u.js('EZ.picks && EZ.picks.map(p => p.id).join()')}"); u.g.close()
    u = new(); u.own(text=own()); fake_up(s, 0); go(u); chk(u.sel() == "h4g", "既定のままでも、始める時に黙って替えない"); u.g.click("#ez41Tg"); u.w(500); u.js("() => { document.querySelector('[data-t23=none]').click(); }"); u.w(300); a = u.sel(); u.js("() => document.querySelector('#ez48sT-m-g').click()"); u.w(300); u.shut(); go(u); chk(u.sel() == "rv" and stay(u)[0] == "res", f"「AI を使わない」へは自分で替えられる {a} → {u.sel()}"); u.g.close()
    u = new(); u.own(text=own()); t = main(u); chk(u.sel() == "rv" and "選び方を替えた" in t, "表を読んだ時に使えなければ、今までどおり字で知らせて替える"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close(); fake_up(s, 1)
@with_srv()
def まとめて走らせる窓(s, new):
    u = new(); box = lambda: u.js("() => Object.fromEntries([...document.querySelectorAll('#ezPane-run input')].map(x => [x.value, (x.checked ? '選' : '') + (x.disabled ? '不可' : '')]))")
    opn = lambda: (u.js("ez40Open()"), u.w(900)); cl = lambda: (u.g.click("#ezDemoClose"), u.w(300)); tick = lambda v: (u.g.locator(f"#ezPane-run input[value='{v}']").click(), u.w(150))
    fake_up(s, 0); opn(); b = box(); chk(b["h4g"] == "不可" and b["rv"] == "選", f"AI が使えない時に開く: {b['h4g']}・{b['rv']}"); cl(); fake_up(s, 1); opn(); b = box(); chk(b["h4g"] == "選", f"使えるようになった後に開き直すと、既定の選びが戻る {b['h4g']}")
    tick("evac"); tick("f0g"); tick("rv"); cl(); opn(); b = box(); chk((b["evac"], b["evac2"], b["f0g"], b["h4g"], b["rv"]) == ("", "選", "選", "選", ""), f"開き直しても選びが残る {b}")
    cl(); fake_up(s, 0); opn(); b = box(); chk(b["f0g"] == "不可" and b["h4g"] == "不可", "使えなくなった事が印に出る"); tick("rv"); cl(); fake_up(s, 1); opn(); b = box(); chk((b["f0g"], b["h4g"], b["rv"]) == ("選", "選", "選"), f"戻ったら、前の選びに足した物を加えた形 {b['f0g']}・{b['h4g']}・{b['rv']}")
    u.g.click("#ezDmGo"); u.g.wait_for_function("!EZ40.busy", timeout=90000); u.w(500); g0 = u.js("document.querySelector('#ezDmProg').textContent"); cl(); opn(); g1 = u.js("document.querySelector('#ezDmProg').textContent"); chk(g0 == g1 and "済み" in g1, f"開き直しても、前の進みは残る {g0!r}／{g1!r}"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
@with_srv()
def まとめて走らせた結果で直す(s, new):
    u = new(); u.js("ez40Open()"); u.w(900); u.js("() => document.querySelectorAll('#ezPane-run input').forEach(x => { x.checked = ['evac', 'evac2', 'h4g', 'h4s', 'rv'].includes(x.value); })"); u.js("ez40Run()"); u.g.wait_for_function("!EZ40.busy", timeout=120000); u.w(500)
    n = s.sent(); bs = u.js("[...document.querySelectorAll('[data-use50]')].map(b => b.dataset.use50 + (b.disabled ? '×' : ''))"); chk(len(bs) == 6, f"比べの列の頭に釦が出る {bs}"); shot(u, "v410-batch"); q = u.js("[...document.querySelectorAll('.ez-dm-mx .ez-dm-sc')].map(e => e.scrollWidth - e.clientWidth)"); chk(max(q) <= 0, f"表が横へはみ出さない {q}")
    want = u.js("EZ40.runs.filter(r => r.sid === 'evac2' && r.cid === 'rv')[0].n"); u.g.locator("[data-use50='evac2|rv']").click(); u.w(2500); t = main(u); chk(stay(u)[0] == "res" and u.js("EZ.armId") == "rv" and u.js("EZ.cur.length") == want and u.js("EZ.sid") == "evac2", f"見本 2 の「AI を使わない」の結果で直す画面が開く（{want} 件）"); chk(s.sent() == n, "新しく AI へ送らない"); chk(u.g.locator("#ezDemo[open]").count() == 0, "窓は閉じる"); shot(u, "v410-batch-res")
    u.fixall(); d = u.js("EZ.applied.size"); chk(d > 0, f"まとめて直せる {d}"); u.g.locator("[data-a47=cmp]").first.click(); u.w(2500); chk("3" in u.js("String(document.querySelectorAll('#scoreBox table.rank tbody tr').length)"), "「結果を比べる」に同じ 3 つが並ぶ"); u.g.click("#cmp23Back"); u.w(700)
    u.js("ez40Open()"); u.w(700); u.js("ez40Tab('diff')"); u.g.locator("[data-use50='evac|h4s']").click(); u.w(600); chk(f"の決め {d} 件は消えます" in u.js("(document.querySelector('#use49Ask') || {}).innerText || ''"), "決めた物が在る時は、消える事を先に言う"); shot(u, "v410-batch-ask"); u.g.locator("#use49Ask [data-x='']").click(); u.w(400); chk(u.js("EZ.applied.size") == d and u.js("EZ.sid") == "evac2", "やめると、決めた物は残る")
    u.g.locator("[data-use50='evac|h4s']").click(); u.w(500); u.g.locator("#use49Ask [data-x=clear]").click(); u.w(2500); chk(u.js("[EZ.sid, EZ.armId, EZ.applied.size]") == ["evac", "h4s", 0], f"見本 1 の結果へ替わる {u.js('[EZ.sid, EZ.armId, EZ.applied.size, (EZ.picks || []).map(p => p.id + !!p.a).join()]')}"); chk(u.js("EZ.sel.join()") == "h4g,h4s,rv" or set(u.js("EZ.sel")) == {"h4g", "h4s", "rv"}, f"点検し直す時の選びは、まとめて走らせた物 {u.sel()}")
    u.fixall(); n1 = u.js("EZ.applied.size"); u.js("ez40Open()"); u.w(700); u.js("ez40Tab('diff')"); u.g.locator("[data-use50='evac|h4g']").click(); u.w(500); u.g.locator("#use49Ask [data-x=clear]").click(); u.w(2500); chk(n1 > 0 and u.js("[EZ.sid, EZ.armId, EZ.applied.size]") == ["evac", "h4g", 0], f"同じ見本の、ほかのやり方へも替わる（前の決め {n1} 件は外れる）")
    u.own(text=own()); go(u, ["h4g"]); chk(stay(u)[0] == "res", "その後に自分の表も点検できる"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
@with_srv()
def 残したまま替える(s, new):
    u = new(); u.own(text=own()); go(u, ["f0g", "f0s"]); u.fixeach(); a = u.js("EZ.armId")
    b = "f0s" if a == "f0g" else "f0g"; u.g.locator("[data-a47=cmp]").first.click(); u.w(2500); u.g.locator(f"[data-use49='{b}']").click(); u.w(500); u.g.locator("#use49Ask [data-x=keep]").click(); u.w(1500)
    k = u.js("() => { const i = EZ.cur.findIndex(c => { const e = EZ.applied.get(EZK(c.row, c.column)); return e && canFix(c) && e.after !== c.fix; }); if (i < 0) return null; const c = EZ.cur[i]; document.querySelector(`tr[data-i47='${i}']`).click(); return [EZ.applied.get(EZK(c.row, c.column)).after, c.fix, i]; }"); u.w(500)
    if not chk(bool(k), f"案の違う所が在る {k}"): return
    v = u.js("i => [document.querySelector('.ez47-new').innerText, document.querySelector(`tr[data-i47='${i}'] .dz-val--new`).innerText, document.querySelector('.ez47-st').innerText]", k[2]); chk(v[0] == v[1] == k[0], f"右の「直した後」と左の一覧が同じ値 {v[:2]}"); chk(k[1] in v[2] and "いま表示中のやり方の案は" in v[2], f"いまのやり方の案も字で出る: {v[2]}"); shot(u, "v410-keep")
    u.g.locator("[data-a47=save]").first.click(); u.w(900); chk(k[0] in u.js("EZ.lastCsv || ''") or k[0] in u.js("JSON.stringify([...EZ.applied.values()].map(e => e.after))"), "保存される値も前に決めた値"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
@with_srv(NG.SLOW)
def 前の点検の遅れた答え(s, new):
    u = new(); u.own(text=own()); go(u, ["h4g"], wait=False); u.w(1500); old = u.js("EZ.run"); hold = []
    u.g.route(f"**/api/run/{old}", lambda r: (hold.append(r) if len(hold) == 1 and hold[0] == "on" else r.continue_())); hold.append("on"); u.w(1300)
    u.g.locator("#ezStop:visible").click(); u.g.wait_for_function("!EZ.running", timeout=20000); u.w(500); held = len(hold) == 2; go(u, wait=False); u.w(1200); new_ = u.js("EZ.run"); chk(held and new_ and new_ != old, f"やめて始め直した（遅れている読み {len(hold) - 1} つ）")
    hold[1].continue_(); u.w(1500); chk(u.js("[EZ.running, EZ.run]") == [True, new_] and stay(u)[0] == "run", f"前の点検の答えが後から届いても、始め直した点検は続く {u.js('[EZ.running, document.body.dataset.ez47st]')}"); u.g.locator("#ezStop:visible").click(); u.g.wait_for_function("!EZ.running", timeout=20000); u.w(400); chk(h2(u) == "点検をやめました" and not u.errs, f"もう一度やめられる {h2(u)}"); u.g.close()
@with_srv()
def わけの字(s, new):
    import re
    u = new(); u.own("架空の表.csv", (NG.APP / "samples/evac-kakuu-2.csv").read_text(encoding="utf-8-sig")); go(u, ["rv"]); n = u.js("EZ.cur.length"); xs = []
    for i in range(n): u.js("i => document.querySelector(`tr[data-i47='${i}']`).click()", i); u.w(60); xs.append(u.js("i => [EZ.cur[i].column, String(EZ.cur[i].value), document.querySelector('.ez47-why').textContent]", i))
    d = [x for x in xs if x[0].startswith("災害種別")]; chk(d and all("この列は「1」か空欄だけ" in x[2] for x in d), f"災害種別の行のわけに「1」が何かを書く（{len(d)} 件）"); w = [x for x in xs if "一覧に無い" in x[2] or "は使えない" in x[2]]
    chk(w and all(re.search(r"「[^」]+」は、この列で使える値の一覧に無い|この列は「[^」]+」か空欄だけ。「[^」]+」は使えない。", x[2]) for x in w), f"一覧に無い値は、今の値を挙げて言う（{len(w)} 件）")
    chk(all(len(x[2]) > 4 and not re.search(r"[A-Z][A-Z0-9]*-[A-Z]|決まりに合いません", x[2]) for x in xs), f"{n} 件のわけに、内部の記号が無い {[x for x in xs if re.search(r'[A-Z][A-Z0-9]*-[A-Z]', x[2])][:2]}"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
def _save(u, s, sel, name):
    with u.g.expect_download(timeout=20000) as d: u.g.evaluate(sel)
    f = s.w / name; d.value.save_as(str(f)); return f.read_text(encoding="utf-8-sig")
@with_srv(["--mode", "length_bad"])
def 切れた答えから保存まで(s, new):
    import csv, io
    u = new(); u.own(text=own()); go(u, ["h4g"]); t = main(u); n = u.js("(EZ.cur || []).length"); chk(stay(u)[0] == "res" and n > 0 and "AI の答えは途中で切れた 下の候補は検査プログラムの指摘だけ" in t.replace("\n", " "), f"切れても、検査プログラムの指摘 {n} 件が結果に出て、いちばん上に知らせが出る"); shot(u, "v410-cut-res")
    a = u.js("(() => { const c = document.querySelector('#ez50Cut').getBoundingClientRect(), t = document.querySelector('#ez47Rev .ez47-items').getBoundingClientRect(); return [c.height > 0, c.bottom <= t.top + 1, document.documentElement.scrollWidth <= innerWidth]; })()"); chk(all(a), f"知らせは一覧の上・横へはみ出さない {a}")
    u.fixall(); d = u.js("[...EZ.applied.values()].map(e => e.after)"); x = _save(u, s, "document.querySelector('[data-a47=save]').click()", "cut.csv"); body = list(csv.reader(io.StringIO(x))); chk(d and all(any(v in r for r in body) for v in d) and len(body) == 9, f"直して保存した表に、直した値が入る（{len(d)} 件）"); u.w(600)
    lg = _save(u, s, "ezSaveLog()", "cut-log.csv"); chk("AI の答えは途中で切れた" in lg and "検査プログラムの指摘だけ" in lg, "保存の記録に、切れた事が残る"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
    u = new(); u.own(text=own()); go(u, ["f0g", "f4g"]); chk(stay(u)[0] == "err" and "どのやり方も、結果を出せませんでした" in main(u), "表のみ・表＋規則の切れは、今のまま結果を出さない"); go(u, ["h4g", "f0g", "rv"]); chk(stay(u)[0] == "res" and "「表のみ・このパソコンの中の AI」は結果を出せなかった" in main(u) and "「表＋ハーネス" not in main(u).split("結果なし")[-1].split("。")[0], "表のみだけが「結果なし」に出る")
    u.g.locator("[data-a47=cmp]").first.click(); u.w(2500); chk(u.js("[...document.querySelectorAll('[data-use49]')].filter(b => !b.disabled).map(b => b.dataset.use49).sort().join()") == "h4g,rv", "比べの「この結果で直す」も押せる"); u.g.locator("[data-use49=rv]").click(); u.w(1200); chk(u.g.locator("#ez50Cut").count() == 0, "切れていないやり方に替えると、知らせは消える"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
@with_srv(["--mode", "length_2nd"])
def 一部だけ切れた答え(s, new):
    import mk45
    u = new(); u.own("四十五行.csv", mk45.make(45)); go(u, ["h4g"]); t = main(u); chk(stay(u)[0] == "res" and "Excel 22〜41 行目は検査プログラムの指摘だけ" in t and u.js("ezCutJa({cut: {n: 2, of: 3, rows: ['1〜20 行', '41〜41 行']}})") == "Excel 2〜21 行目と 42 行目は検査プログラムの指摘だけ", "一部だけ切れた時は、どの行かを、一覧と同じ Excel の行で言う"); shot(u, "v410-cut-part"); u.g.close(); u = new(); u.sample(1); go(u); chk(stay(u)[0] == "res" and u.g.locator("#ez50Cut").count() == 0, "見本 1（切れた物は表のみだけ）には、知らせは出ない"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
if __name__ == "__main__":
    NG.SC = SC; NG.run_all()
