"""What humans do: decide proposals, close or reopen cases, and set the Worker's limits.

Only the API process uses this module. The Worker process cannot, even by importing it, because
its database user has no permission for these writes (see migrations/versions/0002).
"""

from decimal import Decimal
from typing import Literal

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from investigator.case_file import Who, db_now, lock_case, move, record
from investigator.intake import Enqueue
from investigator.models import Action, Approval, WorkerSettingsRow
from investigator.policy import Autonomy
from investigator.states import Actor, CaseState

CLOSE_AS = {"fraud": CaseState.CLOSED_FRAUD, "legit": CaseState.CLOSED_LEGIT}


class ApprovalNotFoundError(Exception):
    pass


class AlreadyDecidedError(Exception):
    pass


def decide(
    session: Session,
    approval_id: int,
    decision: Literal["approved", "rejected"],
    reviewer: str,
    note: str,
) -> CaseState:
    case_id = session.scalar(select(Approval.case_id).where(Approval.id == approval_id))
    if case_id is None:
        raise ApprovalNotFoundError(f"Approval {approval_id} not found.")
    case = lock_case(session, case_id)  # one lock order everywhere: always the case first
    approval = session.get_one(Approval, approval_id)
    if approval.decision is not None:
        raise AlreadyDecidedError(f"{approval.decided_by} already {approval.decision} this.")
    action = session.get_one(Action, approval.action_id)

    who = Who(Actor.HUMAN, reviewer)
    approval.decision = decision
    approval.decided_by = reviewer
    approval.decided_at = db_now(session)
    approval.note = note
    session.flush()
    detail = {"approval_id": approval_id, "tool": action.tool, "decision": decision, "note": note}
    record(session, case, who, "approval_decided", detail)

    if decision == "rejected":
        move(session, case, CaseState.NEEDS_HUMAN, who, f"Rejected {action.tool}: {note}")
    elif action.tool == "propose_disposition":
        move(session, case, CLOSE_AS[action.args["outcome"]], who, "Approved the proposal.")
    elif action.tool == "request_customer_info":
        # Sending is simulated: the approved question is written to the trace.
        record(session, case, who, "customer_message", {"text": action.args["question"]})
        move(session, case, CaseState.AWAITING_INFO, who, "Question sent.")
    else:
        raise ValueError(f"No rule for approving '{action.tool}'.")
    return CaseState(case.state)


def close(
    session: Session, case_id: int, outcome: Literal["fraud", "legit"], reviewer: str, note: str
) -> None:
    """Close a case the Worker handed over."""
    move(session, lock_case(session, case_id), CLOSE_AS[outcome], Who(Actor.HUMAN, reviewer), note)


def overturn(session: Session, case_id: int, reviewer: str, note: str) -> None:
    """Take back an automatic clearance."""
    who = Who(Actor.HUMAN, reviewer)
    move(session, lock_case(session, case_id), CaseState.NEEDS_HUMAN, who, note)


def retry(session: Session, case_id: int, reviewer: str, note: str, enqueue: Enqueue) -> None:
    """Send a handed-over case back to the Worker, for example after an outage."""
    case = lock_case(session, case_id)
    move(session, case, CaseState.INVESTIGATING, Who(Actor.HUMAN, reviewer), note)
    case.round += 1
    session.flush()
    enqueue(session, case)


def set_limits(
    session: Session,
    *,
    enabled: bool,
    level: Autonomy,
    auto_clear_max_inr: Decimal,
    reviewer: str,
    reason: str,
) -> None:
    """Add a new settings row. Old rows stay, so there is a history of who changed what."""
    session.execute(
        insert(WorkerSettingsRow).values(
            enabled=enabled,
            autonomy_level=int(level),
            auto_clear_max_inr=auto_clear_max_inr,
            changed_by=reviewer,
            reason=reason,
        )
    )
