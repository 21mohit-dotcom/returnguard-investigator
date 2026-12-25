from typing import Any

import pytest

from investigator.assessment import (
    ClaimDraft,
    Label,
    Recommendation,
    assess_with_rules,
    verify_claims,
)
from investigator.models import Evidence


def item(id_: int, tool: str, payload: dict[str, Any], trust: str = "trusted_data") -> Evidence:
    return Evidence(id=id_, source_tool=tool, payload=payload, trust=trust, summary=f"{tool}.")


def case(
    score: int, *, own_fraud: bool = False, linked: int = 0, linked_fraud: int = 0
) -> list[Evidence]:
    customers = [f"c{i}" for i in range(linked)]
    return [
        item(1, "get_transaction", {"risk_score": score}),
        item(2, "get_customer_history", {"confirmed_fraud": own_fraud}),
        item(
            3,
            "find_linked_customers",
            {"customers": customers, "confirmed_fraud": customers[:linked_fraud]},
        ),
    ]


REPLY = item(4, "customer_reply", {"text": "It was damaged."}, trust="untrusted_text")


@pytest.mark.parametrize(
    ("evidence", "expected"),
    [
        (case(71, own_fraud=True), Recommendation.FRAUD),
        (case(71, linked=2, linked_fraud=1), Recommendation.FRAUD),
        (case(70), Recommendation.LEGIT),
        (case(71), Recommendation.ASK_CUSTOMER),  # a high score alone is not proof
        (case(70, linked=1), Recommendation.ASK_CUSTOMER),
        (case(70, own_fraud=True), Recommendation.ASK_CUSTOMER),
        ([*case(71), REPLY], Recommendation.HAND_OVER),
    ],
)
def test_recommendations(evidence: list[Evidence], expected: Recommendation) -> None:
    assert assess_with_rules(evidence).recommendation is expected


def test_motive_is_never_presented_as_a_fact() -> None:
    claims = assess_with_rules(case(90, own_fraud=True)).claims
    motive = [c for c in claims if "knowingly" in c.text]
    assert [c.label for c in motive] == [Label.ASSUMPTION]


def test_missing_knowledge_is_labelled_as_missing() -> None:
    labels = {c.label for c in assess_with_rules(case(90)).claims}
    assert labels == {Label.FACT, Label.INSUFFICIENT}


@pytest.mark.parametrize(
    ("cited", "label", "kept"),
    [
        ([1], Label.FACT, [1]),
        ([1, 4], Label.FACT, [1, 4]),  # a reply may support a fact that also has a record
        ([4], Label.ASSUMPTION, [4]),  # what a customer typed is not a fact
        ([], Label.ASSUMPTION, []),
        ([99], Label.ASSUMPTION, []),  # invented evidence
        ([1, 99], Label.ASSUMPTION, [1]),
    ],
)
def test_a_fact_needs_real_and_trusted_evidence(
    cited: list[int], label: Label, kept: list[int]
) -> None:
    evidence = [*case(80), REPLY]
    result = verify_claims([ClaimDraft("The parcel was empty.", Label.FACT, cited)], evidence)
    assert result.claims == [ClaimDraft("The parcel was empty.", label, kept)]
    assert bool(result.downgraded) == (label is not Label.FACT)
