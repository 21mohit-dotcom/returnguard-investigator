"""Kill a real Worker process at every commit of an investigation, then start a new one."""

import signal
import subprocess
import sys
from typing import Any

import pytest
import sqlalchemy as sa

from tests.conftest import Api, kinds, wait_until
from tests.fake_gateway import Gateway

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


def test_killed_while_waiting_for_another_system(
    api: Api, clean: sa.Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    gateway = Gateway()
    monkeypatch.setenv("INVESTIGATOR_GATEWAY_URL", gateway.url)
    workers: list[subprocess.Popen[bytes]] = []

    def kill_the_first() -> None:
        if len(gateway.asked) == 1:
            workers[0].kill()
            workers[0].wait()

    gateway.on_ask = kill_the_first
    event = {"source": "agent_transfers", "transaction_id": "TRF-1", "customer_id": "meena"}
    case_id = api.send(**event, risk_score=50)
    try:
        workers.append(start("investigator.worker"))
        assert workers[0].wait(30) == -signal.SIGKILL
        workers.append(start("investigator.worker"))
        wait_until(lambda: finished(clean), show=lambda: api.file(case_id))
    finally:
        for process in workers:
            process.kill()
            process.wait()
        gateway.close()
    file = api.file(case_id)
    assert file["case"]["state"] == "awaiting_approval"
    assert len(gateway.asked) == 2, "it asks again, which is safe because it only reads"
    assert len(file["evidence"]) == 4, "and stores the answer once"
