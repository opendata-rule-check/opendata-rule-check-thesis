#!/usr/bin/env python3
"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
GX = Path.cwd() / "code/harness-v4/runner/agent"
RF229_BIN = Path("code/harness-v4/parts-v2/bin")
V4_DIR = Path.cwd() / "code/harness-v4/parts-v4"
VERSION = "fin-b-gx-wrap-v4/1"
RULES = ("v1", "v2", "v4")
sys.path.insert(0, str(GX))
import gx_batch
gx = gx_batch.gx
CONDS = ("G-plain", "G-rule", "G-self")
CLI_SHA256_HEAD = "1f53587e92de"

def patch_v2() -> None:
    ""
    sys.path.insert(0, str(RF229_BIN))
    import rf229_smoke
    sp2 = rf229_smoke.sp
    orig_prompts, orig_load = gx.prompts, gx.load_repo

    def load_repo():
        sp = orig_load()
        if sp is not sp2:
            raise SystemExit("rf229_smoke の syn_plan と gx の syn_plan が違う module")
        return sp

    def prompts(sp, d: dict, cond: str, seed: int = 20261109):
        if cond != "G-rule":
            return orig_prompts(sp, d, cond, seed)
        sp.register(d)
        c = sp.hb_chunk(d, seed)
        table = sp.hb.table_text(c)
        return sp.build_prompt(c, rf229_smoke.NAME) + "\n\n" + gx.SUFFIX_FILE, table

    gx.load_repo, gx.prompts = load_repo, prompts

def patch_v4() -> None:
    ""
    sys.path.insert(0, str(V4_DIR))
    import rf229_smoke_v4
    sp4 = rf229_smoke_v4.sp
    name = rf229_smoke_v4.v4p.PROMPT_V4
    if name != "L3P-r4" or name not in rf229_smoke_v4.NAMES:
        raise SystemExit("rf229_smoke_v4 の主の指示の名が L3P-r4 でない")
    orig_prompts, orig_load = gx.prompts, gx.load_repo

    def load_repo():
        sp = orig_load()
        if sp is not sp4:
            raise SystemExit("rf229_smoke_v4 の syn_plan と gx の syn_plan が違う module")
        return sp

    def prompts(sp, d: dict, cond: str, seed: int = 20261109):
        if cond != "G-rule":
            return orig_prompts(sp, d, cond, seed)
        sp.register(d)
        c = sp.hb_chunk(d, seed)
        table = sp.hb.table_text(c)
        return sp.build_prompt(c, name) + "\n\n" + gx.SUFFIX_FILE, table

    gx.load_repo, gx.prompts = load_repo, prompts

def _patch(rules: str) -> None:
    if rules == "v2":
        patch_v2()
    elif rules == "v4":
        patch_v4()

def _take(argv: list[str], flag: str, default=None):
    if flag in argv:
        i = argv.index(flag)
        v = argv[i + 1]
        del argv[i:i + 2]
        return v
    return default

def cmd_plan(argv: list[str]) -> int:
    chunk, cond, rules = _take(argv, "--chunk"), _take(argv, "--cond"), _take(argv, "--rules", "v1")
    name, out = _take(argv, "--name"), _take(argv, "--out")
    if argv or not (chunk and cond and name and out) or cond not in CONDS or rules not in RULES:
        print(__doc__, file=sys.stderr)
        return 2
    if rules != "v1" and cond != "G-rule":
        print(f"--rules {rules} は G-rule だけ（G-plain・G-self はルールを使わない＝v1 と同じ）", file=sys.stderr)
        return 2
    _patch(rules)
    sp = gx.load_repo()
    try:
        plan = gx_batch.make_plan(Path(chunk).resolve(), sp, sp.DEFAULT_SEED, name)
    except gx_batch.Stop as e:
        print(f"rc={e.rc} {e}", file=sys.stderr)
        return e.rc
    runs = [r for r in plan["runs"] if r["cond"] == cond]
    if len(runs) != plan["n_chunks"] or plan["n_chunks"] != 1:
        print("1 塊・1 条件の計画にならない", file=sys.stderr)
        return 4
    plan["runs"] = [{**r, "i": 0} for r in runs]
    plan["x"] = {"wrap": VERSION, "cond": cond, "rules": rules, "note": "gx_batch.make_plan の runs を 1 つの条件に絞った"}
    plan.pop("plan_md5", None)
    plan["plan_md5"] = gx_batch.md5_text(json.dumps(plan, ensure_ascii=False, sort_keys=True))
    Path(out).write_text(json.dumps(plan, ensure_ascii=False, indent=1))
    print(json.dumps({"plan_md5": plan["plan_md5"], "key": runs[0]["key"], "prompt_md5": runs[0]["prompt_md5"]}))
    return 0

def cmd_run(argv: list[str]) -> int:
    rules = _take(argv, "--rules", "v1")
    fake_cli, sbx, cli = _take(argv, "--fake-cli"), _take(argv, "--sbx"), _take(argv, "--cli")
    if rules not in RULES:
        return 2
    plan = json.loads(Path(argv[argv.index("--plan") + 1]).read_text())
    if (plan.get("x") or {}).get("rules") != rules:
        print("計画の rules と --rules が違う", file=sys.stderr)
        return 4
    _patch(rules)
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
        h = hs.hexdigest()[:12]
        if h != CLI_SHA256_HEAD:
            print("--cli の sha256 が send_e5・gx の固定の値と違う。送っていない", file=sys.stderr)
            return 16
        gx.CLI = Path(cli).expanduser()
    return gx_batch.main(["run", *argv])

def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("plan", "run"):
        print(__doc__, file=sys.stderr)
        return 2
    return cmd_plan(argv[1:]) if argv[0] == "plan" else cmd_run(argv[1:])

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
