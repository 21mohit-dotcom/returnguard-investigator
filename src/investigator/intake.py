"""Turn reported transactions into cases, and customer replies into evidence.

Saving the event, opening the case and queueing the investigation happen in ONE database
transaction. Either all three exist or none do, so a crash cannot lose a case.
"""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from investigator.case_file import Who, lock_case, move, record
from investigator.executor import store_evidence
from investigator.models import Case, EntityLink, Event
from investigator.states import Actor, CaseState
from investigator.tools import Found

# Called inside the open transaction to queue an investigation of (session, case).
Enqueue = Callable[[Session, Case], None]


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(pattern=r"^[a-z_]{1,32}$", description="returnguard, agent_transfers, ...")
    event_id: str = Field(min_length=1, max_length=64, description="The sender's unique event id")
    transaction_id: str = Field(min_length=1, max_length=64)
    customer_id: str = Field(min_length=1, max_length=64)
    exposure_inr: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    original_amount: str | None = Field(
        default=None,
        pattern=r"^[A-Z]{3} \d{1,10}\.\d{2}$",
        description="If not in rupees: BRL 207.46",
    )
    risk_score: int = Field(ge=0, le=100)
    fraud_probability: float | None = Field(default=None, ge=0, le=1)
    reasons: list[str] = Field(default_factory=list, max_length=10)
    customer_note: str = Field(default="", max_length=2000)
    device: str | None = Field(default=None, max_length=160)
    address: str | None = Field(default=None, max_length=160)
    payout_account: str | None = Field(default=None, max_length=160)
    occurred_at: AwareDatetime


@dataclass(frozen=True)
class IntakeResult:
    status: str  # opened, duplicate, added_to_case or below_threshold
    case_id: int | None


def expected_loss(event: EventIn) -> Decimal:
    """Probability x money at risk. A rules-only score has no probability, so use score / 100."""
    probability = event.fraud_probability
    if probability is None:
        probability = event.risk_score / 100
    return (Decimal(str(probability)) * event.exposure_inr).quantize(Decimal("0.01"))


def receive_event(
    session: Session, event: EventIn, min_score: int, enqueue: Enqueue
) -> IntakeResult:
    who = Who(Actor.SYSTEM, event.source)
    # ON CONFLICT DO NOTHING: of several identical deliveries, exactly one inserts the row.
    event_pk = session.scalar(
        insert(Event)
        .values(
            source=event.source,
            event_id=event.event_id,
            transaction_id=event.transaction_id,
            customer_id=event.customer_id,
            exposure_inr=event.exposure_inr,
            payload=event.model_dump(mode="json"),
            occurred_at=event.occurred_at,
        )
        .on_conflict_do_nothing()
        .returning(Event.id)
    )
    if event_pk is None:
        known = session.scalars(
            select(Event).where(Event.source == event.source, Event.event_id == event.event_id)
        ).one()
        if known.case_id is not None:
            case = lock_case(session, known.case_id)
            record(session, case, who, "duplicate_event", {"event_id": event.event_id})
        return IntakeResult("duplicate", known.case_id)

    _save_links(session, event)
    saved = session.get_one(Event, event_pk)
    case_pk = None
    if event.risk_score >= min_score:
        case_pk = session.scalar(
            insert(Case)
            .values(
                source=event.source,
                transaction_id=event.transaction_id,
                customer_id=event.customer_id,
                exposure_inr=event.exposure_inr,
                risk_score=event.risk_score,
                fraud_probability=event.fraud_probability,
                expected_loss_inr=expected_loss(event),
            )
            .on_conflict_do_nothing()
            .returning(Case.id)
        )
    if case_pk is None:
        # Too low to investigate, or this transaction already has a case.
        existing = session.scalar(
            select(Case.id).where(
                Case.source == event.source, Case.transaction_id == event.transaction_id
            )
        )
        if existing is None:
            return IntakeResult("below_threshold", None)
        saved.case_id = existing
        case = lock_case(session, existing)
        record(session, case, who, "event_added", {"event_id": event.event_id})
        return IntakeResult("added_to_case", existing)

    saved.case_id = case_pk
    session.flush()
    case = lock_case(session, case_pk)
    record(
        session,
        case,
        who,
        "case_opened",
        {
            "event_id": event.event_id,
            "risk_score": event.risk_score,
            "exposure_inr": str(event.exposure_inr),
            "expected_loss_inr": str(case.expected_loss_inr),
        },
    )
    enqueue(session, case)
    return IntakeResult("opened", case.id)


def _save_links(session: Session, event: EventIn) -> None:
    links: dict[str, str | None] = {
        "device": event.device,
        "address": event.address,
        "payout_account": event.payout_account,
    }
    for link_type, value in links.items():
        if value:
            session.execute(
                insert(EntityLink)
                .values(
                    link_type=link_type,
                    link_value=value,
                    customer_id=event.customer_id,
                    first_seen_at=event.occurred_at,
                )
                .on_conflict_do_nothing()
            )


def receive_reply(session: Session, case_id: int, text: str, enqueue: Enqueue) -> None:
    """Store what the customer said as untrusted evidence and start another round."""
    case = lock_case(session, case_id)
    who = Who(Actor.SYSTEM, "customer_reply")
    move(session, case, CaseState.INVESTIGATING, who, "The customer replied.")
    case.round += 1
    session.flush()
    found = Found(
        source_ref=f"cases/{case.id}/replies/{case.round}",
        trust="untrusted_text",
        summary="The customer replied to our question.",
        payload={"text": text},
    )
    store_evidence(session, case, "customer_reply", found)
    enqueue(session, case)
