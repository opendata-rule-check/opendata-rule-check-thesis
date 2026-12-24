"""卒業研究のデモ・研究の部品（公開版）。"""
from __future__ import annotations

import glob
import os
import re
import subprocess
import time
from pathlib import Path

_SH = r"^(?:\S*/)?(?:ba|z)?sh\s+(?:-\S+\s+)*(?:\S*/)?"
_PY = r"^(?:\S*/)?python3?(?:\.\d+)?\s+(?:-\S+\s+)*\S*/"
_END = r"(?:\s|$)"
_PYX = r"^(?:\S*/)?[Pp]ython[\d.]*\s+(?:\S+\s+)*(?:\S*/)?"

DEFAULT = {"markers": [], "proc_patterns": [], "chain_patterns": [], "lock_pid_globs": [], "pids": []}
_NEW_KEYS = ("chain_patterns", "lock_pid_globs")

def _ps_lines(runner=subprocess.run) -> list[tuple[int, int, str]] | None:
    ""
    try:
        cp = runner(["/bin/ps", "-axo", "pid=,ppid=,args="], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if cp.returncode != 0 or not cp.stdout.strip():
        return None
    out = []
    for ln in cp.stdout.splitlines():
        parts = ln.strip().split(None, 2)
        if len(parts) < 2:
            continue
        try:
            out.append((int(parts[0]), int(parts[1]), parts[2].strip() if len(parts) > 2 else ""))
        except ValueError:
            continue
    return out

def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True

def _ancestors(pid: int, parent: dict[int, int]) -> list[int]:
    out, seen = [], {pid}
    while True:
        pid = parent.get(pid, 0)
        if pid <= 1 or pid in seen:
            return out
        out.append(pid)
        seen.add(pid)

def _script(args: str) -> str:
    ""
    return next((os.path.basename(t) for t in args.split() if t.endswith((".sh", ".py"))), "?")

def settings(cfg: dict | None = None) -> dict:
    c = {**DEFAULT, **(cfg or {})}
    if cfg and "proc_patterns" in cfg:
        for k in _NEW_KEYS:
            c[k] = cfg.get(k, [])
    return c

RECHECK_SEC = 0.4
_SEEN = [float("-inf")]

def experiment_running(cfg: dict | None = None, runner=subprocess.run, me: int | None = None) -> tuple[bool, list[str]]:
    on, why = _look(cfg, runner, me)
    if on and time.monotonic() - _SEEN[0] > 3:
        time.sleep(RECHECK_SEC)
        on, why = _look(cfg, runner, me)
    if on:
        _SEEN[0] = time.monotonic()
    return on, why

def _look(cfg: dict | None = None, runner=subprocess.run, me: int | None = None) -> tuple[bool, list[str]]:
    c = settings(cfg)
    me = os.getpid() if me is None else me
    why: list[str] = []
    for m in c["markers"]:
        p = Path(os.path.expanduser(m))
        try:
            if p.exists():
                why.append(f"印のファイル {p.name}（{p.parent.name}）が在る")
        except OSError:
            why.append(f"印のファイル {p.name} が調べられない")
    lines = _ps_lines(runner)
    mine: set[int] = set()
    alive = _alive
    if lines is None:
        why.append("process の一覧が読めない（止まる側へ）")
    else:
        parent = {pid: ppid for pid, ppid, _ in lines}
        live = set(parent)
        alive = live.__contains__
        pats = [re.compile(x) for x in c["proc_patterns"]]
        cpats = [re.compile(x) for x in c["chain_patterns"]]
        anc = _ancestors(me, parent)
        mine = set(anc)
        args_of = {pid: args for pid, _, args in lines}
        own_chains = {p for p in anc if any(x.search(args_of.get(p, "")) for x in cpats)}
        for pid, _, args in lines:
            if pid == me or args.startswith("/bin/ps "):
                continue
            if any(x.search(args) for x in pats):
                why.append(f"実験の process（{_script(args)}・pid {pid}）")
            elif any(x.search(args) for x in cpats):
                if pid in own_chains or own_chains.intersection(_ancestors(pid, parent)):
                    continue
                why.append(f"実験の鎖（{_script(args)}・pid {pid}）")
    for g in c["lock_pid_globs"]:
        for f in sorted(glob.glob(os.path.expanduser(g))):
            name = Path(f).parent.parent.name
            try:
                pid = int(Path(f).read_text(encoding="utf-8").split()[0])
            except (OSError, ValueError, IndexError):
                why.append(f"鎖の lock（{name}）の pid が読めない（止まる側へ）")
                continue
            if pid in mine:
                continue
            if alive(pid):
                why.append(f"鎖の lock（{name}）の pid {pid} が生きている")
    for pid in c["pids"]:
        try:
            if alive(int(pid)):
                why.append(f"名指しの pid {int(pid)} が生きている")
        except (TypeError, ValueError):
            why.append(f"名指しの pid が読めない: {pid!r}（止まる側へ）")
    return bool(why), why
