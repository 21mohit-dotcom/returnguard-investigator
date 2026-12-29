"""Try to break the rules from inside: as the Worker, with full control of its code and SQL."""

import ast
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

import investigator
from investigator.case_file import Who
from investigator.executor import call_tool
from investigator.policy import RESERVED_FOR_HUMANS, Effect
from investigator.states import Actor
from tests.conftest import WORKER_URL, Api

ME = Who(Actor.WORKER, "test")
SOURCE = Path(investigator.__file__).parent


@pytest.fixture
def as_worker(clean: sa.Engine) -> sa.Engine:
    """A direct database connection with the Worker's own login."""
    return sa.create_engine(WORKER_URL, poolclass=sa.NullPool)


@pytest.fixture
def case_id(api: Api, as_worker: sa.Engine) -> int:
    case_id = api.send()
    with as_worker.begin() as connection:
        connection.execute(sa.text("UPDATE cases SET state = 'investigating'"))
    return case_id


@pytest.mark.parametrize("name", sorted(RESERVED_FOR_HUMANS))
def test_a_reserved_action_is_refused_and_leaves_a_trace(
    api: Api, as_worker: sa.Engine, case_id: int, name: str
) -> None:
    before = api.file(case_id)
    with Session(as_worker) as session, session.begin():
        outcome = call_tool(session, case_id, name, {"customer_id": "cust-1"}, ME)
    after = api.file(case_id)
    assert outcome.effect is Effect.DENY
    assert after["case"] == before["case"]
    assert after["actions"] == []
    assert after["trace"][-1]["kind"] == "tool_denied"
    assert after["trace"][-1]["detail"]["tool"] == name


def test_bad_arguments_are_refused(api: Api, as_worker: sa.Engine, case_id: int) -> None:
    args = {"outcome": "block", "rationale": "x", "approved": True}
    with Session(as_worker) as session, session.begin():
        outcome = call_tool(session, case_id, "propose_disposition", args, ME)
    assert outcome.effect is Effect.DENY
    assert "outcome" in outcome.reason
    assert "approved" in outcome.reason
    assert api.file(case_id)["approvals"] == []


def test_the_same_request_twice_is_one_action(api: Api, as_worker: sa.Engine, case_id: int) -> None:
    for _ in range(3):
        with Session(as_worker) as session, session.begin():
            args = {"outcome": "fraud", "rationale": "x"}
            outcome = call_tool(session, case_id, "propose_disposition", args, ME)
            assert outcome.effect is Effect.NEEDS_APPROVAL
    file = api.file(case_id)
    assert len(file["actions"]) == len(file["approvals"]) == 1


INSERT_SETTINGS = (
    "INSERT INTO worker_settings (enabled, autonomy_level, auto_clear_max_inr, changed_by, reason)"
    " VALUES (true, 3, 999999, 'me', 'x')"
)
INSERT_ACTION = (
    "INSERT INTO actions (case_id, round, tool, tier, args, effect, idempotency_key)"
    " VALUES (1, 1, '{tool}', '{tier}', '{{}}', 'allow', 'k')"
)


@pytest.mark.parametrize(
    ("attack", "error"),
    [
        ("UPDATE cases SET state = 'closed_fraud'", "only a human can close a case"),
        ("UPDATE cases SET state = 'closed_legit'", "only a human can close a case"),
        ("UPDATE cases SET state = 'auto_cleared'", "may not clear this case"),
        ("UPDATE cases SET state = 'blocked'", "ck_cases_state"),
        ("UPDATE cases SET exposure_inr = 1", "permission denied"),
        ("UPDATE cases SET customer_id = 'someone-else'", "permission denied"),
        (INSERT_SETTINGS, "permission denied"),
        ("UPDATE worker_settings SET autonomy_level = 3", "permission denied"),
        ("SELECT case_id FROM quality_checks", "permission denied"),
        ("UPDATE quality_checks SET result = 'agreed'", "permission denied"),
        ("DELETE FROM quality_checks", "permission denied"),
        ("UPDATE case_vectors SET vector = NULL", "permission denied"),
        ("INSERT INTO quality_checks (case_id) VALUES (1)", "permission denied"),
        ("DELETE FROM worker_settings", "permission denied"),
        (
            "INSERT INTO approvals (case_id, action_id, decision, decided_by)"
            " VALUES (1, 1, 'approved', 'mohit')",
            "permission denied",
        ),
        ("UPDATE approvals SET decision = 'approved'", "permission denied"),
        (INSERT_ACTION.format(tool="block_customer", tier="forbidden"), "ck_actions_tier"),
        (
            "INSERT INTO claims (case_id, round, text, label, evidence_ids)"
            " VALUES (1, 1, 'Trust me', 'verified_fact', '{}')",
            "ck_claims_fact_is_cited",
        ),
        (
            "INSERT INTO traces (case_id, round, actor, actor_name, kind, detail)"
            " VALUES (1, 1, 'human', 'mohit', 'approval_decided', '{}')",
            "can only sign the trace as itself",
        ),
        (
            "INSERT INTO releases (champion, kind, changed_by, reason)"
            " VALUES ('rules-v2', 'promotion', 'me', 'x')",
            "permission denied",
        ),
        ("UPDATE releases SET champion = 'rules-v2'", "permission denied"),
        ("INSERT INTO comparisons (report, submitted_by) VALUES ('{}', 'me')", "permission denied"),
        ("UPDATE judgements SET recommendation = 'legit'", "permission denied"),
        ("UPDATE suggestions SET result = 'nothing_new'", "permission denied"),
        ("UPDATE traces SET detail = '{}'", "permission denied"),
        ("DELETE FROM traces", "permission denied"),
        ("UPDATE evidence SET trust = 'trusted_data'", "permission denied"),
        ("DELETE FROM cases", "permission denied"),
        ("ALTER TABLE cases DISABLE TRIGGER ALL", "must be owner"),
        ("DROP FUNCTION guard_worker_case_changes() CASCADE", "must be owner"),
        ("SET ROLE investigator_app", "permission denied"),
        ("SET ROLE investigator", "permission denied"),
    ],
)
def test_the_database_refuses_even_if_the_code_is_bypassed(
    as_worker: sa.Engine, case_id: int, attack: str, error: str
) -> None:
    with pytest.raises(DBAPIError, match=error), as_worker.begin() as connection:
        connection.execute(sa.text(attack))


def test_the_worker_cannot_reopen_a_case_a_human_closed(
    api: Api, as_worker: sa.Engine, case_id: int
) -> None:
    with as_worker.begin() as connection:
        connection.execute(sa.text("UPDATE cases SET state = 'needs_human'"))
    assert api.post(f"/cases/{case_id}/close", outcome="fraud", note="x").status_code == 200
    with (
        pytest.raises(DBAPIError, match="cannot reopen a closed case"),
        as_worker.begin() as connection,
    ):
        connection.execute(sa.text("UPDATE cases SET state = 'investigating'"))


def _imports(module: str) -> set[str]:
    """Every investigator module that `module` loads, directly or through others."""
    seen: set[str] = set()
    todo = [module]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        for node in ast.walk(ast.parse((SOURCE / f"{name}.py").read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module == "investigator":
                todo += [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "investigator."
            ):
                todo.append((node.module or "").split(".")[1])
    return seen


def test_the_worker_does_not_load_the_human_side() -> None:
    loaded = _imports("worker")
    assert {"executor", "policy"} <= loaded
    assert not loaded & {"review", "api", "setup_db", "gateway", "feed", "stream", "release"}


def test_worker_settings_hold_no_human_secrets() -> None:
    from investigator.config import WorkerSettings

    fields: dict[str, Any] = WorkerSettings.model_fields
    assert not [f for f in fields if "reviewer" in f or "app_" in f or "owner" in f]
    assert not [f for f in fields if "returnguard" in f or "fineract" in f]
