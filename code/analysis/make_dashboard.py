#!/usr/bin/env python3
"""結果のダッシュボード（docs/dashboard/index.html）を、本論文の本文と results/ の表から作る。

使い方（repo の根で）:
  python3 make_dashboard.py --root . --out docs/dashboard/index.html

- 図と表の値は、本文（thesis/honbun.md）の表5-1〜表5-4・表4-5・表6-1・表6-2 の字をそのまま読む。
- 同じ値を results/ の csv とも照らし、1 つでも違えば書き出さずに止まる（rc 1）。
- 要約の文は表の値から組む。文が成り立つ条件が崩れた時（例: 主要仮説に「確か」が出た時）も止まる。
標準の python（3.10 以上）だけで動く。
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
from pathlib import Path

REPO = "https://github.com/opendata-rule-check/opendata-rule-check-thesis"
SONNET = "Claude Sonnet 5.5"
HARNESS = "表＋ハーネス"
CRIT_POINT, CRIT_LOW = 0.95, 0.90
E = html.escape


class Stop(SystemExit):
    def __init__(self, msg: str):
        super().__init__(f"止めた: {msg}")


# ---------- 読む ----------

def md_table(md: str, caption: str) -> tuple[str, list[str], list[list[str]]]:
    """「表5-1 …」の題の次に来る表を返す（題, 見出し, 行）。"""
    m = re.search(rf"^{re.escape(caption)} [^\n]*(?=\n+\|)", md, flags=re.M)   # 地の文の「表5-1 に…」と分ける
    if not m:
        raise Stop(f"本文に、すぐ下に表のある {caption} の題が無い")
    rows: list[list[str]] = []
    for ln in md[m.end():].split("\n"):
        if ln.startswith("|"):
            rows.append([c.strip() for c in ln.strip().strip("|").split("|")])
        elif rows:
            break
    head, body = rows[0], [r for r in rows[2:]]
    bad = [r for r in body if len(r) != len(head)]
    if bad:
        raise Stop(f"{caption} の列の数がそろわない行が {len(bad)}: {bad[0]}")
    last = [""] * len(head)
    for r in body:                      # 「同上」を上の行の字に戻す
        for i, c in enumerate(r):
            if c == "同上":
                r[i] = last[i]
        last = r
    return m.group(0), head, body


def num(s: str) -> float:
    return float(s.replace("−", "-").replace("+", ""))


def ci(s: str) -> tuple[float, float] | None:
    m = re.search(r"\[([−\-0-9.]+), ([−\-0-9.]+)\]", s)
    return (num(m.group(1)), num(m.group(2))) if m else None


def rd_csv(p: Path) -> list[dict]:
    with p.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def same(where: str, a: float | None, b: str) -> None:
    if (a is None) != (b == "") or (a is not None and abs(a - float(b)) > 5e-10):
        raise Stop(f"{where}: 本文 {a} と results/ の {b!r} が違う")


# ---------- 字 ----------

def f3(x: float) -> str:
    return f"{x:.3f}".replace("-", "−")


def d3(x: float) -> str:
    s = f"{x:+.3f}"
    return "0.000" if float(s) == 0 else s.replace("-", "−")


def rng(xs: list[float], fmt=f3) -> str:
    lo, hi = min(xs), max(xs)
    return fmt(lo) if lo == hi else f"{fmt(lo)}〜{fmt(hi)}"


def rngi(xs: list[int]) -> str:
    return str(min(xs)) if min(xs) == max(xs) else f"{min(xs)}〜{max(xs)}"


def cellhtml(s: str) -> str:
    s = E(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)


def table(head: list[str], body: list[list[str]], numeric: set[int] = frozenset(), cls: str = "") -> str:
    th = "".join(f'<th scope="col"{" class=n" if i in numeric else ""}>{cellhtml(c)}</th>' for i, c in enumerate(head))
    tr = "\n".join("<tr>" + "".join(f'<td{" class=n" if i in numeric else ""}>{cellhtml(c)}</td>'
                                    for i, c in enumerate(r)) + "</tr>" for r in body)
    return f'<div class="scroll"><table class="{cls}"><thead><tr>{th}</tr></thead>\n<tbody>\n{tr}\n</tbody></table></div>'


def details(label: str, inner: str) -> str:
    return f'<details><summary>{E(label)}</summary>\n{inner}\n</details>'


# ---------- 図 ----------

class Axis:
    def __init__(self, lo: float, hi: float, ticks: list[float], fmt):
        self.lo, self.hi, self.ticks, self.fmt = lo, hi, ticks, fmt

    def pos(self, x: float) -> float:
        if not self.lo - 1e-9 <= x <= self.hi + 1e-9:
            raise Stop(f"図の目盛の外の値 {x}")
        return (x - self.lo) / (self.hi - self.lo) * 100

    def grid(self) -> str:
        return "".join(f'<i class="g{" z" if abs(t) < 1e-9 else ""}" style="left:{self.pos(t):.3f}%"></i>' for t in self.ticks)

    def labels(self) -> str:
        return "".join(f'<span style="left:{self.pos(t):.3f}%">{self.fmt(t)}</span>' for t in self.ticks)


def nice_axis(vals: list[float], step: float, fmt, lo0: float | None = None) -> Axis:
    import math
    lo = lo0 if lo0 is not None else min(vals)
    a = math.floor(round(lo / step, 6)) if lo0 is None else round(lo0 / step)
    b = math.ceil(round(max(vals) / step, 6))
    a = min(a, 0)
    return Axis(a * step, b * step, [round(k * step, 6) for k in range(a, b + 1)], fmt)


def tick1(x: float) -> str:
    return "0" if abs(x) < 1e-9 else f"{x:.1f}".replace("-", "−")


def row(label: str, marks: str, axis: Axis, value: str, tip: list[str], cls: str = "") -> str:
    """1 行。tip は [値, 名, …]（吹き出しと読み上げの字）。"""
    return (f'<div class="r {cls}" tabindex="0" data-tip="{E(json.dumps(tip, ensure_ascii=False))}" aria-label="{E("、".join(tip))}" role="img">'
            f'<span class="l">{E(label)}</span><span class="t">{axis.grid()}{marks}</span>'
            + (f'<span class="v">{E(value)}</span>' if value is not None else "") + "</div>")


def axis_row(axis: Axis, val: bool = True) -> str:
    return (f'<div class="r ax" aria-hidden="true"><span class="l"></span><span class="t">{axis.labels()}</span>'
            + ('<span class="v"></span>' if val else "") + "</div>")


def whisker(axis: Axis, c: tuple[float, float], cls: str = "") -> str:
    a, b = axis.pos(c[0]), axis.pos(c[1])
    return f'<i class="w {cls}" style="left:{a:.3f}%;width:{b - a:.3f}%"></i>'


def dot(axis: Axis, x: float, cls: str = "") -> str:
    return f'<i class="d {cls}" style="left:{axis.pos(x):.3f}%"></i>'


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="thesis/ と results/ のある dir")
    ap.add_argument("--out", required=True)
    ap.add_argument("--css", help="様式の file（省くと台本の隣の page.css）")
    a = ap.parse_args()
    root = Path(a.root)
    md = (root / "thesis/honbun.md").read_text(encoding="utf-8")
    res = root / "results"
    css = Path(a.css or Path(__file__).resolve().parent / "page.css").read_text(encoding="utf-8")

    mv = re.search(r"^版 (v[0-9.]+)（([0-9-]+)）", md, flags=re.M)
    mt = re.search(r"^## 題\n+([^\n]+)", md, flags=re.M)
    if not (mv and mt):
        raise Stop("本文に版か題の行が無い")
    ver, date, title = mv.group(1), mv.group(2), mt.group(1).strip()

    # ---- 表5-1
    cap51, h51, b51 = md_table(md, "表5-1")
    f1 = [(m, c, num(p), ci(iv)) for m, c, p, iv in b51]
    r51 = rd_csv(res / "tables/table5-1.csv")
    if len(r51) != len(f1):
        raise Stop("表5-1 の行の数が results/ と違う")
    for (m, c, p, iv), r in zip(f1, r51):
        if (m, c) != (r["model"], r["condition"]):
            raise Stop(f"表5-1 の行の並びが results/ と違う: {m}・{c}")
        same(f"表5-1 {m}・{c}", p, r["overall_f1"])
        same(f"表5-1 {m}・{c} 下限", iv[0] if iv else None, r["ci95_low"])
        same(f"表5-1 {m}・{c} 上限", iv[1] if iv else None, r["ci95_high"])
    models = list(dict.fromkeys(m for m, *_ in f1))
    open3 = [x for x in f1 if x[1] == HARNESS and x[0] != SONNET and "探索" not in x[0]]
    son = [x for x in f1 if x[0] == SONNET]
    best = max(son, key=lambda x: x[2])
    reached = [m for m, _, p, iv in f1 if iv and p >= CRIT_POINT and iv[0] >= CRIT_LOW]
    if reached:
        raise Stop(f"「ほぼ 100%」の基準に届いた条件がある（要約の文を書き直す）: {reached}")

    # ---- 表5-2
    cap52, h52, b52 = md_table(md, "表5-2")
    df = [(m, c, num(p), ci(i1), num(q), ci(i2)) for m, c, p, i1, q, i2 in b52]
    r52 = rd_csv(res / "tables/table5-2.csv")
    if len(r52) != len(df):
        raise Stop("表5-2 の行の数が results/ と違う")
    for (m, c, p, i1, q, i2), r in zip(df, r52):
        if (m, c) != (r["model"], r["sonnet_condition"]):
            raise Stop(f"表5-2 の行の並びが results/ と違う: {m}・{c}")
        for v, k in ((p, "difference_main"), (i1[0], "ci95_low_main"), (i1[1], "ci95_high_main"),
                     (q, "difference_sub"), (i2[0], "ci95_low_sub"), (i2[1], "ci95_high_sub")):
            same(f"表5-2 {m}・{c} {k}", v, r[k])
    to_best = [x for x in df if x[1].split("（")[0] == best[1]]
    others = [x for x in df if x[1].split("（")[0] != best[1]]
    if len(to_best) != len(open3) or best[1] != HARNESS:
        raise Stop("Sonnet の最も高い条件が表＋ハーネスでない（要約の文を書き直す）")

    # ---- 表5-3
    cap53, h53, b53 = md_table(md, "表5-3")
    r53 = rd_csv(res / "tables/table5-3.csv")
    hyp = json.loads((res / "comparisons.json").read_text(encoding="utf-8"))["hypotheses"]
    if len(r53) != len(b53):
        raise Stop("表5-3 の行の数が results/ と違う")
    tests = []
    for (fam, cmp_, m, dv, p, jd), r in zip(b53, r53):
        word = jd.split("（")[0]
        same(f"表5-3 {cmp_}・{m} p", num(p), r["p_for_correction"])
        if word != r["judgement"] or m != r["model"] or ("†" in jd) != (r["below_minimum_organizations"] == "yes"):
            raise Stop(f"表5-3 の判定が results/ と違う: {cmp_}・{m}")
        iv = ci(dv)
        pt = num(dv.split(" [")[0]) if iv else None
        same(f"表5-3 {cmp_}・{m} 差", pt, r["difference_main"])
        if iv:
            same(f"表5-3 {cmp_}・{m} 下限", iv[0], r["ci95_low"]); same(f"表5-3 {cmp_}・{m} 上限", iv[1], r["ci95_high"])
        tests.append(dict(fam=fam, cmp=re.sub(r"^Sonnet: ", "", cmp_), model=m, pt=pt, ci=iv, p=p, word=word,
                          dagger="†" in jd, not_run=hyp[r["hypothesis_id"]]["not_run"]))
    prim = [t for t in tests if t["fam"].startswith("主要")]
    if any(t["word"] == "確か" for t in prim):
        raise Stop("主要仮説に「確か」がある（要約の文を書き直す）")
    H_R = [t for t in tests if t["cmp"] == "表＋ハーネス − 表＋規則"]
    R_L = [t for t in tests if t["cmp"] == "表＋規則 − 表のみ"]
    if not (H_R and all(t["word"] == "確か" for t in H_R)) or not (R_L and all(t["word"] != "確か" for t in R_L)):
        raise Stop("規則の文とハーネスの効果の判定が、要約の文と合わない")

    # ---- 表5-4
    cap54, h54, b54 = md_table(md, "表5-4")
    r54 = rd_csv(res / "tables/table5-4.csv")
    if len(r54) != len(b54):
        raise Stop("表5-4 の行の数が results/ と違う")
    prev = []
    for (m, cmp_, p, iv), r in zip(b54, r54):
        if (m, cmp_) != (r["model"], r["comparison"]):
            raise Stop(f"表5-4 の行の並びが results/ と違う: {m}・{cmp_}")
        c = ci(iv)
        same(f"表5-4 {m}・{cmp_}", num(p), r["difference"]); same(f"表5-4 {m}・{cmp_} 下限", c[0], r["ci95_low"]); same(f"表5-4 {m}・{cmp_} 上限", c[1], r["ci95_high"])
        if cmp_ == "ハーネス − 以前のハーネス":
            prev.append((m, num(p), c))

    # ---- 決定不能セル（5.5 節）
    cond = {r["condition"]: r for r in rd_csv(res / "conditions.csv")}
    und = []
    for r in rd_csv(res / "tables/sec5-5-undecidable.csv"):
        c = cond[r["condition"]]
        if (c["model"] != SONNET and c["condition_name"] == HARNESS) or c["model"] == SONNET:
            und.append((c["model"], c["condition_name"], int(r["answers_on_undecidable_cells"]), "探索" in c["role_in_thesis"] and c["model"] != SONNET))
    und_open = [x[2] for x in und if x[0] != SONNET and not x[3]]
    und_exp = [(x[0], x[2]) for x in und if x[3]]
    und_son = [x[2] for x in und if x[0] == SONNET]

    cap45, h45, b45 = md_table(md, "表4-5")
    cap61, h61, b61 = md_table(md, "表6-1")
    cap62, h62, b62 = md_table(md, "表6-2")
    data = {r[0]: r[1] for r in b45}
    n_prob = re.match(r"[0-9]+", data["問題の数（団体の数）"]).group(0)
    n_err = re.match(r"[0-9]+", data["入れた誤り"]).group(0)

    # ---------- 図1
    ax1 = Axis(0, 1, [0, .2, .4, .6, .8, 1], tick1)
    g1 = []
    for m in models:
        g1.append(f'<h3 class="gh">{E(m)}</h3>')
        for mm, c, p, iv in f1:
            if mm != m:
                continue
            bar = f'<i class="b {"on" if c == HARNESS else ""}" style="width:{ax1.pos(p):.3f}%"></i>'
            tip = [f3(p), f"{m}・{c}", f"95% 信頼区間 {f3(iv[0])}〜{f3(iv[1])}" if iv else "点推定"]
            g1.append(row(c, bar + (whisker(ax1, iv) if iv else ""), ax1, f3(p), tip))
    refs = "".join(f'<i class="ref" style="left:{ax1.pos(x):.3f}%"></i>' for x in (CRIT_LOW, CRIT_POINT))
    reftop = (f'<div class="r reft" aria-hidden="true"><span class="l"></span><span class="t">'
              f'<span class="rl" style="right:{100 - ax1.pos(CRIT_LOW):.3f}%">区間の下限 {CRIT_LOW:.2f}</span>'
              f'<span class="rr" style="left:{ax1.pos(CRIT_POINT):.3f}%">点推定 {CRIT_POINT:.2f}</span></span><span class="v"></span></div>')
    fig1 = (f'<div class="chart" style="--refs:1">{reftop}<div class="plot"><div class="r over" aria-hidden="true"><span class="l"></span><span class="t">{refs}</span><span class="v"></span></div>'
            + "\n".join(g1) + f'</div>{axis_row(ax1)}</div>')

    # ---------- 図2
    vals = [v for x in df for v in (*x[3], *x[5])]
    ax2 = nice_axis(vals, 0.1, tick1)
    pan = []
    for m in dict.fromkeys(x[0] for x in df):
        rs = []
        for mm, c, p, i1, q, i2 in df:
            if mm != m:
                continue
            marks = whisker(ax2, i1, "m") + dot(ax2, p, "m") + whisker(ax2, i2, "s") + dot(ax2, q, "s")
            tip = [d3(p), f"{m}（表＋ハーネス） − Sonnet {c}", f"主: 95% 信頼区間 {d3(i1[0])}〜{d3(i1[1])}",
                   f"副: {d3(q)}（{d3(i2[0])}〜{d3(i2[1])}）"]
            rs.append(row(c, marks, ax2, None, tip, "two"))
        pan.append(f'<div class="panel"><h3 class="gh">{E(m)}</h3>' + "\n".join(rs) + axis_row(ax2, False) + "</div>")
    fig2 = '<div class="chart panels">' + "\n".join(pan) + "</div>"

    # ---------- 図3
    eff = [("規則の文を加えた時（表＋規則 − 表のみ）", [t for t in R_L if t["ci"]]),
           ("ハーネスに替えた時（表＋ハーネス − 表＋規則）", [t for t in H_R if t["ci"]])]
    ax3 = nice_axis([v for _, ts in eff for t in ts for v in t["ci"]], 0.2, tick1)
    g3 = []
    for name, ts in eff:
        g3.append(f'<h3 class="gh">{E(name)}</h3>')
        for t in sorted(ts, key=lambda t: models.index(t["model"])):
            tip = [d3(t["pt"]), f'{t["model"]}', f'95% 信頼区間 {d3(t["ci"][0])}〜{d3(t["ci"][1])}', f'判定: {t["word"]}']
            g3.append(row(t["model"], whisker(ax3, t["ci"], "m") + dot(ax3, t["pt"], "m"), ax3, d3(t["pt"]), tip))
    fig3 = '<div class="chart">' + "\n".join(g3) + axis_row(ax3) + "</div>"
    no_ci = [t["model"] for t in H_R if not t["ci"]]

    # ---------- 判定の表（仮説 × モデル）
    jm_models = [m for m in dict.fromkeys(t["model"] for t in tests)]
    rows_j, seen = [], []
    for t in tests:
        if t["cmp"] in seen:
            continue
        seen.append(t["cmp"])
        cells = []
        for m in jm_models:
            hit = [u for u in tests if u["cmp"] == t["cmp"] and u["model"] == m]
            if not hit:
                cells.append('<td class="na">—</td>')
                continue
            u = hit[0]
            k = {"確か": "ok", "確かとは言えない": "no", "判定できない": "un"}[u["word"]]
            fam = u["fam"].split("（")[0]
            cells.append(f'<td><span class="j {k}">{E(u["word"])}{"<sup>†</sup>" if u["dagger"] else ""}{"<sup>‡</sup>" if u["not_run"] else ""}</span>'
                         f'<small>{E(fam)}</small></td>')
        rows_j.append(f'<tr><th scope="row">{E(t["cmp"])}</th>{"".join(cells)}</tr>')
    judge = ('<div class="scroll"><table class="judge"><thead><tr><th scope="col">仮説</th>'
             + "".join(f'<th scope="col">{E(m)}</th>' for m in jm_models) + "</tr></thead>\n<tbody>\n" + "\n".join(rows_j) + "\n</tbody></table></div>")

    # ---------- 図4
    ax4 = nice_axis([v for _, _, c in prev for v in c], 0.2, tick1)
    fig4 = '<div class="chart">' + "\n".join(
        row(m, whisker(ax4, c, "m") + dot(ax4, p, "m"), ax4, d3(p), [d3(p), m, f"95% 信頼区間 {d3(c[0])}〜{d3(c[1])}"]) for m, p, c in prev) + axis_row(ax4) + "</div>"

    # ---------- 図5
    ax5 = nice_axis([x[2] for x in und], 5, lambda x: f"{x:.0f}", 0)
    g5 = [f'<h3 class="gh">オープンモデル（{HARNESS}）</h3>']
    for m, c, n, ex in [x for x in und if x[0] != SONNET]:
        g5.append(row(m + ("（探索）" if ex else ""), f'<i class="b on" style="width:{ax5.pos(n):.3f}%"></i>', ax5, str(n), [str(n), f"{m}・{c}"]))
    g5.append(f'<h3 class="gh">{SONNET}</h3>')
    for m, c, n, ex in [x for x in und if x[0] == SONNET]:
        g5.append(row(c, f'<i class="b {"on" if c == HARNESS else ""}" style="width:{ax5.pos(n):.3f}%"></i>', ax5, str(n), [str(n), f"{m}・{c}"]))
    fig5 = '<div class="chart">' + "\n".join(g5) + axis_row(ax5) + "</div>"

    # ---------- 要約（表の値から組む）
    zero_in = lambda c: c[0] <= 0 <= c[1]
    n_main_pos = sum(1 for x in others if x[3][0] > 0)
    if any(x[2] < 0 for x in others) or not all(zero_in(x[3]) for x in to_best) or not all(c[0] > 0 for _, _, c in prev):
        raise Stop("差の向きか区間が、要約の文と合わない")
    sub_neg = [x for x in others if x[4] < 0]
    if len({x[1] for x in sub_neg}) > 1:
        raise Stop("副の数え方で負になる比較の相手が 2 つ以上ある（図2 の注を書き直す）")
    sub_low = [x[0] for x in to_best if x[5][1] < 0]
    q = [r[0].split(": ", 1)[1] for r in b61]
    if len(q) != 4:
        raise Stop("表6-1 の研究課題が 4 つでない")
    exp_txt = "".join(f"。{E(m)} は {n} 個" for m, n in und_exp)
    ans = [
        (q[0], f"表＋ハーネスのオープンモデル 3 つの総合 F1 値は {rng([x[2] for x in open3])}、Sonnet で最も高い条件（{best[1]}）は {f3(best[2])}。"
               f"差は {rng([x[2] for x in to_best], d3)} で、95% 信頼区間はどれも 0 を含みます。"
               + (f"決定不能セルを除く数え方（副）では、{' と '.join(sub_low)} の区間が 0 より下です。" if sub_low else "") +
               f""               f"Sonnet より高いことは、事前登録した検定では示せませんでした（主要仮説 {len(prim)} 件のうち「確か」は 0 件）。", "図1・図2・判定の表"),
        (q[1], f"規則の文を加えただけでは高くなったとは言えず、ハーネスに替えると高くなりました。表＋規則から表＋ハーネスへの改善は {len(H_R)} モデルのすべてで「確か」、"
               f"表のみから表＋規則への改善はどのモデルでも「確かとは言えない」という判定です。Sonnet の判定には注があります（判定の表の下）。", "図3・判定の表"),
        (q[2], f"測ったのはハーネス全体の効果で、部品ごとには分けていません。以前のハーネスとの差は {rng([p for _, p, _ in prev], d3)} でした（探索）。", "図4"),
        (q[3], f"決定不能セルを指した答えは、表＋ハーネスのオープンモデル 3 つで {rngi(und_open)} 個、Sonnet の {len(und_son)} 条件で {rngi(und_son)} 個でした（探索{exp_txt}）。", "図5"),
    ]
    answers = "\n".join(f'<div class="qa"><dt><b>{i}</b>{E(qq)}</dt><dd>{t}<span class="see">{E(s)}</span></dd></div>' for i, (qq, t, s) in enumerate(ans, 1))

    tiles = "\n".join(
        f'<div class="tile{" son" if m == SONNET else ""}"><span class="tl">{E(m)}</span><span class="tv">{f3(p)}</span>'
        f'<span class="ts">{E(c)}' + (f'<br>95% 信頼区間 {f3(iv[0])}〜{f3(iv[1])}' if iv else "<br>Sonnet の 6 条件で最も高い値") + "</span></div>"
        for m, c, p, iv in [*open3, best])
    if len(son) != 6:
        raise Stop("Sonnet の条件が 6 つでない（字を直す）")

    sub_txt = f"副の数え方では、Sonnet の{sub_neg[0][1]}との差 {len(sub_neg)} 個が負になります。" if sub_neg else ""
    trunc = {r["condition"]: r for r in rd_csv(res / "tables/table6-2-truncated.csv")}
    tr = [(cond[k]["model"], trunc[k]) for k in trunc if cond[k]["condition_name"] == HARNESS and cond[k]["model"] != SONNET and int(trunc[k]["truncated_attempts"]) > 0]
    tr_txt = "、".join(f'{E(m)} の表＋ハーネスは送った {r["attempts"]} 回のうち {r["truncated_attempts"]} 回' for m, r in tr)

    repo = lambda p, t: f'<a href="{REPO}/{"tree" if p.endswith("/") else "blob"}/main/{p.rstrip("/")}">{t}</a>'
    n51, n52, n53, n54 = {2}, {2, 3, 4, 5}, {4}, {2}
    page = f'''<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>結果のダッシュボード</title>
<style>
{css}
</style>
</head>
<body>
<main class="wide">
<header>
<p class="eyebrow">卒業論文 {E(ver)}（{E(date)}）の結果</p>
<h1>{E(title)}</h1>
<p class="links"><a href="../">入口の頁</a>{repo("thesis/honbun.md", "論文の本文")}{repo("results/", "表と図の元の値")}{repo("code/analysis/", "計算し直すプログラム")}</p>
</header>

<section id="answer">
<h2>総合 F1 値と、研究課題への答え</h2>
<div class="tiles">
{tiles}
</div>
<p class="scope">確証用データ {n_prob} 問題・誤り {n_err} 個での値です。結論は、改善に用いたデータと同じ作りで人工的に入れた誤りの範囲に限られます。</p>
<dl class="answers">
{answers}
</dl>
</section>

<section id="terms">
<h2>図の読み方</h2>
<dl class="terms">
<div><dt>総合 F1 値</dt><dd>誤りのセルを指し、正しい値に直せた時だけを正解と数える F1 値です。値が決まらない誤りでは、値を出さずに保留した時を正解とします。0 から 1 の値をとります。</dd></div>
<div><dt>条件</dt><dd>「表のみ」は表だけ、「表＋規則」は国の規則をまとめた文も、「表＋ハーネス」は検査プログラムと後の処理を組み合わせた自作の点検の仕組みも使います。</dd></div>
<div><dt>95% 信頼区間</dt><dd>団体を単位に 10,000 回の復元抽出をしたブートストラップの区間です。0 を含む差は、向きを決められません。差が無いことを示すものでもありません。</dd></div>
<div><dt>主と副の数え方</dt><dd>規則から正しいとも誤りとも決まらないセル（決定不能セル）を指した答えを、誤検出に数えるのが主、除くのが副です。断りの無い値は主です。</dd></div>
</dl>
</section>

<section id="f1">
<h2>図1　モデルと条件ごとの総合 F1 値</h2>
<p class="key"><span><i class="k on"></i>表＋ハーネス</span><span><i class="k"></i>ほかの条件</span><span><i class="k wh"></i>95% 信頼区間</span><span><i class="k rf"></i>「ほぼ 100%」の基準（区間の下限 {CRIT_LOW:.2f}・点推定 {CRIT_POINT:.2f}）</span></p>
{fig1}
<p class="note">基準は、点推定が 0.95 以上で、区間の下限が 0.90 以上です。届いた条件はありません。区間は、本文で点の区間を示した条件だけに付けています。Qwen4-35B-A3B の表のみと表＋規則は、本文では差だけを示しています。{tr_txt}が、文脈の長さか出力の上限で打ち切られました。値はこの打ち切りを含みます。</p>
{details(cap51, table(h51, b51, n51))}
</section>

<section id="diff">
<h2>図2　表＋ハーネスのオープンモデルと Sonnet の各条件との差</h2>
<p class="key"><span><i class="k dm"></i>主の数え方</span><span><i class="k ds"></i>副の数え方</span><span>横線は 95% 信頼区間。0 より右はオープンモデルの値が高い向きです。</span></p>
{fig2}
<p class="note">表＋ハーネス以外の {len({x[1] for x in others})} 条件との差は、主の数え方では {len(others)} 個のすべてが 0 以上で、区間が 0 より上にあるのは {n_main_pos} 個です。{sub_txt}区間は多重比較の補正の前の値で、判定は次の節の表によります。</p>
{details(cap52, table(h52, b52, n52))}
</section>

<section id="effect">
<h2>図3　規則の文とハーネスの効果</h2>
<p class="key"><span><i class="k dm"></i>総合 F1 値の差と 95% 信頼区間</span></p>
{fig3}
<p class="note">値は次の節の表5-3 にあります。{"・".join(E(m) for m in no_ci) + " は、本文では判定だけを示しています。" if no_ci else ""}</p>
</section>

<section id="tests">
<h2>事前登録した仮説の判定</h2>
<p>「確か」は、多重比較の補正の後に、事前に決めた基準を満たした比較です。「判定できない」は、決定不能セルの数え方で差の向きが割れるなど、判定の条件がそろわなかった比較です。</p>
{judge}
<p class="note">Claude Sonnet 5.5 の表＋規則と表＋ハーネスの比較の判定は、結果を見た後の決めを含みます（<a href="{REPO}/blob/main/appendix/I-registration-deviations.md">付録 I</a> の 147・153）。</p>
<p class="note">主要仮説は Holm の方法（{len(prim)} 比較）、副次仮説は Benjamini–Hochberg の方法（偽発見率 5%）、二次仮説は Holm の方法で補正しました。†は、差の出た団体の数の最小が、事前に決めた下限に届かなかった比較です。‡は、比べる相手の条件を実行しなかったので、p＝1 として補正の数に残した比較です。</p>
{details(cap53, table(h53, b53, n53))}
</section>

<section id="previous">
<h2>図4　ハーネスと以前のハーネスとの差（探索）</h2>
<p class="key"><span><i class="k dm"></i>総合 F1 値の差と 95% 信頼区間</span></p>
{fig4}
<p class="note">以前のハーネスは、本論文のハーネスより前に作った物です。検定はせず、点推定と区間だけを示します。</p>
{details(cap54, table(h54, b54, n54))}
</section>

<section id="undecidable">
<h2>図5　決定不能セルを指した答えの数</h2>
<p class="key"><span><i class="k on"></i>表＋ハーネス</span><span><i class="k"></i>ほかの条件</span></p>
{fig5}
<p class="note">値は {repo("results/tables/sec5-5-undecidable.csv", "results/tables/sec5-5-undecidable.csv")} によります（本文 5.5 節）。</p>
</section>

<section id="data">
<h2>評価に使ったデータ</h2>
{table(h45, b45, cls="kv")}
<p class="note">{E(cap45)}。問題と正解は {repo("eval-data/", "eval-data/")} にあります。</p>
</section>

<section id="limits">
<h2>主な限界</h2>
{table(h62, b62, cls="lim")}
<p class="note">{E(cap62)}。全部の限界は {repo("appendix/S-limitations-full.md", "appendix/S-limitations-full.md")} にあります。</p>
</section>

<section id="recount">
<h2>値を確かめる</h2>
<p>この頁の値は、本文の表と {repo("results/", "results/")} から読み、両方が一致した時だけ書き出しています。採点の記録から計算し直すには、repo の根で次を実行します。標準の python だけで動きます。</p>
<pre>python3 code/analysis/recount.py
python3 code/analysis/tables.py</pre>
</section>

<footer><a href="{REPO}">GitHub の置き場</a></footer>
</main>
<div id="tip" role="status" hidden></div>
<script>
(function(){{
  var tip=document.getElementById('tip');
  function fill(el){{
    var a=JSON.parse(el.getAttribute('data-tip'));tip.textContent='';
    a.forEach(function(s,i){{var n=document.createElement(i?'span':'b');n.textContent=s;tip.appendChild(n);}});
    tip.hidden=false;
  }}
  function put(x,y){{
    var w=tip.offsetWidth,h=tip.offsetHeight;
    var l=Math.min(Math.max(8,x+14),window.innerWidth-w-8),t=y-h-12;if(t<8)t=y+18;
    tip.style.left=l+'px';tip.style.top=t+'px';
  }}
  document.querySelectorAll('.r[data-tip]').forEach(function(el){{
    el.addEventListener('pointermove',function(e){{fill(el);put(e.clientX,e.clientY);}});
    el.addEventListener('pointerleave',function(){{tip.hidden=true;}});
    el.addEventListener('focus',function(){{var r=el.getBoundingClientRect();fill(el);put(r.left+r.width/2,r.top);}});
    el.addEventListener('blur',function(){{tip.hidden=true;}});
  }});
  function swipe(){{document.querySelectorAll('.scroll').forEach(function(el){{
    var over=el.scrollWidth>el.clientWidth+1;
    if(!el.offsetParent)return;
    el.classList.toggle('more',over&&el.scrollLeft+el.clientWidth<el.scrollWidth-1);
    var h=el.previousElementSibling;
    if(!h||!h.classList.contains('swipe')){{if(!over)return;h=document.createElement('p');h.className='swipe';h.textContent='表は横に動かせます →';el.parentNode.insertBefore(h,el);el.addEventListener('scroll',swipe,{{passive:true}});}}
    h.hidden=!over;
    if(over){{el.tabIndex=0;el.setAttribute('role','region');el.setAttribute('aria-label','横に動かせる表');}}else{{el.removeAttribute('tabindex');}}
  }});}}
  swipe();window.addEventListener('resize',swipe);
  document.querySelectorAll('details').forEach(function(d){{d.addEventListener('toggle',swipe);}});
  window.addEventListener('scroll',function(){{tip.hidden=true;}},{{passive:true}});
}})();
</script>
</body>
</html>
'''
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"ok {ver} 図1 {len(f1)} 行・図2 {len(df)} 行・仮説 {len(tests)}・図4 {len(prev)}・図5 {len(und)}・{len(page.encode())} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
