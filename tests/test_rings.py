"""Links over several steps: what the search finds, and what rings-v1 makes of it."""

from itertools import pairwise
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from investigator.assessment import Item, Recommendation
from investigator.models import Case
from investigator.rings import assess_with_rings
from investigator.tools import CROWD, TOOLS
from tests.conftest import Api
from tests.test_assessment import item
from tests.test_patterns import case


def judged(evidence: list[Item], close: dict[str, list[str]], steps: int) -> Any:
    chain = [{"through": "device", "customer": f"c{n}"} for n in range(steps)]
    return assess_with_rings([*evidence, item(6, "follow_links", {"chain": chain, "close": close})])


ACCOUNT = {"payout_account": ["a"]}


@pytest.mark.parametrize(
    ("score", "steps", "expected"),
    [
        (80, 2, "fraud"),
        (80, 3, "fraud"),
        (80, 0, "ask_customer"),
        (60, 2, "ask_customer"),  # a chain alone is no verdict
    ],
)
def test_a_chain_counts_only_with_a_high_score(score: int, steps: int, expected: str) -> None:
    result = judged(case(score, shared=ACCOUNT), ACCOUNT, steps)
    assert result.recommendation == expected
    if expected == "fraud":
        assert result.claims[-1].label == "assumption"


def test_a_shop_phone_does_not_make_its_customers_fraudsters() -> None:
    street = {"device": [f"c{n}" for n in range(9)]}
    # The search leaves the crowded phone out of the close links.
    result = judged(case(60, shared=street, fraud=("c0",)), {}, 0)
    assert result.recommendation is Recommendation.LEGIT
    result = judged(case(60, shared={"device": ["c0"]}, fraud=("c0",)), {"device": ["c0"]}, 1)
    assert result.recommendation is Recommendation.FRAUD


# ---------- the search itself, on a real database ----------


def link(clean: sa.Engine, *links: tuple[str, str, str]) -> None:
    with clean.begin() as connection:
        for customer, kind, value in links:
            connection.execute(
                sa.text("INSERT INTO entity_links VALUES (:kind, :value, :customer, now())"),
                {"kind": kind, "value": value, "customer": customer},
            )


def caught(clean: sa.Engine, customer: str) -> None:
    with clean.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO cases (source, transaction_id, customer_id, exposure_inr, risk_score, "
                "expected_loss_inr, state) VALUES ('test', :c, :c, 1, 80, 0, 'closed_fraud')"
            ),
            {"c": customer},
        )


def search(api: Api, clean: sa.Engine) -> dict[str, Any]:
    case_id = api.send(customer_id="me", device="mine")
    read = TOOLS["follow_links"].read
    assert read is not None
    with Session(clean) as session:
        (found,) = read(session, session.get_one(Case, case_id))
    return found.payload


def path(found: dict[str, Any]) -> list[str]:
    return [step["customer"] for step in found["chain"]]


def test_it_finds_the_shortest_way_to_known_fraud(api: Api, clean: sa.Engine) -> None:
    link(
        clean,
        ("a", "device", "mine"),
        ("a", "payout_account", "pay-1"),
        ("b", "payout_account", "pay-1"),
        ("b", "device", "dev-2"),
        ("c", "device", "dev-2"),
        ("a", "device", "mine-too"),
    )
    caught(clean, "c")
    found = search(api, clean)
    assert path(found) == ["a", "b", "c"]
    assert [s["through"] for s in found["chain"]] == ["device", "payout_account", "device"]
    assert found["close"] == {"device": ["a"]}
    caught(clean, "b")
    assert path(search(api, clean)) == ["a", "b"]


def test_it_stops_after_three_steps_and_does_not_walk_in_circles(
    api: Api, clean: sa.Engine
) -> None:
    people = ["me", "a", "b", "c", "d"]
    for n, (left, right) in enumerate(pairwise(people)):
        link(clean, (left, "payout_account", f"p{n}"), (right, "payout_account", f"p{n}"))
    link(clean, ("c", "payout_account", "p0"))  # back to the start
    caught(clean, "d")
    found = search(api, clean)
    assert path(found) == ["c", "d"]
    with clean.begin() as connection:
        connection.execute(
            sa.text("DELETE FROM entity_links WHERE customer_id='c' AND link_value='p0'")
        )
    assert path(search(api, clean)) == []


def test_it_does_not_walk_through_a_crowd_or_an_address(api: Api, clean: sa.Engine) -> None:
    link(clean, *[(f"n{n}", "device", "mine") for n in range(CROWD)])  # and me: one too many
    link(clean, ("me", "address", "home"), ("x", "address", "home"))
    caught(clean, "n0")
    caught(clean, "x")
    found = search(api, clean)
    assert (found["chain"], found["close"]) == ([], {})
