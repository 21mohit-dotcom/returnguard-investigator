"""Unit tests need nothing. The rest need Postgres (docker compose up -d db) and use a separate
database, investigator_test, which is emptied before every test."""

import os
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
import sqlalchemy as sa

SERVER = os.environ.get("TEST_DB_SERVER", "localhost:5433")
DB = os.environ.get("TEST_DB_NAME", "investigator_test")
if not DB.endswith("_test"):
    raise RuntimeError(f"Refusing to run: the tests empty the database, and '{DB}' is not a test.")


def url(user: str, password: str, database: str = DB) -> str:
    return f"postgresql+psycopg://{user}:{password}@{SERVER}/{database}"


OWNER_URL = url("investigator", "investigator")
WORKER_URL = url("investigator_worker", "worker-local")
APP_URL = url("investigator_app", "app-local")
# Before any investigator import: settings are read once, at import.
os.environ["INVESTIGATOR_OWNER_DATABASE_URL"] = OWNER_URL
os.environ["INVESTIGATOR_WORKER_DATABASE_URL"] = WORKER_URL
os.environ["INVESTIGATOR_APP_DATABASE_URL"] = APP_URL

REVIEWER = {"X-Reviewer-Key": "local-reviewer-key"}
SENDER = {"X-Event-Key": "local-event-key"}
TABLES = (
    "traces, approvals, actions, claims, evidence, events, cases, entity_links, worker_settings, "
    "judgements, releases, comparisons, quality_checks, case_vectors, requested_returns, "
    "suggestions"
)


@pytest.fixture(scope="session")
def database() -> Iterator[sa.Engine]:
    from investigator.config import OwnerSettings
    from investigator.setup_db import setup

    admin = sa.create_engine(
        url("investigator", "investigator", "postgres"), isolation_level="AUTOCOMMIT"
    )
    with admin.connect() as connection:
        connection.execute(sa.text(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)"))
        connection.execute(sa.text(f"CREATE DATABASE {DB}"))
    admin.dispose()
    setup(OwnerSettings())
    engine = sa.create_engine(OWNER_URL)
    yield engine
    engine.dispose()


@pytest.fixture
def clean(database: sa.Engine) -> sa.Engine:
    # The Worker of an earlier test may still be saving its last step, in another order of tables.
    for _ in range(5):
        try:
            _empty(database)
            break
        except sa.exc.OperationalError as error:
            if "deadlock" not in str(error):
                raise
    else:
        raise RuntimeError("The database could not be emptied.")
    return database


def _empty(database: sa.Engine) -> None:
    with database.begin() as connection:
        connection.execute(sa.text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
        # Case ids restart at 1, so old checkpoints for "case-1-round-1" have to go too.
        connection.execute(
            sa.text(
                "TRUNCATE dbos.workflow_status, dbos.operation_outputs, dbos.datasource_outputs "
                "CASCADE"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO worker_settings (enabled, autonomy_level, auto_clear_max_inr, "
                "changed_by, reason) VALUES (true, 2, 500, 'test', 'test')"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO releases (champion, kind, changed_by, reason) "
                "VALUES ('rules-v1', 'start', 'test', 'test')"
            )
        )


class Api:
    """What the outside world can do: send events and decide as a reviewer."""

    def __init__(self) -> None:
        from fastapi.testclient import TestClient

        from investigator.api import app

        self.http = TestClient(app)
        self._n = 0

    def event(self, **changes: Any) -> dict[str, Any]:
        self._n += 1
        body = {
            "source": "returnguard",
            "event_id": f"evt-{self._n}",
            "transaction_id": f"ret-{self._n}",
            "customer_id": f"cust-{self._n}",
            "exposure_inr": "4000.00",
            "risk_score": 80,
            "fraud_probability": 0.6,
            "reasons": ["returned 0 days after delivery"],
            "occurred_at": "2026-12-20T10:00:00Z",
        }
        return body | changes

    def send(self, **changes: Any) -> int:
        reply = self.http.post("/events", json=self.event(**changes), headers=SENDER)
        assert reply.status_code == 201, reply.text
        case_id: int = reply.json()["case_id"]
        return case_id

    def post(self, path: str, **body: Any) -> Any:
        return self.http.post(path, json=body, headers=REVIEWER)

    def file(self, case_id: int) -> dict[str, Any]:
        reply = self.http.get(f"/cases/{case_id}", headers=REVIEWER)
        assert reply.status_code == 200, reply.text
        file: dict[str, Any] = reply.json()
        return file

    def state(self, case_id: int) -> str:
        state: str = self.file(case_id)["case"]["state"]
        return state

    def wait_for(self, case_id: int, state: str, seconds: float = 20) -> dict[str, Any]:
        wait_until(lambda: self.state(case_id) == state, seconds, lambda: self.file(case_id))
        return self.file(case_id)

    def limits(self, **changes: Any) -> None:
        body = {"enabled": True, "autonomy_level": 2, "auto_clear_max_inr": 500, "reason": "test"}
        assert self.post("/limits", **(body | changes)).status_code == 201


def wait_until(
    done: Callable[[], bool], seconds: float = 20, show: Callable[[], Any] = lambda: ""
) -> None:
    deadline = time.monotonic() + seconds
    while not done():
        if time.monotonic() > deadline:
            raise AssertionError(f"Timed out. {show()}")
        time.sleep(0.05)


def kinds(file: dict[str, Any]) -> list[str]:
    return [t["kind"] for t in file["trace"]]


@pytest.fixture
def api(clean: sa.Engine) -> Api:
    return Api()


@pytest.fixture(scope="session")
def _worker(database: sa.Engine) -> Iterator[None]:

    from investigator import worker

    running = worker.launch(threading.Event())
    yield
    worker.shut_down(running)


@pytest.fixture
def worker(_worker: None, api: Api) -> Any:
    """The real Worker, running in this process and reading the real queue."""
    from investigator import worker

    return worker


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Tests that need the running Worker go last. Once started it keeps running, and it would take
    the cases of the others: the crash tests' own Workers, and tests that move a case by hand."""
    items.sort(key=lambda item: "_worker" in getattr(item, "fixturenames", ()))
