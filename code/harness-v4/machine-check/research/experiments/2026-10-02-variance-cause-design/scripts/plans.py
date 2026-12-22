"""卒業研究のハーネス v4 の部品（公開版）。"""
from __future__ import annotations

import csv
import random
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP_DIR = HERE.parent
EXP_0913 = HERE.parents[1] / "2026-09-13-address-n100"
PROBLEMS_TSV = EXP_0913 / "problems.tsv"

sys.path.insert(0, str(EXP_0913 / "scripts"))
from prompts import build_prompt_a

EXAMPLE_SNIPPET = '(例: {"1": "18-9", "2": "1-25"})'
EXAMPLE_VALUES = ("18-9", "1-25")
MAX_TOKENS = 24000
CALL_DEADLINE_S = 600
ORDER_SEED = 20261002
BATCH_SIZE = 20

@dataclass(frozen=True)
class CallSpec:
    plan: str
    part: str
    model: str
    endpoint: str
    prompt_variant: str
    temperature: float
    top_p: float
    think: bool | None
    batch_idx: int | None
    item_ids: tuple[str, ...]
    rep: int
    max_tokens: int = MAX_TOKENS

    def key(self) -> str:
        return "|".join([
            self.plan, self.part, self.model, self.endpoint, self.prompt_variant,
            f"t{self.temperature:g}", f"p{self.top_p:g}", f"think{self.think}",
            f"b{self.batch_idx}", ",".join(self.item_ids), f"r{self.rep}",
        ])

    def condition(self) -> str:
        ""
        return self.key().rsplit("|r", 1)[0]

    def as_dict(self) -> dict:
        d = asdict(self)
        d["item_ids"] = list(self.item_ids)
        return d

@dataclass
class Plan:
    name: str
    specs: list[CallSpec]
    budget_sec: int | None = None
    notes: list[str] = field(default_factory=list)

def load_problems(path: Path = PROBLEMS_TSV) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))

def batches(problems: list[dict], size: int = BATCH_SIZE) -> list[list[dict]]:
    return [problems[i:i + size] for i in range(0, len(problems), size)]

def build_prompt(variant: str, items: list[dict]) -> str:
    p = build_prompt_a(items)
    if variant == "P0":
        return p
    if variant == "P1":
        if p.count(EXAMPLE_SNIPPET) != 1:
            raise ValueError("P0 の中に書式例が1回だけ出てこない。09-13 のプロンプトが変わった可能性")
        return p.replace(EXAMPLE_SNIPPET, "")
    raise ValueError(f"未知のプロンプト: {variant}")

def items_for(spec: CallSpec, problems: list[dict]) -> list[dict]:
    by_id = {p["id"]: p for p in problems}
    return [by_id[i] for i in spec.item_ids]

def _phase0(model: str, problems: list[dict]) -> Plan:
    name = f"phase0-{model.split(':')[1]}"
    b0 = batches(problems)[0]
    ids0 = tuple(p["id"] for p in b0)
    specs = [CallSpec(name, "P0-2", model, "openai", "P0", 0.0, 1.0, None, 0, ids0, r) for r in (1, 2)]
    specs.append(CallSpec(name, "P0-3", model, "native", "P0", 0.0, 1.0, False, 0, ids0, 1))
    specs += [CallSpec(name, "P0-4", model, "openai", "P0", 0.0, 1.0, None, None, (p["id"],), 1)
              for p in problems[:5]]
    return Plan(name, specs, budget_sec=45 * 60, notes=[
        "P0-2: temp 0 の所要時間・length で止まるか・2回の答えが一致するか",
        "P0-3: /api/chat の think:false で思考を切れるか",
        "P0-4: 1問ずつの呼び出しの所要時間(先頭5問。事前に固定)",
    ])

def _arm(model: str, arm: str, reps: int, problems: list[dict]) -> Plan:
    temperature = {"A": 1.0, "B": 0.0}[arm]
    name = f"arm{arm}-min-{model.split(':')[1]}"
    specs = []
    for variant in ("P0", "P1"):
        for bidx, b in enumerate(batches(problems)):
            ids = tuple(p["id"] for p in b)
            for rep in range(1, reps + 1):
                specs.append(CallSpec(name, arm, model, "openai", variant, temperature, 1.0, None, bidx, ids, rep))
    random.Random(f"{ORDER_SEED}:{name}").shuffle(specs)
    return Plan(name, specs, notes=[f"順序は random.Random('{ORDER_SEED}:{name}') で並べた"])

MODELS = ("qwen3:4b", "qwen3:30b-a3b")

def get_plan(name: str, problems: list[dict] | None = None) -> Plan:
    problems = problems if problems is not None else load_problems()
    table = {}
    for m in MODELS:
        tag = m.split(":")[1]
        table[f"phase0-{tag}"] = lambda m=m: _phase0(m, problems)
        table[f"armA-min-{tag}"] = lambda m=m: _arm(m, "A", 4, problems)
        table[f"armB-min-{tag}"] = lambda m=m: _arm(m, "B", 2, problems)
    if name not in table:
        raise KeyError(f"未知の計画 {name}。候補: {sorted(table)}")
    return table[name]()
