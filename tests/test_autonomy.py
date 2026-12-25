"""Level 3 is earned, checked by a sample the Worker cannot see, and lost after one mistake."""

from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError

from investigator import api as api_module
from investigator.config import api_settings
from investigator.policy import MAX_CHECKS_WAITING
from tests.conftest import REVIEWER, WORKER_URL, Api, kinds

LEVEL_3 = {"enabled": True, "autonomy_level": 3, "auto_clear_max_inr": 500, "reason": "Earned"}


def grant(database: sa.Engine, level: int = 3) -> None:
    """Skip the earning, for tests about what comes after it."""
    with database.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO worker_settings (enabled, autonomy_level, auto_clear_max_inr, "
                "changed_by, reason) VALUES (true, :level, 500, 'test', 'test')"
            ),
            {"level": level},
        )


def limits(api: Api) -> dict[str, Any]:
    newest: dict[str, Any] = api.http.get("/limits", headers=REVIEWER).json()[0]
    return newest


def small_case(api: Api, close_as: str, exposure: str = "400") -> None:
    """The Worker calls it legitimate, and a human closes it."""
    file = api.wait_for(api.send(risk_score=50, exposure_inr=exposure), "awaiting_approval")
    case_id, approval = file["case"]["id"], file["approvals"][0]["id"]
    if close_as == "legit":
        api.post(f"/approvals/{approval}/decision", decision="approved")
    else:
        api.post(f"/approvals/{approval}/decision", decision="rejected", note="No.")
        api.post(f"/cases/{case_id}/close", outcome="fraud", note="It was fraud.")


def unqueued_cases(connection: sa.Connection, count: int) -> list[int]:
    """Cases that no running Worker knows about, so the test alone decides what happens to them."""
    rows = connection.scalars(
        sa.text(
            "INSERT INTO cases (source, transaction_id, customer_id, exposure_inr, risk_score, "
            "expected_loss_inr, state) SELECT 'test', 'tx-' || n, 'c-' || n, 100, 50, 0, "
            "'investigating' FROM generate_series(1, :count) n RETURNING id"
        ),
        {"count": count},
    )
    return sorted(rows)


@pytest.fixture
def three_are_enough(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = api_settings().model_copy(update={"min_record_to_clear_alone": 3})
    monkeypatch.setattr(api_module, "api_settings", lambda: settings)


def test_level_3_needs_a_record_and_nobody_can_skip_that(
    api: Api, worker: Any, three_are_enough: None
) -> None:
    for _ in range(2):
        small_case(api, "legit")
    small_case(api, "legit", exposure="4000")  # says nothing about cases up to ₹500
    refused = api.post("/limits", **LEVEL_3)
    assert refused.status_code == 409
    assert "2 of 3" in refused.json()["detail"]

    small_case(api, "legit")
    assert api.post("/limits", **LEVEL_3).status_code == 201
    assert limits(api)["autonomy_level"] == 3


def test_one_mistake_in_the_record_is_too_many(
    api: Api, worker: Any, three_are_enough: None
) -> None:
    small_case(api, "fraud")
    small_case(api, "legit")
    small_case(api, "legit")
    assert "1 were fraud" in api.post("/limits", **LEVEL_3).json()["detail"]
    small_case(api, "legit")  # now the last three are all right
    assert api.post("/limits", **LEVEL_3).status_code == 201


def test_a_higher_amount_has_to_be_earned_too(api: Api, clean: sa.Engine) -> None:
    grant(clean)
    assert api.post("/limits", **(LEVEL_3 | {"auto_clear_max_inr": 5000})).status_code == 409
    # Less freedom never needs a reason that a computer accepts.
    assert api.post("/limits", **(LEVEL_3 | {"auto_clear_max_inr": 100})).status_code == 201
    assert api.post("/limits", **(LEVEL_3 | {"autonomy_level": 1})).status_code == 201


def test_it_clears_small_cases_alone_and_a_human_confirms_one(
    api: Api, worker: Any, clean: sa.Engine
) -> None:
    grant(clean)
    small = api.send(risk_score=50, exposure_inr="500")
    big = api.send(risk_score=50, exposure_inr="500.01")
    unclear = api.send(risk_score=85, exposure_inr="10")
    assert api.wait_for(small, "auto_cleared")["approvals"] == []
    api.wait_for(big, "awaiting_approval")
    api.wait_for(unclear, "awaiting_approval")

    work = api.http.get("/work", headers=REVIEWER).json()["cases"]
    assert [c["id"] for c in work if c["check_waiting"]] == [small]
    reply = api.post(f"/cases/{small}/check", agrees=True, note="Called the shop.")
    assert reply.json() == {"case_state": "closed_legit"}
    assert limits(api)["autonomy_level"] == 3
    assert api.post(f"/cases/{small}/check", agrees=True, note="Again").status_code == 409
    assert api.post(f"/cases/{big}/check", agrees=True, note="Not cleared").status_code == 409


def test_one_wrong_clearance_costs_it_the_level(api: Api, worker: Any, clean: sa.Engine) -> None:
    grant(clean)
    case_id = api.send(risk_score=50, exposure_inr="100")
    api.wait_for(case_id, "auto_cleared")
    api.post(f"/cases/{case_id}/check", agrees=False, note="The shop knows nothing about it.")
    file = api.file(case_id)
    assert file["case"]["state"] == "needs_human"
    assert "quality_check" in kinds(file)
    assert limits(api)["autonomy_level"] == 2
    assert f"case {case_id}" in limits(api)["reason"]
    api.wait_for(api.send(risk_score=50, exposure_inr="100"), "awaiting_approval")


def test_it_asks_again_while_too_many_checks_are_waiting(
    api: Api, worker: Any, clean: sa.Engine
) -> None:
    grant(clean)
    # The first ten of a version are all picked, so ten clearances fill the queue.
    cleared = []
    for _ in range(MAX_CHECKS_WAITING):
        cleared.append(api.send(risk_score=50, exposure_inr="100"))
        api.wait_for(cleared[-1], "auto_cleared")
    api.wait_for(api.send(risk_score=50, exposure_inr="100"), "awaiting_approval")
    api.post(f"/cases/{cleared[0]}/check", agrees=True, note="Fine.")
    api.wait_for(api.send(risk_score=50, exposure_inr="100"), "auto_cleared")


def test_after_the_first_ten_the_database_picks_about_one_in_five(clean: sa.Engine) -> None:
    with clean.begin() as connection:
        ids = unqueued_cases(connection, 210)
        for case_id in ids:
            connection.execute(
                sa.text("UPDATE cases SET state = 'auto_cleared' WHERE id = :i"), {"i": case_id}
            )
            connection.execute(sa.text("UPDATE quality_checks SET result = 'agreed'"))
        picked = connection.scalars(sa.text("SELECT case_id FROM quality_checks ORDER BY 1")).all()
    assert list(picked[:10]) == ids[:10]
    assert 15 <= len(picked) - 10 <= 70  # 40 expected; outside this once in a million runs


def test_the_database_stops_a_worker_that_ignores_the_waiting_checks(clean: sa.Engine) -> None:
    grant(clean)
    with clean.begin() as connection:
        ids = unqueued_cases(connection, MAX_CHECKS_WAITING + 1)
    engine = sa.create_engine(WORKER_URL)
    clear = sa.text("UPDATE cases SET state = 'auto_cleared' WHERE id = :i")
    try:
        for case_id in ids[:-1]:
            with engine.begin() as connection:
                connection.execute(clear, {"i": case_id})
        with pytest.raises(DBAPIError, match="wait for a human check"), engine.begin() as last:
            last.execute(clear, {"i": ids[-1]})
    finally:
        engine.dispose()
