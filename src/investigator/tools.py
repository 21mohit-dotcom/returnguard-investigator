"""Every tool the Worker has. If a capability is not in TOOLS, the Worker does not have it.

To add a tool: write its arguments model, write a handler if it does work by itself, and add one
`_register(...)` line with its tier and lowest autonomy level.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from investigator.models import Case, EntityLink, Event
from investigator.policy import RESERVED_FOR_HUMANS, Autonomy, Tier, ToolRule
from investigator.states import CaseState

HISTORY_DAYS = 90
Trust = Literal["trusted_data", "untrusted_text"]


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(Args):
    pass


class NoteArgs(Args):
    text: str = Field(min_length=1, max_length=2000)


class DispositionArgs(Args):
    outcome: Literal["fraud", "legit"]
    rationale: str = Field(min_length=1, max_length=2000)


class QuestionArgs(Args):
    question: str = Field(min_length=1, max_length=1000)
    rationale: str = Field(min_length=1, max_length=2000)


class ClearArgs(Args):
    rationale: str = Field(min_length=1, max_length=2000)


@dataclass(frozen=True)
class Found:
    """One piece of evidence, before it is stored."""

    source_ref: str
    trust: Trust
    summary: str
    payload: dict[str, Any]


ReadHandler = Callable[[Session, Case], list[Found]]


@dataclass(frozen=True)
class Tool:
    rule: ToolRule
    args: type[Args]
    description: str
    read: ReadHandler | None = None


TOOLS: dict[str, Tool] = {}


def _register(
    name: str,
    tier: Tier,
    min_level: Autonomy,
    args: type[Args],
    description: str,
    read: ReadHandler | None = None,
) -> None:
    if name in RESERVED_FOR_HUMANS:
        raise ValueError(f"'{name}' is reserved for humans and cannot become a tool.")
    if name in TOOLS:
        raise ValueError(f"'{name}' is already registered.")
    if (tier is Tier.READ) != (read is not None):
        raise ValueError("Read tools need a read handler, and only read tools have one.")
    TOOLS[name] = Tool(ToolRule(name, tier, min_level), args, description, read)


def _this_event(session: Session, case: Case) -> Event:
    return session.scalars(
        select(Event).where(Event.case_id == case.id).order_by(Event.id).limit(1)
    ).one()


def _get_transaction(session: Session, case: Case) -> list[Found]:
    event = _this_event(session, case)
    found = [
        Found(
            source_ref=f"events/{event.id}",
            trust="trusted_data",
            summary=f"Risk score {case.risk_score}/100, exposure ₹{case.exposure_inr}. "
            f"Score reasons: {'; '.join(event.payload['reasons']) or 'none given'}.",
            payload={
                "risk_score": case.risk_score,
                "exposure_inr": str(case.exposure_inr),
                "reasons": event.payload["reasons"],
            },
        )
    ]
    if note := event.payload["customer_note"]:
        # Kept apart from the record above, so nobody mistakes what a customer typed for data.
        found.append(
            Found(
                source_ref=f"events/{event.id}#customer_note",
                trust="untrusted_text",
                summary="The customer wrote a note.",
                payload={"text": note},
            )
        )
    return found


def _get_customer_history(session: Session, case: Case) -> list[Found]:
    """Only what was known before this transaction: the ReturnGuard rule against leakage."""
    event = _this_event(session, case)
    count, total = session.execute(
        select(func.count(), func.coalesce(func.sum(Event.exposure_inr), 0)).where(
            Event.customer_id == case.customer_id,
            Event.occurred_at < event.occurred_at,
            Event.occurred_at >= event.occurred_at - timedelta(days=HISTORY_DAYS),
        )
    ).one()
    confirmed = _confirmed_fraud_customers(session, [case.customer_id])
    return [
        Found(
            source_ref=f"customers/{case.customer_id}/history",
            trust="trusted_data",
            summary=f"{count} earlier events worth ₹{total} in {HISTORY_DAYS} days; "
            f"{'has' if confirmed else 'no'} fraud confirmed by a human.",
            payload={
                "earlier_events": count,
                "earlier_exposure_inr": str(total),
                "confirmed_fraud": bool(confirmed),
            },
        )
    ]


def _find_linked_customers(session: Session, case: Case) -> list[Found]:
    mine = (
        select(EntityLink.link_type, EntityLink.link_value)
        .where(EntityLink.customer_id == case.customer_id)
        .subquery()
    )
    rows = session.execute(
        select(EntityLink.link_type, EntityLink.customer_id)
        .join(
            mine,
            (EntityLink.link_type == mine.c.link_type)
            & (EntityLink.link_value == mine.c.link_value),
        )
        .where(EntityLink.customer_id != case.customer_id)
        .order_by(EntityLink.link_type, EntityLink.customer_id)
    ).all()
    shared: dict[str, list[str]] = {}
    for link_type, customer_id in rows:
        shared.setdefault(link_type, []).append(customer_id)
    others = sorted({customer_id for _, customer_id in rows})
    confirmed = _confirmed_fraud_customers(session, others)
    return [
        Found(
            source_ref=f"customers/{case.customer_id}/links",
            trust="trusted_data",
            summary=f"Shares a device, address or payout account with {len(others)} other "
            f"customers; {len(confirmed)} of them have fraud confirmed by a human.",
            payload={"shared": shared, "customers": others, "confirmed_fraud": confirmed},
        )
    ]


def _confirmed_fraud_customers(session: Session, customer_ids: list[str]) -> list[str]:
    """Only human-closed cases count. The Worker's own suspicions never feed back as facts."""
    return list(
        session.scalars(
            select(Case.customer_id)
            .where(Case.customer_id.in_(customer_ids), Case.state == CaseState.CLOSED_FRAUD)
            .distinct()
            .order_by(Case.customer_id)
        )
    )


_register(
    "get_transaction",
    Tier.READ,
    Autonomy.SHADOW,
    NoArgs,
    "The reported transaction, its risk score and the customer's note.",
    _get_transaction,
)
_register(
    "get_customer_history",
    Tier.READ,
    Autonomy.SHADOW,
    NoArgs,
    "The customer's earlier events and any confirmed fraud.",
    _get_customer_history,
)
_register(
    "find_linked_customers",
    Tier.READ,
    Autonomy.SHADOW,
    NoArgs,
    "Other customers on the same device, address or payout account.",
    _find_linked_customers,
)
_register(
    "add_note",
    Tier.INTERNAL,
    Autonomy.SHADOW,
    NoteArgs,
    "Write a note on the case file.",
)
_register(
    "propose_disposition",
    Tier.PROPOSE,
    Autonomy.SUGGEST,
    DispositionArgs,
    "Ask a human to close the case as fraud or legitimate.",
)
_register(
    "request_customer_info",
    Tier.PROPOSE,
    Autonomy.ASSIST,
    QuestionArgs,
    "Ask a human to approve a question to the customer.",
)
_register(
    "clear_low_exposure_case",
    Tier.BOUNDED,
    Autonomy.BOUNDED,
    ClearArgs,
    "Close a low-exposure case that looks legitimate, without approval.",
)
