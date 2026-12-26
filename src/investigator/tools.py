"""Every tool the Worker has. If a capability is not in TOOLS, the Worker does not have it.

To add a tool: write its arguments model, write a handler if it does work by itself, and add one
`_register(...)` line with its tier and lowest autonomy level. A tool that reads another system gets
a `Remote` instead of a handler: what to ask the gateway, and what to make of the answer.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session, aliased

from investigator.models import Case, CaseVector, EntityLink, Event
from investigator.policy import RESERVED_FOR_HUMANS, Autonomy, Tier, ToolRule
from investigator.precedents import MAX_DISTANCE, NEIGHBOURS, to_vector
from investigator.sources import Lookup, Record, ReturnRecord, TransferRecord
from investigator.states import CaseState

HISTORY_DAYS = 90
TRANSFER_LIMIT_INR = 5000  # a common limit for one assisted cash transfer
NEWCOMER_DAYS = 7
CHAIN_STEPS = 3  # further away, almost everyone is connected to everyone
CROWD = 5  # a device with more customers than this belongs to a counter, not to a person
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
class Remote:
    """How to read one kind of record from another system."""

    case_source: str  # only cases reported by this source have such a record
    lookup: Callable[[Case], Lookup]
    read: Callable[[Case, dict[str, Any] | None], Found]


@dataclass(frozen=True)
class Tool:
    rule: ToolRule
    args: type[Args]
    description: str
    read: ReadHandler | None = None
    remote: Remote | None = None


TOOLS: dict[str, Tool] = {}


def _register(
    name: str,
    tier: Tier,
    min_level: Autonomy,
    args: type[Args],
    description: str,
    read: ReadHandler | None = None,
    remote: Remote | None = None,
) -> None:
    if name in RESERVED_FOR_HUMANS:
        raise ValueError(f"'{name}' is reserved for humans and cannot become a tool.")
    if name in TOOLS:
        raise ValueError(f"'{name}' is already registered.")
    if (read is not None) + (remote is not None) != (tier is Tier.READ):
        raise ValueError("Read tools need one way to read, and only read tools have one.")
    TOOLS[name] = Tool(ToolRule(name, tier, min_level), args, description, read, remote)


def remote_tools_for(case_source: str) -> list[str]:
    return [n for n, t in TOOLS.items() if t.remote and t.remote.case_source == case_source]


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


def _find_transfer_patterns(session: Session, case: Case) -> list[Found]:
    event = _this_event(session, case)
    amounts = list(
        session.scalars(
            select(Event.exposure_inr).where(
                Event.customer_id == case.customer_id,
                Event.occurred_at <= event.occurred_at,
                Event.occurred_at > event.occurred_at - timedelta(days=1),
            )
        )
    )
    just_under = [a for a in amounts if TRANSFER_LIMIT_INR * 0.9 <= a < TRANSFER_LIMIT_INR]
    mine = select(EntityLink.link_value).where(
        EntityLink.customer_id == case.customer_id, EntityLink.link_type == "payout_account"
    )
    newcomers = list(
        session.scalars(
            select(EntityLink.customer_id)
            .where(
                EntityLink.link_type == "payout_account",
                EntityLink.link_value.in_(mine),
                EntityLink.customer_id != case.customer_id,
                EntityLink.first_seen_at <= event.occurred_at,
                EntityLink.first_seen_at > event.occurred_at - timedelta(days=NEWCOMER_DAYS),
            )
            .distinct()
            .order_by(EntityLink.customer_id)
        )
    )
    return [
        Found(
            source_ref=f"customers/{case.customer_id}/patterns",
            trust="trusted_data",
            summary=f"{len(amounts)} transactions in 24 hours, {len(just_under)} of them just "
            f"under ₹{TRANSFER_LIMIT_INR}; {len(newcomers)} other customers started using the "
            f"same payout account in the last {NEWCOMER_DAYS} days.",
            payload={
                "in_24_hours": len(amounts),
                "just_under_limit": len(just_under),
                "limit_inr": TRANSFER_LIMIT_INR,
                "newcomers_on_payout_account": newcomers,
            },
        )
    ]


def _follow_links(session: Session, case: Case) -> list[Found]:
    """Who is connected over several steps, nearest first, until someone with confirmed fraud.

    Addresses are left out: a street would connect everybody. So are devices with a crowd on them.
    """
    came_from: dict[str, tuple[str, str]] = {}  # customer -> who led to them, and through what
    close: dict[str, list[str]] = {}
    edge, seen = [case.customer_id], {case.customer_id}
    fraudster = None
    for step in range(1, CHAIN_STEPS + 1):
        found = [n for n in _neighbours(session, edge) if n[2] not in seen]
        for owner, link_type, customer_id in found:
            if step == 1 and customer_id not in close.setdefault(link_type, []):
                close[link_type].append(customer_id)
            came_from.setdefault(customer_id, (owner, link_type))
        edge = sorted({customer_id for _, _, customer_id in found})
        seen.update(edge)
        if confirmed := _confirmed_fraud_customers(session, edge):
            fraudster = confirmed[0]
            break
    chain: list[dict[str, str]] = []
    at = fraudster
    while at in came_from:
        owner, link_type = came_from[at]
        chain.insert(0, {"through": link_type, "customer": at})
        at = owner
    path = " → ".join(f"{c['through'].replace('_', ' ')} → {c['customer']}" for c in chain)
    return [
        Found(
            source_ref=f"customers/{case.customer_id}/chain",
            trust="trusted_data",
            summary=f"Fraud confirmed by a human is {len(chain)} step(s) away: {path}."
            if chain
            else f"No confirmed fraud within {CHAIN_STEPS} steps of shared devices and payout "
            f"accounts, among {len(came_from)} connected customers.",
            payload={
                "chain": chain,
                "close": close,
                "connected": len(came_from),
                "max_steps": CHAIN_STEPS,
                "crowd": CROWD,
            },
        )
    ]


def _neighbours(session: Session, customers: list[str]) -> list[tuple[str, str, str]]:
    """(customer, what they share, the other customer), without crowded devices."""
    mine, theirs, anyone = aliased(EntityLink), aliased(EntityLink), aliased(EntityLink)
    people = (
        select(func.count())
        .where(anyone.link_type == mine.link_type, anyone.link_value == mine.link_value)
        .scalar_subquery()
    )
    rows = session.execute(
        select(mine.customer_id, mine.link_type, theirs.customer_id)
        .join(
            theirs,
            (theirs.link_type == mine.link_type) & (theirs.link_value == mine.link_value),
        )
        .where(
            mine.customer_id.in_(customers),
            theirs.customer_id != mine.customer_id,
            (mine.link_type == "payout_account")
            | ((mine.link_type == "device") & (people <= CROWD)),
        )
        .order_by(mine.customer_id, mine.link_type, theirs.customer_id)
    )
    return [(owner, link_type, customer) for owner, link_type, customer in rows]


def _vector(session: Session, case: Case) -> list[float]:
    """From the same reads that a judgement sees, so both describe the same case."""
    reads = (
        _get_transaction,
        _get_customer_history,
        _find_linked_customers,
        _find_transfer_patterns,
    )
    return to_vector(*(read(session, case)[0].payload for read in reads))


def remember(session: Session, case: Case) -> None:
    """Once per case, whatever version is in force, so a later version finds precedents."""
    session.execute(
        insert(CaseVector)
        .values(case_id=case.id, vector=_vector(session, case))
        .on_conflict_do_nothing()
    )


def _find_similar_cases(session: Session, case: Case) -> list[Found]:
    """Only cases that a human closed, and each customer once: otherwise someone could make many
    harmless cases first, and be their own precedent. The customer's own cases are in the history.
    """
    distance = CaseVector.vector.l2_distance(_vector(session, case))
    nearest_per_customer = (
        select(Case.id, Case.state, distance.label("distance"))
        .join(CaseVector, CaseVector.case_id == Case.id)
        .where(
            Case.state.in_((CaseState.CLOSED_FRAUD, CaseState.CLOSED_LEGIT)),
            Case.customer_id != case.customer_id,
            distance <= MAX_DISTANCE,
        )
        .ext(distinct_on(Case.customer_id))
        .order_by(Case.customer_id, distance, Case.id)
        .subquery()
    )
    rows = session.execute(
        select(nearest_per_customer)
        .order_by(nearest_per_customer.c.distance, nearest_per_customer.c.id)
        .limit(NEIGHBOURS)
    ).all()
    fraud = sum(row.state == CaseState.CLOSED_FRAUD for row in rows)
    return [
        Found(
            source_ref=f"cases/{case.id}/similar",
            trust="trusted_data",
            summary=f"Humans have closed {len(rows)} similar cases: {fraud} as fraud and "
            f"{len(rows) - fraud} as legitimate."
            if rows
            else "Humans have not closed a similar case yet.",
            payload={
                "cases": [
                    {
                        "case_id": row.id,
                        "outcome": str(row.state).removeprefix("closed_"),
                        "distance": round(row.distance, 3),
                    }
                    for row in rows
                ],
                "looked_for": NEIGHBOURS,
                "max_distance": MAX_DISTANCE,
            },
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


# ---------- records in other systems ----------


def _conflicts(case: Case, record: Record, system: str) -> list[str]:
    """Where the system of record contradicts what was reported to us."""
    found = []
    if record.customer_id != case.customer_id:
        found.append(f"{system} says the customer is {record.customer_id}, not {case.customer_id}.")
    if record.amount_inr != case.exposure_inr:
        found.append(f"{system} says ₹{record.amount_inr}; ₹{case.exposure_inr} was reported.")
    return found


def _no_record(ref: str, system: str) -> Found:
    text = f"{system} has no record of this transaction."
    return Found(ref, "trusted_data", text, {"found": False, "conflicts": [text]})


def _read_return(case: Case, document: dict[str, Any] | None) -> Found:
    ref = f"returnguard/returns/{case.transaction_id}"
    if document is None:
        return _no_record(ref, "ReturnGuard")
    record = ReturnRecord.model_validate(document)
    conflicts = _conflicts(case, record, "ReturnGuard")
    if record.review_decision is not None:
        conflicts.append(f"A ReturnGuard analyst already decided: {record.review_decision}.")
    past = "ReturnGuard has no history for it"
    if record.earlier_returns is not None:
        past = (
            f"before it, {record.earlier_returns} returns worth ₹{record.earlier_refunds_inr}, "
            f"{record.earlier_vague_reasons} of them with a vague reason"
        )
    return Found(
        source_ref=ref,
        trust="trusted_data",
        summary=f"ReturnGuard: ₹{record.amount_inr} return, {record.status}, inspection "
        f"{record.inspection_result or 'not done'}; {past}; "
        f"{record.confirmed_fraud_cases} fraud cases confirmed by its analysts.",
        payload={
            "found": True,
            "conflicts": conflicts,
            "confirmed_fraud": record.confirmed_fraud_cases > 0,
            "record": record.model_dump(mode="json"),
        },
    )


def _read_transfer(case: Case, document: dict[str, Any] | None) -> Found:
    ref = f"fineract/clients/{case.customer_id}/transfers/{case.transaction_id}"
    if document is None:
        return _no_record(ref, "Fineract")
    record = TransferRecord.model_validate(document)
    conflicts = _conflicts(case, record, "Fineract")
    if record.reversed:
        conflicts.append("Fineract shows that this transfer was already reversed.")
    payee = "the payee is not recorded"
    if record.earlier_transfers_to_same_payee is not None:
        payee = f"{record.earlier_transfers_to_same_payee} of them to the same payee"
    return Found(
        source_ref=ref,
        trust="trusted_data",
        summary=f"Fineract: ₹{record.amount_inr} transferred on {record.made_on}; customer since "
        f"{record.customer_since or 'an unknown date'}; {record.earlier_transfers} earlier "
        f"transfers worth ₹{record.earlier_transfers_inr}, {payee}; "
        f"{record.other_transfers_that_day} others that day.",
        payload={"found": True, "conflicts": conflicts, "record": record.model_dump(mode="json")},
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
    "find_transfer_patterns",
    Tier.READ,
    Autonomy.SHADOW,
    NoArgs,
    "Many transfers just under a limit, or many new customers on one payout account.",
    _find_transfer_patterns,
)
_register(
    "follow_links",
    Tier.READ,
    Autonomy.SHADOW,
    NoArgs,
    "Chains of shared devices and payout accounts that lead to confirmed fraud.",
    _follow_links,
)
_register(
    "find_similar_cases",
    Tier.READ,
    Autonomy.SHADOW,
    NoArgs,
    "The most similar cases that humans have closed, and how.",
    _find_similar_cases,
)
_register(
    "get_returnguard_record",
    Tier.READ,
    Autonomy.SHADOW,
    NoArgs,
    "ReturnGuard's own record of the return, and what it knew about the customer at that time.",
    remote=Remote(
        case_source="returnguard",
        lookup=lambda case: Lookup("/returnguard/return", {"transaction_id": case.transaction_id}),
        read=_read_return,
    ),
)
_register(
    "get_core_banking_record",
    Tier.READ,
    Autonomy.SHADOW,
    NoArgs,
    "Fineract's own record of the transfer, and the customer's transfers before it.",
    remote=Remote(
        case_source="agent_transfers",
        lookup=lambda case: Lookup(
            "/fineract/transfer",
            {"customer_id": case.customer_id, "transaction_id": case.transaction_id},
        ),
        read=_read_transfer,
    ),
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
