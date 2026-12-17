"""Ledger and book checks on every step of every evaluated episode.

The same four properties gym-CDA's `cda-ledger-invariants` skill scans under random play, here
applied to the episodes that score a candidate. A candidate whose episodes break one is
rejected and flagged as a possible simulator exploit (plan §9): the loop must not be rewarded
for finding a bug in the matching engine or the accounts.

1. `nav`: sum(NAV) + fees collected == the traders' starting cash, exactly (Decimal). Each
   trader's own: gym-CDA's exogenous background traders start with more than `init_cash`;
2. `cash`: cash + cash_on_hold >= 0 for every trader whose NAV is positive (a trader closed out
   under water owes the shortfall by design: that is bankruptcy, not an overdraft);
3. `crossed`: best bid < best ask whenever both sides rest;
4. `raised`: `env.step` raised.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List

NAMES = ("nav", "cash", "crossed", "raised")


@dataclass
class InvariantLog:
    """Hit counts per invariant, and the first few (step, detail) records of each."""

    hits: Dict[str, int] = field(default_factory=lambda: {n: 0 for n in NAMES})
    examples: List[dict] = field(default_factory=list)
    steps_checked: int = 0

    MAX_EXAMPLES = 5

    def record(self, name: str, step: int, detail: str) -> None:
        self.hits[name] += 1
        if len(self.examples) < self.MAX_EXAMPLES:
            self.examples.append({"invariant": name, "step": step, "detail": detail})

    @property
    def ok(self) -> bool:
        return not any(self.hits.values())

    def merge(self, other: "InvariantLog") -> None:
        for name in NAMES:
            self.hits[name] += other.hits[name]
        self.steps_checked += other.steps_checked
        room = self.MAX_EXAMPLES - len(self.examples)
        self.examples.extend(other.examples[: max(room, 0)])

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "steps_checked": self.steps_checked,
            "hits": dict(self.hits),
            "examples": list(self.examples),
        }


def check_step(env, step: int, log: InvariantLog) -> None:
    """Check the env's state after one `step`; record any hit in `log`."""
    log.steps_checked += 1
    own = getattr(env, "start_cash", {})
    start = sum((Decimal(own.get(t.ID, env.init_cash)) for t in env.traders), Decimal(0))
    total = sum((t.acc.nav for t in env.traders), Decimal(0)) + env.fees_collected
    if total != start:
        log.record("nav", step, f"sum(NAV)+fees={total} != {start}")
    for t in env.traders:
        free = t.acc.cash + t.acc.cash_on_hold
        if free < 0 and t.acc.nav > 0:
            log.record("cash", step, f"trader {t.ID}: cash+hold={free} with NAV={t.acc.nav}")
    bid, ask = env.LOB.get_best_bid(), env.LOB.get_best_ask()
    if bid is not None and ask is not None and bid >= ask:
        log.record("crossed", step, f"best bid {bid} >= best ask {ask}")
