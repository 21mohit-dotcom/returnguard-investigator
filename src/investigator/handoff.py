"""From a return in ReturnGuard to its investigation, and back.

ReturnGuard links to /returnguard/<return id>. The feed brings in held returns a few at a time, so
the one somebody clicks on may not have a case yet. Then a reviewer asks for it here, and the feed,
which looks every few seconds, fetches that one first. The API itself never talks to ReturnGuard.
"""

import re
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from investigator.models import Case, Event, RequestedReturn
from investigator.states import CLOSED, CaseState

SOURCE = "returnguard"
PROGRESS_SHOWN = 2000
Problem = Literal["not_held", "low_score"]


def case_of(session: Session, return_id: str) -> int | None:
    return session.scalar(
        select(Case.id).where(Case.source == SOURCE, Case.transaction_id == return_id)
    )


def status(session: Session, return_id: str) -> dict[str, Any]:
    asked = session.get(RequestedReturn, return_id)
    return {
        "case_id": case_of(session, return_id),
        "requested_at": asked and asked.requested_at,
        "problem": asked and asked.problem,
        "now": session.scalar(select(func.now())),
    }


def progress(session: Session) -> dict[str, str]:
    """For ReturnGuard's lists: how far each investigation is. Never what came out of it, because
    whoever can open ReturnGuard's pages can read this without a login here."""
    rows = session.execute(
        select(Case.transaction_id, Case.state)
        .where(Case.source == SOURCE, Case.transaction_id.regexp_match("^[0-9]+$"))
        .order_by(Case.id.desc())
        .limit(PROGRESS_SHOWN)
    )
    asked = dict.fromkeys(waiting(session), "investigating")
    return asked | {return_id: _progress(CaseState(state)) for return_id, state in rows}


def _progress(state: CaseState) -> str:
    if state in CLOSED:
        return "closed"
    if state in (CaseState.AWAITING_APPROVAL, CaseState.NEEDS_HUMAN):
        return "needs_decision"
    return "waiting_for_customer" if state is CaseState.AWAITING_INFO else "investigating"


def request(session: Session, return_id: str, reviewer: str) -> None:
    """Asking again after a problem is allowed: ReturnGuard may have put it on hold since."""
    again = {"requested_by": reviewer, "requested_at": func.now(), "problem": None}
    session.execute(
        insert(RequestedReturn)
        .values(return_id=return_id, requested_by=reviewer)
        .on_conflict_do_update(index_elements=["return_id"], set_=again)
    )


def waiting(session: Session) -> list[str]:
    has_case = select(Case.id).where(
        Case.source == SOURCE, Case.transaction_id == RequestedReturn.return_id
    )
    return list(
        session.scalars(
            select(RequestedReturn.return_id)
            .where(RequestedReturn.problem.is_(None), ~has_case.exists())
            .order_by(RequestedReturn.requested_at)
        )
    )


def report_problem(session: Session, return_id: str, problem: Problem) -> None:
    if asked := session.get(RequestedReturn, return_id):
        asked.problem = problem


def original_amounts(session: Session, case_ids: list[int]) -> dict[int, str]:
    """In the currency of the source, so that a person finds the same number on both sides."""
    amount = Event.payload["original_amount"].astext
    rows = session.execute(
        select(Event.case_id, amount)
        .where(Event.case_id.in_(case_ids), amount.is_not(None))
        .order_by(Event.id)
    )
    return {case_id: value for case_id, value in rows}


def link_back(session: Session, case: Case, returnguard_web_url: str) -> str | None:
    """Where a person decides about the refund: the held return in ReturnGuard's review queue."""
    if case.source != SOURCE or not returnguard_web_url:
        return None
    for event_id in session.scalars(select(Event.event_id).where(Event.case_id == case.id)):
        if held := re.fullmatch(r"review-case-(\d+)", event_id):
            return f"{returnguard_web_url.rstrip('/')}/queue?case={held[1]}"
    return None
