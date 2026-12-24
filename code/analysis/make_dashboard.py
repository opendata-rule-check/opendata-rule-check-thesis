#!/usr/bin/env python3
"""結果のダッシュボード（docs/dashboard/index.html）を、本論文の本文と results/ の記録から作る。

使い方（repo の根で）:
  python3 code/analysis/make_dashboard.py --out docs/dashboard/index.html

- 始めに tables.py と同じ照らしをする。results/ の表か本論文の表の字が、採点の記録から作った値と 1 つでも違えば、書き出さずに止まる（rc 1）。
- 図の値は採点の記録から作った値、表と「研究課題への答え」は本論文の表の字をそのまま使う。
- 図の注の文は値から組む。文が成り立つ条件が崩れた時（例: 0.95 の基準に届く条件が出た時）も止まる。
- 表と節の番号は、tables.py の NUMBER と、下の ANSWERS・LIMITS・JUDGED から取る。
標準の python（3.10 以上）だけで動く。
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

import tables as T

REPO = "https://github.com/opendata-rule-check/opendata-rule-check-thesis"
ANSWERS, LIMITS, JUDGED = "6-1", "6-2", "5.3"      # 研究課題への答えの表・限界の表の番号と、判定の節の番号
SONNET, HARNESS, PROGRAM = T.MODEL[T.SON], T.COND["table-harness"], T.COND["program-only"]
CRIT_POINT, CRIT_LOW = 0.95, 0.90
E = html.escape


class Stop(SystemExit):
    def __init__(self, msg: str):
        super().__init__(f"止めた: {msg}")


# ---------- 読む ----------

def md_table(md: str, number: str) -> tuple[str, list[str], list[list[str]]]:
    """「表{number} …」の題と、その表の（見出し, 行）。"""
    head, body = T.thesis_table(md, number)
    return re.search(rf"^表{number} [^\n]*(?=\n+\|)", md, flags=re.M).group(0), head, body


# ---------- 字 ----------

def f3(x: float) -> str:
    return f"{x:.3f}".replace("-", "−")


def d3(x: float) -> str:
    s = f"{x:+.3f}"
    return "0.000" if float(s) == 0 else s.replace("-", "−")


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
    ap.add_argument("--out", required=True)
    ap.add_argument("--css", help="様式の file（省くと台本の隣の page.css）")
    a = ap.parse_args()
    md = (T.ROOT / "thesis/honbun.md").read_text(encoding="utf-8")
    css = Path(a.css or Path(__file__).resolve().parent / "page.css").read_text(encoding="utf-8")
    mv = re.search(r"^版 (v[0-9.]+)（([0-9-]+)）", md, flags=re.M)
    mt = re.search(r"^## 題\n+([^\n]+)", md, flags=re.M)
    if not (mv and mt):
        raise Stop("本文に版か題の行が無い")
    ver, date, title = mv.group(1), mv.group(2), mt.group(1).strip()

    # ---------- 照らし（tables.py と同じ）
    d = T.Data(json.loads((T.RES / "comparisons.json").read_text(encoding="utf-8")))
    t = T.build(d)
    old = [T.path_of(k) for k, rows in t.items() if (T.RES / T.path_of(k)).read_text(encoding="utf-8") != T.to_text(rows)]
    n_checked, bad, _ = T.check_thesis(d, t)
    if old or bad:
        raise Stop(f"results/ の表 {len(old)} 個・本論文の値 {len(bad)} 個が、採点の記録から作った値と違う（python3 code/analysis/tables.py で見る）")
    cap = {k: md_table(md, no) for k, no in {**T.NUMBER, "answers": ANSWERS, "limits": LIMITS}.items()}
    ref = lambda k: f"表{T.NUMBER[k]}"

    def thesis(k: str, numeric: set[str] = frozenset(), cls: str = "") -> str:
        _, head, body = cap[k]
        return details(cap[k][0], table(head, body, {i for i, h in enumerate(head) if T.plain(h) in numeric}, cls))

    iv = lambda r, name="ci95": (r[name + "_low"], r[name + "_high"])
    f1, by = t["f1"], {r["condition_id"]: r for r in t["f1"]}
    open3 = [by[f"{m}/table-harness"] for m in T.OPEN3]
    son = [r for r in f1 if r["model"] == SONNET]
    best = max(son, key=lambda r: r["overall_f1"])
    program = by[T.PO]
    mark = lambda r: "（探索）" if r["exploratory"] else ""

    # ---------- 図1
    if any(r["overall_f1"] >= CRIT_POINT and r["ci95_low"] >= CRIT_LOW for r in f1):
        raise Stop("0.95 の基準に届いた条件がある（図1 の注を書き直す）")
    ax1 = Axis(0, 1, [0, .2, .4, .6, .8, 1], tick1)
    g1 = []
    for m in dict.fromkeys(r["model"] for r in f1):
        rs = [r for r in f1 if r["model"] == m]
        g1.append(f'<h3 class="gh">{E(m + (mark(rs[0]) if len(rs) == 1 else ""))}</h3>')
        for r in rs:
            p, c = r["overall_f1"], iv(r)
            bar = f'<i class="b {"on" if r["condition"] in (HARNESS, PROGRAM) else ""}" style="width:{ax1.pos(p):.3f}%"></i>'
            g1.append(row(r["condition"], bar + whisker(ax1, c), ax1, f3(p), [f3(p), f'{m}・{r["condition"]}', f"95% 信頼区間 {f3(c[0])}〜{f3(c[1])}", f'適合率 {f3(r["precision"])}・再現率 {f3(r["recall"])}']))
    refs = "".join(f'<i class="ref" style="left:{ax1.pos(x):.3f}%"></i>' for x in (CRIT_LOW, CRIT_POINT))
    reftop = (f'<div class="r reft" aria-hidden="true"><span class="l"></span><span class="t">'
              f'<span class="rl" style="right:{100 - ax1.pos(CRIT_LOW):.3f}%">区間の下限 {CRIT_LOW:.2f}</span>'
              f'<span class="rr" style="left:{ax1.pos(CRIT_POINT):.3f}%">点推定 {CRIT_POINT:.2f}</span></span><span class="v"></span></div>')
    fig1 = (f'<div class="chart" style="--refs:1">{reftop}<div class="plot"><div class="r over" aria-hidden="true"><span class="l"></span><span class="t">{refs}</span><span class="v"></span></div>'
            + "\n".join(g1) + f'</div>{axis_row(ax1)}</div>')
    cut = [r for r in t["runs"] if r["in_thesis"] and r["counted_as_no_answer"] >= 10]
    cut_txt = "、".join(f'{E(r["model"])} の{E(r["condition"])}で {r["counted_as_no_answer"]} 問題' for r in cut)

    # ---------- 図2・図4（2 つの数え方の差）
    def two_ways(ax: Axis, name: str, what: str, r: dict) -> str:
        m, s, a, b = r["difference_main"], r["difference_sub"], iv(r, "ci95_main"), iv(r, "ci95_sub")
        return row(name, whisker(ax, a, "m") + dot(ax, m, "m") + whisker(ax, b, "s") + dot(ax, s, "s"), ax, None,
                   [d3(m), what, f"含める: 95% 信頼区間 {d3(a[0])}〜{d3(a[1])}", f"除く: {d3(s)}（{d3(b[0])}〜{d3(b[1])}）"], "two")
    ends = lambda rs: [v for r in rs for k in ("ci95_main", "ci95_sub") for v in iv(r, k)]
    df = t["sonnet"]
    ax2 = nice_axis(ends(df), 0.1, tick1)
    fig2 = '<div class="chart panels">' + "\n".join(
        f'<div class="panel"><h3 class="gh">{E(m)}</h3>' + "\n".join(two_ways(ax2, r["sonnet_condition"] + mark(r), f'{m} の表＋ハーネス − Sonnet の{r["sonnet_condition"]}', r) for r in df if r["model"] == m) + axis_row(ax2, False) + "</div>"
        for m in dict.fromkeys(r["model"] for r in df)) + "</div>"
    five = [r for r in df if not r["exploratory"]]
    if any(r["difference_main"] < 0 for r in five):
        raise Stop("Sonnet の 5 条件との差に負がある（図2 の注を書き直す）")
    low = sorted({r["sonnet_condition"] for r in five if r["difference_sub"] < 0})
    added = [r for r in t["program"] if r["difference_main"] != ""]
    ax4 = nice_axis(ends(added), 0.05, lambda x: "0" if abs(x) < 1e-9 else f"{x:.2f}".replace("-", "−"))
    fig4 = '<div class="chart">' + "\n".join(two_ways(ax4, r["model"], f'{r["model"]} の表＋ハーネス − 検査プログラムだけ', r) for r in added) + axis_row(ax4, False) + "</div>"
    if any(not iv(r, "ci95_main")[0] <= 0 <= iv(r, "ci95_main")[1] for r in added):
        raise Stop("検査プログラムだけとの差の区間に、0 を含まない物がある（図4 の注を書き直す）")

    # ---------- 図3
    tests = [*t["primary"], *t["secondary"]]
    eff = [("規則の文を加えた時（表＋規則 − 表のみ）", [r for r in t["secondary"] if r["comparison"] == "表＋規則 − 表のみ"]), ("ハーネスに替えた時（表＋ハーネス − 表＋規則）", [r for r in t["secondary"] if r["comparison"] == "表＋ハーネス − 表＋規則"])]
    ax3 = nice_axis([v for _, rs in eff for r in rs for v in iv(r)], 0.2, tick1)
    g3 = []
    for name, rs in eff:
        if not rs:
            raise Stop(f"図3 の比較が無い: {name}")
        g3.append(f'<h3 class="gh">{E(name)}</h3>')
        for r in rs:
            m, c = r["difference_main"], iv(r)
            g3.append(row(r["model"], whisker(ax3, c, "m") + dot(ax3, m, "m"), ax3, d3(m), [d3(m), r["model"], f"95% 信頼区間 {d3(c[0])}〜{d3(c[1])}", f"判定: {T.verdict_cell(r)}"]))
    fig3 = '<div class="chart">' + "\n".join(g3) + axis_row(ax3) + "</div>"

    # ---------- 判定の表（仮説 × モデル）
    cols = [T.MODEL[m] for m in (*T.OPEN3, T.SON)]
    rows_j = []
    for c in dict.fromkeys(r["comparison"] for r in tests):
        cells = []
        for m in cols:
            r = next((r for r in tests if r["comparison"] == c and r["model"] == m), None)
            if not r:
                cells.append('<td class="na">—</td>')
                continue
            k = "un" if r["hypothesis_id"] in T.SPECIAL else {"確か": "ok", "確かとは言えない": "no", "判定できない": "un"}[r["judgement"]]
            cells.append(f'<td><span class="j {k}{" long" if k == "un" and r["hypothesis_id"] in T.SPECIAL else ""}">{E(T.verdict_cell(r))}{"<sup>‡</sup>" if r["not_run"] else ""}</span><small>{E(r["family"])}仮説</small></td>')
        rows_j.append(f'<tr><th scope="row">{E(c)}</th>{"".join(cells)}</tr>')
    judge = ('<div class="scroll"><table class="judge"><thead><tr><th scope="col">仮説</th>' + "".join(f'<th scope="col">{E(m)}</th>' for m in cols) + "</tr></thead>\n<tbody>\n" + "\n".join(rows_j) + "\n</tbody></table></div>")
    yes, no = (next(k for k, v in T.JUDGEMENT.items() if v == w) for w in ("確か", "確かとは言えない"))
    special = [r for r in tests if r["hypothesis_id"] in T.SPECIAL]

    # ---------- 図5
    und = {r["condition_id"]: r["undecidable_cells_pointed"] for r in t["detect"]}
    ax5 = nice_axis(list(und.values()), 5, lambda x: f"{x:.0f}", 0)
    g5 = []
    for m in dict.fromkeys(r["model"] for r in f1):
        g5.append(f'<h3 class="gh">{E(m)}</h3>')
        for r in (r for r in f1 if r["model"] == m):
            n = und[r["condition_id"]]
            g5.append(row(r["condition"], f'<i class="b {"on" if r["condition"] in (HARNESS, PROGRAM) else ""}" style="width:{ax5.pos(n):.3f}%"></i>', ax5, str(n), [str(n), f'{m}・{r["condition"]}']))
    fig5 = '<div class="chart">' + "\n".join(g5) + axis_row(ax5) + "</div>"

    # ---------- 研究課題への答え（本論文の表の字）
    _, ha, ba = cap["answers"]
    at = [ha.index(x) for x in ("研究課題", "答え", "根拠", "結果の強さ")]
    qa = []
    for q, ans, src, power in ([r[i] for i in at] for r in ba):
        i, q = re.fullmatch(r"(\d+)\. (.+)", q).groups()
        qa.append(f'<div class="qa"><dt><b>{i}</b>{cellhtml(q)}</dt><dd>{cellhtml(ans)}。<span class="see">本論文の{cellhtml(src)}（{cellhtml(power)}）</span></dd></div>')
    tile = lambda r, name, sub: (f'<div class="tile"><span class="tl">{E(name)}</span><span class="tv">{f3(r["overall_f1"])}</span><span class="ts">{E(sub)}<br>95% 信頼区間<br>{f3(r["ci95_low"])}〜{f3(r["ci95_high"])}</span></div>')
    tiles = "\n".join([*(tile(r, r["model"], r["condition"]) for r in open3), tile(best, SONNET, f'{best["condition"]}（{len(son)} 条件で最も高い値）'), tile(program, PROGRAM, "LLM なし（探索）")])
    data = {T.plain(r["item"]): r["value"] for r in t["data"]}
    n_prob, n_err = (re.match(r"[0-9]+", data[k]).group(0) for k in ("問題の数", "入れた誤り"))

    repo = lambda p, s: f'<a href="{REPO}/{"tree" if p.endswith("/") else "blob"}/main/{p.rstrip("/")}">{s}</a>'
    F1 = {"正しく扱った誤り", "適合率", "再現率", "総合 F1 値", "95% 信頼区間"}
    page = f"""<!doctype html>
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
<div class="tiles five">
{tiles}
</div>
<p class="scope">確証用データ {n_prob} 問題・誤り {n_err} 個での値です。結論は、改善に用いたデータと同じ作り方で人工的に入れた誤りの範囲に限られます。検査プログラムの一部はこの種類の誤りを見て作り、評価データも同じ照合プログラムを用いて作ったので、検査プログラムだけの値は実データでの成績とは読めません。</p>
<dl class="answers">
{chr(10).join(qa)}
</dl>
</section>

<section id="terms">
<h2>図の読み方</h2>
<dl class="terms">
<div><dt>総合 F1 値</dt><dd>誤りのセルを指し、正しい値に直せた時だけを正解と数える F1 値です。値が決まらない誤りでは、値を出さずに保留した時を正解とします。0 から 1 の値をとります。</dd></div>
<div><dt>条件</dt><dd>「表のみ」は表だけ、「表＋規則」は国の規則をまとめた文も渡します。「表＋ハーネス」は、検査プログラムと LLM と後の処理を組み合わせた自作の点検の仕組みを使います。「検査プログラムだけ」は、そこから LLM を外した物です。</dd></div>
<div><dt>95% 信頼区間</dt><dd>団体を単位に {d.rec["bootstrap"]["replicates"]:,} 回の復元抽出をしたブートストラップの区間です。0 を含む差は、向きを決められません。2 つの成績が同じだと示すものでもありません。</dd></div>
<div><dt>決定不能セル</dt><dd>規則から正しいとも誤りとも決まらないセルです。断りの無い値は、このセルへの指摘を誤検出に含めています。除いた値も並べて示します。</dd></div>
</dl>
</section>

<section id="f1">
<h2>図1　モデルと条件ごとの総合 F1 値</h2>
<p class="key"><span><i class="k on"></i>表＋ハーネスと、検査プログラムだけ</span><span><i class="k"></i>ほかの条件</span><span><i class="k wh"></i>95% 信頼区間</span><span><i class="k rf"></i>0.95 の基準（点推定 {CRIT_POINT:.2f}・区間の下限 {CRIT_LOW:.2f}）</span></p>
{fig1}
<p class="note">0.95 の基準は、点推定が 0.95 以上で、区間の下限が 0.90 以上であることです。届いた条件はありません。{cut_txt}は、応答が上限で切れたか読めなかったので、LLM の指摘を 0 と数えました。表＋ハーネスでは、その問題でも検査プログラムの指摘と修正が残ります。</p>
{thesis("f1", F1)}
{thesis("detect")}
{thesis("runs", {"1 回目の応答が上限で切れた問題", "指摘 0 と数えた問題", "応答を待った時間の中央値"})}
</section>

<section id="diff">
<h2>図2　表＋ハーネスのオープンモデルと Sonnet の各条件との差</h2>
<p class="key"><span><i class="k dm"></i>決定不能セルを誤検出に含める</span><span><i class="k ds"></i>除く</span><span>横線は 95% 信頼区間。0 より右はオープンモデルの値が高い向きです。</span></p>
{fig2}
<p class="note">Sonnet の表のみと表＋規則の {len({r["sonnet_condition"] for r in five})} 条件との差は、決定不能セルを含めると {len(five)} 個のすべてが 0 以上で、区間が 0 より上にあるのは {sum(r["ci95_main_low"] > 0 for r in five)} 個です。{f"除くと、Sonnet の{E('・'.join(low))}との差は負になります。" if low else ""}区間は多重比較の補正の前の値で、判定は「事前登録した仮説の判定」の表によります。</p>
{thesis("sonnet")}
</section>

<section id="effect">
<h2>図3　規則の文とハーネスの効果</h2>
<p class="key"><span><i class="k dm"></i>総合 F1 値の差と 95% 信頼区間</span></p>
{fig3}
<p class="note">値は本論文の{ref("secondary")}と同じです。</p>
</section>

<section id="program">
<h2>図4　検査プログラムだけの値と、LLM を加えた時の差（探索）</h2>
<p class="key"><span><i class="k dm"></i>決定不能セルを誤検出に含める</span><span><i class="k ds"></i>除く</span><span>横線は 95% 信頼区間。0 より右は、LLM を加えた方が高い向きです。</span></p>
{fig4}
<p class="note">検査プログラムだけの総合 F1 値は {f3(program["overall_f1"])} です。決定不能セルを含める差の区間は、{len(added)} モデルとも 0 を含みます。結果を開いた後に加えた比較なので、検定はしていません。</p>
{thesis("program")}
{thesis("types")}
</section>

<section id="tests">
<h2>事前登録した仮説の判定</h2>
<p>「{yes}」は、多重比較の補正の後に、事前に決めた基準を満たした比較です（事前登録の文書の語では「確か」）。「{no}」は、その基準を満たさなかった比較です（同じく「確かとは言えない」）。逆が正しいことを示したという意味ではありません。「判定できない」は、決定不能セルの数え方で差の向きが割れた比較です。</p>
{judge}
{"".join(f'<p class="note">{E(r["model"])} の「{E(r["comparison"])}」は、登録と異なる扱いを含みます。理由は本論文の {JUDGED} 節と、<a href="{REPO}/blob/main/appendix/I-registration-deviations.md">付録 I</a> の 147・153 にあります。</p>' for r in special)}
<p class="note">主要仮説は Holm の方法（{len(t["primary"])} 比較）、副次仮説は Benjamini–Hochberg の方法（偽発見率 5%）、追加仮説は Holm の方法で補正しました。‡は、比べる相手の条件を実行しなかったので、p＝1 として補正の数に残した比較です。</p>
{thesis("primary")}
{thesis("secondary", {"p"})}
</section>

<section id="undecidable">
<h2>図5　決定不能セルを指した数</h2>
<p class="key"><span><i class="k on"></i>表＋ハーネスと、検査プログラムだけ</span><span><i class="k"></i>ほかの条件</span></p>
{fig5}
<p class="note">値は本論文の{ref("detect")}の右端の列と同じです。</p>
</section>

<section id="data">
<h2>評価に使ったデータ</h2>
{table(cap["data"][1], cap["data"][2], cls="kv")}
<p class="note">{E(cap["data"][0])}。問題と正解は {repo("eval-data/", "eval-data/")} にあります。</p>
</section>

<section id="limits">
<h2>主な限界</h2>
{table(cap["limits"][1], cap["limits"][2], cls="lim")}
<p class="note">{E(cap["limits"][0])}。全部の限界は {repo("appendix/S-limitations-full.md", "appendix/S-limitations-full.md")} にあります。</p>
</section>

<section id="recount">
<h2>値を確かめる</h2>
<p>この頁の値は、採点の記録から計算し、本論文の表の字と一致した時だけ書き出しています。計算し直すには、repo の根で次を実行します。標準の python だけで動きます。</p>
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
"""
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"ok {ver} 照らした値 {sum(n_checked.values())}・図1 {len(f1)} 行・図2 {len(df)} 行・仮説 {len(tests)}・図4 {len(added)} 行・図5 {len(und)} 行・{len(page.encode())} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
