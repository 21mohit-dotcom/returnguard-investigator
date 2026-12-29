"""The Worker process:  python -m investigator.worker

DBOS makes the investigation durable. Each step below is one Postgres transaction that also saves
DBOS's own checkpoint, so a step has either fully happened or not happened at all. After a crash,
the workflow restarts, skips the saved steps and carries on from the next one. Several of these
processes can run at once, and then another one takes over at once: see crew.py.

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

from investigator import crew, learned, llm, policy, sources
from investigator.assessment import Assessment, Item, Recommendation, verify_claims
from investigator.case_file import (
    FOLLOW_UP,
    Who,
    current_limits,
    current_release,
    lock_case,
    move,
    record,
)
from investigator.config import worker_settings
from investigator.executor import Answer, ToolOutcome, call_tool, look
from investigator.llm import ModelAnswer, ModelRequest, ModelUnavailableError
from investigator.models import Case, Claim, Evidence, Judgement
from investigator.policy import Effect
from investigator.queueing import APP_NAME, QUEUE, WORKFLOW, WORKFLOW_VERSION
from investigator.sources import Lookup
from investigator.states import Actor, CaseState
from investigator.tools import TOOLS, remember, remote_tools_for
from investigator.versions import VERSIONS, Plan, Version

log = logging.getLogger("investigator.worker")
settings = worker_settings()
GATEWAY_TRIES = 4

# run_migrations=False: the Worker's database user may not create or alter tables.
db = SQLAlchemyDatasource.create(settings.worker_database_url, run_migrations=False)


def _session() -> Session:
    return db.sql_session()


# ---------- steps ----------


def _me(version: str) -> Who:
    return Who(Actor.WORKER, version)


def _champion() -> Who:
    return _me(current_release(_session()).champion)


@db.transaction
def start(case_id: int, round_: int) -> Plan | None:
    """What this round will do, or None if there is no work left."""
    session = _session()
    case = lock_case(session, case_id)
    if case.round != round_ or case.state not in (CaseState.NEW, CaseState.INVESTIGATING):
        return None  # a human has dealt with it since it was queued
    learned.load(session)
    release = current_release(session)
    if case.state == CaseState.NEW:
        me = _me(release.champion)
        move(session, case, CaseState.INVESTIGATING, me, "Picked up from the queue.")
    version = VERSIONS.get(release.champion)
    if version is None:
        problem = f"This Worker does not contain the version in force, {release.champion}."
        return Plan(release.champion, [], None, problem)
    if release.champion_fingerprint not in (None, version.fingerprint):
        problem = f"{version.name} was changed after a human promoted it."
        return Plan(version.name, [], None, problem)
    connected = settings.gateway_url and case.source in settings.gateway_sources
    remote = remote_tools_for(case.source) if connected else []
    return Plan(version.name, [*version.reads, *remote], release.challenger)


@db.transaction
def use_tool(
    case_id: int, version: str, name: str, args: dict[str, Any], answer: Answer | None = None
) -> ToolOutcome:
    return call_tool(_session(), case_id, name, args, _me(version), answer)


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


@DBOS.step()
def ask_model(request: ModelRequest) -> ModelAnswer:
    """Its own step, so that a crash after the answer does not pay for the same answer twice."""
    return llm.ask(request, settings)


def _evidence(case: Case) -> list[Item]:
    rows = _session().scalars(
        select(Evidence)
        .where(
            Evidence.case_id == case.id,
            or_(Evidence.round == case.round, Evidence.source_tool == "customer_reply"),
        )
        .order_by(Evidence.id)
    )
    return [Item(e.id, e.source_tool, e.trust, e.summary, e.payload) for e in rows]


def _save_judgement(
    case_id: int,
    round_: int,
    role: str,
    version: Version,
    recommendation: str | None,
    detail: dict[str, Any],
) -> None:
    _session().execute(
        insert(Judgement).values(
            case_id=case_id,
            round=round_,
            role=role,
            version=version.name,
            fingerprint=version.fingerprint,
            recommendation=recommendation,
            detail=detail,
        )
    )


def _model_use(version: Version, answers: list[ModelAnswer]) -> dict[str, Any]:
    if version.model is None or not answers:
        return {}
    use = {
        "name": version.model.name,
        "requests": len(answers),
        "prompt_tokens": sum(a.prompt_tokens for a in answers),
        "completion_tokens": sum(a.completion_tokens for a in answers),
        "seconds": round(sum(a.seconds for a in answers), 2),
        "from_saved_answers": all(a.saved for a in answers),
    }
    return {"model": use}


@db.transaction
def assess(
    case_id: int, version_name: str, answers: list[ModelAnswer]
) -> Assessment | ModelRequest:
    """The champion's judgement. Saves nothing until it is complete."""
    session = _session()
    version = VERSIONS[version_name]
    case = lock_case(session, case_id)
    evidence = _evidence(case)
    result = version.judge(evidence, [a.text for a in answers])
    if isinstance(result, ModelRequest):
        return result
    remember(session, case)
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
        **_model_use(version, answers),
    }
    record(session, case, _me(version_name), "assessment", detail)
    summary = {"rationale": result.rationale, **_model_use(version, answers)}
    _save_judgement(case_id, case.round, "champion", version, result.recommendation, summary)
    return result


@db.transaction
def look_for_challenger(case_id: int, version_name: str) -> list[Item]:
    """What the challenger will judge: the champion's evidence, and whatever else it reads.

    The extra evidence is never stored on the case. Its numbers are below zero, so they cannot be
    mistaken for stored evidence.
    """
    session = _session()
    case = lock_case(session, case_id)
    items = _evidence(case)
    have = {item.source_tool for item in items}
    number = 0
    for name in VERSIONS[version_name].reads:
        if name in have:
            continue
        for found in look(session, case, name):
            number -= 1
            items.append(Item(number, name, found.trust, found.summary, found.payload))
    return items


@db.transaction
def save_challenger(
    case_id: int, round_: int, version_name: str, recommendation: str | None, detail: dict[str, Any]
) -> None:
    version = VERSIONS[version_name]
    _save_judgement(case_id, round_, "challenger", version, recommendation, detail)


@db.transaction
def may_clear_alone(case_id: int) -> bool:
    case = lock_case(_session(), case_id)
    name = "clear_low_exposure_case"
    limits, state = current_limits(_session()), CaseState(case.state)
    decision = policy.check(name, TOOLS[name].rule, limits, state, case.exposure_inr)
    return decision.effect is Effect.ALLOW


@db.transaction
def hand_over(case_id: int, version: str, reason: str, kind: str) -> None:
    session = _session()
    case = lock_case(session, case_id)
    record(session, case, _me(version), kind, {"reason": reason})
    if case.state == CaseState.INVESTIGATING:
        move(session, case, CaseState.NEEDS_HUMAN, _me(version), reason)


# ---------- the investigation ----------


@DBOS.workflow(name=WORKFLOW)
def investigate(case_id: int, round_: int) -> str:
    plan = start(case_id, round_)
    if plan is None:
        return "skipped"
    version = plan.version
    if plan.problem:
        hand_over(case_id, version, plan.problem, "stopped")
        return "stopped"
    shadow = Shadow(case_id, round_, plan.challenger)
    try:
        outcome = _work(case_id, plan, shadow)
    except ModelUnavailableError as error:
        hand_over(case_id, version, str(error), "model_unavailable")
        outcome = "failed"
    except SourceUnavailableError as error:
        # Deciding without the record would look the same as deciding with it, so do not decide.
        hand_over(case_id, version, str(error), "failure")
        outcome = "failed"
    except Exception as error:
        # Never leave a case half done: a failure becomes work for a human, with the reason.
        log.exception("Investigation of case %s failed", case_id)
        reason = f"The Worker failed: {type(error).__name__}: {error}"
        hand_over(case_id, version, reason, "failure")
        outcome = "failed"
    # Last, because a model may take minutes, and the case should not wait for an opinion that
    # changes nothing.
    shadow.judge()
    return outcome


def _work(case_id: int, plan: Plan, shadow: "Shadow") -> str:
    version = plan.version
    for name in plan.reads:
        time.sleep(settings.demo_pause_seconds)
        read = use_tool(case_id, version, name, {})
        if read.lookup is not None:
            read = use_tool(case_id, version, name, {}, ask_gateway(read.lookup))
        if read.effect is Effect.DENY:
            hand_over(case_id, version, read.reason, "stopped")
            return "stopped"
    shadow.look()
    answers: list[ModelAnswer] = []
    while isinstance(result := assess(case_id, version, answers), ModelRequest):
        answers.append(ask_model(result))
    tool, args = _next_action(case_id, result)
    if tool is None:
        hand_over(case_id, version, result.rationale, "handed_over")
        return "handed_over"
    outcome = use_tool(case_id, version, tool, args)
    if outcome.effect is Effect.DENY:
        hand_over(case_id, version, f"{result.rationale} ({outcome.reason})", "stopped")
        return "stopped"
    return str(outcome.effect)


class Shadow:
    """The challenger judges the same evidence. Nothing it says reaches the case or the reviewer,
    and if it fails, that is a result for the comparison and no concern of the case."""

    def __init__(self, case_id: int, round_: int, name: str | None) -> None:
        self.case_id, self.round = case_id, round_
        self.name = name if name in VERSIONS else None
        self.items: list[Item] | None = None

    def look(self) -> None:
        """While the case is still open for reading, so before the champion acts."""
        if self.name is None:
            return
        try:
            self.items = look_for_challenger(self.case_id, self.name)
        except Exception as error:
            self._save(None, {"error": f"{type(error).__name__}: {error}"})

    def judge(self) -> None:
        if self.name is None or self.items is None:
            return
        version = VERSIONS[self.name]
        answers: list[ModelAnswer] = []
        try:
            while isinstance(
                result := version.judge(self.items, [a.text for a in answers]), ModelRequest
            ):
                answers.append(ask_model(result))
        except ModelUnavailableError as error:
            self._save(None, {"unavailable": str(error)})
            return
        except Exception as error:
            self._save(None, {"error": f"{type(error).__name__}: {error}"})
            return
        detail = {
            "rationale": result.rationale,
            "extra_evidence": [{"id": i.id, "summary": i.summary} for i in self.items if i.id < 0],
            "downgraded": verify_claims(result.claims, self.items).downgraded,
            **_model_use(version, answers),
        }
        self._save(result.recommendation, detail)

    def _save(self, recommendation: str | None, detail: dict[str, Any]) -> None:
        assert self.name is not None  # noqa: S101 (both callers have checked)
        save_challenger(self.case_id, self.round, self.name, recommendation, detail)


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
    me = _champion()
    learned.load(session)
    version = VERSIONS.get(me.name)
    reminders = version.max_customer_reminders if version else 0
    if case.state == CaseState.INVESTIGATING:
        move(session, case, CaseState.NEEDS_HUMAN, me, "The investigation stalled.")
        return
    if case.state == CaseState.AWAITING_INFO and (case.reminders_sent >= reminders):
        move(session, case, CaseState.NEEDS_HUMAN, me, "The customer did not reply.")
        return
    waiting_for = "customer" if case.state == CaseState.AWAITING_INFO else "reviewer"
    case.reminders_sent += 1
    case.follow_up_at = now + FOLLOW_UP[CaseState(case.state)]
    session.flush()
    detail = {"waiting_for": waiting_for, "number": case.reminders_sent}
    record(session, case, me, "reminder", detail)


@DBOS.workflow(name="follow_up")
def follow_up(now: datetime, _context: Any) -> None:
    for case_id in overdue_cases(now):
        try:
            chase(case_id, now)
        except Exception:
            # One bad case must not stop the follow-up of all the others.
            log.exception("Following up on case %s failed", case_id)


# ---------- learning ----------


@db.transaction
def look_for_lessons() -> int | None:
    return learned.look_for_lessons(_session())


@DBOS.workflow(name="learn")
def learn(_now: datetime, _context: Any) -> None:
    look_for_lessons()


# ---------- the process ----------


@db.transaction
def note_restart(case_id: int) -> None:
    session = _session()
    detail = {"reason": "A Worker process stopped in the middle of this case."}
    record(session, lock_case(session, case_id), _champion(), "resumed", detail)


def _note_interrupted_cases(client: DBOSClient, executors: list[str]) -> None:
    """Make recovery visible in the trace. DBOS itself does the recovering."""
    with Session(db.engine) as session:
        learned.load(session)  # an interrupted case may have been started by one of these
    for workflow in client.list_workflows(status="PENDING", name=WORKFLOW, executor_id=executors):
        if workflow.input is not None:
            note_restart(workflow.input["args"][0])


def _take_over(client: DBOSClient, executors: list[str]) -> None:
    _note_interrupted_cases(client, executors)
    log.warning("Taking over the work of %s, which stopped.", ", ".join(executors))
    DBOS.recover_workflows(executors)


class Running:
    """What launch() starts besides DBOS, so that shut_down() can end it."""

    def __init__(self, stop: threading.Event) -> None:
        self.stop = stop
        self.seat = crew.Seat(settings.worker_database_url)
        self.client = DBOSClient(
            system_database_url=settings.worker_database_url, application_name=APP_NAME
        )
        self.lookout = threading.Thread(target=self._look_after, daemon=True)

    def _unfinished(self) -> set[str]:
        pending = self.client.list_workflows(status="PENDING", load_input=False)
        return {w.executor_id for w in pending if w.executor_id}

    def _look_after(self) -> None:
        crew.look_after(
            self.seat,
            self._unfinished,
            lambda executors: _take_over(self.client, executors),
            self.stop,
            settings.look_after_seconds,
        )


def launch(stop: threading.Event) -> Running:
    running = Running(stop)
    me = crew.name(running.seat.number)
    _note_interrupted_cases(running.client, [me])
    config: DBOSConfig = {
        "name": APP_NAME,
        "system_database_url": settings.worker_database_url,
        "run_migrations": False,
        # A process that starts carries on with what the last one in this seat has left behind.
        "executor_id": me,
        # Only work of the same version is picked up, so it is fixed. By default DBOS derives the
        # version from the source code, and then deploying a bug fix would strand every case in
        # progress.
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
            },
            {"schedule_name": "learn", "workflow_fn": learn, "schedule": settings.learn_cron},
        ]
    )

    running.lookout.start()
    return running


def shut_down(running: Running) -> None:
    running.stop.set()
    running.lookout.join()
    DBOS.destroy()
    running.client.destroy()
    running.seat.leave()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    running = launch(stop)
    log.info("The Worker is ready. Versions it contains: %s.", ", ".join(VERSIONS))
    stop.wait()
    shut_down(running)


if __name__ == "__main__":
    main()
