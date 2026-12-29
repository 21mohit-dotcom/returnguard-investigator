"""The judgement of precedents-v3: precedents-v2, but resembling a fraudster accuses nobody.

In the final test precedents-v2 called two honest customers of a shop fraudsters. The past contained
no shops, and with a fraudster on the same phone they looked like members of a ring. A kind of case
that nobody has seen before always looks like something else.

Clearing somebody wrongly costs money. Accusing somebody wrongly hurts a person. So similar cases
may still clear, but they count against a customer only if a human has already confirmed fraud by
this very customer. Otherwise the customer is asked, as in rings-v1.
"""

from collections.abc import Sequence

from investigator.assessment import (
    Assessment,
    Item,
    Recommendation,
    facts_from,
    latest,
    outside_records,
)
from investigator.rings import assess_with_rings
from investigator.rings_and_precedents import assess_with_rings_and_precedents


def assess_with_careful_precedents(evidence: Sequence[Item], _: Sequence[str] = ()) -> Assessment:
    result = assess_with_rings_and_precedents(evidence)
    by_rules = assess_with_rings(evidence)
    own_records = (latest(evidence, "get_customer_history"), *outside_records(evidence))
    if (
        result.recommendation is not Recommendation.FRAUD
        or by_rules.recommendation is Recommendation.FRAUD
        or any(record.payload.get("confirmed_fraud") for record in own_records)
    ):
        return result
    facts = [*by_rules.claims, *facts_from([latest(evidence, "find_similar_cases")])]
    return Assessment(by_rules.recommendation, by_rules.rationale, facts, by_rules.question)
