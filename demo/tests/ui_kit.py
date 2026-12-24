"""卒業研究のデモ・研究の部品（公開版）。"""
import csv, io, json, os, re, socket, subprocess, sys, tempfile, time, unicodedata, urllib.request
from contextlib import contextmanager
from pathlib import Path
from playwright.sync_api import sync_playwright
HERE = Path(__file__).resolve().parent
EXTRA = "gemma4-e4b-lora-cv3-p4:q8_0,qwen4:35b-a3b-q4_K_M"
class Tally:
    ng = 0
    def __call__(self, ok, w): self.ng += not ok; print("OK" if ok else "NG", w, flush=True); return ok
def free():
    with socket.socket() as s: s.bind(("127.0.0.1", 0)); return s.getsockname()[1]
def rows(app, name="fin2-dabe04b7fd75.csv"): return list(csv.DictReader(io.StringIO((app / "samples" / name).read_text(encoding="utf-8-sig"))))
def own_csv(app, n=8, bad=True, tag="試し"):
    ""
    out = []
    for i, r in enumerate(rows(app)[:n], 1):
        r = {k: unicodedata.normalize("NFKC", v).strip() for k, v in r.items()}; r["ID"], r["名称"], r["名称_カナ"], r["想定収容人数"] = str(i), f"{tag}{'東西南北中上下前後左右奥表裏口角山川里町'[i - 1]}広場", "タメシ" + "アイウエオカキクケコサシスセソタチツテト"[i - 1] + "ヒロバ", str(100 + i); out.append(r)
    if bad: out[1]["名称_カナ"] = "ﾀﾒｼｲﾋﾛﾊﾞ"; out[2]["想定収容人数"] = "１０３"; out[4]["名称"] += " "; out[6]["所在地_連結表記"] = "福岡県みやま市高田町１２３"
    b = io.StringIO(); w = csv.DictWriter(b, fieldnames=list(out[0]), lineterminator="\r\n"); w.writeheader(); w.writerows(out); return b.getvalue()
class App:
    def __init__(s, app, extra=()):
        s.app, s.w = Path(app).resolve(), Path(tempfile.mkdtemp(prefix="demo_ui_")); s.op, s.ap = free(), free(); s.url = f"http://127.0.0.1:{s.ap}"
        env = {**os.environ, "DEMO_RUNS_DIR": str(s.w / "runs"), "FAKE_CLAUDE_ARGV": str(s.w / "argv.jsonl"), "FAKE_CLAUDE_TOK_DELAY": "0.01"}
        s.f = subprocess.Popen([sys.executable, "-I", "-B", str(HERE / "fake_ollama2.py"), "--port", str(s.op), "--extra-tags", EXTRA], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        s.a = subprocess.Popen([sys.executable, "-I", "-B", str(s.app / "app.py"), "--port", str(s.ap), "--ollama", f"http://127.0.0.1:{s.op}", "--ollama-q", f"http://127.0.0.1:{s.op}", "--claude-bin", str(HERE / "fake_claude34.py"), "--fake-agent", str(HERE / "fake_agent.py"), *extra], env=env, stdout=(s.w / "app.log").open("w"), stderr=subprocess.STDOUT)
        for _ in range(90):
            try: st = json.load(urllib.request.urlopen(s.url + "/api/status", timeout=3)); break
            except OSError: time.sleep(1)
        else: raise SystemExit("app が起きない: " + (s.w / "app.log").read_text(encoding="utf-8")[-600:])
        assert st.get("test_backend") and st.get("sonnet_fake"), "本物の接続先＝打たない"
    def sent(s):
        p = s.w / "argv.jsonl"; return sum('"-p"' in x for x in p.read_text(encoding="utf-8").splitlines()) if p.exists() else 0
    def close(s): [p.terminate() for p in (s.a, s.f)]; [p.wait(20) for p in (s.a, s.f)]
class UI:
    ""
    def __init__(s, b, app, q="", size=(1366, 768)):
        s.app = app; s.errs = []; s.g = b.new_page(viewport={"width": size[0], "height": size[1]}, accept_downloads=True); s.g.on("pageerror", lambda e: s.errs.append(str(e)[:200])); s.g.on("dialog", lambda d: d.accept())
        s.g.goto(app.url + "/" + q); s.g.wait_for_function("typeof META !== 'undefined' && META && EZ.status"); s.w(700)
    def w(s, ms): s.g.wait_for_timeout(ms)
    def js(s, x, a=None): return s.g.evaluate(x, a)
    def file(s, name, text): p = s.app.w / name; p.write_text(text, encoding="utf-8"); return p
    def own(s, name="自分の表.csv", text=None):
        s.g.set_input_files("#ezFile", str(s.file(name, text or own_csv(s.app.app)))); s.w(1300)
    def sample(s, n): s.g.click("#ez47Pick"); s.w(300); s.g.click("#ez48gSrcSample"); s.w(300); s.g.click("#ez47Sample" + ("2" if n == 2 else "")); s.w(1300)
    def wait(s, ms=90000): s.g.wait_for_function("EZ.picks && EZ.picks.length && !EZ.running", timeout=ms); s.w(900)
    def go(s, wait=True):
        s.g.locator("#ez47Go:visible").first.click(); s.w(500)
        if s.g.locator("#ez48sAskGo:visible").count(): s.g.locator("#ez48sAskGo:visible").first.click(); s.w(400)
        if wait and s.dlg(): s.ans(True)
        if wait: s.w(300); s.wait()
    def dlg(s): return s.g.locator("#ext23").count()
    def ans(s, ok): s.g.click(f"#ext23 [data-x={'ok' if ok else 'no'}]"); s.w(900)
    def step(s, k): s.js("k => document.querySelector('#ez48sStep' + k).click()", k); s.w(700)
    def fixall(s): s.g.locator("[data-a47=fixrest]").first.click(); s.w(500)
    def fixeach(s):
        for _ in range(s.g.locator("#ez47Rev tr.ez47-it.st-todo:not(.nf)").count()): s.g.locator("#ez47Rev tr.ez47-it.st-todo:not(.nf)").first.click(); s.w(200); s.g.click("#ez48Detail [data-a47=fix]"); s.w(300)
    def ai(s, m):
        s.g.click("#ez41Tg"); s.w(500); s.js("m => document.querySelector('#ez48sT-m-' + m).click()", m); s.w(400)
    def shut(s): s.g.locator("#ez48sX:visible").first.click(); s.w(500)
    def dest(s): return s.js("() => (document.body.innerText.match(/表の送り先:?\\s*([^\\n]+)/) || [])[1] || ''").strip()
    def sel(s): return s.js("EZ.sel.join()")
@contextmanager
def ui(app_dir, extra=()):
    a = App(app_dir, extra)
    try:
        with sync_playwright() as p:
            b = None
            for kw in ({"channel": "chrome"}, {}):
                try: b = p.chromium.launch(headless=True, **kw); break
                except Exception as e: err = e
            if b is None: raise err
            yield a, b
            b.close()
    finally: a.close()
