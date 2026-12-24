"""卒業研究のデモ・研究の部品（公開版）。"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
sys.path.insert(0, str(Path(__file__).resolve().parent)); APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
if not (Path(__file__).resolve().parent / "ui_kit.py").exists(): sys.path.insert(0, str(APP / "tests"))
import ui_kit as K
W, H = map(int, (sys.argv[2] if len(sys.argv) > 2 else "1280x720").split("x")); SH = Path(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3] != "-" else None; ONLY = sys.argv[4:]
T = K.HERE; chk = K.Tally(); SLOW = ["--think-tokens", "600", "--tok-delay", "0.1"]
class Srv(K.App):
    def __init__(s, oa=(), ce=None, aa=()):
        import tempfile
        s.app, s.w = APP, Path(tempfile.mkdtemp(prefix="demo_ng_")); s.op, s.ap = K.free(), K.free(); s.url = f"http://127.0.0.1:{s.ap}"; s.ce, s.aa = ce or {}, list(aa); s.kids = []
        s.f = subprocess.Popen([sys.executable, "-I", "-B", str(T / "fake_ollama2.py"), "--port", str(s.op), "--extra-tags", K.EXTRA, *oa], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); s.kids.append(s.f); s.start()
    def start(s):
        env = {**os.environ, "DEMO_RUNS_DIR": str(s.w / "runs"), "FAKE_CLAUDE_ARGV": str(s.w / "argv.jsonl"), "FAKE_CLAUDE_TOK_DELAY": "0.01", **s.ce}; o = f"http://127.0.0.1:{s.op}"
        s.a = subprocess.Popen([sys.executable, "-I", "-B", str(APP / "app.py"), "--port", str(s.ap), "--ollama", o, "--ollama-q", o, "--claude-bin", str(T / "fake_claude34.py"), "--fake-agent", str(T / "fake_agent.py"), *s.aa], env=env, stdout=(s.w / "app.log").open("a"), stderr=subprocess.STDOUT); s.kids.append(s.a)
        for _ in range(90):
            try: st = json.load(urllib.request.urlopen(s.url + "/api/status", timeout=3)); break
            except OSError: time.sleep(.5)
        else: raise SystemExit("app が起きない")
        assert st.get("test_backend") and st.get("sonnet_fake"), "本物の接続先＝打たない"
    def stop(s): s.a.terminate(); s.a.wait(20)
    def close(s): [k.terminate() for k in s.kids if k.poll() is None]; [k.wait(20) for k in s.kids]
main = lambda u: u.js("() => [...document.querySelectorAll('#ez47Main, #ez47Rev, #ez41Run, #scoreBox')].filter(e => e.getClientRects().length).map(e => e.innerText).join('\\n')")
h2 = lambda u: u.js("() => { const e = document.querySelector('#ez48gH2'); return e && e.getClientRects().length ? e.innerText.trim() : ''; }")
stay = lambda u: u.js("() => [document.body.dataset.ez47st, EZ.sel.join()]")
def shot(u, n):
    if SH: u.g.screenshot(path=str(SH / f"ng-{W}-{n}.png"))
def one(u, w):
    b = u.js("() => [...document.querySelectorAll('button')].filter(e => e.getClientRects().length).map(e => e.innerText.trim()).filter(x => /始める|やり直す|設定を変える/.test(x))")
    chk(b == ["もう一度、点検を始める"] and not u.g.locator("#ez41Run:visible").count(), f"{w}: 始める釦は 1 つ・古い枠は出ない {b}")
    chk(u.js("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0, f"{w}: 横へはみ出さない"); chk(not u.errs, f"{w}: JS の誤り {u.errs[:2]}")
def end(u, ms=60000):
    u.g.wait_for_function("document.querySelector('#ext23') || EZ.running || document.querySelector('#ezMsg2').innerHTML.trim()", timeout=15000); u.w(200)
    if u.dlg(): u.ans(True)
    u.g.wait_for_function("!EZ.running", timeout=ms); u.w(900)
def go(u, sel=None, wait=True):
    if sel: u.js("s => { EZ.sel = s; ezReady(); if (window.EZ47) EZ47.key = ''; ezSteps(); }", sel); u.w(300)
    u.g.locator("#ez47Go:visible").first.click()
    if wait: end(u)
own = lambda n=8: K.own_csv(APP, n)
SC = {}
def sc(f): SC[f.__name__] = f; return f
def with_srv(oa=(), ce=None, aa=()):
    def d(f):
        def g(B):
            s = Srv(oa, ce, aa)
            try: f(s, lambda **k: K.UI(B, s, size=(W, H), **k))
            finally: s.close()
        SC[f.__name__] = g; return g
    return d
@with_srv(["--mode", "empty"])
def 空の答え(s, new):
    u = new(); u.own(text=own()); go(u, ["h4g"]); t = main(u); chk(stay(u) == ["err", "h4g"] and h2(u) == "点検を終えられませんでした", f"20 行以下＋ハーネス: 結果を出さない {stay(u)} {h2(u)}"); chk("AI の答えが読めなかったので、結果を出していません" in t and "「AI を使わない」" in t, "訳と、次にする事が出る"); one(u, "空の答え"); shot(u, "empty")
    go(u, ["rv"]); chk(stay(u)[0] == "res", "「AI を使わない」に替えると、検査プログラムの結果が出る"); u.g.close()
    u = new(); u.own(text=own()); go(u, ["h4g", "h4s"]); t = main(u); chk(stay(u)[0] == "res" and "「表＋ハーネス・このパソコンの中の AI」は結果を出せなかった（答えが読めなかった）" in t, "2 つのやり方の片方: 結果の画面に 1 行で出る"); shot(u, "one-of-two")
    u.g.locator("[data-a47=cmp]").first.click(); u.w(2500); t = main(u) + u.js("document.body.innerText"); chk("結果の出なかったやり方" in t and "（答えが読めなかった）" in t, "比べの画面にも出る"); shot(u, "one-of-two-cmp"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
@with_srv(["--mode", "findings_int"])
def 形の違う答え(s, new):
    u = new(); u.own(text=own()); go(u, ["h4g"]); chk(stay(u)[0] == "err" and "AI の答えが読めなかった" in main(u), "指摘の形が違う答えも、結果を出さない")
    u.sample(1); go(u); chk(stay(u)[0] == "res" and u.js("EZ.picks.filter(p => p.a).length") == 3, f"見本 1 の記録は、今までどおり出る {stay(u)}"); t = main(u); chk("「表のみ・このパソコンの中の AI」は結果を出せなかった（答えが長すぎて途中で切れた）" in t, "見本 1 の、途中で切れたやり方が 1 行で出る"); shot(u, "sample1"); u.g.close()
@with_srv(["--mode", "length_bad"], {"FAKE_CLAUDE_MODE": "length"})
def 上限で途切れ(s, new):
    u = new(); u.own(text=own()); go(u, ["f0q"]); t = main(u); chk(h2(u) == "点検を終えられませんでした" and "AI の答えが長すぎて途中で切れた" in t and "ほかのやり方を選んでください" in t, "訳と、ほかのやり方の勧めが出る"); one(u, "途切れ"); shot(u, "length")
    go(u, ["f0s"]); t = main(u); chk("AI の答えが長すぎて途中で切れた" in t, "外部の AI が上限で切れた時も、同じ訳"); go(u, ["f0g", "f0q", "f4s"]); t = main(u)
    chk("どのやり方も、結果を出せませんでした" in t and "「表のみ（Gemma 4 E4B）」は" in t and "「表のみ（Qwen4-35B-A3B）」は" in t and "「表＋規則・外部の AI」は" in t, "3 つとも切れた時は、名を分けて訳を出す"); shot(u, "length3"); u.g.close()
@with_srv(SLOW)
def やめる(s, new):
    u = new(); u.own(text=own()); go(u, ["h4g"], wait=False); u.w(2500); u.g.locator("#ezStop:visible").click(); end(u, 20000); t = main(u)
    chk(h2(u) == "点検をやめました" and "途中でやめたので、結果はまだありません" in t and "「もう一度、点検を始める」" in t, f"見出し {h2(u)}"); one(u, "やめた後"); chk(u.js("document.activeElement.id") == "ez47Go", "始める釦に焦点が移る"); shot(u, "stop"); chk(stay(u)[1] == "h4g", "選び方はそのまま")
    go(u, wait=False); u.w(1500); chk(u.js("EZ.running"), "もう一度始められる"); u.g.locator("#ezStop:visible").click(); end(u, 20000); u.g.close()
@with_srv(SLOW)
def 走っている間に止まる(s, new):
    u = new(); u.own(text=own()); go(u, ["h4g", "f0g"], wait=False); u.w(2500); s.stop(); end(u, 40000); t = main(u); chk(h2(u) == "点検を終えられませんでした" and "つながりが切れました" in t, f"見出し {h2(u)}"); one(u, "切れた後"); shot(u, "down-run")
    go(u); t = main(u); chk(h2(u) == "点検を始められませんでした" and "この画面のもとになるプログラムとつながりません" in t, f"つながらない事を言う {h2(u)}"); chk(stay(u) == ["err", "h4g,f0g"], f"選び方は替わらない {stay(u)}"); one(u, "つながらない時"); shot(u, "down-go")
    go(u); chk(stay(u)[1] == "h4g,f0g", "もう一度押しても替わらない"); s.start(); go(u, wait=False); u.w(1500); chk(u.js("[EZ.running, EZ.run_sel.join()]") == [True, "h4g,f0g"], "戻ったら、元の選び方のまま始まる"); u.g.close()
@with_srv(aa=["--config", "CFG"])
def 選び方が替わる時(s, new):
    u = new(); u.own(text=own()); chk(u.g.locator(".ez49-swap:visible").count() == 0, "ふだんは知らせを出さない"); go(u, ["h4s", "h4g"]); n = s.sent(); go_ = u.js("EZ.picks.length"); chk(go_ == 2 and n == 1, f"外部の AI を 1 回使った {n}")
    u.step(2); u.w(300); u.js("() => { EZ.sel = ['h4s']; ezReady(); EZ47.key = ''; ezSteps(); }"); u.g.locator("#ez47Go:visible, #ez48sRerun2:visible").first.click(); u.w(1200)
    if u.g.locator("#ez48sAskGo:visible").count(): u.g.locator("#ez48sAskGo:visible").first.click(); u.w(900)
    t = main(u); chk("「表＋ハーネス・外部の AI」は、いまは使えません（今日使える回数が足りない）" in t and "選び方を「表＋ハーネス・このパソコンの中の AI」に替えました" in t, "1 日の上限: 訳と、替えた先を字で出す"); chk(not u.js("EZ.running") and u.js("EZ.picks.length") == 2, "黙って始めない・前の結果は残る"); shot(u, "cap")
    u.g.close(); u = new(); u.sample(2); t = main(u); chk("選び方を替えた" in t and "「表＋ハーネス・外部の AI」は使えない（今日使える回数が足りない）" in t, "見本 2 を選んだ時に外部の AI が使えない: 始める前に知らせる"); shot(u, "cap-sample2"); u.g.close()
    u = new(); u.own(text=own()); u.ai("c"); a = u.js("EZ.sel.join()"); u.shut(); chk(a == "h4g,h4c" and u.g.locator(".ez49-swap:visible").count() == 0, f"自分で選んだ時は知らせない {a}"); u.own("別の表.csv", own(9)); t = main(u); chk(u.js("EZ.sel.join()") == "h4g" and "選び方を戻した" in t, "表を替えて既定に戻った時は、字で知らせる"); shot(u, "back"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
    s.f.terminate(); s.f.wait(20); u = new(); u.own(text=own()); t = main(u); chk(u.js("EZ.sel.join()") == "rv" and "「表＋ハーネス・このパソコンの中の AI」は使えない（AI とつながらない）" in t and "いまの選びは「AI を使わない" in t, "パソコンの中の AI が使えない: 始める前に知らせる"); shot(u, "no-ai"); u.g.close()
@with_srv()
def 結果のある時につながらない(s, new):
    u = new(); u.own(text=own()); go(u, ["h4g", "h4s"]); chk(stay(u)[0] == "res" and "結果を出せなかった" not in main(u), "両方出た時は、訳の行を出さない"); s.stop(); u.js("() => EZ48S.rerun()"); u.w(1500)
    if u.g.locator("#ez48sAskGo:visible").count(): u.g.locator("#ez48sAskGo:visible").first.click(); u.w(1500)
    t = main(u); chk("つながりません" in t and h2(u) == "点検を始められませんでした", f"結果の画面から点検し直した時も、つながらない事が見える {h2(u)}"); chk(u.js("[EZ.sel.join(), EZ.picks.length]") == ["h4g,h4s", 2], "選び方と前の結果は残る"); shot(u, "down-rerun"); u.step(3); chk(stay(u)[0] == "res", "前の結果へ戻れる"); chk(not u.errs, f"JS の誤り {u.errs[:2]}"); u.g.close()
def run_all():
    import tempfile
    cfg = json.loads((APP / "config.json").read_text(encoding="utf-8")); (cfg["sonnet"] if isinstance(cfg.get("sonnet"), dict) else cfg)["daily_cap"] = 1; cp = Path(tempfile.mkdtemp(prefix="demo_ng_cfg_")) / "cfg.json"; cp.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    _s = Srv.start
    def start(s): s.aa = [str(cp) if x == "CFG" else x for x in s.aa]; _s(s)
    Srv.start = start
    with sync_playwright() as p:
        b = None
        for kw in ({"channel": "chrome"}, {}):
            try: b = p.chromium.launch(headless=True, **kw); break
            except Exception as e: err = e
        if b is None: raise err
        for n in ONLY or list(SC):
            print("##", n, time.strftime("%H:%M:%S"), flush=True)
            try: SC[n](b)
            except Exception as e: chk(False, f"{n}: 止まった {e!r}"[:400])
        b.close()
    print("NG の数", chk.ng); sys.exit(1 if chk.ng else 0)
if __name__ == "__main__": run_all()
