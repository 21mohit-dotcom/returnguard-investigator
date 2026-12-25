"""The single door between the Worker and its tools.

Every call goes through call_tool(): look for an earlier identical request, check the policy,
validate the arguments, act, and write to the trace. Refusals are results, not exceptions, so
they are always saved in the trace.

A tool that reads another system goes through the door twice, because a web request must not hold a
database transaction open. The first call returns what to look up. The second brings the answer, and
the policy is checked again: a human may have pulled the kill switch in between.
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
from investigator.sources import Lookup
from investigator.states import CaseState
from investigator.tools import TOOLS, Found, Tool


@dataclass(frozen=True)
class ToolOutcome:
    effect: Effect
    reason: str
    evidence_ids: list[int] = field(default_factory=list)
    lookup: Lookup | None = None  # set when the Worker has to fetch this and call again


@dataclass(frozen=True)
class Answer:
    """What the gateway said. No record is an answer too, so this is not the same as no Answer."""

    document: dict[str, Any] | None


def content_hash(payload: dict[str, Any]) -> str:
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def call_tool(
    session: Session,
    case_id: int,
    name: str,
    raw_args: dict[str, Any],
    who: Who,
    answer: Answer | None = None,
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
        if tool.remote is None:
            assert tool.read is not None  # noqa: S101 (guaranteed by the registry)
            return _save(session, case, who, tool, decision.reason, tool.read(session, case))
        if answer is None:
            return ToolOutcome(Effect.ALLOW, decision.reason, lookup=tool.remote.lookup(case))
        found = tool.remote.read(case, answer.document)
        return _save(session, case, who, tool, decision.reason, [found])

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


def look(session: Session, case: Case, name: str) -> list[Found]:
    """Read without leaving anything on the case file, for a version that only watches.

    The same policy applies. It only covers our own database: a watching version uses the outside
    records that the champion has already fetched.
    """
    tool = TOOLS[name]
    decision = policy.check(
        name, tool.rule, current_limits(session), CaseState(case.state), case.exposure_inr
    )
    if decision.effect is not Effect.ALLOW or tool.read is None:
        raise PermissionError(f"{name}: {decision.reason}")
    return tool.read(session, case)


def _refuse(
    session: Session, case: Case, who: Who, name: str, args: dict[str, Any], reason: str
) -> ToolOutcome:
    record(session, case, who, "tool_denied", {"tool": name, "args": args, "reason": reason})
    return ToolOutcome(Effect.DENY, reason)


def _save(
    session: Session, case: Case, who: Who, tool: Tool, reason: str, found: list[Found]
) -> ToolOutcome:
    ids = [store_evidence(session, case, tool.rule.name, item) for item in found]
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
