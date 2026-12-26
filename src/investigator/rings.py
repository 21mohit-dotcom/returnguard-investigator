"""The judgement of rings-v1: rules-v2, with a longer look at who is connected to whom.

It changes two things about links, each with a reason that does not depend on any data set:

- A device that many customers use is a counter, not a person. In assisted payments a shopkeeper's
  phone serves the whole street, so sharing it with a fraudster says little.
- People who run a ring do not always share something directly. A pays into B's account, and B uses
  the phone of C, who was caught. That chain is worth following, for a few steps.

A chain is weaker than a direct link, so it only counts as fraud together with a high risk score.
With a lower one the customer is asked. Like every version, it only proposes.
"""

from collections.abc import Sequence
from dataclasses import replace

from investigator.assessment import (
    HIGH_SCORE,
    Assessment,
    ClaimDraft,
    Item,
    Label,
    Recommendation,
    conflict_between_sources,
    facts_from,
    latest,
    outside_records,
)
from investigator.patterns import STRONG_LINKS, assess_with_patterns


def assess_with_rings(evidence: Sequence[Item], _: Sequence[str] = ()) -> Assessment:
    transaction = latest(evidence, "get_transaction")
    links = latest(evidence, "find_linked_customers")
    followed = latest(evidence, "follow_links")

    # rules-v2 decides first, but gets to see only the strong links without a crowd on them.
    weak = {k: v for k, v in links.payload["shared"].items() if k not in STRONG_LINKS}
    close = replace(links, payload=links.payload | {"shared": weak | followed.payload["close"]})
    by_rules = assess_with_patterns([close if e is links else e for e in evidence])
    facts = [*by_rules.claims, *facts_from([followed])]

    steps = len(followed.payload["chain"])
    if (
        steps < 2  # no chain, or a direct link that rules-v2 has already judged
        or by_rules.recommendation is Recommendation.FRAUD
        or transaction.payload["risk_score"] < HIGH_SCORE
        or conflict_between_sources(transaction, outside_records(evidence), [])
    ):
        return replace(by_rules, claims=facts)
    together = ClaimDraft(
        "Everyone in this chain works together.", Label.ASSUMPTION, [links.id, followed.id]
    )
    return Assessment(
        Recommendation.FRAUD,
        f"The risk score is high, and {steps} steps of shared devices and payout accounts lead to "
        "a customer with confirmed fraud.",
        [*facts, together],
    )
