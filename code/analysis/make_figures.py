#!/usr/bin/env python3
"""本論文の図5-1〜図5-3 を、本論文の表5-1・表5-2 の字から描くプログラム。

使い方（repo の根で）:
  python3 code/analysis/make_figures.py thesis/honbun.md <出力の dir>
標準の python で字の入った SVG を書き、rsvg-convert（librsvg）で字を線に直す。書体は「Hiragino Sans」。
同じ書体と librsvg 2.63.5 の環境では、figures/ の同じ名の file と同じ中身になる。
表と図の番号は tables.py の NUMBER・FIGURE、出力の file の名は本論文の図のリンクから取る。表の列は見出しの名で引く。
"""
import os
import re
import subprocess
import sys
import tempfile
from html import escape

from tables import FIGURE, NUMBER, plain, thesis_table

FONT = "Hiragino Sans"
INK = "#000"
GRAY = "#888"
LIGHT = "#d9d9d9"
W = 760


def tw(s, fs):
    return sum((1.0 if ord(c) > 0x2000 else 0.6) for c in s) * fs


def num(s):
    return float(s.replace("−", "-"))


def columns(md, name, want):
    """表 name（tables.py の NUMBER の名）から、見出しの名で選んだ列の行を返す。"""
    head, rows = thesis_table(md, NUMBER[name])
    at = [next((i for i, h in enumerate(head) if h == w or plain(h) == w), None) for w in want]
    if None in at:
        raise SystemExit(f"表{NUMBER[name]} に列「{want[at.index(None)]}」が無い（見出し {head}）")
    return [[r[i] for i in at] for r in rows]


def ci(s):
    s = s.strip("[]")
    a, b = s.split(",")
    return num(a.replace("+", "")), num(b.replace("+", ""))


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


def figure_f1(md):
    rows = columns(md, "f1", ("モデル", "条件", "総合 F1 値", "95% 信頼区間"))
    gs = groups(rows)
    X0, X1 = 310, 660  # F1 の 0 と 1 の x
    XV = 674  # 値の字の列
    RH, GH, TOP = 24, 27, 36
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
    s.text((X0 + X1) / 2, y_end + 42, "総合 F1 値（決定不能セルを誤検出に含める値）", FS, "middle")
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


def figure_sonnet(md):
    full = []
    for r in columns(md, "sonnet", ("モデル", "Sonnet の条件", "決定不能セルを誤検出に含める値", "決定不能セルを除く値")):   # 「差 [下, 上]」を 2 つの升に分ける
        c = r[:2]
        for x in r[2:4]:
            m = re.fullmatch(r"([+−]?[\d.]+) (\[.*\])", x)
            c += [m.group(1), m.group(2)]
        full.append(c)
    gs = groups(full)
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
    s.text(X0 + 22, 23, "決定不能セルを誤検出に含める", FS)
    s.circle(X0 + 265, 18, 4.5, False)
    s.text(X0 + 277, 23, "除く", FS)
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


def figure_order(md):
    val = {(plain(m), c): num(v) for m, c, v in columns(md, "f1", ("モデル", "条件", "総合 F1 値"))}
    conds = ["表のみ", "表＋規則", "表＋ハーネス"]
    series = [
        ("Qwen4-35B-A3B", "diamond", None),
        ("LoRA 版", "square", "6 4"),
        ("Sonnet", "triangle", "2 3"),
        ("Gemma 4 E4B", "circle", None),
    ]
    base = val[("LLM なし", "検査プログラムだけ")]
    h = 400
    s = Svg(h)
    X0, X1, Y0, Y1 = 90, 500, 350, 30  # y: 0 → Y0, 1 → Y1
    fy = lambda v: Y0 - (Y0 - Y1) * v
    xs = [X0 + 55 + (X1 - X0 - 110) * i / 2 for i in range(3)]
    for t in [0, 0.2, 0.4, 0.6, 0.8, 1.0]:
        s.line(X0, fy(t), X1, fy(t), 0.5, LIGHT)
        s.text(X0 - 8, fy(t) + 5, f"{t:.1f}", 14, "end")
    s.line(X0, Y0, X1, Y0, 1.0)
    s.line(X0, Y0, X0, Y1, 1.0)
    s.line(X0, fy(base), X1, fy(base), 1.3, INK, "1 4")
    # 字は「表＋規則」の真上に置く。左の Sonnet の印と、右の印の集まりのどちらの値にも見えない所
    s.text(xs[1], fy(base) - 9, f"検査プログラムだけ {base:.3f}", 13, "middle")
    for x, c in zip(xs, conds):
        s.text(x, Y0 + 24, c, 14, "middle")
    s.text(28, (Y0 + Y1) / 2, "総合 F1 値", 14, "middle")
    s.p[-1] = s.p[-1].replace("<text ", f'<text transform="rotate(-90 28 {(Y0 + Y1) / 2:.1f})" ', 1)
    order = sorted(series, key=lambda q: -val[(q[0], conds[2])])
    ly = {q[0]: 44 + 24 * k for k, q in enumerate(order)}   # 右端の字は値の順に縦へ離し、細い線で点と結ぶ
    off = {"Qwen4-35B-A3B": -10.5, "LoRA 版": -3.5, "Sonnet": 3.5, "Gemma 4 E4B": 10.5}
    for name, mk, dash in series:
        pts = [(x + off[name], fy(val[(name, c)])) for x, c in zip(xs, conds)]
        s.poly(pts, dash)
        ex, ey = pts[2]
        s.line(ex + 6, ey, 520, ly[name], 0.6, GRAY)
        for x, yv in pts:
            s.marker(mk, x, yv)
        s.marker(mk, 530, ly[name])
        s.text(543, ly[name] + 5, f"{name} {val[(name, conds[2])]:.3f}", 14)
        assert 543 + tw(f"{name} 0.000", 14) < W, name
    # 表のみ・表＋規則の値の字（8 つの印の全部に付ける。表＋ハーネスの 4 つは右の凡例に在る）
    put = [("Sonnet", 0, 0, 18, "middle"), ("Qwen4-35B-A3B", 0, 2, -12, "middle"),
           ("Gemma 4 E4B", 0, 8, -9, "middle"), ("LoRA 版", 0, 0, 20, "middle"),
           ("Sonnet", 1, 0, 20, "middle"), ("Qwen4-35B-A3B", 1, -18, -8, "end"),
           ("Gemma 4 E4B", 1, 10, 8, "start"), ("LoRA 版", 1, 0, 20, "middle")]
    if {(a, b) for a, b, *_ in put} != {(q[0], i) for q in series for i in (0, 1)}:
        raise SystemExit("図5-3: 値の字の無い印が在る")
    for name, c, dx, dy, an in put:
        v = val[(name, conds[c])]
        s.text(xs[c] + off[name] + dx, fy(v) + dy, f"{v:.3f}", 13, an)
    return s.out()


def outline(src, dst, png):
    subprocess.run(["rsvg-convert", "-f", "svg", "-o", dst, src], check=True)
    if png:
        subprocess.run(["rsvg-convert", "-z", "2", "-f", "png", "-o", dst[:-4] + ".png", src], check=True)


def main():
    md_path, out = sys.argv[1], sys.argv[2]
    png = "--png" in sys.argv
    os.makedirs(out, exist_ok=True)
    with open(md_path, encoding="utf-8") as f:
        md = f.read()
    with tempfile.TemporaryDirectory() as td:
        for key, fn in [("f1", figure_f1), ("sonnet", figure_sonnet), ("order", figure_order)]:
            name = re.search(rf"^!\[図{FIGURE[key]} [^\]]*\]\([^)]*/([^/)]+)\.svg\)", md, re.M).group(1)
            raw = os.path.join(td, name + "-raw.svg")
            with open(raw, "w", encoding="utf-8") as f:
                f.write(fn(md))
            outline(raw, os.path.join(out, name + ".svg"), png)
            print("ok", name)


if __name__ == "__main__":
    main()
