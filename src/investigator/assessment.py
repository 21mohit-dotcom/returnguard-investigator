"""Weigh the evidence and recommend what to do next.

This first version is plain rules. It is the baseline any language-model version has to beat, and
it returns the same Assessment that a model will have to return. verify_claims() then checks the
result, whoever wrote it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from investigator.models import Evidence

HIGH_SCORE = 71  # ReturnGuard's own "high" band


class Label(StrEnum):
    FACT = "verified_fact"
    ASSUMPTION = "assumption"
    INSUFFICIENT = "insufficient_evidence"


class Recommendation(StrEnum):
    FRAUD = "fraud"
    LEGIT = "legit"
    ASK_CUSTOMER = "ask_customer"
    HAND_OVER = "hand_over"


@dataclass(frozen=True)
class ClaimDraft:
    text: str
    label: Label
    evidence_ids: list[int]


@dataclass(frozen=True)
class Assessment:
    recommendation: Recommendation
    rationale: str
    claims: list[ClaimDraft]
    question: str | None = None


def assess_with_rules(evidence: Sequence[Evidence]) -> Assessment:
    """`evidence` is this round's evidence plus anything the customer has replied."""
    transaction = _latest(evidence, "get_transaction")
    history = _latest(evidence, "get_customer_history")
    links = _latest(evidence, "find_linked_customers")
    replies = [e for e in evidence if e.source_tool == "customer_reply"]
    # Records from ReturnGuard or Fineract, if those were asked.
    outside = [e for e in evidence if e.trust == "trusted_data" and "conflicts" in e.payload]
    facts = [
        ClaimDraft(e.summary, Label.FACT, [e.id]) for e in (transaction, history, links, *outside)
    ]
    if conflicts := [c for e in outside for c in e.payload["conflicts"]]:
        # Which source is right decides everything else, and no rule here can know that.
        unsettled = ClaimDraft(
            f"The sources disagree: {' '.join(conflicts)}",
            Label.INSUFFICIENT,
            [transaction.id, *(e.id for e in outside)],
        )
        return Assessment(
            Recommendation.HAND_OVER,
            f"The sources disagree, so a human has to check. {' '.join(conflicts)}",
            [*facts, unsettled],
        )

    high_score = transaction.payload["risk_score"] >= HIGH_SCORE
    own = [e for e in (history, *outside) if e.payload.get("confirmed_fraud")]
    own_fraud = bool(own)
    linked_fraud: list[str] = links.payload["confirmed_fraud"]
    linked: list[str] = links.payload["customers"]

    if high_score and (own_fraud or linked_fraud):
        why = (
            "this customer already has confirmed fraud"
            if own_fraud
            else "the customer shares an identifier with a confirmed fraud account"
        )
        claim = ClaimDraft(
            "The customer is knowingly involved in the fraud.",
            Label.ASSUMPTION,
            [history.id, links.id, *(e.id for e in own if e is not history)],
        )
        return Assessment(
            Recommendation.FRAUD, f"The risk score is high and {why}.", [*facts, claim]
        )
    if not high_score and not own_fraud and not linked:
        claim = ClaimDraft(
            "The customer is acting in good faith.",
            Label.ASSUMPTION,
            [transaction.id, history.id, links.id],
        )
        return Assessment(
            Recommendation.LEGIT,
            "The risk score is not high and nothing connects the customer to fraud.",
            [*facts, claim],
        )

    gap = ClaimDraft(
        "Nothing on record explains why this transaction looks risky.", Label.INSUFFICIENT, []
    )
    if not replies:
        return Assessment(
            Recommendation.ASK_CUSTOMER,
            "The signals disagree, and the records alone cannot settle it.",
            [*facts, gap],
            question="Please tell us what this transaction was for and what happened.",
        )
    said = ClaimDraft(
        "The customer has replied, but the reply is not independently verified.",
        Label.ASSUMPTION,
        [e.id for e in replies],
    )
    return Assessment(
        Recommendation.HAND_OVER,
        "The customer replied, but a statement is not proof. A human should weigh it.",
        [*facts, gap, said],
    )


def _latest(evidence: Sequence[Evidence], tool: str) -> Evidence:
    """The trusted record from one tool. Text a customer typed is never picked up here."""
    return [e for e in evidence if e.source_tool == tool and e.trust == "trusted_data"][-1]


@dataclass(frozen=True)
class Verified:
    claims: list[ClaimDraft]
    downgraded: list[dict[str, Any]]


def verify_claims(claims: Sequence[ClaimDraft], evidence: Sequence[Evidence]) -> Verified:
    """A fact must cite evidence from this case, and at least one cited item must be trusted data.

    A claim that fails is kept but downgraded to an assumption, and citations to evidence that
    does not exist are dropped. The trace shows both.
    """
    known = {e.id: e for e in evidence}
    checked: list[ClaimDraft] = []
    downgraded: list[dict[str, Any]] = []
    for claim in claims:
        real = [i for i in claim.evidence_ids if i in known]
        invented = [i for i in claim.evidence_ids if i not in known]
        label = claim.label
        problem = ""
        if invented:
            problem = f"cites evidence that is not in this case: {invented}"
        elif label is Label.FACT and not any(known[i].trust == "trusted_data" for i in real):
            problem = "has no trusted source"
        if problem:
            label = Label.ASSUMPTION if label is Label.FACT else label
            downgraded.append({"claim": claim.text, "problem": problem})
        checked.append(ClaimDraft(claim.text, label, real))
    return Verified(checked, downgraded)
