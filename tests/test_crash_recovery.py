"""Kill a real Worker process at every commit of an investigation, then start a new one."""

import signal
import subprocess
import sys
from typing import Any

import pytest
import sqlalchemy as sa

from tests.conftest import Api, kinds, wait_until

STEPS = 7  # start, 3 reads, assess, may_clear_alone, propose


def start(*args: str) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [sys.executable, "-m", *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


def story(file: dict[str, Any]) -> list[Any]:
    """What the investigation did, without ids, times and the note about the restart."""
    return [
        (t["kind"], t["detail"].get("tool"), t["detail"].get("to"))
        for t in file["trace"]
        if t["kind"] != "resumed"
    ]


def finished(database: sa.Engine) -> bool:
    query = "SELECT status FROM dbos.workflow_status WHERE workflow_uuid = 'case-1-round-1'"
    with database.connect() as connection:
        return bool(connection.scalar(sa.text(query)) == "SUCCESS")


@pytest.fixture
def uninterrupted() -> list[Any]:
    return [
        ("case_opened", None, None),
        ("transition", None, "investigating"),
        ("tool_call", "get_transaction", None),
        ("tool_call", "get_customer_history", None),
        ("tool_call", "find_linked_customers", None),
        ("assessment", None, None),
        ("tool_call", "propose_disposition", None),
        ("transition", None, "awaiting_approval"),
    ]


@pytest.mark.parametrize("nth", range(1, STEPS + 1))
@pytest.mark.parametrize("when", ["before", "after"])
def test_killed_worker_resumes_without_losing_or_repeating_anything(
    api: Api, clean: sa.Engine, uninterrupted: list[Any], when: str, nth: int
) -> None:
    case_id = api.send(risk_score=50)
    crashed = start("tests.crashing_worker", when, str(nth))
    try:
        assert crashed.wait(30) == -signal.SIGKILL
    finally:
        crashed.kill()

    interrupted = story(api.file(case_id))
    assert interrupted == uninterrupted[: len(interrupted)], "a half-finished step was saved"

    healthy = start("investigator.worker")
    try:
        # Wait for the workflow, not the case: after the last commit the case already looks done.
        wait_until(lambda: finished(clean), show=lambda: api.file(case_id))
    finally:
        healthy.terminate()
        healthy.wait(30)
    file = api.file(case_id)
    assert file["case"]["state"] == "awaiting_approval"
    assert story(file) == uninterrupted
    assert kinds(file).count("resumed") == 1
    assert len(file["evidence"]) == 3
    assert len(file["actions"]) == len(file["approvals"]) == 1
