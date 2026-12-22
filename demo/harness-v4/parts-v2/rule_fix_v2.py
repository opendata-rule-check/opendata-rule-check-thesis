"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import argparse
import collections
import json
import re
import statistics
import sys
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

sys.dont_write_bytecode = True
V1_DIR = (Path(__file__).resolve().parents[1] / "research/investigations/"
              "2026-10-21-synthetic-eval-design/scripts")
sys.path.insert(0, str(V1_DIR))
import rule_fix as rf1
import schema as sc

from conformance.schema_index import norm_exact

RULE_FIX_V2_VERSION = "2.0-dev.rf229"
V2_MD5 = sc.md5_file(__file__)
V1_MD5 = sc.md5_file(rf1.__file__)

def nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s)

def col_values(chunk: dict, j: int) -> list[str]:
    return [r[j] for r in chunk["rows"]]

def col_mode(vals: list[str], min_share: float) -> str | None:
    ne = [v for v in vals if v != ""]
    if len(ne) < 5:
        return None
    v, n = Counter(ne).most_common(1)[0]
    return v if n / len(ne) >= min_share else None

def hamming1(a: str, b: str) -> bool:
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1

def fx_lgcode_consensus(v: str, cx: rf1.CellCtx) -> str | None:
    ""
    s = re.sub(r"\s", "", nfkc(v))
    m = col_mode(col_values(cx.chunk, cx.j), 0.8)
    if not m or not re.fullmatch(r"\d{6}", m) or rf1.lg_checkdigit(m[:5]) != m[5]:
        return None
    if not rf1.index().is_known_lg_code(m) or m == s or not hamming1(s, m):
        return None
    return m

def fx_id_charset2(v: str, cx: rf1.CellCtx) -> str | None:
    ""
    s = nfkc(v).strip()
    if rf1.ID_CHARS.match(s):
        return s
    s2 = re.sub(r"\s+", "", s)
    if not rf1.ID_CHARS.match(s2):
        return None
    lens = Counter(len(x) for k, x in enumerate(col_values(cx.chunk, cx.j)) if k != cx.i and x)
    if not lens:
        return None
    ln, n = lens.most_common(1)[0]
    return s2 if len(s2) == ln and n / sum(lens.values()) >= 0.8 else None

def fx_latlon_nondec2(v: str, cx: rf1.CellCtx) -> str | None:
    ""
    base = rf1.fx_latlon_nondec(v, cx)
    if base is None:
        return None
    digs = Counter(len(x.split(".")[1]) for k, x in enumerate(col_values(cx.chunk, cx.j))
                   if k != cx.i and re.fullmatch(r"-?\d+\.\d+", x))
    d = max(6, digs.most_common(1)[0][0]) if digs else 6
    x = float(base)
    s = re.sub(r"\s+", "", nfkc(v))
    m = re.fullmatch(r"(北緯|南緯|東経|西経|[NSEW])?(\d{1,3})[°度](\d{1,2})['′分](\d{1,2}(?:\.\d+)?)(?:\"|″|''|秒)?([NSEW])?", s)
    if m:
        x = int(m.group(2)) + int(m.group(3)) / 60 + float(m.group(4)) / 3600
        if (m.group(1) or "") in ("南緯", "西経", "S", "W") or (m.group(5) or "") in ("S", "W"):
            x = -x
    return f"{x:.{d}f}"

FIXERS2: dict[str, rf1.Fixer] = dict(rf1.FIXERS)
FIXERS2["F-LGCODE-CHECKDIGIT"] = rf1.Fixer("F-LGCODE-CHECKDIGIT", fx_lgcode_consensus, ("MIC-LGCODE-04",),
                                           "項目の説明（管理主体の団体のコード）・rules.csv MIC-LGCODE-04＋列の多数")
FIXERS2["F-ID-CHARSET"] = rf1.Fixer("F-ID-CHARSET", fx_id_charset2, ("DA-MSODS-COM-ID",), "rules.csv DA-MSODS-COM-ID")
FIXERS2["F-LATLON-NONDEC"] = rf1.Fixer("F-LATLON-NONDEC", fx_latlon_nondec2, ("DA-GIF-444-01",),
                                       "rules.csv DA-GIF-444-01（6 桁を原則・列の桁に合わせる）")

@dataclass
class Extra:
    i: int
    j: int
    code: str
    value: str | None
    reason: str
    rule: str

HYPH_ADDR = re.compile(r"(?<=\d)[－‐‑‒–—―−ー](?=\d)")

QMARK = re.compile(r"(?<=[぀-ヿ㐀-鿿])\?|\?(?=[぀-ヿ㐀-鿿])")
FREE_TEXT = ("説明", "概要", "備考", "特記", "内容", "注意", "URL", "url")
TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")
POP = ("総人口", "男性", "女性")
AGE_M = re.compile(r"^\d+(?:-\d+)?歳(?:以上)?の男性$")
AGE_F = re.compile(r"^\d+(?:-\d+)?歳(?:以上)?の女性$")

def _items(chunk: dict, prof: dict) -> list[str]:
    cols = {c.get("name"): c for c in prof.get("columns") or []}
    return [((cols.get(norm_exact(h)) or {}).get("item") or h) for h in chunk["columns"]]

def _lg_name_ok(name: str, code: str) -> bool | None:
    info = rf1.index().lg_info(code)
    if not info or info.get("source") != "municipalities":
        return None
    n = re.sub(r"[\s　]", "", nfkc(name))
    pref, nm = nfkc(info.get("pref_name", "")), nfkc(info.get("name", ""))
    if n in {nm, pref + nm}:
        return True
    rest = n[len(pref):] if pref and n.startswith(pref) else n
    return re.sub(r"^[^\d]{1,6}?郡", "", rest) == nm

def x_newline(chunk, items):
    ""
    out = []
    for i, r in enumerate(chunk["rows"]):
        for j, v in enumerate(r):
            if re.search(r"[\r\n]", v):
                out.append(Extra(i, j, "S-FIELD-NEWLINE", rf1.fx_newline(v, None), "", "DA-MSODS-COM-04"))
    return out

def x_lg_code_name(chunk, items):
    ""
    if "全国地方公共団体コード" not in items or "地方公共団体名" not in items:
        return []
    jc, jn = items.index("全国地方公共団体コード"), items.index("地方公共団体名")
    codes = [nfkc(r[jc]).strip() for r in chunk["rows"]]
    names = [r[jn] for r in chunk["rows"]]
    cm, nm = col_mode(codes, 0.6), col_mode(names, 0.6)
    mode_ok = bool(cm and nm and _lg_name_ok(nm, cm))
    checked = [(i, c, n, _lg_name_ok(n, c)) for i, (c, n) in enumerate(zip(codes, names))
               if c and n and re.fullmatch(r"\d{6}", c)]
    bad = [x for x in checked if x[3] is False]
    if not checked or len(bad) / len(checked) > 0.5:
        return []
    out = []
    for i, c, n, ok in checked:
        if ok is None or ok:
            continue
        if mode_ok and c != cm and n == nm:
            out.append(Extra(i, jc, "R2-LG-CODE-NAME", cm, "", "項目の説明（管理主体のコード）・No.24"))
        elif mode_ok and n != nm and c == cm:
            out.append(Extra(i, jn, "R2-LG-CODE-NAME", nm, "", "項目の説明（管理主体の団体名）・No.6"))
        else:
            out.append(Extra(i, jc, "R2-LG-CODE-NAME", None, "どちらが誤りか決まらない", "項目の説明"))
    return out

def _tmin(s: str):
    m = TIME_RE.match(nfkc(s).strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    return (h * 60 + mi, m.group(3)) if h < 24 and mi < 60 else None

TIME_PAIRS = (("終了", "開始"), ("閉所", "開所"))

def x_time_12h(chunk, items):
    ""
    out = []
    for je, h in enumerate(items):
        if not h or ("時間" not in h and "時刻" not in h):
            continue
        hs = next((h.replace(a, b) for a, b in TIME_PAIRS if a in h), None)
        if hs is None or hs not in items:
            continue
        js = items.index(hs)
        for i, r in enumerate(chunk["rows"]):
            s, e = _tmin(r[js]), _tmin(r[je])
            if not s or not e:
                continue
            if e[0] < s[0] and e[0] < 720 and e[0] + 720 > s[0] and s[0] < 1020:
                t = e[0] + 720
                v = f"{t // 60:02d}:{t % 60:02d}" + (f":{e[1]}" if e[1] is not None else "")
                out.append(Extra(i, je, "R2-TIME-12H", v, "", "DA-GIF-441-03・441-05"))
    return out

def _int(s: str) -> int | None:
    x = re.sub(r",", "", nfkc(s).strip())
    return int(x) if re.fullmatch(r"\d+", x) else None

def x_total(chunk, items):
    ""
    if not all(p in items for p in POP):
        return []
    jt, jm, jf = (items.index(p) for p in POP)
    am = [j for j, h in enumerate(items) if h and AGE_M.match(h)]
    af = [j for j, h in enumerate(items) if h and AGE_F.match(h)]
    src = "定義書 04_population の項目の説明"
    out = []
    for i, r in enumerate(chunk["rows"]):
        t, m, f = (_int(r[j]) for j in (jt, jm, jf))
        if t is None or m is None or f is None or t == m + f:
            continue
        sm = [_int(r[j]) for j in am]
        sf = [_int(r[j]) for j in af]
        if am and af and None not in sm and None not in sf:
            m_ok, f_ok = sum(sm) == m, sum(sf) == f
            if m_ok and f_ok:
                out.append(Extra(i, jt, "R2-TOTAL", str(m + f), "", src))
                continue
            if not m_ok and f_ok and t - f == sum(sm):
                out.append(Extra(i, jm, "R2-TOTAL", str(t - f), "", src))
                continue
            if m_ok and not f_ok and t - m == sum(sf):
                out.append(Extra(i, jf, "R2-TOTAL", str(t - m), "", src))
                continue
        out.append(Extra(i, jt, "R2-TOTAL", None, "総人口・男性・女性のどれが誤りか決まらない", src))
    return out

def _pref_city_names() -> tuple[set[str], dict[str, set[str]]]:
    idx = rf1.index()
    prefs = set(idx.pref_names.values())
    cities: dict[str, set[str]] = collections.defaultdict(set)
    for v in idx.lg.values():
        if v.get("name") and v.get("name") != v.get("pref_name"):
            cities[v["pref_name"]].add(v["name"])
    return prefs, cities

def x_address_prefix(chunk, items):
    ""
    if "所在地_連結表記" not in items:
        return []
    j = items.index("所在地_連結表記")
    jp = items.index("所在地_都道府県") if "所在地_都道府県" in items else None
    jc = items.index("所在地_市区町村") if "所在地_市区町村" in items else None
    prefs, cities = _pref_city_names()
    pub = rf1.index().lg_info(chunk.get("lg_code"))
    vals = col_values(chunk, j)
    ne = [v for v in vals if v]
    if len(ne) < 5:
        return []
    with_pref = sum(1 for v in ne if any(v.startswith(p) for p in prefs)) / len(ne)
    out = []
    for i, v in enumerate(vals):
        if not v:
            continue
        r = chunk["rows"][i]
        P = (r[jp] if jp is not None and r[jp] else "") or ""
        C = (r[jc] if jc is not None and r[jc] else "") or ""
        if not P and pub and pub.get("pref_name"):
            P = pub["pref_name"]
        if not C and pub and pub.get("name") and pub.get("name") != pub.get("pref_name"):
            C = pub["name"]
        if not P or not C:
            continue
        has_p = v.startswith(P)
        rest = v[len(P):] if has_p else v
        if rest.startswith(C + C):
            out.append(Extra(i, j, "R2-ADDR-PREFIX", (P if has_p else "") + rest[len(C):], "", "項目の説明（連結表記）"))
            continue
        if not has_p and with_pref >= 0.6 and not any(v.startswith(p) for p in prefs) and v.startswith(C):
            out.append(Extra(i, j, "R2-ADDR-PREFIX", P + v, "", "項目の説明（連結表記）"))
            continue
        if has_p and not rest.startswith(C):
            r2 = re.sub(r"^[^\d\s]{1,6}?郡", "", rest)
            if any(r2.startswith(c) for c in cities.get(P, ())) or any(rest.startswith(c) for c in cities.get(P, ())):
                continue
            others = [x for k, x in enumerate(vals) if k != i and x]
            if jc is not None and r[jc] or (others and sum(x.startswith(P + C) for x in others) / len(others) >= 0.8):
                out.append(Extra(i, j, "R2-ADDR-PREFIX", P + C + rest, "", "項目の説明（連結表記）"))
    return out

def x_qmark(chunk, items):
    ""
    out = []
    for i, r in enumerate(chunk["rows"]):
        for j, v in enumerate(r):
            h = items[j] if j < len(items) and items[j] else ""
            if any(w in h for w in FREE_TEXT) or not QMARK.search(v):
                continue
            pat = re.compile("".join("[^?？\\s]" if ch == "?" else re.escape(ch) for ch in v))
            hits = {m.group(0) for k, w in enumerate(r) if k != j and w for m in [pat.search(w)] if m}
            val = next(iter(hits)) if len(hits) == 1 else None
            out.append(Extra(i, j, "R2-QMARK", val, "" if val else "戻す元が同じ行に無い（控える）", "COM-03"))
    return out

def x_addr_hyphen(chunk, items):
    ""
    out = []
    for j, h in enumerate(items):
        if not h or not (h.startswith("所在地_") or "住所" in h) or h.endswith(("コード", "_カナ", "_英字", "_英語")) \
                or "郵便番号" in h:
            continue

        half = re.compile(r"(?<=\d)-(?=\d)")
        for i, r in enumerate(chunk["rows"]):
            v = r[j]
            if not HYPH_ADDR.search(v):
                continue
            oth = [x for k, x in enumerate(col_values(chunk, j)) if k != i and (half.search(x) or HYPH_ADDR.search(x))]
            if len(oth) < 4 or sum(1 for x in oth if half.search(x) and not HYPH_ADDR.search(x)) / len(oth) < 0.8:
                continue
            out.append(Extra(i, j, "R2-ADDR-HYPHEN", HYPH_ADDR.sub("-", v), "", "DA-GIF-442-02＋列の書き方"))
    return out

def x_id_blank_seq(chunk, items, flags_blank):
    ""
    out = {}
    for (i, j) in flags_blank:
        vals = col_values(chunk, j)
        pts = [(k, re.fullmatch(r"(.*?)(\d+)", v)) for k, v in enumerate(vals) if v]
        if len(pts) < 5 or any(m is None for _, m in pts):
            continue
        heads = {m.group(1) for _, m in pts}
        widths = {len(m.group(2)) for _, m in pts}
        if len(heads) != 1 or len(widths) != 1:
            continue
        nums = [(k, int(m.group(2))) for k, m in pts]
        steps = {(b[1] - a[1]) - (b[0] - a[0]) for a, b in zip(nums, nums[1:])}
        if steps != {0}:
            continue
        k0, n0 = nums[0]
        out[(i, j)] = heads.pop() + str(n0 + (i - k0)).zfill(widths.pop())
    return out

def suspects(chunk, items) -> list[dict]:
    ""
    out = []
    for name in ("緯度", "経度"):
        if name not in items:
            continue
        j = items.index(name)
        xs = [(i, float(v)) for i, v in enumerate(col_values(chunk, j)) if re.fullmatch(r"-?\d+(\.\d+)?", v.strip())]
        if len(xs) < 5:
            continue
        med = statistics.median(x for _, x in xs)
        mad = statistics.median(abs(x - med) for _, x in xs)
        for i, x in xs:
            if abs(x - med) >= max(0.3, 8 * mad):
                out.append({"row": chunk["row_nos"][i], "column": chunk["columns"][j], "code": "R2-SUSPECT-LATLON",
                            "reason": "塊の中央から遠い"})
    if "名称_カナ" in items and "名称" in items:
        jk, jn = items.index("名称_カナ"), items.index("名称")
        by = collections.defaultdict(set)
        for i, r in enumerate(chunk["rows"]):
            if r[jk]:
                by[r[jk]].add(r[jn])
        for i, r in enumerate(chunk["rows"]):
            if r[jk] and len(by[r[jk]]) > 1:
                out.append({"row": chunk["row_nos"][i], "column": chunk["columns"][jk], "code": "R2-SUSPECT-KANA",
                            "reason": "同じカナが別の名称に付く"})
    for x in x_addr_hyphen(chunk, items):
        out.append({"row": chunk["row_nos"][x.i], "column": chunk["columns"][x.j], "code": "R2-SUSPECT-ADDR-HYPHEN",
                    "reason": "番地の数字の間が半角ハイフンでない（列のほかの行は半角）", "value": x.value})
    return out

EXTRA_CHECKS = [x_newline, x_lg_code_name, x_time_12h, x_total, x_address_prefix, x_qmark]

def fix_chunk_v2(chunk: dict) -> tuple[rf1.ChunkResult, list[dict]]:
    prof, c0, flags, n = rf1.cell_flags(chunk)
    res = rf1.ChunkResult(chunk["chunk_id"], n_profile=n)
    done: set = set()
    for (i, j), codes in sorted(flags.items()):
        if (i, j) in done:
            continue
        cx = rf1._ctx(chunk, prof, i, j)
        have = [c for c in codes if c in FIXERS2]
        missing = [c for c in codes if c not in FIXERS2]
        if not have:
            res.cells.append(rf1.CellResult(i, j, codes, None, "置き換えの無い番号: " + ";".join(missing)))
            continue
        v = chunk["rows"][i][j]
        subst: dict = {}
        pair = None
        bad = ""
        for code in have:
            if code == rf1.SWAP:
                other = {"緯度": "経度", "経度": "緯度"}.get(cx.item or "")
                k = cx.col_of_item(other) if other else None
                if k is None:
                    bad = code
                    break
                pair = (i, k)
                subst[pair] = chunk["rows"][i][j]
            out = FIXERS2[code].fn(v, cx)
            if out is None:
                if v != chunk["rows"][i][j]:
                    continue
                bad = code
                break
            v = out
        if bad:
            res.cells.append(rf1.CellResult(i, j, codes, None, f"置き換えで決まらない値: {bad}"))
            continue
        if v == chunk["rows"][i][j] and not pair:
            res.cells.append(rf1.CellResult(i, j, codes, None, "置き換えても値が変わらない"))
            continue
        subst[(i, j)] = v
        ok, k = rf1._verify(chunk, c0, subst, codes)
        res.n_profile += k
        if not ok:
            res.cells.append(rf1.CellResult(i, j, codes, None, "直した値がまだ旗を立てる"))
            continue
        res.cells.append(rf1.CellResult(i, j, codes, v, "", pair))
        done.add((i, j))
        if pair:
            pi, pj = pair
            res.cells.append(rf1.CellResult(pi, pj, flags.get(pair, [rf1.SWAP]), subst[pair], "", (i, j)))
            done.add(pair)

    blanks = [(c.i, c.j) for c in res.cells if c.value is None and c.codes == ["F-ID-BLANK"]]
    seq = x_id_blank_seq(chunk, None, blanks)
    for c in res.cells:
        if (c.i, c.j) in seq:
            ok, k = rf1._verify(chunk, c0, {(c.i, c.j): seq[(c.i, c.j)]}, c.codes)
            res.n_profile += k
            if ok:
                c.value, c.reason = seq[(c.i, c.j)], ""

    items = _items(chunk, prof)
    taken = {(c.i, c.j) for c in res.cells}
    for fn in EXTRA_CHECKS:
        for x in fn(chunk, items):
            if (x.i, x.j) in taken:
                continue
            val, reason = x.value, x.reason
            if val is not None:
                if val == chunk["rows"][x.i][x.j]:
                    continue
                ok, k = rf1._verify(chunk, c0, {(x.i, x.j): val}, [])
                res.n_profile += k
                if not ok:
                    val, reason = None, "直した値が新しい旗を立てる"
            res.cells.append(rf1.CellResult(x.i, x.j, [x.code], val, reason))
            taken.add((x.i, x.j))
    sus = [s for s in suspects(chunk, items)
           if (chunk["row_nos"].index(s["row"]), chunk["columns"].index(s["column"])) not in taken]
    return res, sus

def run(chunks_path: Path, out: Path) -> dict:
    if not chunks_path.exists():
        raise rf1.Stop(4, f"塊のファイルが無い: {chunks_path}")
    chunks = sc.read_chunks(chunks_path)
    outs, details, sus_all = [], [], []
    by_code: Counter = Counter()
    for ch in chunks:
        res, sus = fix_chunk_v2(ch)
        outs += rf1.rule_outs(ch, res)
        for c in sorted(res.cells, key=lambda c: (c.i, c.j)):
            details.append({"chunk_id": ch["chunk_id"], "row": ch["row_nos"][c.i], "column": ch["columns"][c.j],
                            "codes": c.codes, "fixed": c.value is not None, "reason": c.reason})
            for code in c.codes:
                by_code[(code, "直した" if c.value is not None else "決められない")] += 1
        for s in sus:
            sus_all.append({"schema": "syn-rule-suspect/1", "chunk_id": ch["chunk_id"], **s})
    stem = rf1.stem_of(out)
    md5_out = sc.write_jsonl(out, outs)
    md5_det = sc.write_jsonl(stem.with_name(stem.name + ".detail.jsonl"), details)
    md5_sus = sc.write_jsonl(stem.with_name(stem.name + ".suspect.jsonl"), sus_all)
    head = {"schema": "syn-rule-out-head/2", "rule_fix_version": RULE_FIX_V2_VERSION, "v2_md5": V2_MD5, "v1_md5": V1_MD5,
            "tool_md5": rf1.tool_md5(), "chunks_md5": sc.md5_file(chunks_path), "out_md5": md5_out,
            "detail_md5": md5_det, "suspect_md5": md5_sus,
            "by_code": {f"{k}|{v}": n for (k, v), n in sorted(by_code.items())}}
    stem.with_name(stem.name + ".head.json").write_text(json.dumps(head, ensure_ascii=False, indent=1, sort_keys=True)
                                                       + "\n", encoding="utf-8")
    return head

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("rules")
    a = sub.add_parser("run")
    a.add_argument("--chunks", required=True)
    a.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "rules":
        print(f"rule_fix_v2 {RULE_FIX_V2_VERSION} v2_md5 {V2_MD5} v1_md5 {V1_MD5}")
        for code in ("F-LGCODE-CHECKDIGIT", "F-ID-CHARSET", "F-LATLON-NONDEC"):
            print(f"  替え {code:22s} {FIXERS2[code].fn.__name__}")
        for fn in EXTRA_CHECKS + [x_id_blank_seq, suspects]:
            print(f"  足し {fn.__name__}")
        return 0
    try:
        run(Path(a.chunks), Path(a.out))
    except rf1.Stop as e:
        print(f"止めた: {e}", file=sys.stderr)
        return e.rc
    print("済（数は head.json に。塊の数は画面に出さない）")
    return 0

if __name__ == "__main__":
    sys.exit(main())
