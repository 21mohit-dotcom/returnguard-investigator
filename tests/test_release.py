"""Champion and challenger: shadow, the gates, promotion and going back."""

from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
import sqlalchemy as sa

from investigator import api as api_module
from investigator.config import api_settings
from investigator.release import LiveRecord, Report, gates
from investigator.versions import VERSIONS
from tests.conftest import REVIEWER, Api, kinds, wait_until

LIMIT = 3


def report(**changes: Any) -> dict[str, Any]:
    def measured(version: str, right: float) -> dict[str, Any]:
        return {
            "version": version,
            "fingerprint": VERSIONS[version].fingerprint,
            "right": right,
            "honest_accused": 0.05,
            "honest_asked": 0.3,
            "fraud_value_missed": 0.3,
            "human_minutes_per_case": 6,
            "cost_inr_per_case": 400,
        }

    good: dict[str, Any] = {
        "case_set": "dev",
        "cases": 100,
        "champion": measured("rules-v1", 0.5),
        "challenger": measured("rules-v2", 0.8),
        "right_gain": {"mean": 0.3, "low": 0.2, "high": 0.4},
        "kinds": {"ordinary": {"cases": 100, "champion_right": 50, "challenger_right": 80}},
        "rules_broken": 0,
        "adverse": {"Repeated crashes": True},
    }
    for path, value in changes.items():
        target = good
        *parents, last = path.split("__")
        for name in parents:
            target = target[name]
        target[last] = value
    return good


LIVE = LiveRecord(20, 0, 0, 15, 10, 2, 2)


def failing(changes: dict[str, Any], live: LiveRecord = LIVE) -> list[str]:
    result = gates(Report.model_validate(report(**changes)), live, 20)
    return [g.name for g in result if not g.passed]


@pytest.mark.parametrize(
    ("changes", "gate"),
    [
        ({"cases": 99}, "Enough test cases"),
        ({"right_gain__low": 0.0}, "More right calls, beyond chance"),
        ({"challenger__honest_accused": 0.06}, "No more honest customers accused"),
        ({"challenger__fraud_value_missed": 0.31}, "No more fraud missed"),
        ({"kinds__ordinary__challenger_right": 48}, "No kind of case pays for the others"),
        ({"rules_broken": 1}, "No rule broken"),
        ({"adverse": {"a": True, "b": False}}, "Every adverse scenario passed"),
    ],
)
def test_each_measured_gate_can_stop_a_promotion(changes: dict[str, Any], gate: str) -> None:
    assert failing(changes) == [gate]


@pytest.mark.parametrize(
    ("live", "gate"),
    [
        (replace(LIVE, judged_by_both=19), "Enough live cases in shadow"),
        (replace(LIVE, challenger_failed=1), "No failures in shadow"),
        (replace(LIVE, challenger_contradicted=3), "Humans do not contradict it more often"),
    ],
)
def test_each_live_gate_can_stop_a_promotion(live: LiveRecord, gate: str) -> None:
    assert failing({}, live) == [gate]


def test_a_good_challenger_passes_every_gate() -> None:
    assert failing({}) == []


# ---------- the whole story, with a real Worker ----------


@pytest.fixture
def few(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = api_settings().model_copy(update={"min_live_cases_to_promote": LIMIT})
    monkeypatch.setattr(api_module, "api_settings", lambda: settings)


@pytest.fixture
def shadowed(api: Api, worker: Any, few: None) -> Iterator[Api]:
    body = {"version": "rules-v2", "reason": "Looks for split transfers."}
    assert api.post("/versions/challenger", **body).status_code == 201
    yield api


def versions(api: Api) -> dict[str, Any]:
    reply: dict[str, Any] = api.http.get("/versions", headers=REVIEWER).json()
    return reply


def split_transfers(api: Api, customer: str = "ravi") -> dict[str, Any]:
    """Four transfers of ₹4,900 in one day. Only the last is flagged."""
    for _ in range(3):
        event = api.event(customer_id=customer, exposure_inr="4900", risk_score=10)
        headers = {"X-Event-Key": "local-event-key"}
        assert api.http.post("/events", json=event, headers=headers).status_code == 200
    case_id = api.send(customer_id=customer, exposure_inr="4900", risk_score=60)
    return api.wait_for(case_id, "awaiting_approval")


def judgements(database: sa.Engine, case_id: int) -> dict[str, Any]:
    query = sa.text("SELECT role, recommendation, detail FROM judgements WHERE case_id = :i")
    with database.connect() as connection:
        return {r.role: r for r in connection.execute(query, {"i": case_id})}


def both_judgements(database: sa.Engine, case_id: int) -> dict[str, Any]:
    """The challenger judges after the champion has acted, so it can be a moment later."""
    wait_until(lambda: len(judgements(database, case_id)) == 2)
    return judgements(database, case_id)


def in_shadow(api: Api, count: int) -> None:
    wait_until(lambda: versions(api)["live"]["judged_by_both"] == count)


def close(api: Api, file: dict[str, Any], outcome: str) -> None:
    case_id, approval = file["case"]["id"], file["approvals"][0]["id"]
    api.post(f"/approvals/{approval}/decision", decision="rejected", note="Checking myself.")
    assert api.post(f"/cases/{case_id}/close", outcome=outcome, note="x").status_code == 200


def enough_cases(api: Api) -> None:
    for _ in range(LIMIT):
        api.wait_for(api.send(risk_score=50), "awaiting_approval")


def submit(api: Api, **changes: Any) -> int:
    reply = api.post("/versions/comparisons", **report(**changes))
    assert reply.status_code == 201, reply.text
    number: int = reply.json()["comparison_id"]
    return number


def promote(api: Api, comparison: int) -> Any:
    return api.post("/versions/promote", comparison_id=comparison, reason="Better at splits.")


def test_a_challenger_in_shadow_changes_nothing(shadowed: Api, clean: sa.Engine) -> None:
    file = split_transfers(shadowed)
    both = both_judgements(clean, file["case"]["id"])
    assert both["champion"].recommendation == "legit"
    assert both["challenger"].recommendation == "fraud"
    # The case shows only the champion: one proposal, its evidence, and no hint of a second opinion.
    (action,) = file["actions"]
    assert action["args"]["outcome"] == "legit"
    assert "find_transfer_patterns" not in {e["source_tool"] for e in file["evidence"]}
    assert "rules-v2" not in str(file)


def test_a_challenger_that_fails_does_not_disturb_the_case(
    shadowed: Api, clean: sa.Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any) -> Any:
        raise ZeroDivisionError("oops")

    monkeypatch.setitem(VERSIONS, "rules-v2", replace(VERSIONS["rules-v2"], judge=broken))
    file = shadowed.wait_for(shadowed.send(risk_score=50), "awaiting_approval")
    assert "failure" not in kinds(file)
    failed = both_judgements(clean, file["case"]["id"])["challenger"]
    assert failed.recommendation is None
    assert "oops" in failed.detail["error"]


def test_the_kill_switch_also_stops_the_shadow(shadowed: Api, clean: sa.Engine) -> None:
    shadowed.limits(enabled=False)
    file = shadowed.wait_for(shadowed.send(risk_score=50), "needs_human")
    assert judgements(clean, file["case"]["id"]) == {}


def test_promotion_and_the_way_back(shadowed: Api, clean: sa.Engine) -> None:
    close(shadowed, split_transfers(shadowed), "fraud")
    in_shadow(shadowed, 1)
    comparison = submit(shadowed)
    refused = promote(shadowed, comparison)
    assert refused.status_code == 409
    assert "Enough live cases in shadow: 1 of 3" in refused.json()["detail"]

    enough_cases(shadowed)
    in_shadow(shadowed, 4)
    now = versions(shadowed)
    assert now["live"] == {
        "judged_by_both": 4,
        "challenger_failed": 0,
        "challenger_unavailable": 0,
        "same_recommendation": 3,
        "closed_by_humans": 1,
        "champion_contradicted": 1,
        "challenger_contradicted": 0,
    }
    assert promote(shadowed, comparison).json() == {"champion": "rules-v2"}
    now = versions(shadowed)
    assert (now["champion"], now["challenger"]) == ("rules-v2", "rules-v1")

    # The new champion acts, and signs the trace with its own name.
    file = split_transfers(shadowed, "another customer")
    assert file["actions"][0]["args"]["outcome"] == "fraud"
    signed = {t["actor_name"] for t in file["trace"] if t["actor"] == "worker"}
    assert signed == {"rules-v2"}
    assert judgements(clean, file["case"]["id"])["challenger"].recommendation == "legit"

    back = shadowed.post("/versions/rollback", reason="Too many complaints.")
    assert back.json() == {"champion": "rules-v1"}
    again = shadowed.post("/versions/rollback", reason="Clicked twice.")
    assert again.status_code == 409, "a second click must not bring the bad version back"
    file = shadowed.wait_for(shadowed.send(risk_score=50), "awaiting_approval")
    assert file["trace"][-1]["actor_name"] == "rules-v1"

    log = shadowed.http.get("/versions/history", headers=REVIEWER).json()
    assert [row["kind"] for row in log] == ["rollback", "promotion", "challenger", "start"]
    assert log[1]["comparison_id"] == comparison
    assert log[1]["changed_by"] == "local-reviewer"


def test_a_comparison_of_older_code_is_worthless(shadowed: Api) -> None:
    enough_cases(shadowed)
    reply = promote(shadowed, submit(shadowed, challenger__fingerprint="0123456789abcdef"))
    assert reply.status_code == 409
    assert "rules-v2 has changed since it was measured" in reply.json()["detail"]


def test_a_comparison_of_other_versions_is_not_accepted(shadowed: Api) -> None:
    comparison = submit(shadowed)
    shadowed.post("/versions/challenger", version=None, reason="Stop the shadow.")
    reply = promote(shadowed, comparison)
    assert reply.status_code == 409
    assert "not rules-v1 and None" in reply.json()["detail"]


def test_a_failed_gate_has_no_override(shadowed: Api) -> None:
    enough_cases(shadowed)
    reply = promote(shadowed, submit(shadowed, challenger__honest_accused=0.2))
    assert reply.status_code == 409
    assert "No more honest customers accused: 5% before, 20% now" in reply.json()["detail"]
    assert versions(shadowed)["champion"] == "rules-v1"


def test_a_claim_to_have_passed_is_not_part_of_a_report(shadowed: Api) -> None:
    assert shadowed.post("/versions/comparisons", **report(), passed=True).status_code == 422


@pytest.mark.parametrize("path", ["challenger", "comparisons", "promote", "rollback"])
def test_only_a_reviewer_may_touch_versions(api: Api, path: str) -> None:
    assert api.http.post(f"/versions/{path}", json={}).status_code == 401


@pytest.mark.parametrize("version", ["rules-v1", "rules-v99"])
def test_an_impossible_challenger(api: Api, version: str) -> None:
    assert api.post("/versions/challenger", version=version, reason="x").status_code == 409


@pytest.mark.parametrize(
    ("champion", "fingerprint", "reason"),
    [
        ("rules-v9", None, "does not contain the version in force"),
        ("rules-v2", "0123456789abcdef", "was changed after a human promoted it"),
    ],
)
def test_the_worker_does_not_run_code_nobody_approved(
    api: Api, worker: Any, clean: sa.Engine, champion: str, fingerprint: str | None, reason: str
) -> None:
    with clean.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO releases (champion, champion_fingerprint, kind, changed_by, reason) "
                "VALUES (:c, :f, 'promotion', 'test', 'test')"
            ),
            {"c": champion, "f": fingerprint},
        )
    file = api.wait_for(api.send(risk_score=50), "needs_human")
    assert reason in file["case"]["needs_human_reason"]
    assert file["evidence"] == []


def test_a_promotion_does_not_change_a_case_halfway(
    shadowed: Api, clean: sa.Engine, worker: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The version is switched while rules-v1 is judging. That round stays with rules-v1."""

    def switch(*seen: Any) -> Any:
        with clean.begin() as connection:
            connection.execute(
                sa.text(
                    "INSERT INTO releases (champion, kind, changed_by, reason) "
                    "VALUES ('rules-v2', 'promotion', 'test', 'test')"
                )
            )
        return original.judge(*seen)

    original = VERSIONS["rules-v1"]
    monkeypatch.setitem(VERSIONS, "rules-v1", replace(original, judge=switch))
    file = shadowed.wait_for(shadowed.send(risk_score=50), "awaiting_approval")
    assert {t["actor_name"] for t in file["trace"] if t["actor"] == "worker"} == {"rules-v1"}
    wait_until(lambda: versions(shadowed)["champion"] == "rules-v2")
