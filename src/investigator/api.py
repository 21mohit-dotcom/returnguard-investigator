"""The API: events come in, humans decide.   uvicorn investigator.api:app

It runs separately from the Worker, with its own database user. Reviewer endpoints need a reviewer
key, which the Worker process never has.
"""

import hmac
from collections.abc import Awaitable, Callable, Iterator
from decimal import Decimal
from functools import lru_cache
from pathlib import Path as FilePath
from typing import Annotated, Any, Literal

from dbos import DBOSClient
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.orm import Session

from investigator import autonomy, dashboard, handoff, intake, learned, outcomes, release, review
from investigator.case_file import CaseNotFoundError
from investigator.config import api_settings
from investigator.intake import Enqueue, EventIn
from investigator.models import (
    Action,
    Approval,
    Base,
    Case,
    Claim,
    Evidence,
    Trace,
    WorkerSettingsRow,
)
from investigator.policy import Autonomy
from investigator.queueing import APP_NAME, make_enqueue
from investigator.states import CaseState, IllegalTransitionError

app = FastAPI(title="ReturnGuard Investigator")


@lru_cache
def engine() -> Engine:
    return create_engine(api_settings().app_database_url, pool_pre_ping=True)


@lru_cache
def enqueue_function() -> Enqueue:
    client = DBOSClient(
        system_database_url=api_settings().app_database_url, application_name=APP_NAME
    )
    return make_enqueue(client)


def transaction() -> Iterator[Session]:
    """One database transaction per request: commit if the endpoint returns, else roll back."""
    with Session(engine(), expire_on_commit=False) as session, session.begin():
        yield session


DEMO_VISITOR = "demo-visitor"


def reviewer(x_reviewer_key: Annotated[str, Header()] = "") -> str:
    demo_key = api_settings().demo_key
    if demo_key and hmac.compare_digest(demo_key.encode(), x_reviewer_key.encode()):
        return DEMO_VISITOR
    for key, name in api_settings().reviewer_keys.items():
        if hmac.compare_digest(key.encode(), x_reviewer_key.encode()):
            return name
    raise HTTPException(401, "A valid X-Reviewer-Key header is required.")


def manager(who: Annotated[str, Depends(reviewer)]) -> str:
    """A reviewer who may also change the Worker itself."""
    if who == DEMO_VISITOR or who not in api_settings().managers:
        raise HTTPException(403, "You can decide cases. Only a manager can change the Worker.")
    return who


def _note(who: str, text: str) -> str:
    """Anybody can be a demo visitor, and the next one would read what this one typed."""
    return "Decided in the public demo." if who == DEMO_VISITOR else text


def event_sender(x_event_key: Annotated[str, Header()] = "") -> None:
    if not hmac.compare_digest(api_settings().event_api_key.encode(), x_event_key.encode()):
        raise HTTPException(401, "A valid X-Event-Key header is required.")


# scope="function": commit before the response is sent, so a client never gets a success message
# for something that was not saved.
Db = Annotated[Session, Depends(transaction, scope="function")]
Queue = Annotated[Enqueue, Depends(enqueue_function)]
Reviewer = Annotated[str, Depends(reviewer)]
Manager = Annotated[str, Depends(manager)]
ReturnId = Annotated[str, Path(pattern=r"^[0-9]{1,9}$")]


@app.exception_handler(CaseNotFoundError)
@app.exception_handler(review.ApprovalNotFoundError)
@app.exception_handler(learned.NoSuchSuggestionError)
def _not_found(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 404)


@app.exception_handler(IllegalTransitionError)
@app.exception_handler(review.AlreadyDecidedError)
@app.exception_handler(release.ReleaseError)
@app.exception_handler(autonomy.NotEarnedError)
def _conflict(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 409)


class IntakeOut(BaseModel):
    status: str
    case_id: int | None


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class DecisionIn(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=2000)


class CloseIn(BaseModel):
    outcome: Literal["fraud", "legit"]
    note: str = Field(min_length=1, max_length=2000)


class CheckIn(BaseModel):
    agrees: bool
    note: str = Field(min_length=1, max_length=2000)


class NoteIn(BaseModel):
    note: str = Field(min_length=1, max_length=2000)


class LimitsIn(BaseModel):
    enabled: bool
    autonomy_level: Autonomy
    auto_clear_max_inr: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    reason: str = Field(min_length=1, max_length=500)


class ChallengerIn(BaseModel):
    version: str | None
    reason: str = Field(min_length=1, max_length=500)


class PromoteIn(BaseModel):
    comparison_id: int
    reason: str = Field(min_length=1, max_length=500)


class ProblemIn(BaseModel):
    problem: handoff.Problem


class RollbackIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@app.get("/health")
def health(db: Db) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/demo")
def get_demo() -> dict[str, str]:
    """For the sign-in page of a public copy. It is empty everywhere else."""
    return {"key": api_settings().demo_key}


# ---------- events from other systems ----------


@app.post("/events", dependencies=[Depends(event_sender)])
def post_event(event: EventIn, db: Db, enqueue: Queue, response: Response) -> IntakeOut:
    settings = api_settings()
    result = intake.receive_event(db, event, settings.min_score_to_investigate, enqueue)
    response.status_code = 201 if result.status == "opened" else 200
    return IntakeOut(status=result.status, case_id=result.case_id)


@app.post("/cases/{case_id}/reply", dependencies=[Depends(event_sender)], status_code=202)
def post_reply(case_id: int, body: ReplyIn, db: Db, enqueue: Queue) -> dict[str, str]:
    intake.receive_reply(db, case_id, body.text, enqueue)
    return {"status": "investigating"}


# ---------- from ReturnGuard to the investigation of one of its returns ----------


@app.get("/returnguard/progress")
def get_progress(request: Request, db: Db, response: Response) -> dict[str, dict[str, str]]:
    """Read by ReturnGuard's page in the browser: no login needed, so no verdict given away."""
    origin = request.headers.get("origin", "")
    if origin in api_settings().returnguard_origins:
        response.headers["Access-Control-Allow-Origin"] = origin
    response.headers["Vary"] = "Origin"
    return {"returns": handoff.progress(db)}


@app.get("/returnguard/{return_id}", include_in_schema=False)
def open_return(return_id: ReturnId) -> RedirectResponse:
    """The address that ReturnGuard links to. It stays the same if the dashboard changes."""
    return RedirectResponse(f"/dashboard/#/return/{return_id}")


@app.get("/returns/requested", dependencies=[Depends(event_sender)])
def get_requested_returns(db: Db) -> list[str]:
    """For the feed: the returns it should fetch before all others."""
    return handoff.waiting(db)


@app.get("/returns/{return_id}")
def get_return(return_id: ReturnId, db: Db, _: Reviewer) -> dict[str, Any]:
    return handoff.status(db, return_id)


@app.post("/returns/{return_id}/investigate", status_code=202)
def post_investigate(return_id: ReturnId, db: Db, who: Reviewer) -> dict[str, Any]:
    """Ask for a return that has no case yet."""
    handoff.request(db, return_id, who)
    return handoff.status(db, return_id)


@app.post("/returns/{return_id}/problem", dependencies=[Depends(event_sender)], status_code=204)
def post_problem(return_id: ReturnId, body: ProblemIn, db: Db) -> None:
    """The feed could not bring it in."""
    handoff.report_problem(db, return_id, body.problem)


# ---------- what reviewers see and decide ----------


@app.get("/cases")
def list_cases(
    db: Db, _: Reviewer, state: CaseState | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    """Biggest expected loss first."""
    query = select(Case).order_by(Case.expected_loss_inr.desc(), Case.id).limit(min(limit, 200))
    if state is not None:
        query = query.where(Case.state == state)
    return [_row(case) for case in db.scalars(query)]


@app.get("/cases/{case_id}")
def get_case(case_id: int, db: Db, _: Reviewer) -> dict[str, Any]:
    """The complete case file, including the execution trace."""
    case = db.get(Case, case_id)
    if case is None:
        raise CaseNotFoundError(f"Case {case_id} not found.")
    sections: dict[str, type[Any]] = {
        "evidence": Evidence,
        "claims": Claim,
        "actions": Action,
        "approvals": Approval,
        "trace": Trace,
    }
    file = {
        name: [_row(r) for r in db.scalars(select(m).where(m.case_id == case_id).order_by(m.id))]
        for name, m in sections.items()
    }
    web = api_settings().returnguard_web_url
    about = {
        **_row(case),
        "original_amount": handoff.original_amounts(db, [case_id]).get(case_id),
    }
    return {"case": about, "returnguard_link": handoff.link_back(db, case, web), **file}


@app.get("/approvals")
def pending_approvals(db: Db, _: Reviewer) -> list[dict[str, Any]]:
    """Proposals waiting for a decision, biggest expected loss first."""
    rows = db.execute(
        select(Approval, Action, Case)
        .join(Action, Action.id == Approval.action_id)
        .join(Case, Case.id == Approval.case_id)
        .where(Approval.decision.is_(None))
        .order_by(Case.expected_loss_inr.desc(), Approval.id)
    ).all()
    return [
        {
            "approval_id": approval.id,
            "case_id": case.id,
            "expected_loss_inr": case.expected_loss_inr,
            "proposal": action.tool,
            "args": action.args,
        }
        for approval, action, case in rows
    ]


@app.post("/approvals/{approval_id}/decision")
def post_decision(approval_id: int, body: DecisionIn, db: Db, who: Reviewer) -> dict[str, str]:
    state = review.decide(db, approval_id, body.decision, who, _note(who, body.note))
    return {"case_state": state}


@app.post("/cases/{case_id}/close")
def post_close(case_id: int, body: CloseIn, db: Db, who: Reviewer) -> dict[str, str]:
    review.close(db, case_id, body.outcome, who, _note(who, body.note))
    return {"status": "closed"}


@app.post("/cases/{case_id}/check")
def post_check(case_id: int, body: CheckIn, db: Db, who: Reviewer) -> dict[str, str]:
    """Look at a case that the Worker cleared alone. If it was wrong, it also loses level 3."""
    state = autonomy.check(db, case_id, body.agrees, who, _note(who, body.note))
    return {"case_state": state}


@app.post("/cases/{case_id}/retry", status_code=202)
def post_retry(case_id: int, body: NoteIn, db: Db, who: Reviewer, enqueue: Queue) -> dict[str, str]:
    review.retry(db, case_id, who, _note(who, body.note), enqueue)
    return {"status": "investigating"}


# ---------- what the dashboard shows ----------


@app.get("/work")
def get_work(db: Db, _: Reviewer) -> dict[str, Any]:
    return {**dashboard.work(db), "returnguard_url": api_settings().returnguard_web_url}


@app.get("/activity")
def get_activity(
    db: Db,
    _: Reviewer,
    group: Literal["blocked", "recovery", "human", "follow_up", "duplicates"] | None = None,
    before: int | None = None,
) -> dict[str, Any]:
    return dashboard.activity(db, group, before)


@app.get("/outcomes")
def get_outcomes(
    db: Db, _: Reviewer, days: Annotated[int, Query(ge=1, le=365)] = 30
) -> dict[str, Any]:
    """Is the Worker doing its job? Live cases of the last days, against the targets."""
    return outcomes.overview(db, days)


@app.get("/permissions")
def get_permissions(db: Db, _: Reviewer) -> dict[str, Any]:
    return dashboard.permissions(db, api_settings().min_record_to_clear_alone)


# ---------- the Worker's limits: kill switch and autonomy ----------


@app.get("/limits")
def get_limits(db: Db, _: Reviewer) -> list[dict[str, Any]]:
    """Every setting there has been, newest (in force) first."""
    rows = db.scalars(select(WorkerSettingsRow).order_by(WorkerSettingsRow.id.desc()).limit(50))
    return [_row(row) for row in rows]


@app.post("/limits", status_code=201)
def post_limits(body: LimitsIn, db: Db, who: Manager) -> dict[str, str]:
    autonomy.set_limits(
        db,
        enabled=body.enabled,
        level=body.autonomy_level,
        auto_clear_max_inr=body.auto_clear_max_inr,
        reviewer=who,
        reason=body.reason,
        record_needed=api_settings().min_record_to_clear_alone,
    )
    return {"status": "in force"}


# ---------- which version of the Worker is in force ----------


@app.get("/versions")
def get_versions(db: Db, _: Reviewer) -> dict[str, Any]:
    """Champion, challenger, and how the two compare on live cases."""
    return release.overview(db)


@app.get("/versions/{name}/definition")
def get_definition(name: str, db: Db, _: Reviewer) -> learned.Definition:
    """A version that the Worker suggested, as a file, to test it on cases with known answers."""
    return learned.find(db, name)


@app.get("/versions/history")
def get_version_history(db: Db, _: Reviewer) -> list[dict[str, Any]]:
    return [_row(row) for row in release.history(db)]


@app.post("/versions/challenger", status_code=201)
def post_challenger(body: ChallengerIn, db: Db, who: Manager) -> dict[str, str | None]:
    """Start (or, with null, stop) a version in shadow."""
    release.set_challenger(db, body.version, who, body.reason)
    return {"challenger": body.version}


@app.get("/versions/comparisons")
def get_comparisons(db: Db, _: Reviewer) -> list[dict[str, Any]]:
    return dashboard.comparisons(db)


@app.post("/versions/comparisons", status_code=201)
def post_comparison(body: release.Report, db: Db, who: Manager) -> dict[str, int]:
    return {"comparison_id": release.submit_comparison(db, body, who)}


@app.get("/versions/comparisons/{comparison_id}/gates")
def get_gates(comparison_id: int, db: Db, _: Reviewer) -> list[autonomy.Gate]:
    """What would happen if someone promoted now."""
    return release.check_gates(db, comparison_id, api_settings().min_live_cases_to_promote)


@app.post("/versions/promote", status_code=201)
def post_promote(body: PromoteIn, db: Db, who: Manager) -> dict[str, str]:
    minimum = api_settings().min_live_cases_to_promote
    return {"champion": release.promote(db, body.comparison_id, minimum, who, body.reason)}


@app.post("/versions/rollback", status_code=201)
def post_rollback(body: RollbackIn, db: Db, who: Manager) -> dict[str, str]:
    return {"champion": release.roll_back(db, who, body.reason)}


@app.get("/summary")
def summary(db: Db, _: Reviewer) -> dict[str, int]:
    """How many cases are in each state."""
    rows = db.execute(select(Case.state, func.count()).group_by(Case.state)).all()
    return {state: count for state, count in rows}


def _row(row: Base) -> dict[str, Any]:
    return {column.key: getattr(row, column.key) for column in row.__table__.columns}


# ---------- the dashboard itself: plain files, no data ----------


@app.middleware("http")
async def protect_dashboard(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """The dashboard shows text that strangers typed. It never treats that as HTML, and if it ever
    did, the browser would still refuse to run a script from it."""
    response = await call_next(request)
    if request.url.path.startswith("/dashboard"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/", include_in_schema=False)
def home() -> RedirectResponse:
    return RedirectResponse("/dashboard/")


app.mount("/dashboard", StaticFiles(directory=FilePath(__file__).parent / "web", html=True))
