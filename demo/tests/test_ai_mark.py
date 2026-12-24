"""卒業研究のデモ・研究の部品（公開版）。"""
import json, shutil, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import ui_kit as K
APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent; W, H = map(int, (sys.argv[2] if len(sys.argv) > 2 else "1280x720").split("x")); SH = Path(sys.argv[3]) if len(sys.argv) > 3 else None
REC = Path(__file__).resolve().parent / "fin2-noon.record.json"; chk = K.Tally()

LIST = """() => ({n: EZ.cur.length, tag: Object.fromEntries([...document.querySelectorAll('#ez47Rev tr.ez47-it')].map(r => { const c = EZ.cur[+r.dataset.i47]; return [c.row + c.column, ([...r.querySelectorAll('.dz-tag--warn')].map(x => x.textContent).find(x => /^AI/.test(x)) || '')]; })),
  bulk: (document.querySelector("#ez47Rev [data-a47='fixrest']") || {textContent: ''}).textContent})"""
with K.ui(APP) as (A, B):
    def see(u, arm, want, bulk, what):
        u.js("id => ezShowOne(id)", arm); u.g.wait_for_function("EZ47.vstate !== 'wait'", timeout=20000); u.w(500); o = u.js(LIST); got = {k: v for k, v in o["tag"].items() if v}
        chk(got == want and len(o["tag"]) == o["n"] > 0, f"{what}: 候補 {o['n']} 件のうち札 {len(got)} 件（望む {len(want)}）{'' if got == want else ' 出た ' + str(got) + ' 望む ' + str(want)}")
        t = f"まだ決めていない {bulk} 件をまとめて「直す」" if bulk else ""; chk(o["bulk"] == t, f"{what}: まとめて直す釦「{o['bulk']}」（望む「{t}」）")
        bad = []
        for i in range(o["n"]):
            r = u.g.locator("#ez47Rev tr.ez47-it").nth(i); r.click(); u.w(120); k, n = u.js("() => { const c = EZ.cur[EZ47.sel], e = document.querySelector('#ez48Detail .ez47-ai'); return [c.row + c.column, e ? e.textContent : '']; }")
            if n != (f"{want[k]} 元の資料と見比べてから選ぶ。" if k in want else ""): bad.append([k, n])
        chk(not bad, f"{what}: 見比べの注意は札の在る所だけ {bad or ''}"); return o
    def press(u, bulk, left, what):
        if bulk: u.fixall()
        g = u.js("() => [EZ.applied.size, EZ.cur.filter(c => !EZ.applied.has(EZK(c.row, c.column))).length, !!document.querySelector(\"#ez47Rev [data-a47='fixrest']\")]"); chk(g == [bulk, left, False], f"{what}: まとめて直すを押すと {g[0]} 件だけ直り、{g[1]} 件が残る（望む {bulk}・{left}）")
        u.js("() => { EZ.applied.clear(); ez411Auto(); }"); u.w(300); a = u.js("() => EZ.applied.size"); chk(a == bulk, f"{what}: 「確かな所は終わるとすぐ直す」で直るのも {a} 件（望む {bulk}）"); u.js("() => { EZ.applied.clear(); ezAfterChange(); EZ47.vkey = ''; }"); u.w(300)

    u = K.UI(B, A, size=(W, H)); u.js("() => document.querySelectorAll('#ezSamples button')[0].click()"); u.w(1500); u.js("() => { EZ.sel = ['rv', 'h4q', 'h4s', 'f0s']; ezReady(); ezGo(); }"); u.w(700)
    if u.dlg(): u.ans(True)
    u.wait(); X = {"5経度": "AI の案"}
    see(u, "h4q", X, 3, "見本 1・Qwen4 の表＋ハーネス"); SH and u.g.screenshot(path=str(SH / f"aimark-{W}-s1.png")); press(u, 3, 1, "見本 1・Qwen4 の表＋ハーネス")
    see(u, "h4s", X, 3, "見本 1・Sonnet の表＋ハーネス"); see(u, "rv", {}, 3, "見本 1・AI を使わない")
    n = u.js("() => Object.fromEntries((EZ.picks.find(p => p.id === 'f0s').a.cells || []).map(c => [c.row + c.column, 'AI が見つけた所']))"); see(u, "f0s", n, 0, "見本 1・Sonnet の表のみ（全部が AI の答え）"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()

    rec = json.loads(REC.read_text(encoding="utf-8")); d = A.w / "runs" / rec["table_md5"][:12]; d.mkdir(parents=True, exist_ok=True); shutil.copy(REC, d / f"20261225-021733-{rec['id']}.json")
    q = urllib.request.Request(A.url + "/api/replay", data=json.dumps({"md5": rec["table_md5"], "id": rec["id"]}).encode(), headers={"Content-Type": "application/json"}); rid = json.load(urllib.request.urlopen(q, timeout=60))["id"]
    for _ in range(300):
        st = json.load(urllib.request.urlopen(A.url + "/api/run/" + rid, timeout=30))
        if st.get("done"): break
        time.sleep(0.3)
    chk([a.get("match") for a in st["arms"]] == [True] * 3, f"見本 2: 前の版で取った記録の 3 列が、通し直して一致 {[a.get('match_why') for a in st['arms']]}")
    u = K.UI(B, A, size=(W, H)); u.js("() => document.querySelectorAll('#ezSamples button')[1].click()"); u.w(1500)
    u.js("([id, sel]) => { EZ.sel = sel; ezReady(); EZ.run_sel = sel.slice(); EZ.est = ezEstSec(sel); EZ.miss = 0; EZ.run = id; EZ.t0 = Date.now(); EZ.running = true; EZ.poll = setInterval(ezTick, 1000); ezTick(); }", [rid, ["h4q", "h4s", "rv"]]); u.wait()
    Y = {f"{r}名称_カナ": "AI の案" for r in (5, 10, 11)}
    see(u, "h4q", Y, 2, "見本 2・Qwen4 の表＋ハーネス"); SH and u.g.screenshot(path=str(SH / f"aimark-{W}-s2.png")); press(u, 2, 3, "見本 2・Qwen4 の表＋ハーネス")
    see(u, "h4s", Y, 2, "見本 2・Sonnet の表＋ハーネス"); see(u, "rv", {}, 2, "見本 2・AI を使わない")

    N, C, R = "名称_カナ", "所在地_連結表記", "[R2-SUSPECT-KANA] 同じ読み（カナ）に、違う名称が付いている"
    cell = lambda row, col, fix, why, src="R": {"row": row, "column": col, "fix": fix, "undecided": fix is None, "reasons": why, "from": src, "decision": ""}
    adr = next(c["fix"] for a in rec["arms"] if a["key"] == "H4|none" for c in a["cells"] if c["row"] == 15)
    cs = [cell(1, N, None, [R, "AI の答え: 決められない"]), cell(6, N, None, [R, "AI の答え: 誤りではない"]), cell(12, N, None, [R, "AI の答え: 直す（この列に合わない値）"]),
          cell(5, N, "タクシリツトウゲンショウシャチュウオウコウウンドウジョウ", [R, "AI の答え: 直す（タクシリツトウゲンショウシャチュウオウコウウンドウジョウ）"]), cell(10, N, "ニシタクタモクテキウンドウヒロバ", ["[C2]", "名称とカナが合わない"], "AI"),
          cell(11, N, "ノウソコウリュウセンター", ["AI が決まりに反すると指した"], "AI"), cell(15, C, adr, ["[S-FIELD-NEWLINE] セル内の改行", f"AI の答え: 直す（{adr}）"])]
    u.js("cs => { const a = EZ.picks.find(p => p.id === 'h4q').a; a.cells = cs.map(c => ({...c, value: ezOrig(c.row, c.column)})); a.h4_r4 = {fixed: [[15, '所在地_連結表記']]}; }", cs)
    see(u, "h4q", {"5" + N: "AI の案", "10" + N: "AI が見つけた所", "11" + N: "AI が見つけた所"}, 1, "理由の形ごと（決められない・誤りではない・捨てた値・検査が直し済みには付かない）"); press(u, 1, 6, "理由の形ごと")
    chk(A.sent() == 0, f"外部の AI を呼んだ回数 {A.sent()}"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
print("NG の数", chk.ng); sys.exit(1 if chk.ng else 0)
