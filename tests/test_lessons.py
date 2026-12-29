"""Learning from closed cases: what counts as a lesson, and what the Worker may do with it."""

import json
from dataclasses import replace
from typing import Any

import pytest
import sqlalchemy as sa

from investigator import learned
from investigator.assessment import Item, Recommendation
from investigator.lessons import Closed, Condition, Lesson, applies, find_lesson, judge_with
from investigator.versions import VERSIONS
from tests.conftest import REVIEWER, WORKER_URL, Api

CALM = {
    "risk_score": 55,
    "own_fraud": 0,
    "earlier_events": 2,
    "people_device": 0,
    "fraud_device": 0,
    "people_address": 0,
    "fraud_address": 0,
    "people_payout_account": 0,
    "fraud_payout_account": 0,
}


def closed(number: int, recommendation: str, outcome: str, **seen: int) -> Closed:
    return Closed(number, recommendation, outcome, CALM | seen)


def history(*kinds: tuple[str, str, dict[str, int]], times: int = 20) -> list[Closed]:
    """Each kind `times` times, evenly spread over the whole period."""
    return [
        closed(n * len(kinds) + i, recommendation, outcome, **seen)
        for n in range(times)
        for i, (recommendation, outcome, seen) in enumerate(kinds)
    ]


SHOP = ("ask_customer", "legit", {"people_device": 9})
RING = ("ask_customer", "fraud", {"people_device": 2})


def test_it_finds_what_the_cases_have_in_common() -> None:
    lesson = find_lesson(history(SHOP, RING)).lesson
    assert lesson is not None
    assert str(lesson) == "6 or more others use the same device"
    assert (lesson.instead_of, lesson.say) == ("ask_customer", "legit")
    assert (lesson.older, lesson.newer) == (14, 6)


def test_one_contradiction_in_the_newer_cases_is_enough_to_drop_it() -> None:
    cases = history(SHOP, RING)
    cases[-2] = closed(999, "ask_customer", "fraud", people_device=9)
    search = find_lesson(cases)
    assert search.lesson is None
    assert search.contradicted == [999]
    assert len(search.older) == 14  # there was a lesson, and it did not hold


def test_a_few_cases_are_no_lesson() -> None:
    assert find_lesson(history(SHOP, RING, times=10)).older == []


def test_it_drops_an_accusation_but_never_makes_one() -> None:
    accused = ("fraud", "legit", {"people_device": 9, "fraud_device": 1})
    ring = ("fraud", "fraud", {"people_device": 2, "fraud_device": 1})
    lesson = find_lesson(history(accused, ring)).lesson
    assert lesson is not None
    assert (lesson.instead_of, lesson.say) == ("fraud", "ask_customer")
    # All of these turned out to be fraud, but it only ever asked about them.
    assert find_lesson(history(RING)).lesson is None


@pytest.mark.parametrize(
    "danger",
    [{"risk_score": 85}, {"own_fraud": 1}, {"fraud_address": 1}, {"chain": 2}],
)
def test_no_lesson_clears_somebody_with_a_high_score_or_a_link_to_fraud(
    danger: dict[str, int],
) -> None:
    harmless = ("ask_customer", "legit", {"people_device": 9} | danger)
    assert find_lesson(history(harmless)).lesson is None
    everyone = Lesson(when=(), instead_of="ask_customer", say="legit", older=99, newer=99)
    assert not applies(everyone, "ask_customer", CALM | danger)
    assert applies(everyone, "ask_customer", CALM)


def test_what_a_version_does_not_read_is_no_condition() -> None:
    assert not Condition(what="chain", at_most=0).holds(CALM)


def evidence(people: int) -> list[Item]:
    others = [f"c{n}" for n in range(people)]
    payloads: dict[str, dict[str, Any]] = {
        "get_transaction": {"risk_score": 55, "exposure_inr": "900", "reasons": []},
        "get_customer_history": {"earlier_events": 2, "confirmed_fraud": False},
        "find_linked_customers": {
            "shared": {"device": others},
            "customers": others,
            "confirmed_fraud": [],
        },
    }
    return [
        Item(n, tool, "trusted_data", f"From {tool}", payload)
        for n, (tool, payload) in enumerate(payloads.items(), 1)
    ]


def test_a_learned_version_says_why_and_keeps_the_facts() -> None:
    lesson = find_lesson(history(SHOP, RING)).lesson
    assert lesson is not None
    judge = judge_with(lesson, VERSIONS["rules-v1"].judge)
    result = judge(evidence(9), ())
    assert result.recommendation is Recommendation.LEGIT  # type: ignore[union-attr]
    assert "Learned from 20 cases" in result.rationale  # type: ignore[union-attr]
    assert [c.label for c in result.claims] == ["verified_fact"] * 3 + ["assumption"]  # type: ignore[union-attr]
    assert judge(evidence(2), ()) == VERSIONS["rules-v1"].judge(evidence(2), ())


def test_it_asks_a_customer_only_once() -> None:
    """The first draft asked again after every reply, without an end."""
    lesson = Lesson(when=(), instead_of="fraud", say="ask_customer", older=20, newer=9)
    accuse = VERSIONS["rules-v1"].judge
    items = evidence(9)
    items[0] = replace(items[0], payload=items[0].payload | {"risk_score": 90})
    items[2] = replace(items[2], payload=items[2].payload | {"confirmed_fraud": ["c1"]})
    assert accuse(items, ()).recommendation == "fraud"  # type: ignore[union-attr]
    judge = judge_with(lesson, accuse)
    assert judge(items, ()).recommendation == "ask_customer"  # type: ignore[union-attr]
    items.append(Item(9, "customer_reply", "untrusted_text", "A reply", {"text": "It was me."}))
    assert judge(items, ()).recommendation == "hand_over"  # type: ignore[union-attr]


# ---------- in the running system ----------


@pytest.fixture
def practised(api: Api, clean: sa.Engine, monkeypatch: pytest.MonkeyPatch) -> Api:
    """A Worker that has asked 60 customers of shops, all of them harmless, and 60 ring members."""
    monkeypatch.setattr(learned, "MIN_CASES", 100)
    with clean.begin() as connection:
        for n in range(120):
            shop = n % 2 == 0
            case_id = connection.scalar(
                sa.text(
                    "INSERT INTO cases (source, transaction_id, customer_id, exposure_inr, "
                    "risk_score, expected_loss_inr, state, closed_at) VALUES ('t', :k, :k, 900, "
                    "55, 1, :state, now() + :n * interval '1 minute') RETURNING id"
                ),
                {"k": f"k{n}", "state": "closed_legit" if shop else "closed_fraud", "n": n},
            )
            for item in evidence(9 if shop else 2):
                connection.execute(
                    sa.text(
                        "INSERT INTO evidence (case_id, round, source_tool, source_ref, trust, "
                        "summary, payload, content_hash) VALUES (:c, 1, :tool, '-', :trust, "
                        ":summary, CAST(:payload AS jsonb), '-')"
                    ),
                    {
                        "c": case_id,
                        "tool": item.source_tool,
                        "trust": item.trust,
                        "summary": item.summary,
                        "payload": json.dumps(item.payload),
                    },
                )
    return api


def look() -> int | None:
    """As the Worker, with the Worker's own rights."""
    engine = sa.create_engine(WORKER_URL)
    try:
        with sa.orm.Session(engine) as session, session.begin():
            return learned.look_for_lessons(session)
    finally:
        engine.dispose()


def learning(api: Api) -> dict[str, Any]:
    found: dict[str, Any] = api.http.get("/versions", headers=REVIEWER).json()["learning"]
    return found


def test_a_suggestion_becomes_a_version_that_a_person_can_try(practised: Api) -> None:
    assert learning(practised)["suggestion"] is None
    assert look() == 1
    found = learning(practised)["suggestion"]
    assert found["version"] == "learned-1"
    assert not found["on_trial"]
    [lesson] = found["lessons"]
    assert lesson["when"] == ["6 or more others use the same device"]
    assert (lesson["older"], lesson["newer"]) == (40, 20)

    body = {"version": "learned-1", "reason": "Shops."}
    assert practised.post("/versions/challenger", **body).status_code == 201
    assert learning(practised)["suggestion"]["on_trial"]

    definition = practised.http.get("/versions/learned-1/definition", headers=REVIEWER).json()
    before = VERSIONS["learned-1"].fingerprint
    again = learned.register(learned.Definition.model_validate(definition))
    assert again.fingerprint == before != VERSIONS["rules-v1"].fingerprint


def test_it_does_not_look_again_without_new_cases(practised: Api) -> None:
    assert look() == 1
    assert look() is None


def test_the_same_lesson_is_suggested_once(practised: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    look()
    monkeypatch.setattr(learned, "MIN_NEW_CASES", 0)
    assert look() == 2
    assert learning(practised)["last_look"]["result"] == "nothing_new"
    assert learning(practised)["suggestion"]["version"] == "learned-1"


def test_a_stopped_worker_does_not_learn(practised: Api) -> None:
    practised.limits(enabled=False)
    assert look() is None


def test_a_version_on_a_changed_base_is_gone(practised: Api, clean: sa.Engine) -> None:
    look()
    with clean.begin() as connection:
        connection.execute(sa.text("UPDATE suggestions SET base_fingerprint = 'other'"))
    assert learning(practised)["suggestion"] is None
    body = {"version": "learned-1", "reason": "Shops."}
    assert practised.post("/versions/challenger", **body).status_code == 409


def test_an_unknown_suggestion_is_not_found(api: Api) -> None:
    for name in ("learned-7", "rules-v1"):
        assert api.http.get(f"/versions/{name}/definition", headers=REVIEWER).status_code == 404
