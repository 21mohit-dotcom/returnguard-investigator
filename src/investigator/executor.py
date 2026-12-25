"""The single door between the Worker and its tools.

Every call goes through call_tool(): look for an earlier identical request, check the policy,
validate the arguments, act, and write to the trace. Refusals are results, not exceptions, so
they are always saved in the trace.
"""

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from investigator import policy
from investigator.case_file import Who, current_limits, lock_case, move, record
from investigator.models import Action, Approval, Case, Evidence
from investigator.policy import Effect, Tier
from investigator.states import CaseState
from investigator.tools import TOOLS, Found, Tool


@dataclass(frozen=True)
class ToolOutcome:
    effect: Effect
    reason: str
    evidence_ids: list[int] = field(default_factory=list)


def content_hash(payload: dict[str, Any]) -> str:
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def call_tool(
    session: Session, case_id: int, name: str, raw_args: dict[str, Any], who: Who
) -> ToolOutcome:
    case = lock_case(session, case_id)
    key = content_hash({"case": case.id, "round": case.round, "tool": name, "args": raw_args})
    earlier = session.scalar(select(Action).where(Action.idempotency_key == key))
    if earlier is not None:
        return ToolOutcome(Effect(earlier.effect), "Already done; nothing was repeated.")

    tool = TOOLS.get(name)
    decision = policy.check(
        name,
        tool.rule if tool else None,
        current_limits(session),
        CaseState(case.state),
        case.exposure_inr,
    )
    if decision.effect is Effect.DENY or tool is None:
        return _refuse(session, case, who, name, raw_args, decision.reason)
    try:
        args = tool.args.model_validate(raw_args).model_dump()
    except ValidationError as error:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
        return _refuse(session, case, who, name, raw_args, f"Invalid arguments: {problems}")

    if tool.rule.tier is Tier.READ:
        return _read(session, case, who, tool, decision.reason)

    action_id = session.scalars(
        insert(Action)
        .values(
            case_id=case.id,
            round=case.round,
            tool=name,
            tier=tool.rule.tier,
            args=args,
            effect=decision.effect,
            idempotency_key=key,
        )
        .returning(Action.id)
    ).one()
    record(
        session,
        case,
        who,
        "tool_call",
        {"tool": name, "args": args, "effect": decision.effect, "reason": decision.reason},
    )
    if decision.effect is Effect.NEEDS_APPROVAL:
        # Only these two columns: the Worker's database user has no right to write `decision`.
        session.execute(insert(Approval).values(case_id=case.id, action_id=action_id))
        move(session, case, CaseState.AWAITING_APPROVAL, who, f"Proposed {name}.")
    elif tool.rule.tier is Tier.BOUNDED:
        move(session, case, CaseState.AUTO_CLEARED, who, args["rationale"])
    return ToolOutcome(decision.effect, decision.reason)


def _refuse(
    session: Session, case: Case, who: Who, name: str, args: dict[str, Any], reason: str
) -> ToolOutcome:
    record(session, case, who, "tool_denied", {"tool": name, "args": args, "reason": reason})
    return ToolOutcome(Effect.DENY, reason)


def _read(session: Session, case: Case, who: Who, tool: Tool, reason: str) -> ToolOutcome:
    assert tool.read is not None  # noqa: S101 (the registry guarantees it for read tools)
    ids = [
        store_evidence(session, case, tool.rule.name, found) for found in tool.read(session, case)
    ]
    detail = {"tool": tool.rule.name, "effect": Effect.ALLOW, "evidence_ids": ids}
    record(session, case, who, "tool_call", detail)
    return ToolOutcome(Effect.ALLOW, reason, ids)


def store_evidence(session: Session, case: Case, source_tool: str, found: Found) -> int:
    return session.scalars(
        insert(Evidence)
        .values(
            case_id=case.id,
            round=case.round,
            source_tool=source_tool,
            source_ref=found.source_ref,
            trust=found.trust,
            summary=found.summary,
            payload=found.payload,
            content_hash=content_hash(found.payload),
        )
        .returning(Evidence.id)
    ).one()
