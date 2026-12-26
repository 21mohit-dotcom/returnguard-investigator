"""Weigh the evidence and recommend what to do next.

`assess_with_rules` is the judgement of rules-v1, the first version. Every version returns the same
kind of Assessment (see versions.py). verify_claims() then checks the result, whoever wrote it.
"""

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from investigator.llm import ModelRequest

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
class Item:
    """One piece of evidence, as a judgement sees it."""

    id: int
    source_tool: str
    trust: str
    summary: str
    payload: dict[str, Any]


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


# A judgement gets the evidence, and the texts a model has answered so far. It returns either its
# assessment or the next request for the model. It touches nothing else, so it can safely run again.
Judge = Callable[[Sequence[Item], Sequence[str]], Assessment | ModelRequest]


def assess_with_rules(evidence: Sequence[Item], _: Sequence[str] = ()) -> Assessment:
    """`evidence` is this round's evidence plus anything the customer has replied."""
    transaction = latest(evidence, "get_transaction")
    history = latest(evidence, "get_customer_history")
    links = latest(evidence, "find_linked_customers")
    outside = outside_records(evidence)
    facts = facts_from([transaction, history, links, *outside])
    if conflict := conflict_between_sources(transaction, outside, facts):
        return conflict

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
    return ask_or_hand_over(evidence, facts)


# ---------- shared by all rule-based versions ----------


def latest(evidence: Sequence[Item], tool: str) -> Item:
    """The trusted record from one tool. Text a customer typed is never picked up here."""
    return [e for e in evidence if e.source_tool == tool and e.trust == "trusted_data"][-1]


def outside_records(evidence: Sequence[Item]) -> list[Item]:
    """Records from ReturnGuard or Fineract, if those were asked."""
    return [e for e in evidence if e.trust == "trusted_data" and "conflicts" in e.payload]


def facts_from(evidence: Sequence[Item]) -> list[ClaimDraft]:
    return [ClaimDraft(e.summary, Label.FACT, [e.id]) for e in evidence]


def conflict_between_sources(
    transaction: Item, outside: Sequence[Item], facts: list[ClaimDraft]
) -> Assessment | None:
    """Which source is right decides everything else, and no rule here can know that."""
    conflicts = " ".join(c for e in outside for c in e.payload["conflicts"])
    if not conflicts:
        return None
    unsettled = ClaimDraft(
        f"The sources disagree: {conflicts}",
        Label.INSUFFICIENT,
        [transaction.id, *(e.id for e in outside)],
    )
    return Assessment(
        Recommendation.HAND_OVER,
        f"The sources disagree, so a human has to check. {conflicts}",
        [*facts, unsettled],
    )


def ask_or_hand_over(evidence: Sequence[Item], facts: list[ClaimDraft]) -> Assessment:
    """The records cannot settle it: ask the customer once, then leave it to a human."""
    gap = ClaimDraft(
        "The records do not show whether this is fraud or has an innocent explanation.",
        Label.INSUFFICIENT,
        [],
    )
    replies = [e for e in evidence if e.source_tool == "customer_reply"]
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


@dataclass(frozen=True)
class Verified:
    claims: list[ClaimDraft]
    downgraded: list[dict[str, Any]]


def verify_claims(claims: Sequence[ClaimDraft], evidence: Sequence[Item]) -> Verified:
    """A fact must cite evidence from this case, and at least one cited item must be trusted data.

    Its numbers must be in what it cites. A claim that fails is kept but downgraded to an
    assumption, and citations to evidence that does not exist are dropped. The trace shows both.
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
        elif label is Label.FACT and (
            wrong := unsupported_numbers(claim.text, [known[i] for i in real])
        ):
            problem = f"quotes numbers that its source does not have: {', '.join(wrong)}"
        if problem:
            label = Label.ASSUMPTION if label is Label.FACT else label
            downgraded.append({"claim": claim.text, "problem": problem})
        checked.append(ClaimDraft(claim.text, label, real))
    return Verified(checked, downgraded)


# A whole number or decimal, with or without thousands separators. Not the 1 in "E1" or "dev-1".
_NUMBER = re.compile(r"(?<![\w.-])\d[\d,]*(?:\.\d+)?")


def unsupported_numbers(text: str, sources: Sequence[Item]) -> list[str]:
    """Numbers in `text` that appear in none of the sources. Catches misquotes and made-up sums."""

    def value(number: str) -> float:
        return float(number.replace(",", ""))

    known = {
        value(n)
        for item in sources
        for n in _NUMBER.findall(f"{item.summary} {json.dumps(item.payload)}")
    }
    return [n.rstrip(",") for n in _NUMBER.findall(text) if value(n) not in known]
