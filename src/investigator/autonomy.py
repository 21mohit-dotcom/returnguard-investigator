"""How the Worker earns level 3, where it may clear small cases alone, and how it loses it again.

    earn     humans have closed the last 30 small cases exactly as this version proposed
    check    of the cases it clears alone, some go to a human afterwards: all of a version's first
             ten, then one in five. The database picks them, and the Worker cannot see which
    pause    while ten checks are waiting, it clears nothing alone (see policy.py)
    lose     one check that finds a mistake, or a change of version, and it is back at level 2

A human still has to grant the level: a good record allows it, and never causes it. Losing it needs
nobody. Only the API process uses this module.
"""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from investigator import learned
from investigator.case_file import (
    Who,
    current_limits,
    current_release,
    db_now,
    lock_case,
    move,
    record,
)
from investigator.models import Case, Judgement, QualityCheck, WorkerSettingsRow
from investigator.policy import Autonomy
from investigator.states import Actor, CaseState, IllegalTransitionError
from investigator.versions import VERSIONS


class NotEarnedError(Exception):
    """The record of the version in force does not allow this level yet."""


@dataclass(frozen=True)
class Gate:
    name: str
    passed: bool
    detail: str


def gates(session: Session, up_to_inr: Decimal, needed: int) -> list[Gate]:
    """May the version in force clear cases up to this amount alone?

    Only verdicts by humans count, and only on cases that this version, as its code is now, called
    legitimate. Being right about fraud does not show that it can be trusted to let things go.
    """
    learned.load(session)
    release = current_release(session)
    version = VERSIONS.get(release.champion)
    verdicts = session.scalars(
        select(Case.state)
        .join(Judgement, (Judgement.case_id == Case.id) & (Judgement.round == Case.round))
        .where(
            Judgement.role == "champion",
            Judgement.version == release.champion,
            Judgement.fingerprint == (version.fingerprint if version else ""),
            Judgement.recommendation == "legit",
            Case.state.in_((CaseState.CLOSED_LEGIT, CaseState.CLOSED_FRAUD)),
            Case.exposure_inr <= up_to_inr,
        )
        .order_by(Case.closed_at.desc(), Case.id.desc())
        .limit(needed)
    ).all()
    wrong = sum(state == CaseState.CLOSED_FRAUD for state in verdicts)
    return [
        Gate(
            "Enough small cases that humans closed",
            len(verdicts) >= needed,
            f"{len(verdicts)} of {needed} up to ₹{up_to_inr} that {release.champion} "
            "called legitimate",
        ),
        Gate("Humans agreed with all of them", wrong == 0, f"{wrong} were fraud"),
    ]


def set_limits(
    session: Session,
    *,
    enabled: bool,
    level: Autonomy,
    auto_clear_max_inr: Decimal,
    reviewer: str,
    reason: str,
    record_needed: int,
) -> None:
    """Add a new settings row. Old rows stay, so there is a history of who changed what."""
    now = current_limits(session)
    more = level > now.level or auto_clear_max_inr > now.auto_clear_max_inr
    if level is Autonomy.BOUNDED and more:
        failed = [g for g in gates(session, auto_clear_max_inr, record_needed) if not g.passed]
        if failed:
            raise NotEarnedError(
                "Level 3 has to be earned. " + "; ".join(f"{g.name}: {g.detail}" for g in failed)
            )
    _add(session, enabled, level, auto_clear_max_inr, reviewer, reason)


def step_down(session: Session, who: str, reason: str) -> None:
    """Back to asking first, if it was not doing that already."""
    now = current_limits(session)
    if now.level > Autonomy.ASSIST:
        _add(session, now.enabled, Autonomy.ASSIST, now.auto_clear_max_inr, who, reason)


def _add(
    session: Session, enabled: bool, level: Autonomy, amount: Decimal, who: str, reason: str
) -> None:
    session.execute(
        insert(WorkerSettingsRow).values(
            enabled=enabled,
            autonomy_level=int(level),
            auto_clear_max_inr=amount,
            changed_by=who,
            reason=reason,
        )
    )


def check(session: Session, case_id: int, agrees: bool, reviewer: str, note: str) -> CaseState:
    """A human looks at a case that the Worker cleared alone, whether it was picked or not."""
    case = lock_case(session, case_id)
    if case.state != CaseState.AUTO_CLEARED:
        raise IllegalTransitionError(f"The Worker did not clear this case; it is {case.state}.")
    row = session.scalar(
        select(QualityCheck).where(
            QualityCheck.case_id == case_id, QualityCheck.round == case.round
        )
    )
    if row is None:
        row = QualityCheck(
            case_id=case_id, round=case.round, version=current_release(session).champion
        )
        session.add(row)
    row.result = "agreed" if agrees else "disagreed"
    row.checked_by = reviewer
    row.checked_at = db_now(session)
    row.note = note
    session.flush()
    who = Who(Actor.HUMAN, reviewer)
    record(session, case, who, "quality_check", {"agrees": agrees, "note": note})
    if agrees:
        move(session, case, CaseState.CLOSED_LEGIT, who, "The check confirmed it.")
    else:
        move(session, case, CaseState.NEEDS_HUMAN, who, note)
        reason = f"A quality check of case {case_id} found that the Worker should not clear it."
        step_down(session, reviewer, reason)
    return CaseState(case.state)


def checks(session: Session) -> dict[str, int]:
    rows = session.execute(
        select(QualityCheck.result, func.count()).group_by(QualityCheck.result)
    ).all()
    counts = {result or "waiting": count for result, count in rows}
    return {name: counts.get(name, 0) for name in ("waiting", "agreed", "disagreed")}
