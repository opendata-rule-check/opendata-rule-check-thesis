#!/usr/bin/env python3
"""卒業研究のデモ・研究の部品（公開版）。"""
import csv
import io
import json
import sys
import urllib.request
from pathlib import Path

OUT = Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
FORBID = {11434, 8777, 8778, 8779, 8780}
OWN = []
if Path(sys.argv[1]).is_dir():
    import os
    import socket
    import subprocess
    import atexit
    import time
    APP = Path(sys.argv[1]).resolve()
    TMP = OUT / "tmp"
    (TMP / "runs").mkdir(parents=True, exist_ok=True)
    cfg = json.loads((APP / "config.json").read_text(encoding="utf-8"))
    cfg["experiment"] = {"markers": [str(TMP / "none")], "proc_patterns": ["__never__"], "pids": []}
    (TMP / "cfg.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")

    def free():
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]
    fp, ap = free(), free()
    assert fp not in FORBID and ap not in FORBID, "使ってはならない口"
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "DEMO_RUNS_DIR": str(TMP / "runs"), "FAKE_CLAUDE_TOK_DELAY": "0.01",
           "FAKE_CLAUDE_STDIN": str(TMP / "stdin.jsonl"), "FAKE_CLAUDE_ARGV": str(TMP / "argv.jsonl"), "FAKE_AGENT_LOG": str(TMP / "agent.jsonl")}
    OWN.append(subprocess.Popen(["nice", "-n", "19", sys.executable, "-I", "-B", str(APP / "tests/fake_ollama2.py"), "--port", str(fp), "--mode", "cell_fix",
                                 "--load-delay", "1", "--tok-delay", "0.03", "--think-tokens", "30"],
                                stdout=open(TMP / "fake.log", "w"), stderr=subprocess.STDOUT, cwd=str(TMP), env=env, start_new_session=True))
    OWN.append(subprocess.Popen(["nice", "-n", "19", sys.executable, "-I", "-B", str(APP / "app.py"), "--port", str(ap), "--warm", "--ollama", f"http://127.0.0.1:{fp}",
                                 "--config", str(TMP / "cfg.json"), "--claude-bin", str(APP / "tests/fake_claude34.py"),
                                 "--fake-agent", str(APP / "tests/fake_agent.py")],
                                stdout=open(TMP / "app.log", "w"), stderr=subprocess.STDOUT, cwd=str(TMP), env=env, start_new_session=True))
    atexit.register(lambda: [x.terminate() for x in OWN])
    BASE = f"http://127.0.0.1:{ap}"
    for _ in range(120):
        try:
            urllib.request.urlopen(BASE + "/api/status", timeout=3).read()
            break
        except Exception:
            time.sleep(0.5)
else:
    BASE = sys.argv[1].rstrip("/")
    assert (":879" in BASE or any(f":{q}" in BASE for q in (8801, 8803, 8805, 8807, 8809, 8811, 8813))) and "11434" not in BASE, "8790 台か 8801・8803・8805〜8813（奇数）の偽の口だけ"
RES = []
JARGON = r"(^|[^A-Za-z])(R\+?|Z|L|F1|LLM|L3P|L0)([^A-Za-z]|$)|プロンプト|Sonnet|R→L|盲検|段階"

SKIPS = [["v4.6 直しの層（ez46.css・ez46.js）の字に", "公開の一式では注を外したため（この確かめは注の印で中身を探す）"], ["結果の束（/api/bundle）にも「機体」の字が無い", "本物の結果の束は公開に載せないため（公開の一式は形の見本の偽の束を読む）"], ["v4.4 直しの層（ez44.js・ez44.css）の字に", "公開の一式は直しの層を index に入れた形だけで持ち、元の file（ez44.js・ez44.css）を載せないため"], ["v4.4 index に直しの層が 1 つずつ入っている（ez44css・ez44js）", "公開の一式では注を外したため（この確かめは注の印 /* ez44css */ を数える）"], ["v4.5 直しの層（ez45.js・ez45.css）の字に", "公開の一式は直しの層を index に入れた形だけで持ち、元の file（ez45.js・ez45.css）を載せないため"], ["v4.5 index に直しの層が 1 つずつ入っている（ez45css・ez45js）", "公開の一式では注を外したため（この確かめは注の印 /* ez45css */ を数える）"]]
SKIPPED = []


def check(name, ok, info=""):
    for k, why in SKIPS:
        if k in name:
            SKIPPED.append((name, why))
            print("SKIP " + name + " — " + why, flush=True)
            return
    RES.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""), flush=True)

st = json.loads(urllib.request.urlopen(BASE + "/api/status", timeout=20).read().decode())
if not (st.get("test_backend") and st.get("sonnet_fake")):
    print("FAIL 偽の口の server ではない（本物には送らない）")
    sys.exit(2)

import re as _re
import urllib.error
KITAI = _re.compile(r"機体|スペック|込み具合|性能の都合")
PARTS = _re.compile(r"メモリ|RAM|GiB|\d\s*GB|VRAM")
DATA_SETS = ("DEV-quick 30", "DEV-in 91", "VAL-in 77", "FIN-in 38", "E-in 168", "E-in の 1 区画 42")      # 画面が持つデータの組の名（組の名はこのどれかで始まる）
OTHER_SETS = r"(?<![A-Za-z])(?:E|DEV|VAL|FIN)-(?!(?:in|quick)(?![a-z]))[a-z]+|分布の(?!中)|(?:DEV|VAL|FIN)[ ・]\d+|\d{3,} ?問"      # DATA_SETS に無い組の名の形

def data_urls():
    urls = ["/", "/api/meta", "/api/status", "/api/records", "/api/active", "/api/last", "/api/bundle"]
    meta = json.loads(urllib.request.urlopen(BASE + "/api/meta", timeout=20).read().decode())
    return urls + ["/api/sample/" + x["id"] for x in meta.get("samples", [])]

def data_scan(urls, tag):
    hits, parts, bad = {}, {}, []
    for u in urls:
        try:
            t = urllib.request.urlopen(BASE + u, timeout=30).read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            t = e.read().decode("utf-8", "replace")
        except Exception as e:
            bad.append(f"{u} {type(e).__name__}")
            continue
        n, q = len(KITAI.findall(t)), len(PARTS.findall(t))
        if n:
            hits[u] = n
        if q:
            parts[u] = q
    check(f"{tag} v3.7.2 頁が読み込むデータの全部（{len(urls)} の口）で機体・機体の名・スペックの字 0（束の can_say を含む）", urls and not hits and not bad, f"当たり {hits}・読めない {bad}")
    if parts:
        print(f"INFO {tag} 部品・容量の字の数（中身は出さない・機体の字ではないかを見る）: {parts}")

data_scan(data_urls(), "data-before")
if __import__("os").environ.get("TEST_DATA_ONLY") == "1":
    n_ok = sum(1 for _, ok in RES if ok)
    print(f"== {n_ok}/{len(RES)} PASS（データの走査だけ）")
    sys.exit(0 if n_ok == len(RES) else 1)

from playwright.sync_api import sync_playwright

def _shot(pg, **kw):
    if __import__("os").environ.get("TEST_SHOTS") == "1":
        pg.screenshot(**kw)

HERE = Path(__file__).resolve().parents[1]
PAGE_MD5 = __import__("hashlib").md5((HERE / "index.html").read_bytes()).hexdigest()
SAMPLE2 = (HERE / "samples/evac-kakuu-2.csv").read_text(encoding="utf-8")
COLS_JS = """() => { const b = id => document.getElementById(id).getBoundingClientRect(); const C = b("ezColC"), R = b("ezSide"), W = document.documentElement.clientWidth;
  return {ok: C.width > 600 && R.width > 300 && C.right <= R.left + 1 && R.right <= W + 1 && document.documentElement.scrollWidth <= W + 1, C: Math.round(C.width), R: Math.round(R.width), W}; }"""
SPILL_JS = """() => { const W = document.documentElement.clientWidth; const out = [];
  for (const el of document.querySelectorAll('#v-easy *')) { if (!el.offsetParent || el.closest('.scroll')) continue;
    const r = el.getBoundingClientRect(); if (r.right > W + 1) out.push(el.tagName + '#' + el.id + '.' + el.className + ' ' + Math.round(r.right)); }
  return out; }"""
VISIBLE_TEXT_JS = """() => { const v = document.getElementById('v-easy'); const c = v.cloneNode(true);
  c.querySelectorAll('#ezResearch, [hidden], .ez-foot, .ez-ctag, .ez-fake').forEach(x => x.remove()); return c.innerText; }"""
CLOSERS43 = """() => [...document.querySelectorAll('button, [role=button]')].filter(b => { if (!b.getClientRects().length || getComputedStyle(b).visibility === 'hidden' || !/閉じる/.test(b.textContent)) return false;
  const r = b.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2; if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) return false; const e = document.elementFromPoint(x, y); return !!(e && b.contains(e)); }).length"""
STEPS_JS = """() => [...document.querySelectorAll('#ezSteps li')].map(li => li.className)"""
COLOR_JS = """(sel) => { const el = document.querySelector(sel); return el ? getComputedStyle(el).borderTopColor : null; }"""
FOLD_JS = """() => [2, 3].map(k => document.getElementById('ez' + k).classList.contains('fold'))"""
TOP_JS = """() => { const r = document.getElementById('ezSteps').getBoundingClientRect(); return [Math.round(r.top), Math.round(r.bottom)]; }"""

GAP_JS = """() => { const t = document.querySelector('.topbar'), s = document.getElementById('ez41Bar'); if (!t || !s) return [false, 'なし'];   // v4.1: 手順の帯は頭の帯のすぐ下の開閉の帯の中
  const y = t.getBoundingClientRect().bottom, b = s.getBoundingClientRect(), x = b.left + b.width / 2;
  const hit = [2, 6].map(d => { const e = document.elementFromPoint(x, y + d); return !!(e && e.closest('#ez41Bar')); });
  const bg = getComputedStyle(s).backgroundColor; return [hit.every(Boolean) && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent', hit.join(',') + '・' + bg]; }"""

def drawer(pg, want):
    if (pg.get_attribute("#ez41Tg", "aria-expanded") == "true") != want:
        pg.click("#ez41Tg" if want else "#ez41Close")
        pg.wait_for_timeout(300)

def rowfix(pg, row, want=True):
    sel = f"#ez41List tr[data-row='{row}'] .ez41-tog[aria-pressed='{'false' if want else 'true'}']"
    for _ in range(20):
        if not pg.locator(sel).count():
            break
        pg.click(sel + " >> nth=0")
        pg.wait_for_timeout(250)

def rowundo(pg, row):
    rowfix(pg, row, False)

def compare3(pg, ids=("r", "l", "rl")):
    pg.click("#ezChangeConds" if pg.is_visible("#ezChangeConds") else "#ez48sCmp")
    pg.wait_for_selector("#ezConds:not([hidden])", timeout=15000)
    for cid in ids:
        if not pg.is_checked(f"#ezCondList input[data-cid='{cid}']"):
            pg.click(f"#ezCondList label:has(input[data-cid='{cid}'])")
            pg.wait_for_timeout(120)

def jargon(pg):
    import re
    t = pg.evaluate(VISIBLE_TEXT_JS)
    return sorted({m.group(0).strip() for m in re.finditer(JARGON, t)})

def steps(pg):
    return pg.evaluate(STEPS_JS)

def read_csv_download(dl):
    p = dl.path()
    raw = Path(p).read_bytes()
    return raw, list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))

def wait_results(pg, timeout=240000):
    pg.wait_for_selector("#ez4:not([hidden])", timeout=timeout)
    pg.wait_for_timeout(400)
    more(pg, True)

def more(pg, want):
    b = pg.locator("#ez47More")
    if b.count() and (b.get_attribute("aria-expanded") == "true") != want:
        b.click()
        pg.wait_for_timeout(300)

def flow_main(pg, tag):
    ""
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    pg.on("console", lambda m: errs.append("console: " + m.text[:200]) if m.type == "error" else None)
    pg.set_viewport_size({"width": 1280, "height": 900})
    pg.goto(f"{BASE}/?theme=light")
    pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
    pg.wait_for_timeout(800)
    served = __import__("hashlib").md5(urllib.request.urlopen(BASE + "/", timeout=20).read()).hexdigest()
    check(f"{tag} 出ている頁はこの版の index（md5 が同じ）", served == PAGE_MD5 and pg.locator("#ezOnlyCols").count() == 1, served[:8])
    page_txt = urllib.request.urlopen(BASE + "/", timeout=20).read().decode("utf-8")
    check(f"{tag} v3.7.1 研究用の画面にも「機体」の字が無い（中立の語「実行環境」に替えた・込み具合の字は外した）", "機体" not in page_txt and "込み具合" not in page_txt
          and "手元の実行環境で動くローカルのモデル" in page_txt and page_txt.count("この実行環境の中で動く LLM") == 2 and "実際の所要は前後します" in page_txt)
    bj = urllib.request.urlopen(BASE + "/api/bundle", timeout=20).read().decode("utf-8")
    check(f"{tag} v3.7.2 結果の束（/api/bundle）にも「機体」の字が無い（can_say の 1 か所を「実行環境が空いている時に…」に）",
          "機体" not in bj and "込み具合" not in bj and "実行環境が空いている時に測った秒の中央値" in bj and json.loads(bj).get("fake") is not True)
    check(f"{tag} v3.7.2 直した束も server の形の照らし（check_bundle・伏せの照らし）が合（ok）", json.loads(bj).get("ok") is True)
    check(f"{tag} v3.8→v4.0 頁は明るい地（html の data-theme＝light・v4.0 の地の色 rgb(243, 245, 249)）・頭の帯に「〇〇市」・段の名は職員向けの短い名",
          pg.evaluate("() => document.documentElement.dataset.theme") == "light" and pg.evaluate("() => getComputedStyle(document.body).backgroundColor") == "rgb(243, 245, 249)"
          and "〇〇市" in pg.evaluate("() => getComputedStyle(document.querySelector('.topbar .brand'), '::before').content") and [t.strip() for t in pg.locator("#ezSteps .ez-stt").all_inner_texts()] == ["ファイルを選ぶ", "設定を見る", "点検する", "結果と直しの案", "表を直す", "保存する"]
          and pg.inner_text("#ezGo") == "点検を始める", pg.evaluate("() => getComputedStyle(document.body).backgroundColor"))
    check(f"{tag} 帯の下の重なる札（済み・いまここ・まだ）は無い", pg.locator(".ez-stlegend").count() == 0)
    check(f"{tag} 6 段の帯が出る・① がいまここ・ほかはまだ", steps(pg) == ["now", "todo", "todo", "todo", "todo", "todo"], str(steps(pg)))
    check(f"{tag} v3.8→v4.0 色: いまここ＝紺から青（v4.0 の色 rgb(31, 95, 174)）", pg.evaluate(COLOR_JS, "#ezSteps li.now .ez-stb") == "rgb(31, 95, 174)", pg.evaluate(COLOR_JS, "#ezSteps li.now .ez-stb"))
    check(f"{tag} 色: まだ＝灰（未着手）", pg.evaluate(COLOR_JS, "#ezSteps li.todo .ez-stb") == "rgb(107, 114, 128)", pg.evaluate(COLOR_JS, "#ezSteps li.todo .ez-stb"))
    check(f"{tag} ① だけ出て ②〜⑥ と直しの帯は隠れる", pg.is_visible("#ez1") and not any(pg.is_visible(f"#ez{k}") for k in range(2, 7)) and not pg.is_visible("#ezDock"))
    n_samples = pg.locator("#ezSamples [data-sid]").count()
    check(f"{tag} 見本の札が複数", n_samples >= 2, f"{n_samples} 枚")
    _shot(pg, path=str(OUT / f"{tag}-1-start.png"), full_page=True)

    pg.click("#ezSamples [data-sid='evac2']")
    pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
    pg.wait_for_timeout(500)
    plan = pg.inner_text("#ezPlanCard")
    check(f"{tag} ② 回す前にモデルと条件を見せる（表・使うモデル・確かめ方・決まりの使い方・送り先・時間）",
          all(x in plan for x in ("表", "使うモデル", "確かめ方", "決まりの使い方", "表の送り先", "かかる時間")), plan[:120].replace("\n", " / "))
    check(f"{tag} ① 済み（緑）・② いまここ", steps(pg)[:2] == ["done", "now"] and pg.evaluate(COLOR_JS, "#ezSteps li.done .ez-stb") == "rgb(21, 128, 61)",
          f"{steps(pg)} {pg.evaluate(COLOR_JS, '#ezSteps li.done .ez-stb')}")
    check(f"{tag} 表の中身（はじめの 5 行）を見られる", pg.is_visible("#ezPeek") and pg.locator("#ezPeekTbl tbody tr").count() == 5)
    _shot(pg, path=str(OUT / f"{tag}-2-plan.png"), full_page=True)

    pg.click("#ezGo")
    pg.wait_for_timeout(700)
    s3 = steps(pg)
    check(f"{tag} ③ 回している間は ③ が青（実行中）", s3[2] == "now" or pg.is_visible("#ez4"), str(s3))
    check(f"{tag} v4.1「点検を始める」でポップアップが閉じ、本体に進み", pg.get_attribute("#ez41Tg", "aria-expanded") == "false" and not pg.is_visible("#ez41Dr")
          and (pg.is_visible("#ez41Run") or pg.is_visible("#ez4")))
    wait_results(pg)
    n = int(pg.get_attribute("#ezHead .ez-head", "data-ezn"))
    nitems = pg.locator("#ezList .ez-item").count()
    ntog = pg.locator("#ezList .ez-tog").count()
    check(f"{tag} ④ 結果: 頭の数と一覧の数が合う", n == nitems and n > 0, f"頭 {n}・一覧 {nitems}")
    check(f"{tag} ④ 直す案のある所に「適用する」ボタン", ntog > 0 and pg.locator("#ezList .ez-item.fix").count() == ntog, f"{ntog}")
    check(f"{tag} ④ いまここ・③ 済み", steps(pg)[:4] == ["done", "done", "done", "now"], str(steps(pg)))
    check(f"{tag} v4.1 結果の後はポップアップが閉じたまま（② ③ は見えない）", pg.get_attribute("#ez41Tg", "aria-expanded") == "false" and not pg.is_visible("#ezPlanCard") and not pg.is_visible("#ezGo"))
    fs2 = pg.inner_text("#ezSteps")
    check(f"{tag} v4.1→v4.3 閉じた帯の段の枠に要約（表・確かめ方・表の送り先・結果）", pg.inner_text("#ez43V2").strip() != "" and "このパソコンの外に出ません" in fs2 and "避難場所の表" in fs2 and f"直すところ {n} か所" in fs2, fs2.replace("\n", " ")[:120])
    check(f"{tag} v3.7.1→v4.1 方法が 1 つの時の要約は「」で包まない", "「" not in fs2 and "」" not in fs2, fs2.replace("\n", " ")[:80])
    drawer(pg, True)
    rs = pg.inner_text("#ezRunSum") if pg.is_visible("#ezRunSum") else ""
    check(f"{tag} ③ に回した結果の要約（済み・時刻・かかった時間・直すところの数）", "済み" in rs and "終わりました" in rs and "かかった時間" in rs and f"直すところ {n} か所" in rs, rs.replace("\n", " ")[:120])
    check(f"{tag} v4.1 ポップアップの ③ の列から「もう一度確かめる」を押せる（畳まないので v3.7 の小さな釦は出さず、③ の大きな釦がその字になる）", pg.is_visible("#ezGo") and pg.inner_text("#ezGo") == "もう一度確かめる" and not pg.is_visible("#ezReRun"))
    check(f"{tag} v4.1 ② ③ は列の中で畳まない（開く・たたむの釦は出ない）・② の設定は見える", pg.evaluate(FOLD_JS) == [False, False] and not pg.is_visible("#ez2 .ez-fold") and pg.is_visible("#ezPlanCard"))
    drawer(pg, False)
    check(f"{tag} v4.1→v4.2 M8 ④ の頭: 直す前は中立の青・数を最も大きく（直すところ N か所）", pg.get_attribute("#ezHead .ez-head", "class") == "ez-head ez42-h" and pg.inner_text("#ezHead .ez42-bn") == str(n))
    tn = pg.evaluate("() => [...document.querySelectorAll('#ezHead .ez41-tile .ez41-tn')].map(e => parseInt(e.textContent))")
    check(f"{tag} v4.1 適用の前: 数の札は 3 枚（直す案がある所＝N・人が確かめる所・直した所 0）・③ の確かめ直しの知らせは出ない", tn == [ntog, n - ntog, 0]
          and not pg.is_visible("#ezReNote1") and pg.get_attribute("#ezGo", "aria-describedby") is None, str(tn))
    pg.click("#ezSteps [data-go='3']")
    pg.wait_for_timeout(600)
    check(f"{tag} v4.1 手順の帯で ③ を押すとポップアップが開き、焦点は ③ の列の見出し", pg.get_attribute("#ez41Tg", "aria-expanded") == "true" and pg.is_visible("#ezGo")
          and pg.evaluate("() => document.activeElement.id") == "ez41Ch3", pg.evaluate("() => document.activeElement.id"))
    _shot(pg, path=str(OUT / f"{tag}-3b-open3.png"), full_page=True)
    drawer(pg, False)
    dock = pg.inner_text("#ezDock")
    check(f"{tag} v3.7.1→v4.1 直しの帯: 指標は「直す案 N か所のうち 0 か所を直しました」（÷ を出さない）", f"直す案 {ntog} か所のうち 0 か所を直しました" in dock and "÷" not in dock, dock.replace("\n", " "))
    check(f"{tag} v3.9 ⑤ の表の全体は既定で畳む", pg.evaluate("() => document.getElementById('ezWhole').open") is False)
    pg.evaluate("() => { document.getElementById('ezWhole').open = true; }")
    check(f"{tag} ⑤ 適用の前は「まだ直していません」", "まだ直していません" in pg.inner_text("#ezDiff"))
    check(f"{tag} ⑥ 適用の前は保存のボタンが押せない", pg.is_disabled("#ezSave"))
    _shot(pg, path=str(OUT / f"{tag}-3-result.png"), full_page=True)

    rows_f = pg.evaluate("() => [...new Set(EZ.cur.map(c => c.row))].length")
    rows_x = pg.evaluate("() => [...new Set(EZ.cur.filter(canFix).map(c => c.row))].length")
    check(f"{tag} v3.9 ④ 既定は差分の画面（1 件ずつの札・表の中の場所・⑤ の替えた所の一覧は隠す）", pg.is_visible("#ezGd .ez-gtbl") and not pg.is_visible("#ezOneBox") and not pg.is_visible("#ezList")
          and pg.get_attribute("#ezChg", "hidden") is not None)
    gh = pg.inner_text("#ezGdHead")
    check(f"{tag} v3.9 ④ 頭: ファイルの名・直す所 N か所（− N ＋ M）", f"直す所 {n} か所" in gh and f"− {n}" in gh and f"＋ {ntog}" in gh and "避難場所の表" in gh, gh.replace("\n", " ")[:100])
    check(f"{tag} v3.9 ④ 直す行は − の行・直す案のある行は ＋ の行・行ごとに注", pg.locator("#ezGd tr.del").count() == rows_f and pg.locator("#ezGd tr.add").count() == rows_x
          and pg.locator("#ezGd tr.note").count() == rows_f, f"− {pg.locator('#ezGd tr.del').count()}・＋ {pg.locator('#ezGd tr.add').count()}・行 {rows_f}/{rows_x}")
    check(f"{tag} v3.9 ④ 変わるマスだけ濃い色（− と ＋ で N×2）・人が確かめるマスは別の印", pg.locator("#ezGd td.x").count() == 2 * ntog and pg.locator("#ezGd td.q").count() == n - ntog,
          f"{pg.locator('#ezGd td.x').count()}")
    BG = "(s) => getComputedStyle(document.querySelector(s)).backgroundColor"
    cols4 = [pg.evaluate(BG, s) for s in ("#ezGd tr.del td:not(.x):not(.ln):not(.xl):not(.sg)", "#ezGd tr.add td:not(.x):not(.ln):not(.xl):not(.sg)", "#ezGd tr.del td.x", "#ezGd tr.add td.x")]
    check(f"{tag} v3.9 ④ 色: − の行は赤の地・＋ の行は緑の地・変わるマスはそれより濃い", cols4 == ["rgb(253, 241, 240)", "rgb(239, 248, 242)", "rgb(246, 205, 200)", "rgb(195, 230, 207)"], str(cols4))
    check(f"{tag} v3.9 ④ 見出しの行は上に固定・行番号の列は左に固定",
          pg.evaluate("() => [getComputedStyle(document.querySelector('#ezGd thead th')).position, getComputedStyle(document.querySelector('#ezGd tbody td.ln')).position]") == ["sticky", "sticky"])
    nt = pg.inner_text("#ezGd tr.note >> nth=0")
    check(f"{tag} v3.9 ④ 注: 何件目・Excel の行・「列」と今 → 直す・合わない決まり", "件目" in nt and "Excel では" in nt and "「" in nt and "→" in nt, nt.replace("\n", " ")[:120])
    check(f"{tag} v3.9→v4.2 H4 ④ 表の中の行の帯に直す釦を出さない（1 行の直しは一覧の 1 か所）", pg.locator("#ezGd .ez-grow:visible").count() == 0 and pg.locator("#ezGd .ez-gundo:visible").count() == 0)
    segs = pg.evaluate("() => ezGdSegs('t', new Set([1, 2, 3, 10, 11, 12]), 12).map(s => s.t === 'gap' ? `${s.a}-${s.b}` : s.n).join(',')")
    check(f"{tag} v3.9 畳む所の分け方（見せる行の間は 1 つの畳みに）", segs == "1,2,3,4-9,10,11,12", segs)
    nlog0 = int(pg.inner_text("#ezLogN"))
    r1 = pg.evaluate("() => EZ.cur.find(canFix).row")
    k1 = pg.evaluate("(r) => EZ.cur.filter(c => c.row === r && canFix(c)).length", r1)
    rowfix(pg, r1)
    check(f"{tag} v3.9→v4.2 一覧でその行を直す: 表の中のその行は「✓ 直した」（釦は出さない）", pg.locator(f"#ezGd tr.del.done[data-row='{r1}']").count() == 1
          and "直した" in pg.inner_text(f"#ezGd tr.note[data-row='{r1}']") and pg.locator("#ezGd .ez-gundo:visible").count() == 0)
    check(f"{tag} v3.9→v4.2 ⑤ 直した後の差分: 頭「直した所 K か所（1 行）」・− ＋ の 2 行（行の釦は出さない）", f"直した所 {k1} か所（1 行）" in pg.inner_text("#ezGd5Head")
          and pg.locator("#ezGd5 tr.del").count() == 1 and pg.locator("#ezGd5 tr.add").count() == 1 and pg.locator("#ezGd5 .ez-gundo:visible").count() == 0 and pg.locator("#ezDiff td.chg").count() == k1,
          pg.inner_text("#ezGd5Head").replace("\n", " ")[:80])
    ng, nctx = pg.locator("#ezGd5 tr.gap").count(), pg.locator("#ezGd5 tr.ctx").count()
    check(f"{tag} v3.9 ⑤ 直した行の前後 2 行の外は「… N 行を畳んでいます（開く）」", ng >= 1 and "行を畳んでいます" in pg.inner_text("#ezGd5 tr.gap >> nth=0") and nctx <= 4, f"畳み {ng}・文脈の行 {nctx}")
    pg.click("#ezGd5 .ez-gfold >> nth=0")
    pg.wait_for_timeout(200)
    nctx2 = pg.locator("#ezGd5 tr.ctx").count()
    check(f"{tag} v3.9 畳みを開くと行が出る（aria-expanded）", nctx2 > nctx and pg.get_attribute("#ezGd5 .ez-gfold >> nth=0", "aria-expanded") == "true", f"{nctx} → {nctx2}")
    pg.click("#ezGd5 .ez-gfold >> nth=0")
    pg.wait_for_timeout(200)
    check(f"{tag} v3.9 畳みをもう一度押すと畳む", pg.locator("#ezGd5 tr.ctx").count() == nctx)
    rowundo(pg, r1)
    check(f"{tag} v3.9→v4.2 一覧で取り消す: 直した所 0・⑤ は「まだ直していません」", pg.locator("#ezDiff td.chg").count() == 0 and pg.locator("#ezGd5 tr.del").count() == 0
          and "まだ直していません" in pg.inner_text("#ezGd5"))
    check(f"{tag} v3.9→v4.2 記録は 1 か所ごと（直す K 回・取り消す K 回）", int(pg.inner_text("#ezLogN")) == nlog0 + 2 * k1, pg.inner_text("#ezLogN"))
    drawer(pg, True); pg.check("#ezGdCols"); drawer(pg, False)
    pg.wait_for_timeout(200)
    fcols = pg.evaluate("() => new Set(EZ.cur.map(c => c.column)).size")
    nth4 = pg.locator("#ezGd thead th").count()
    check(f"{tag} v3.9 ④「直す列だけを見る」: 行・Excel・印＋直す列＋名前の列", nth4 <= 3 + fcols + 1 and pg.locator("#ezGd td.x").count() == 2 * ntog, f"th {nth4}・直す列 {fcols}")
    drawer(pg, True); pg.uncheck("#ezGdCols"); drawer(pg, False)
    pg.wait_for_timeout(200)
    check(f"{tag} v3.9「直す列だけ」を外すと全部の列", pg.locator("#ezGd thead th").count() == 3 + len(pg.evaluate("() => EZ.data.table.columns")))
    nlog_v39 = int(pg.inner_text("#ezLogN")) - nlog0
    _shot(pg, path=str(OUT / f"{tag}-3e-gd.png"), full_page=True)

    drawer(pg, True); pg.check("#ezOneByOne"); drawer(pg, False)
    pg.wait_for_timeout(200)
    check(f"{tag} v3.9「1 件ずつ見る」で v3.8 の札（表の中の場所・1 件ずつ・⑤ の替えた所）が出る", pg.is_visible("#ezList") and pg.is_visible("#ezMap .ez-mtbl") and pg.get_attribute("#ezChg", "hidden") is None)
    pg.evaluate("() => { document.getElementById('ezWhole').open = true; }")

    first = pg.locator("#ez41List .ez41-tog").first
    before_v = pg.locator("#ezList .ez-item.fix").first.locator(".ez-val").nth(0).inner_text()
    fix_v = pg.locator("#ezList .ez-item.fix").first.locator(".ez-val.new").inner_text()
    first.click()
    pg.wait_for_timeout(300)
    check(f"{tag} 1 件を適用: 札が緑・ボタンは「外す」", pg.locator("#ezList .ez-item.applied").count() == 1 and pg.locator("#ez41List .ez41-tog").first.inner_text() == "取り消す" and pg.locator("#ezList .ez-tog:visible").count() == 0)
    chg = pg.locator("#ezDiff td.chg")
    check(f"{tag} ⑤ 差の表: 替わったセル 1 つ（前の値に線・後の値）", chg.count() == 1 and chg.first.locator("del").inner_text() == before_v and chg.first.locator("ins").inner_text() == fix_v,
          f"{chg.count()}")
    check(f"{tag} v4.2 H7 1 件を直した後: ④ 済み・⑤ いまここ（残りがある間は済みにしない）・⑥ まだ", steps(pg) == ["done", "done", "done", "done", "now", "todo"], str(steps(pg)))
    check(f"{tag} v3.7.1→v4.1 帯: N か所のうち 1 か所", f"{ntog} か所のうち 1 か所を直しました" in pg.inner_text("#ezDockN"), pg.inner_text("#ezDockN").replace("\n", " "))
    check(f"{tag} v4.1→v4.2 M8 ④ の頭: 一部を直した時も中立の青（N か所のうち 1 か所を直しました）", pg.get_attribute("#ezHead .ez-head", "class") == "ez-head ez42-h" and "か所のうち 1 か所を直しました" in pg.inner_text("#ezHead .ez42-state"),
          pg.inner_text("#ezHead .ez42-state"))
    check(f"{tag} v3.7.1→v4.2 M8 一部を直した時の頭は赤の警告にしない", pg.evaluate(COLOR_JS, "#ezHead .ez-head") != "rgb(180, 35, 24)", pg.evaluate(COLOR_JS, "#ezHead .ez-head"))
    drawer(pg, True)
    rn = pg.inner_text("#ezReNote2") if pg.is_visible("#ezReNote2") else ""
    drawer(pg, False)
    check(f"{tag} v3.7.1→v4.1 直しを当てている時、ポップアップの ③ の列に「確かめ直すと直し N か所は全部外れます」", "1 か所は全部外れます" in rn and "保存" in rn and pg.get_attribute("#ezGo", "aria-describedby") == "ezReNote2", rn[:80])
    check(f"{tag} v4.2 H5 押した後の知らせ（直しました・字だけ＝中に釦を置かない）", pg.is_visible("#ezToast") and "直しました" in pg.inner_text("#ezToastT") and pg.locator("#ezToast button:visible").count() == 0,
          pg.inner_text("#ezToastT") if pg.is_visible("#ezToast") else "隠れている")
    _shot(pg, path=str(OUT / f"{tag}-3c-toast.png"), full_page=False)
    pg.locator("#ez41List .ez41-tog").first.click()
    pg.wait_for_timeout(300)
    check(f"{tag} 外す: 替わったセル 0・④ いまここに戻る", pg.locator("#ezDiff td.chg").count() == 0 and steps(pg)[3] == "now", str(steps(pg)))
    pg.locator("#ez41List .ez41-tog").first.click()
    pg.wait_for_timeout(300)
    pg.click("#ezUndo")
    pg.wait_for_timeout(300)
    check(f"{tag} v4.2 H5 帯の「↶ 1 つ前に戻す」で戻る（セル 0・知らせは「1 つ前に戻しました」・焦点は帯のボタン）",
          pg.locator("#ezDiff td.chg").count() == 0 and "1 つ前に戻しました" in pg.inner_text("#ezToastT") and not pg.is_visible("#ezToastUndo")
          and pg.evaluate("() => document.activeElement.id") in ("ezUndo", "ezRedo"), pg.evaluate("() => document.activeElement.id"))

    pg.click("#ezApplyAll")
    pg.wait_for_timeout(300)
    check(f"{tag} 全部を適用: 替わったセル＝直す案の数（v3.7.1→v4.1 帯は N か所のうち N か所を直しました）", pg.locator("#ezDiff td.chg").count() == ntog and f"{ntog} か所のうち {ntog} か所を直しました" in pg.inner_text("#ezDockN"),
          f"{pg.locator('#ezDiff td.chg').count()} / {ntog}")
    check(f"{tag} v4.1 ④ の頭: 全部を適用したら緑（直すところ N か所を、全部直しました）", pg.get_attribute("#ezHead .ez-head", "class") == "ez-head fixed" and "全部直しました" in pg.inner_text("#ezHead .ez42-state")
          and pg.evaluate(COLOR_JS, "#ezHead .ez-head") == "rgb(21, 128, 61)", pg.evaluate(COLOR_JS, "#ezHead .ez-head"))
    check(f"{tag} v4.1 全部を適用した後は「次にすること」も済みの形（「直す」を押せと言わない）",
          "直しの案は、全部直しました" in pg.inner_text("#ezHead .ez-todo-box") and pg.locator("#ezHead li.ez-did").count() == 1 and "よければ" not in pg.inner_text("#ezHead .ez-todo-box"))
    tn2 = pg.evaluate("() => [...document.querySelectorAll('#ezHead .ez41-tile .ez41-tn')].map(e => parseInt(e.textContent))")
    check(f"{tag} v4.1 全部を適用したら「直した所」の札＝N（緑）", tn2[2:] == [ntog] and pg.evaluate(COLOR_JS, "#ezHead .ez-tag.applied") == "rgb(21, 128, 61)", f"{tn2}・{pg.evaluate(COLOR_JS, '#ezHead .ez-tag.applied')}")
    check(f"{tag} v3.7.1 方法が 1 つの時は「ほかの方法の直し」の行は出ない", pg.locator("#ezHead .ez-oth").count() == 0)
    check(f"{tag} v3.9 全部を適用: ④ の直す行は全部「✓ 直した」・⑤ は直した所 N か所（行ごとに「この行を元に戻す」）", pg.locator("#ezGd tr.del.done").count() == rows_x
          and f"直した所 {ntog} か所" in pg.inner_text("#ezGd5Head") and pg.locator("#ezGd5 .ez-gundo:visible").count() == 0 and pg.locator("#ezGd5 td.x").count() == 2 * ntog,
          pg.inner_text("#ezGd5Head").replace("\n", " ")[:80])
    pg.click("#ezSteps [data-go='3']")
    pg.wait_for_timeout(600)
    rn2 = pg.inner_text("#ezReNote2") if pg.is_visible("#ezReNote2") else ""
    check(f"{tag} v3.7.1→v4.1 ③ の列を開くと「もう一度確かめる」の下にも同じ知らせ（N か所）", f"{ntog} か所は全部外れます" in rn2 and pg.is_visible("#ezGo"), rn2[:80])
    _shot(pg, path=str(OUT / f"{tag}-3d-renote.png"), full_page=False)
    drawer(pg, False)
    ncol = len(pg.evaluate("() => EZ.data.table.columns"))
    chgc = len(set(pg.evaluate("() => [...EZ.applied.values()].map(e => e.column)")))
    nth = pg.locator("#ezDiff thead th").count()
    check(f"{tag} ⑤ 替わった列だけ（件目＋名前の列＋替わった列）", nth <= chgc + 2 and nth < ncol + 1 and pg.locator("#ezDiff td.chg").count() == ntog, f"th {nth}・替わった列 {chgc}・全部の列 {ncol}")
    check(f"{tag} ⑤ 件目の列は左に固定（sticky）", pg.evaluate("() => getComputedStyle(document.querySelector('#ezDiff tbody td')).position") == "sticky")
    check(f"{tag} 記録の字は「操作 N 回」と「いま直している所 M か所」", "操作" in pg.inner_text("#ezLogBox summary") and f"いま直している所 {ntog} か所" in pg.inner_text("#ezLogBox summary"),
          pg.inner_text("#ezLogBox summary"))
    pg.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
    pg.wait_for_timeout(400)
    tb = pg.evaluate(TOP_JS)
    check(f"{tag} 下までスクロールしても手順の帯は上に見えている（v4.1: 頭の帯の下の開閉の帯の中＝下の端 160 まで）", 0 <= tb[0] and tb[1] <= 160, str(tb))
    gp = pg.evaluate(GAP_JS)
    check(f"{tag} v4.0 v4.1 頭の帯のすぐ下は開閉の帯（地の色で塗られ、下へ流れた札が覗かない）", gp[0], gp[1])
    _shot(pg, path=str(OUT / f"{tag}-4b-sticky.png"), full_page=False)
    pg.evaluate("() => window.scrollTo(0, 0)")
    _shot(pg, path=str(OUT / f"{tag}-4-applied.png"), full_page=True)
    pg.click("#ezUndo")
    pg.wait_for_timeout(300)
    check(f"{tag} 元に戻す（1 回）: 全部を適用の前（0）に戻る", pg.locator("#ezDiff td.chg").count() == 0)
    check(f"{tag} v3.7.1 直しが 0 に戻ると、確かめ直しの知らせは消える", not pg.is_visible("#ezReNote1") and pg.get_attribute("#ezGo", "aria-describedby") is None)
    pg.keyboard.press("Control+y")
    pg.wait_for_timeout(300)
    check(f"{tag} Ctrl＋Y でやり直す: 全部に戻る", pg.locator("#ezDiff td.chg").count() == ntog)
    pg.keyboard.press("Control+z")
    pg.wait_for_timeout(300)
    check(f"{tag} Ctrl＋Z で元に戻す", pg.locator("#ezDiff td.chg").count() == 0)
    pg.click("#ezRedo")
    pg.wait_for_timeout(300)
    check(f"{tag} やり直すのボタン", pg.locator("#ezDiff td.chg").count() == ntog)

    nmap = pg.locator("#ezMap td[data-i]").count()
    check(f"{tag} v3.8 ④ 表の中の場所: 印のマス＝直すところの数・全部当てた後は ✓（on）", nmap == nitems and pg.locator("#ezMap td.on").count() == ntog, f"印 {nmap}・案 {nitems}")
    check(f"{tag} v3.8 ④ 直す案のある件は − いまの値／＋ 直しの案 の 2 行（消える字・入る字の印）",
          pg.locator("#ezList .ez-item.fix .ez-dl.del").count() == ntog and pg.locator("#ezList .ez-item.fix .ez-dl.add").count() == ntog
          and pg.locator("#ezList .ez-item.fix mark.ez-mdel, #ezList .ez-item.fix mark.ez-mins").count() > 0)
    nchg = pg.locator("#ezChg .ez-chgi").count()
    check(f"{tag} v3.8 ⑤ 実際に替えた所 N か所（− 前の値／＋ 後の値・件ごとに元に戻す）", nchg == ntog and f"実際に替えた所 {ntog} か所" in pg.inner_text("#ezChg")
          and pg.locator("#ezChg .ez-undo1:visible").count() == 0, f"{nchg}")
    pg.locator("#ez41List .ez41-tog[aria-pressed='true']").first.click()
    pg.wait_for_timeout(300)
    check(f"{tag} v3.8 ⑤ 1 件だけ元に戻す: 替えた所 N−1・差の表も N−1・④ のその件は「適用する」に戻る",
          pg.locator("#ezChg .ez-chgi").count() == ntog - 1 and pg.locator("#ezDiff td.chg").count() == ntog - 1 and pg.locator("#ez41List .ez41-tog[aria-pressed='false']").count() == 1)
    pg.click("#ezUndo")
    pg.wait_for_timeout(300)
    check(f"{tag} v3.8 その元に戻しも「元に戻す」で取り消せる（全部に戻る）", pg.locator("#ezDiff td.chg").count() == ntog and pg.locator("#ezChg .ez-chgi").count() == ntog)
    drawer(pg, True); pg.uncheck("#ezOnlyChanged"); drawer(pg, False)
    pg.wait_for_timeout(200)
    check(f"{tag} ⑤「替わった行だけ」を外すと表の全体（12 行）", pg.locator("#ezDiff tbody tr").count() == 12)
    drawer(pg, True); pg.check("#ezOnlyChanged"); drawer(pg, False)
    drawer(pg, True); pg.uncheck("#ezOnlyCols"); drawer(pg, False)
    pg.wait_for_timeout(200)
    check(f"{tag} ⑤「替わった列だけ」を外すと全部の列", pg.locator("#ezDiff thead th").count() == ncol + 1, str(pg.locator("#ezDiff thead th").count()))
    drawer(pg, True); pg.check("#ezOnlyCols"); drawer(pg, False)
    drawer(pg, True); pg.uncheck("#ezOneByOne"); drawer(pg, False)
    pg.wait_for_timeout(200)
    check(f"{tag} v3.9「1 件ずつ見る」を外すとまた隠れる", not pg.is_visible("#ezList") and pg.get_attribute("#ezChg", "hidden") is not None)

    with pg.expect_download() as di:
        pg.click("#ezSave")
    raw, rows = read_csv_download(di.value)
    pg.wait_for_timeout(500)
    orig = list(csv.reader(io.StringIO(SAMPLE2)))
    fixes = pg.evaluate("() => [...EZ.applied.values()].map(e => [e.row, e.column, e.after])")
    cols = rows[0] if rows else []
    ok_fix = all(rows[r][cols.index(c)] == v for r, c, v in fixes) if rows else False
    keys = {(r, c) for r, c, _ in fixes}
    ok_rest = all(rows[i][j] == orig[i][j] for i in range(1, len(orig)) for j in range(len(cols)) if (i, cols[j]) not in keys) if len(rows) == len(orig) else False
    check(f"{tag} 直した表の CSV: BOM 付き・適用したセルだけが替わる", raw[:3] == b"\xef\xbb\xbf" and ok_fix and ok_rest and di.value.suggested_filename.startswith("直した表_"),
          f"{di.value.suggested_filename} fix={ok_fix} rest={ok_rest}")
    check(f"{tag} 保存の後: 全部の手順が済み（緑）", steps(pg) == ["done"] * 6 and "全部の手順が済みました" in pg.inner_text("#ezStepNow"), str(steps(pg)))
    m3 = pg.inner_text("#ezMsg3")
    check(f"{tag} v3.7.1 保存の後: 決まりで確かめ直した数（直す前の N か所のうち M か所が消えた・÷ を出さない）", "保存しました" in m3 and "確かめ直すと" in m3 and "÷" not in m3
          and ("か所が消えた" in m3 or "直す前 0 か所" in m3), m3[:160].replace("\n", " / "))
    nlog = int(pg.inner_text("#ezLogN"))
    check(f"{tag} 適用の記録の件数（適用・外す・適用・知らせで戻す・全部・戻す×2・やり直す×2・v3.8 の ⑤ の件ごとに元に戻す〈外す〉とその取り消し〈元に戻す〉・保存＝12・v3.9 の差分の画面での操作の分を足す）", nlog == 12 + nlog_v39, f"{nlog}（v3.9 の分 {nlog_v39}）")
    with pg.expect_download() as dl:
        pg.click("#ezSaveLog")
    raw2, lrows = read_csv_download(dl.value)
    ops = [r[1] for r in lrows[1:]]
    check(f"{tag} 記録の CSV: 見出しと操作（適用・外す・全部を適用・元に戻す・やり直す・保存）",
          lrows and lrows[0][:3] == ["時刻", "操作", "件目"] and all(any(o.startswith(x) for o in ops) for x in ("直す", "取り消す", "全部直す", "1 つ前に戻す", "やり直す", "保存")) and not any(o.startswith(("適用", "外す", "全部を適用", "元に戻す")) for o in ops),
          f"{len(lrows)} 行")
    ls = pg.evaluate("() => { try { return JSON.parse(localStorage.getItem('ez36-apply-log') || '[]').length } catch (e) { return -1 } }")
    check(f"{tag} 記録はブラウザの中にも残る", ls >= 1, f"{ls}")
    check(f"{tag} 専門の語が職員の画面に出ない", not jargon(pg), str(jargon(pg)))
    check(f"{tag} v3.7.1 職員の画面に「÷」が出ない", "÷" not in pg.evaluate(VISIBLE_TEXT_JS))
    check(f"{tag} はみ出し 0", not pg.evaluate(SPILL_JS), str(pg.evaluate(SPILL_JS)[:3]))
    _shot(pg, path=str(OUT / f"{tag}-5-saved.png"), full_page=True)
    pg.emulate_media(media="print")
    pg.wait_for_timeout(300)
    check(f"{tag} 印刷の形: 手順の帯・直しの帯・知らせは出ない", not pg.is_visible("#ezSteps") and not pg.is_visible("#ezDock") and not pg.is_visible("#ezToast"))
    _shot(pg, path=str(OUT / f"{tag}-6-print.png"), full_page=True)
    pg.emulate_media(media="screen")
    pg.wait_for_timeout(200)

    pg.click("#ezRecheck")
    pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
    pg.wait_for_timeout(500)
    check(f"{tag} v4.1 直した表で、もう一度確かめる: ポップアップが開く", pg.get_attribute("#ez41Tg", "aria-expanded") == "true" and pg.is_visible("#ezGo"))
    check(f"{tag} 直した表で、もう一度確かめる: ② に戻り、表の名は「直した表_」", steps(pg)[:2] == ["done", "now"] and "直した表_" in pg.inner_text("#ezChosenTxt") and not pg.is_visible("#ez4"))
    check(f"{tag} 結果の前は ② ③ を畳まない（開く・たたむのボタンも出ない）", pg.evaluate(FOLD_JS) == [False, False] and not pg.is_visible("#ez2 .ez-fold"))
    check(f"{tag} JS の誤り 0", not errs, "; ".join(errs[:3]))

def flow_compare(pg, tag):
    ""
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    pg.on("console", lambda m: errs.append("console: " + m.text[:200]) if m.type == "error" else None)
    pg.set_viewport_size({"width": 1600, "height": 1000})
    pg.emulate_media(color_scheme="dark")
    pg.goto(f"{BASE}/?theme=dark")
    pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
    pg.wait_for_timeout(800)
    cols = pg.evaluate(COLS_JS)
    check(f"{tag} v4.1 横長: 本体の中・右の 2 つの区画が横に並ぶ（頁は横に流れない）", cols["ok"], str(cols))
    check(f"{tag} v3.8→v4.0 暗い設定と ?theme=dark でも明るい地（data-theme＝light・v4.0 の地 rgb(243, 245, 249)）・いまここ＝紺", pg.evaluate("() => document.documentElement.dataset.theme") == "light" and pg.evaluate("() => getComputedStyle(document.body).backgroundColor") == "rgb(243, 245, 249)" and pg.evaluate(COLOR_JS, "#ezSteps li.now .ez-stb") == "rgb(31, 95, 174)", pg.evaluate(COLOR_JS, "#ezSteps li.now .ez-stb"))
    topv = pg.evaluate("() => [getComputedStyle(document.documentElement).getPropertyValue('--ez-top').trim(), document.querySelector('.topbar').offsetHeight]")
    check(f"{tag} v3.8 狭い画面: 手順の帯の留まる位置（--ez-top）＝頭の帯の高さ（画面の切り替えの後に測り直す）", topv[0] == f"{topv[1]}px", str(topv))
    pg.click("#ezSamples [data-sid='evac2']")
    pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
    compare3(pg)
    pg.wait_for_timeout(300)
    npick = pg.locator("#ezCondList input:checked").count()
    check(f"{tag} 比べの既定は 3 つ", npick == 3, f"{npick}")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(200)
    check(f"{tag} Esc で選びを閉じる", not pg.is_visible("#ezConds"))
    compare3(pg)
    pg.click("#ezCondsOk")
    pg.wait_for_timeout(300)
    check(f"{tag} ② の札に 3 つの方法とそれぞれのモデル", pg.locator("#ezPlanCard .ez-cond").count() == 3 and pg.locator("#ezPlanCard .ez-cmodel").count() == 3)
    pg.click("#ezGo")
    wait_results(pg)
    cards = pg.locator("#ezCmp .ez-cc").count()
    cmp_t = pg.inner_text("#ezCmp")
    check(f"{tag} v3.7.1 比べ: 札 3 枚・指標は「N のうち M」（÷ を出さない）", cards == 3 and "入れたまちがい" in cmp_t and "マスのうち" in cmp_t and "直すところ" in cmp_t and "か所のうち" in cmp_t
          and "÷" not in cmp_t, f"{cards}")
    check(f"{tag} v3.7.2 比べの札の見出しは「直す案の出た数」（所／ところの重なりを外した）・表は「N つの方法のうち M つ」",
          "直す案の出た数" in cmp_t and "直す案のある所" not in cmp_t and "つの方法のうち" in cmp_t)
    fs2c = pg.inner_text("#ez43V2")
    check(f"{tag} v4.1→v4.3 比べた時の閉じた帯の ② の値: 方法の名を「・」で 3 つ並べ（3 つを比べる）", __import__("re").search(r"^.+・.+・.+（3 つを比べる）$", fs2c.strip()) is not None, fs2c.replace("\n", " ")[:120])
    nb = pg.locator("#ezArmPick [data-ezone]").count()
    check(f"{tag} 直しの案を見る方法を選べる", nb >= 2, f"{nb}")
    sc = pg.evaluate("""() => { const s = document.querySelector('#ezGd .ez-gsc'), b = document.querySelector('#ezGd .ez-grow'), W = document.documentElement.clientWidth;
      return [s.scrollWidth > s.clientWidth, s.getBoundingClientRect().right <= W + 1, b ? b.getBoundingClientRect().right <= W : true]; }""")
    gdc = pg.is_checked("#ezGdCols")
    drawer(pg, True); pg.uncheck("#ezGdCols"); drawer(pg, False)
    pg.wait_for_timeout(200)
    sc0 = pg.evaluate("() => { const s = document.querySelector('#ezGd .ez-gsc'); return s.scrollWidth > s.clientWidth; }")
    drawer(pg, True); pg.check("#ezGdCols"); drawer(pg, False)
    pg.wait_for_timeout(200)
    check(f"{tag} v3.9→v4.2 M4 中の区画: 既定は「直す列だけを見る」・全部の列では差分の表は枠の中で横に流せる・枠は画面に収まる（行の釦は出さない）", gdc and sc0 and sc[1] and sc[2], f"既定 {gdc}・全部の列で流せる {sc0}・{sc}")
    check(f"{tag} v4.1 比べの後もポップアップは閉じたまま・③ の列の要約に 3 つの方法", pg.get_attribute("#ez41Tg", "aria-expanded") == "false" and pg.locator("#ezRunSum li").count() == 3)
    _shot(pg, path=str(OUT / f"{tag}-1-compare.png"), full_page=True)

    if pg.locator("#ezArmPick [data-ezone='r']").count():
        drawer(pg, True); pg.click("#ezArmPick [data-ezone='r']"); drawer(pg, False)
        pg.wait_for_timeout(200)
        pg.click("#ezApplyAll")
        pg.wait_for_timeout(300)
        nr = pg.locator("#ezDiff td.chg").count()
        target = "rl" if pg.locator("#ezArmPick [data-ezone='rl']").count() else "l"
        drawer(pg, True); pg.click(f"#ezArmPick [data-ezone='{target}']"); drawer(pg, False)
        pg.wait_for_timeout(300)
        dk = pg.inner_text("#ezDockN")
        check(f"{tag} 方法を替えても、当てた直しは残る（v4.1: ほかの確かめ方の直しとして数える）", nr > 0 and pg.locator("#ezDiff td.chg").count() == nr and "ほかの確かめ方の直し" in dk, dk.replace("\n", " "))
        oh = pg.inner_text("#ezHead .ez-oth") if pg.locator("#ezHead .ez-oth").count() == 1 else ""
        check(f"{tag} v3.7.1→v4.1 ④ の頭にも「ほかの確かめ方の直し N か所 … 保存する表に入ります」（知らせの数とそろう）", f"{nr} か所" in oh and "保存する表に入ります" in oh, oh[:80])
        oth = pg.locator("#ezList .ez-tag.other").count()
        check(f"{tag} v3.9 ④ 差分の注にも「別の方法の直しを適用中」（1 件ずつの札と同じ数）", pg.locator("#ezGd .ez-tag.other").count() == oth, f"{oth}")
        drawer(pg, True); pg.check("#ezOneByOne"); drawer(pg, False)
        pg.wait_for_timeout(200)
        if oth:
            pg.locator("#ez41List tr:has(.ez42-stx.oth) .ez41-tog").first.click()
            pg.wait_for_timeout(300)
            check(f"{tag} v4.2 H4 一覧の「この案で直す」で置き換え（記録に「この案で直す」）", "この案で直す" in (pg.text_content("#ezLog") or ""))
        else:
            check(f"{tag} （同じセルの別の方法の案は無かった・置き換えは試さず）", True)
    check(f"{tag} 専門の語が職員の画面に出ない", not jargon(pg), str(jargon(pg)))
    check(f"{tag} v3.7.1 職員の画面に「÷」が出ない", "÷" not in pg.evaluate(VISIBLE_TEXT_JS))
    spill = pg.evaluate(SPILL_JS)
    check(f"{tag} 狭い画面ではみ出し 0", not spill, str(spill[:3]))
    _shot(pg, path=str(OUT / f"{tag}-2-applied.png"), full_page=True)
    check(f"{tag} JS の誤り 0", not errs, "; ".join(errs[:3]))

def flow_v40(pg, tag):
    ""
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    pg.set_viewport_size({"width": 1920, "height": 1080})
    pg.goto(f"{BASE}/")
    pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
    pg.wait_for_timeout(800)
    c19 = pg.evaluate(COLS_JS)
    check(f"{tag} v4.0→v4.1 1920 幅: 本体の 2 つの区画が横に並び、画面をいっぱいに使う（中の区画が幅の 6 割以上）", c19["ok"] and c19["C"] >= 0.6 * c19["W"] - 40, str(c19))
    check(f"{tag} v4.0 主の画面に研究用の札が無い（頭の帯の「研究用」・研究用の折りたたみ・頁の切り替え）・デモ用の釦は頭の帯に 1 つ",
          not pg.is_visible(".topbar .ez-to-r") and not pg.is_visible("#ezResearch") and not pg.is_visible(".topbar nav") and pg.is_visible("#ezDemoBtn"))
    vis = pg.evaluate(VISIBLE_TEXT_JS)
    check(f"{tag} v4.0 主の画面の字に「研究」「デモ」は頭の帯の釦の 1 か所だけ", vis.count("研究") == 0 and vis.count("デモ") <= 1, f"研究 {vis.count('研究')}・デモ {vis.count('デモ')}")
    pg.set_viewport_size({"width": 1600, "height": 1000})
    pg.click("#ezSamples [data-sid='evac2']")
    pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
    pg.click("#ezGo")
    wait_results(pg)
    rows = pg.evaluate("() => [...new Set(EZ.cur.map(c => c.row))].sort((a, b) => a - b)")
    s0 = pg.inner_text("#ezSideBody")
    check(f"{tag} v4.0 右の区画: 点検の後は直す行の 1 つ目を選び、その行の注（件目・Excel の行・今の値・直す値・合わない決まり）", f"{rows[0]} 件目" in s0 and "Excel では" in s0 and "今の値" in s0
          and pg.locator("#ezSideBody .ez-side-l > li").count() == pg.evaluate("(r) => EZ.cur.filter(c => c.row === r).length", rows[0]) and pg.locator(f"#ezGd tr.del.sel[data-row='{rows[0]}']").count() == 1, s0.replace("\n", " ")[:100])
    pg.click("#ezSideBody [data-side='1']")
    pg.wait_for_timeout(200)
    check(f"{tag} v4.0 右の区画:「次の行 →」で次の直す行へ（表の印も移る）", f"{rows[1]} 件目" in pg.inner_text("#ezSideBody") and pg.locator(f"#ezGd tr.del.sel[data-row='{rows[1]}']").count() == 1
          and f"2 ／ {len(rows)} 行" in pg.inner_text("#ezSidePos"))
    pg.click(f"#ezGd tr.del[data-row='{rows[-1]}'] td.ln")
    pg.wait_for_timeout(200)
    check(f"{tag} v4.0 表の行を押すとその行を選ぶ", f"{rows[-1]} 件目" in pg.inner_text("#ezSideBody") and pg.is_disabled("#ezSideBody [data-side='1']"))
    k = pg.evaluate("(r) => EZ.cur.filter(c => c.row === r && canFix(c)).length", rows[-1])
    if k:
        rowfix(pg, rows[-1])
        check(f"{tag} v4.0→v4.2 一覧でその行を直すと、右は「✓ 直した」（右には直す釦を置かない）", pg.locator("#ezDiff td.chg").count() == k and "直した" in pg.inner_text("#ezSideBody")
              and pg.locator("#ezSideBody .ez-grow, #ezSideBody .ez-gundo").count() == 0, f"{k}")
        rowundo(pg, rows[-1])
        check(f"{tag} v4.0→v4.2 一覧の「取り消す」で戻る・右は「一覧の『直す』を押します」の案内", pg.locator("#ezDiff td.chg").count() == 0 and "一覧" in pg.inner_text("#ezSideBody"))
    check(f"{tag} v4.0 直しの帯は右の区画の中（全部を適用・元に戻す）", pg.evaluate("() => !!document.getElementById('ezDock').closest('#ezSide')") and pg.is_visible("#ezApplyAll"))

    drawer(pg, False)
    pg.click("#ezDemoBtn")
    pg.wait_for_selector("#ezDemo[open]", timeout=15000)
    pg.wait_for_timeout(300)
    sz = pg.evaluate("() => { const b = document.getElementById('ezDemo').getBoundingClientRect(); return [b.width / innerWidth, b.height / innerHeight]; }")
    check(f"{tag} v4.0 デモ用の窓: 大きなポップアップ（画面の 85% 以上）・ふだんは閉じている", sz[0] >= 0.85 and sz[1] >= 0.85, str([round(x, 2) for x in sz]))
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(200)
    check(f"{tag} v4.0 Esc で閉じる", pg.evaluate("() => !document.getElementById('ezDemo').open"))
    pg.click("#ezDemoBtn")
    pg.wait_for_selector("#ezDemo[open]", timeout=15000)
    p = pg.evaluate("""() => { const v = n => [...document.querySelectorAll(`#ezPane-run input[name="${n}"]:checked`)].map(x => x.value);
      return {d: v("d"), c: v("c"), m: v("m"), local: EZ_CONDS.filter(c => c.model === "local").map(c => c.id)}; }""")
    n_exp = len(p["d"]) * sum(len(p["m"]) if c in p["local"] else 1 for c in p["c"])
    check(f"{tag} v4.0 まとめて走らせる: 既定でデータ・確かめ方・モデルを複数選び、通りの数を出す", len(p["d"]) >= 2 and len(p["c"]) >= 2 and len(p["m"]) >= 2 and f"{n_exp} 通り" in pg.inner_text("#ezDmGo"),
          f"{p} → {n_exp}")
    pg.click("#ezDmGo")
    pg.wait_for_selector("#ezDmTable", timeout=480000)
    pg.wait_for_timeout(300)
    nr = pg.locator("#ezDmTable tbody tr").count()
    check(f"{tag} v4.0 走らせた後は「結果の違い」に替わり、表の行＝通りの数・どれも結果あり", nr == n_exp and pg.get_attribute("#ezTab-diff", "aria-selected") == "true" and pg.evaluate("() => EZ40.runs.every(r => r.ok)"), f"{nr}")
    check(f"{tag} v4.0 データごとに「どのマスを指したか」の表", pg.locator("#ezPane-diff .ez-dm-mx").count() == len(p["d"]) and pg.locator("#ezPane-diff .ez-dm-t.mx td.y").count() > 0)
    acc = lambda: pg.evaluate("() => [...document.querySelectorAll('#ezDmTable tbody td.acc')].map(t => { const m = t.textContent.match(/(\\d+)\\s*／\\s*(\\d+)/); return m ? m[1] / m[2] : -1; })")
    a1 = acc()
    check(f"{tag} v4.0 並び替え（既定は見つけた割合の高い順）", a1 == sorted(a1, reverse=True), str(a1[:6]))
    pg.click("#ezDmTable [data-sortr='acc']")
    pg.wait_for_timeout(150)
    a2 = acc()
    check(f"{tag} v4.0 見出しをもう一度押すと低い順（aria-sort）", a2 == sorted(a2) and pg.get_attribute("#ezDmTable th:has([data-sortr='acc'])", "aria-sort") == "ascending", str(a2[:6]))
    pg.click("#ezDmTable [data-sortr='model']")
    pg.wait_for_timeout(150)
    ms = pg.evaluate("() => [...document.querySelectorAll('#ezDmTable tbody tr')].map(t => t.children[3].textContent)")
    check(f"{tag} v4.0 モデルで並び替え", ms == sorted(ms), str(ms[:4]))
    pg.click("#ezDmTable [data-sortr='sec']")
    pg.wait_for_timeout(150)
    check(f"{tag} v4.0 時間で並び替え", pg.get_attribute("#ezDmTable th:has([data-sortr='sec'])", "aria-sort") == "ascending")

    pg.click("#ezTab-rank")
    pg.wait_for_timeout(300)
    R40 = json.loads((APP / "ranks-v40.json").read_text(encoding="utf-8")) if Path(sys.argv[1]).is_dir() else None
    opts = pg.evaluate("() => [...document.querySelectorAll('#ezRkData option')].map(o => o.value)")
    if R40:
        want = list(dict.fromkeys(f"{c['data']}|{c['n']}" for c in R40["conds"]))
        import re
        other = re.compile(OTHER_SETS)
        check(f"{tag} v4.0 精度の順位: 選べるデータの組＝順位の data の組（DEV-quick 30 は在り・DATA_SETS に無い組は無い）",
              opts == want and not any(other.search(c["id"] + " " + c["dist"]) or not c["data"].startswith(DATA_SETS) for c in R40["conds"]) and any(o.startswith("DEV-quick 30|") for o in opts)
              and all(o.startswith(DATA_SETS) and not other.search(o) for o in opts), f"{len(opts)} 組")
        for end, guard in (("L", "あり"), ("U", "あり"), ("L", "なし")):
            pg.select_option("#ezRkEnd", end)
            pg.select_option("#ezRkGuard", guard)
            pg.wait_for_timeout(150)
            got = pg.evaluate("() => [...document.querySelectorAll('#ezRkList li')].map(l => +l.dataset.val)")
            dk = pg.input_value("#ezRkData")
            c = next(x for x in R40["conds"] if f"{x['data']}|{x['n']}" == dk and x["end"] == end and x["guard"] == guard)
            check(f"{tag} v4.0 順位の値＝data の値（{dk}・{end}・守り{guard}・高い順）", got == sorted((x["val"] for x in c["items"]), reverse=True), f"{len(got)} 項")
        check(f"{tag} v4.0→v4.1 取り決めなし（厳しい）は「参考」の札", pg.locator("#ezRkWhat .ez-rk-tag").count() == 1 and "参考" in pg.inner_text("#ezRkWhat .ez-rk-tag"))
        src = Path("not-bundled/ranks.json")
        if src.is_file():
            S = json.loads(src.read_text(encoding="utf-8"))
            same = all(any(s["id"] == c["id"] and s["items"] == c["items"] for s in S["conds"]) for c in R40["conds"])
            kept = {c["id"] for c in R40["conds"]}
            check(f"{tag} v4.0 順位の data は元（頁 v76 の data）の値と項ごとに同じ・組は DATA_SETS の物だけ",
                  same and all(bool(other.search(s["id"] + " " + s["dist"])) == (s["id"] not in kept) for s in S["conds"]),
                  f"写した {len(R40['conds'])}・元 {len(S['conds'])}")
    pg.click("#ezPane-rank [data-sortk='model']")
    pg.wait_for_timeout(150)
    mo = pg.evaluate("() => { const o = Object.fromEntries(EZ_RANKS.models.map(m => [m[0], m[2]])); return [...document.querySelectorAll('#ezRkList li')].map(l => o[[...l.classList].find(c => c.startsWith('m-')).slice(2)]); }")
    check(f"{tag} v4.0 順位をモデルで並び替え", mo == sorted(mo) and pg.get_attribute("#ezPane-rank [data-sortk='model']", "aria-pressed") == "true", str(mo[:6]))
    pg.focus("#ezTab-rank")
    pg.keyboard.press("ArrowRight")
    pg.wait_for_timeout(150)
    check(f"{tag} v4.0 タブは矢印のキーで移れる", pg.get_attribute("#ezTab-run", "aria-selected") == "true" and pg.is_visible("#ezPane-run") and not pg.is_visible("#ezPane-rank"))
    pg.click("#ezDemoClose")
    pg.wait_for_timeout(200)
    check(f"{tag} v4.0「閉じる」で閉じ、ふだんの画面はそのまま（結果の差分が残る）", pg.evaluate("() => !document.getElementById('ezDemo').open") and pg.is_visible("#ezGd .ez-gtbl"))
    check(f"{tag} v4.0 頁は横に流れない（1600 幅）", pg.evaluate("() => document.documentElement.scrollWidth <= innerWidth"))
    check(f"{tag} JS の誤り 0", not errs, "; ".join(errs[:3]))

def flow_v41(pg, tag):
    ""
    import re
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    pg.on("console", lambda m: errs.append("console: " + m.text[:200]) if m.type == "error" else None)
    pg.set_viewport_size({"width": 1600, "height": 1000})
    pg.goto(f"{BASE}/")
    pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
    pg.wait_for_timeout(800)
    url0 = pg.url
    COLS6 = """() => { const cs = [1,2,3,4,5,6].map(k => document.getElementById('ez41Col' + k).getBoundingClientRect()), dr = document.getElementById('ez41Dr'), d = dr.getBoundingClientRect();
      return {tb: cs.every((c, i) => !i || c.top >= cs[i - 1].bottom - 1), pos: getComputedStyle(dr).position, w: Math.round(d.width), W: innerWidth,
        names: [1,2,3,4,5,6].map(k => document.querySelector('#ez41Ch' + k + ' b').textContent), back: document.getElementById('ez41Back').getClientRects().length === 0,
        under: Math.round(d.top - document.getElementById('ez41Bar').getBoundingClientRect().bottom)}; }"""
    c6 = pg.evaluate(COLS6)
    check(f"{tag} v4.1→v4.5 はじめは設定の区画が開いている（aria-expanded・6 段が上から順に並ぶ・段の帯のすぐ下で流れの中＝fixed でない・暗幕なし・画面の幅の 95% 以上）",
          pg.get_attribute("#ez41Tg", "aria-expanded") == "true" and pg.is_visible("#ez41Dr") and c6["tb"] and c6["pos"] != "fixed" and c6["back"] and c6["w"] >= 0.95 * c6["W"] and -1 <= c6["under"] <= 2, str(c6))
    check(f"{tag} v4.1 列の名＝6 つの手順の名・① の列の中で表を選ぶ・① がいまここ", c6["names"] == ["ファイルを選ぶ", "設定を見る", "点検する", "結果と直しの案", "表を直す", "保存する"]
          and pg.evaluate("() => !!document.getElementById('ez1').closest('#ez41Col1')") and "now" in pg.get_attribute("#ez41Col1", "class") and pg.inner_text("#ez41Cst1") == "● いまここ")
    check(f"{tag} v4.1→v4.5 区画を開いている間、本体の「まだ点検していません」（開く釦つき）は出さない（同じ案内を 2 か所に出さない）", not pg.is_visible("#ez41Empty") and pg.locator("#ez41EmpGo").count() == 1)
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(250)
    check(f"{tag} v4.1→v4.3 Esc で閉じる・閉じた帯の釦は「設定と手順を開く」・① の枠の値は「まだ選んでいません」", not pg.is_visible("#ez41Dr") and pg.get_attribute("#ez41Tg", "aria-expanded") == "false"
          and pg.inner_text("#ez41TgT") == "設定と手順を開く" and "まだ選んでいません" in pg.inner_text("#ez43V1") and pg.evaluate("() => document.activeElement.id") == "ez41Tg")
    check(f"{tag} v4.1→v4.5 閉じると本体は「まだ点検していません」の案内（手順の順と開く釦）", pg.is_visible("#ez41Empty") and "まだ点検していません" in pg.inner_text("#ez41Empty") and pg.is_visible("#ez41EmpGo"))
    pg.click("#ez41Tg")
    pg.wait_for_timeout(250)
    pg.mouse.click(5, 990)
    pg.wait_for_timeout(250)
    check(f"{tag} v4.1→v4.5 区画の外（本体）を押しても閉じない（重なる窓ではない）・閉じるのは帯の釦", pg.is_visible("#ez41Dr"))
    pg.click("#ez41Tg")
    pg.wait_for_timeout(250)
    check(f"{tag} v4.5 帯の釦をもう一度押すと閉じる", not pg.is_visible("#ez41Dr") and pg.get_attribute("#ez41Tg", "aria-expanded") == "false")
    pg.click("#ezSteps [data-go='1']")
    pg.wait_for_timeout(300)
    check(f"{tag} v4.1 手順の印の ① を押すとポップアップが開き、焦点は ① の列の見出し", pg.is_visible("#ez41Dr") and pg.evaluate("() => document.activeElement.id") == "ez41Ch1")
    pg.click("#ezSamples [data-sid='evac2']")
    pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
    pg.wait_for_timeout(500)
    check(f"{tag} v4.1 表を選んでもポップアップは開いたまま・① 済み・② いまここ・② の列に設定・v4.3 下の実行の帯に「点検を始める」・焦点は「点検を始める」",
          pg.is_visible("#ez41Dr") and "done" in pg.get_attribute("#ez41Col1", "class") and "now" in pg.get_attribute("#ez41Col2", "class") and pg.is_visible("#ez41Col2 #ezPlanCard")
          and pg.is_visible("#ez43Foot #ezGo") and pg.evaluate("() => document.activeElement.id") == "ezGo")
    check(f"{tag} v4.1 ポップアップの中に研究の札（R→L など）が見えない", not any(pg.is_visible(f"#ez41Dr .ez-ctag >> nth={i}") for i in range(pg.locator("#ez41Dr .ez-ctag").count())))
    inside = lambda k, ids: pg.evaluate("([k, ids]) => ids.every(id => !!document.getElementById(id).closest('#ez41Col' + k))", [k, ids])
    sdl = pg.inner_text("#ez41SaveDl")
    notes = ["今の版" not in pg.inner_text("#ez41Set4"),
             pg.locator("#ez41Set5 input[name='ez411apply']").count() == 3, pg.locator("#ez41Set6 input[name='ez411fmt']").count() == 2
             and pg.locator("#ez41Set6 input[name='ez411name']").count() == 2 and pg.locator("#ez41Set6 #ez411Keep").count() == 1]
    check(f"{tag} v4.1④ の列に結果の見せ方（直す列だけ・1 か所ずつの札・比べた時に見る確かめ方）・⑤ の列に直した後の見せ方（直した列だけ・替わった行だけ・替わった列だけ）",
          inside(4, ["ezGdCols", "ezOneByOne", "ezArmPick"]) and inside(5, ["ezGd5Cols", "ezOnlyChanged", "ezOnlyCols"]) and pg.is_visible("#ezGdCols") and pg.is_visible("#ezOnlyCols")
          and pg.is_visible("#ez41ArmNone"))
    check(f"{tag} v4.1⑥ の列に保存の形と名前（CSV・直した表_<表の名>.csv・適用の記録・置き場）", "CSV" in sdl and "直した表_" in sdl and "適用の記録_" in sdl and "ダウンロード" in sdl, sdl.replace("\n", " ")[:120])
    check(f"{tag} v4.1.1④ に並べ方は今の版に無いと 1 行・⑤ に当てる範囲 3 つ・⑥ に形 2 つ・名の付け方 2 つ・元の控え・結果の前は「本体で …」の釦は無い", all(notes) and pg.locator("#ez41Dr [data-go41]").count() == 0, str(notes))
    drawer(pg, True); pg.check("#ezGdCols"); drawer(pg, False)
    pg.wait_for_timeout(150)
    s3 = " ".join(pg.inner_text(f"#ezSteps li[data-ez='{k}'] button") for k in (4, 5, 6))
    check(f"{tag} v4.1v4.3 閉じた帯の ④ ⑤ ⑥ の枠に設定（列で替えるとすぐ替わる）", all(x in s3 for x in ("見つかった所と直しの案", "直す列だけ", "自分で選んで直す", "直す範囲", "CSV で保存", "直した表_")), s3[:120])
    drawer(pg, True); pg.uncheck("#ezGdCols"); drawer(pg, False)
    pg.wait_for_timeout(150)
    drawer(pg, False)
    s1, s2 = pg.inner_text("#ezSteps li[data-ez='1'] button"), pg.inner_text("#ezSteps li[data-ez='2'] button") + " " + pg.inner_text("#ezSteps li[data-ez='3'] button")
    check(f"{tag} v4.1→v4.3 閉じた帯の段の枠: ①＝表の名・行の数／②＝確かめ方・使うモデル・表の送り先／③＝かかる時間（目安）",
          "避難場所の表 その 2" in s1 and "12 行" in s1 and pg.inner_text("#ez43V2").strip() != "" and "モデル" in (pg.get_attribute("#ezSteps li[data-ez='2'] button", "title") or "") and "このパソコンの外に出ません" in s2 and "かかる時間の目安" in s2, (s1 + " / " + s2)[:160])
    bh = pg.evaluate("() => [document.getElementById('ez41Bar').getBoundingClientRect().height, document.documentElement.scrollWidth <= innerWidth]")
    check(f"{tag} v4.1→v4.3 閉じた帯は 1 本（段の枠と「次に」の 1 行で高さ 100px 以下）・頁は横に流れない", bh[0] <= 100 and bh[1], str(bh))
    check(f"{tag} v4.1 本体の案内は「表を選びました。次は点検です」", "次は点検です" in pg.inner_text("#ez41Empty"))
    drawer(pg, True)
    pg.click("#ezGo")
    pg.wait_for_timeout(1500)
    run_ok = pg.is_visible("#ez41Run")
    rk = pg.inner_text("#ez41RunK") if run_ok else ""

    check(f"{tag} v4.1→v4.6 実行するとポップアップが閉じ、本体の中の区画に進み（いまの段・確かめ方 N つのうち M つ〈0 の間はまだ済んでいません〉・始めてから・目安）",
          not pg.is_visible("#ez41Dr") and run_ok and pg.evaluate("() => !!document.getElementById('ez41Run').closest('#ezColC')") and ("つのうち" in rk or "つ（まだ済んでいません）" in rk) and "経った時間" in rk and "目安" in rk and "始めてから" not in rk
          and "いま" in pg.inner_text("#ezNow") and pg.is_visible("#ezStop"), rk.replace("\n", " ")[:120])
    check(f"{tag} v4.1→v4.3 進みの間: ③ の枠の値に「点検しています」・③ の列は「● 実行中」・焦点は「やめる」", "点検しています" in pg.inner_text("#ez43V3")
          and pg.text_content("#ez41Cst3") == "● 実行中" and pg.evaluate("() => document.activeElement.id") == "ezStop")
    wait_results(pg)
    check(f"{tag} v4.1 終わると進みは消え、結果は同じ頁の本体に（頁の住所は同じ・ポップアップは閉じたまま・焦点は ④ の見出し）",
          not pg.is_visible("#ez41Run") and pg.is_visible("#ez4") and pg.evaluate("() => !!document.getElementById('ez4').closest('#ezColC')") and pg.url == url0
          and not pg.is_visible("#ez41Dr") and not pg.is_visible("#ez41Empty") and pg.evaluate("() => document.activeElement.id") == "ez4h")
    ORDER = """() => ['ez41S1', 'ezHead', 'ez41S2', 'ez41List', 'ez41S3', 'ezGdWrap'].map(id => Math.round(document.getElementById(id).getBoundingClientRect().top + scrollY))"""
    od = pg.evaluate(ORDER)
    check(f"{tag} v4.1 本体の順: 1 結果のまとめ → 2 見つかった所の一覧 → 3 直しの案（表の中）・わけは右の区画", od == sorted(od) and len(set(od)) == 6
          and pg.evaluate("() => document.getElementById('ezSideCard').getBoundingClientRect().left > document.getElementById('ezGdWrap').getBoundingClientRect().right")
          and pg.inner_text("#ezSideH") == "選んだ所のわけ", str(od))
    cs = pg.evaluate("() => EZ.cur.map(c => [c.row, canFix(c)])")
    nf, nc = sum(1 for _, f in cs if f), sum(1 for _, f in cs if not f)
    tn = pg.evaluate("() => [...document.querySelectorAll('#ezHead .ez41-tile')].map(t => [parseInt(t.querySelector('.ez41-tn').textContent), t.querySelector('.ez41-tm').textContent.length])")
    big = pg.inner_text("#ezHead .ez-big")
    check(f"{tag} v4.1 まとめ: 大きな 1 文（N 行の表のうち M 行に、直すところが K か所）・数の札 3 枚（直す案がある所・人が確かめる所・直した所）と意味の 1 行",
          [x[0] for x in tn] == [nf, nc, 0] and all(x[1] >= 15 for x in tn) and f"の表のうち {len(set(r for r, _ in cs))} 行）" in big and pg.inner_text("#ezHead .ez42-bn") == str(len(cs)), f"{tn}・{big[:60]}")
    meta = pg.inner_text("#ezHead .ez41-meta")
    check(f"{tag} v4.1 まとめ: 確かめた表・確かめ方・かかった時間・表の送り先を 1 行で", all(x in meta for x in ("確かめた表", "確かめ方", "かかった時間", "このパソコンの外に出ていません")), meta[:120])
    check(f"{tag} v4.1 まとめ: 言葉の説明（決まり・直しの案・人が確かめる・直しを当てる・件目と Excel の行）", pg.locator("#ezHead .ez41-gl dt").count() == 5
          and pg.evaluate("() => !document.querySelector('#ezHead .ez41-gl').open"))
    nli = pg.locator("#ez41List tbody tr").count()
    hd = pg.evaluate("() => [...document.querySelectorAll('#ez41List thead th')].map(t => t.textContent)")
    check(f"{tag} v4.1 一覧: 行＝見つかった所の数・見出し（場所・列・今の値・直しの案・わけ・状態）・「直す」＝直す案の数", nli == len(cs) and hd == ["#", "場所", "列", "今の値", "直しの案", "わけ", "状態", "操作"]
          and pg.locator("#ez41List .ez41-tog").count() == nf and pg.locator("#ez41List td.why").count() == nli
          and all(len(t) >= 8 for t in pg.locator("#ez41List td.why").all_inner_texts()), f"{nli}・{hd}")
    if nli >= 2:
        r2 = int(pg.get_attribute("#ez41List tbody tr >> nth=1", "data-row"))
        pg.click("#ez41List tbody tr >> nth=1 >> td.w")
        pg.wait_for_timeout(250)
        check(f"{tag} v4.1 一覧の行を押すと、右にその行のわけ（今の値・直しの案・なぜ・どうするか）・一覧と表の印も移る", f"{r2} 件目" in pg.inner_text("#ezSideBody")
              and pg.locator(f"#ez41List tr.sel[data-row='{r2}']").count() >= 1 and pg.locator(f"#ezGd tr.del.sel[data-row='{r2}']").count() == 1
              and pg.locator("#ezSideBody .ez41-why").count() == pg.locator("#ezSideBody .ez-side-l > li").count() and "なぜ" in pg.inner_text("#ezSideBody") and "どうするか" in pg.inner_text("#ezSideBody"))
    if nf:
        i0 = pg.get_attribute("#ez41List .ez41-tog >> nth=0", "data-i")
        pg.click("#ez41List .ez41-tog >> nth=0")
        pg.wait_for_timeout(300)
        check(f"{tag} v4.1 一覧の「直す」: マスが 1 つ替わり、その行は「✓ 直した」と「元に戻す」・焦点は同じ釦", pg.locator("#ezDiff td.chg").count() == 1
              and pg.locator(f"#ez41List tr.on[data-i='{i0}']").count() == 1 and pg.inner_text(f"#ez41List .ez41-tog[data-i='{i0}']") == "取り消す"
              and pg.evaluate("() => document.activeElement.classList.contains('ez41-tog')"))
        pg.click(f"#ez41List .ez41-tog[data-i='{i0}']")
        pg.wait_for_timeout(300)
        check(f"{tag} v4.1 一覧の「元に戻す」で戻る", pg.locator("#ezDiff td.chg").count() == 0 and pg.inner_text(f"#ez41List .ez41-tog[data-i='{i0}']") == "直す")
    drawer(pg, True)
    st4 = pg.inner_text("#ez41St4")
    check(f"{tag} v4.1 結果の後、④ の列に結果のまとめ（直すところ N か所）と「本体で結果を見る」", "直すところ" not in st4 and pg.locator("#ez41St4 [data-go41='4']").count() == 1
          and "done" in pg.get_attribute("#ez41Col3", "class") and "now" in pg.get_attribute("#ez41Col4", "class"))
    pg.click("#ez41St4 [data-go41='4']")
    pg.wait_for_timeout(500)
    check(f"{tag} v4.1「本体で結果を見る」でポップアップが閉じ、焦点は本体の ④ の見出し", not pg.is_visible("#ez41Dr") and pg.evaluate("() => document.activeElement.id") == "ez4h")
    if nf:
        pg.click("#ezApplyAll")
        pg.wait_for_timeout(300)
        check(f"{tag} v4.1 右の「直しを全部当てる」（字は「当てる」）で全部", pg.locator("#ezDiff td.chg").count() == nf and "全部直しました" in pg.inner_text("#ezApplyAll"))
        drawer(pg, True)
        check(f"{tag} v4.1 ⑤ の列に「いま直している所 N か所」・⑥ の列に「まだ保存していません」", "全部直す" in pg.inner_text("#ez41St5") and "まだ保存していません" in pg.inner_text("#ez41St6"))
        pg.click("#ez41St6 [data-go41='6']")
        pg.wait_for_timeout(500)
        check(f"{tag} v4.1「本体で保存する」でポップアップが閉じ、焦点は右の区画の ⑥ の見出し（保存の釦は本体の右）", not pg.is_visible("#ez41Dr") and pg.evaluate("() => document.activeElement.id") == "ezSave"
              and pg.evaluate("() => !!document.getElementById('ezSave').closest('#ezSide')") and pg.is_visible("#ezSave"))
        pg.click("#ezUndo")
        pg.wait_for_timeout(300)

    BAD = re.compile(r"有意|差がある|上回った|筆者")
    drawer(pg, True)
    vis = pg.evaluate("() => document.getElementById('v-easy').innerText")
    drawer(pg, False)
    check(f"{tag} v4.1 職員の画面（本体とポップアップ）に「有意・差がある・上回った・筆者」が無い・7 桁以上の数字が無い", not BAD.search(vis) and not re.search(r"\d{7,}", vis),
          str(BAD.findall(vis)[:3]))
    pg.click("#ezDemoBtn")
    pg.wait_for_selector("#ezDemo[open]", timeout=15000)
    pg.click("#ezTab-rank")
    pg.wait_for_timeout(400)
    rt = pg.inner_text("#ezPane-rank")
    check(f"{tag} v4.1 順位の窓の言い回し: 見つける力の点数（0〜1）・ぶれの幅・数え方の取り決め（研究の語「F1」「95% 区間」「探索」「分布」を出さない）",
          "見つける力の点数" in rt and "0〜1" in rt and "ぶれの幅" in rt and "数え方の取り決め" in rt and not re.search(r"F1|95% 区間|探索|分布", rt), rt[:80].replace("\n", " "))
    dt = pg.evaluate("() => document.getElementById('ezDemo').innerText")
    check(f"{tag} v4.1 デモ用の窓にも使わない語が無い・7 桁以上の数字が無い", not BAD.search(dt) and not re.search(r"\d{7,}", dt))
    page_txt = urllib.request.urlopen(BASE + "/", timeout=20).read().decode("utf-8")
    other = re.compile(OTHER_SETS)
    check(f"{tag} v4.1 頁（埋めた順位の data を含む）にDATA_SETS に無い組の名・dropped が無い（画面が使う鍵だけを埋めた）", not other.search(page_txt) and '"dropped"' not in page_txt
          and pg.evaluate("() => Object.keys(EZ_RANKS).join(',')") == "source,models,conds", str(other.findall(page_txt)[:3]))
    pg.click("#ezDemoClose")
    pg.wait_for_timeout(200)
    for w, h in ((1280, 800), (1920, 1080)):
        pg.set_viewport_size({"width": w, "height": h})
        pg.wait_for_timeout(300)
        drawer(pg, True)
        o = pg.evaluate("""() => { const d = document.getElementById('ez41Dr').getBoundingClientRect(), g = document.querySelector('#v-easy .ez-grid').getBoundingClientRect();
          return [document.documentElement.scrollWidth <= innerWidth, g.top >= d.bottom - 1]; }""")
        drawer(pg, False)
        o2 = pg.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
        check(f"{tag} v4.1→v4.5 {w} 幅: 区画は流れの中（本体は区画の下へずれる）・開いても閉じても頁は横に流れない", o == [True, True] and o2, f"{o}・{o2}")
    check(f"{tag} JS の誤り 0", not errs, "; ".join(errs[:3]))

def flow_v411(pg, tag):
    ""
    import re
    import zipfile
    import xml.etree.ElementTree as ET
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    pg.on("console", lambda m: errs.append("console: " + m.text[:200]) if m.type == "error" else None)
    pg.set_viewport_size({"width": 1600, "height": 1000})
    pg.goto(f"{BASE}/")
    pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
    pg.wait_for_timeout(800)
    pg.click("#ezSamples [data-sid='evac2']")
    pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
    pg.wait_for_timeout(400)

    pg.check("#ez411Apply input[value='none']")
    pg.check("#ez411Fmt input[value='xlsx']")
    pg.check("#ez411Name input[value='suf']")
    pg.check("#ez411Keep")
    pg.wait_for_timeout(200)
    dl6 = pg.inner_text("#ez41SaveDl")
    check(f"{tag} v4.1.1 ⑥ の列: 選んだ形と名の付け方で名前が出る（_直し済み.xlsx・控えは _元.xlsx）", "_直し済み.xlsx" in dl6 and "_元.xlsx" in dl6, dl6.replace("\n", " ")[:120])
    drawer(pg, False)
    s3 = " ".join(pg.inner_text(f"#ezSteps li[data-ez='{k}'] button") for k in (4, 5, 6))
    check(f"{tag} v4.1.1 v4.3 閉じた帯の ④ ⑤ ⑥ の枠に設定（出す物・直さない・Excel・名前・元の控え）", all(x in s3 for x in ("見つかった所と直しの案", "直さない", "Excel", "_直し済み.xlsx", "元の控えも")), s3[:160])
    drawer(pg, True)
    pg.click("#ezGo")
    ks, seen_old = [], False
    for _ in range(400):
        if pg.is_visible("#ez4"):
            break
        t = pg.inner_text("#ezNow") if pg.is_visible("#ezNow") else ""
        m = re.search(r"段 (\d)／(\d)", t)
        if m:
            ks.append((int(m.group(1)), int(m.group(2))))
        if re.search(r"（\d／\d）", t):
            seen_old = True
        pg.wait_for_timeout(250)
    wait_results(pg)
    check(f"{tag} v4.1.1 進みの段は本当の段（決まり → モデル → まとめの 3 段・数は戻らない・v3.9 の「（2／2）」の形は出ない）",
          ks and all(n == 3 for _, n in ks) and [k for k, _ in ks] == sorted(k for k, _ in ks) and not seen_old, str(sorted(set(ks))))
    cs = pg.evaluate("() => EZ.cur.map(c => [canFix(c), ez411Sure(c)])")
    nf, nsure = sum(1 for f, _ in cs if f), sum(1 for _, s in cs if s)
    togs = pg.evaluate("() => [...document.querySelectorAll('#ez41List .ez41-tog')].map(b => b.disabled)")
    check(f"{tag} v4.1.1 ⑤「当てない」: 直した数 0・「直しを全部当てる」と一覧の「直す」と右の「この行を直す」は押せない・まとめに 1 行", pg.locator("#ezDiff td.chg").count() == 0
          and pg.is_disabled("#ezApplyAll") and "直さない" in pg.inner_text("#ezApplyAll") and togs and all(togs) and (pg.locator("#ezSideBody .ez-grow").count() == 0 or pg.is_disabled("#ezSideBody .ez-grow"))
          and "直さない（見るだけ）" in pg.inner_text("#ezHead") and "当てない" not in pg.inner_text("#ezHead") and pg.evaluate("() => parseInt(document.querySelectorAll('#ezHead .ez41-tile .ez41-tn')[2].textContent)") == 0, str(togs))
    pg.keyboard.press("Control+y")
    check(f"{tag} v4.1.1 ⑤「当てない」の間は保存の釦も押せない（直しが 0）", pg.is_disabled("#ezSave"))
    drawer(pg, True)
    pg.check("#ez411Apply input[value='pick']")
    pg.wait_for_timeout(250)
    drawer(pg, False)
    check(f"{tag} v4.1.1 ⑤ を「自分で選ぶ」に戻すと、直す釦が押せる", not pg.is_disabled("#ezApplyAll") and not any(pg.evaluate("() => [...document.querySelectorAll('#ez41List .ez41-tog')].map(b => b.disabled)")))
    pg.click("#ezApplyAll")
    pg.wait_for_timeout(300)
    n_all = pg.locator("#ezDiff td.chg").count()
    drawer(pg, True)
    pg.check("#ez411Apply input[value='none']")
    pg.wait_for_timeout(300)
    drawer(pg, False)
    check(f"{tag} v4.1.1 当てた後に「当てない」へ替えると、直しを全部外す（記録に残り、元に戻すで戻せる）", n_all == nf and pg.locator("#ezDiff td.chg").count() == 0
          and "直さない" in (pg.text_content("#ezLog") or "") and not pg.is_disabled("#ezUndo"), f"{n_all}/{nf}")
    drawer(pg, True)
    pg.check("#ez411Apply input[value='auto']")
    pg.wait_for_timeout(300)
    drawer(pg, False)
    check(f"{tag} v4.1.1 ⑤「確かな所だけ自動で当てる」: 決まりだけで決まった直し（確かな所）だけを当てる・まとめに数を 1 行", pg.locator("#ezDiff td.chg").count() == nsure
          and f"確かな所 {nsure} か所のうち {nsure} か所" in pg.inner_text("#ezHead"), f"{pg.locator('#ezDiff td.chg').count()}/{nsure}（直せる {nf}）")
    if nsure:
        dls = []
        pg.on("download", lambda d: dls.append(d))
        pg.click("#ezSave")
        for _ in range(40):
            if len(dls) >= 2:
                break
            pg.wait_for_timeout(250)
        names = [d.suggested_filename for d in dls]
        base = pg.evaluate("() => ezBase()")
        ok_x = False
        info = str(names)
        if len(dls) == 2:
            def grid(path):
                z = zipfile.ZipFile(path)
                ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
                return [["".join(t.text or "" for t in c.iter("{%s}t" % ns["m"])) for c in r.findall("m:c", ns)] for r in root.find("m:sheetData", ns).findall("m:row", ns)], z.namelist()
            g1, n1 = grid(dls[0].path())
            g0, _ = grid(dls[1].path())
            orig = list(csv.reader(io.StringIO(SAMPLE2)))
            fixes = pg.evaluate("() => [...EZ.applied.values()].map(e => [e.row, e.column, e.after])")
            want = [r[:] for r in orig]
            for r, c, v in fixes:
                want[r][orig[0].index(c)] = v
            ok_x = g0 == orig and g1 == want and "[Content_Types].xml" in n1 and "xl/workbook.xml" in n1
            info = f"{names}・行 {len(g1)}・直し {len(fixes)}"
        check(f"{tag} v4.1.1 ⑥ Excel（.xlsx）・名は「（元の名）_直し済み」・元の控え「（元の名）_元」: 2 つの file が出て、中身は直した表と元の表（先頭の 0 も字のまま）",
              names == [f"{base}_直し済み.xlsx", f"{base}_元.xlsx"] and ok_x and "_直し済み.xlsx" in pg.inner_text("#ezMsg3") and "保存する（Excel（.xlsx））" in pg.inner_text("#ezSave"), info)

    drawer(pg, True)
    pg.check("#ez411Show input[value='found']")
    pg.wait_for_timeout(300)
    drawer(pg, False)
    check(f"{tag} v4.1.1 ④「見つかった所だけ」: 一覧の「直しの案」の列・直す釦・3 直しの案の表・右の直しの案と釦は出ない・まとめに 1 行", not pg.is_visible("#ez41List th:nth-child(5)")
          and pg.locator("#ez41List th").count() == 8 and not pg.is_visible("#ez41List th:nth-child(8)") and not pg.is_visible("#ezGdWrap") and not pg.is_visible("#ez41S3") and pg.is_visible("#ez41List")
          and not pg.is_visible("#ezApplyAll") and not any(pg.is_visible(f"#ez41List .ez41-tog >> nth={i}") for i in range(pg.locator("#ez41List .ez41-tog").count()))
          and "見つかった所だけ" in pg.inner_text("#ezHead") and "見つかった所だけ" in pg.inner_text("#ez43S4"))
    drawer(pg, True)
    pg.check("#ez411Show input[value='fix']")
    pg.wait_for_timeout(200)

    compare3(pg)
    pg.click("#ezCondsOk")
    pg.wait_for_timeout(300)
    pg.click("#ezGo")
    pg.wait_for_selector("#ez41Run:not([hidden])", timeout=20000)
    wait_results(pg)
    pg.wait_for_timeout(500)
    v1 = pg.is_visible("#ezCmp")
    drawer(pg, True)
    pg.uncheck("#ez411Split")
    pg.wait_for_timeout(200)
    check(f"{tag} v4.1.1 ④「確かめ方ごとに分けて見せる」: 比べた時、入れると確かめ方ごとの札・外すと出さない（要約にも）", v1 and not pg.is_visible("#ezCmp") and "確かめ方を分けない" in pg.inner_text("#ez43S4")
          and pg.locator("#ezArmPick [data-ezone]").count() >= 2)
    pg.check("#ez411Split")
    drawer(pg, False)
    check(f"{tag} JS の誤り 0", not errs, "; ".join(errs[:3]))

def flow_v42(pg, tag):
    ""
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    pg.on("console", lambda m: errs.append("console: " + m.text[:200]) if m.type == "error" else None)
    VISBTN = """(re) => [...document.querySelectorAll('#v-easy button')].filter(b => b.getClientRects().length && getComputedStyle(b).visibility !== 'hidden' && new RegExp(re).test(b.textContent)).map(b => b.textContent.trim())"""
    PRI = """() => [...document.querySelectorAll('#v-easy .ez-btn.pri')].filter(b => b.getClientRects().length && !b.closest('[hidden]') && !b.closest('#ez41Dr')).map(b => b.id || b.textContent.trim())"""
    INVIEW = """(id) => { const e = document.getElementById(id); if (!e || !e.getClientRects().length) return false; const b = e.getBoundingClientRect(); return b.top >= 0 && b.bottom <= innerHeight + 1 && b.left >= 0 && b.right <= innerWidth + 1; }"""
    pg.set_viewport_size({"width": 1280, "height": 800})
    pg.goto(f"{BASE}/")
    pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
    pg.wait_for_timeout(800)
    drawer(pg, True)

    cut = pg.evaluate("() => [...document.querySelectorAll('#ez41Cb1 .ez-scard')].map(c => c.scrollWidth - c.clientWidth)")
    check(f"{tag} v4.2 H6 ① の見本の札の字が列の幅で切れない（1280×800）", cut and max(cut) <= 1, str(cut))
    rcut = pg.evaluate("() => [...document.querySelectorAll('#ez41Cols .ez41-rd, #ez41Cols .ez41-sw')].filter(l => l.getClientRects().length).map(l => { const c = l.closest('.ez41-col').getBoundingClientRect(), b = l.getBoundingClientRect(); return Math.round(b.right - c.right); })")
    check(f"{tag} v4.2 H6 の型④⑤⑥ の列の選択肢の札も列の幅に収まる（1280×800）", rcut and max(rcut) <= 0, f"{len(rcut)} 枚・はみ出しの最大 {max(rcut) if rcut else '-'}px")
    check(f"{tag} v4.2 L4 見本の札にチェックの枠が無い（押すと読み込む札）", pg.evaluate("() => [...document.querySelectorAll('#ez41Cb1 .ez-scard .ez-chk')].every(e => !e.getClientRects().length)"))
    hh = pg.evaluate("() => [1,2,3,4,5,6].map(k => document.querySelector('#ez41Ch' + k + ' b').getBoundingClientRect().height)")
    check(f"{tag} v4.2 M1 列の見出しは 1 行（1280 で割れない）", max(hh) < 30, str([round(x) for x in hh]))
    check(f"{tag} v4.2 L3「今の版にはありません」の行が無い", "今の版" not in pg.inner_text("#ez41Dr"))
    check(f"{tag} v4.2 M11→v4.5 閉じるは帯の開閉の釦の 1 つ（開いている間の字は「設定を閉じる ▲」）・区画の中に「閉じる」の釦は無い", pg.is_visible("#ez41Close") and pg.evaluate(CLOSERS43) == 1
          and pg.evaluate("() => !!document.getElementById('ez41Close').closest('#ez41Tg')") and "設定を閉じる" in pg.inner_text("#ez41Tg")
          and pg.locator("#ez41Dr button", has_text="閉じる").count() == 0, str(pg.evaluate(CLOSERS43)))
    hit = pg.evaluate("() => { const b = document.getElementById('ezDemoBtn').getBoundingClientRect(); const e = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); return !!(e && e.closest('#ezDemoBtn')); }")
    check(f"{tag} v4.2 M11 開いている間も、頭の帯の「デモ: 条件の比べ」に幕が被らない", hit)
    w0 = pg.evaluate("() => Math.round(document.getElementById('ezSteps').getBoundingClientRect().width)")
    pg.click("#ezSamples [data-sid='evac']")
    pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
    pg.wait_for_timeout(500)
    w1 = pg.evaluate("() => Math.round(document.getElementById('ezSteps').getBoundingClientRect().width)")
    check(f"{tag} v4.2 M13 ✓ が付いても手順の帯の幅が替わらない（揺れない）", abs(w1 - w0) <= 1, f"{w0}→{w1}")
    check(f"{tag} v4.2 H7 表を選ぶと帯の ③ が押せる（② は見るだけ）", not pg.is_disabled("#ezSteps li[data-ez='3'] button"))
    check(f"{tag} v4.2 L5 ② の「確かめ方を選ぶ」は要約の上・入口は 1 つ", pg.evaluate("() => !!(document.getElementById('ezPlanBtns').compareDocumentPosition(document.getElementById('ezPlanCard')) & Node.DOCUMENT_POSITION_FOLLOWING)")
          and not pg.is_visible("#ezCompare") and "確かめ方を選ぶ" in pg.inner_text("#ezChangeConds"))
    pg.click("#ezChangeConds")
    pg.wait_for_timeout(400)
    check(f"{tag} v4.2 M2 確かめ方の選びはポップアップの全幅の 2 段目（列の中ではない）", pg.is_visible("#ezConds") and pg.evaluate("() => document.getElementById('ezConds').parentElement.id === 'ez41Dr' && document.getElementById('ezConds').getBoundingClientRect().width > innerWidth * 0.8"))
    pg.click("#ezCondsCancel")
    pg.wait_for_timeout(300)
    check(f"{tag} v4.2 L10「別の表を選ぶ」にそろう", pg.inner_text("#ezChange").strip() == "別の表を選ぶ" and (pg.text_content("#ezAgain") or "").strip() == "別の表を選ぶ")
    al = pg.evaluate("() => [...document.querySelectorAll('#ez41Set5 .ez41-sw')].filter(l => l.getClientRects().length).map(l => { const i = l.querySelector('input').getBoundingClientRect(), t = l.getBoundingClientRect(); return Math.round(i.top - t.top); })")
    check(f"{tag} v4.2 M3 チェックの枠とラベルは同じ行（枠が上の行に浮かない）", al and max(al) <= 12, str(al))
    check(f"{tag} v4.2 M4「直す列だけを見る」が既定で入っている", pg.is_checked("#ezGdCols"))

    pg.click("#ezGo")
    pg.wait_for_selector("#ez41Run:not([hidden])", timeout=15000)
    pg.wait_for_timeout(1500)
    rk = pg.inner_text("#ez41Run")
    check(f"{tag} v4.2 M5 時間は 1 か所（「始めてから」「あと」を重ねて出さない）", rk.count("秒") == 1 and "始めてから" not in rk and not pg.is_visible("#ezElapsed"), rk.replace("\n", " ")[:160])
    check(f"{tag} v4.2 L6 止めの釦は進みの棒の右（「止めたいときだけ…」の文は無い）", pg.evaluate("() => document.getElementById('ezStop').parentElement.classList.contains('ez42-barrow')") and "止めたいときだけ" not in rk)
    check(f"{tag} v4.2 M6→v4.3 案内は状態ごと（走っている間は「点検しています」・帯の「次に」の 1 行）", "点検しています" in pg.inner_text("#ez43NextT"))
    pg.click("#ezStop")
    pg.wait_for_function("() => document.getElementById('ez41RunT').textContent === '点検をやめました'", timeout=120000)
    pg.wait_for_timeout(500)
    check(f"{tag} v4.2 H1 やめた後の見出しは「点検をやめました」・「開いたままに」の文は出さない", pg.inner_text("#ez41RunT") == "点検をやめました" and not pg.is_visible("#ez41Run .ez41-runw"))
    check(f"{tag} v4.2 H1 本体に「もう一度始める」（主）と「設定を変える」の 2 つ", pg.is_visible("#ez42Again") and pg.is_visible("#ez42Set") and "pri" in (pg.get_attribute("#ez42Again", "class") or "")
          and pg.evaluate(PRI) == ["ez42Again"], str(pg.evaluate(PRI)))
    check(f"{tag} v4.2 H1 帯の ③ も押せる", not pg.is_disabled("#ezSteps li[data-ez='3'] button"))
    check(f"{tag} v4.2 M6→v4.3 やめた後の案内は「やめました」（帯の「次に」の 1 行）", "やめました" in pg.inner_text("#ez43NextT"))
    pg.click("#ez42Set")
    pg.wait_for_timeout(400)
    check(f"{tag} v4.2 H1「設定を変える」でポップアップが開く", pg.get_attribute("#ez41Tg", "aria-expanded") == "true" and pg.is_visible("#ez41Dr"))
    drawer(pg, False)
    pg.click("#ez42Again")
    pg.wait_for_timeout(700)
    check(f"{tag} v4.2 H1「もう一度始める」で、同じ設定ではじめから", pg.inner_text("#ez41RunT") == "点検しています" or pg.is_visible("#ez4"))
    wait_results(pg)
    drawer(pg, False)
    pg.evaluate("() => window.scrollTo(0, 0)")
    pg.wait_for_timeout(500)

    for wh in ((1280, 800), (1600, 1000)):
        pg.set_viewport_size({"width": wh[0], "height": wh[1]})
        pg.wait_for_timeout(400)
        top = [pg.evaluate(INVIEW, x) for x in ("ezSave", "ezPrint", "ezApplyAll")]
        pg.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
        pg.wait_for_timeout(400)
        bot = [pg.evaluate(INVIEW, x) for x in ("ezSave", "ezPrint", "ezApplyAll")]
        pg.evaluate("() => window.scrollTo(0, 0)")
        check(f"{tag} v4.2 H3 {wh[0]}×{wh[1]}: 保存・印刷・全部直すは右の区画の下の帯で、頁の頭でも最後でも見える", all(top) and all(bot) and pg.evaluate("() => !!document.getElementById('ezSave').closest('#ez42Band')"), f"{top} {bot}")
    pg.set_viewport_size({"width": 1600, "height": 1000})
    pg.wait_for_timeout(300)
    nf = pg.evaluate("() => EZ.cur.filter(canFix).length")
    nc = pg.evaluate("() => EZ.cur.length") - nf

    check(f"{tag} v4.2 全体: 結果の場面の主ボタンは 1 つ（「全部直す」）", pg.evaluate(PRI) == ["ezApplyAll"], str(pg.evaluate(PRI)))
    check(f"{tag} v4.2 M8 結果の頭は中立の青（赤の警告にしない）・数を最も大きく", pg.get_attribute("#ezHead .ez-head", "class").split()[-1] in ("ez42-h",) and pg.is_visible("#ezHead .ez42-bn")
          and pg.inner_text("#ezHead .ez42-bn") == str(nf + nc))
    check(f"{tag} v4.2 M9 一覧の状態は枠のない字（押せる釦に見えない）", pg.locator("#ez41List .ez-tag.notyet").count() == 0 and pg.locator("#ez41List .ez42-stx").count() == nf + nc)
    dec = pg.evaluate("() => [...document.querySelectorAll('#ez41List .ez42-old, #ez41List .ez42-old mark')].map(e => getComputedStyle(e).textDecorationLine)")
    check(f"{tag} v4.2 M10 今の値は取消線にしない・直しの案は折らない", dec and all(d == "none" for d in dec)
          and pg.evaluate("() => [...document.querySelectorAll('#ez41List .ez-val.new')].every(e => e.getClientRects().length === 1)"), str(set(dec)))
    check(f"{tag} v4.2 H4 1 行の直しの釦は一覧の 1 か所（表の中の行の帯・右の区画には無い）", pg.locator("#ez41List .ez41-tog").count() == nf
          and pg.evaluate("() => [...document.querySelectorAll('#ezGd .ez-grow, #ezGd .ez-gundo, #ezSideBody .ez-grow, #ezSideBody .ez-gundo, #ezList .ez-tog')].every(b => !b.getClientRects().length)"))
    words = pg.evaluate(VISBTN, "適用|元に戻す|当てる")
    check(f"{tag} v4.2 H4 H5 見える釦に「適用」「元に戻す」「当てる」が無い", not words, str(words[:4]))
    check(f"{tag} v4.2 H4 M7 全部の釦は「全部直す（残り N か所）」", pg.inner_text("#ezApplyAll").strip() == f"全部直す（残り {nf} か所）", pg.inner_text("#ezApplyAll"))
    check(f"{tag} v4.2 H5 全体の戻しは「↶ 1 つ前に戻す」（行の「取り消す」と分ける）", pg.inner_text("#ezUndo").strip() == "↶ 1 つ前に戻す" and pg.inner_text("#ezClearAll").strip() == "全部取り消す")
    check(f"{tag} v4.2 L9 ④ の列にまとめの数を置かない（本体へ移る小さな釦だけ）", pg.locator("#ez41St4 button").count() <= 1 and "直すところ" not in pg.inner_text("#ez41St4") and "か所" not in pg.inner_text("#ez41St4"))

    i0 = pg.get_attribute("#ez41List .ez41-tog >> nth=0", "data-i")
    pg.click("#ez41List .ez41-tog >> nth=0")
    pg.wait_for_timeout(500)
    check(f"{tag} v4.2 H4 一覧の「直す」→「取り消す」・状態は「✓ 直した」", pg.inner_text(f"#ez41List .ez41-tog[data-i='{i0}']") == "取り消す" and "✓ 直した" in pg.inner_text(f"#ez41List tr[data-i='{i0}'] td.st"))
    check(f"{tag} v4.2 H5 知らせは字だけ（中に釦が無い）・言い回しは「直しました」", pg.locator("#ezToast button:visible").count() == 0 and "直しました" in pg.inner_text("#ezToastT") and "適用" not in pg.inner_text("#ezToastT"), pg.inner_text("#ezToastT")[:60])
    s5 = pg.get_attribute("#ezSteps li[data-ez='5']", "class")
    c5 = pg.inner_text("#ez43V5")
    check(f"{tag} v4.2 H7 1 か所直しただけでは ⑤ は済みにならない（いまここ・数 1／N）・⑥ も済みにしない", s5 == "now" and f"直した 1／{nf} か所" == c5.strip()
          and pg.get_attribute("#ezSteps li[data-ez='6']", "class") != "done", f"{s5} {c5}")
    check(f"{tag} v4.2 M7 残りの数が減る（全部直す（残り N−1 か所）・頭の札も残り）", pg.inner_text("#ezApplyAll").strip() == f"全部直す（残り {nf - 1} か所）" and f"残り {nf - 1}" in pg.inner_text("#ezHead .ez41-tile.fx"))
    pg.click("#ezSave")
    pg.wait_for_timeout(900)
    check(f"{tag} v4.2 H7 残りがあるまま保存しても ⑤ ⑥ を済みにしない", pg.get_attribute("#ezSteps li[data-ez='5']", "class") != "done" and pg.get_attribute("#ezSteps li[data-ez='6']", "class") != "done")
    pg.click(f"#ez41List .ez41-tog[data-i='{i0}']")
    pg.wait_for_timeout(400)
    check(f"{tag} v4.2 H4「取り消す」で戻る", pg.inner_text(f"#ez41List .ez41-tog[data-i='{i0}']") == "直す")
    pg.click("#ezApplyAll")
    pg.wait_for_timeout(500)
    check(f"{tag} v4.2 H7 全部直すと ⑤ が済み・主ボタンは「保存する」へ移る", pg.get_attribute("#ezSteps li[data-ez='5']", "class") == "done" and pg.evaluate(PRI) == ["ezSave"], str(pg.evaluate(PRI)))
    vt = pg.evaluate("""() => { const out = []; const tw = document.createTreeWalker(document.getElementById('v-easy'), NodeFilter.SHOW_TEXT);
      for (let t = tw.nextNode(); t; t = tw.nextNode()){ const e = t.parentElement; if (!e || !e.getClientRects().length || e.closest('[hidden]')) continue;
        const v = t.nodeValue.split('適用の記録_').join(''); if (/当て|適用|元に戻す/.test(v)) out.push(v.trim().slice(0, 40)); } return out; }""")
    check(f"{tag} v4.2 H4全部直した後、画面の字に「当て」「適用」「元に戻す」が無い（記録のファイルの名は働きなので除く）", not vt, str(vt[:3]))
    pg.click("#ezUndo")
    pg.wait_for_timeout(400)
    check(f"{tag} v4.2 H5「↶ 1 つ前に戻す」で最後の操作（全部直す）だけが戻る", pg.evaluate("() => EZ.applied.size") == 0 and "1 つ前に戻しました" in pg.inner_text("#ezToastT"))
    log = pg.text_content("#ezLog") or ""
    check(f"{tag} v4.2 H4 記録の操作の名も「直す・取り消す・全部直す・1 つ前に戻す」", all(x in log for x in ("直す", "取り消す", "全部直す", "1 つ前に戻す")) and "適用" not in log and "元に戻す" not in log, log[:120])
    check(f"{tag} v4.2 L8 記録の見出しは「直しの記録（操作 N 回…）」", "直しの記録（操作" in pg.inner_text("#ezLogBox > summary"))
    check(f"{tag} v4.2 L1→v4.3 閉じた帯の段の枠は、指を置くと全文", all(len(pg.get_attribute(f"#ezSteps li[data-ez='{k}'] button", "title") or "") > 8 for k in range(1, 7)))
    pg.set_viewport_size({"width": 1280, "height": 800})
    pg.wait_for_timeout(300)
    check(f"{tag} v4.2 L11 1280 では結果の頭の字を小さく（最後の 1 字だけが落ちない）", pg.evaluate("() => parseFloat(getComputedStyle(document.querySelector('#ezHead .ez42-big')).fontSize)") <= 19.5)
    pg.set_viewport_size({"width": 1600, "height": 1000})

    pg.click("#ezDemoBtn")
    pg.wait_for_selector("#ezDemo[open]", timeout=15000)
    pg.click("#ezTab-rank")
    pg.wait_for_timeout(500)
    rkt = pg.inner_text("#ezRkList")
    check(f"{tag} v4.2 M12 順位: 記号の凡例・「版 v4 v4」の重なりが無い・ぶれの幅の無い行は字で", pg.is_visible("#ez42Legend") and "v4 v4" not in rkt and "ぶれの幅なし" not in rkt, rkt[:80].replace("\n", " "))
    lh = pg.evaluate("() => Math.max(...[...document.querySelectorAll('#ezRkList .ez-rk-lab')].map(e => e.getBoundingClientRect().height))")
    check(f"{tag} v4.2 M12順位の名の欄は 2 行まで（違いの太字が 1 語ずつ段にならない）", lh < 60, f"最も高い名の欄 {round(lh)}px")
    pg.click("#ezDemoClose")
    check(f"{tag} v4.2 頁と JS の誤りが無い", not errs, "; ".join(errs[:3]))
    jargon(pg)

def flow_v43(pg, tag):
    ""
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    pg.on("console", lambda m: errs.append("console: " + m.text[:200]) if m.type == "error" else None)
    INVIEW = """(id) => { const e = document.getElementById(id); if (!e || !e.getClientRects().length) return false; const b = e.getBoundingClientRect();
      if (!(b.top >= 0 && b.bottom <= innerHeight + 1 && b.left >= 0 && b.right <= innerWidth + 1)) return false;
      const h = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); return !!(h && e.contains(h)); }"""
    DRFIT = """() => { const d = document.getElementById('ez41Dr').getBoundingClientRect(), t = document.querySelector('.topbar').getBoundingClientRect();
      return {top: Math.round(d.top - t.bottom), bottom: Math.round(innerHeight - d.bottom), left: Math.round(d.left), right: Math.round(innerWidth - d.right), docw: document.documentElement.scrollWidth <= innerWidth}; }"""

    REACH = """() => { const out = [], cols = document.getElementById('ez41Cols');
      for (const k of [1, 2, 3, 4, 5, 6]){
        const cb = document.getElementById('ez41Cb' + k);
        const xs = [...cb.querySelectorAll('input, button, select, summary, .ez-scard')].filter(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden' && !e.closest('[hidden]'));
        let n = 0; const bad = [];
        for (const e of xs){
          e.scrollIntoView({block: 'nearest', inline: 'nearest'});
          const r = e.getBoundingClientRect(), br = cb.getBoundingClientRect(), cr = cols.getBoundingClientRect();
          const x = r.left + Math.min(r.width / 2, 10), y = r.top + Math.min(r.height / 2, 10), h = document.elementFromPoint(x, y), lab = e.closest('label');
          const ok = r.top >= br.top - 1 && r.bottom <= br.bottom + 1 && r.left >= cr.left - 1 && r.right <= cr.right + 1 && r.bottom <= innerHeight && !!h && (e.contains(h) || (lab && lab.contains(h)));
          if (ok) n++; else bad.push((e.id || e.className || e.tagName).toString().slice(0, 18));
        }
        out.push([k, n, xs.length, bad.slice(0, 3)]);
      }
      ez43ToCol(1, false); return out; }"""

    CUT = """() => { const bad = [];
      document.querySelectorAll('#ez41Cols .ez41-col').forEach(c => { const cr = c.getBoundingClientRect();
        c.querySelectorAll('.ez41-ch b, .ez41-rd, .ez41-sw, .ez-scard, .ez41-set, .ez41-note, .ez41-wait, #ezPlanCard, .ez-btn').forEach(e => { if (!e.getClientRects().length || e.closest('[hidden]')) return;
          const r = e.getBoundingClientRect(); if (r.right > cr.right + 1 || r.left < cr.left - 1 || e.scrollWidth > e.clientWidth + 1) bad.push(c.dataset.col + ':' + (e.id || e.className).toString().slice(0, 16)); }); });
      return bad; }"""
    BAR = """() => { const s = document.getElementById('ezSteps').getBoundingClientRect(), t = document.getElementById('ez41Tg').getBoundingClientRect(), b = document.getElementById('ez41Bar').getBoundingClientRect();
      const cells = [...document.querySelectorAll('#ezSteps li')].map(li => li.getBoundingClientRect());
      return {noOverlap: s.right <= t.left + 1, inView: t.right <= innerWidth + 1 && s.left >= -1, h: Math.round(b.height), cellsRow: cells.every(c => Math.abs(c.top - cells[0].top) < 2), minCell: Math.round(Math.min(...cells.map(c => c.width)))}; }"""

    REACH45 = """() => { const out = [], bar = document.getElementById('ez41Bar'), ft = document.getElementById('ez43Foot');
      for (const k of [1, 2, 3, 4, 5, 6]){
        const cb = document.getElementById('ez41Cb' + k);
        const xs = [...cb.querySelectorAll('input, button, select, summary, .ez-scard')].filter(e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2 && getComputedStyle(e).visibility !== 'hidden' && !e.closest('[hidden]'); });
        let n = 0; const bad = [];
        for (const e of xs){
          e.scrollIntoView({block: 'center', inline: 'nearest'});
          const r = e.getBoundingClientRect(), top = bar.getBoundingClientRect().bottom, fr = ft && ft.getClientRects().length ? ft.getBoundingClientRect() : null, bottom = fr ? Math.min(fr.top, innerHeight) : innerHeight;
          const x = r.left + Math.min(r.width / 2, 10), y = r.top + Math.min(r.height / 2, 10), h = document.elementFromPoint(x, y), lab = e.closest('label');
          const ok = r.top >= top - 1 && r.bottom <= bottom + 1 && r.left >= 0 && r.right <= innerWidth + 1 && !!h && (e.contains(h) || (lab && lab.contains(h)));
          if (ok) n++; else bad.push((e.id || e.className || e.tagName).toString().slice(0, 18));
        }
        out.push([k, n, xs.length, bad.slice(0, 3)]);
      }
      window.scrollTo(0, 0); return out; }"""
    DRFIT45 = """() => { const dr = document.getElementById('ez41Dr'), d = dr.getBoundingClientRect(), b = document.getElementById('ez41Bar').getBoundingClientRect();
      return {under: Math.round(d.top - b.bottom), pos: getComputedStyle(dr).position, back: document.getElementById('ez41Back').getClientRects().length === 0, docw: document.documentElement.scrollWidth <= innerWidth}; }"""
    sizes = [((1600, 1000), "1600×1000"), ((1280, 720), "1280×720"), ((1024, 600), "1024×600"), ((800, 600), "800×600"),
             ((1024, 576), "1280×720 の 125%（CSS の 1024×576）"), ((853, 480), "1280×720 の 150%（CSS の 853×480）")]
    for (w, h), nm in sizes:
        pg.set_viewport_size({"width": w, "height": h})
        pg.goto(f"{BASE}/")
        pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
        pg.wait_for_timeout(700)
        drawer(pg, True)
        f = pg.evaluate(DRFIT45)
        check(f"{tag} v4.3 A→v4.5 {nm}: 区画は段の帯のすぐ下で流れの中（fixed でない・暗幕なし）・頁は横に流れない", -1 <= f["under"] <= 2 and f["pos"] != "fixed" and f["back"] and f["docw"], str(f))
        check(f"{tag} v4.3 B {nm}: 開いた直後の「閉じる」は 1 つ（右上）で押せる", pg.evaluate(CLOSERS43) == 1 and pg.evaluate(INVIEW, "ez41Close"), str(pg.evaluate(CLOSERS43)))
        pg.click("#ez45All")
        pg.wait_for_timeout(250)
        cut = pg.evaluate(CUT)
        pg.click("#ez45All")
        pg.wait_for_timeout(250)
        check(f"{tag} v4.3 A→v4.5 {nm}: 説明をすべて出した時も、区画の中の字が段の幅で切れない・重ならない（説明は「？」の中＝閉じている間は画面の外）", not cut, str(cut[:4]))
        pg.click("#ezSamples [data-sid='evac']")
        pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
        pg.wait_for_timeout(500)
        check(f"{tag} v4.3 A {nm}: 表を選ぶと、実行の釦（点検を始める）は下の帯で画面の中・押せる", pg.evaluate(INVIEW, "ezGo") and pg.is_visible("#ez43Foot #ezGo"), pg.inner_text("#ezGo"))
        rc = pg.evaluate(REACH45)
        check(f"{tag} v4.3 A→v4.5 {nm}: 6 つの段の全部の操作に、頁を送って届き押せる（帯と実行の帯に隠れない・③ の釦は下の帯へ移したので 0）", all(x[1] == x[2] for x in rc) and all(rc[i][2] > 0 for i in (0, 1, 3, 4, 5)), str(rc))
        pg.evaluate("() => document.getElementById('ez41Col6').scrollIntoView({block: 'end'})")
        pg.wait_for_timeout(200)
        sc = pg.evaluate("() => [...document.querySelectorAll('.ez41-cb')].map(c => getComputedStyle(c).overflowY)")
        check(f"{tag} v4.3 A→v4.5 {nm}: 段の中は送らない（頁ごと送る）・区画の終わりまで送っても、帯の閉じる釦と実行の釦は画面の中で押せる", all(x == "visible" for x in sc) and pg.evaluate(INVIEW, "ez41Close") and pg.evaluate(INVIEW, "ezGo"), str(sc))
        pg.evaluate("() => window.scrollTo(0, 0)")
        ovx = pg.evaluate("() => { const c = document.getElementById('ez41Cols'); return c.scrollWidth > c.clientWidth + 2; }")
        if ovx:
            pg.click("#ez43Nav [data-col43='6']")
            pg.wait_for_timeout(250)
            v6 = pg.evaluate("() => { const c = document.getElementById('ez41Cols').getBoundingClientRect(), r = document.getElementById('ez41Col6').getBoundingClientRect(); return r.left >= c.left - 1 && r.right <= c.right + 1; }")
            check(f"{tag} v4.3 A {nm}: 幅が足りない時は 6 列の横並びのまま横に送れる・頭の ①〜⑥ で列へ飛べる", pg.is_visible("#ez43Nav") and v6 and pg.evaluate("() => document.getElementById('ez43Nav').querySelector('[data-col43=\\'6\\']').classList.contains('in')"))
        else:
            check(f"{tag} v4.3 A {nm}: 幅が足りている時は横に送らず、列へ飛ぶ ①〜⑥ は出さない", not pg.is_visible("#ez43Nav"))
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        bar = pg.evaluate(BAR)
        check(f"{tag} v4.3 B {nm}: Esc で閉じる・閉じた後の「閉じる」は 0・開く釦の字は「設定と手順を開く」", not pg.is_visible("#ez41Dr") and pg.evaluate(CLOSERS43) == 0 and pg.inner_text("#ez41TgT") == "設定と手順を開く")
        check(f"{tag} v4.3 C {nm}: 閉じた帯は 6 つの枠が 1 行・開く釦と重ならず画面の中", bar["noOverlap"] and bar["inView"] and bar["cellsRow"] and pg.evaluate(INVIEW, "ez41Tg"), str(bar))
    check(f"{tag} v4.3 JS の誤り 0（大きさの確かめ）", not errs, "; ".join(errs[:3]))

    pg.set_viewport_size({"width": 1600, "height": 1000})
    pg.goto(f"{BASE}/")
    pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
    pg.wait_for_timeout(700)
    drawer(pg, False)
    vt = pg.evaluate("() => document.getElementById('ez41Bar').innerText")
    names = ["ファイルを選ぶ", "設定を見る", "点検する", "結果と直しの案", "表を直す", "保存する"]
    check(f"{tag} v4.3 C 閉じた帯: 区切りの「｜」が無い・段の名は 1 度ずつ・前の要約の札（「④ 出す物」など）は出ない", "｜" not in vt and all(vt.count(x) == 1 for x in names) and "④ 出す物" not in vt and "⑤ 直す範囲" not in vt and not pg.is_visible("#ez41Sum1"), vt.replace("\n", " / ")[:160])
    sep = pg.evaluate("() => [1,2,3,4,5,6].map(k => { const b = document.querySelector('#ezSteps li[data-ez=\"' + k + '\"] button'), t = b.querySelector('.ez-stt').getBoundingClientRect(), v = document.getElementById('ez43V' + k).getBoundingClientRect();"
                      " return [v.top >= t.bottom - 1, parseFloat(getComputedStyle(document.getElementById('ez43V' + k)).fontWeight) > parseFloat(getComputedStyle(b.querySelector('.ez-stt')).fontWeight)]; })")
    check(f"{tag} v4.3 C 段の枠ごとに、札（段の名）と値が別の行・値は太字", all(a and b for a, b in sep), str(sep))
    check(f"{tag} v4.3 C はじめの値と案内: ① は「まだ選んでいません」・「次に」は ① で表を選ぶ案内（1 行）", "まだ選んでいません" in pg.inner_text("#ez43V1") and "① で見本の表か" in pg.inner_text("#ez43NextT")
          and pg.is_visible("#ez41Bar #ez43Next") and pg.evaluate("() => document.getElementById('ez43NextT').getClientRects().length") == 1)
    check(f"{tag} v4.3 C 本文の頭の案内（2 か所目）は出さない", not pg.is_visible(".ez-lead .ez-lead2"))
    pg.click("#ezSteps [data-go='5']")
    pg.wait_for_timeout(400)
    check(f"{tag} v4.3 C 結果の前でも ⑤ の枠を押すと、ポップアップの ⑤ の列が開く（焦点は ⑤ の列の見出し）", pg.is_visible("#ez41Dr") and pg.evaluate("() => document.activeElement.id") == "ez41Ch5")
    check(f"{tag} v4.3 C→v4.5 開いている間も「次に」の 1 行は段の帯に残る（帯は隠れない＝動かさない・同じ案内は 1 か所）", pg.is_visible("#ez41Bar #ez43Next") and pg.locator("#ez43Next").count() == 1)
    pg.click("#ezSamples [data-sid='evac']")
    pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
    pg.wait_for_timeout(500)
    check(f"{tag} v4.3 C 表を選ぶと「次に」は「点検を始める」を押す案内", "点検を始める" in pg.inner_text("#ez43NextT"), pg.inner_text("#ez43NextT"))
    check(f"{tag} v4.3 本体の案内は、実行の釦の今の場所（下の帯）を指す（「③ の「点検を始める」」が無い）", "③ の「点検を始める」" not in pg.inner_text("#v-easy"))
    pg.click("#ezGo")
    pg.wait_for_selector("#ez41Run:not([hidden])", timeout=20000)
    pg.wait_for_timeout(500)
    check(f"{tag} v4.3 B 実行するとポップアップが閉じ、「閉じる」は 0", not pg.is_visible("#ez41Dr") and pg.evaluate(CLOSERS43) == 0)
    wait_results(pg)
    pg.wait_for_timeout(600)
    check(f"{tag} v4.3 C 結果の後: ③ は済み・④ は「直すところ N か所」・⑤ は「直した 0／N か所」", "済み" in pg.inner_text("#ez43V3") and pg.inner_text("#ez43V4").startswith("直すところ")
          and "直した 0／" in pg.inner_text("#ez43V5") and "全部直す" in pg.inner_text("#ez43NextT"), " / ".join(pg.inner_text(f"#ez43V{k}") for k in (3, 4, 5)))
    drawer(pg, True)
    check(f"{tag} v4.3 B 実行の後に開いても「閉じる」は 1 つ", pg.evaluate(CLOSERS43) == 1 and pg.evaluate(INVIEW, "ez41Close"))
    pg.click("#ez41Close")
    pg.wait_for_timeout(300)
    check(f"{tag} v4.3 B 右上の「閉じる」で閉じ、焦点は帯の開く釦", not pg.is_visible("#ez41Dr") and pg.evaluate("() => document.activeElement.id") == "ez41Tg")

    pg.set_viewport_size({"width": 1024, "height": 600})
    pg.goto(f"{BASE}/")
    pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
    pg.wait_for_timeout(700)
    drawer(pg, True)
    pg.click("#ezSamples [data-sid='evac']")
    pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
    pg.wait_for_timeout(400)
    pg.click("#ezGo")
    pg.wait_for_timeout(1500)
    pg.click("#ezStop")
    pg.wait_for_function("() => !EZ.running", timeout=120000)
    pg.wait_for_timeout(600)
    check(f"{tag} v4.3 B やめた後（1024×600）: 「閉じる」は 0・③ の枠は「やめました」・「次に」はやり直しの案内", pg.evaluate(CLOSERS43) == 0 and "やめました" in pg.inner_text("#ez43V3") and "もう一度始める" in pg.inner_text("#ez43NextT"))
    pg.click("#ez42Set")
    pg.wait_for_timeout(400)
    check(f"{tag} v4.3 B やめた後に「設定を変える」で開くと「閉じる」は 1 つ・実行の釦は画面の中（1024×600）", pg.evaluate(CLOSERS43) == 1 and pg.evaluate(INVIEW, "ezGo"))

    pg.set_viewport_size({"width": 853, "height": 480})
    pg.wait_for_timeout(300)
    pg.click("#ezChangeConds")
    pg.wait_for_timeout(400)
    pg.locator("#ezCondsOk").scroll_into_view_if_needed()
    check(f"{tag} v4.3 A 1280×720 の 150%: 確かめ方の選びの「これで決める」に届き押せる・閉じるは 1 つ", pg.evaluate(INVIEW, "ezCondsOk") and pg.evaluate(CLOSERS43) == 1)
    pg.click("#ezCondsCancel")
    pg.wait_for_timeout(300)
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    check(f"{tag} v4.3 B Esc で閉じる（確かめ方の選びの後）", not pg.is_visible("#ez41Dr"))
    pg.set_viewport_size({"width": 1600, "height": 1000})
    check(f"{tag} v4.3 JS の誤り 0", not errs, "; ".join(errs[:3]))

def flow_v44(pg, tag):
    ""
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    BANNED = _re.compile(r"有意|差がある|上回|筆者|行っていない|同等|並んだ|" + OTHER_SETS)
    LINES_JS = """() => [...document.querySelectorAll('#ez42Band .ez-btn')].filter(b => b.getClientRects().length).map(b => { const r = document.createRange(); r.selectNodeContents(b);
      const tops = new Set([...r.getClientRects()].map(x => Math.round(x.top))); return [b.id, tops.size]; })"""
    for (w, h) in ((1280, 720), (1024, 600)):
        t = f"{tag}-{w}"
        pg.set_viewport_size({"width": w, "height": h})
        pg.goto(f"{BASE}/?theme=light")
        pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
        pg.wait_for_timeout(800)
        pg.click("#ezSamples [data-sid='evac2']")
        pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
        pg.wait_for_timeout(500)
        if pg.get_attribute("#ez41Tg", "aria-expanded") != "true":
            pg.click("#ez41Tg"); pg.wait_for_timeout(400)
        cb = pg.evaluate("() => { const b = document.getElementById('ezChangeConds'); return [b.textContent.trim(), !!b.querySelector('.ez44-cc1'), !!b.querySelector('.ez44-cc2')]; }")
        check(f"{t} v4.4 M5「確かめ方を選ぶ」の釦は 2 行（見出し＋補い）・字は同じ", cb == ["確かめ方を選ぶ（2〜4 つで比べることもできます）", True, True], str(cb))
        pg.click("#ezGo")
        pg.wait_for_timeout(1500)
        check(f"{t} v4.4 H4 点検を始めた後は頁の先頭（頭の見出しが帯に隠れない）", pg.evaluate("() => window.scrollY") < 5, str(pg.evaluate("() => window.scrollY")))
        wait_results(pg)
        tt = pg.evaluate("() => [...document.querySelectorAll('#ez41Bar .ez-steps li')].map(li => li.title.length > 0)")
        check(f"{t} v4.4 M6 帯の 6 つの枠に全文の title（切れた字も指を置くと読める）", len(tt) == 6 and all(tt), str(tt))
        lines = pg.evaluate(LINES_JS)
        check(f"{t} v4.4 H3 右の帯の釦の字は 1 行（途中で折れない）", lines and all(n == 1 for _, n in lines), str(lines))
        geo = pg.evaluate("""() => { const c = document.getElementById('ezSideCard').getBoundingClientRect(), b = document.getElementById('ez42Band').getBoundingClientRect();
          return {ch: Math.round(c.height), gap: Math.round(b.top - c.bottom), bb: Math.round(b.bottom), H: innerHeight, scroll: getComputedStyle(document.querySelector('#ezSide .ez-colR-in')).overflowY === 'auto'}; }""")
        check(f"{t} v4.4 H2 「選んだ所のわけ」の札は高さ 140 以上・操作の帯と重ならない・帯は画面の中か、右の区画を縦に送れる", geo["ch"] >= 140 and geo["gap"] >= 0 and (geo["bb"] <= geo["H"] + 1 or geo["scroll"]), str(geo))
        tb = pg.evaluate("""() => { const t = document.querySelector('#ez41List .ez41-lt'); const hs = [...t.querySelectorAll('thead th')].map(x => Math.round(x.getBoundingClientRect().width)); const w = document.getElementById('ez41List');
          const rows = [...t.querySelectorAll('tbody tr[data-row]')], col = rows.map(r => { const s = r.querySelector('td.w .ez46-col'); return !!(s && s.getClientRects().length && s.textContent === '列: ' + r.children[2].textContent.trim()); });
          return {layout: getComputedStyle(t).tableLayout, ws: hs, scrollX: w.scrollWidth <= w.clientWidth + 1, colIn: col.length > 0 && col.every(Boolean)}; }""")

        ok_w = tb["layout"] == "fixed" and tb["ws"][1] >= 100 and tb["scrollX"] and (w >= 1200 and tb["ws"][2] >= 90 or w < 1200 and tb["ws"][2] == 0 and tb["colIn"])
        check(f"{t} v4.4 H1→v4.6 一覧の「場所」は 1 字ずつ縦に折れない幅（100 以上）・横に送らない・「列」は 1200 以上は欄（90 以上）／未満は「場所」の下の行", ok_w, str(tb))
        hint = pg.evaluate("() => { const h = document.getElementById('ez44Hint'); return [!!h && !h.hidden, document.getElementById('ezSave').disabled, document.getElementById('ezSave').title]; }")
        check(f"{t} v4.4 M4 保存の釦が押せない間は、押せない理由の 1 行が出る", hint[0] and hint[1] and "1 か所以上" in hint[2], str(hint))
        pg.click("#ez41List .ez41-tog[aria-pressed='false'] >> nth=0")
        pg.wait_for_timeout(500)
        hint2 = pg.evaluate("() => { const h = document.getElementById('ez44Hint'); return [!h || h.hidden, !document.getElementById('ezSave').disabled]; }")
        check(f"{t} v4.4 M4 直しを入れると理由の行は消え、保存の釦が押せる", all(hint2), str(hint2))
        with pg.expect_download(timeout=10000):
            pg.click("#ezSave")
        pg.wait_for_timeout(600)
        sv = pg.evaluate("""() => { const s = document.getElementById('ez44Saved'); if (!s || s.hidden) return null; const r = s.getBoundingClientRect(), b = document.getElementById('ezSave').getBoundingClientRect();
          return {t: s.textContent.slice(0, 40), below: r.top >= b.bottom - 1, inView: r.top >= 0 && r.bottom <= innerHeight + 1}; }""")
        check(f"{t} v4.4 H5 保存した後の知らせは保存の釦のすぐ下に出る（画面の中）", bool(sv) and "保存しました" in sv["t"] and sv["below"] and sv["inView"], str(sv))
        vis = pg.evaluate("() => document.body.innerText")
        bad = sorted(set(BANNED.findall(vis)))
        check(f"{t} v4.4 画面の字に使わない語が無い（有意・差がある・上回・筆者・行っていない・同等・並んだ・DATA_SETS に無い組の名）", not bad, str(bad))
        sp = pg.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1")
        check(f"{t} v4.4 頁全体が横にはみ出さない", sp)
    srcs = ((HERE / "ez44.js").read_text(encoding="utf-8") + (HERE / "ez44.css").read_text(encoding="utf-8")) if (HERE / "ez44.js").exists() else ""
    check(f"{tag} v4.4 直しの層（ez44.js・ez44.css）の字に使わない語・本物の口・home の絶対 path が無い", not BANNED.search(srcs) and "11434" not in srcs and "/Users/" not in srcs)
    idx = (HERE / "index.html").read_text(encoding="utf-8")
    check(f"{tag} v4.4 index に直しの層が 1 つずつ入っている（ez44css・ez44js）", idx.count("/* ez44css */") == 1 and idx.count('<script id="ez44js">') == 1)
    check(f"{tag} JS の誤り 0", not errs, "; ".join(errs[:3]))

INV_DUMP = r"""(roots) => {
  const N = s => (s || '').replace(/\s+/g, ' ').trim();
  const R = roots.map(s => document.querySelector(s)).filter(Boolean);
  const all = sel => [...new Set(R.flatMap(r => [...r.querySelectorAll(sel)]))];
  const items = [];
  for (const r of all('input[type=radio]')) { const l = r.closest('label'), fs = r.closest('fieldset');
    items.push({key: 'radio:' + r.name + '=' + r.value, kind: 'radio', group: fs && fs.querySelector('legend') ? N(fs.querySelector('legend').textContent) : '',
      label: l ? N((l.querySelector('b') || l).textContent) : '', desc: l && l.querySelector('small') ? N(l.querySelector('small').textContent) : '', default: r.checked}); }
  for (const c of all('input[type=checkbox]')) { const l = c.closest('label'); let lab = '';
    if (l) { const k = l.cloneNode(true); k.querySelectorAll('small, input, .ez-cdesc, .ez-cmodel, .ez-ctag, .ez-cwhy').forEach(x => x.remove()); lab = N(k.textContent); }
    items.push({key: 'check:' + (c.id || c.dataset.cid || c.name || ''), kind: 'check', label: lab, desc: l && l.querySelector('small') ? N(l.querySelector('small').textContent) : '', default: c.checked, disabled: c.disabled}); }
  for (const b of all('button')) { const d = b.dataset;
    const k = b.id || (d.sid ? 'sid=' + d.sid : '') || (d.col43 ? 'col43=' + d.col43 : '') || (d.go41 ? 'go41=' + d.go41 : '') || (d.fold ? 'fold=' + d.fold : '') || (d.q45 ? 'q45=' + d.q45 : '') || N(b.textContent).slice(0, 30);
    items.push({key: 'button:' + k, kind: 'button', text: N(b.textContent)}); }
  for (const e of all('select, input[type=file], input[type=text], input[type=number]')) items.push({key: 'input:' + (e.id || e.name), kind: 'input'});
  const texts = new Set();
  for (const r of R) { const tw = document.createTreeWalker(r, NodeFilter.SHOW_TEXT);
    for (let t = tw.nextNode(); t; t = tw.nextNode()) { if (t.parentElement && t.parentElement.closest('script, style')) continue; const s = N(t.nodeValue); if (s) texts.add(s); } }
  return {items, texts: [...texts], blob: R.map(r => N(r.textContent)).join(' | ')};
}"""

INV_REWORD = {"左から順に設定し、下の「点検を始める」で始めます。結果は画面の本体に出ます。": "①〜⑥ の順に設定し、「点検を始める」で始めます。結果は画面の本体に出ます。", "✕": "▲"}

INV_ALIAS = {"button:ez41Close": "#ez41Tg #ez41Close"}

def flow_v45(pg, tag):
    ""
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    pg.on("console", lambda m: errs.append("console: " + m.text[:200]) if m.type == "error" else None)
    BANNED = _re.compile(r"有意|差がある|上回|筆者|行っていない|同等|並んだ|" + OTHER_SETS)
    GEO = """() => { const b = id => { const e = document.getElementById(id); if (!e || !e.getClientRects().length) return null; const r = e.getBoundingClientRect(); return {t: Math.round(r.top + scrollY), b: Math.round(r.bottom + scrollY), h: Math.round(r.height), w: Math.round(r.width)}; };
      const g = document.querySelector('#v-easy .ez-grid').getBoundingClientRect(); return {dr: b('ez41Dr'), bar: b('ez41Bar'), grid: Math.round(g.top + scrollY), y: Math.round(scrollY), H: innerHeight, pos: getComputedStyle(document.getElementById('ez41Dr')).position}; }"""
    W1 = lambda sel: f"() => {{ const e = document.querySelector({sel!r}); return e ? Math.round(e.getBoundingClientRect().width) : -1; }}"
    D = lambda s: _re.sub(r"\d+", "#", s)
    pg.set_viewport_size({"width": 1280, "height": 720})
    pg.goto(f"{BASE}/?theme=light")
    pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
    pg.wait_for_timeout(800)
    g0 = pg.evaluate(GEO)
    check(f"{tag} v4.5 既定の形は段ごとの横並び（rows）・はじめは開いている・区画は流れの中（fixed でない）・暗幕なし・本体は区画の下",
          pg.evaluate("() => document.body.dataset.ez45lay") == "rows" and pg.get_attribute("#ez41Tg", "aria-expanded") == "true" and g0["pos"] != "fixed"
          and not pg.is_visible("#ez41Back") and g0["dr"] and g0["grid"] >= g0["dr"]["b"] - 1, str(g0))
    tgo = pg.inner_text("#ez41Tg")
    check(f"{tag} v4.5 開いている間、帯の釦は「設定を閉じる ▲」（開閉の手がかり）", "設定を閉じる" in tgo and "▲" in tgo and "▼" not in tgo, tgo.replace("\n", " "))

    inv = json.loads((HERE / "tests" / "INVENTORY-v44-settings.json").read_text(encoding="utf-8"))
    roots = ["#ez41Dr", "#ez43Next", "#ez41Tg"]
    got = {"start": pg.evaluate(INV_DUMP, roots)}
    pg.click("#ezSamples [data-sid='evac2']")
    pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
    pg.wait_for_timeout(700)
    drawer(pg, True)
    got["plan"] = pg.evaluate(INV_DUMP, roots)
    g1 = pg.evaluate(GEO)
    pg.click("#ezChangeConds")
    pg.wait_for_selector("#ezConds:not([hidden])", timeout=15000)
    pg.wait_for_timeout(500)
    got["conds"] = pg.evaluate(INV_DUMP, roots)
    cin = pg.evaluate("() => { const c = document.getElementById('ezConds'); return [c.parentElement.id, !!c.closest('#ez41Dr')]; }")
    check(f"{tag} v4.5 確かめ方の選びは区画の中（流れの中・全幅の 2 段目）", cin == ["ez41Dr", True], str(cin))
    pg.click("#ezCondsCancel")
    pg.wait_for_timeout(500)
    v2 = pg.evaluate("() => { const r = document.getElementById('ez41Col2').getBoundingClientRect(), b = document.getElementById('ez41Bar').getBoundingClientRect(); return r.bottom > b.bottom + 20 && r.top < innerHeight; }")
    check(f"{tag} v4.5 確かめ方の選びをやめると、② の段が画面に見える（下へ送ったままにしない）", v2)
    pg.click("#ezGo")
    wait_results(pg)
    pg.wait_for_timeout(600)
    drawer(pg, True)
    got["result"] = pg.evaluate(INV_DUMP, roots)
    miss_items, miss_txt, bad_def, n_items, n_txt = [], [], [], 0, 0
    for st, old in inv["states"].items():
        new = got[st]
        nk = {it["key"]: it for it in new["items"]}
        blob = D(new["blob"])
        for it in old["items"]:
            n_items += 1
            k = it["key"]
            if k in INV_ALIAS:
                if not pg.locator(INV_ALIAS[k]).count():
                    miss_items.append(f"{st}:{k}")
                continue
            if k not in nk:
                miss_items.append(f"{st}:{k}")
                continue
            if it["kind"] in ("radio", "check"):
                o, n = it, nk[k]
                if o["label"] != n["label"] or o["desc"] != n["desc"] or (st in ("start", "plan") and o["default"] != n["default"]):
                    bad_def.append(f"{st}:{k}")
        for t in old["texts"]:
            n_txt += 1
            tt = INV_REWORD.get(t, t)
            if tt.startswith("研究の札: "):
                tt = "研究での呼び名: " + tt[6:]
            if D(tt) not in blob:
                miss_txt.append(f"{st}:{t[:24]}")
    check(f"{tag} v4.5 情報量: v4.4 の設定の項目（選択肢・入り切り・釦・入力）が 4 つの場面で全部ある（{n_items - len(miss_items)}／{n_items}）・札・説明・既定値も同じ（違い {len(bad_def)}）",
          not miss_items and not bad_def, f"無い {miss_items[:6]}・違い {bad_def[:6]}")
    check(f"{tag} v4.5→v4.6 情報量: v4.4 の設定の区画の字が 4 つの場面で全部ある（{n_txt - len(miss_txt)}／{n_txt}・言い換え {len(INV_REWORD)}＋研究の札の名 は CHANGES に訳）", not miss_txt, str(miss_txt[:6]))
    print(f"INFO {tag} 情報量の数: v4.4 の一覧 項目 {inv['counts']['items']}（radio {inv['counts']['radio']}・check {inv['counts']['check']}・button {inv['counts']['button']}・input {inv['counts']['input']}）・字 {inv['counts']['texts']}"
          f"／場面ごとに照らした項目 {n_items}・字 {n_txt}", flush=True)

    check(f"{tag} v4.5 区画の高さは 1280×720 で v4.4 の窓（653）以下・閉じた帯は 90 以下（開いた {g1['dr']['h'] if g1['dr'] else '-'}・帯 {g1['bar']['h']}）",
          g1["dr"] and g1["dr"]["h"] <= 653 and g1["bar"]["h"] <= 90, str(g1))
    print(f"INFO {tag} 区画の高さ 1280×720: 開いた時 {g1['dr']['h'] if g1['dr'] else '-'}px（頭 {g1['dr']['t'] if g1['dr'] else '-'}）・帯 {g1['bar']['h']}px", flush=True)

    ga = pg.evaluate(GEO)
    pg.click("#ez41Close")
    pg.wait_for_timeout(400)
    gb = pg.evaluate(GEO)
    tgc = pg.inner_text("#ez41Tg")
    check(f"{tag} v4.5 閉じると本体は区画の高さだけ上へ戻る（ずれる形）・帯の釦は「設定と手順を開く ▼」・閉じる の字は空", ga["dr"] and abs((ga["grid"] - gb["grid"]) - ga["dr"]["h"]) <= 24
          and "設定と手順を開く" in tgc and "▼" in tgc and pg.text_content("#ez41Close") == "", f"{ga['grid']}→{gb['grid']}・{ga['dr']}・{tgc!r}")
    two = pg.evaluate("""() => [1,2,3,4,5,6].map(k => { const b = document.querySelector('#ezSteps li[data-ez="' + k + '"] button'), t = b.querySelector('.ez-stt').getBoundingClientRect(), v = document.getElementById('ez43V' + k).getBoundingClientRect(),
      s = document.getElementById('ez43S' + k), sr = s && s.getClientRects().length ? s.getBoundingClientRect() : null, wr = document.getElementById('ez43V' + k).parentElement.getBoundingClientRect();
      return v.top >= t.bottom - 2 && (!sr || Math.abs(sr.bottom - v.bottom) <= 4 || sr.top >= wr.bottom - 1) && b.getBoundingClientRect().height <= 48; })""")
    check(f"{tag} v4.5 閉じた帯の段の枠は 2 行（段の名／値と補いを 1 行）・枠の高さ 48 以下", all(two), str(two))

    pg.evaluate("() => window.scrollTo(0, Math.max(200, Math.min(400, document.documentElement.scrollHeight - innerHeight - 120)))")
    pg.wait_for_timeout(300)
    y0 = pg.evaluate("() => Math.round(scrollY)")
    pg.click("#ez41Tg")
    pg.wait_for_timeout(500)
    sv = pg.evaluate("() => { const d = document.getElementById('ez41Dr').getBoundingClientRect(), b = document.getElementById('ez41Bar').getBoundingClientRect(); return [Math.round(d.top - b.bottom), Math.round(scrollY)]; }")
    check(f"{tag} v4.5 下へ送った所で開くと、区画の頭が段の帯のすぐ下に見える", -2 <= sv[0] <= 2, f"{y0}→{sv}")
    pg.click("#ez41Tg")
    pg.wait_for_timeout(500)
    y1 = pg.evaluate("() => Math.round(scrollY)")
    check(f"{tag} v4.5 自分で閉じると、開く前の送りの位置へ戻る", abs(y1 - y0) <= 4, f"{y0}→{y1}")
    pg.click("#ezSteps [data-go='2']")
    pg.wait_for_timeout(500)
    s2 = pg.evaluate("() => { const r = document.getElementById('ez41Col2').getBoundingClientRect(), b = document.getElementById('ez41Bar').getBoundingClientRect(); return [Math.round(r.top - b.bottom), Math.round(r.bottom), innerHeight]; }")
    check(f"{tag} v4.5 帯の ② の枠を押すと開き、② の段が画面に見える・焦点は ② の段の見出し", s2[0] >= -2 and s2[1] <= s2[2] + 1 and pg.evaluate("() => document.activeElement.id") == "ez41Ch2", str(s2))
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(400)
    check(f"{tag} v4.5 Esc で閉じる・焦点は帯の釦", not pg.is_visible("#ez41Dr") and pg.evaluate("() => document.activeElement.id") == "ez41Tg")

    pg.evaluate("() => window.scrollTo(0, 0)")
    drawer(pg, True)
    sm = "#ez411Show label:nth-of-type(2) small"
    w_off = pg.evaluate(W1(sm))
    pg.click("#ez41Ch4 .ez45-q")
    pg.wait_for_timeout(250)
    w_on = pg.evaluate(W1(sm))
    ex = pg.get_attribute("#ez41Ch4 .ez45-q", "aria-expanded")
    pg.click("#ez41Ch4 .ez45-q")
    pg.wait_for_timeout(250)
    w_off2 = pg.evaluate(W1(sm))
    check(f"{tag} v4.5 ④ の「？」で、その段の説明（選択肢の説明）がその場に出る・もう一度でたたむ（閉じている間も読み上げには残る）", w_off <= 1 and w_on > 60 and ex == "true" and w_off2 <= 1, f"{w_off}→{w_on}→{w_off2}・{ex}")
    pg.click("#ez45All")
    pg.wait_for_timeout(300)
    allw = pg.evaluate("() => [...document.querySelectorAll('#ez41Dr .ez41-rd small, #ez41Dr .ez41-sw small')].map(s => Math.round(s.getBoundingClientRect().width))")
    allq = pg.evaluate("() => [...document.querySelectorAll('.ez45-q')].map(b => b.getAttribute('aria-expanded'))")
    check(f"{tag} v4.5「説明をすべて出す」で全部の段の説明が出る（{len(allw)} の説明）・段の「？」も開いた印・字は「説明をたたむ」", allw and min(allw) > 20 and all(x == "true" for x in allq)
          and pg.inner_text("#ez45All").strip() == "説明をたたむ" and pg.get_attribute("#ez45All", "aria-pressed") == "true", f"{allw[:6]}・{allq}")
    vis_help = pg.evaluate("() => document.body.innerText")
    pg.click("#ez45All")
    pg.wait_for_timeout(300)
    check(f"{tag} v4.5 もう一度押すと全部たたむ", pg.evaluate(W1(sm)) <= 1 and pg.get_attribute("#ez45All", "aria-pressed") == "false")

    cur1 = pg.evaluate("() => [document.querySelector('#ez411Show .ez45-cur').textContent, document.querySelector('#ez411Show input:checked').closest('label').querySelector('small').textContent.trim()]")
    pg.check("#ez411Show input[value='found']")
    pg.wait_for_timeout(250)
    cur2 = pg.evaluate("() => [document.querySelector('#ez411Show .ez45-cur').textContent, document.querySelector('#ez411Show input:checked').closest('label').querySelector('small').textContent.trim()]")
    pg.check("#ez411Show input[value='fix']")
    pg.wait_for_timeout(250)
    check(f"{tag} v4.5 選択肢は横並びの切り替え・選んだ物の説明が下に 1 行（替えると替わる）", cur1[0] == cur1[1] and cur2[0] == cur2[1] and cur1[0] != cur2[0] and cur1[0], f"{cur1[0][:20]}／{cur2[0][:20]}")
    seg = pg.evaluate("() => { const ls = [...document.querySelectorAll('#ez411Apply label.ez41-rd')].map(l => l.getBoundingClientRect()); return ls.every(r => Math.abs(r.top - ls[0].top) < 2); }")
    check(f"{tag} v4.5 ⑤ 直す範囲の 3 つは 1 行に横に並ぶ（1280×720）", seg)

    drawer(pg, False)
    pg.evaluate("() => window.scrollTo(0, 0)")
    pg.wait_for_timeout(300)
    td = pg.evaluate("""() => { const b = document.querySelector('#ezHead .ez-todo-box'); if (!b) return null; const li = [...b.querySelectorAll('li')].map(x => Math.round(x.getBoundingClientRect().top));
      return {h: Math.round(b.getBoundingClientRect().height), n: li.length, row: li.length > 1 && li[0] === li[1] || new Set(li).size < li.length}; }""")
    check(f"{tag} v4.5 R1「次にすること」の箱は手順を横に流して低く（高さ 100 以下・手順の字は同じ数）", td and td["h"] <= 100 and td["n"] >= 3 and td["row"], str(td))
    tl = pg.evaluate("() => [...document.querySelectorAll('#ezHead .ez41-tile')].map(t => [t.classList.contains('zero'), Math.round(t.getBoundingClientRect().height)])")
    zh, nh = [h for z, h in tl if z], [h for z, h in tl if not z]
    check(f"{tag} v4.5 R7 結果のまとめの 0 か所の札は低いまま（数のある札の高さに伸ばさない）", tl and (not zh or (max(zh) <= 64 and (not nh or max(zh) < min(nh)))), str(tl))
    frag = pg.evaluate("""() => [...document.querySelectorAll('#ez41Bar .ez45-vl')].map(w => { const v = w.querySelector('.ez43-v').getBoundingClientRect(), s = w.querySelector('.ez43-s'), wr = w.getBoundingClientRect();
      if (!s || s.hidden || !s.getClientRects().length) return 'none'; const r = s.getBoundingClientRect(); return r.top >= wr.bottom - 1 ? 'hidden' : (r.width >= 40 ? 'ok' : 'frag:' + Math.round(r.width)); })""")
    check(f"{tag} v4.5 閉じた帯の補いは、出る時は 4 字ぶん以上（「…」だけの切れ端を出さない）", frag and not any(str(x).startswith("frag") for x in frag), str(frag))
    sh = pg.evaluate("() => { const h = document.getElementById('ez41S2'), s = h.querySelector('small'), n = h.querySelector('.ez41-shn'); return s.getBoundingClientRect().top >= n.getBoundingClientRect().bottom - 2; }")
    check(f"{tag} v4.5 R4 本体の見出しの補いは見出しの下の行", sh)
    APY = "() => Math.round(document.getElementById('ezApplyAll').getBoundingClientRect().top - document.getElementById('ez42Band').getBoundingClientRect().top)"
    a0 = pg.evaluate(APY)
    pg.click("#ez41List .ez41-tog[aria-pressed='false'] >> nth=0")
    pg.wait_for_timeout(400)
    ts = pg.evaluate("""() => { const t = document.getElementById('ezToast'); if (t.hidden) return null; const r = t.getBoundingClientRect();
      const hit = [...document.querySelectorAll('#ez42Band button')].filter(b => b.getClientRects().length).filter(b => { const q = b.getBoundingClientRect(); return !(q.bottom <= r.top || q.top >= r.bottom || q.right <= r.left || q.left >= r.right); }).map(b => b.id);
      return {a: Math.round(document.getElementById('ezApplyAll').getBoundingClientRect().top - document.getElementById('ez42Band').getBoundingClientRect().top), hit}; }""")
    check(f"{tag} v4.5 R2 押した後の知らせが出ても、操作の帯の釦は動かない・釦を覆わない", ts and abs(ts["a"] - a0) <= 1 and not ts["hit"], f"{a0}→{ts}")
    pg.click("#ez41List .ez41-tog[aria-pressed='true'] >> nth=0")
    pg.wait_for_timeout(300)
    pg.set_viewport_size({"width": 1024, "height": 600})
    pg.wait_for_timeout(400)
    stk = pg.evaluate("() => [1, 2].map(k => getComputedStyle(document.querySelector('#ez41List .ez41-lt tbody tr td:nth-child(' + k + ')')).position)")
    check(f"{tag} v4.5 R5 狭い画面（1024）では一覧の # と「場所」の列が左に留まる（横に送っても見える）", stk == ["sticky", "sticky"], str(stk))
    pg.set_viewport_size({"width": 1280, "height": 720})

    bad = sorted(set(BANNED.findall(pg.evaluate("() => document.body.innerText") + vis_help)))
    check(f"{tag} v4.5 画面の字に使わない語が無い（説明をすべて出した時も）", not bad, str(bad))

    for lay in ("tabs", "cols"):
        pg.goto(f"{BASE}/?theme=light&ez45lay={lay}")
        pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
        pg.wait_for_timeout(700)
        pg.click("#ezSamples [data-sid='evac2']")
        pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
        pg.wait_for_timeout(500)
        drawer(pg, True)
        nv = pg.evaluate("() => [document.body.dataset.ez45lay, [1,2,3,4,5,6].filter(k => document.getElementById('ez41Col' + k).getClientRects().length).length, getComputedStyle(document.getElementById('ez41Dr')).position]")
        if lay == "tabs":
            pg.click("#ez43Nav [data-col43='4']")
            pg.wait_for_timeout(250)
            t4 = pg.evaluate("() => document.getElementById('ez41Col4').getClientRects().length > 0 && !document.getElementById('ez41Col2').getClientRects().length")
            check(f"{tag} v4.5 形 B（tabs）: 段の札で 1 段ずつ（④ を押すと ④ だけ）・流れの中", nv[0] == "tabs" and nv[1] == 1 and nv[2] != "fixed" and t4, str(nv))
        else:
            check(f"{tag} v4.5 形 C（cols）: 6 列が並ぶ・流れの中", nv[0] == "cols" and nv[1] == 6 and nv[2] != "fixed", str(nv))
    srcs = ((HERE / "ez45.js").read_text(encoding="utf-8") + (HERE / "ez45.css").read_text(encoding="utf-8")) if (HERE / "ez45.js").exists() else ""
    check(f"{tag} v4.5 直しの層（ez45.js・ez45.css）の字に使わない語・本物の口・home の絶対 path・7 桁以上の数字が無い",
          not BANNED.search(srcs) and "11434" not in srcs and "/Users/" not in srcs and not _re.search(r"\d{7,}", srcs))
    idx = (HERE / "index.html").read_text(encoding="utf-8")
    check(f"{tag} v4.5 index に直しの層が 1 つずつ入っている（ez45css・ez45js）", idx.count("/* ez45css */") == 1 and idx.count('<script id="ez45js">') == 1)
    check(f"{tag} v4.5 JS の誤り 0", not errs, "; ".join(errs[:3]))

INV46_DUMP = r"""(roots) => {
  const N = s => (s || '').replace(/\s+/g, ' ').trim();
  const R = roots.map(s => document.querySelector(s)).filter(Boolean);
  const all = sel => [...new Set(R.flatMap(r => [...r.querySelectorAll(sel)]))];
  const items = [];
  for (const r of all('input[type=radio]')) { const l = r.closest('label'), fs = r.closest('fieldset');
    items.push({key: 'radio:' + r.name + '=' + r.value, kind: 'radio', group: fs && fs.querySelector('legend') ? N(fs.querySelector('legend').textContent) : '',
      label: l ? N((l.querySelector('b') || l).textContent) : '', desc: l && l.querySelector('small') ? N(l.querySelector('small').textContent) : '', default: r.checked}); }
  for (const c of all('input[type=checkbox]')) { const l = c.closest('label'); let lab = '';
    if (l) { const k = l.cloneNode(true); k.querySelectorAll('small, input, .ez-cdesc, .ez-cmodel, .ez-ctag, .ez-cwhy').forEach(x => x.remove()); lab = N(k.textContent); }
    items.push({key: 'check:' + (c.id || c.dataset.cid || (c.name ? c.name + '=' + c.value : '')), kind: 'check', label: lab, desc: l && l.querySelector('small') ? N(l.querySelector('small').textContent) : '', default: c.checked, disabled: c.disabled}); }
  for (const b of all('button')) { const d = b.dataset;
    const k = b.id || (d.sid ? 'sid=' + d.sid : '') || (d.col43 ? 'col43=' + d.col43 : '') || (d.go41 ? 'go41=' + d.go41 : '') || (d.fold ? 'fold=' + d.fold : '') || (d.q45 ? 'q45=' + d.q45 : '')
      || (d.ezone ? 'ezone=' + d.ezone : '') || (d.tab ? 'tab=' + d.tab : '') || (d.sortr ? 'sortr=' + d.sortr : '') || (d.sortk ? 'sortk=' + d.sortk : '') || (d.side ? 'side=' + d.side : '') || N(b.textContent).slice(0, 30);
    items.push({key: 'button:' + k, kind: 'button', text: N(b.textContent)}); }
  for (const e of all('select, input[type=file], input[type=text], input[type=number]')) items.push({key: 'input:' + (e.id || e.name), kind: 'input',
    options: e.tagName === 'SELECT' ? [...e.options].map(o => N(o.textContent)) : [], default: e.tagName === 'SELECT' ? N((e.selectedOptions[0] || {}).textContent) : ''});
  const texts = new Set();
  for (const r of R) { const tw = document.createTreeWalker(r, NodeFilter.SHOW_TEXT);
    for (let t = tw.nextNode(); t; t = tw.nextNode()) { if (t.parentElement && t.parentElement.closest('script, style')) continue; const s = N(t.nodeValue); if (s) texts.add(s); } }
  return {items: [...new Map(items.map(i => [i.key, i])).values()], texts: [...texts], blob: R.map(r => N(r.textContent)).join(' | ')};
}"""
INV48_DUMP = r"""(roots) => {
  const N = s => (s || '').replace(/\s+/g, ' ').trim();
  const vis = e => { if (!e || !e.getClientRects().length || e.closest('[hidden]')) return false; const s = getComputedStyle(e); if (s.visibility === 'hidden' || s.display === 'none' || parseFloat(s.opacity) === 0) return false;
    const d = e.closest('details:not([open])'); if (d) { const sm = d.querySelector(':scope > summary'); if (!(sm && sm.contains(e))) return false; } return true; };
  const R = roots.map(s => document.querySelector(s)).filter(Boolean);
  const all = sel => [...new Set(R.flatMap(r => [...r.querySelectorAll(sel)]))];
  const labOf = e => e.closest('label') || (e.id ? document.querySelector('label[for="' + CSS.escape(e.id) + '"]') : null);
  const seen = e => vis(e) || (labOf(e) && vis(labOf(e)));
  const pxR = r => [...document.querySelectorAll('[data-s48][data-v]')].some(b => vis(b) && (() => { try { return document.querySelector('#' + b.dataset.s48 + ' input[value="' + CSS.escape(b.dataset.v) + '"]') === r; } catch (x) { return false; } })());
  const pxC = c => [...document.querySelectorAll('[data-sw48]')].some(b => vis(b) && c.id && b.dataset.sw48 === c.id);
  const fileOk = () => [...document.querySelectorAll('button, label, [role=button]')].some(b => vis(b) && /ファイルを選ぶ/.test(b.textContent || ''));
  const items = [];
  for (const r of all('input[type=radio]')) { const l = r.closest('label'), fs = r.closest('fieldset');
    items.push({key: 'radio:' + r.name + '=' + r.value, kind: 'radio', group: fs && fs.querySelector('legend') ? N(fs.querySelector('legend').textContent) : '',
      label: l ? N((l.querySelector('b') || l).textContent) : '', desc: l && l.querySelector('small') ? N(l.querySelector('small').textContent) : '', default: r.checked, shown: seen(r) || pxR(r)}); }
  for (const c of all('input[type=checkbox]')) { const l = c.closest('label'); let lab = '';
    if (l) { const k = l.cloneNode(true); k.querySelectorAll('small, input, .ez-cdesc, .ez-cmodel, .ez-ctag, .ez-cwhy').forEach(x => x.remove()); lab = N(k.textContent); }
    items.push({key: 'check:' + (c.id || c.dataset.cid || (c.name ? c.name + '=' + c.value : '')), kind: 'check', label: lab, desc: l && l.querySelector('small') ? N(l.querySelector('small').textContent) : '', default: c.checked, disabled: c.disabled, shown: seen(c) || pxC(c)}); }
  for (const b of all('button')) { const d = b.dataset;
    const k = b.id || (d.sid ? 'sid=' + d.sid : '') || (d.col43 ? 'col43=' + d.col43 : '') || (d.go41 ? 'go41=' + d.go41 : '') || (d.fold ? 'fold=' + d.fold : '') || (d.q45 ? 'q45=' + d.q45 : '')
      || (d.ezone ? 'ezone=' + d.ezone : '') || (d.tab ? 'tab=' + d.tab : '') || (d.sortr ? 'sortr=' + d.sortr : '') || (d.sortk ? 'sortk=' + d.sortk : '') || (d.side ? 'side=' + d.side : '') || N(b.textContent).slice(0, 30);
    items.push({key: 'button:' + k, kind: 'button', text: N(b.textContent), shown: vis(b)}); }
  for (const e of all('select, input[type=file], input[type=text], input[type=number]')) items.push({key: 'input:' + (e.id || e.name), kind: 'input',
    options: e.tagName === 'SELECT' ? [...e.options].map(o => N(o.textContent)) : [], default: e.tagName === 'SELECT' ? N((e.selectedOptions[0] || {}).textContent) : '', shown: seen(e) || (e.type === 'file' && fileOk())});
  const texts = new Set(), parts = [], tips = [];
  for (const r of R) { let acc = ''; const tw = document.createTreeWalker(r, NodeFilter.SHOW_TEXT);
    for (let t = tw.nextNode(); t; t = tw.nextNode()) { const el = t.parentElement; if (!el || el.closest('script, style') || !vis(el)) continue; acc += t.nodeValue; const s = N(t.nodeValue); if (s) texts.add(s); }
    parts.push(N(acc));
    for (const e of [r, ...r.querySelectorAll('[data-tip48]')]) { if (e.dataset && e.dataset.tip48 && vis(e)) { tips.push(N(e.dataset.tip48)); e.dataset.tip48.split('\n').forEach(x => { if (N(x)) texts.add(N(x)); }); } } }
  return {items: [...new Map(items.map(i => [i.key, i])).values()], texts: [...texts], blob: parts.join(' | ') + ' | ' + [...new Set(tips)].join(' | ')};
}"""

INV46_ROOTS = {"settings": ["#ez41Dr", "#ez43Next", "#ez41Tg"], "body": ["#ez4", "#ez5", "#ezSide"], "closed": ["#ez41Empty", "#ezSideCard"], "demo": ["#ezDemo"]}

INV46_REWORD = {
    "決まりに合う値（直しの案）が出ています。見比べて、よければ一覧の「直す」を押します。": "決まりに合う値（直しの案）が出ている所です。",
    "上の帯を開き、下の帯の「点検を始める」を押してください（目安 約 # 分）。結果は、この場所に出ます。":
        "「点検を始める」を押すと始まります（目安 約 # 分）。結果は、この場所に出ます。確かめ方などを見る・変える時は「設定と手順を開く」を押します。",
}

def inv46_tt(t):
    t = INV46_REWORD.get(t, t)
    return "研究での呼び名: " + t[6:] if t.startswith("研究の札: ") else t

_O48 = HERE / "tests" / "OLD48-MAP.json"
OLD48 = json.loads(_O48.read_text(encoding="utf-8")) if _O48.exists() else []

def old48(t, scene):
    for p in OLD48:
        if p["old"] in t and (not p.get("in") or any(scene == x or scene.startswith(x + ".") for x in p["in"])):
            t = t.replace(p["old"], p["new"])
    return t

def flow_v46(pg, tag):
    ""
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    pg.on("console", lambda m: errs.append("console: " + m.text[:200]) if m.type == "error" else None)
    BANNED = _re.compile(r"有意|差がある|上回|筆者|行っていない|同等|並んだ|" + OTHER_SETS)
    D46 = lambda s: _re.sub(r"\d+", "#", s)
    inv = json.loads((HERE / "tests" / "INVENTORY-v45.json").read_text(encoding="utf-8"))
    got = {"settings": {}, "body": {}}
    dump = lambda roots: pg.evaluate(INV46_DUMP, roots)

    def opened(v):
        drawer(pg, v)
        pg.wait_for_timeout(250)

    pg.set_viewport_size({"width": 1280, "height": 720})
    pg.goto(f"{BASE}/?theme=light")
    pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
    pg.wait_for_timeout(800)
    check(f"{tag} v4.6 直しの層が入っている（ez46css・ez46js・EZ46.v）", pg.evaluate("() => !!document.getElementById('ez46js') && window.EZ46 && window.EZ46.v === '4.6' && [...document.styleSheets].some(s => { try { return [...s.cssRules].some(r => r.cssText.includes('ez46-')); } catch (e) { return false; } })"))
    srcs = pg.evaluate("() => { const j = document.getElementById('ez46js').textContent; const s = [...document.querySelectorAll('style')].map(x => x.textContent).join('\\n'), i = s.indexOf('/* ez46css */'); return i < 0 ? '' : j + s.slice(i); }")
    check(f"{tag} v4.6 直しの層（ez46.css・ez46.js）の字に使わない語・本物の口・home の絶対 path・7 桁以上の数字が無い",
          srcs and not BANNED.search(srcs) and "11434" not in srcs and "/Users/" not in srcs and not _re.search(r"\d{7,}", srcs), str(len(srcs)))
    opened(True)
    got["settings"]["start"] = dump(INV46_ROOTS["settings"])
    pg.click("#ezSamples [data-sid='evac2']")
    pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
    pg.wait_for_timeout(700)
    opened(True)
    got["settings"]["plan"] = dump(INV46_ROOTS["settings"])
    nw = pg.evaluate("() => { const s = document.querySelector('#ezPlanCard dl.ez-pl dd .ez46-nw'); return s ? [s.textContent, getComputedStyle(s).whiteSpace] : null; }")
    check(f"{tag} v4.6 #17 ② の「始める前の確かめ」の行の数（（N 行））は途中で折らない", nw and _re.match(r"^（[\d,]+ 行）$", nw[0]) and nw[1] == "nowrap", str(nw))

    opened(False)
    got["body"]["closed"] = dump(INV46_ROOTS["closed"])
    e6 = pg.evaluate("""() => { const g = document.getElementById('ez46Go'), o = document.getElementById('ez41EmpGo'), go = document.getElementById('ezGo');
      const pri = [...document.querySelectorAll('#v-easy .ez-btn.pri')].filter(b => b.getClientRects().length && !b.closest('[hidden]') && !b.closest('#ez41Dr')).map(b => b.id);
      return {g: !!g && !!g.getClientRects().length && g.classList.contains('pri') && g.textContent === go.textContent.trim(), o: !!o && !!o.getClientRects().length && !o.classList.contains('pri'), pri,
              p: document.querySelector('#ez41Empty p').textContent}; }""")
    check(f"{tag} v4.6 #6 閉じた本体の案内（表を選んだ後）に「点検を始める」（主の釦は 1 つ・下の帯の釦と同じ字）・「設定と手順を開く」は副",
          e6["g"] and e6["o"] and e6["pri"] == ["ez46Go"] and "「点検を始める」を押すと始まります" in e6["p"] and "上の帯を開き" not in e6["p"], str(e6))

    opened(True)
    pg.click("#ezChangeConds")
    pg.wait_for_selector("#ezConds:not([hidden])", timeout=15000)
    pg.wait_for_timeout(500)
    got["settings"]["conds"] = dump(INV46_ROOTS["settings"])
    l7 = pg.evaluate("() => [document.getElementById('ezGo').disabled, document.getElementById('ez46GoNote').getClientRects().length > 0, document.getElementById('ez46GoNote').textContent]")

    t21 = pg.evaluate("""() => { const ts = [...document.querySelectorAll('#ezConds .ez-ctag')];
      return {n: ts.length, vis: ts.filter(t => t.getBoundingClientRect().width > 2).length, name: ts.every(t => t.textContent.startsWith('研究での呼び名: ')),
              title: [...document.querySelectorAll('#ezCondList label.ez-ccard')].every(l => l.title.startsWith('研究での呼び名: ')), old: document.getElementById('v-easy').textContent.includes('研究の札')}; }""")
    check(f"{tag} v4.6 #21 確かめ方の選び: 研究での呼び名は見えない（{t21['n']} 枚・見える {t21['vis']}）・字は「研究での呼び名: 」・札の title にも・「研究の札」の字は無い",
          t21["n"] == 6 and t21["vis"] == 0 and t21["name"] and t21["title"] and not t21["old"], str(t21))
    pg.click("#ez45All")
    pg.wait_for_timeout(300)
    v21 = pg.evaluate("() => [...document.querySelectorAll('#ezConds .ez-ctag')].filter(t => t.getBoundingClientRect().width > 20).length")
    check(f"{tag} v4.6 #21 「？ 説明をすべて出す」で、確かめ方の選びの研究での呼び名が出る（{v21}／6）", v21 == 6)
    pg.click("#ez45All")
    pg.wait_for_timeout(300)
    check(f"{tag} v4.6 #7 確かめ方の選びの間は、下の帯の「点検を始める」は押せない・訳の 1 行が出る", l7[0] and l7[1] and "これで決める" in l7[2], str(l7))
    pg.click("#ezCondsCancel")
    pg.wait_for_timeout(400)
    l7b = pg.evaluate("() => [document.getElementById('ezGo').disabled, document.getElementById('ez46GoNote').getClientRects().length > 0]")
    check(f"{tag} v4.6 #7 選びをやめると、実行の釦は押せる・訳の 1 行は消える", l7b == [False, False], str(l7b))

    opened(False)
    pg.click("#ez46Go")
    pg.wait_for_timeout(900)
    run6 = pg.evaluate("() => [!document.getElementById('ez41Run').hidden, document.getElementById('ez41Tg').getAttribute('aria-expanded')]")
    check(f"{tag} v4.6 #6 本体の「点検を始める」で、閉じたまま点検が始まる（本体に進み）", run6 == [True, "false"], str(run6))
    rk = pg.inner_text("#ez41RunK")
    check(f"{tag} v4.6 #19 点検の進みの字に「0 つが済み」を出さない（まだの時は「まだ済んでいません」）", "0 つが済み" not in rk and ("まだ済んでいません" in rk or _re.search(r"つのうち [1-9]\d* つが済み", rk)), rk.replace("\n", " "))
    wait_results(pg)
    pg.wait_for_timeout(700)
    opened(True)
    got["settings"]["result"] = dump(INV46_ROOTS["settings"])
    opened(False)
    got["body"]["body"] = dump(INV46_ROOTS["body"])

    t8 = pg.evaluate("() => [document.querySelector('#ezHead .ez41-tile.fx .ez41-tm').textContent, document.querySelector('#ezHead').textContent.includes('見比べて、よければ直します'), document.querySelector('#ezHead .ez-todo-box').textContent.includes('見比べる')]")
    check(f"{tag} v4.6 #8 「直す案がある所」の札の説明は 1 文（「見比べて、よければ」は上の 1 行と「次にすること」に残る）", t8[0] == "決まりに合う値（直しの案）が出ている所です。" and t8[1] and t8[2], str(t8))

    m11 = pg.evaluate("() => { const ms = [...document.querySelectorAll('mark.ez-mdel')]; const sh = ms.filter(m => [...m.textContent.trim()].length <= 2); return [ms.length, sh.length, sh.every(m => m.classList.contains('ez46-short') && !getComputedStyle(m).textDecorationLine.includes('line-through')), ms.filter(m => [...m.textContent.trim()].length > 2 && m.closest('#ezSideCard, #ezGd')).every(m => getComputedStyle(m).textDecorationLine.includes('line-through'))]; }")
    check(f"{tag} v4.6 #11 1〜2 字の「今の値」の印は取り消し線でなく下の線（{m11[1]}／{m11[0]}）・長い印は右の札と表の中で取り消し線のまま", m11[1] >= 1 and m11[2] and m11[3], str(m11))

    nf = pg.evaluate("() => ez42Fix().nf")
    pg.click("#ez41List tr .ez41-tog[aria-pressed='false'] >> nth=0")
    pg.wait_for_timeout(400)
    t1 = pg.inner_text("#ezToastT")
    check(f"{tag} v4.6 #22 1 か所を直した知らせは「今回 1 か所」と表の全部の数", t1 == "直しました（今回 1 か所）。いま表に入っている直しは 1 か所です。", t1)
    pg.click("#ezApplyAll")
    pg.wait_for_timeout(500)
    ta = pg.inner_text("#ezToastT")
    live = pg.evaluate("() => document.getElementById('ezLive').textContent")
    want = f"全部直しました（{nf} か所。前に直した 1 か所に、今回 {nf - 1} か所を足しました）。いま表に入っている直しは {nf} か所です。"
    check(f"{tag} v4.6 #22「全部直す」の知らせの数は実際の数（全部 {nf}・前に 1・今回 {nf - 1}・表の全部 {nf}）・読み上げも同じ", ta == want and live == want, f"{ta}／{live}")
    pg.click("#ezUndo")
    pg.wait_for_timeout(400)
    tu = pg.inner_text("#ezToastT")
    check(f"{tag} v4.6 #22 「1 つ前に戻す」の知らせも「今回 N か所」", tu == f"1 つ前に戻しました（今回 {nf - 1} か所）。いま表に入っている直しは 1 か所です。", tu)

    opened(True)
    compare3(pg, ("r", "rp"))
    pg.click("#ezCondsOk")
    pg.wait_for_timeout(300)
    pg.click("#ezGo")
    pg.wait_for_timeout(1200)
    pg.wait_for_selector("#ezCmp:not([hidden])", timeout=240000)
    pg.wait_for_timeout(900)
    opened(False)
    got["body"]["cmp"] = dump(INV46_ROOTS["body"])
    c2 = pg.evaluate("""() => { const z = document.getElementById('ez4'), c = document.getElementById('ezCmp'), s1 = document.getElementById('ez41S1'), kids = [...z.children];
      const on = [...c.querySelectorAll('.ez-cc.ez46-on')], arm = s1.querySelector('.ez46-arm');
      return {order: kids.indexOf(c) < kids.indexOf(s1) && kids.indexOf(c) < kids.indexOf(document.getElementById('ezHead')), top: Math.round(c.getBoundingClientRect().top + scrollY), H: innerHeight,
              on: on.length, onId: on[0] ? on[0].querySelector('[data-ezone]').dataset.ezone : '', arm: EZ.armId, armT: arm ? arm.textContent : '', badge: on[0] ? !!on[0].querySelector('.ez46-now') : false,
              head: !!c.querySelector('.ez-cmp-h .ez41-shn')}; }""")
    check(f"{tag} v4.6 #2 比べた結果は ④ の最初（下のまとめの前）・頁の頭から {c2['top']}px（1280×720 の最初の画面の中）・見出しは段の見出しの形",
          c2["order"] and c2["top"] < c2["H"] - 200 and c2["head"], str(c2))
    check(f"{tag} v4.6 #3 いま下に出ている方法の札は 1 枚だけ印（「いま下に出ています」）・下のまとめの見出しに方法の名", c2["on"] == 1 and c2["onId"] == c2["arm"] and c2["badge"] and "方法 1「" in c2["armT"] and "の結果です" in c2["armT"], str(c2))
    order12 = pg.evaluate("() => [...document.querySelectorAll('#ezCmp .ez-cc')].every(cc => { const k = [...cc.children], t = cc.querySelector('.ez-ctag'), b = cc.querySelector('.ez-cc-big'), n = cc.querySelector('[data-ezone]'); return t && b && n && k.indexOf(t) > k.indexOf(b) && k.indexOf(t) < k.indexOf(n) && t.textContent.startsWith('研究での呼び名: '); })")
    check(f"{tag} v4.6 #12 比べの札の研究での呼び名は、大事な数（直すところ N か所）の後・釦の前", order12)
    for w, h in ((1600, 1000), (1280, 720), (1024, 600)):
        pg.set_viewport_size({"width": w, "height": h})
        pg.wait_for_timeout(500)
        c1 = pg.evaluate("""() => { const t = document.querySelector('#ezCmp .ez-ctbl'), s = t.parentElement; const ths = [...t.querySelectorAll('thead th')].map(x => Math.round(x.getBoundingClientRect().width));
          const fs = parseFloat(getComputedStyle(t.querySelector('tbody td')).fontSize);
          const lines = [...t.querySelectorAll('tbody td .ez-tag')].map(e => Math.round(e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight)));
          return {min: Math.min(...ths), fs, fit: s.scrollWidth <= s.clientWidth + 1, tall: s.scrollHeight <= s.clientHeight + 1, maxLines: Math.max(...lines), ths}; }""")
        check(f"{tag} v4.6 #1 {w}×{h} 比べの表: 列は 4 字より細くならない（いちばん細い {c1['min']}px）・枠の高さで切らない・横に送らない・札の字は 2 行まで",
              c1["min"] >= 4 * c1["fs"] and c1["tall"] and c1["fit"] and c1["maxLines"] <= 2, str(c1))
        cards = pg.evaluate("""() => { const cs = [...document.querySelectorAll('#ezCmp .ez-cc')].map(c => c.getBoundingClientRect()); return {n: cs.length, rows: new Set(cs.map(r => Math.round(r.top))).size, minW: Math.round(Math.min(...cs.map(r => r.width)))}; }""")
        check(f"{tag} v4.6 #1 {w}×{h} 比べの札: 1200 以上は横に並べる・未満は横長の札を縦に（札の幅 {cards['minW']}px）",
              (w >= 1200 and cards["rows"] == 1) or (w < 1200 and cards["rows"] == cards["n"] and cards["minW"] >= 500), str(cards))
    pg.set_viewport_size({"width": 1280, "height": 720})
    pg.wait_for_timeout(400)

    opened(True); pg.uncheck("#ez411Split"); pg.wait_for_timeout(300); opened(False)
    sp0 = pg.evaluate("() => [document.getElementById('ezCmp').getClientRects().length, !!document.querySelector('#ez41S1 .ez46-arm')]")
    opened(True); pg.check("#ez411Split"); pg.wait_for_timeout(300); opened(False)
    sp1 = pg.evaluate("() => [document.getElementById('ezCmp').getClientRects().length > 0, !!document.querySelector('#ez41S1 .ez46-arm')]")
    check(f"{tag} v4.6 #2 「確かめ方ごとに分けて見せる」を外すと、札も下のまとめの「方法 N の結果です」も出さない・入れ直すと戻る", sp0 == [0, False] and sp1 == [True, True], f"{sp0}・{sp1}")

    b2 = pg.locator("#ezCmp .ez-cc >> nth=1").locator("[data-ezone]")
    id2 = b2.get_attribute("data-ezone")
    b2.click()
    pg.wait_for_timeout(1100)
    c3 = pg.evaluate("""() => { const s1 = document.getElementById('ez41S1').getBoundingClientRect(), bar = document.getElementById('ez41Bar').getBoundingClientRect(), on = document.querySelector('#ezCmp .ez-cc.ez46-on [data-ezone]');
      return {arm: EZ.armId, on: on ? on.dataset.ezone : '', s1: Math.round(s1.top), bar: Math.round(bar.bottom), H: innerHeight, t: document.getElementById('ezToastT').textContent, vis: !document.getElementById('ezToast').hidden,
              armT: (document.querySelector('#ez41S1 .ez46-arm') || {}).textContent || ''}; }""")
    check(f"{tag} v4.6 #3 2 つ目の札の「この方法の直しの案を見る」: その方法に替わり、下のまとめを帯のすぐ下に見せ、知らせが出る",
          c3["arm"] == id2 and c3["on"] == id2 and c3["bar"] - 2 <= c3["s1"] <= c3["bar"] + 60 and c3["vis"] and "方法 2「" in c3["t"] and "方法 2「" in c3["armT"], str(c3))

    for w, h, need in ((1280, 720, 300), (1024, 600, 210)):
        pg.set_viewport_size({"width": w, "height": h})
        pg.wait_for_timeout(500)
        s4 = pg.evaluate("""() => { const c = document.getElementById('ezSideCard'), b = id => document.getElementById(id).getBoundingClientRect(), band = b('ez42Band');
          const vis = [...c.querySelectorAll('.ez-dl, .ez-dblk, .ez-side-where')].filter(e => { const r = e.getBoundingClientRect(), cr = c.getBoundingClientRect(); return r.height && r.bottom <= cr.bottom + 1; }).length;
          return {ch: Math.round(c.clientHeight), row: Math.round(b('ezUndo').top) === Math.round(b('ezClearAll').top) && Math.round(b('ezRedo').top) === Math.round(b('ezClearAll').top), bandIn: band.bottom <= innerHeight + 1, vis}; }""")
        check(f"{tag} v4.6 #4 {w}×{h} 右の「選んだ所のわけ」の札の高さ {s4['ch']}px（{need} 以上）・「戻す」「やり直す」「全部取り消す」は 1 行・操作の帯は画面の中",
              s4["ch"] >= need and s4["row"] and s4["bandIn"], str(s4))

    l10 = pg.evaluate("() => { const w = document.getElementById('ez41List'); return [w.scrollWidth <= w.clientWidth + 1, [...w.querySelectorAll('.ez46-col')].filter(s => s.getClientRects().length).length, w.querySelectorAll('tbody tr[data-row]').length]; }")
    check(f"{tag} v4.6 #10 1024×600 の一覧は横に送らずに収まる・「列: …」が「場所」の下に全部の行（{l10[1]}／{l10[2]}）", l10[0] and l10[1] == l10[2] and l10[2] > 0, str(l10))

    t9 = pg.evaluate("() => { const o = document.querySelector('#ez41Tg .ez45-open'), l = document.querySelector('#ez41Tg .ez41-tgl'); const r = o.getBoundingClientRect(), lr = l.getBoundingClientRect(); return [Math.round(r.height), parseFloat(getComputedStyle(o).fontSize), o.scrollWidth <= lr.width + 1]; }")
    check(f"{tag} v4.6 #9 1024×600 の頭の開閉の釦「設定と手順を開く ▼」は 1 行（高さ {t9[0]}px）・釦の幅の中", t9[0] <= t9[1] * 1.8 and t9[2], str(t9))

    for w, h in ((1600, 1000), (1280, 720), (1024, 600)):
        pg.set_viewport_size({"width": w, "height": h})
        pg.wait_for_timeout(400)
        s16 = pg.evaluate("""() => [...document.querySelectorAll('#ez41Bar .ez45-vl .ez43-s')].filter(s => { if (!s.textContent.trim() || !s.getClientRects().length) return false; const v = s.parentElement.getBoundingClientRect(), r = s.getBoundingClientRect();
          return r.top < v.bottom - 2 && r.width > 0; }).map(s => [s.scrollWidth <= s.clientWidth + 1 && s.getBoundingClientRect().right <= s.parentElement.getBoundingClientRect().right + 1, s.textContent.slice(0, 12)])""")
        check(f"{tag} v4.6 #16 {w}×{h} 頭の帯の段の補いは、出す時は全部（切れて出す物 {sum(1 for x in s16 if not x[0])}／出している {len(s16)}）", all(x[0] for x in s16), str(s16))

    for w, h in ((1280, 720), (1024, 600)):
        pg.set_viewport_size({"width": w, "height": h})
        pg.wait_for_timeout(300)
        pg.click("#ezDemoBtn")
        pg.wait_for_selector("#ezDemo[open]", timeout=15000)
        pg.wait_for_timeout(700)
        if pg.get_attribute("#ezTab-run", "aria-selected") != "true":
            pg.click("#ezTab-run"); pg.wait_for_timeout(400)
        if w == 1280:
            got["body"]["dmrun"] = dump(INV46_ROOTS["demo"])
        d5 = pg.evaluate("""() => { const g = document.getElementById('ezDmGo'), p = document.getElementById('ezPane-run'), r = g.getBoundingClientRect(), pr = p.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
          const e = document.elementFromPoint(x, y), lh = parseFloat(getComputedStyle(g).lineHeight) || parseFloat(getComputedStyle(g).fontSize) * 1.4;
          const sp = [...p.querySelectorAll('.ez-dm-c')].filter(l => { const f = l.closest('fieldset').getBoundingClientRect(); return [...l.querySelectorAll('b, small')].some(t => t.getBoundingClientRect().right > f.right + 1); }).length;
          const ins = [...p.querySelectorAll('.ez-dm-c input')].map(i => Math.round(i.getBoundingClientRect().width));
          return {inView: r.top >= pr.top && r.bottom <= pr.bottom + 1 && !!(e && g.contains(e)), oneLine: r.height < lh * 2 + 16, foot: getComputedStyle(document.getElementById('ezDemoFoot')).display, note: !document.getElementById('ez42DmFake').hidden, spill: sp, boxes: [...new Set(ins)]}; }""")
        check(f"{tag} v4.6 #5 {w}×{h} デモの窓「まとめて走らせる」: 実行の釦は送らずに見えて押せる・字は 1 行（#18）", d5["inView"] and d5["oneLine"], str(d5))
        check(f"{tag} v4.6 #13・#14 {w}×{h} デモの窓: 札の字は枠の中（はみ出し {d5['spill']}）・入り切りの四角は同じ大きさ・「試しの接続」の知らせは 1 か所",
              d5["spill"] == 0 and len(d5["boxes"]) == 1 and (not d5["note"] or d5["foot"] == "none"), str(d5))
        if w == 1280:
            pg.click("#ezDmGo")
            pg.wait_for_selector("#ezPane-diff:not([hidden])", timeout=480000)
            pg.wait_for_timeout(900)
            got["body"]["dmdiff"] = dump(INV46_ROOTS["demo"])
            d15 = pg.evaluate("() => [...document.querySelectorAll('#ezPane-diff .ez-dm-sc')].map(s => [getComputedStyle(s).maxHeight, s.scrollHeight <= s.clientHeight + 1])")
            check(f"{tag} v4.6 #15 デモの窓「結果の違い」の表は枠の高さで切らない（窓の中の送りの 1 つ）", d15 and all(x[0] == "none" and x[1] for x in d15), str(d15))
            pg.click("#ezTab-rank")
            pg.wait_for_timeout(900)
            got["body"]["dmrank"] = dump(INV46_ROOTS["demo"])
            f14 = pg.evaluate("() => [document.getElementById('ezDemo').dataset.ez46tab, getComputedStyle(document.getElementById('ezDemoFoot')).display, document.getElementById('ezDemoFoot').textContent.length > 0]")
            check(f"{tag} v4.6 #14 ほかの札（精度の順位）では下の帯の「試しの接続」の字が出る", f14[0] == "rank" and f14[1] != "none" and f14[2], str(f14))
        pg.click("#ezDemoClose")
        pg.wait_for_timeout(400)

    miss_items, bad_def, miss_txt, n_items, n_txt = [], [], [], 0, 0
    for part in ("settings", "body"):
        for st, old in inv[part].items():
            new = got[part].get(st)
            if new is None:
                miss_items.append(f"{part}.{st}: 場面を取れなかった")
                continue
            nk = {it["key"]: it for it in new["items"]}
            blob = D46(new["blob"])
            for it in old["items"]:
                n_items += 1
                k = it["key"]
                if k == "button:ez41Close" and pg.locator("#ez41Tg #ez41Close").count():
                    continue
                if k not in nk:
                    miss_items.append(f"{st}:{k}")
                    continue
                n = nk[k]
                if it["kind"] in ("radio", "check"):
                    if D46(it["label"]) != D46(n["label"]) or D46(it["desc"]) != D46(n["desc"]) or (st in ("start", "plan", "dmrun") and it["default"] != n["default"]):
                        bad_def.append(f"{st}:{k}")
                if it["kind"] == "input" and it.get("options") is not None and [D46(o) for o in n.get("options", [])] != it.get("options", []):
                    bad_def.append(f"{st}:{k}（選択肢）")
            for t in old["texts"]:
                n_txt += 1
                if D46(inv46_tt(t)) not in blob:
                    miss_txt.append(f"{st}:{t[:28]}")
    check(f"{tag} v4.6 情報量: v4.5 の項目（選択肢・入り切り・釦・入力）が 10 の場面で全部ある（{n_items - len(miss_items)}／{n_items}）・札・説明・既定値・選択肢も同じ（違い {len(bad_def)}）",
          not miss_items and not bad_def, f"無い {miss_items[:6]}・違い {bad_def[:6]}")
    check(f"{tag} v4.6 情報量: v4.5 の字が 10 の場面で全部ある（{n_txt - len(miss_txt)}／{n_txt}・言い換え {len(INV46_REWORD)}＋研究の札の名）", not miss_txt, str(miss_txt[:6]))
    print(f"INFO {tag} 情報量の数: v4.5 の一覧 設定 {inv['counts']['settings']['items']} 項目・字 {inv['counts']['settings']['texts']}／本体とデモの窓 {inv['counts']['body']['items']} 項目・字 {inv['counts']['body']['texts']}"
          f"／場面ごとに照らした項目 {n_items}・字 {n_txt}", flush=True)
    vt = pg.evaluate("() => document.getElementById('v-easy').innerText")
    hits = sorted({m.group(0) for m in BANNED.finditer(vt)})
    check(f"{tag} v4.6 画面に使わない語が無い（v4.5 の守りの語）", not hits, str(hits))
    check(f"{tag} v4.6 JS の誤り 0", not errs, "; ".join(errs[:3]))

def flow_keys(pg, tag):
    ""
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    pg.set_viewport_size({"width": 1280, "height": 900})
    pg.goto(f"{BASE}/?theme=light")
    pg.wait_for_selector("#v-easy:not([hidden])", timeout=15000)
    pg.wait_for_timeout(800)
    pg.focus("#ezSamples [data-sid='evac']")
    pg.keyboard.press("Enter")
    pg.wait_for_selector("#ez2:not([hidden])", timeout=15000)
    pg.wait_for_timeout(500)
    check(f"{tag} 見本を Enter で選ぶと、焦点は「確かめる」", pg.evaluate("() => document.activeElement.id") == "ezGo")
    pg.keyboard.press("Enter")
    wait_results(pg)
    check(f"{tag} 終わると焦点は ④ の見出し", pg.evaluate("() => document.activeElement.id") == "ez4h")
    got = False
    for _ in range(60):
        pg.keyboard.press("Tab")
        if pg.evaluate("() => document.activeElement.classList.contains('ez41-tog')"):
            got = True
            break
    check(f"{tag} v3.9 Tab で「この行を直す」に届く", got)
    if got:
        kr = pg.evaluate("() => document.activeElement.dataset.i != null ? 1 : 0")
        pg.keyboard.press("Space")
        pg.wait_for_timeout(300)
        check(f"{tag} v3.9 Space でその行を直す・焦点は同じ行の「元に戻す」", kr >= 1 and pg.locator("#ezDiff td.chg").count() == kr and pg.evaluate("() => document.activeElement.textContent") == "取り消す",
              f"{kr}・{pg.evaluate('() => document.activeElement.textContent')}")
        pg.keyboard.press("Meta+z" if sys.platform == "darwin" else "Control+z")
        pg.wait_for_timeout(300)
        check(f"{tag} ⌘／Ctrl＋Z で元に戻す", pg.locator("#ezDiff td.chg").count() == 0)
    outline = pg.evaluate("() => { const b = document.querySelector('#ezApplyAll'); b.focus(); return getComputedStyle(b).outlineStyle }")
    check(f"{tag} 焦点の印が見える", outline not in ("none", ""), outline)
    check(f"{tag} JS の誤り 0", not errs, "; ".join(errs[:3]))

STAFF_JARGON = _re.compile(r"モデル|確かめ方|研究|R→L|L3P|Sonnet|F1|段階|ハーネス|L／U|迷うところ|決まり →|本体")
BANNED47 = _re.compile(r"有意|差がある|上回|筆者|行っていない|同等|並んだ")
STAFF_TXT = """() => ['ez47Bar', 'ez47Main', 'ez47Rev', 'ez47RunL'].map(id => { const e = document.getElementById(id); if (!e || !e.getClientRects().length) return '';
  const c = e.cloneNode(true); c.querySelectorAll('details:not([open]) > :not(summary), .ez47-raw, [hidden]').forEach(x => x.remove()); return c.innerText; }).join('\\n')"""
VIS47 = """(sel) => { const e = document.querySelector(sel); if (!e) return false; const r = e.getBoundingClientRect(), cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.display !== 'none' && cs.visibility !== 'hidden'; }"""

PICK48 = """(i) => { const tr = document.querySelector(`#ez47Rev tr.ez47-it[data-i47="${i}"]`); if (!tr) return false; if (!tr.classList.contains('is-sel')) tr.click(); return true; }"""

VER48 = """() => { const e = document.getElementById('ez48Ver'); if (!e) return null; const r = e.getBoundingClientRect(); return [e.textContent, parseFloat(getComputedStyle(e).fontSize), Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; }"""
DESC48 = """() => { const bs = [...document.querySelectorAll('.topbar .ez48-hr button, #ez47Main button, #ez47RunL button, #ez41Run button, #ez47Rev button, #ez41Dr button')].filter(b => b.getClientRects().length && getComputedStyle(b).visibility !== 'hidden');
  const bad = bs.filter(b => { const ids = (b.getAttribute('aria-describedby') || '').split(/\\s+/).filter(x => /^(ez48T\\d+|ez48t-d\\d+)$/.test(x)); return !ids.length || !ids.every(x => document.getElementById(x) && document.getElementById(x).textContent.trim()); });
  return [bs.length, bad.slice(0, 5).map(b => (b.id || b.dataset.a47 || b.className) + ' ' + b.textContent.trim().slice(0, 14)), bad.length]; }"""
ROWS48 = """() => { const out = [], ids = [...document.querySelectorAll('#ez47Rev tr.ez47-it')].map(tr => +tr.dataset.i47), sel0 = EZ47.sel;
  for (const i of ids){ const tr = document.querySelector(`#ez47Rev tr.ez47-it[data-i47="${i}"]`); if (!tr) continue; if (!tr.classList.contains('is-sel')) tr.click();
    const d = document.getElementById('ez48Detail'), q = s => d.querySelector(s), t = s => (q(s) || {textContent: ''}).textContent, r = document.querySelector(`#ez47Rev tr.ez47-it[data-i47="${i}"]`);
    out.push({i, col: EZ.cur[i].column, nf: r.classList.contains('nf'), cls: r.className, fix: !!q(`.ez47-b.fix[data-i47="${i}"]`), self: !!q(`.ez47-b.self[data-i47="${i}"]`), keep: !!q(`.ez47-b.keep[data-i47="${i}"]`),
      title: t('.ez47-where'), where: t('.ez48-wh, .dz-detail__where'), why: t('.ez47-why'), vals: t('.ez47-vals'), newv: !!q('.ez47-vals .ez47-new'), none: !!q('.ez47-vals .ez48-none'), nofix: t('.ez47-nofix'),
      ai: t('.ez47-ai'), aiEl: !!q('.ez47-ai'), grp: t('.ez47-grp'), st: t('.ez47-st'), rowTag: ([...r.querySelectorAll('.dz-tag--warn')].map(x => x.textContent).find(x => /^AI/.test(x)) || ''), rowNew: !!r.querySelector('.dz-val--new'), rowNone: !!r.querySelector('.ez48-none'),
      dt: [...d.querySelectorAll('dt')].map(x => x.textContent)}); }
  if (sel0 != null){ const tr = document.querySelector(`#ez47Rev tr.ez47-it[data-i47="${sel0}"]`); if (tr && !tr.classList.contains('is-sel')) tr.click(); }
  return out; }"""
CNT48 = """() => [...document.querySelectorAll('#ez47SaveBox .ez47-sm span')].map(s => s.textContent.replace(/\\s+/g, ' ').trim())"""

TIPTX48 = """(sel) => { const e = document.querySelector(sel); if (!e) return null; return (e.getAttribute('aria-describedby') || '').split(/\\s+/).filter(x => /^(ez48T\\d+|ez48t-d\\d+)$/.test(x)).map(x => (document.getElementById(x) || {textContent: ''}).textContent).join(' '); }"""

HIT48 = """() => { const d = document.getElementById('ez48Detail'); if (!d) return null;
  const hit = e => { e.scrollIntoView({block: 'center'}); const r = e.getBoundingClientRect(), t = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return !!t && (t === e || e.contains(t)); };
  const es = [...d.querySelectorAll('.ez47-act .ez47-b, .ez47-edit .ez47-in, .ez47-edit [data-a47="selfok"]')];
  const out = {n: d.querySelectorAll('.ez47-act .ez47-b').length, edit: !!d.querySelector('.ez47-edit .ez47-in'), hit: es.map(e => [e.dataset.a47 || e.className.split(' ').pop(), hit(e)])};
  const act = d.querySelector('.ez47-act'), rr = act.getBoundingClientRect(), low = s => { const e = d.querySelector(s); return e ? Math.round(e.getBoundingClientRect().top - rr.bottom) : null; };
  out.below = {note: low('.dz-note-small'), use: low('#ez48UseRev')}; return out; }"""
PRI48 = """() => [...document.querySelectorAll('#v-easy .ez-btn.pri, #v-easy .dz-btn--primary')].filter(b => b.getClientRects().length && !b.disabled && getComputedStyle(b).visibility !== 'hidden').map(b => b.textContent.trim() + (b.closest('#ez48Detail') ? '@詳細' : ''))"""

def flow_v47(pg, tag):
    ""
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    pg.on("console", lambda m: errs.append("console: " + m.text[:200]) if m.type == "error" else None)
    vis = lambda s: pg.evaluate(VIS47, s)
    staff = lambda: pg.evaluate(STAFF_TXT)
    jar = lambda: sorted(set(STAFF_JARGON.findall(staff())))
    D46 = lambda s: _re.sub(r"\d+", "#", s)
    inv = json.loads((HERE / "tests" / "INVENTORY-v45.json").read_text(encoding="utf-8"))
    got = {"settings": {}, "body": {}}
    dump = lambda roots: pg.evaluate(INV48_DUMP, roots + ['.topbar'])

    def opened(v):
        if (pg.get_attribute("#ez41Tg", "aria-expanded") == "true") != v:
            pg.click("#ez41Tg")
            pg.wait_for_timeout(350)

    import time as _t
    for _ in range(120):
        act = json.loads(urllib.request.urlopen(BASE + "/api/active", timeout=20).read().decode())
        if not [r for r in act if not r.get("done")]:
            break
        _t.sleep(2)

    for w, h in ((1600, 1000), (1280, 720), (1024, 600)):
        pg.set_viewport_size({"width": w, "height": h})
        pg.goto(f"{BASE}/?theme=light")
        pg.wait_for_selector("#ez47Hero", timeout=20000)
        pg.wait_for_timeout(700)
        a = pg.evaluate("""() => { const b = id => { const e = document.getElementById(id); if (!e) return null; const r = e.getBoundingClientRect(); return {y: Math.round(r.top), b: Math.round(r.bottom), inView: r.top >= 0 && r.bottom <= innerHeight, w: Math.round(r.width)}; };
          return {pick: b('ez47Pick'), sample: b('ez47Sample'), open: document.getElementById('ez41Tg').getAttribute('aria-expanded'), dr: document.getElementById('ez41Dr').hidden,
                  steps: [...document.querySelectorAll('#ez47Steps li')].map(li => li.className.split(' ')[0]), old: getComputedStyle(document.getElementById('ezBar0')).display,
                  next: document.getElementById('ez47NextT').textContent, st: document.body.dataset.ez47st, side: getComputedStyle(document.getElementById('ezSide')).display,
                  sw: document.documentElement.scrollWidth <= innerWidth + 1, tg: document.getElementById('ez47TgT').textContent, pri: document.getElementById('ez47Pick').classList.contains('pri') && !document.getElementById('ez47Sample').classList.contains('pri')}; }""")
        check(f"{tag} v4.7 #1 {w}×{h} 頭の画面: 大きな「自分の表を選んで始める」（主）と「見本の表で試す」が最初の画面の中・設定は閉じて始まる・右の区画は出さない・横に流れない",
              a["pick"] and a["pick"]["inView"] and a["sample"]["inView"] and a["pri"] and a["open"] == "false" and a["dr"] and a["st"] == "start" and a["side"] == "none" and a["sw"], str(a))
        check(f"{tag} v4.7 #2→v4.8 {w}×{h} 頭の帯: 3 つの手順（1 がいまここ）・6 つの手順の帯は出さない・「次に」（読み上げ）は 2 つの釦の名（「ファイルを選ぶ」「見本の表で試す」）・「詳しい設定を開く」は副（r6 の V-4 の字）→r8（K-1: 「詳細設定を開く」）",
              a["steps"] == ["now", "todo", "todo"] and a["old"] == "none" and "「ファイルを選ぶ」" in a["next"] and "「見本の表で試す」" in a["next"] and a["tg"] == "詳細設定を開く", str(a))
    t = pg.evaluate("() => document.getElementById('ez47Hero').textContent")
    ex1 = pg.evaluate("() => [...document.querySelectorAll('#ez47Hero .ez48-ex tbody tr')].map(r => [...r.querySelectorAll('.dz-val')].map(v => v.textContent))")
    tpk = pg.evaluate(TIPTX48, "#ez47Pick") or ""
    check(f"{tag} v4.7 #1→v4.8 頭の画面の字: 何ができるか（まちがいを見つけて直す）・具体の例（直す例の表の 1 行目 ｶﾀｶﾅ → カタカナ）・CSV の説明（Excel の CSV UTF-8・r6 は「ファイルを選ぶ」の吹き出し）・目安の時間（点検の条件の「目安の時間」）・表の送り先の 1 行（このパソコンの中だけ）",

          ("まちがいを見つけて直す" in t or ("直す例" in t and "まちがい" in t and "直した後" in t)) and ex1[:1] == [["ｶﾀｶﾅ", "カタカナ"]] and "CSV UTF-8" in tpk and _re.search(r"目安の時間(約 \d+ 分|1 分ほど)", t) and "このパソコンの中だけ（外に送らない）" in t,
          f"何が {'まちがいを見つけて直す' in t}/{'直す例' in t} 例 {ex1[:1]} CSV {'CSV UTF-8' in tpk} 時間 {bool(_re.search(r'目安の時間(約 \d+ 分|1 分ほど)', t))} 送り先 {'このパソコンの中だけ（外に送らない）' in t} | {t[:120]}")
    hs = pg.evaluate("""() => { const v = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; }; const vs = [...document.querySelectorAll('#ez47Hero *')].filter(v), ok = vs.map(e => parseFloat(getComputedStyle(e).fontSize));
      const small = vs.filter(e => parseFloat(getComputedStyle(e).fontSize) < 14).slice(0, 4).map(e => e.tagName + '.' + e.className + ' ' + getComputedStyle(e).fontSize + ' ' + e.textContent.slice(0, 16));
      return {min: Math.min(...ok), small, boxes: document.querySelectorAll('#ez47Hero .ez47-3, #ez47Hero li').length, csv: (document.getElementById('ez47Hero').textContent.match(/CSV/g) || []).length, ver: (document.querySelector('meta[name=demo-version]') || {}).content || ''}; }""")
    check(f"{tag} R-A・R-C→v4.8 頭の画面: 14px 未満の字が無い（最小 {hs['min']}px）・手順の箱は帯と重ねない（0）・C2 版の印は meta に（{hs['ver']}・4.8）", hs["min"] >= 14 and hs["boxes"] == 0 and hs["ver"].startswith(("4.8", "4.9")), str(hs))
    check(f"{tag} v4.7 頭の画面の主の道に研究の言葉が無い", not jar(), str(jar()))

    pg.set_viewport_size({"width": 1280, "height": 720})
    pg.wait_for_timeout(300)
    tg_tip0 = pg.evaluate("() => { const t = document.getElementById('ez41Tg'); if (!t) return ''; return (t.dataset.tip48 || '') + ' ' + (t.getAttribute('aria-describedby') || '').split(/\\s+/).filter(x => x).map(x => (document.getElementById(x) || {textContent: ''}).textContent).join(' '); }") or ""
    opened(True)
    got["settings"]["start"] = dump(INV46_ROOTS["settings"])
    s3 = pg.evaluate("() => [document.getElementById('ez47TgT').textContent, !document.getElementById('ez41Dr').hidden, (document.getElementById('ez47DrNote') || {innerText: ''}).innerText, [...document.querySelectorAll('#ez41Cols .ez41-col')].filter(c => c.getClientRects().length).length, [...document.querySelectorAll('#ez41Dr h2, #ez41Dr h3, #ez41Dr h4, #ez41Dr legend, #ez41Dr [role=heading]')].filter(e => e.getClientRects().length).map(e => e.textContent.trim().split(' ').join('')), (() => { const t = document.getElementById('ez41Tg'); if (!t) return ''; return (t.dataset.tip48 || '') + ' ' + (t.getAttribute('aria-describedby') || '').split(/\\s+/).filter(x => x).map(x => (document.getElementById(x) || {textContent: ''}).textContent).join(' '); })()]")

    check(f"{tag} v4.7 #3→v4.8 「詳しい設定」を開くと前の版の 6 列の設定が出る・頭に「ふだんは変えない。閉じて元の画面へ。」（M8）・釦の字は「詳しい設定を閉じる」→r8（K-1: 「詳細設定を閉じる」）→r9a（S-2・K-3: 6 列は見せず〈見える列 0〉4 つのまとまり〈AI のモデル・点検のしかた・決まりの表・そのほか〉が見える・頭の 1 行は見える字で）→r9e（P-1 G12: 「ふだんは変えない」は見える字か #ez41Tg の吹き出しの字に在る）",
          s3[0] == "詳細設定を閉じる" and s3[1] and "ふだんは変えない" in (s3[2] + " " + s3[5] + " " + tg_tip0) and s3[3] == 0 and all(g in s3[4] for g in ("AIのモデル", "点検のしかた", "決まりの表", "そのほか")), f"{str(s3)[:260]} | 閉じた時の吹き出し {tg_tip0[:80]}")
    opened(False)

    r10 = pg.evaluate("() => [document.querySelector('#ezDemoBtn .ez47-rtag') ? document.querySelector('#ezDemoBtn .ez47-rtag').textContent : '', (document.getElementById('ez47Classic') || {}).getAttribute ? document.getElementById('ez47Classic').getAttribute('href') : '']")
    check(f"{tag} v4.7 #10 頭の帯の「デモ: 条件の比べ」に「研究用」の札・研究用の折りたたみに前の版の画面（?ez47=0）への入口", r10[0] == "研究用" and "ez47=0" in r10[1], str(r10))
    m1 = pg.evaluate("() => [getComputedStyle(document.getElementById('ezDemoBtn')).display, (() => { const b = document.getElementById('ez47Research'); return !!b && !!b.closest('.topbar') && b.getClientRects().length > 0; })()]")
    check(f"{tag} M1 「研究用 デモ: 条件の比べ」は職員の画面の頭に出さない・詳しい設定の中に研究用の画面への入口→r9a（K-2: 入口は頭の帯の「研究用の画面」＝#ez47Research が頭の帯で見える）", m1[0] == "none" and m1[1], str(m1))

    fk = lambda: pg.evaluate("""() => [...document.querySelectorAll('*')].filter(e => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.display !== 'none' && cs.visibility !== 'hidden' && [...e.childNodes].some(n => n.nodeType === 3 && /試しの接続|見本の答えで動作中/.test(n.nodeValue)); }).map(e => e.id || e.className)""")
    f0 = fk()
    pg.click("#ez47FkB")
    pg.wait_for_timeout(200)
    f1 = pg.evaluate("() => [document.getElementById('ez47FkT').hidden, document.getElementById('ez47FkT').textContent, document.getElementById('ez47FkB').textContent]")
    pg.click("#ez47FkB")
    check(f"{tag} H1→v4.8 頭の画面: 試しの接続の印は 1 か所（頭の帯の右の札「見本の答えで動作中」）・押すと 1 行の説明（「試しの接続（練習用の動き）。…見本の答え…」）が開く→r9a（T-5: 押しても開かない・説明は吹き出しに「見本の答え」）",
          f0 == ["ez47FkB"] and f1[2] == "見本の答えで動作中" and f1[0] and "見本の答え" in (pg.evaluate(TIPTX48, "#ez47FkB") or ""), f"{f0} {f1} 吹き出し {(pg.evaluate(TIPTX48, '#ez47FkB') or '')[:80]}")

    with pg.expect_file_chooser(timeout=8000) as fc:
        pg.click("#ez47Pick")
    fc.value.set_files(files=[{"name": "表.xlsx", "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "buffer": b"PK\x03\x04" + b"\0" * 64}])
    pg.wait_for_timeout(900)
    er = pg.evaluate("() => [document.body.dataset.ez47st, (document.getElementById('ez47Err') || {}).textContent || '', !!document.getElementById('ez47Hero'), document.getElementById('ez41Tg').getAttribute('aria-expanded')]")
    check(f"{tag} v4.7 #1 「自分の表を選んで始める」でファイルの選びが開く・Excel の本体（.xlsx）を選ぶと頭の画面に読めない訳と直し方が出る（設定は閉じたまま）",
          er[0] == "start" and "Excel のファイル（.xlsx）は、そのままでは読めません" in er[1] and "CSV UTF-8" in er[1] and er[2] and er[3] == "false", str(er)[:200])
    with pg.expect_file_chooser(timeout=8000) as fc:
        pg.click("#ez47Pick")
    fc.value.set_files(files=[{"name": "避難所の表.csv", "mimeType": "text/csv", "buffer": SAMPLE2.encode("utf-8")}])
    pg.wait_for_selector("#ez47Ready", timeout=20000)
    pg.wait_for_timeout(600)
    own = pg.evaluate("() => [document.getElementById('ez41Tg').getAttribute('aria-expanded'), document.getElementById('ez47Ready').innerText, document.getElementById('ez47Sub1').textContent, (document.getElementById('ez47Err') || {textContent: ''}).textContent]")
    check(f"{tag} v4.7 #7 自分の CSV を選ぶと、設定は閉じたまま「表を読み込みました。次は点検です」・ファイルの名と行の数・帯の 1 に名", own[0] == "false" and "避難所の表.csv" in own[1] and "12 行" in own[1] and "避難所の表.csv" in own[2], str(own)[:200])
    pg.click("#ez47Change")
    pg.wait_for_selector("#ez47Hero", timeout=15000)
    pg.wait_for_timeout(500)
    bk = pg.evaluate("() => [document.body.dataset.ez47st, document.getElementById('ez41Tg').getAttribute('aria-expanded'), document.activeElement.id, (document.getElementById('ez47Err') || {}).textContent || '']")
    check(f"{tag} v4.7 「別の表にする」で頭の画面へ戻る（設定は閉じたまま・焦点は「自分の表を選んで始める」・前の知らせは消える）", bk[0] == "start" and bk[1] == "false" and bk[2] == "ez47Pick" and not bk[3], str(bk))

    pg.click("#ez47Sample2")
    pg.wait_for_selector("#ez47Ready", timeout=20000)
    pg.wait_for_timeout(700)
    b = pg.evaluate("""() => ({open: document.getElementById('ez41Tg').getAttribute('aria-expanded'), steps: [...document.querySelectorAll('#ez47Steps li')].map(li => li.className.split(' ')[0]),
      t: document.getElementById('ez47Ready').innerText, sub1: document.getElementById('ez47Sub1').textContent, next: document.getElementById('ez47NextT').textContent,
      go: (() => { const g = document.getElementById('ez47Go'), r = g.getBoundingClientRect(); return {inView: r.top >= 0 && r.bottom <= innerHeight, pri: g.classList.contains('pri'), dis: g.disabled}; })(),
      side: getComputedStyle(document.getElementById('ezSide')).display, est: ezMin(ezEstSec(EZ.sel))})""")
    check(f"{tag} v4.7 #7→v4.8 見本を選ぶと、設定は閉じたまま本体に見出し「選んだ表と点検の条件」・選んだ表と行の数・大きな「点検を始める」（最初の画面の中）",
          b["open"] == "false" and b["t"].startswith("選んだ表と点検の条件") and "避難場所の表 その 2" in b["t"] and "12 行" in b["t"] and b["go"]["inView"] and b["go"]["pri"] and not b["go"]["dis"] and b["side"] == "none", str(b)[:300])
    check(f"{tag} v4.7 #2・#9→v4.8 帯: 1 は済み（選んだ表の名）・2 がいまここ・「次に」（読み上げ）は「「点検を始める」を押す」と目安の時間",
          b["steps"] == ["done", "now", "todo"] and "避難場所の表 その 2" in b["sub1"] and "「点検を始める」を押す" in b["next"] and b["est"] in b["next"], str(b)[:300])
    hw = pg.inner_text("#ez47How")
    check(f"{tag} v4.7 #7・#13→v4.8 「点検の条件」の板: 書き方で点検する・迷う所だけ AI・表の送り先（外に送らない）・やり方を変える所（詳しい設定）→r8（K-1: 「詳細設定」）",
          "書き方の点検" in hw and "迷う所だけ AI に質問" in hw and "外に送らない" in hw and "詳細設定" in hw and pg.evaluate("() => document.getElementById('ez47How').tagName") == "SECTION", hw[:200])
    check(f"{tag} v4.7 表を選んだ後の主の道に研究の言葉が無い", not jar(), str(jar()))
    opened(True)
    got["settings"]["plan"] = dump(INV46_ROOTS["settings"])
    pg.click("#ezChangeConds" if pg.is_visible("#ezChangeConds") else "#ez48sCmp")
    pg.wait_for_selector("#ezConds:not([hidden])", timeout=15000)
    pg.wait_for_timeout(500)
    got["settings"]["conds"] = dump(INV46_ROOTS["settings"])
    pg.click("#ezCondsCancel")
    pg.wait_for_timeout(400)
    opened(False)
    got["body"]["closed"] = dump(INV46_ROOTS["closed"])

    pg.click("#ez47Go")
    pg.wait_for_function("() => document.body.dataset.ez47st === 'run' && document.getElementById('ez47RunL').textContent.length > 0", timeout=10000)
    pg.wait_for_timeout(300)
    c = pg.evaluate("() => ({st: document.body.dataset.ez47st, l: document.getElementById('ez47RunL').textContent, arms: getComputedStyle(document.getElementById('ezArms')).display, now: document.getElementById('ezNow').textContent, steps: [...document.querySelectorAll('#ez47Steps li')].map(li => li.className.split(' ')[0]), next: document.getElementById('ez47NextT').textContent})")
    check(f"{tag} v4.7 #8→v4.8 点検中: 「経った時間 N 秒（目安 約 N 分）」と、いま何をしているかの 1 行（「いま: …を点検中」か「点検 N／M: …を点検中／…AI に質問中」）",
          c["st"] == "run" and _re.search(r"経った時間 \d+ 秒（目安 (約 \d+ 分|1 分ほど)）", c["l"]) and _re.search(r"(いま: |点検 \d／\d: )[^。]*(を点検中|AI に質問中)", c["l"]), str(c))
    check(f"{tag} M5→v4.8 点検中: やり方の名の行は出さない（1 つの時）・「モデル」と言わない・帯の 2 がいまここ・「次に」（読み上げ）は「点検中」・前の版の二重の時間（あと 約 N 分）は出さない",
          c["arms"] == "none" and "モデル" not in c["now"] and c["steps"] == ["done", "now", "todo"] and c["next"].startswith("点検中") and "あと" not in c["l"] and not pg.evaluate("() => { const e = document.getElementById('ezLeft'); return !!e && e.getClientRects().length > 0; }"), str(c))
    pg.wait_for_selector("#ez47Rev .ez47-items", timeout=240000)
    pg.wait_for_timeout(900)

    pg.wait_for_function("() => EZ47.vstate === 'ok' || EZ47.vstate === 'na'", timeout=30000)
    pg.wait_for_timeout(300)
    d = pg.evaluate("""() => ({n: (EZ.cur || []).length, nf: (EZ.cur || []).filter(canFix).length, h: document.getElementById('ez47RevH').textContent, meta: (document.querySelector('#ez47Rev .dz-pagehead__meta') || {textContent: ''}).textContent.replace(/\\s+/g, ' ').trim(),
      items: document.querySelectorAll('#ez47Rev tr.ez47-it').length, stick: getComputedStyle(document.getElementById('ez47SaveBox')).position,
      fs: (() => { const v = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).display !== 'none'; }; const f = s => [...document.querySelectorAll(s)].filter(v).map(e => parseFloat(getComputedStyle(e).fontSize));
        const w = document.querySelector('#ez48Detail .ez47-why');
        return {min: Math.min(...f('#ez47Rev *, #ez47Bar *')), why: Math.min(...f('#ez48Detail .ez47-why')), where: Math.min(...f('#ez48Detail .ez47-where')), btn: Math.min(...f('#ez48Detail .ez47-b')), lh: parseFloat(getComputedStyle(w).lineHeight) / parseFloat(getComputedStyle(w).fontSize)}; })(),
      list: getComputedStyle(document.getElementById('ez41List')).display, side: getComputedStyle(document.getElementById('ezSide')).display, more: document.getElementById('ez47More').getAttribute('aria-expanded'),
      save: document.getElementById('ez47Save').disabled, savePri: document.getElementById('ez47Save').classList.contains('dz-btn--primary'), sm: document.getElementById('ez47SaveBox').textContent.replace(/\\s+/g, ' '), steps: [...document.querySelectorAll('#ez47Steps li')].map(li => li.className.split(' ')[0]),
      next: document.getElementById('ez47NextT').textContent, raw: document.querySelectorAll('#ez47Rev .ez47-raw').length, rawDt: [...document.querySelectorAll('#ez47Rev dt')].filter(x => /点検の項目|点検の言葉/.test(x.textContent)).length,
      top: Math.round(document.getElementById('ez47RevH').getBoundingClientRect().top), H: innerHeight})""")
    d["pri"] = pg.evaluate(PRI48)
    rows = pg.evaluate(ROWS48)
    bt47 = [(r["i"], r["self"], r["keep"], r["fix"], r["nf"]) for r in rows if not (r["self"] and r["keep"] and (r["fix"] != r["nf"]))]
    check(f"{tag} v4.7 #4→v4.8 結果: 見出し「点検結果」と「直す候補 {d['n']} 件」・表の行は件の数・どの行も詳細の板に「自分で直す」「そのまま」・直した後の値がある行だけ「直す」（H2）・前の版の一覧と右の区画は「表全体を見る」の中",
          d["n"] > 0 and d["h"] == "点検結果" and d["meta"].startswith(f"直す候補 {d['n']} 件") and d["items"] == d["n"] and len(rows) == d["n"] and not bt47 and d["list"] == "none" and d["side"] == "none" and d["more"] == "false",
          f"{d['h']}・{d['meta']}・行 {d['items']}・釦の合わない行 {bt47[:3]}")
    check(f"{tag} R-A→v4.8 結果の字: 14px 未満なし（最小 {d['fs']['min']}px）・わけ 16px 以上・場所（詳細の板の見出し）16px 以上・釦 16px 以上・行間 1.6 以上（足し 1: 本文 16px・床 14px）",
          d["fs"]["min"] >= 14 and d["fs"]["why"] >= 16 and d["fs"]["where"] >= 16 and d["fs"]["btn"] >= 16 and d["fs"]["lh"] >= 1.6, str(d["fs"]))
    wh = [r["where"] for r in rows]
    check(f"{tag} L3・R-C・M10→v4.8 場所は 1 つの数え方（「Excel N 行目」・件目なし）・何も選ぶ前の主の釦（塗り）は詳細の板の 1 つだけ（保存は副で押せない）・状態の帯は画面の下に固定",
          wh and all(_re.match(r"Excel \d+ 行目", w) and "件目" not in w for w in wh) and len(d["pri"]) == 1 and d["pri"][0].endswith("@詳細") and not d["savePri"] and d["stick"] == "fixed",
          f"{wh[:2]} pri {d['pri']} 保存の主 {d['savePri']} 帯 {d['stick']}")
    check(f"{tag} v4.7 #4→v4.8 結果の見出しは最初の画面の中（{d['top']}px）・帯の 3 がいまここ・「次に」（読み上げ）は数が先（「あと N 件。」）",
          0 < d["top"] < d["H"] - 150 and d["steps"] == ["done", "done", "now"] and d["next"].startswith(f"あと {d['n']} 件。"), str(d)[:300])
    wy = [r["why"] for r in rows]
    check(f"{tag} v4.7 #5→v4.8 わけは職員の言葉（「決まりに合いません」で始めない・決まった言い方に当てた字「半角のカタカナ（ｶﾅ）」「前か後ろに空白（␣）」）・「点検の言葉」は詳細の板にも出さない（M3・元の字は「表全体を見る」の一覧に残る）（{d['raw']}・{d['rawDt']}）",
          wy and all(wy) and not any(w.startswith("決まりに合いません") for w in wy) and any("半角のカタカナ（ｶﾅ）" in w or "前か後ろに空白（␣）" in w for w in wy) and d["raw"] == 0 and d["rawDt"] == 0, str(wy[:3]))
    m2 = [[r["why"], r["aiEl"] or bool(r["rowTag"])] for r in rows if _re.match(r"災害種別", r["col"])]
    check(f"{tag} M2→v4.8 「災害種別」の行のわけに「1」が何かを書く（「この列は「1」か空欄だけ」）・AI の答えを使った所には印（詳細の板の注意・行の札）（{len(m2)}）",
          m2 and all("この列は「1」か空欄だけ" in w for w, _ in m2) and any(a for _, a in m2), str(m2)[:200])
    lw = [w for w in wy if "一覧に無い" in w or "は使えない" in w]
    check(f"{tag}→v4.8 わけ「一覧にない値」は具体に: 今の値と使える値（「「〈今の値〉」は、この列で使える値の一覧に無い（例: 「〈直した後〉」）」か「この列は「1」か空欄だけ。「〈今の値〉」は使えない。」）（{len(lw)} 件）",
          lw and all(_re.search(r"^「[^」]+」は、この列で使える値の一覧に無い", t) or _re.search(r"^この列は「[^」]+」か空欄だけ。「[^」]+」は使えない。", t) for t in lw)
          and any("（例: 「" in t or t.startswith("この列は「") for t in lw) and not any("意味の判断" in t for t in lw), str(lw)[:300])
    check(f"{tag} v4.7 #6→v4.8 何も選んでいない間は保存の釦は押せない・訳の 1 文（「「直す」を 1 件でも選ぶと保存できる」）", d["save"] and "「直す」を 1 件でも選ぶと保存できる" in d["sm"], d["sm"])
    nx = pg.evaluate("() => { const t = [...document.querySelectorAll('#ez47Rev tr.ez47-it')]; return [t.filter(r => r.classList.contains('is-sel')).map(r => +r.dataset.i47), (t.find(r => r.classList.contains('st-todo')) || {dataset: {}}).dataset.i47, (document.querySelector('#ez47Rev tr.ez47-it.is-sel') || {}).getAttribute ? document.querySelector('#ez47Rev tr.ez47-it.is-sel').getAttribute('aria-selected') : '', (document.querySelector('#ez48Detail .dz-detail__nav') || {textContent: ''}).textContent]; }")
    check(f"{tag} v4.7→v4.8 まだ選んでいない最初の行（1 行）が選ばれていて、詳細の板はその行（「次はここ」の札は 2 枚組の選びに替えた）",
          len(nx[0]) == 1 and str(nx[0][0]) == str(nx[1]) and nx[2] == "true" and nx[3].startswith(f"1 / {d['n']} 件"), str(nx))
    pg.evaluate("() => window.scrollTo(0, 0)")
    pg.wait_for_timeout(300)
    check(f"{tag} v4.7 結果の主の道に研究の言葉が無い", not jar(), str(jar()))
    pg.click("#ez47More")
    pg.wait_for_timeout(500)
    got["body"]["body"] = dump(INV46_ROOTS["body"])
    pg.click("#ez47More")
    pg.wait_for_timeout(300)
    opened(True)
    got["settings"]["result"] = dump(INV46_ROOTS["settings"])
    opened(False)

    fx = [r["i"] for r in rows if not r["nf"]]
    i0, i1 = fx[0], fx[1]
    nT = d["n"]
    pg.evaluate(PICK48, i0)
    pg.wait_for_timeout(200)
    pg.click(f"#ez48Detail .ez47-b.fix[data-i47='{i0}']")
    pg.wait_for_timeout(400)
    ad = pg.evaluate(f"() => [EZ47.sel, (document.querySelector('#ez48Detail .ez48-adv') || {{textContent: ''}}).textContent, document.querySelector('#ez47Rev tr.ez47-it[data-i47=\"{i0}\"]').className, (document.querySelector('#ez47Rev tr.ez47-it.is-sel') || {{dataset: {{}}}}).dataset.i47]")
    pg.mouse.wheel(0, 900)
    pg.wait_for_timeout(500)
    sv = pg.evaluate("() => { const x = document.getElementById('ez47SaveBox'), b = document.getElementById('ez47Save'), r = b.getBoundingClientRect(); return {stick: getComputedStyle(x).position, inView: r.top >= 0 && r.bottom <= innerHeight, h: Math.round(x.getBoundingClientRect().height), dis: b.disabled, savePri: b.classList.contains('dz-btn--primary')}; }")
    sv["pri"] = pg.evaluate(PRI48)
    check(f"{tag} v4.7→v4.8 1 件選ぶと、表を送っている間も保存の釦は画面の中（状態の帯は下に固定・高さ {sv['h']}px）で押せる・主の釦（塗り）は詳細の板の次の未選択の 1 つ（保存は未選択 0 まで副）",
          sv["stick"] == "fixed" and sv["inView"] and sv["h"] <= 90 and not sv["dis"] and not sv["savePri"] and len(sv["pri"]) == 1 and sv["pri"][0].endswith("@詳細"), str(sv))
    pg.evaluate("() => window.scrollTo(0, 0)")
    pg.wait_for_timeout(300)
    pg.evaluate(PICK48, i0)
    pg.wait_for_timeout(200)
    e1 = pg.evaluate(f"() => [EZ.applied.size, document.querySelector('#ez48Detail .ez47-b.fix[data-i47=\"{i0}\"]').getAttribute('aria-pressed'), (document.querySelector('#ez48Detail .ez47-st') || {{textContent: ''}}).textContent]")
    e1.append(pg.evaluate(CNT48))
    check(f"{tag} v4.7 #4→v4.8 「直す」で表に直しが入る（1 件）・行の状態は「直す」・詳細の板は次の未選択へ進み 1 行で知らせる・戻って見ると押した印と「✓ 直した表に「…」が入る」・数は「直す 1・…・未選択 N−1」（漢字）→r7（U-3: 「まだ決めていない N−1」・「次のまだ決めていない所へ進んだ」）→r8（下の帯は「まだ N−1」）",
          e1[0] == 1 and "st-fix" in ad[2] and str(ad[0]) != str(i0) and str(ad[3]) == str(ad[0]) and "次のまだ決めていない所へ進んだ" in ad[1] and e1[1] == "true" and _re.fullmatch(r"✓ 直した表に「[^」]*」が入る", e1[2])
          and e1[3] == ["直す 1", "自分で直す 0", "そのまま 0", f"まだ {nT - 1}"], f"{e1} {ad}")
    pg.click(f"#ez48Detail .ez47-b.keep[data-i47='{i0}']")
    pg.wait_for_timeout(400)
    pg.evaluate(PICK48, i0)
    pg.wait_for_timeout(200)
    e2 = pg.evaluate(f"() => [EZ.applied.size, document.querySelector('#ez48Detail .ez47-b.keep[data-i47=\"{i0}\"]').getAttribute('aria-pressed'), (document.querySelector('#ez48Detail .ez47-st') || {{textContent: ''}}).textContent, document.querySelector('#ez47Rev tr.ez47-it[data-i47=\"{i0}\"]').className]")
    e2.append(pg.evaluate(CNT48))
    check(f"{tag} v4.7 #4→v4.8 同じ行で「そのまま」に替えると、表の直しは外れる（0 件）・「今の値「…」のまま」・行の状態は「そのまま」・数は直す 0・そのまま 1",
          e2[0] == 0 and e2[1] == "true" and _re.fullmatch(r"今の値「[^」]*」のまま", e2[2]) and "st-keep" in e2[3] and e2[4][0] == "直す 0" and e2[4][2] == "そのまま 1", str(e2))
    pg.evaluate(PICK48, i1)
    pg.wait_for_timeout(200)
    pg.click(f"#ez48Detail .ez47-b.fix[data-i47='{i1}']")
    pg.wait_for_timeout(300)
    nx2 = pg.evaluate(f"""() => {{ const t = [...document.querySelectorAll('#ez47Rev tr.ez47-it')], p = t.findIndex(r => +r.dataset.i47 === {i1}), rot = t.slice(p + 1).concat(t.slice(0, p + 1)), w = rot.find(r => r.classList.contains('st-todo'));
      return [(document.querySelector('#ez47Rev tr.ez47-it.is-sel') || {{dataset: {{}}}}).dataset.i47, w ? w.dataset.i47 : null, String(EZ47.sel)]; }}""")
    check(f"{tag} v4.7→v4.8 選ぶと、選びと詳細の板は次の未選択の行へ移る（表の順で後ろ・無ければ前から）（「次はここ」の札の替わり）", nx2[1] is not None and nx2[0] == nx2[1] == nx2[2], str(nx2))
    pg.click("#ez47Rev [data-a47='fixrest']")
    pg.wait_for_timeout(600)
    e3 = pg.evaluate(f"""() => {{ const k = c => EZK(c.row, c.column), c0 = EZ.cur[{i0}], c1 = EZ.cur[{i1}], ai = c => (c.reasons || []).some(ezDeep), ok = c => canFix(c) && !EZ47.bad.has(k(c));
      const want = EZ.cur.filter(c => ok(c) && !ai(c) && c !== c0).map(k).concat(ok(c1) ? [k(c1)] : []);
      return {{n: EZ.applied.size, want: [...new Set(want)].length, same: [...new Set(want)].every(x => EZ.applied.has(x)) && [...EZ.applied.keys()].every(x => want.includes(x)), kept: !EZ.applied.has(k(c0)), next: document.getElementById('ez47NextT').textContent, ready: document.getElementById('ez47SaveBox').classList.contains('ready'),
              save: document.getElementById('ez47Save').disabled, todo: document.querySelectorAll('#ez47Rev .ez47-it.st-todo').length, fixrest: !!document.querySelector('#ez47Rev [data-a47="fixrest"]'), aiTodo: EZ.cur.filter(c => ai(c) && !EZ.applied.has(k(c)) && c !== c0).length}}; }}""")
    check(f"{tag} v4.7 #4 まとめて「直す」は「そのまま」を選んだ所・AI の案（M2）・決まりに合わない案（H3）を直さない（直す {e3['n']}・望む {e3['want']}・AI の案でまだの所 {e3['aiTodo']}）",
          e3["same"] and e3["kept"] and not e3["fixrest"], str(e3))
    if e3["todo"] == 0:
        check(f"{tag} v4.7 #6・#9→v4.8 全部選ぶと「次に」（読み上げ）は「N 件 選び終わり。「直した表を保存」を押す」・状態の帯は ready・釦は押せる", "選び終わり。「直した表を保存」を押す" in e3["next"] and e3["ready"] and not e3["save"], str(e3))
    with pg.expect_download(timeout=10000) as dl:
        pg.click("#ez47Save")
    raw, rows = read_csv_download(dl.value)
    pg.wait_for_timeout(700)
    cols = pg.evaluate("() => EZ.data.table.columns")
    chk = pg.evaluate("() => EZ.cur.map(c => { const e = EZ.applied.get(EZK(c.row, c.column)); return [c.row, c.column, c.value, e ? e.after : c.value, true, false]; })")
    hdr, body = rows[0], rows[1:]
    okv = True
    for r, col, val, fix, can, kept in chk:
        if not can:
            continue
        j = hdr.index(col) if col in hdr else -1
        v = body[r - 1][j] if j >= 0 and r - 1 < len(body) else None
        okv = okv and (v == fix)
    check(f"{tag} v4.7 #6 保存した CSV: 「直す」を選んだ所は直した後の値・選ばなかった所と「そのまま」は今の値（{len(body)} 行・BOM つき）・名前は「直した表_」", okv and raw[:3] == b"\xef\xbb\xbf" and dl.value.suggested_filename.startswith("直した表_") and len(body) == 12, dl.value.suggested_filename)
    f = pg.evaluate("""() => ({st: document.body.dataset.ez47st, done: (document.querySelector('#ez47Rev .ez47-done') || {textContent: ''}).textContent.replace(/\\s+/g, ' ').trim(), t: (document.querySelector('#ez47Rev .ez47-rhead') || {innerText: ''}).innerText,
      steps: [...document.querySelectorAll('#ez47Steps li')].map(li => li.className.split(' ')[0]), next: document.getElementById('ez47NextT').textContent,
      sec: !!document.querySelector('#ez47Rev .ez47-after [data-a47="save"].ez47-link'), btns: [...document.querySelectorAll('#ez47Rev .ez47-after [data-a47]')].map(b => b.dataset.a47)})""")
    f["pri"] = pg.evaluate(PRI48)
    check(f"{tag} v4.7 #6・#15→v4.8 保存の後: 結果の頭に「✓ 保存済み 〈名前〉（パソコンの「ダウンロード」フォルダ）」・次にすること・3 つの釦と小さな「同じ表をもう一度保存する」・帯は 3 つとも済み・主の釦は「直した表をもう一度点検する」の 1 つ",
          f["st"] == "saved" and f["done"].startswith("✓ 保存済み 直した表_") and "「ダウンロード」フォルダ" in f["done"] and "次にすること" in f["t"] and f["btns"] == ["recheck", "log", "again", "save"] and f["steps"] == ["done", "done", "done"]
          and f["next"].startswith("保存済み。") and f["sec"] and f["pri"] == ["直した表をもう一度点検する"], str(f)[:300])
    with pg.expect_download(timeout=10000) as dlg:
        pg.click("#ez47Rev [data-a47='log']")
    check(f"{tag} M6 直しの記録のファイルの名は「直しの記録_」", dlg.value.suggested_filename.startswith("直しの記録_"), dlg.value.suggested_filename)
    check(f"{tag} H1→v4.8 保存の後も試しの接続の印は 1 か所（頭の帯の札）", fk() == ["ez47FkB"], str(fk()))

    pg.click("#ez47More")
    pg.wait_for_timeout(500)
    g = pg.evaluate("() => [document.getElementById('ez47More').getAttribute('aria-expanded'), getComputedStyle(document.getElementById('ez41List')).display, getComputedStyle(document.getElementById('ezSide')).display, getComputedStyle(document.getElementById('ezHead')).display]")
    check(f"{tag} v4.7 #4・#11 「詳しく見る」で前の版の結果のまとめ・一覧の表・右の区画が出る", g[0] == "true" and g[1] != "none" and g[2] != "none" and g[3] != "none", str(g))
    pg.click("#ez47More")
    pg.wait_for_timeout(300)

    opened(True)
    compare3(pg, ("r", "rp"))
    pg.click("#ezCondsOk")
    pg.wait_for_timeout(300)
    if not pg.evaluate("() => { const b = document.getElementById('ezGo'); if (!b || !b.getClientRects().length) return false; b.scrollIntoView({block: 'center'}); const q = b.getBoundingClientRect(), h = document.elementFromPoint(q.left + q.width / 2, q.top + q.height / 2); return !!h && (h === b || b.contains(h)); }"):
        opened(False)
    pg.once("dialog", lambda dd: dd.accept())
    pg.click("#ezGo")
    pg.wait_for_timeout(1200)
    pg.wait_for_selector("#ezCmp:not([hidden])", timeout=240000)
    pg.wait_for_timeout(900)
    opened(False)
    got["body"]["cmp"] = dump(INV46_ROOTS["body"])
    m = pg.evaluate("() => [document.getElementById('ez47More').getAttribute('aria-expanded'), getComputedStyle(document.getElementById('ezCmp')).display, (document.querySelector('#ez47Rev .ez47-note') || {textContent: ''}).textContent, getComputedStyle(document.getElementById('ezArms')).display]")
    check(f"{tag} v4.7→v4.8 比べ（2 つ以上のやり方）: 「表全体を見る」は開いて始まり比べの札が見える・結果の頭は今のやり方の結果と名乗る（「表示中 「…」の結果」）",
          m[0] == "true" and m[1] != "none" and _re.search(r"表示中 「[^」]+」の結果", m[2]), str(m))

    opened(True)
    pg.click("#ez47Research")
    pg.wait_for_selector("#ezDemo[open]", timeout=15000)
    pg.wait_for_timeout(700)
    if pg.get_attribute("#ezTab-run", "aria-selected") != "true":
        pg.click("#ezTab-run"); pg.wait_for_timeout(400)
    got["body"]["dmrun"] = dump(INV46_ROOTS["demo"])
    pg.click("#ezDmGo")
    pg.wait_for_selector("#ezPane-diff:not([hidden])", timeout=480000)
    pg.wait_for_timeout(900)
    got["body"]["dmdiff"] = dump(INV46_ROOTS["demo"])
    pg.click("#ezTab-rank")
    pg.wait_for_timeout(900)
    got["body"]["dmrank"] = dump(INV46_ROOTS["demo"])
    pg.click("#ezDemoClose")
    pg.wait_for_timeout(400)
    opened(False)
    flow_v46_own(pg, tag)

    miss_items, bad_def, miss_txt, n_items, n_txt = [], [], [], 0, 0
    for part in ("settings", "body"):
        for st, old in inv[part].items():
            new = got[part].get(st)
            if new is None:
                miss_items.append(f"{part}.{st}: 場面を取れなかった")
                continue
            nk = {it["key"]: it for it in new["items"]}
            blob = D46(new["blob"])
            for it in old["items"]:
                n_items += 1
                k = it["key"]
                if k == "button:ez41Close" and pg.locator("#ez41Tg #ez41Close").count():
                    continue
                if k not in nk:
                    miss_items.append(f"{st}:{k}")
                    continue
                n = nk[k]
                sc = f"{part}.{st}"
                if not n.get("shown", True):
                    miss_items.append(f"{st}:{k}（見えない）")
                    continue
                if it["kind"] in ("radio", "check"):
                    lb, ds = old48(D46(it["label"]), sc), old48(D46(it["desc"]), sc)
                    if (lb and lb not in blob) or (ds and ds not in blob) or (st in ("start", "plan", "dmrun") and it["default"] != n["default"]):
                        bad_def.append(f"{st}:{k}" + ("（札）" if lb and lb not in blob else "") + ("（説明）" if ds and ds not in blob else "") + ("（既定値）" if st in ("start", "plan", "dmrun") and it["default"] != n["default"] else ""))
                if it["kind"] == "input" and it.get("options") is not None and [D46(o) for o in n.get("options", [])] != [old48(D46(o), sc) for o in it.get("options", [])]:
                    bad_def.append(f"{st}:{k}（選択肢）")
            for t in old["texts"]:
                n_txt += 1
                if old48(D46(inv46_tt(t)), f"{part}.{st}") not in blob:
                    miss_txt.append(f"{st}:{t[:28]}")
    (OUT / "v47-inventory-miss.json").write_text(json.dumps({"miss_items": miss_items, "bad_def": bad_def, "miss_txt": miss_txt, "n_items": n_items, "n_txt": n_txt}, ensure_ascii=False, indent=1), encoding="utf-8")
    check(f"{tag} v4.7→v4.8 情報量: v4.5 の項目が既定の画面（職員の画面）の 10 の場面で全部ある（{n_items - len(miss_items)}／{n_items}）・札・説明・既定値・選択肢も同じか、tests/OLD48-MAP.json の新しい字（違い {len(bad_def)}）",
          not miss_items and not bad_def, f"無い {miss_items[:6]}・違い {bad_def[:6]}")
    check(f"{tag} v4.7→v4.8 情報量: v4.5 の字（か tests/OLD48-MAP.json の新しい字）が既定の画面の 10 の場面で全部ある（{n_txt - len(miss_txt)}／{n_txt}）", not miss_txt, str(miss_txt[:6]))
    print(f"INFO {tag} v4.7 情報量の数: 照らした項目 {n_items}・字 {n_txt}", flush=True)

    srcs = pg.evaluate("() => { const j = document.getElementById('ez47js').textContent; const s = [...document.querySelectorAll('style')].map(x => x.textContent).join('\\n'), i = s.indexOf('/* ez47css */'); return i < 0 ? '' : j + s.slice(i); }")
    check(f"{tag} v4.7 直しの層（ez47.css・ez47.js）の字に使わない語・本物の口・home の絶対 path・7 桁以上の数字が無い",
          srcs and not BANNED47.search(srcs) and "11434" not in srcs and "/Users/" not in srcs and not _re.search(r"\d{7,}", srcs), str(len(srcs)))
    bt = pg.evaluate("() => document.body.innerText")
    check(f"{tag} v4.7 画面の字に使わない語（有意・差がある・上回・筆者・行っていない・同等・並んだ）が無い", not BANNED47.search(bt), str(BANNED47.findall(bt)[:3]))
    check(f"{tag} v4.7 JS の誤り 0", not errs, "; ".join(errs[:3]))

TOILET = ("全国地方公共団体コード,ID,名称,名称_カナ,住所,緯度,経度,電話番号\n"
          "999999,1,架空駅前公衆トイレ,カクウエキマエコウシュウトイレ,架空県架空市本町1-1,35.6812,139.7671,03-0000-0001\n"
          "999999,2,架空公園トイレ ,カクウコウエントイレ,架空県架空市緑町2-3,35.6820,139.7680,03-0000-0002\n"
          "999999,3,架空河川敷トイレ,ｶｸｳｶｾﾝｼﾞｷﾄｲﾚ,架空県架空市川町3-5,35.6831,139.7692,０３-0000-0003\n"
          "999999,4,架空図書館前トイレ,カクウトショカンマエトイレ,架空県架空市文町4-2,139.7701,35.6840,03-0000-0004\n"
          "999999,5,架空体育館トイレ,カクウタイイクカントイレ,架空県架空市運町5-8,35.6852,139.7715,03-0000-0005\n")

def flow_v46_own(pg, tag):
    ""
    import time as _t
    for _ in range(120):
        act = json.loads(urllib.request.urlopen(BASE + "/api/active", timeout=20).read().decode())
        if not [r for r in act if not r.get("done")]:
            break
        _t.sleep(2)
    pg.evaluate("() => ezAgain()")
    pg.wait_for_selector("#ez47Hero", timeout=15000)
    with pg.expect_file_chooser(timeout=8000) as fc:
        pg.click("#ez47Pick")
    fc.value.set_files(files=[{"name": "公衆トイレ一覧.csv", "mimeType": "text/csv", "buffer": TOILET.encode("utf-8")}])
    pg.wait_for_selector("#ez47Ready", timeout=20000)
    pg.wait_for_timeout(500)
    pg.click("#ez47Go")
    pg.wait_for_selector("#ez47Rev .ez47-items", timeout=240000)
    pg.wait_for_function("() => EZ47.vstate === 'ok' || EZ47.vstate === 'na'", timeout=30000)
    pg.wait_for_timeout(800)
    o = pg.evaluate("""() => { const k = c => EZK(c.row, c.column), code = c => c.column === '全国地方公共団体コード';
      return {v: EZ47.vstate, bad: EZ47.bad.size, codeProp: EZ.cur.filter(c => code(c) && canFix(c)).map(c => c.fix), codeBad: EZ.cur.filter(c => code(c) && canFix(c)).every(c => EZ47.bad.has(k(c))), n: EZ.cur.length,
              bulk: (document.querySelector('#ez47Rev [data-a47="fixrest"]') || {textContent: ''}).textContent, ok: EZ.cur.filter(c => canFix(c) && !EZ47.bad.has(k(c)) && !(c.reasons || []).some(ezDeep)).length}; }""")
    cr = [r for r in pg.evaluate(ROWS48) if r["col"] == "全国地方公共団体コード"]
    o["codeFixBtn"] = any(r["fix"] for r in cr)
    o["codeMsg"] = [r["nofix"] for r in cr]
    o["codeVals"] = [[r["newv"], r["none"], r["rowNew"], r["rowNone"]] for r in cr]
    o["why"] = [r["why"] for r in cr]
    check(f"{tag} H3→v4.8 自分の表: 6 けたでない団体コードの案（{sorted(set(o['codeProp']))}）は決まりで照らして出さない（詳細の板に「直す」が無い・「直した後」は値の代わりに「値なし」（表の行も）・「この列の書き方に合わない」）",
          o["v"] == "ok" and o["codeProp"] and o["codeBad"] and len(cr) == 5 and not o["codeFixBtn"] and all("この列の書き方に合わない" in m for m in o["codeMsg"])
          and all(v == [False, True, False, True] for v in o["codeVals"]), str(o)[:400])
    check(f"{tag} H3→v4.8 まとめて直すは照らしに通った案だけ（「未選択の {o['ok']} 件をまとめて「直す」」・{o['n']} 件のうち）→r7（U-3: 「まだ決めていない N 件をまとめて「直す」」）",
          o["bulk"] == f"まだ決めていない {o['ok']} 件をまとめて「直す」", o["bulk"])
    check(f"{tag} M4 団体コードの検査数字は職員の言葉（最後の 1 けた・打ちまちがい）", o["why"] and all("最後の 1 けた" in w and "検査数字" not in w for w in o["why"]), str(o["why"][:1]))
    pg.click("#ez47Rev [data-a47='fixrest']")
    pg.wait_for_timeout(600)
    b1 = pg.evaluate("() => [...EZ.applied.values()].filter(e => e.column === '全国地方公共団体コード').length")
    check(f"{tag} H3 まとめて直した後も、団体コードには直しが入っていない（{b1}）", b1 == 0, str(b1))
    g9 = pg.evaluate("""() => { const lis = [...document.querySelectorAll('#ez47Rev tr.ez47-it')], ix = lis.map(li => +li.dataset.i47), code = ix.map(i => EZ.cur[i].column === '全国地方公共団体コード');
      const first = code.indexOf(true), last = code.lastIndexOf(true);
      return {run: code.slice(first, last + 1).every(Boolean), n: code.filter(Boolean).length}; }""")
    cg = [r["grp"] for r in pg.evaluate(ROWS48) if r["col"] == "全国地方公共団体コード"]
    g9["grp"] = cg[:1]
    g9["same"] = sum(1 for t in cg if "同じまちがい: この列にあと 4 件" in t)
    check(f"{tag} M9→v4.8 同じ列の同じまちがい（団体コード {g9['n']} 件）は表で続けて並び、どの行の詳細の板にも「同じまちがい: この列にあと 4 件」と「5 件まとめて「そのまま」」（{g9['same']} 行）",
          g9["run"] and g9["n"] == 5 and g9["same"] == 5 and all("5 件まとめて「そのまま」" in t for t in cg), str(g9))

    i = pg.evaluate("() => EZ.cur.findIndex(c => c.column === '全国地方公共団体コード')")
    pg.evaluate(PICK48, i)
    pg.wait_for_timeout(200)
    pg.click(f"#ez48Detail .ez47-b.self[data-i47='{i}']")
    pg.wait_for_selector(f"#ez47In{i}", timeout=5000)
    e0 = pg.evaluate(f"() => [document.activeElement.id, document.getElementById('ez47In{i}').value]")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    e1 = pg.evaluate(f"() => !!document.getElementById('ez47In{i}')")
    pg.click(f"#ez48Detail .ez47-b.self[data-i47='{i}']")
    pg.wait_for_selector(f"#ez47In{i}", timeout=5000)
    pg.fill(f"#ez47In{i}", "131016")
    pg.click(f"#ez48Detail [data-a47='selfok'][data-i47='{i}']")
    pg.wait_for_timeout(500)
    pg.evaluate(PICK48, i)
    pg.wait_for_timeout(200)
    e2 = pg.evaluate(f"""() => {{ const c = EZ.cur[{i}], e = EZ.applied.get(EZK(c.row, c.column)), d = document.getElementById('ez48Detail');
      return [e ? e.after : null, e ? e.src : null, (d.querySelector('.ez47-st') || {{textContent: ''}}).textContent, d.querySelector('.ez47-b.self').getAttribute('aria-pressed'), c.row, document.querySelector('#ez47Rev tr.ez47-it[data-i47="{i}"]').className]; }}""")
    check(f"{tag} H2→v4.8 直した後の値が無い行でも「自分で直す」で入れ口が開く（焦点は入れ口・今の値が入っている）・Esc でやめる・入れた値が表に入り、詳細の板は「✓ 直した表に「値」が入る（自分で入れた値）」・行の状態は「自分で直す」",
          e0[0] == f"ez47In{i}" and e0[1] == "999999" and not e1 and e2[0] == "131016" and e2[1] == "self" and "✓ 直した表に「131016」が入る（自分で入れた値）" in e2[2] and e2[3] == "true" and "st-self" in e2[5], f"{e0} {e1} {e2}")
    with pg.expect_download(timeout=10000) as dl:
        pg.click("#ez47Save")
    raw, rows = read_csv_download(dl.value)
    pg.wait_for_timeout(500)
    hdr = rows[0]
    j = hdr.index("全国地方公共団体コード")
    vals = [r[j] for r in rows[1:]]
    want = ["999999"] * 5
    want[e2[4] - 1] = "131016"
    check(f"{tag} H2 保存した CSV: 自分で入れた値が入り、ほかの団体コードは今の値のまま（6 けたでない案は入っていない）", vals == want, str(vals))

def flow_v47b(pg, tag):
    ""
    import time as _t
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))

    def idle():
        for _ in range(120):
            act = json.loads(urllib.request.urlopen(BASE + "/api/active", timeout=20).read().decode())
            if not [r for r in act if not r.get("done")]:
                return
            _t.sleep(2)
    idle()
    pg.goto(BASE + "/?theme=light")
    pg.wait_for_selector("#ez47Hero", timeout=20000)
    pg.wait_for_timeout(800)
    hero = pg.evaluate("() => document.getElementById('ez47Hero').innerText")
    exr = pg.evaluate("() => [...document.querySelectorAll('#ez47Hero .ez48-ex tbody tr')].map(r => [...r.querySelectorAll('.dz-val')].map(v => v.textContent))")
    check(f"{tag} L6→v4.8 頭の例の空白は「␣」の印で見せる（直す例の表の「␣東町」→「東町」と、注「␣ は空白」）", ["␣東町", "東町"] in exr and "␣ は空白" in hero, f"{exr} {hero[:200]}")
    fk = pg.evaluate("() => !document.getElementById('ez47Fk').hidden")
    if fk:
        st = lambda: pg.evaluate("() => [document.getElementById('ez47FkT').hidden, document.getElementById('ez47FkB').getAttribute('aria-expanded')]")
        pg.click("#ez47FkB"); pg.wait_for_timeout(200); a = st()
        pg.keyboard.press("Escape"); pg.wait_for_timeout(200); b = st()
        pg.click("#ez47FkB"); pg.wait_for_timeout(200)
        pg.mouse.click(5, 400); pg.wait_for_timeout(200); c = st()
        pg.click("#ez47FkB"); pg.wait_for_timeout(200)
        pg.evaluate("() => ezSample('evac', null)")
        pg.wait_for_selector("#ez47Ready", timeout=20000); pg.wait_for_timeout(500); d = st()
        check(f"{tag} L4 「試しの接続 ⓘ」の 1 行の窓: 押すと開き、Esc・窓の外を押す・画面が替わる（見本を選ぶ）で閉じる→r9a（T-5: 押しても窓は開かない・どの時も閉じたまま）",
              all(x[0] and x[1] != "true" for x in (a, b, c, d)), f"{a} {b} {c} {d}")
    else:
        check(f"{tag} L4 「試しの接続」の札が出ていない（偽の口でない）", False, "fake off")
        pg.click("#ez47Sample")
        pg.wait_for_selector("#ez47Ready", timeout=20000); pg.wait_for_timeout(500)
    s1 = pg.evaluate("() => document.getElementById('ez47Sub1').textContent")
    check(f"{tag} L5 帯の 1 の読み上げ: 括弧を二重にしない（「・選んだ表は 避難場所の表 その 1（見本）」）", s1.startswith("・選んだ表は ") and "（見本）" in s1 and "（（" not in s1 and "））" not in s1, s1)
    lead = pg.evaluate("() => { const e = document.querySelector('#ez43Foot .ez45-lead'); return e ? [getComputedStyle(e).display, e.textContent.includes('⑥ の順に')] : null; }")
    check(f"{tag} M8 詳しい設定の「①〜⑥ の順に設定し…」は画面に出さない（DOM には残す）", lead is not None and lead[0] == "none" and lead[1], str(lead))
    pg.click("#ez41Tg"); pg.wait_for_timeout(500)

    gl = pg.evaluate("() => { const e = document.getElementById('ez47DrGl'); if (!e) return null; let v = e.getClientRects().length > 0; const d = e.closest('details'); if (!v && d && !d.open) { d.open = true; v = e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden'; d.open = false; } return [v, e.textContent, e.querySelectorAll('li').length]; }")
    check(f"{tag} M8・r5 L11 詳しい設定の頭に「この中の言葉」の言い換え（モデル・Gemma 4 E4B・確かめ方・UTF-8・BOM・釦・札・件目・シート）を 1 語 1 行→r7（REPORT-H2 §2 の 4: 確かめ方・釦・札の 3 対を外して 6 行）（{gl[2] if gl else '-'} 行）",
          gl is not None and gl[0] and gl[2] == 6 and all(w in gl[1] for w in ("モデル＝", "Gemma 4 E4B", "UTF-8＝", "BOM＝", "件目＝", "シート＝")) and not any(w in gl[1] for w in ("確かめ方＝", "釦＝", "札＝")), str(gl)[:200])
    pg.click("#ez41Tg"); pg.wait_for_timeout(400)
    pg.click("#ez47Go")
    pg.wait_for_selector("#ez47Rev .ez47-items, #ez47Rev .ez47-rhead.ok", timeout=240000)
    pg.wait_for_function("() => EZ47.vstate === 'ok' || EZ47.vstate === 'na'", timeout=30000)
    pg.wait_for_timeout(800)
    pg.evaluate("() => { const tr = document.querySelector('#ez47Rev tr.ez47-it:not(.nf)'); if (tr && !tr.classList.contains('is-sel')) tr.click(); }")
    pg.wait_for_timeout(200)
    r = pg.evaluate("""() => ({ll: (EZ.cur || []).some(c => /^(緯度|経度)$/.test(c.column || '')), n: (EZ.cur || []).length,
      miss: (document.querySelector('#ez47Rev .ez47-miss') || {textContent: ''}).textContent, pt: [...document.querySelectorAll('#ez47Rev [data-a47="filt"], #ez47SaveBox .ez47-sm span')].map(b => b.textContent.replace(/\\s+/g, ' ').trim()).join('・'),
      self: (() => { const d = document.getElementById('ez48Detail'), f = d && d.querySelector('.ez47-b.fix:not([aria-pressed=true])'), b = d && d.querySelector('.ez47-b.self:not([aria-pressed=true])'); if (!b || !f) return null;
        return [b.classList.contains('dz-btn--primary'), f.classList.contains('dz-btn--primary'), getComputedStyle(b).backgroundColor, getComputedStyle(f).backgroundColor]; })()})""")
    check(f"{tag} M11→v4.8 見本 1: 緯度と経度の入れ違いの行が無い時は、結果に「まちがい 5 つのうち、見つからなかった 1 つ」を書く（行 {r['n']}・緯度経度の行 {r['ll']}）",
          (not r["ll"] and "まちがい 5 つのうち、見つからなかった 1 つ" in r["miss"] and "緯度" in r["miss"] and "経度" in r["miss"]) or (r["ll"] and not r["miss"]), str(r)[:300])
    check(f"{tag} L8→v4.8 数え（絞り込みと状態の帯）は漢字（「選んだ 0」「未選択 N」・かなの「えらんだ」なし）→r7（U-3: 「決めた 0」「まだ決めていない N」）", f"決めた 0" in r["pt"] and f"まだ決めていない {r['n']}" in r["pt"] and "えらん" not in r["pt"], r["pt"])
    check(f"{tag} L7→v4.8 「自分で直す」は「直す」より弱く見せる（「直す」がある時、「直す」は主の塗り・「自分で直す」は塗らない副の釦）",
          r["self"] is not None and not r["self"][0] and r["self"][1] and r["self"][2] != r["self"][3], str(r["self"]))
    more(pg, True)
    m7 = pg.evaluate("""() => { const d = id => { const e = document.querySelector(id); return e ? getComputedStyle(e).display : 'nil'; };
      return {dock: d('#ezDock'), todo: d('#ezHead .ez-todo-box'), save: d('#ez42SaveRow'), side: d('#ezSide'), head: d('#ezHead'),
              fx: d('#ezSideBody .ez-side-l > li.fx'), dov: d('#ezSideBody .ez41-do'), tiles: d('#ezHead .ez41-tiles'), meta: d('#ezHead .ez41-meta'), op: d('#ez41List td.op'),
              ez5: (() => { const e = document.getElementById('ez5'); return e ? [...e.querySelectorAll('*')].filter(x => x.offsetParent && [...x.childNodes].some(n => n.nodeType === 3 && /全部直す/.test(n.nodeValue))).length : -1; })()}; }""")
    check(f"{tag} M7 詳しく見る: 「次にすること」・右の「直しの操作」・保存の行は出さない（DOM に残す）・「直した表」の知らせに「全部直す」が無い・まとめと右の区画は出る",
          m7["dock"] == "none" and m7["todo"] == "none" and m7["save"] == "none" and m7["side"] != "none" and m7["head"] != "none" and m7["ez5"] == 0, str(m7))
    check(f"{tag} r4 M7 詳しく見る: 右の板の本体（列・今の値・直しの案・なぜ）は出る＝白くしない・「どうするか」・まとめの札・確かめ方の行・空の操作の列は出さない",
          m7["fx"] not in ("none", "nil") and m7["dov"] in ("none", "nil") and m7["tiles"] in ("none", "nil") and m7["meta"] in ("none", "nil") and m7["op"] in ("none", "nil"), str(m7))
    th = pg.evaluate("() => [...document.querySelectorAll('#ez41List thead th.ez47-thfix')].map(t => [t.textContent.trim(), getComputedStyle(t, '::after').content])")
    check(f"{tag} 詳しく見るの一覧の見出し「直しの案」の横に「（直した後）」（字は替えない）", len(th) == 1 and th[0][0].startswith("直しの案") and "直した後" in th[0][1], str(th))
    mg1 = pg.evaluate("() => { const e = document.getElementById('ez47MoreGl'); return e ? [e.getClientRects().length > 0, e.textContent] : null; }")
    more(pg, False)
    mg0 = pg.evaluate("() => { const e = document.getElementById('ez47MoreGl'); return e ? e.getClientRects().length > 0 : null; }")
    check(f"{tag} M7詳しく見るを開いた時だけ頭に「この中の言葉」（件目・人が確かめる所・意味の判断）・閉じると出ない",
          mg1 is not None and mg1[0] and all(w in mg1[1] for w in ("件目＝", "人が確かめる所＝", "意味の判断が要る＝")) and mg0 is False, f"{str(mg1)[:160]} {mg0}")
    pg.evaluate("() => { const tr = document.querySelector('#ez47Rev tr.ez47-it:not(.nf)'); if (tr && !tr.classList.contains('is-sel')) tr.click(); }")
    pg.wait_for_timeout(200)
    ld = [pg.evaluate(TIPTX48, f"#ez48Detail [data-a47='{a}']") or "" for a in ("fix", "self", "keep")]
    check(f"{tag} v4.8 3 つの釦の意味は、それぞれの釦の吹き出し（r6 の U-1・読み上げは aria-describedby）に（「次に」の帯と同じ指示を重ねない）",
          ld[0].startswith("直す: ") and ld[1].startswith("自分で直す: ") and ld[2].startswith("そのまま: ") and not any("1 か所ずつ見て" in x for x in ld), str(ld)[:300])

    idle()
    pg.evaluate("() => ezAgain()")
    pg.wait_for_selector("#ez47Hero", timeout=15000)
    with pg.expect_file_chooser(timeout=8000) as fc:
        pg.click("#ez47Pick")
    fc.value.set_files(files=[{"name": "公衆トイレ一覧.csv", "mimeType": "text/csv", "buffer": TOILET.encode("utf-8")}])
    pg.wait_for_selector("#ez47Ready", timeout=20000)
    pg.wait_for_timeout(500)
    pg.click("#ez47Go")
    pg.wait_for_selector("#ez47Rev .ez47-items", timeout=240000)
    w0 = pg.evaluate("""() => [EZ47.vstate, [...document.querySelectorAll('#ez47Rev tr.ez47-it')].filter(li => EZ.cur[+li.dataset.i47].column === '全国地方公共団体コード').map(li => [!!li.querySelector('.dz-val--new'), [...li.querySelectorAll('.dz-tag--warn')].some(x => /^AI/.test(x.textContent)), !!li.querySelector('.ez48-none')]),
      (() => { const d = document.getElementById('ez48Detail'), c = d && EZ.cur[EZ47.sel]; return c && c.column === '全国地方公共団体コード' ? [!!d.querySelector('.ez47-b.fix'), !!d.querySelector('.ez47-ai'), !!d.querySelector('.ez47-nofix')] : null; })()]""")
    pg.wait_for_function("() => EZ47.vstate === 'ok' || EZ47.vstate === 'na'", timeout=30000)
    pg.wait_for_timeout(800)
    TX = """(i) => { const tr = document.querySelector(`#ez47Rev tr.ez47-it[data-i47="${i}"]`); if (!tr) return null; if (!tr.classList.contains('is-sel')) tr.click();
      const d = document.getElementById('ez48Detail'); return ['.ez47-vals', '.ez47-why', '.ez47-nofix', '.ez47-ai'].map(s => (d.querySelector(s) || {textContent: ''}).textContent).join('|'); }"""
    i0 = pg.evaluate("() => EZ.cur.findIndex(c => c.column === '全国地方公共団体コード')")
    t1 = pg.evaluate(TX, i0)
    ai = [[r["col"], r["aiEl"], bool(r["rowTag"])] for r in pg.evaluate(ROWS48)]
    check(f"{tag} M12→v4.8 照らしの間（{w0[0]}）の団体コードの行は「確かめ中…」だけ（直した後の値・AI の札・値なしを出さない・詳細の板も直すの釦・注意・値なしを出さない）",
          w0[0] != "wait" or (all(not f and not a and not n for f, a, n in w0[1]) and (w0[2] is None or not any(w0[2]))), str(w0)[:300])
    check(f"{tag} M12→v4.8 AI の印は AI の答えを使った所だけ: 決まりで見つけ AI の案が通らなかった団体コードの行（札）と詳細の板（注意）には付けない",
          all(not a and not t for col, a, t in ai if col == "全国地方公共団体コード") and any(col == "全国地方公共団体コード" for col, a, t in ai), str(ai)[:300])
    pg.click("#ez47Rev [data-a47='fixrest']")
    pg.wait_for_timeout(600)
    l9 = pg.evaluate("() => [document.getElementById('ez47NextT').textContent, document.querySelectorAll('#ez47Rev tr.ez47-it.st-todo:not(.nf)').length, document.querySelectorAll('#ez47Rev tr.ez47-it.st-todo').length]")
    check(f"{tag} r4 L9→v4.8 未選択の行に「直す」が無い時（まとめて直した後の団体コードの 5 件）、「次に」（読み上げ）は「「自分で直す」か「そのまま」から選ぶ」（「直す」と書かない）",
          "「自分で直す」か「そのまま」から選ぶ" in l9[0] and "「直す」" not in l9[0] and l9[1] == 0 and l9[2] == 5, str(l9))
    pg.evaluate(PICK48, i0)
    pg.wait_for_timeout(200)
    pg.click(f"#ez48Detail [data-i47='{i0}'][data-a47='self']")
    pg.wait_for_timeout(300)
    lab = pg.evaluate(f"() => {{ const e = document.querySelector('#ez48Detail .ez47-gall'); return e ? [e.textContent.trim(), !!document.getElementById('ez47All{i0}')] : null; }}")
    check(f"{tag} M13→v4.8 「自分で直す」の入れ口に「同じまちがいの 5 件すべてに入れる」の印", lab is not None and "同じまちがいの 5 件すべてに入れる" in lab[0] and lab[1], str(lab))
    pg.check(f"#ez47All{i0}")
    pg.fill(f"#ez47In{i0}", "131016")
    pg.click(f"#ez48Detail [data-i47='{i0}'][data-a47='selfok']")
    pg.wait_for_timeout(600)
    t2 = pg.evaluate(TX, i0)
    ap = pg.evaluate("() => EZ.cur.filter(c => c.column === '全国地方公共団体コード').map(c => { const e = EZ.applied.get(EZK(c.row, c.column)); return e ? [e.src, e.after] : null; })")
    check(f"{tag} M12→v4.8 詳細の板の字は選ぶ前と後で同じ（今の値・わけ・値なしの注意・AI の注意）", t1 is not None and t1 == t2, f"{t1} || {t2}"[:400])
    check(f"{tag} M13 印を付けて「この値にする」で、同じまちがいの 5 か所すべてが自分で入れた値（131016）になる", len(ap) == 5 and all(a == ["self", "131016"] for a in ap), str(ap))
    with pg.expect_download(timeout=10000) as dl:
        pg.click("#ez47Save")
    raw, rows = read_csv_download(dl.value)
    pg.wait_for_timeout(1200)
    m14 = pg.evaluate("() => { const e = document.querySelector('#ez47Rev .ez47-done'); if (!e) return null; const r = e.getBoundingClientRect(), s = document.getElementById('ez47SaveBox').getBoundingClientRect(); return [Math.round(r.top), Math.round(r.bottom), innerHeight, e.textContent.replace(/\\s+/g, ' ').trim(), Math.round(s.top)]; }")
    check(f"{tag} r4 M14→v4.8 保存を押すと「✓ 保存済み 〈名前〉」が画面の中（下の状態の帯に隠れない所）に出る（{m14[2] if m14 else '-'}px の高さ）",
          m14 is not None and 0 <= m14[0] and m14[1] <= min(m14[2], m14[4]) and m14[3].startswith("✓ 保存済み 直した表_"), str(m14))
    j = rows[0].index("全国地方公共団体コード")
    vals = [x[j] for x in rows[1:]]
    check(f"{tag} M13 保存した CSV の団体コードは 5 か所とも 131016", vals == ["131016"] * 5, str(vals))
    check(f"{tag} JS の誤り 0", not errs, str(errs[:3]))

VIS48 = """() => { const out = [];
  // →v4.8（r3b〜）: 読み上げだけの字（.ez47-sr・.ez48-vh・「次に」の #ez47Next＝画面の外の 1px）も外す
  const vis = el => { const r = el.getBoundingClientRect(), cs = getComputedStyle(el); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !el.closest('details:not([open]) > :not(summary)') && !el.closest('.ez47-sr, .ez48-vh, #ez47Next'); };
  for (const id of ['ez47Bar', 'ez47Main', 'ez47RunL', 'ez47Rev']){ const root = document.getElementById(id); if (!root || !root.getClientRects().length) continue;
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let t = tw.nextNode(); t; t = tw.nextNode()){ const s = t.nodeValue.replace(/\\s+/g, ' ').trim(); if (!s) continue; const el = t.parentElement; if (!el || !vis(el)) continue;
      const cs = getComputedStyle(el), tr = el.closest('.ez48-t1, .ez48-t2, .ez48-t3');
      out.push({t: s, fs: parseFloat(cs.fontSize), fw: +cs.fontWeight, tier: tr ? (tr.classList.contains('ez48-t3') ? 3 : tr.classList.contains('ez48-t2') ? 2 : 1) : 0, root: id}); } }
  return out; }"""

TIERS48 = """() => { const v = e => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.display !== 'none' && !e.closest('details:not([open]) > :not(summary)') && !e.closest('.ez48-vh, #ez47Next'); };
  const SEL = {1: '.ez48-t1, .ez47-h, .dz-btn--primary', 2: '.ez48-t2', 3: '.ez48-t3'};
  const o = {}; for (const k of [1, 2, 3]) o[k] = [...document.querySelectorAll(SEL[k].split(', ').map(s => `#ez47Main ${s}, #ez47RunL ${s}, #ez47Rev ${s}`).join(', '))].filter(v).map(e => [parseFloat(getComputedStyle(e).fontSize), +getComputedStyle(e).fontWeight, e.className.split(' ').slice(0, 2).join('.') + ' ' + e.textContent.slice(0, 12)]);
  return o; }"""
POLITE48 = _re.compile(r"ください|ません|ます[。（、]|ます$|できます|になります|構いません")
ABSTRACT48 = _re.compile(r"決まり|判断|確かめ")

def flow_v48(pg, tag):
    ""
    import time as _t
    errs = []
    pg.on("pageerror", lambda ex: errs.append("pageerror: " + str(ex)[:200]))
    pg.on("console", lambda m: errs.append("console: " + m.text[:200]) if m.type == "error" else None)
    for _ in range(120):
        act = json.loads(urllib.request.urlopen(BASE + "/api/active", timeout=20).read().decode())
        if not [r for r in act if not r.get("done")]:
            break
        _t.sleep(2)
    pg.set_viewport_size({"width": 1280, "height": 800})

    def sentences(bl):

        txt = "\n".join(b["t"] for b in bl)
        out = []
        for s in _re.split(r"[。\n]", txt):
            s = s.strip()
            if not s:
                continue
            out.append((len(_re.sub(r"「[^」]*」", "「」", s)), s))
        return out

    def measure(name):
        bl = pg.evaluate(VIS48)
        txt = " ".join(b["t"] for b in bl)
        pol = sorted(set(POLITE48.findall(txt)))
        ab = sorted(set(ABSTRACT48.findall(txt)))
        long = [s for n, s in sentences([b for b in bl if b["root"] != "ez47Bar" or True]) if n > 40]
        tiers = pg.evaluate(TIERS48)
        check(f"{tag} v4.8 W-1・W-6 {name}: 見えている字に「ください」「ません」「ます。」「できます」「構いません」が無い", not pol, f"{pol} {txt[:160]}")
        check(f"{tag} v4.8 W-3 {name}: 見えている字に抽象語（決まり・判断・確かめ）が無い", not ab, f"{ab}")
        check(f"{tag} v4.8 W-2 {name}: 40 字を超える文が無い（「」の中は 1 字）", not long, str(long[:3]))
        t1, t2, t3 = tiers["1"], tiers["2"], tiers["3"]
        body = [b for b in bl if b["tier"] == 0 and b["fs"] == 16 and b["fw"] < 600]
        check(f"{tag} v4.8 W-4→v4.8 {name}: 主・副・補の 3 段がある（主 {len(t1)}・副 {len(t2)}＋本文 {len(body)}・補 {len(t3)}）・主（見出し・主の釦・ez48-t1）は太字・副 16〜17px ふつうの太さ・補 14〜15px（足し 1: 本文 16px・床 14px）",
              t1 and (t2 or body) and t3 and all(w >= 600 for f, w, c in t1) and all(16 <= f <= 17 and w < 600 for f, w, c in t2) and all(14 <= f <= 15 for f, w, c in t3),
              f"t1 {[x for x in t1 if x[1] < 600][:3]} t2 {[x for x in t2 if not (16 <= x[0] <= 17 and x[1] < 600)][:3]} t3 {[x for x in t3 if not (14 <= x[0] <= 15)][:3]}")
        vers.append([name, pg.evaluate(VER48)])
        ds = pg.evaluate(DESC48)
        check(f"{tag} v4.8 r6 V-3 {name}: 見えるボタン（{ds[0]}）は全部 aria-describedby に吹き出しの字（ez48T<数>・空でない）", ds[0] > 0 and ds[2] == 0, str(ds))
        return bl

    vers = []

    def hits(name):

        pg.evaluate("() => { const tr = document.querySelector('#ez47Rev tr.ez47-it:not(.nf)'); if (tr && !tr.classList.contains('is-sel')) tr.click(); }")
        pg.wait_for_timeout(200)
        h0 = pg.evaluate(HIT48)
        sel = pg.evaluate("() => EZ47.sel")
        pg.click(f"#ez48Detail .ez47-b.self[data-i47='{sel}']")
        pg.wait_for_selector(f"#ez47In{sel}", timeout=5000)
        pg.wait_for_timeout(200)
        h1 = pg.evaluate(HIT48)
        pg.click(f"#ez48Detail [data-a47='selfno'][data-i47='{sel}']")
        pg.wait_for_timeout(300)
        h2 = pg.evaluate(f"() => [!!document.getElementById('ez47In{sel}'), EZ.applied.size, EZ47.sel]")
        pg.evaluate("() => window.scrollTo(0, 0)")
        pg.wait_for_timeout(200)

        g9 = pg.evaluate("""() => [...document.querySelectorAll('#ez48Detail .ez47-act .ez47-b')].map(e => (e.dataset.tip48 || '') + ' ' + (e.getAttribute('aria-describedby') || '').split(/\\s+/).filter(x => x).map(x => (document.getElementById(x) || {textContent: ''}).textContent).join(' ')).filter(t => /替えられる/.test(t)).length""")
        ok = lambda h, n: h is not None and h["n"] == 3 and len(h["hit"]) == n and all(x for _, x in h["hit"]) and ((h["below"]["note"] is not None and h["below"]["note"] >= 0) or (h["below"]["note"] is None and g9 >= 1)) and (h["below"]["use"] is None or h["below"]["use"] >= 0)
        check(f"{tag} v4.8 r4c {name} 結果の詳細の板: 3 つの釦（直す・自分で直す・そのまま）の真ん中を押すとその釦に当たる（重なりなし）・注「選んだ後でも替えられる…」（と、在れば「使い方」）は釦の行より下",
              ok(h0, 3) and not h0["edit"], str(h0))
        check(f"{tag} v4.8 r4c {name} 「自分で直す」を開いた後も、入れ口・「この値にする」・3 つの釦の真ん中がその物に当たる・注（と、在れば「使い方」）は釦の行より下・「やめる」で閉じ、何も入らない",
              ok(h1, 5) and h1["edit"] and not h2[0] and h2[1] == 0 and h2[2] == sel, f"{h1} {h2}")

    pg.goto(f"{BASE}/?theme=light")
    pg.wait_for_selector("#ez47Hero", timeout=20000)
    pg.wait_for_timeout(800)
    ver = pg.evaluate("() => [(document.querySelector('meta[name=demo-version]') || {}).content || '', EZ47.v]")
    check(f"{tag} v4.8 版の印（meta・EZ47.v）", ver[0].startswith(("4.8", "4.9")) and ver[1] == "4.8", str(ver))
    measure("頭の画面")

    V4 = """() => { const g = document.getElementById('ez41Tg'), l = g.querySelector('.ez47-tgl'), d = document.getElementById('ez41Dr'), cs = getComputedStyle(d);
      return [document.getElementById('ez47TgT').textContent, l ? getComputedStyle(l, '::before').content : '', g.getAttribute('aria-expanded'), d.hidden, cs.backgroundColor, cs.boxShadow, (() => { const sr = d.getBoundingClientRect(); return [d, ...d.querySelectorAll(':scope > *'), d.parentElement].filter(e => e && e.getBoundingClientRect().width * e.getBoundingClientRect().height >= 0.5 * sr.width * sr.height).some(e => { const s = getComputedStyle(e); return s.backgroundColor === 'rgb(234, 241, 251)' && s.borderLeftWidth === '4px' && s.borderLeftColor === 'rgb(27, 79, 140)' && s.borderTopWidth === '1px' && s.borderTopColor === 'rgb(201, 211, 224)'; }); })(),
        (() => { const bk = document.getElementById('ez41Back'), bs = bk ? getComputedStyle(bk) : null, a = bs ? (bs.backgroundColor.match(/[\\d.]+/g) || []).map(Number) : []; return cs.position === 'fixed' && /^rgb\\(/.test(cs.backgroundColor) && cs.boxShadow !== 'none' && d.getBoundingClientRect().height <= 0.8 * innerHeight + 2 && !!bk && !bk.hidden && bs.position === 'fixed' && a.length === 4 && a[3] > 0.05 && a[3] < 0.9; })()]; }"""

    v40 = pg.evaluate(V4)
    pg.click("#ez41Tg")
    pg.wait_for_timeout(500)
    v41 = pg.evaluate(V4)
    pg.click("#ez41Tg")
    pg.wait_for_timeout(400)
    v42 = pg.evaluate(V4)
    check(f"{tag} v4.8 r6 V-4 詳しい設定の札: 閉じて「詳しい設定を開く」▶ → 開いて「詳しい設定を閉じる」▼（→r8 K-1: 「詳細設定を開く／閉じる」）・開いた区画の地 rgb(246, 247, 249)・左に主の色 3px の線 → 閉じると元へ→r9a（T-3・S-4: 地 #eaf1fb・1px の枠 #c9d3e0・左 4px #1b4f8c）→r9g（P-2: 不透明の浮き出しの板〈r9h で地の色を白から替えた〉・影・80vh 以下・半透明の暗幕）",
          v40[0] == "詳細設定を開く" and "▶" in v40[1] and v40[2] == "false" and v41[0] == "詳細設定を閉じる" and "▼" in v41[1] and v41[2] == "true" and not v41[3]
          and v41[7] and v42[:3] == v40[:3], f"{v40} {v41} {v42}"[:400])

    u0 = pg.evaluate("() => ['ez48UseB', 'ez48UseHero', 'ez48UseRev'].filter(id => document.getElementById(id))")
    tpk = pg.evaluate(TIPTX48, "#ez47Pick") or ""
    check(f"{tag} v4.8 W-5→v4.8 r6 頭の画面: 「ⓘ 使い方」の畳みと頭の帯の「使い方」は無い（U-1）・CSV の作り方（CSV UTF-8・名前を付けて保存・.xlsx）は「ファイルを選ぶ」の吹き出しに残る（読み上げは aria-describedby）・かかる時間は右の「点検の条件」の「目安の時間」",
          not u0 and all(k in tpk for k in ("CSV UTF-8", "名前を付けて保存", ".xlsx")), f"{u0} {tpk[:200]}")
    vt = " ".join(b["t"] for b in pg.evaluate(VIS48))

    _tp = lambda s: (pg.evaluate("(s) => { const e = document.querySelector(s); return e ? (e.dataset.tip48 || '') : ''; }", s) or "") + " " + (pg.evaluate(TIPTX48, s) or "")
    tsm, tpk2 = _tp("#ez47Sample"), _tp("#ez47Pick")
    check(f"{tag} v4.8 W-5→v4.8 頭の画面: 吹き出しの説明（CSV UTF-8・名前を付けて保存・流れ）は画面の字に出ない・見本の説明（12 行・まちがい 5 つ）と使えるファイル（CSV）と目安の時間は見える→r9e（P-1 G3・G4: 見本の説明と使えるファイルは見える字か釦の吹き出しの字に在る）",
          "CSV UTF-8" not in vt and "名前を付けて保存" not in vt and "流れ:" not in vt and "12 行・まちがい 5 つ" in (vt + " " + tsm) and "CSV（.csv" in (vt + " " + tpk2) and "目安の時間" in vt, f"{vt[:200]} | sample-tip {tsm[:80]} | pick-tip {tpk2[:80]}")

    pg.hover("#ez47Pick")
    pg.wait_for_timeout(650)
    u1 = pg.evaluate("""() => { const t = (document.getElementById('ez48t-tip') || document.getElementById('ez48Tip')), b = document.getElementById('ez47Pick'); if (!t || t.hidden) return {shown: false};
      const r = t.getBoundingClientRect(), q = b.getBoundingClientRect(), cs = getComputedStyle(t), mn = Math.min(...[...t.querySelectorAll('*')].concat([t]).filter(e => e.textContent.trim()).map(e => parseFloat(getComputedStyle(e).fontSize)));
      return {shown: true, txt: t.textContent, apart: r.bottom <= q.top || r.top >= q.bottom || r.right <= q.left || r.left >= q.right, inV: r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight, pe: cs.pointerEvents, min: mn}; }""")
    pg.mouse.move(5, 5)
    pg.wait_for_timeout(300)
    u2 = pg.evaluate("() => (document.getElementById('ez48t-tip') || document.getElementById('ez48Tip')).hidden")
    check(f"{tag} v4.8 W-5→v4.8 r6 V-3 頭の画面: 「ファイルを選ぶ」に載せると吹き出しに CSV の作り方が見える（ボタンと交わらない・画面の内・押す所を塞がない・14px 以上）・離れると消える",
          u1.get("shown") and "CSV UTF-8" in u1["txt"] and u1["apart"] and u1["inV"] and u1["pe"] == "none" and u1["min"] >= 14 and u2, f"{u1} 消えた {u2}")
    ex = pg.evaluate("() => [...document.querySelectorAll('#ez47Hero .ez48-ex tbody tr')].map(p => [p.querySelector('.dz-val--old').textContent, p.querySelector('.dz-val--new').textContent, parseFloat(getComputedStyle(p.querySelector('.dz-val--new')).fontSize), p.querySelector('.dz-val--new').className])")
    check(f"{tag} v4.8 W-3・W-4→v4.8 頭の画面の例は、結果の表と同じ値の形（dz-val--old → dz-val--new・表の字 15px 以上）",
          [x[:2] for x in ex] == [["ｶﾀｶﾅ", "カタカナ"], ["０３", "03"], ["␣東町", "東町"]] and all(x[2] >= 15 and "dz-val--new" in x[3] for x in ex), str(ex))

    pg.click("#ez47Sample2")
    pg.wait_for_selector("#ez47Ready", timeout=20000)
    pg.wait_for_timeout(700)
    measure("表を選んだ後")
    rd = pg.evaluate("() => [document.getElementById('ez47Ready').innerText, document.getElementById('ez47How').textContent, document.getElementById('ez47How').tagName]")
    check(f"{tag} v4.8 W-2・W-3→v4.8 表を選んだ後: マスの数（204 マス＝12 行 × 17 列）と目安が数で出る・点検の条件は右の板（畳まない）に具体（全角・半角・空白・番号のけた）",
          "204 マス" in rd[0] and "12 行 × 17 列" in rd[0] and _re.search(r"目安 (約 \d+ 分|1 分ほど)", rd[0]) and rd[2] == "SECTION" and "全角・半角・空白・番号のけた" in rd[1], rd[0][:200])

    pg.click("#ez47Go")
    pg.wait_for_timeout(2500)
    if pg.evaluate("() => !!EZ.running"):
        bl = measure("点検中")
        tm = [b for b in bl if b["root"] == "ez47RunL" and _re.fullmatch(r"\d+ 秒", b["t"])]
        check(f"{tag} v4.8 W-2・W-4→v4.8 点検中: 経った時間の数は主（太字・本文 16px より大きい）", tm and tm[0]["fw"] >= 600 and tm[0]["fs"] > 16, str(tm))
    pg.wait_for_selector("#ez47Rev .ez47-items", timeout=300000)
    pg.wait_for_timeout(2500)
    measure("結果")
    pg.wait_for_function("() => EZ47.vstate === 'ok' || EZ47.vstate === 'na'", timeout=30000)
    pg.wait_for_timeout(300)
    od = pg.evaluate("""() => { const q = s => document.querySelector(s), r = e => e ? e.getBoundingClientRect() : null;
      const h = r(q('#ez47Rev .dz-pagehead__meta')), s = r(q('#ez47Rev tr.ez47-it.is-sel')), d = q('#ez48Detail'), v = r(d.querySelector('.ez47-vals')), a = r(d.querySelector('.ez47-act .ez47-b')), wy = r(d.querySelector('.ez47-why')), st = r(q('#ez47SaveBox'));
      const fs = s2 => parseFloat(getComputedStyle(d.querySelector(s2)).fontSize);
      return {y: [h.top, s.top, v.top, a.top].map(Math.round), x: [s.left, v.left].map(Math.round), bottom: Math.round(Math.max(h.bottom, s.bottom, v.bottom, a.bottom, wy.bottom)), H: innerHeight, stTop: Math.round(st.top), hTop: Math.round(h.top),
              fs: [d.querySelector('.ez47-vals .ez47-new') ? fs('.ez47-vals .ez47-new') : 0, fs('.ez47-why'), d.querySelector('.ez47-ai') ? fs('.ez47-ai') : 0]}; }""")
    check(f"{tag} v4.8 W-4→v4.8 結果: 目に入る順は 見出しの数（直す候補 N 件）→ 選んだ行（左）→ 詳細の値（右）→ 詳細の釦で、1280×800 の 1 画面の中（下の状態の帯に隠れない）",
          od["y"][0] < od["y"][1] and od["y"][0] < od["y"][2] < od["y"][3] and od["x"][0] < od["x"][1] and od["hTop"] >= 0 and od["bottom"] <= min(od["H"], od["stTop"]), str(od))
    check(f"{tag} v4.8 W-4→v4.8 結果の詳細の板: 直した後の値（主）＞ わけ（副）＞ AI の注意（補）の大きさ",
          od["fs"][0] > od["fs"][1] > od["fs"][2] >= 14 if od["fs"][2] else od["fs"][0] > od["fs"][1], str(od["fs"]))
    hd = pg.evaluate("""() => { const t = [...document.querySelectorAll('#ez47Rev tr.ez47-it .dz-tag--warn')].find(x => /^AI/.test(x.textContent));
      return [document.getElementById('ez47RevH').textContent, (document.querySelector('#ez47Rev .dz-pagehead__meta') || {textContent: ''}).textContent.replace(/\\s+/g, ' ').trim(), document.getElementById('ez47NextT').textContent,
              t ? t.textContent : '', t ? !!t.parentElement.querySelector('.dz-val--new, .ez48-none') : false, document.querySelector('#ez48Detail .ez47-why').textContent]; }""")
    check(f"{tag} v4.8 W-1・W-2→v4.8 結果: 見出しは名詞（「点検結果」）で数は横に（「直す候補 N 件（12 行のうち M 行）」）・「次に」（読み上げ）は数が先（「あと N 件。」）・AI の印は値の横の札（「AI の案」か「AI が見つけた所」）・わけは使える値そのもの（「1」か空欄）",
          hd[0] == "点検結果" and _re.fullmatch(r"直す候補 \d+ 件（\d+ 行のうち \d+ 行）", hd[1]) and _re.match(r"あと \d+ 件。", hd[2]) and hd[3] in ("AI の案", "AI が見つけた所") and hd[4] and "この列は「1」か空欄だけ" in hd[5], str(hd))
    hits("見本 2")

    si = pg.evaluate("() => { const tr = document.querySelector('#ez47Rev tr.ez47-it:not(.nf)'); if (tr && !tr.classList.contains('is-sel')) tr.click(); return EZ47.sel; }")
    pg.wait_for_timeout(200)
    r0 = [pg.evaluate(TIPTX48, s) or "" for s in ("#ez48Detail [data-a47='fix']", "#ez48Detail [data-a47='self']", "#ez48Detail [data-a47='keep']", "#ez47Save")]
    check(f"{tag} v4.8 W-5→v4.8 r6 結果: 3 つの釦の意味は各釦の吹き出しに残る（直す＝「直した後」・自分で直す＝「正しい値」・そのまま＝「今の値」・3 つとも「選んだ後でも替えられる」→r7「決めた後でも替えられる」・保存＝「今の値のまま入る」）・「ⓘ 使い方」の畳みは無い",
          "「直した後」" in r0[0] and "正しい値" in r0[1] and "今の値" in r0[2] and all("決めた後でも替えられる" in x for x in r0[:3]) and "今の値のまま入る" in r0[3]
          and not pg.evaluate("() => !!document.getElementById('ez48UseRev')"), str(r0)[:300])
    pg.locator("#ez48Detail .ez47-b.fix").first.click()
    pg.wait_for_timeout(500)
    pg.evaluate(PICK48, si)
    pg.wait_for_timeout(200)
    r1 = pg.evaluate("() => (document.querySelector('#ez48Detail .ez47-st') || {}).textContent || ''")
    check(f"{tag} v4.8 W-3→v4.8 結果: 選んだ後の 1 行は直した表に入る値（「直した表に「1」が入る」）（r6 で「ⓘ 使い方」の開け閉めの保ちは外した）",
          "直した表に「" in r1 and "が入る" in r1, r1)
    measure("結果（1 か所 選んだ後）")
    b = pg.locator("#ez47Rev [data-a47='fixrest']")
    if b.count():
        bt = pg.evaluate("() => [document.querySelector(\"#ez47Rev [data-a47='fixrest']\").textContent, (document.querySelector('#ez47Rev .ez47-bn') || {}).textContent || '']")
        check(f"{tag} v4.8 W-2・W-3→v4.8 まとめての釦は数を中に（「未選択の N 件をまとめて「直す」」→r7「まだ決めていない N 件をまとめて「直す」」）・残りのわけを具体（「AI の案 N 件」「直した後の値なし N 件」は、1 件ずつ選ぶ）",
              _re.fullmatch(r"まだ決めていない \d+ 件をまとめて「直す」", bt[0]) and (not bt[1] or _re.fullmatch(r"(AI の案 \d+ 件|直した後の値なし \d+ 件)(・直した後の値なし \d+ 件)?は、1 件ずつ選ぶ。", bt[1])), str(bt))
        b.click()
        pg.wait_for_timeout(700)
    with pg.expect_download(timeout=10000) as dl:
        pg.click("#ez47Save")
    pg.wait_for_timeout(1200)
    measure("保存の後")
    sv = pg.evaluate("() => [(document.querySelector('#ez47Rev .ez47-done') || {textContent: ''}).textContent.replace(/\\s+/g, ' ').trim(), document.getElementById('ez47NextT').textContent]")
    check(f"{tag} v4.8 W-3→v4.8 保存の後: 結果の頭に「✓ 保存済み 〈ファイルの名〉」・「次に」（読み上げ）は保存したファイルの名で（「…」を開いて見る）",
          sv[0].startswith("✓ 保存済み 直した表_") and "直した表_" in sv[1] and "開いて見る" in sv[1], str(sv))

    for _ in range(120):
        act = json.loads(urllib.request.urlopen(BASE + "/api/active", timeout=20).read().decode())
        if not [r for r in act if not r.get("done")]:
            break
        _t.sleep(2)
    pg.evaluate("() => ezAgain()")
    pg.wait_for_selector("#ez47Hero", timeout=15000)
    pg.click("#ez47Sample")
    pg.wait_for_selector("#ez47Ready", timeout=20000)
    pg.wait_for_timeout(500)
    pg.click("#ez47Go")
    pg.wait_for_selector("#ez47Rev .ez47-items", timeout=300000)
    pg.wait_for_function("() => EZ47.vstate === 'ok' || EZ47.vstate === 'na'", timeout=30000)
    pg.wait_for_timeout(800)
    hits("見本 1")
    vs = [v for _, v in vers]
    check(f"{tag} v4.8 r6 V-1 頭の帯の版の印 #ez48Ver は「v4.8」・14px・測った {len(vs)} 場面で同じ位置と大きさ",
          vs and all(v is not None and v[0] == "v4.8" and v[1] == 14 for v in vs) and len({tuple(v[2:]) for v in vs}) == 1, str(vers)[:400])
    check(f"{tag} v4.8 JS の誤り 0", not errs, str(errs[:3]))

NEW47 = {"v47", "v47b", "v48"}
with sync_playwright() as p:
    br = p.chromium.launch(channel="chrome", headless=True)
    for fn, tag in ((flow_main, "w1280-light"), (flow_compare, "w1600-dark"), (flow_v40, "v40"), (flow_v41, "v41"), (flow_v411, "v411"), (flow_v42, "v42"), (flow_v43, "v43"), (flow_v44, "v44"), (flow_v45, "v45"), (flow_v46, "v46"), (flow_keys, "keys"), (flow_v47, "v47"), (flow_v47b, "v47b"), (flow_v48, "v48")):
        if __import__("os").environ.get("TEST_ONLY") and tag not in __import__("os").environ["TEST_ONLY"].split(","):
            continue
        ctx = br.new_context(accept_downloads=True)
        pg = ctx.new_page()
        if tag not in NEW47:
            _g = pg.goto
            pg.goto = lambda u, _g=_g, **k: _g(u if "ez47=" in u else u + ("&" if "?" in u else "?") + "ez47=0", **k)
        try:
            fn(pg, tag)
        except Exception as e:
            check(f"{tag} 途中で止まった", False, f"{type(e).__name__}: {str(e)[:300]}")
            try:
                _shot(pg, path=str(OUT / f"{tag}-error.png"), full_page=True)
            except Exception:
                pass
        ctx.close()
    br.close()
act = json.loads(urllib.request.urlopen(BASE + "/api/active", timeout=20).read().decode())
data_scan(["/api/run/" + r["id"] for r in act], "data-after-runs")
n_ok = sum(1 for _, ok in RES if ok)
print(f"== {n_ok}/{len(RES)} PASS・SKIP {len(SKIPPED)}")
(OUT / "result.json").write_text(json.dumps({"pass": n_ok, "total": len(RES), "fails": [n for n, ok in RES if not ok], "skipped": SKIPPED}, ensure_ascii=False, indent=1), encoding="utf-8")
sys.exit(0 if n_ok == len(RES) else 1)
