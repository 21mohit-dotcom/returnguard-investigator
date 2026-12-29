"""How the Worker learns from its mistakes, in a form that a person can read.

A lesson is one sentence about closed cases: "when a device has six or more other customers and the
risk score is not high, people closed all 23 cases as legitimate, and I had asked the customer".
Added to the version in force, it makes a new version, which has to earn its place like any other.

    find_lesson()    looks for the lesson in the older cases, and checks it on the newer ones
    judge_with()     the version in force, plus the lesson

What a lesson can never do, whatever the cases say (ALLOWED and _may_clear):

- accuse somebody. It may clear, it may drop an accusation, or it may ask instead of clearing.
- clear somebody with a high score, or with any connection to confirmed fraud.

Nothing here reads or writes the database. learned.py does that.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import combinations
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from investigator.assessment import (
    HIGH_SCORE,
    Assessment,
    ClaimDraft,
    Item,
    Judge,
    Label,
    Recommendation,
    ask_or_hand_over,
    facts_from,
    latest,
)
from investigator.llm import ModelRequest

MAX_CONDITIONS = 3  # more would describe the old cases instead of a pattern in them
OLDER = 2 / 3  # of the cases. The lesson is chosen on these, and then checked once on the rest
MIN_OLDER, MIN_NEWER = 12, 5  # cases that the lesson changes, without a single contradiction

FRAUD, LEGIT, ASK = Recommendation.FRAUD, Recommendation.LEGIT, Recommendation.ASK_CUSTOMER
# What the version says, what the lesson says instead, and the verdict that proves the lesson right.
ALLOWED = ((ASK, LEGIT, "legit"), (FRAUD, ASK, "legit"), (LEGIT, ASK, "fraud"))


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    what: str
    at_least: int | None = None
    at_most: int | None = None

    def holds(self, seen: dict[str, int]) -> bool:
        value = seen.get(self.what)
        if value is None:  # the version does not read this, so nothing is known about it
            return False
        return (self.at_least is None or value >= self.at_least) and (
            self.at_most is None or value <= self.at_most
        )

    def __str__(self) -> str:
        return WORDS[self.what, self.at_least, self.at_most]


class Lesson(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    when: tuple[Condition, ...]
    instead_of: Literal["fraud", "legit", "ask_customer"]
    say: Literal["legit", "ask_customer"]
    older: int  # closed cases that it would have changed, all of them for the better
    newer: int

    def __str__(self) -> str:
        return " and ".join(str(c) for c in self.when)


def _words() -> dict[tuple[str, int | None, int | None], str]:
    """Every condition that a lesson can be made of. Anything else would need a new version."""
    words: dict[tuple[str, int | None, int | None], str] = {
        ("risk_score", HIGH_SCORE, None): "the risk score is high",
        ("risk_score", None, HIGH_SCORE - 1): "the risk score is not high",
        ("own_fraud", 1, None): "the customer has confirmed fraud of their own",
        ("own_fraud", None, 0): "the customer has no confirmed fraud of their own",
        ("earlier_events", 1, None): "the customer has been here before",
        ("earlier_events", 5, None): "the customer has been here at least 5 times",
        ("earlier_events", None, 0): "the customer is new",
        ("just_under_limit", 2, None): "several transfers were just under the limit",
        ("just_under_limit", None, 1): "at most one transfer was just under the limit",
        ("newcomers", 1, None): "new customers have started to use the same payout account",
        ("newcomers", None, 0): "no new customers use the same payout account",
        ("chain", 1, None): "a chain of links leads to confirmed fraud",
        ("chain", None, 0): "no chain of links leads to confirmed fraud",
    }
    for kind in ("device", "address", "payout_account"):
        thing = kind.replace("_", " ")
        words |= {
            (f"people_{kind}", 1, None): f"others use the same {thing}",
            (f"people_{kind}", None, 0): f"nobody else uses the same {thing}",
            (f"fraud_{kind}", 1, None): f"someone with confirmed fraud uses the same {thing}",
            (f"fraud_{kind}", None, 0): f"nobody with confirmed fraud uses the same {thing}",
        }
        if kind != "payout_account":
            words[f"people_{kind}", 6, None] = f"6 or more others use the same {thing}"
            words[f"people_{kind}", None, 5] = f"at most 5 others use the same {thing}"
    return words


WORDS = _words()


def describe(evidence: Sequence[Item]) -> dict[str, int]:
    """What a lesson can be about, as whole numbers. Never anything that a customer typed."""
    by_tool = {e.source_tool: e.payload for e in evidence if e.trust == "trusted_data"}
    links: dict[str, Any] = by_tool["find_linked_customers"]
    known = set(links["confirmed_fraud"])
    seen = {
        "risk_score": by_tool["get_transaction"]["risk_score"],
        "own_fraud": int(by_tool["get_customer_history"]["confirmed_fraud"]),
        "earlier_events": by_tool["get_customer_history"]["earlier_events"],
    }
    for kind in ("device", "address", "payout_account"):
        others = links["shared"].get(kind, [])
        seen[f"people_{kind}"] = len(others)
        seen[f"fraud_{kind}"] = len(known & set(others))
    if patterns := by_tool.get("find_transfer_patterns"):
        seen["just_under_limit"] = patterns["just_under_limit"]
        seen["newcomers"] = len(patterns["newcomers_on_payout_account"])
    if followed := by_tool.get("follow_links"):
        seen["chain"] = len(followed["chain"])
    return seen


def _may_clear(seen: dict[str, int]) -> bool:
    fraud = ("own_fraud", "chain", *(n for n in seen if n.startswith("fraud_")))
    return seen["risk_score"] < HIGH_SCORE and not any(seen.get(name) for name in fraud)


def applies(lesson: Lesson, recommendation: str, seen: dict[str, int]) -> bool:
    return (
        recommendation == lesson.instead_of
        and all(c.holds(seen) for c in lesson.when)
        and (lesson.say != LEGIT or _may_clear(seen))
    )


@dataclass(frozen=True)
class Closed:
    """A case that a person closed, and what the version in force makes of its evidence today."""

    case_id: int
    recommendation: str
    outcome: str  # fraud or legit
    seen: dict[str, int]


@dataclass(frozen=True)
class Search:
    lesson: Lesson | None
    older: list[int]  # the cases behind the best lesson, whether or not it was confirmed
    newer: list[int]
    contradicted: list[int]  # newer cases in which it would have been wrong


def find_lesson(cases: Sequence[Closed]) -> Search:
    """`cases` from old to new. One lesson at most: the best one in the older cases, if the newer
    cases confirm it. Trying the second best as well would be a search until something fits."""
    cut = round(len(cases) * OLDER)
    older, newer = cases[:cut], cases[cut:]
    conditions = [Condition(what=w, at_least=a, at_most=b) for w, a, b in WORDS]
    best: Lesson | None = None
    for instead_of, say, proof in ALLOWED:
        # For each condition, the older cases in which it holds, as one bit per case.
        useful = [
            c
            for c in older
            if c.recommendation == instead_of and (say != LEGIT or _may_clear(c.seen))
        ]
        proven = sum(1 << i for i, c in enumerate(useful) if c.outcome == proof)
        holds = [sum(1 << i for i, c in enumerate(useful) if k.holds(c.seen)) for k in conditions]
        for size in range(1, MAX_CONDITIONS + 1):
            for chosen in combinations(range(len(conditions)), size):
                matching = (1 << len(useful)) - 1
                for i in chosen:
                    matching &= holds[i]
                count = matching.bit_count()
                # Strictly more: with equal numbers the shorter, earlier lesson stays.
                if matching & ~proven or count < MIN_OLDER or (best and count <= best.older):
                    continue
                when = tuple(conditions[i] for i in chosen)
                best = Lesson(when=when, instead_of=instead_of, say=say, older=count, newer=0)
    if best is None:
        return Search(None, [], [], [])
    proof = next(p for old, new, p in ALLOWED if (old, new) == (best.instead_of, best.say))
    in_older = [c.case_id for c in older if applies(best, c.recommendation, c.seen)]
    changed = [c for c in newer if applies(best, c.recommendation, c.seen)]
    wrong = [c.case_id for c in changed if c.outcome != proof]
    confirmed = len(changed) >= MIN_NEWER and not wrong
    lesson = best.model_copy(update={"newer": len(changed)}) if confirmed else None
    return Search(lesson, in_older, [c.case_id for c in changed], wrong)


def judge_with(lesson: Lesson, base: Judge) -> Judge:
    def judge(evidence: Sequence[Item], answers: Sequence[str] = ()) -> Assessment | ModelRequest:
        result = base(evidence, answers)
        if isinstance(result, ModelRequest) or not applies(
            lesson, result.recommendation, describe(evidence)
        ):
            return result
        links = latest(evidence, "find_linked_customers")
        cited = [latest(evidence, "get_transaction").id, links.id]
        same = ClaimDraft("What was true of those cases is true of this one.", ASSUMED, cited)
        rationale = (
            f"Learned from {lesson.older + lesson.newer} cases that people closed: {lesson}. "
            + (
                "All of them were legitimate."
                if lesson.instead_of != LEGIT
                else "All of them were fraud."
            )
        )
        facts = [c for c in result.claims if c.label is Label.FACT] or facts_from([links])
        if lesson.say == ASK:
            # Asks once. If the customer has already replied, a person has to weigh the reply.
            asked = ask_or_hand_over(evidence, [*facts, same])
            return replace(asked, rationale=f"{rationale} {asked.rationale}")
        return Assessment(Recommendation(lesson.say), rationale, [*facts, same])

    return judge


ASSUMED = Label.ASSUMPTION
