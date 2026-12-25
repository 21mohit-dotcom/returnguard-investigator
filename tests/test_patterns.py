"""What rules-v2 does differently from rules-v1, and what it leaves alone."""

from typing import Any

import pytest

from investigator import versions
from investigator.assessment import Label, Recommendation, assess_with_rules
from investigator.models import Evidence
from investigator.patterns import assess_with_patterns
from investigator.versions import BASIC_READS, VERSIONS, Version
from tests.test_assessment import REPLY, item


def case(
    score: int,
    *,
    shared: dict[str, list[str]] | None = None,
    fraud: tuple[str, ...] = (),
    own_fraud: bool = False,
    just_under: int = 0,
    newcomers: int = 0,
) -> list[Evidence]:
    shared = shared or {}
    everyone = sorted({c for group in shared.values() for c in group})
    links = {"shared": shared, "customers": everyone, "confirmed_fraud": list(fraud)}
    patterns = {
        "in_24_hours": just_under,
        "just_under_limit": just_under,
        "limit_inr": 5000,
        "newcomers_on_payout_account": [f"n{i}" for i in range(newcomers)],
    }
    return [
        item(1, "get_transaction", {"risk_score": score}),
        item(2, "get_customer_history", {"confirmed_fraud": own_fraud}),
        item(3, "find_linked_customers", links),
        item(5, "find_transfer_patterns", patterns),
    ]


ADDRESS = {"address": ["a", "b"]}
ACCOUNT = {"payout_account": ["a"]}


@pytest.mark.parametrize(
    ("evidence", "before", "now"),
    [
        # An address is a weak link: a neighbour's fraud is not this customer's fraud.
        (case(80, shared=ADDRESS, fraud=("a",)), "fraud", "ask_customer"),
        (case(60, shared=ADDRESS, fraud=("a",)), "ask_customer", "legit"),
        # A payout account or device is a strong one, even if the score is only medium.
        (case(60, shared=ACCOUNT, fraud=("a",)), "ask_customer", "fraud"),
        (case(60, shared={"device": ["a"]}, fraud=("a",)), "ask_customer", "fraud"),
        # But sharing an account with someone who has a clean record proves nothing.
        (case(60, shared=ACCOUNT), "ask_customer", "ask_customer"),
        (case(60, just_under=4), "legit", "fraud"),
        (case(60, just_under=3), "legit", "legit"),
        (case(60, newcomers=3), "legit", "fraud"),
        (case(60, newcomers=2), "legit", "legit"),
        # Unchanged.
        (case(60), "legit", "legit"),
        (case(80), "ask_customer", "ask_customer"),
        (case(80, own_fraud=True), "fraud", "fraud"),
        (case(60, own_fraud=True), "ask_customer", "ask_customer"),
        ([*case(80), REPLY], "hand_over", "hand_over"),
    ],
)
def test_before_and_now(evidence: list[Evidence], before: str, now: str) -> None:
    assert assess_with_rules(evidence).recommendation == before
    assert assess_with_patterns(evidence).recommendation == now


def test_a_conflict_between_sources_comes_before_any_pattern() -> None:
    record = item(9, "get_core_banking_record", {"conflicts": ["Fineract says ₹1."]})
    result = assess_with_patterns([*case(60, just_under=9), record])
    assert result.recommendation is Recommendation.HAND_OVER


def test_a_pattern_is_a_fact_but_what_it_means_is_an_assumption() -> None:
    claims = assess_with_patterns(case(60, just_under=5)).claims
    assert [c.label for c in claims] == [Label.FACT] * 4 + [Label.ASSUMPTION]


# ---------- versions ----------


def make(**changes: Any) -> Version:
    fields: dict[str, Any] = {
        "name": "x",
        "description": "",
        "reads": BASIC_READS,
        "judge": assess_with_rules,
    }
    return Version(**(fields | changes))


@pytest.mark.parametrize(
    "tool", ["propose_disposition", "clear_low_exposure_case", "approve_refund"]
)
def test_a_version_cannot_bring_its_own_powers(tool: str) -> None:
    with pytest.raises(ValueError, match="only list read tools"):
        make(reads=(tool,))


def test_a_fingerprint_changes_with_anything_that_makes_up_the_version() -> None:
    prints = {
        make().fingerprint,
        make(name="y").fingerprint,
        make(max_customer_reminders=2).fingerprint,
        make(judge=assess_with_patterns).fingerprint,
        make(reads=(*BASIC_READS, "find_transfer_patterns")).fingerprint,
    }
    assert len(prints) == 5
    assert make().fingerprint == make(description="other words").fingerprint


def test_every_version_is_listed_under_its_own_name() -> None:
    assert all(name == version.name for name, version in VERSIONS.items())
    assert versions.VERSIONS.keys() >= {"rules-v1", "rules-v2"}
