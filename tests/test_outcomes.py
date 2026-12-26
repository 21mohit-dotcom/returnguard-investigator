"""The Worker's results are counted from what humans decided, and not claimed too early."""

from decimal import Decimal
from typing import Any

import pytest

from investigator.outcomes import ENOUGH_CASES, TARGETS, Closed, measure
from tests.conftest import REVIEWER, Api


def closed(
    fraud: bool,
    recommendation: str | None,
    inr: int = 100,
    asked: bool = False,
    agreed: bool = False,
) -> Closed:
    return Closed(fraud, Decimal(inr), recommendation, asked, agreed)


def results(cases: list[Closed]) -> dict[str, dict[str, Any]]:
    return {target.name: measure(target, cases) for target in TARGETS}


def test_every_share_worked_out_by_hand() -> None:
    cases = [
        *[closed(True, "fraud", 900, agreed=True)] * 3,
        closed(True, "legit", 300),  # missed: 300 of 3,000 rupees
        *[closed(False, "legit", agreed=True)] * 4,
        closed(False, "fraud"),  # one of six genuine customers accused
        closed(False, "ask_customer", asked=True),  # no verdict, so neither right nor wrong
    ]
    values = {name: r["value"] for name, r in results(cases).items()}
    assert values == {
        "Fraud money it called harmless": pytest.approx(0.1),
        "Genuine customers accused": pytest.approx(1 / 6),
        "Genuine customers questioned": pytest.approx(1 / 6),
        "Verdicts that humans agreed with": pytest.approx(7 / 9),
        "Reviewer only had to agree": pytest.approx(0.7),
    }


@pytest.mark.parametrize(
    ("count", "status"), [(ENOUGH_CASES - 1, "too_few"), (ENOUGH_CASES, "met")]
)
def test_a_target_is_not_met_on_a_handful_of_cases(count: int, status: str) -> None:
    result = results([closed(False, "legit", agreed=True)] * count)
    assert result["Genuine customers accused"]["status"] == status
    assert result["Fraud money it called harmless"]["status"] == "too_few"  # no fraud at all
    assert result["Fraud money it called harmless"]["value"] is None


def test_a_missed_target_says_so() -> None:
    honest = [closed(False, "legit", asked=True)] * ENOUGH_CASES
    assert results(honest)["Genuine customers questioned"]["status"] == "missed"
    assert results(honest)["Reviewer only had to agree"]["status"] == "missed"


def test_results_come_from_the_case_files(api: Api, worker: Any) -> None:
    agreed = api.wait_for(api.send(risk_score=50, exposure_inr="1000"), "awaiting_approval")
    api.post(f"/approvals/{agreed['approvals'][0]['id']}/decision", decision="approved")
    missed = api.wait_for(api.send(risk_score=50, exposure_inr="3000"), "awaiting_approval")
    api.post(f"/approvals/{missed['approvals'][0]['id']}/decision", decision="rejected", note="No.")
    api.post(f"/cases/{missed['case']['id']}/close", outcome="fraud", note="It was fraud.")
    asked = api.wait_for(api.send(risk_score=90), "awaiting_approval")
    api.post(f"/approvals/{asked['approvals'][0]['id']}/decision", decision="approved")

    data = api.http.get("/outcomes", headers=REVIEWER).json()
    assert data["cases"] == {
        "opened": 3,
        "still_open": 1,  # the customer has been asked
        "closed_by_humans": 2,
        "cleared_alone": 0,
    }
    found = {t["name"]: (t["value"], t["cases"]) for t in data["targets"]}
    assert found["Fraud money it called harmless"] == (1.0, 1)
    assert found["Genuine customers questioned"] == (0.0, 1)
    assert found["Verdicts that humans agreed with"] == (0.5, 2)
    assert found["Reviewer only had to agree"] == (0.5, 2)
    assert found["First answer within 5 minutes"] == (1.0, 3)
    assert data["money"] == {
        "fraud_cases": 1,
        "at_stake_inr": "3000.00",
        "called_fraud_inr": "0",
    }
    assert 0 < data["median_seconds_to_first_answer"] < 60


def test_only_the_asked_period_counts(api: Api) -> None:
    assert api.http.get("/outcomes?days=0", headers=REVIEWER).status_code == 422
    empty = api.http.get("/outcomes?days=7", headers=REVIEWER).json()
    assert empty["cases"]["opened"] == 0
    assert all(t["status"] == "too_few" for t in empty["targets"])
