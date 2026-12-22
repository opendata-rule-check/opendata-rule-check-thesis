#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
VERSION = "tl1-gx-wrap-fin1/1"
ROOT = Path(__file__).resolve().parents[2]
for _p in (Path.cwd() / "code/harness-v4/runner-sonnet-fin/a", Path.cwd() / "code/harness-v4/runner-sonnet-fin/b", Path.cwd() / "code/harness-v4/runner"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import x_gx_wrap as W
import x_gx_wrap_v4 as W4
import x_gx_eout as GE

gx_batch, gx = W.gx_batch, W.gx
if W4.gx_batch is not gx_batch or GE.gx_batch is not gx_batch:
    raise SystemExit("tl1: 包みどうしの gx_batch が同じ module でない")
SETS = ("Tp", "S", "Eout")
SELF_V4_NOTE = "G-self ＋ ルール v4（fin-c (b)）: 指示の文＝x_gx_wrap_v4 の 2b（L3P-r4＋SUFFIX_FILE）・道具は G-self のまま"

def install_s() -> None:
    ""
    if getattr(gx_batch, "X_TL1_S", None):
        return
    cur = gx_batch.make_plan

    def make_plan_s(chunks_path: Path, sp, seed: int, name: str) -> dict:
        allc = [c for c in sp.sc.read_chunks(chunks_path) if c.get("set") in ("Tp", "S")]
        sets = {c["set"] for c in allc}
        if sets == {"S"}:
            if any(c.get("block") is not None for c in allc):
                raise gx_batch.Stop(4, "組 S の塊に区画がある（schema の外）")
            return GE._build(chunks_path, [dict(c, block=0) for c in allc], sp, seed, name, "S")
        if sets <= {"Tp"}:
            return cur(chunks_path, sp, seed, name)
        raise gx_batch.Stop(4, "Tp と S の塊が 1 つの file に混ざっている")

    gx_batch.make_plan = make_plan_s
    gx_batch.X_TL1_S = VERSION

def patch_self_v4() -> None:
    ""
    W4.patch_v4()
    inner = gx.prompts

    def prompts(sp, d: dict, cond: str, seed: int = 20261109):
        if cond == "G-self":
            return inner(sp, d, "G-rule", seed)
        return inner(sp, d, cond, seed)

    gx.prompts = prompts

def _chunk_set(p: str) -> str | None:
    xs = [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]
    sets = {x.get("set") for x in xs}
    return sets.pop() if len(sets) == 1 else None

def _peek(argv: list[str], flag: str, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default

def cmd_plan_self_v4(argv: list[str]) -> int:
    ""
    chunk, cond, rules = W4._take(argv, "--chunk"), W4._take(argv, "--cond"), W4._take(argv, "--rules", "v1")
    name, out = W4._take(argv, "--name"), W4._take(argv, "--out")
    if argv or not (chunk and name and out) or cond != "G-self" or rules != "v4":
        print(__doc__, file=sys.stderr)
        return 2
    patch_self_v4()
    sp = gx.load_repo()
    try:
        plan = gx_batch.make_plan(Path(chunk).resolve(), sp, sp.DEFAULT_SEED, name)
    except gx_batch.Stop as e:
        print(f"rc={e.rc} {e}", file=sys.stderr)
        return e.rc
    runs = [r for r in plan["runs"] if r["cond"] == cond]
    rule_v4 = [r for r in plan["runs"] if r["cond"] == "G-rule"]
    if len(runs) != plan["n_chunks"] or plan["n_chunks"] != 1 or len(rule_v4) != 1:
        print("1 塊・1 条件の計画にならない", file=sys.stderr)
        return 4
    if runs[0]["prompt_md5"] != rule_v4[0]["prompt_md5"]:
        print("G-self の v4 の文が G-rule の v4 の文と違う", file=sys.stderr)
        return 4
    plan["runs"] = [{**r, "i": 0} for r in runs]
    plan["x"] = {"wrap": VERSION, "cond": cond, "rules": rules, "base": W4.VERSION,
                 "note": "gx_batch.make_plan の runs を 1 つの条件に絞った・" + SELF_V4_NOTE}
    plan.pop("plan_md5", None)
    plan["plan_md5"] = gx_batch.md5_text(json.dumps(plan, ensure_ascii=False, sort_keys=True))
    Path(out).write_text(json.dumps(plan, ensure_ascii=False, indent=1))
    print(json.dumps({"plan_md5": plan["plan_md5"], "key": runs[0]["key"], "prompt_md5": runs[0]["prompt_md5"]}))
    return 0

def cmd_run_self_v4(argv: list[str]) -> int:
    ""
    rules = W4._take(argv, "--rules", "v1")
    fake_cli, sbx, cli = W4._take(argv, "--fake-cli"), W4._take(argv, "--sbx"), W4._take(argv, "--cli")
    if rules != "v4" or "--plan" not in argv:
        return 2
    plan = json.loads(Path(argv[argv.index("--plan") + 1]).read_text())
    x = plan.get("x") or {}
    if x.get("rules") != "v4" or x.get("cond") != "G-self" or x.get("wrap") != VERSION:
        print("計画が G-self ＋ v4（この包み）の物でない", file=sys.stderr)
        return 4
    patch_self_v4()
    if "--fake" in argv:
        if not fake_cli or not sbx:
            print("--fake の時は --fake-cli と --sbx が要る（本物の CLI と /private/tmp の箱を使わない）", file=sys.stderr)
            return 2
        gx.CLI, gx.SBX_ROOT = Path(fake_cli), Path(sbx)
    elif fake_cli or sbx:
        print("--fake-cli・--sbx は --fake の時だけ", file=sys.stderr)
        return 2
    elif cli:
        import hashlib
        hs = hashlib.sha256()
        with open(Path(cli).expanduser(), "rb") as f:
            for blk in iter(lambda: f.read(1 << 20), b""):
                hs.update(blk)
        if hs.hexdigest()[:12] != W4.CLI_SHA256_HEAD:
            print("--cli の sha256 が send_e5・gx の固定の値と違う。送っていない", file=sys.stderr)
            return 16
        gx.CLI = Path(cli).expanduser()
    return gx_batch.main(["run", *argv])

def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("plan", "run"):
        print(__doc__, file=sys.stderr)
        return 2
    sub, rest = argv[0], argv[1:]
    rules = _peek(rest, "--rules", "v1")
    if sub == "plan":
        ch = _peek(rest, "--chunk")
        set_ = _chunk_set(ch) if ch and Path(ch).is_file() else None
        cond = _peek(rest, "--cond")
    else:
        pp = _peek(rest, "--plan")
        try:
            plan = json.loads(Path(pp).read_text()) if pp else {}
        except (OSError, json.JSONDecodeError):
            plan = {}
        set_, cond = plan.get("set"), (plan.get("x") or {}).get("cond")
    if set_ not in SETS:
        print(f"塊の組が {SETS} の 1 つでない（混ざっている・読めない）: {set_!r}", file=sys.stderr)
        return 4
    try:
        if set_ == "Eout":
            GE.install()
        elif set_ == "S":
            install_s()
    except Exception as e:
        print(f"組の包み（{VERSION}）が入れられない: {type(e).__name__}", file=sys.stderr)
        return 4
    if rules == "v4" and cond == "G-self":
        return cmd_plan_self_v4(rest) if sub == "plan" else cmd_run_self_v4(rest)
    if rules == "v4":
        return W4.main(argv)
    return W.main(argv)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
