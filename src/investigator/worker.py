"""The Worker process:  python -m investigator.worker

DBOS makes the investigation durable. Each step below is one Postgres transaction that also saves
DBOS's own checkpoint, so a step has either fully happened or not happened at all. After a crash,
the workflow restarts, skips the saved steps and carries on from the next one.

The Worker never sits waiting for a person. An investigation ends when it asks a question, and
the answer queues a new round. `follow_up` looks for cases nobody answered.
"""

import logging
import signal
import threading
import time
from datetime import datetime
from typing import Any

import httpx2 as httpx
from dbos import DBOS, DBOSClient, DBOSConfig, SQLAlchemyDatasource
from sqlalchemy import insert, or_, select
from sqlalchemy.orm import Session

from investigator import sources
from investigator.assessment import (
    Assessment,
    Recommendation,
    assess_with_rules,
    verify_claims,
)
from investigator.case_file import FOLLOW_UP, Who, current_limits, lock_case, move, record
from investigator.config import worker_settings
from investigator.executor import Answer, ToolOutcome, call_tool
from investigator.models import Case, Claim, Evidence
from investigator.policy import Autonomy, Effect
from investigator.queueing import APP_NAME, QUEUE, WORKFLOW, WORKFLOW_VERSION
from investigator.sources import Lookup
from investigator.states import Actor, CaseState
from investigator.tools import remote_tools_for

log = logging.getLogger("investigator.worker")
settings = worker_settings()
ME = Who(Actor.WORKER, settings.worker_version)
READ_PLAN = ("get_transaction", "get_customer_history", "find_linked_customers")
GATEWAY_TRIES = 4

# run_migrations=False: the Worker's database user may not create or alter tables.
db = SQLAlchemyDatasource.create(settings.worker_database_url, run_migrations=False)


def _session() -> Session:
    return db.sql_session()


# ---------- steps ----------


@db.transaction
def start(case_id: int, round_: int) -> list[str]:
    """The read tools for this case, or nothing if there is no work left to do."""
    case = lock_case(_session(), case_id)
    if case.round != round_ or case.state not in (CaseState.NEW, CaseState.INVESTIGATING):
        return []  # a human has dealt with it since it was queued
    if case.state == CaseState.NEW:
        move(_session(), case, CaseState.INVESTIGATING, ME, "Picked up from the queue.")
    remote = remote_tools_for(case.source) if settings.gateway_url else []
    return [*READ_PLAN, *remote]


@db.transaction
def use_tool(
    case_id: int, name: str, args: dict[str, Any], answer: Answer | None = None
) -> ToolOutcome:
    return call_tool(_session(), case_id, name, args, ME, answer)


class SourceUnavailableError(Exception):
    pass


@DBOS.step()
def ask_gateway(lookup: Lookup) -> Answer:
    """Not a transaction: a crash here means asking again, which is safe because it only reads."""
    for attempt in range(1, GATEWAY_TRIES + 1):
        try:
            return Answer(
                sources.fetch(
                    settings.gateway_url,
                    settings.gateway_key,
                    lookup,
                    settings.gateway_timeout_seconds,
                )
            )
        except httpx.HTTPError as error:
            log.warning("Try %s of %s failed: %s", attempt, GATEWAY_TRIES, error)
            if attempt < GATEWAY_TRIES:
                time.sleep(settings.gateway_retry_seconds * 2 ** (attempt - 1))
    raise SourceUnavailableError(f"No answer from {lookup.path} after {GATEWAY_TRIES} tries.")


@db.transaction
def assess(case_id: int) -> Assessment:
    session = _session()
    case = lock_case(session, case_id)
    evidence = session.scalars(
        select(Evidence)
        .where(
            Evidence.case_id == case_id,
            or_(Evidence.round == case.round, Evidence.source_tool == "customer_reply"),
        )
        .order_by(Evidence.id)
    ).all()
    result = assess_with_rules(evidence)
    verified = verify_claims(result.claims, evidence)
    for claim in verified.claims:
        session.execute(
            insert(Claim).values(
                case_id=case_id,
                round=case.round,
                text=claim.text,
                label=claim.label,
                evidence_ids=claim.evidence_ids,
            )
        )
    detail = {
        "recommendation": result.recommendation,
        "rationale": result.rationale,
        "claims": [{"label": c.label, "text": c.text} for c in verified.claims],
        "downgraded": verified.downgraded,
    }
    record(session, case, ME, "assessment", detail)
    return result


@db.transaction
def may_clear_alone(case_id: int) -> bool:
    limits = current_limits(_session())
    case = lock_case(_session(), case_id)
    return limits.level >= Autonomy.BOUNDED and case.exposure_inr <= limits.auto_clear_max_inr


@db.transaction
def hand_over(case_id: int, reason: str, kind: str) -> None:
    session = _session()
    case = lock_case(session, case_id)
    record(session, case, ME, kind, {"reason": reason})
    if case.state == CaseState.INVESTIGATING:
        move(session, case, CaseState.NEEDS_HUMAN, ME, reason)


# ---------- the investigation ----------


@DBOS.workflow(name=WORKFLOW)
def investigate(case_id: int, round_: int) -> str:
    plan = start(case_id, round_)
    if not plan:
        return "skipped"
    try:
        for name in plan:
            read = use_tool(case_id, name, {})
            if read.lookup is not None:
                read = use_tool(case_id, name, {}, ask_gateway(read.lookup))
            if read.effect is Effect.DENY:
                hand_over(case_id, read.reason, "stopped")
                return "stopped"
        result = assess(case_id)
        tool, args = _next_action(case_id, result)
        if tool is None:
            hand_over(case_id, result.rationale, "handed_over")
            return "handed_over"
        outcome = use_tool(case_id, tool, args)
        if outcome.effect is Effect.DENY:
            hand_over(case_id, f"{result.rationale} ({outcome.reason})", "stopped")
            return "stopped"
        return str(outcome.effect)
    except SourceUnavailableError as error:
        # Deciding without the record would look the same as deciding with it, so do not decide.
        hand_over(case_id, str(error), "failure")
        return "failed"
    except Exception as error:
        # Never leave a case half done: a failure becomes work for a human, with the reason.
        log.exception("Investigation of case %s failed", case_id)
        hand_over(case_id, f"The Worker failed: {type(error).__name__}: {error}", "failure")
        return "failed"


def _next_action(case_id: int, result: Assessment) -> tuple[str | None, dict[str, Any]]:
    if result.recommendation is Recommendation.HAND_OVER:
        return None, {}
    if result.recommendation is Recommendation.ASK_CUSTOMER:
        return "request_customer_info", {
            "question": result.question,
            "rationale": result.rationale,
        }
    if result.recommendation is Recommendation.LEGIT and may_clear_alone(case_id):
        return "clear_low_exposure_case", {"rationale": result.rationale}
    return "propose_disposition", {
        "outcome": str(result.recommendation),
        "rationale": result.rationale,
    }


# ---------- following up ----------


@db.transaction
def overdue_cases(now: datetime) -> list[int]:
    return list(
        _session().scalars(
            select(Case.id)
            .where(Case.state.in_(FOLLOW_UP), Case.follow_up_at <= now)
            .order_by(Case.follow_up_at)
        )
    )


@db.transaction
def chase(case_id: int, now: datetime) -> None:
    session = _session()
    case = lock_case(session, case_id)
    if case.follow_up_at is None or case.follow_up_at > now:
        return  # someone answered in the meantime
    if case.state == CaseState.INVESTIGATING:
        move(session, case, CaseState.NEEDS_HUMAN, ME, "The investigation stalled.")
        return
    if case.state == CaseState.AWAITING_INFO and (
        case.reminders_sent >= settings.max_customer_reminders
    ):
        move(session, case, CaseState.NEEDS_HUMAN, ME, "The customer did not reply.")
        return
    waiting_for = "customer" if case.state == CaseState.AWAITING_INFO else "reviewer"
    case.reminders_sent += 1
    case.follow_up_at = now + FOLLOW_UP[CaseState(case.state)]
    session.flush()
    detail = {"waiting_for": waiting_for, "number": case.reminders_sent}
    record(session, case, ME, "reminder", detail)


@DBOS.workflow(name="follow_up")
def follow_up(now: datetime, _context: Any) -> None:
    for case_id in overdue_cases(now):
        try:
            chase(case_id, now)
        except Exception:
            # One bad case must not stop the follow-up of all the others.
            log.exception("Following up on case %s failed", case_id)


# ---------- the process ----------


@db.transaction
def note_restart(case_id: int) -> None:
    session = _session()
    detail = {"reason": "The last Worker process stopped in the middle of this case."}
    record(session, lock_case(session, case_id), ME, "resumed", detail)


def _note_interrupted_cases() -> None:
    """Make recovery visible in the trace. DBOS itself does the recovering, in DBOS.launch()."""
    client = DBOSClient(system_database_url=settings.worker_database_url, application_name=APP_NAME)
    for workflow in client.list_workflows(status="PENDING", name=WORKFLOW):
        if workflow.input is not None:
            note_restart(workflow.input["args"][0])
    client.destroy()


def launch() -> None:
    _note_interrupted_cases()
    config: DBOSConfig = {
        "name": APP_NAME,
        "system_database_url": settings.worker_database_url,
        "run_migrations": False,
        # Recovery picks up unfinished work of the SAME executor and version, so both are fixed.
        # By default DBOS derives the version from the source code, and then deploying a bug fix
        # would strand every case in progress.
        "executor_id": "worker-1",
        "application_version": WORKFLOW_VERSION,
    }
    DBOS(config=config)
    DBOS.launch()
    DBOS.register_queue(QUEUE, worker_concurrency=settings.worker_concurrency)
    DBOS.apply_schedules(
        [
            {
                "schedule_name": "follow-up",
                "workflow_fn": follow_up,
                "schedule": settings.follow_up_cron,
            }
        ]
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    launch()
    log.info("Worker %s is ready.", settings.worker_version)
    stop.wait()
    DBOS.destroy()


if __name__ == "__main__":
    main()
