"""Similar cases in the past, and precedents-v1, the version that learns from them.

A case becomes a list of eleven numbers. Cases with nearly the same numbers are alike, and Postgres
(pgvector) finds the nearest ones. The numbers come from our own records only. A text model could
compare what customers write too, but then a customer could choose their own precedents by writing
the right words.

The Worker learns here without training anything: every case a human closes becomes a precedent.
What it may do with them is a version like any other, which has to pass the same gates.
"""

from collections.abc import Sequence
from math import log, log10
from typing import Any

from investigator.assessment import (
    Assessment,
    ClaimDraft,
    Item,
    Label,
    Recommendation,
    facts_from,
    latest,
)
from investigator.patterns import assess_with_patterns

NEIGHBOURS = 10
# Further away than this is another kind of case. One known fraud link more or less is 1.
MAX_DISTANCE = 0.5
SIZE = 11


def to_vector(
    transaction: dict[str, Any],
    history: dict[str, Any],
    links: dict[str, Any],
    patterns: dict[str, Any],
) -> list[float]:
    """Each number is scaled so that 1 is a big difference. Counts grow ever more slowly, because
    nine people at one address are more like eight than one is like none."""
    shared: dict[str, list[str]] = links["shared"]
    known_fraud = set(links["confirmed_fraud"])

    def people(kind: str) -> float:
        return log(1 + len(shared.get(kind, []))) / 2

    def fraud(kind: str) -> float:
        return float(bool(known_fraud & set(shared.get(kind, []))))

    return [
        transaction["risk_score"] / 50,
        log10(1 + float(transaction["exposure_inr"])) / 2,
        float(history["confirmed_fraud"]),
        log(1 + history["earlier_events"]) / 4,
        fraud("payout_account"),
        fraud("device"),
        fraud("address"),
        people("payout_account"),
        people("device") + people("address") / 2,
        min(patterns["just_under_limit"], 5) / 5,
        min(len(patterns["newcomers_on_payout_account"]), 4) / 4,
    ]


def assess_with_precedents(evidence: Sequence[Item], _: Sequence[str] = ()) -> Assessment:
    """The rules decide first. Only where they would ask the customer do precedents count, and only
    if there are ten close ones and humans closed all ten the same way."""
    by_rules = assess_with_patterns(evidence)
    precedents = latest(evidence, "find_similar_cases")
    found = precedents.payload
    facts = [*by_rules.claims, *facts_from([precedents])]
    outcomes = {case["outcome"] for case in found["cases"]}
    settled = len(found["cases"]) >= NEIGHBOURS and len(outcomes) == 1
    if by_rules.recommendation is not Recommendation.ASK_CUSTOMER or not settled:
        return Assessment(by_rules.recommendation, by_rules.rationale, facts, by_rules.question)
    outcome = Recommendation(outcomes.pop())
    word = "fraud" if outcome is Recommendation.FRAUD else "legitimate"
    same = ClaimDraft(
        "What was true of those cases is true of this one.", Label.ASSUMPTION, [precedents.id]
    )
    return Assessment(
        outcome,
        f"The rules cannot settle it, but humans closed all of the {len(found['cases'])} most "
        f"similar cases as {word}.",
        [*facts, same],
    )
