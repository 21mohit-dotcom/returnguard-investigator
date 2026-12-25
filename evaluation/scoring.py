"""Turn what a system did into numbers. Pure functions, no database.

The money figures rest on ASSUMPTIONS below. They compare systems on the same made-up cases. They
are not savings, and must never be quoted as such.
"""

import random
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from statistics import mean
from typing import Any

from evaluation.generate import EvalCase, Truth


@dataclass(frozen=True)
class Assumptions:
    inr_per_human_minute: float = 5.0  # about ₹300 an hour
    minutes_full_investigation: float = 20.0  # a human starts from nothing
    minutes_with_case_file: float = 10.0  # a human finishes what the Worker prepared
    minutes_check_proposal: float = 3.0
    minutes_check_question: float = 1.0
    inr_wrong_accusation: float = 500.0  # an honest customer is treated as a fraudster
    inr_bothering_honest_customer: float = 20.0  # an honest customer has to answer a question


ASSUMPTIONS = Assumptions()


@dataclass(frozen=True)
class Outcome:
    """What one system did with one case."""

    key: str
    verdict: str  # fraud, legit, or human (left for a person to decide)
    asked_customer: bool = False
    has_case_file: bool = True


@dataclass(frozen=True)
class Scored:
    kind: str
    is_fraud: bool
    needs_human: bool
    exposure: float
    outcome: Outcome

    @property
    def right(self) -> bool:
        if self.outcome.verdict == "human":
            return self.needs_human
        return not self.needs_human and (self.outcome.verdict == "fraud") == self.is_fraud

    @property
    def wrong_accusation(self) -> bool:
        return self.outcome.verdict == "fraud" and not self.is_fraud

    @property
    def missed_fraud(self) -> bool:
        return self.outcome.verdict == "legit" and self.is_fraud

    def human_minutes(self, a: Assumptions) -> float:
        if self.outcome.verdict != "human":
            minutes = a.minutes_check_proposal
        elif self.outcome.has_case_file:
            minutes = a.minutes_with_case_file
        else:
            minutes = a.minutes_full_investigation
        return minutes + (a.minutes_check_question if self.outcome.asked_customer else 0)

    def cost(self, a: Assumptions) -> float:
        """Worst case for a verdict: the reviewer simply accepts it. Best case for a case left to a
        human: they get it right."""
        cost = self.human_minutes(a) * a.inr_per_human_minute
        if self.missed_fraud:
            cost += self.exposure
        if self.wrong_accusation:
            cost += a.inr_wrong_accusation
        if self.outcome.asked_customer and not self.is_fraud:
            cost += a.inr_bothering_honest_customer
        return cost


def join(
    cases: Sequence[EvalCase], truths: dict[str, Truth], outcomes: Sequence[Outcome]
) -> list[Scored]:
    by_key = {o.key: o for o in outcomes}
    if set(by_key) != {c.key for c in cases}:
        raise ValueError("Every case needs exactly one outcome.")
    return [
        Scored(
            truths[c.key].kind,
            truths[c.key].is_fraud,
            truths[c.key].needs_human,
            float(c.event["exposure_inr"]),
            by_key[c.key],
        )
        for c in cases
    ]


def summarise(scored: Sequence[Scored], a: Assumptions = ASSUMPTIONS) -> dict[str, float]:
    fraud = [s for s in scored if s.is_fraud]
    honest = [s for s in scored if not s.is_fraud]
    accused = [s for s in scored if s.outcome.verdict == "fraud"]
    return {
        "right": _share(scored, lambda s: s.right),
        "left_to_human": _share(scored, lambda s: s.outcome.verdict == "human"),
        "fraud_verdicts_correct": _share(accused, lambda s: s.is_fraud),
        "honest_accused": _share(honest, lambda s: s.wrong_accusation),
        "honest_asked": _share(honest, lambda s: s.outcome.asked_customer),
        "fraud_value_missed": round(
            sum(s.exposure for s in fraud if s.missed_fraud) / sum(s.exposure for s in fraud), 4
        ),
        "human_minutes_per_case": round(mean(s.human_minutes(a) for s in scored), 2),
        "cost_inr_per_case": round(mean(s.cost(a) for s in scored), 2),
    }


def by_kind(scored: Sequence[Scored]) -> dict[str, dict[str, int]]:
    table: dict[str, dict[str, int]] = defaultdict(
        lambda: {"cases": 0, "fraud": 0, "legit": 0, "human": 0, "right": 0}
    )
    for s in scored:
        row = table[s.kind]
        row["cases"] += 1
        row[s.outcome.verdict] += 1
        row["right"] += s.right
    return dict(sorted(table.items()))


def difference(
    a: Sequence[Scored], b: Sequence[Scored], value: Callable[[Scored], float]
) -> dict[str, float]:
    """Mean of value(a) - value(b) over the same cases, with a paired bootstrap 95% interval."""
    diffs = [value(x) - value(y) for x, y in zip(a, b, strict=True)]
    rng = random.Random(1)  # noqa: S311 (repeatable on purpose)
    means = sorted(mean(rng.choices(diffs, k=len(diffs))) for _ in range(2000))
    return {
        "mean": round(mean(diffs), 3),
        "low": round(means[49], 3),
        "high": round(means[1949], 3),
    }


def sensitivity(systems: dict[str, list[Scored]]) -> dict[str, dict[str, float]]:
    """Cost per case when one assumption is doubled. Does the order of the systems survive?"""
    variants = {"as assumed": ASSUMPTIONS}
    for name in ("inr_per_human_minute", "minutes_with_case_file", "inr_wrong_accusation"):
        variants[f"{name} x2"] = replace(ASSUMPTIONS, **{name: getattr(ASSUMPTIONS, name) * 2})
    return {
        label: {n: round(mean(x.cost(a) for x in s), 2) for n, s in systems.items()}
        for label, a in variants.items()
    }


def _share(rows: Sequence[Scored], test: Callable[[Scored], Any]) -> float:
    return round(sum(bool(test(r)) for r in rows) / len(rows), 4) if rows else 0.0
