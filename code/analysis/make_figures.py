#!/usr/bin/env python3
"""本論文の図5-1〜図5-4 を、本論文の表5-1・表5-2・表5-4 の字から描くプログラム。

使い方（repo の根で）:
  python3 code/analysis/make_figures.py thesis/honbun.md <出力の dir>
標準の python で字の入った SVG を書き、rsvg-convert（librsvg）で字を線に直す。書体は「Hiragino Sans」。
同じ書体と librsvg 2.63.5 の環境では、figures/ の fig5-1-r3.svg・fig5-2.svg・fig5-3.svg・fig5-4.svg と同じ file ができる。
"""
import os
import re
import subprocess
import sys
import tempfile
from html import escape

FONT = "Hiragino Sans"
INK = "#000"
GRAY = "#888"
LIGHT = "#d9d9d9"
W = 760


def tw(s, fs):
    return sum((1.0 if ord(c) > 0x2000 else 0.6) for c in s) * fs


def num(s):
    return float(s.replace("−", "-"))


def read_table(md, caption_head):
    """caption_head で始まる行の後の最初の md の表を、行（セルの list）の list で返す。"""
    lines = md.splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith(caption_head))
    rows = []
    for l in lines[i + 1:]:
        if not l.strip():
            if rows:
                break
            continue
        if not l.startswith("|"):
            break
        cells = [c.strip() for c in l.strip().strip("|").split("|")]
        if set("".join(cells)) <= set("-"):
            continue
        rows.append(cells)
    return rows[0], rows[1:]


def ci(s):
    s = s.strip("[]")
    a, b = s.split(",")
    return num(a), num(b)


class Svg:
    def __init__(self, h):
        self.h = h
        self.p = []

    def text(self, x, y, s, fs=12, anchor="start", weight=400, fill=INK):
        self.p.append(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{fs}" '
                      f'font-weight="{weight}" text-anchor="{anchor}" fill="{fill}">{escape(s)}</text>')

    def line(self, x1, y1, x2, y2, sw=1.0, color=INK, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.p.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                      f'stroke="{color}" stroke-width="{sw}"{d}/>')

    def rect(self, x, y, w, h, fill=LIGHT, stroke=INK, sw=0.8):
        self.p.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                      f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def circle(self, x, y, r, filled=True):
        f = INK if filled else "#fff"
        self.p.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{f}" stroke="{INK}" stroke-width="1.2"/>')

    def marker(self, kind, x, y):
        if kind == "circle":
            self.circle(x, y, 4)
        elif kind == "square":
            self.p.append(f'<rect x="{x-4:.1f}" y="{y-4:.1f}" width="8" height="8" fill="#fff" '
                          f'stroke="{INK}" stroke-width="1.4"/>')
        elif kind == "triangle":
            self.p.append(f'<path d="M {x:.1f} {y-5:.1f} L {x+5:.1f} {y+4:.1f} L {x-5:.1f} {y+4:.1f} z" '
                          f'fill="{GRAY}" stroke="{INK}" stroke-width="1.1"/>')
        elif kind == "diamond":
            self.p.append(f'<path d="M {x:.1f} {y-5.5:.1f} L {x+5.5:.1f} {y:.1f} L {x:.1f} {y+5.5:.1f} '
                          f'L {x-5.5:.1f} {y:.1f} z" fill="{INK}" stroke="{INK}" stroke-width="1"/>')

    def poly(self, pts, dash=None, sw=1.6):
        d = " ".join(("M" if i == 0 else "L") + f" {x:.1f} {y:.1f}" for i, (x, y) in enumerate(pts))
        da = f' stroke-dasharray="{dash}"' if dash else ""
        self.p.append(f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="{sw}"{da}/>')

    def out(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{self.h}" '
                f'viewBox="0 0 {W} {self.h}"><rect width="{W}" height="{self.h}" fill="#fff"/>'
                + "".join(self.p) + "</svg>\n")


def groups(rows):
    """先頭の列（モデル）で行をまとめる（順は表のまま）。"""
    g = []
    for r in rows:
        if not g or g[-1][0] != r[0]:
            g.append((r[0], []))
        g[-1][1].append(r)
    return g


def fig5_1(md):
    head, rows = read_table(md, "表5-1 確証用データでの総合 F1 値")
    assert head[:4] == ["モデル", "条件", "総合 F1 値", "95% 信頼区間"], head
    gs = groups(rows)
    X0, X1 = 310, 660  # F1 の 0 と 1 の x
    XV = 674  # 値の字の列
    RH, GH, TOP = 26, 30, 36
    FS = 14  # 字の大きさ（14px 以上）
    h = TOP + sum(GH + RH * len(r) for _, r in gs) + 60
    s = Svg(h)
    fx = lambda v: X0 + (X1 - X0) * v
    y_end = h - 50
    for t in [0, 0.2, 0.4, 0.6, 0.8, 1.0]:
        s.line(fx(t), TOP - 6, fx(t), y_end, 0.5, LIGHT)
        s.text(fx(t), y_end + 19, f"{t:.1f}", FS, "middle")
    for t, lab in [(0.90, "0.90"), (0.95, "0.95")]:
        s.line(fx(t), TOP - 14, fx(t), y_end, 1.0, INK, "4 3")
        s.text(fx(t) + (-3 if t < 0.92 else 3), TOP - 17, lab, FS, "end" if t < 0.92 else "start")
    s.line(X0, y_end, X1, y_end, 1.0)
    s.text((X0 + X1) / 2, y_end + 42, "総合 F1 値（主の数え方）", FS, "middle")
    y = TOP
    for model, rs in gs:
        y += GH
        s.text(8, y - 8, model, 15, "start", 700)
        for r in rs:
            v = num(r[2])
            cy = y + RH / 2
            s.text(X0 - 10, cy + 5, r[1], FS, "end")
            s.rect(X0, cy - 8, fx(v) - X0, 16)
            right = fx(v)
            if r[3] != "—":
                lo, hi = ci(r[3])
                s.line(fx(lo), cy, fx(hi), cy, 1.4)
                s.line(fx(lo), cy - 5.5, fx(lo), cy + 5.5, 1.4)
                s.line(fx(hi), cy - 5.5, fx(hi), cy + 5.5, 1.4)
                right = max(right, fx(hi))
            r = list(r); r[2] = (f"{float(r[2]):.3f}" if re.fullmatch(r"\d\.\d{4,}", r[2]) else r[2])
            s.text(XV, cy + 5, r[2], FS)
            assert XV + tw(r[2], FS) < W, ("はみ出し", r)
            assert tw(r[1], FS) < X0 - 20, ("ラベルが長い", r[1])
            y += RH
    return s.out()


def fig5_2(md):
    head, rows = read_table(md, "表5-2 表＋ハーネスのオープンモデル")
    assert head == ["モデル", "Sonnet の条件", "差（主）", "95% 信頼区間（主）", "差（副）", "95% 信頼区間（副）"], head
    gs = groups(rows)
    LO, HI = -0.2, 0.3
    X0, X1 = 300, 735
    RH, GH, TOP = 28, 30, 50
    FS = 14
    h = TOP + sum(GH + RH * len(r) for _, r in gs) + 60
    s = Svg(h)
    fx = lambda v: X0 + (X1 - X0) * (v - LO) / (HI - LO)
    y_end = h - 50
    for k in range(6):
        t = round(LO + 0.1 * k, 1)
        s.line(fx(t), TOP - 6, fx(t), y_end, 0.5, LIGHT)
        s.text(fx(t), y_end + 19, f"{t:+.1f}" if t else "0", FS, "middle")
    s.line(fx(0), TOP - 6, fx(0), y_end, 1.2, INK, "4 3")
    s.line(X0, y_end, X1, y_end, 1.0)
    s.text((X0 + X1) / 2, y_end + 42, "差（オープンモデルの表＋ハーネス − Sonnet の条件）", FS, "middle")
    # 凡例
    s.circle(X0 + 10, 18, 4.5, True)
    s.text(X0 + 22, 23, "主の数え方", FS)
    s.circle(X0 + 130, 18, 4.5, False)
    s.text(X0 + 142, 23, "副の数え方", FS)
    y = TOP
    for model, rs in gs:
        y += GH
        s.text(8, y - 8, model, 15, "start", 700)
        for r in rs:
            cy = y + RH / 2
            s.text(X0 - 10, cy + 5, r[1], FS, "end")
            assert tw(r[1], FS) < X0 - 20, ("ラベルが長い", r[1])
            for k, filled, dy in [(2, True, -5), (4, False, 5)]:
                v = num(r[k])
                lo, hi = ci(r[k + 1])
                assert LO <= lo and hi <= HI, ("軸の外", r)
                s.line(fx(lo), cy + dy, fx(hi), cy + dy, 1.4 if filled else 1.1)
                s.circle(fx(v), cy + dy, 4, filled)
            y += RH
    return s.out()


def fig5_3(md):
    head, rows = read_table(md, "表5-1 確証用データでの総合 F1 値")
    val = {(r[0], r[1]): num(r[2]) for r in rows}
    conds = ["表のみ", "表＋規則", "表＋ハーネス"]
    series = [
        ("Gemma 4 E4B", "circle", None),
        ("Gemma 4 E4B（LoRA 版）", "square", "6 4"),
        ("Claude Sonnet 5.5", "triangle", "2 3"),
        ("Qwen4-35B-A3B", "diamond", None),
    ]
    h = 400
    s = Svg(h)
    X0, X1, Y0, Y1 = 90, 520, 350, 40  # y: 0 → Y0, 1 → Y1
    fy = lambda v: Y0 - (Y0 - Y1) * v
    xs = [X0 + 60 + (X1 - X0 - 120) * i / 2 for i in range(3)]
    for t in [0, 0.2, 0.4, 0.6, 0.8, 1.0]:
        s.line(X0, fy(t), X1, fy(t), 0.5, LIGHT)
        s.text(X0 - 8, fy(t) + 5, f"{t:.1f}", 14, "end")
    s.line(X0, Y0, X1, Y0, 1.0)
    s.line(X0, Y0, X0, Y1, 1.0)
    for x, c in zip(xs, conds):
        s.text(x, Y0 + 24, c, 14, "middle")
    s.text(28, (Y0 + Y1) / 2, "総合 F1 値", 14, "middle")
    s.p[-1] = s.p[-1].replace("<text ", f'<text transform="rotate(-90 28 {(Y0 + Y1) / 2:.1f})" ', 1)
    ly = 70
    for j, (name, mk, dash) in enumerate(series):
        dx = (j - 1.5) * 7  # 重なりを避けるための横のずらし
        pts = [(x + dx, fy(val[(name, c)])) for x, c in zip(xs, conds) if (name, c) in val]
        assert pts, name
        if len(pts) > 1:
            s.poly(pts, dash)
        for x, yv in pts:
            s.marker(mk, x, yv)
        # 凡例
        s.line(545, ly, 585, ly, 1.6, INK, dash) if len(pts) > 1 else None
        s.marker(mk, 565, ly)
        s.text(595, ly + 5, name.replace("Gemma 4 E4B（LoRA 版）", "LoRA 版"), 14)
        ly += 30
    return s.out()


def fig5_4(md):
    _, rows = read_table(md, "表5-4 探索の比較")
    rows = [(r[0], num(r[2]), *ci(r[3])) for r in rows if r[1] == "ハーネス − 以前のハーネス"]
    W4, H4, L, R, T = 760, 300, 230, 720, 40
    lo, hi = -0.1, 0.7
    x = lambda v: L + (v - lo) / (hi - lo) * (R - L)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W4}" height="{H4}" viewBox="0 0 {W4} {H4}" font-family="Hiragino Sans, sans-serif" font-size="13">',
         f'<rect width="{W4}" height="{H4}" fill="#fff"/>']
    yb = T + len(rows) * 50
    for i in range(0, 8):
        v = round(lo + i * 0.1, 1)
        s.append(f'<line x1="{x(v):.1f}" y1="{T-10}" x2="{x(v):.1f}" y2="{yb}" stroke="#d9d9d9" stroke-width="0.5"/>')
        s.append(f'<text x="{x(v):.1f}" y="{yb+18}" text-anchor="middle">{v:.1f}</text>')
    s.append(f'<line x1="{x(0):.1f}" y1="{T-10}" x2="{x(0):.1f}" y2="{yb}" stroke="#000" stroke-width="1"/>')
    for i, (m, d, a, b) in enumerate(rows):
        y = T + 20 + i * 50
        s.append(f'<text x="{L-10}" y="{y+4}" text-anchor="end">{m}</text>')
        s.append(f'<line x1="{x(a):.1f}" y1="{y}" x2="{x(b):.1f}" y2="{y}" stroke="#000" stroke-width="1.5"/>')
        for e in (a, b):
            s.append(f'<line x1="{x(e):.1f}" y1="{y-5}" x2="{x(e):.1f}" y2="{y+5}" stroke="#000" stroke-width="1.5"/>')
        s.append(f'<circle cx="{x(d):.1f}" cy="{y}" r="5" fill="#000"/>')
        s.append(f'<text x="{x(d):.1f}" y="{y-10}" text-anchor="middle" font-size="12">{d:.3f}</text>')
    s.append(f'<text x="{(L+R)/2:.1f}" y="{yb+40}" text-anchor="middle">総合 F1 値の差（ハーネス − 以前のハーネス）</text>')
    s.append('</svg>')
    return "\n".join(s) + "\n"


def outline(src, dst, png):
    subprocess.run(["rsvg-convert", "-f", "svg", "-o", dst, src], check=True)
    if png:
        subprocess.run(["rsvg-convert", "-z", "2", "-f", "png", "-o", dst[:-4] + ".png", src], check=True)


def main():
    md_path, out = sys.argv[1], sys.argv[2]
    png = "--png" in sys.argv
    os.makedirs(out, exist_ok=True)
    md = open(md_path, encoding="utf-8").read()
    with tempfile.TemporaryDirectory() as td:
        for name, fn in [("fig5-1-r3", fig5_1), ("fig5-2", fig5_2), ("fig5-3", fig5_3), ("fig5-4", fig5_4)]:
            raw = os.path.join(td, name + "-raw.svg")
            with open(raw, "w", encoding="utf-8") as f:
                f.write(fn(md))
            outline(raw, os.path.join(out, name + ".svg"), png)
            print("ok", name)


if __name__ == "__main__":
    main()
