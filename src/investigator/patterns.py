"""The judgement of rules-v2: the kind of link matters, and so does the pattern of transfers.

rules-v1 treats every shared identifier alike and never looks at how transfers are spread. This
version differs from it in three ways, each with a reason that does not depend on any data set:

- A shared payout account or device is a strong link: the money, or the hands, are the same. A
  shared address is weak: families, hostels and shops have one address and many honest people.
- Many transfers just under a limit within a day look like one large transfer in pieces.
- Several brand-new customers paying into one account look like a ring, even if nobody has been
  caught yet.

Like every version, it only proposes. A human decides.
"""

from collections.abc import Sequence

from investigator.assessment import (
    HIGH_SCORE,
    Assessment,
    ClaimDraft,
    Label,
    Recommendation,
    ask_or_hand_over,
    conflict_between_sources,
    facts_from,
    latest,
    outside_records,
)
from investigator.models import Evidence

STRONG_LINKS = ("payout_account", "device")
SPLIT_TRANSFERS = 4  # this many just under the limit in one day, counting this one
RING_NEWCOMERS = 3  # this many other new customers on the same payout account


def assess_with_patterns(evidence: Sequence[Evidence]) -> Assessment:
    transaction = latest(evidence, "get_transaction")
    history = latest(evidence, "get_customer_history")
    links = latest(evidence, "find_linked_customers")
    patterns = latest(evidence, "find_transfer_patterns")
    outside = outside_records(evidence)
    facts = facts_from([transaction, history, links, patterns, *outside])
    if conflict := conflict_between_sources(transaction, outside, facts):
        return conflict

    def fraud(why: str, assumption: str, *cited: Evidence) -> Assessment:
        claim = ClaimDraft(assumption, Label.ASSUMPTION, [e.id for e in cited])
        return Assessment(Recommendation.FRAUD, why, [*facts, claim])

    shared: dict[str, list[str]] = links.payload["shared"]
    strongly_linked = {c for kind in STRONG_LINKS for c in shared.get(kind, [])}
    if strongly_linked & set(links.payload["confirmed_fraud"]):
        return fraud(
            "The customer shares a payout account or device with a confirmed fraud account.",
            "The same people control both accounts.",
            links,
        )
    if patterns.payload["just_under_limit"] >= SPLIT_TRANSFERS:
        return fraud(
            f"{patterns.payload['just_under_limit']} transfers in one day were just under the "
            f"₹{patterns.payload['limit_inr']} limit.",
            "The transfers are one large transfer, split to stay under the limit.",
            patterns,
        )
    if len(patterns.payload["newcomers_on_payout_account"]) >= RING_NEWCOMERS:
        return fraud(
            f"{len(patterns.payload['newcomers_on_payout_account'])} other new customers use the "
            "same payout account.",
            "The accounts were opened together to collect money in one place.",
            patterns,
        )

    high_score = transaction.payload["risk_score"] >= HIGH_SCORE
    own_fraud = [e for e in (history, *outside) if e.payload.get("confirmed_fraud")]
    if high_score and own_fraud:
        return fraud(
            "The risk score is high and this customer already has confirmed fraud.",
            "The customer is knowingly involved in the fraud.",
            *own_fraud,
        )
    if not high_score and not own_fraud and not strongly_linked:
        claim = ClaimDraft(
            "The customer is acting in good faith.",
            Label.ASSUMPTION,
            [transaction.id, history.id, links.id, patterns.id],
        )
        return Assessment(
            Recommendation.LEGIT,
            "The risk score is not high, the transfers show no known pattern, and nothing but "
            "perhaps an address connects the customer to anyone else.",
            [*facts, claim],
        )
    return ask_or_hand_over(evidence, facts)
