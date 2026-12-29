"""The judgement of precedents-v2: rings-v1 first, and past decisions only where it cannot decide.

precedents-v1 builds on rules-v2, and so it repeats what rules-v2 does not know: it accuses the
customers of a shop because of the shop's phone, and does not see chains. rings-v1 knows both.

Past cases describe what is usual, and a careful fraudster looks usual. So they clear nobody

- whose risk score is high while nothing on record explains it. "Most were harmless" is no
  explanation. A shared address or a shop's phone is one, if similar cases had it too. Or
- who is connected to a confirmed fraudster over some steps. The numbers that find similar cases do
  not contain chains, so the similar cases say nothing about this one.
"""

from collections.abc import Sequence

from investigator.assessment import (
    HIGH_SCORE,
    Assessment,
    ClaimDraft,
    Item,
    Label,
    Recommendation,
    facts_from,
    latest,
)
from investigator.precedents import NEIGHBOURS
from investigator.rings import assess_with_rings


def assess_with_rings_and_precedents(evidence: Sequence[Item], _: Sequence[str] = ()) -> Assessment:
    by_rules = assess_with_rings(evidence)
    precedents = latest(evidence, "find_similar_cases")
    cases = precedents.payload["cases"]
    facts = [*by_rules.claims, *facts_from([precedents])]
    undecided = Assessment(by_rules.recommendation, by_rules.rationale, facts, by_rules.question)

    outcomes = {case["outcome"] for case in cases}
    all_alike = len(cases) >= NEIGHBOURS and len(outcomes) == 1
    if by_rules.recommendation is not Recommendation.ASK_CUSTOMER or not all_alike:
        return undecided
    outcome = Recommendation(outcomes.pop())
    high_score = latest(evidence, "get_transaction").payload["risk_score"] >= HIGH_SCORE
    shares_something = latest(evidence, "find_linked_customers").payload["customers"]
    chain = latest(evidence, "follow_links").payload["chain"]
    if outcome is Recommendation.LEGIT and (chain or (high_score and not shares_something)):
        return undecided

    word = "fraud" if outcome is Recommendation.FRAUD else "legitimate"
    same = ClaimDraft(
        "What was true of those cases is true of this one.", Label.ASSUMPTION, [precedents.id]
    )
    return Assessment(
        outcome,
        f"The rules cannot settle it, but humans closed all of the {len(cases)} most similar "
        f"cases as {word}.",
        [*facts, same],
    )
