"""Shared case operations: lock, move between states, write to the trace.

The Worker and the API both use these, each with its own database user.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from investigator.models import Case, QualityCheck, Release, Trace, WorkerSettingsRow
from investigator.policy import Autonomy, Limits
from investigator.states import CLOSED, Actor, CaseState, check_transition


class CaseNotFoundError(Exception):
    pass


# How long a case may stay in a state before the Worker follows up (see worker.chase).
FOLLOW_UP = {
    CaseState.INVESTIGATING: timedelta(hours=1),
    CaseState.AWAITING_APPROVAL: timedelta(hours=48),
    CaseState.AWAITING_INFO: timedelta(hours=48),
}


@dataclass(frozen=True)
class Who:
    actor: Actor
    name: str  # Worker version, reviewer name, or the event source


def lock_case(session: Session, case_id: int) -> Case:
    """Read a case and hold its row until commit, so two actors cannot change it at once."""
    case = session.scalar(select(Case).where(Case.id == case_id).with_for_update())
    if case is None:
        raise CaseNotFoundError(f"Case {case_id} not found.")
    return case


def record(session: Session, case: Case, who: Who, kind: str, detail: dict[str, Any]) -> None:
    session.execute(
        insert(Trace).values(
            case_id=case.id,
            round=case.round,
            actor=who.actor,
            actor_name=who.name,
            kind=kind,
            detail=detail,
        )
    )


def move(session: Session, case: Case, target: CaseState, who: Who, reason: str) -> None:
    """The only function that changes a case's state."""
    current = CaseState(case.state)
    check_transition(current, target, who.actor)
    now = db_now(session)
    case.state = target
    case.needs_human_reason = reason if target is CaseState.NEEDS_HUMAN else None
    case.follow_up_at = now + FOLLOW_UP[target] if target in FOLLOW_UP else None
    case.reminders_sent = 0
    case.closed_at = now if target in CLOSED else None
    session.flush()
    record(session, case, who, "transition", {"from": current, "to": target, "reason": reason})


def current_limits(session: Session) -> Limits:
    row = session.scalars(
        select(WorkerSettingsRow).order_by(WorkerSettingsRow.id.desc()).limit(1)
    ).one()
    return Limits(
        enabled=row.enabled,
        level=Autonomy(row.autonomy_level),
        auto_clear_max_inr=row.auto_clear_max_inr,
        checks_waiting=session.scalars(
            select(func.count(QualityCheck.id)).where(QualityCheck.result.is_(None))
        ).one(),
    )


def current_release(session: Session) -> Release:
    return session.scalars(select(Release).order_by(Release.id.desc()).limit(1)).one()


def db_now(session: Session) -> datetime:
    return session.scalars(select(func.now())).one()
