"""卒業研究のデモ・研究の部品（公開版）。"""
import json, subprocess, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import ui_kit as K
APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
chk = K.Tally()
L = [{"model": "gemma4-e4b-base:q8_0", "prompt": p, "think": "on"} for p in ("L0", "L3R", "L3P")]
PLAN = {"checks": {"R": True, "R+": True, "Z": True}, "h4": ["n", "g", "c", "q", "s"], "fin": ["g0", "g4", "c0", "c4", "q0", "q4", "s0", "s4"],
        "llm": L, "sonnet": [{"prompt": "L3P"}], "combos": {"R∪L": True, "R∩L": True, "L→R": True, "R→L": True, "多数決": True}}
SAMPLES = {1: "fin1-caf5a2bb9632", 2: "fin2-dc02a795a19a"}

def call(a, path, body=None):
    req = urllib.request.Request(a.url + path, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))

def done(a, rid):
    for _ in range(1200):
        st = call(a, "/api/run/" + rid)
        if st.get("done"):
            return st
        time.sleep(0.2)
    raise SystemExit("終わらない")

def score(arm, ans):
    truth, fix, exc = ans
    cells = arm.get("cells") or []
    got = {(c["row"], c["column"]) for c in cells} - exc
    right = set()
    for c in cells:
        k = (c["row"], c["column"])
        if k not in fix:
            continue
        und = c.get("undecided") or c.get("fix") is None
        if (und if fix[k] is None else (not und and c["fix"] in fix[k])):
            right.add(k)
    return len(truth & got), len(truth - got), len(got - truth), len(right)

def answers(stem):
    o = json.loads((APP / "samples" / (stem + ".answers.json")).read_text(encoding="utf-8"))
    k = lambda x: (x["row"], x["column"])
    return ({k(x) for x in o["cells"]},
            {k(x): None if x["fix"] is None else [x["fix"], *(x.get("allowed") or [])] for x in o["cells"] if "fix" in x},
            {k(x) for x in o.get("excluded") or []})

a = K.App(APP)
try:
    for n, stem in SAMPLES.items():
        csv = (APP / "samples" / (stem + ".csv")).read_text(encoding="utf-8")
        live = done(a, call(a, "/api/run", {"csv": csv, "plan": PLAN, "ext_ok": True})["id"])
        rep = done(a, call(a, "/api/replay", {"md5": live["table_md5"], "id": live["id"]})["id"])
        ans = answers(stem)
        lv, rv = {x["key"]: x for x in live["arms"]}, {x["key"]: x for x in rep["arms"]}
        chk(len(ans[0]) > 0 and sorted(lv) == sorted(rv) and len(lv) == len(live["arms"]), f"見本 {n}: 答え {len(ans[0])} 件・実行 {len(lv)} 列と再現 {len(rv)} 列の鍵が同じ")
        chk("H4|none" in lv and len(lv["H4|none"]["cells"]) > 0, f"見本 {n}: 検査プログラムの列に指摘が在る（空どうしの一致ではない）")
        bad = []
        for k, x in lv.items():
            y = rv.get(k)
            if y is None or y["status"] != x["status"] or y["cells"] != x["cells"] or score(y, ans) != score(x, ans):
                bad.append(f"{k} 実行 {x['status']}{score(x, ans)} → 再現 {y and y['status']}{y and score(y, ans)}")
        chk(not bad, f"見本 {n}: 全部の列で 状態・セル・（見つけた, 見逃し, 誤検出, 正しく直した）が同じ" + ("" if not bad else " ／ 違う: " + " ／ ".join(bad)))
        x, y = lv.get("H4|none"), rv.get("H4|none")
        print("   H4|none 実行", score(x, ans), "再現", score(y, ans), "| 対照 Z 実行", score(lv["Z"], ans))
        chk(y["source"] == "replay" and y["match"] is True, f"見本 {n}: 検査プログラムの列は通し直して一致（{y['source']}・{y.get('match')}・{y.get('match_why')}）")
        fail = [f"{k}: {y.get('match_why')}" for k, y in rv.items() if y.get("match") is False]
        chk(not fail, f"見本 {n}: 「違う」の印の列が無い" + ("" if not fail else " ／ " + " ／ ".join(fail)))
        print("   再現の列:", " ".join(f"{k.split('|')[0]}[{y['source']},{y.get('match')}]" for k, y in rv.items()))

    rec = sorted((a.w / "runs" / live["table_md5"][:12]).glob(f"*-{live['id']}.json"))[0]
    st = json.loads(rec.read_text(encoding="utf-8"))
    fake = {**next(x for x in st["arms"] if x["key"] == "Z"), "key": "X9", "label": "知らない検査"}
    st["arms"].append(fake); rec.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    rep = done(a, call(a, "/api/replay", {"md5": live["table_md5"], "id": live["id"]})["id"])
    y = next(x for x in rep["arms"] if x["key"] == "X9")
    chk(y["source"] == "record" and y["match"] is None and "再現できない" in (y.get("match_why") or ""), f"知らない鍵の検査は再現できないと出る（{y['source']}・{y.get('match_why')}）")
finally:
    a.close()

H4ONLY = {"checks": {"R": True}, "h4": ["n", "g", "c", "q", "s"], "fin": ["g0", "g4", "s0", "s4"]}
head, *body = (APP / "samples" / (SAMPLES[2] + ".csv")).read_text(encoding="utf-8-sig").splitlines()
long_csv = "\n".join([head, *body, *body[:10]]) + "\n"
for name, mode, csv in (("30 行の表", "good", long_csv), ("答えが途中で切れる", "length_bad", (APP / "samples" / (SAMPLES[2] + ".csv")).read_text(encoding="utf-8"))):
    port = K.free()
    f = subprocess.Popen([sys.executable, "-I", "-B", str(APP / "tests" / "fake_ollama2.py"), "--port", str(port), "--mode", mode, "--extra-tags", K.EXTRA], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    a = K.App(APP, ("--ollama", f"http://127.0.0.1:{port}", "--ollama-q", f"http://127.0.0.1:{port}"))
    try:
        time.sleep(1)
        live = done(a, call(a, "/api/run", {"csv": csv, "plan": H4ONLY, "ext_ok": True})["id"])
        rep = done(a, call(a, "/api/replay", {"md5": live["table_md5"], "id": live["id"]})["id"])
        lv, rv = {x["key"]: x for x in live["arms"]}, {x["key"]: x for x in rep["arms"]}
        h4 = [x for k, x in lv.items() if k.startswith(("H4|", "FIN|")) and k != "H4|none"]
        if mode == "good":
            chk(any((x.get("parts") or {}).get("n") == 2 for x in h4), f"{name}: 2 回に分けて送った列が在る")
        else:
            chk(any(x.get("cut") for x in h4) and any(x["status"] == "length" and not x.get("cut") for x in h4), f"{name}: 切れた列（表＋ハーネス・表のみ）が在る")
        bad = [f"{k} 実行 {x['status']} → 再現 {rv[k]['status']}・{rv[k]['source']}・{rv[k].get('match_why')}" for k, x in lv.items()
               if rv[k]["status"] != x["status"] or rv[k]["cells"] != x["cells"] or rv[k].get("match") is not True or bool(rv[k].get("cut")) != bool(x.get("cut"))]
        chk(len(h4) == 8 and not bad, f"{name}: AI の {len(h4)} 列と検査の列が、通し直して一致" + ("" if not bad else " ／ " + " ／ ".join(bad)))
    finally:
        a.close(); f.terminate(); f.wait(20)
print("NG の数", chk.ng); sys.exit(1 if chk.ng else 0)
