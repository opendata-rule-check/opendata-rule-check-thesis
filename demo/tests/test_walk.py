"""卒業研究のデモ・研究の部品（公開版）。"""
import csv, io, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import ui_kit as K
APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent; W, H = map(int, (sys.argv[2] if len(sys.argv) > 2 else "1280x720").split("x")); SH = Path(sys.argv[3]) if len(sys.argv) > 3 else None
chk = K.Tally(); rd = lambda t: list(csv.reader(io.StringIO(t.lstrip("\ufeff")))); shot = lambda u, n: SH and u.g.screenshot(path=str(SH / f"walk-{W}-{n}.png"))
OVER = "document.documentElement.scrollWidth - document.documentElement.clientWidth"; BADW = r"/~\/\.|\/Users\/|\/home\/|卒論の最|段階2|R2-[A-Z]|G\*|C\*|\bL3P\b/"
def save(u):
    with u.g.expect_download(timeout=15000) as d: u.g.click("#ez47Save")
    u.w(900); return Path(d.value.path()).read_text(encoding="utf-8-sig"), d.value.suggested_filename
with K.ui(APP) as (A, B):
    import json; CF = json.loads((APP / "config.json").read_text(encoding="utf-8"))["samples"]
    for n, nm, sid in ((1, "見本 1 避難場所の表（実験の記録）", "evac"), (2, "見本 2 避難場所の表（その場で実行）", "evac2")):
        err = len(json.loads((APP / CF[sid]["answers"]).read_text(encoding="utf-8"))["cells"]); nc = len(rd((APP / CF[sid]["csv"]).read_text(encoding="utf-8-sig"))[0])
        u = K.UI(B, A, size=(W, H)); u.sample(n); t = u.js("document.querySelector('#ez47Main').innerText"); chk(u.js("EZ.name") == nm and nm in t and f"20 行・{nc} 列" in t, f"{nm}: 選んだ表に名と行の数"); chk(u.js("getComputedStyle(document.querySelector('#ez47How dd.ez48-out') || document.body).color !== getComputedStyle(document.body).color") == (n == 2), f"{nm}: 送り先の赤い字は、外へ送る時だけ（{u.dest()}）")
        chk("プログラムで検査" in t, f"{nm}: 始める前のやり方の字が、初めに開く結果と同じ"); shot(u, f"s{n}-ready"); u.go(); chk(u.js("/^h4/.test(EZ.armId)"), f"{nm}: 初めに開く結果は表＋ハーネス（{u.js('EZ.armId')}）"); shot(u, f"s{n}-res")
        k = u.js("[EZ.cur.length, EZ.data.sample_answers.length]"); chk(k[1] == err and k[0] >= 1, f"{nm}: 直す候補 {k[0]}・入れた誤り {k[1]}"); chk(not u.js(f"{BADW}.test(document.body.innerText)"), f"{nm}: 画面に内部の字が無い {u.js(f'(document.body.innerText.match({BADW}) || [])[0]')}"); chk(u.js(OVER) <= 0, f"{nm}: 横へはみ出さない")
        hd = u.js("(() => { const h = document.querySelector('.ez48u-ftable thead'), w = document.querySelector('#ez48FullWrap'), tr = document.querySelector('.ez48u-ftable tbody tr'); return [h.offsetHeight, Math.floor((w.clientHeight - h.offsetHeight) / tr.offsetHeight), document.querySelector('.ez48u-ftable thead th:nth-child(4)').dataset.tip48]; })()"); chk(hd[0] <= 72 and hd[1] >= 5 and hd[2].startswith("列: "), f"{nm}: 表の全部の見出しは 2 行まで・{hd[1]} 行見える {hd}")

        base = u.js("EZ.csv"); c = u.js("EZ.cur.map(x => [x.row, x.column, x.value, x.fix])"); u.js("() => document.querySelector('#ez47Rev tr.ez47-it').click()"); u.w(300); i0 = u.js("EZ47.sel")
        fx = u.g.locator("#ez48Detail [data-a47=fix]"); act = "fix" if fx.count() else "self"
        if act == "fix": fx.click()
        else: u.g.click("#ez48Detail [data-a47=self]"); u.g.fill("#ez48Detail .ez47-in", "試しの値0"); u.g.click("#ez48Detail [data-a47=selfok]")
        u.w(400); i1 = u.js("EZ47.sel"); chk(i1 != i0, f"{nm}: 決めると次の所へ進む"); u.g.click("#ez48Detail [data-a47=self]"); u.g.fill("#ez48Detail .ez47-in", "試しの値"); u.g.click("#ez48Detail [data-a47=selfok]"); u.w(400)
        a0 = u.js("[EZ.applied.size, EZ47.keep.size]"); u.g.click("#ez48Detail [data-a47=keep]"); u.w(300); u.g.click("[data-a47=undo]"); u.w(300); chk(u.js("[EZ.applied.size, EZ47.keep.size]") == a0, f"{nm}: 「そのまま」を 1 つ前に戻すと、押す前と同じ")
        u.js("j => { EZ47.sel = j; EZ47.render(); }", i1); u.g.click("#ez48Detail [data-a47=self]"); u.g.fill("#ez48Detail .ez47-in", "試しの値"); u.g.click("#ez48Detail [data-a47=selfok]"); u.w(400)
        s, f = save(u); a, b = rd(base), rd(s); got = {(i, a[0][j]): y for i, (p, q) in enumerate(zip(a, b)) if i for j, (x, y) in enumerate(zip(p, q)) if x != y}; want = {(c[i0][0], c[i0][1]): c[i0][3] if act == "fix" else "試しの値0", (c[i1][0], c[i1][1]): "試しの値"}
        chk(got == want and len(a) == len(b), f"{nm}: 保存した file の替わった所は、決めたとおり {got}"); chk(f in u.js("document.querySelector('#ez47Rev').innerText"), f"{nm}: 保存の名が画面と同じ（{f}）"); shot(u, f"s{n}-saved")
        u.g.click("[data-a47=recheck]"); u.w(1500); chk(u.sel() == "h4g" and "このパソコンの中だけ" in u.dest(), f"{nm}: 直した表をもう一度点検する時は、このパソコンの中だけ（{u.sel()}）"); u.go(); chk(u.js("!!EZ.picks"), f"{nm}: もう一度点検できる"); chk(not u.errs, f"{nm}: JS の誤り {u.errs[:2]}"); u.g.close()

    u = K.UI(B, A, size=(W, H)); u.own(); err = lambda: u.js("document.querySelector('#ez47Err').innerText")
    u.own("別.csv", "あ,い,う\n1,2,3\n"); t = err(); chk("何の表かが分かりませんでした" in t and "前の「自分の表.csv」のまま" in t, f"種類の分からない表: {t[:60]!r}"); u.own("見出しだけ.csv", "ID,名称,緯度,経度\n"); t = err(); chk("1 行以上のデータ" in t, f"見出しだけの表: {t[:50]!r}"); shot(u, "refuse")
    src = K.own_csv(APP); ls = src.split("\r\n"); ls[2] += ",余り一,余り二"; u.own("列ずれ.csv", "\r\n".join(ls)); t = u.js("document.querySelector('.ez49-wide') ? document.querySelector('.ez49-wide').innerText : ''"); chk("1 行" in t and "Excel の 3 行目" in t, f"見出しより列が多い行の知らせ: {t[:70]!r}"); shot(u, "wide")
    u.js("() => { EZ411.keep = true; }"); u.go(); u.js("() => ezApplyAll()"); u.w(400); got = []; u.g.on("download", lambda d: got.append(d)); u.g.click("#ez47Save"); u.w(2500); x = {d.suggested_filename: Path(d.path()).read_text(encoding="utf-8-sig") for d in got}; k = [v for n, v in x.items() if "元" in n]; chk(len(k) == 1 and "余り一,余り二" in k[0], f"控えには余りの値が残る {list(x)}"); u.g.close()
    u = K.UI(B, A, size=(W, H)); g = K.own_csv(APP, bad=False).split("\r\n"); h = g[0].split(","); r = g[1].split(","); j = h.index("所在地_連結表記"); r[j] = r[j].replace("福岡県みやま市", ""); r[h.index("名称")] = "試し?広場"; g[1] = ",".join(r); u.own("わけ.csv", "\r\n".join(g)); u.go(); w = u.js("EZ.cur.map(c => [c.column, (c.reasons || []).join('｜')])"); L = []
    for i in range(len(w)): u.js("i => { EZ47.sel = i; EZ47.render(); }", i); L.append(u.js("(document.querySelector('#ez48Detail .ez47-why') || {}).innerText || ''"))
    chk(len(L) > 0 and not any("R2" in y or "-" in y.replace("「-」", "") for y in L), f"わけに検査の記号が出ない {L}・元 {w}"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
print("NG の数", chk.ng); sys.exit(1 if chk.ng else 0)
