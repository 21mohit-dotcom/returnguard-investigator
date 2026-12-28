"""The dashboard shows what is in the database, and never runs what a customer typed."""

import json
from pathlib import Path
from typing import Any

import pytest

import investigator
from evaluation.published import published
from investigator.policy import RESERVED_FOR_HUMANS
from investigator.tools import TOOLS
from tests.conftest import REVIEWER, SENDER, Api

WEB = Path(investigator.__file__).parent / "web"


def get(api: Api, path: str) -> Any:
    reply = api.http.get(path, headers=REVIEWER)
    assert reply.status_code == 200, reply.text
    return reply.json()


@pytest.mark.parametrize(
    "path", ["/work", "/activity", "/outcomes", "/permissions", "/versions/comparisons"]
)
def test_the_data_needs_a_reviewer_key(api: Api, path: str) -> None:
    assert api.http.get(path).status_code == 401
    assert api.http.get(path, headers=SENDER).status_code == 401


def test_the_page_opens_without_a_key_and_allows_no_foreign_script(api: Api) -> None:
    page = api.http.get("/")
    assert page.url.path == "/dashboard/"
    assert "default-src 'self'" in page.headers["Content-Security-Policy"]
    assert "unsafe-inline" not in page.headers["Content-Security-Policy"]
    for file in WEB.rglob("*.*"):
        path = file.relative_to(WEB).as_posix()
        assert api.http.get(f"/dashboard/{path}").status_code == 200, path


def test_the_results_screen_shows_the_saved_evaluation() -> None:
    shown = json.loads((WEB / "tested.json").read_text(encoding="utf-8"))
    assert shown == published(), "run: uv run python -m evaluation.published"


def test_no_text_is_ever_treated_as_html() -> None:
    for file in WEB.glob("*.js"):
        code = file.read_text(encoding="utf-8")
        for danger in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            assert danger not in code, f"{danger} in {file.name}"


def test_open_cases_come_first_and_say_what_is_proposed(api: Api, worker: Any) -> None:
    small = api.send(risk_score=50, exposure_inr="1000")
    big = api.send(risk_score=50, exposure_inr="9000")
    done = api.wait_for(api.send(risk_score=50, exposure_inr="90000"), "awaiting_approval")
    for case_id in (small, big):
        api.wait_for(case_id, "awaiting_approval")
    api.post(f"/approvals/{done['approvals'][0]['id']}/decision", decision="approved")

    work = get(api, "/work")
    assert [c["id"] for c in work["cases"]] == [big, small, done["case"]["id"]]
    assert work["cases"][0]["proposal"] == {"tool": "propose_disposition", "outcome": "legit"}
    assert work["cases"][-1]["proposal"] is None
    assert [e["source_tool"] for e in work["cases"][0]["evidence"]] == [
        "get_transaction", "get_customer_history", "find_linked_customers",
    ]  # fmt: skip
    assert work["cases"][-1]["evidence"] == []
    assert work["worker"]["champion"] == "rules-v1"
    assert work["worker"]["last_seen"] is not None


def test_activity_can_be_narrowed_down(api: Api, worker: Any) -> None:
    api.limits(autonomy_level=0)
    event = api.event(risk_score=50)
    for _ in range(2):
        case_id = api.http.post("/events", json=event, headers=SENDER).json()["case_id"]
    api.wait_for(case_id, "needs_human")
    api.post(f"/cases/{case_id}/close", outcome="legit", note="Looked at it.")

    everything = get(api, "/activity")
    counts = everything["counts"]
    assert counts["all"] == len(everything["lines"])
    assert (counts["blocked"], counts["duplicates"], counts["human"]) == (1, 1, 1)
    (blocked,) = get(api, "/activity?group=blocked")["lines"]
    assert "needs autonomy level 1" in blocked["detail"]["reason"]
    newest = everything["lines"][0]["id"]
    assert get(api, f"/activity?before={newest}")["lines"] == everything["lines"][1:]


def test_the_permissions_shown_are_the_ones_enforced(api: Api) -> None:
    shown = get(api, "/permissions")
    effects = {t["name"]: t["effects"] for t in shown["tools"]}
    assert set(effects) == set(TOOLS)
    assert effects["propose_disposition"] == ["deny", *["needs_approval"] * 3]
    assert effects["clear_low_exposure_case"] == ["deny", "deny", "deny", "allow"]
    assert [g["passed"] for g in shown["level_3"]["gates"]] == [False, True]
    assert set(shown["reserved_for_humans"]) == RESERVED_FOR_HUMANS


def test_deciding_otherwise_takes_two_steps_that_are_both_on_record(api: Api, worker: Any) -> None:
    """What the button "It is fraud" does when the Worker has suggested something else."""
    case_id = api.send(risk_score=50)
    pending = api.wait_for(case_id, "awaiting_approval")["approvals"][0]
    note = "The shop does not exist."
    api.post(f"/approvals/{pending['id']}/decision", decision="rejected", note=note)
    assert api.post(f"/cases/{case_id}/close", outcome="fraud", note=note).status_code == 200
    file = api.file(case_id)
    assert file["case"]["state"] == "closed_fraud"
    assert file["approvals"][0]["decision"] == "rejected"
    assert [t["actor"] for t in file["trace"][-3:]] == ["human"] * 3
