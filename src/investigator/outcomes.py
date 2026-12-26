"""Is the Worker doing its job? Measured on live cases, against targets that were set beforehand.

The goal: stop fraud, leave genuine customers alone, and cost reviewers little time. What a human
decided counts as the truth. Nothing here is an estimate: times come from the case file, and money
is what was at stake, not what was saved. What this cannot see is in docs/business-goal.md.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from statistics import median
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from investigator.models import Action, Approval, Case, Judgement, QualityCheck, Trace
from investigator.states import CaseState

ENOUGH_CASES = 30  # below this, a share says more about chance than about the Worker
FIRST_ANSWER_SECONDS = 300
FIRST_ANSWERS_IN_TIME = 0.95


@dataclass(frozen=True)
class Closed:
    """A case that a human closed, and what the Worker had made of it."""

    fraud: bool
    exposure_inr: Decimal
    recommendation: str | None  # the last one: fraud, legit, ask_customer, hand_over, or none
    customer_asked: bool
    only_agreed: bool  # the reviewer accepted a proposal, or confirmed a clearance


@dataclass(frozen=True)
class Share:
    part: Decimal | int
    whole: Decimal | int
    cases: int  # how many cases it rests on


def _agreed(cases: Sequence[Closed]) -> Share:
    verdicts = [c for c in cases if c.recommendation in ("fraud", "legit")]
    agreed = sum((c.recommendation == "fraud") == c.fraud for c in verdicts)
    return Share(agreed, len(verdicts), len(verdicts))


def _accused(cases: Sequence[Closed]) -> Share:
    honest = [c for c in cases if not c.fraud]
    return Share(sum(c.recommendation == "fraud" for c in honest), len(honest), len(honest))


def _questioned(cases: Sequence[Closed]) -> Share:
    honest = [c for c in cases if not c.fraud]
    return Share(sum(c.customer_asked for c in honest), len(honest), len(honest))


def _missed(cases: Sequence[Closed]) -> Share:
    fraud = [c for c in cases if c.fraud]
    missed = [c for c in fraud if c.recommendation == "legit"]
    return Share(
        sum(c.exposure_inr for c in missed), sum(c.exposure_inr for c in fraud), len(fraud)
    )


def _only_agree(cases: Sequence[Closed]) -> Share:
    return Share(sum(c.only_agreed for c in cases), len(cases), len(cases))


@dataclass(frozen=True)
class Target:
    name: str
    limit: float
    at_least: bool
    share: Callable[[Sequence[Closed]], Share]
    per: str


# Changing a target is a change to the business goal, so it is code that someone reviews. The Worker
# has no way to change one.
TARGETS = (
    Target("Fraud money it called harmless", 0.05, False, _missed, "of the money in fraud cases"),
    Target("Genuine customers accused", 0.02, False, _accused, "of genuine customers"),
    Target("Genuine customers questioned", 0.20, False, _questioned, "of genuine customers"),
    Target("Verdicts that humans agreed with", 0.90, True, _agreed, "of its verdicts"),
    Target("Reviewer only had to agree", 0.60, True, _only_agree, "of the cases humans closed"),
)


def measure(target: Target, cases: Sequence[Closed]) -> dict[str, Any]:
    share = target.share(cases)
    value = float(share.part) / float(share.whole) if share.whole else None
    return _against(target.name, target.per, target.limit, target.at_least, value, share.cases)


def _against(
    name: str, per: str, limit: float, at_least: bool, value: float | None, cases: int
) -> dict[str, Any]:
    if value is None or cases < ENOUGH_CASES:
        status = "too_few"
    else:
        status = "met" if (value >= limit if at_least else value <= limit) else "missed"
    return {
        "name": name,
        "per": per,
        "limit": limit,
        "at_least": at_least,
        "value": value,
        "cases": cases,
        "status": status,
    }


def overview(session: Session, days: int) -> dict[str, Any]:
    since = select(func.now() - timedelta(days=days)).scalar_subquery()
    closed = _closed(session, since)
    waits = _first_answers(session, since)
    in_time = (
        sum(seconds <= FIRST_ANSWER_SECONDS for seconds in waits) / len(waits) if waits else None
    )
    speed = _against(
        "First answer within 5 minutes",
        "of investigated cases",
        FIRST_ANSWERS_IN_TIME,
        True,
        in_time,
        len(waits),
    )
    fraud = [c for c in closed if c.fraud]
    opened, still_open = session.execute(
        select(
            func.count(),
            func.count().filter(
                Case.state.not_in(
                    (CaseState.CLOSED_FRAUD, CaseState.CLOSED_LEGIT, CaseState.AUTO_CLEARED)
                )
            ),
        ).where(Case.opened_at >= since)
    ).one()
    cleared = session.scalar(
        select(func.count()).where(Case.opened_at >= since, Case.state == CaseState.AUTO_CLEARED)
    )
    return {
        "days": days,
        "enough_cases": ENOUGH_CASES,
        "cases": {
            "opened": opened,
            "still_open": still_open,
            "closed_by_humans": len(closed),
            "cleared_alone": cleared,
        },
        "targets": [*(measure(target, closed) for target in TARGETS), speed],
        "median_seconds_to_first_answer": median(waits) if waits else None,
        "money": {
            "fraud_cases": len(fraud),
            "at_stake_inr": sum((c.exposure_inr for c in fraud), Decimal(0)),
            "called_fraud_inr": sum(
                (c.exposure_inr for c in fraud if c.recommendation == "fraud"), Decimal(0)
            ),
        },
    }


def _closed(session: Session, since: Any) -> list[Closed]:
    last = (
        select(Judgement.recommendation)
        .where(Judgement.case_id == Case.id, Judgement.role == "champion")
        .order_by(Judgement.round.desc())
        .limit(1)
        .scalar_subquery()
    )
    asked = exists().where(Trace.case_id == Case.id, Trace.kind == "customer_message")
    accepted = exists().where(
        Approval.case_id == Case.id,
        Approval.decision == "approved",
        Approval.action_id == Action.id,
        Action.tool == "propose_disposition",
    )
    confirmed = exists().where(QualityCheck.case_id == Case.id, QualityCheck.result == "agreed")
    rows = session.execute(
        select(Case.state, Case.exposure_inr, last, asked, accepted | confirmed).where(
            Case.opened_at >= since,
            Case.state.in_((CaseState.CLOSED_FRAUD, CaseState.CLOSED_LEGIT)),
        )
    )
    return [
        Closed(state == CaseState.CLOSED_FRAUD, exposure, recommendation, was_asked, only_agreed)
        for state, exposure, recommendation, was_asked, only_agreed in rows
    ]


def _first_answers(session: Session, since: Any) -> list[float]:
    """Seconds from the event to the Worker's first judgement, for every case that got one."""
    first = (
        select(Judgement.case_id, func.min(Judgement.created_at).label("at"))
        .where(Judgement.role == "champion")
        .group_by(Judgement.case_id)
        .subquery()
    )
    seconds = func.extract("epoch", first.c.at - Case.opened_at)
    rows = session.scalars(
        select(seconds).join(first, first.c.case_id == Case.id).where(Case.opened_at >= since)
    )
    return [float(row) for row in rows]
