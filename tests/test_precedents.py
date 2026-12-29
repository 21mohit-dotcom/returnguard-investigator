"""Similar past cases: what counts as one, and what the Worker may conclude from them."""

from dataclasses import replace
from typing import Any

import pytest
import sqlalchemy as sa

from investigator.assessment import Item, Recommendation
from investigator.careful_precedents import assess_with_careful_precedents
from investigator.patterns import assess_with_patterns
from investigator.precedents import NEIGHBOURS, SIZE, assess_with_precedents, to_vector
from investigator.rings_and_precedents import assess_with_rings_and_precedents
from tests.conftest import REVIEWER, Api

TRANSACTION = {"risk_score": 80, "exposure_inr": "4000.00", "reasons": []}
HISTORY = {"earlier_events": 0, "earlier_exposure_inr": "0", "confirmed_fraud": False}
LINKS: dict[str, Any] = {"shared": {}, "customers": [], "confirmed_fraud": []}
PATTERNS = {
    "in_24_hours": 1,
    "just_under_limit": 0,
    "limit_inr": 5000,
    "newcomers_on_payout_account": [],
}


def evidence(outcomes: list[str], score: int = 80) -> list[Item]:
    cases = [{"case_id": n, "outcome": o, "distance": 0.1} for n, o in enumerate(outcomes, 1)]
    payloads = {
        "get_transaction": TRANSACTION | {"risk_score": score},
        "get_customer_history": HISTORY,
        "find_linked_customers": LINKS,
        "find_transfer_patterns": PATTERNS,
        "find_similar_cases": {"cases": cases},
    }
    return [
        Item(n, tool, "trusted_data", f"From {tool}.", payload)
        for n, (tool, payload) in enumerate(payloads.items(), 1)
    ]


@pytest.mark.parametrize("outcome", ["fraud", "legit"])
def test_ten_out_of_ten_settle_what_the_rules_cannot(outcome: str) -> None:
    items = evidence([outcome] * NEIGHBOURS)
    assert assess_with_patterns(items).recommendation is Recommendation.ASK_CUSTOMER
    result = assess_with_precedents(items)
    assert result.recommendation == outcome
    # That the past repeats itself is an assumption, and the reviewer has to see it as one.
    assert result.claims[-1].label == "assumption"


@pytest.mark.parametrize(
    "outcomes",
    [[], ["legit"] * (NEIGHBOURS - 1), ["legit"] * (NEIGHBOURS - 1) + ["fraud"]],
)
def test_few_or_divided_precedents_settle_nothing(outcomes: list[str]) -> None:
    result = assess_with_precedents(evidence(outcomes))
    assert result.recommendation is Recommendation.ASK_CUSTOMER
    assert result.question


def test_precedents_never_overrule_a_rule() -> None:
    result = assess_with_precedents(evidence(["fraud"] * NEIGHBOURS, score=50))
    assert result.recommendation is Recommendation.LEGIT


def test_a_different_kind_of_case_is_far_away_and_a_similar_one_is_near() -> None:
    def distance(a: list[float], b: list[float]) -> float:
        return float(sum((x - y) ** 2 for x, y in zip(a, b, strict=True)) ** 0.5)

    here = to_vector(TRANSACTION, HISTORY, LINKS, PATTERNS)
    alike = to_vector(TRANSACTION | {"risk_score": 76}, HISTORY, LINKS, PATTERNS)
    linked = {"shared": {"device": ["x"]}, "customers": ["x"], "confirmed_fraud": ["x"]}
    other = to_vector(TRANSACTION, HISTORY, linked, PATTERNS)
    assert len(here) == SIZE
    assert distance(here, alike) < 0.1
    assert distance(here, other) > 1


def similar(api: Api, clean: sa.Engine, case_id: int) -> list[int]:
    from sqlalchemy.orm import Session

    from investigator.models import Case
    from investigator.tools import TOOLS

    read = TOOLS["find_similar_cases"].read
    assert read is not None
    with Session(clean) as session:
        (found,) = read(session, session.get_one(Case, case_id))
    return [case["case_id"] for case in found.payload["cases"]]


def closed(api: Api, outcome: str = "legit", **event: Any) -> int:
    file = api.wait_for(api.send(risk_score=50, **event), "awaiting_approval")
    case_id: int = file["case"]["id"]
    api.post(
        f"/approvals/{file['approvals'][0]['id']}/decision", decision="rejected", note="My turn."
    )
    api.post(f"/cases/{case_id}/close", outcome=outcome, note="Closed.")
    return case_id


def test_only_what_a_human_closed_counts_and_every_customer_once(
    api: Api, worker: Any, clean: sa.Engine
) -> None:
    first = closed(api, customer_id="farmer")
    second = closed(api, customer_id="farmer", exposure_inr="4001")
    honest = closed(api, customer_id="somebody")
    still_open = api.send(risk_score=50)
    api.wait_for(still_open, "awaiting_approval")
    mine = closed(api, customer_id="me")

    now = api.send(risk_score=50, customer_id="me", exposure_inr="4001")
    api.wait_for(now, "awaiting_approval")
    found = similar(api, clean, now)
    assert honest in found
    assert len({first, second} & set(found)) == 1
    assert still_open not in found
    assert mine not in found


def test_the_reviewer_sees_which_cases_were_similar(
    api: Api, worker: Any, clean: sa.Engine
) -> None:
    before = closed(api)
    with clean.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO releases (champion, kind, changed_by, reason) "
                "VALUES ('precedents-v1', 'start', 'test', 'test')"
            )
        )
    file = api.wait_for(api.send(risk_score=50), "awaiting_approval")
    (seen,) = [e for e in file["evidence"] if e["source_tool"] == "find_similar_cases"]
    assert [c["case_id"] for c in seen["payload"]["cases"]] == [before]
    assert api.http.get(f"/cases/{before}", headers=REVIEWER).status_code == 200


# ---------- precedents-v2 ----------


@pytest.mark.parametrize(
    ("outcome", "shares", "chain", "expected"),
    [
        ("legit", ["x"], 0, "legit"),
        ("legit", [], 0, "ask_customer"),  # nothing on record explains the high score
        ("legit", ["x"], 1, "ask_customer"),  # similar cases know nothing about chains
        ("fraud", [], 0, "fraud"),
    ],
)
def test_past_cases_clear_nobody_with_an_unexplained_score_or_a_chain(
    outcome: str, shares: list[str], chain: int, expected: str
) -> None:
    shared = {"shared": {"device": shares}, "customers": shares, "confirmed_fraud": []}
    steps = [{"through": "device", "customer": f"c{n}"} for n in range(chain)]
    items = [
        replace(e, payload=shared) if e.source_tool == "find_linked_customers" else e
        for e in evidence([outcome] * NEIGHBOURS, score=80)
    ]
    followed = {"chain": steps, "close": {"device": shares}}
    items.append(Item(9, "follow_links", "trusted_data", "From follow_links.", followed))
    assert assess_with_rings_and_precedents(items).recommendation == expected


@pytest.mark.parametrize(("own_fraud", "expected"), [(False, "ask_customer"), (True, "fraud")])
def test_looking_like_a_fraudster_accuses_nobody(own_fraud: bool, expected: str) -> None:
    items = [
        replace(e, payload=HISTORY | {"confirmed_fraud": own_fraud})
        if e.source_tool == "get_customer_history"
        else e
        for e in evidence(["fraud"] * NEIGHBOURS, score=60 if own_fraud else 80)
    ]
    items.append(Item(9, "follow_links", "trusted_data", "-", {"chain": [], "close": {}}))
    assert assess_with_rings_and_precedents(items).recommendation == "fraud"
    result = assess_with_careful_precedents(items)
    assert result.recommendation == expected
