"""What the dashboard shows. Only questions to the database: every change goes through review.py
and release.py, exactly as it does for someone using the API directly."""

from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from investigator import autonomy, handoff, learned
from investigator.case_file import current_limits, current_release
from investigator.models import (
    Action,
    Approval,
    Case,
    Comparison,
    Evidence,
    QualityCheck,
    Trace,
)
from investigator.policy import RESERVED_FOR_HUMANS, Autonomy, Limits, check
from investigator.states import CLOSED, Actor, CaseState
from investigator.tools import TOOLS
from investigator.versions import VERSIONS

FINISHED_SHOWN = 30
OPEN_SHOWN = 200
PAGE = 100

# What someone looks for in the activity of all cases, and the trace lines that belong to it.
GROUPS: dict[str, ColumnElement[bool]] = {
    "blocked": Trace.kind == "tool_denied",
    "recovery": Trace.kind.in_(("resumed", "failure", "model_unavailable")),
    "human": Trace.actor == Actor.HUMAN,
    "follow_up": Trace.kind == "reminder",
    "duplicates": Trace.kind == "duplicate_event",
}


def work(session: Session) -> dict[str, Any]:
    """Every open case, biggest expected loss first, and the cases that were finished last."""
    query = (
        select(Case, Approval.id, Action.tool, Action.args)
        .outerjoin(Approval, (Approval.case_id == Case.id) & Approval.decision.is_(None))
        .outerjoin(Action, Action.id == Approval.action_id)
    )
    to_check = select(QualityCheck.case_id).where(QualityCheck.result.is_(None))
    still_open = Case.state.not_in(CLOSED) | Case.id.in_(to_check)
    rows = [
        *session.execute(
            query.where(still_open)
            .order_by(Case.expected_loss_inr.desc(), Case.id)
            .limit(OPEN_SHOWN)
        ),
        *session.execute(
            query.where(~still_open).order_by(Case.closed_at.desc()).limit(FINISHED_SHOWN)
        ),
    ]
    checks = set(session.scalars(to_check))
    evidence = _latest_evidence(session, [row[0] for row in rows if row[0].state not in CLOSED])
    original = handoff.original_amounts(session, [row[0].id for row in rows])
    limits = current_limits(session)
    learned.load(session)
    release = current_release(session)
    champion = VERSIONS.get(release.champion)
    last_seen = select(func.max(Trace.created_at)).where(Trace.actor == Actor.WORKER)
    return {
        "now": session.scalar(select(func.now())),
        "worker": {
            "enabled": limits.enabled,
            "level": limits.level,
            "champion": release.champion,
            "challenger": release.challenger,
            "uses_model": champion is not None and champion.model is not None,
            "last_seen": session.scalar(last_seen),
        },
        "cases": [
            {
                "id": case.id,
                "transaction_id": case.transaction_id,
                "customer_id": case.customer_id,
                "source": case.source,
                "state": case.state,
                "exposure_inr": case.exposure_inr,
                "original_amount": original.get(case.id),
                "expected_loss_inr": case.expected_loss_inr,
                "risk_score": case.risk_score,
                "needs_human_reason": case.needs_human_reason,
                "opened_at": case.opened_at,
                "closed_at": case.closed_at,
                "check_waiting": case.id in checks,
                "proposal": tool and {"tool": tool, "outcome": args.get("outcome")},
                "evidence": evidence.get(case.id, []),
            }
            for case, _, tool, args in rows
        ],
    }


def _latest_evidence(session: Session, cases: list[Case]) -> dict[int, list[dict[str, Any]]]:
    """What the Worker read in the current round, and all replies: enough to say what a case is
    about without opening it."""
    found: dict[int, list[dict[str, Any]]] = {}
    rounds = {case.id: case.round for case in cases}
    for item in session.scalars(
        select(Evidence).where(Evidence.case_id.in_(rounds)).order_by(Evidence.id)
    ):
        if item.round == rounds[item.case_id] or item.source_tool == "customer_reply":
            found.setdefault(item.case_id, []).append(
                {"source_tool": item.source_tool, "trust": item.trust, "payload": item.payload}
            )
    return found


def activity(session: Session, group: str | None, before: int | None) -> dict[str, Any]:
    """The trace of all cases together, newest first."""
    query = select(Trace, Case.transaction_id).join(Case, Case.id == Trace.case_id)
    if group is not None:
        query = query.where(GROUPS[group])
    if before is not None:
        query = query.where(Trace.id < before)
    counts = session.execute(
        select(func.count(), *(func.count().filter(rule) for rule in GROUPS.values()))
    ).one()
    return {
        "counts": dict(zip(("all", *GROUPS), counts, strict=True)),
        "lines": [
            {
                "id": trace.id,
                "case_id": trace.case_id,
                "transaction_id": transaction_id,
                "actor": trace.actor,
                "actor_name": trace.actor_name,
                "kind": trace.kind,
                "detail": trace.detail,
                "created_at": trace.created_at,
            }
            for trace, transaction_id in session.execute(
                query.order_by(Trace.id.desc()).limit(PAGE)
            )
        ],
    }


def permissions(session: Session, record_needed: int) -> dict[str, Any]:
    """What each tool may do at each level. It asks the real policy check, so this cannot drift."""
    limits = current_limits(session)

    def effect(name: str, level: Autonomy) -> str:
        allowed = Limits(enabled=True, level=level, auto_clear_max_inr=limits.auto_clear_max_inr)
        exposure = limits.auto_clear_max_inr
        return check(name, TOOLS[name].rule, allowed, CaseState.INVESTIGATING, exposure).effect

    return {
        "level_3": {
            "gates": autonomy.gates(session, limits.auto_clear_max_inr, record_needed),
            "checks": autonomy.checks(session),
        },
        "tools": [
            {
                "name": name,
                "description": tool.description,
                "tier": tool.rule.tier,
                "effects": [effect(name, level) for level in Autonomy],
            }
            for name, tool in TOOLS.items()
        ],
        "reserved_for_humans": sorted(RESERVED_FOR_HUMANS),
    }


def comparisons(session: Session) -> list[dict[str, Any]]:
    rows = session.scalars(select(Comparison).order_by(Comparison.id.desc()).limit(20))
    return [
        {
            "id": row.id,
            "report": row.report,
            "submitted_by": row.submitted_by,
            "submitted_at": row.submitted_at,
        }
        for row in rows
    ]
