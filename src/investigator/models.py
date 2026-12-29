"""The database tables.

events           every transaction reported to us, exactly as received
cases            one investigation per suspicious transaction
evidence         what the tools found, with source, trust level and content hash
claims           what the Worker concluded, labelled fact / assumption / insufficient evidence
actions          every write the Worker made or asked to make
approvals        a human's answer to a proposal
entity_links     which customers used which device, address or payout account
worker_settings  kill switch and autonomy level; every change is a new row
releases         which Worker version is in force and which one shadows it; also append-only
suggestions      better versions of itself that the Worker found in closed cases
comparisons      measured results of a challenger against the champion
judgements       what each version made of each case, including the one that only watches
case_vectors     what a case looked like, as numbers, to find similar ones
quality_checks   which cases the Worker cleared alone a human looks at, and what they found
requested_returns  held returns a reviewer wants investigated next
traces           append-only log of everything that happened to a case
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {  # noqa: RUF012
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
        Decimal: Numeric(14, 2),
    }


def _case_fk() -> Mapped[int]:
    return mapped_column(ForeignKey("cases.id"), index=True)


def _now() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


class Event(Base):
    __tablename__ = "events"
    # The sender's own event id. A repeated delivery hits this constraint and opens nothing.
    __table_args__ = (UniqueConstraint("source", "event_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    event_id: Mapped[str] = mapped_column(String(64))
    transaction_id: Mapped[str] = mapped_column(String(64))
    customer_id: Mapped[str] = mapped_column(String(64), index=True)
    exposure_inr: Mapped[Decimal]
    payload: Mapped[dict[str, Any]]
    occurred_at: Mapped[datetime]
    received_at: Mapped[datetime] = _now()
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"), index=True)


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (
        UniqueConstraint("source", "transaction_id"),
        Index("ix_cases_state_follow_up_at", "state", "follow_up_at"),
        CheckConstraint(
            "state IN ('new','investigating','awaiting_approval','awaiting_info',"
            "'needs_human','auto_cleared','closed_legit','closed_fraud')",
            name="state",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    transaction_id: Mapped[str] = mapped_column(String(64))
    customer_id: Mapped[str] = mapped_column(String(64), index=True)
    exposure_inr: Mapped[Decimal]
    risk_score: Mapped[int]
    fraud_probability: Mapped[float | None] = mapped_column(Float)
    expected_loss_inr: Mapped[Decimal]  # probability x exposure; decides who goes first
    state: Mapped[str] = mapped_column(String(24), server_default="new")
    # An investigation can run again after a customer reply or a human retry.
    round: Mapped[int] = mapped_column(server_default="1")
    needs_human_reason: Mapped[str | None] = mapped_column(Text)
    follow_up_at: Mapped[datetime | None]
    reminders_sent: Mapped[int] = mapped_column(server_default="0")
    opened_at: Mapped[datetime] = _now()
    closed_at: Mapped[datetime | None]


class Evidence(Base):
    __tablename__ = "evidence"
    __table_args__ = (CheckConstraint("trust IN ('trusted_data','untrusted_text')", name="trust"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = _case_fk()
    round: Mapped[int]
    source_tool: Mapped[str] = mapped_column(String(48))
    source_ref: Mapped[str] = mapped_column(String(160))
    trust: Mapped[str] = mapped_column(String(16))
    summary: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]]
    content_hash: Mapped[str] = mapped_column(String(64))
    retrieved_at: Mapped[datetime] = _now()


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (
        CheckConstraint(
            "label IN ('verified_fact','assumption','insufficient_evidence')", name="label"
        ),
        CheckConstraint(
            "label <> 'verified_fact' OR cardinality(evidence_ids) > 0", name="fact_is_cited"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = _case_fk()
    round: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(String(24))
    evidence_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer))


class Action(Base):
    __tablename__ = "actions"
    __table_args__ = (
        CheckConstraint("tier IN ('internal','propose','bounded')", name="tier"),
        CheckConstraint("effect IN ('allow','needs_approval')", name="effect"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = _case_fk()
    round: Mapped[int]
    tool: Mapped[str] = mapped_column(String(48))
    tier: Mapped[str] = mapped_column(String(16))
    args: Mapped[dict[str, Any]]
    effect: Mapped[str] = mapped_column(String(16))
    # hash(case, round, tool, args): the same request twice is one action.
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = _now()


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (CheckConstraint("decision IN ('approved','rejected')", name="decision"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = _case_fk()
    action_id: Mapped[int] = mapped_column(ForeignKey("actions.id"), unique=True)
    requested_at: Mapped[datetime] = _now()
    # The Worker's database user cannot write any of the four columns below.
    decision: Mapped[str | None] = mapped_column(String(16))
    decided_by: Mapped[str | None] = mapped_column(String(64))
    decided_at: Mapped[datetime | None]
    note: Mapped[str | None] = mapped_column(Text)


class EntityLink(Base):
    __tablename__ = "entity_links"

    link_type: Mapped[str] = mapped_column(String(16), primary_key=True)
    link_value: Mapped[str] = mapped_column(String(160), primary_key=True)
    customer_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    first_seen_at: Mapped[datetime]


class WorkerSettingsRow(Base):
    __tablename__ = "worker_settings"
    __table_args__ = (CheckConstraint("autonomy_level BETWEEN 0 AND 3", name="autonomy_level"),)

    id: Mapped[int] = mapped_column(primary_key=True)  # the newest row is the one in force
    enabled: Mapped[bool] = mapped_column(Boolean)
    autonomy_level: Mapped[int]
    auto_clear_max_inr: Mapped[Decimal]
    changed_by: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text)
    changed_at: Mapped[datetime] = _now()


class Release(Base):
    __tablename__ = "releases"

    id: Mapped[int] = mapped_column(primary_key=True)  # the newest row is the one in force
    champion: Mapped[str] = mapped_column(String(48))
    # What the promoted code looked like. Empty only for the version the system started with.
    champion_fingerprint: Mapped[str | None] = mapped_column(String(16))
    challenger: Mapped[str | None] = mapped_column(String(48))
    comparison_id: Mapped[int | None] = mapped_column(ForeignKey("comparisons.id"))
    kind: Mapped[str] = mapped_column(String(16))  # start, challenger, promotion or rollback
    changed_by: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text)
    changed_at: Mapped[datetime] = _now()


class Comparison(Base):
    __tablename__ = "comparisons"

    id: Mapped[int] = mapped_column(primary_key=True)
    report: Mapped[dict[str, Any]]
    submitted_by: Mapped[str] = mapped_column(String(64))
    submitted_at: Mapped[datetime] = _now()


class Suggestion(Base):
    """One look at the closed cases, and what the Worker learned from it (learned.py)."""

    __tablename__ = "suggestions"
    __table_args__ = (
        CheckConstraint("result IN ('suggested','not_confirmed','nothing_new')", name="result"),
        CheckConstraint(
            "(result = 'suggested') = (lessons IS NOT NULL)", name="only_a_suggestion_has_lessons"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)  # its version is called learned-<id>
    base: Mapped[str] = mapped_column(String(48))
    base_fingerprint: Mapped[str] = mapped_column(String(16))
    closed_cases: Mapped[int]
    result: Mapped[str] = mapped_column(String(16))
    lessons: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    detail: Mapped[dict[str, Any]]
    looked_at: Mapped[datetime] = _now()


class Judgement(Base):
    __tablename__ = "judgements"
    __table_args__ = (
        UniqueConstraint("case_id", "round", "role"),
        CheckConstraint("role IN ('champion','challenger')", name="role"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = _case_fk()
    round: Mapped[int]
    role: Mapped[str] = mapped_column(String(16))
    version: Mapped[str] = mapped_column(String(48))
    fingerprint: Mapped[str] = mapped_column(String(16))
    recommendation: Mapped[str | None] = mapped_column(String(16))  # empty if it failed
    detail: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = _now()


class CaseVector(Base):
    __tablename__ = "case_vectors"

    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    vector: Mapped[Any] = mapped_column(Vector(11))  # what the numbers mean: precedents.to_vector
    created_at: Mapped[datetime] = _now()


class QualityCheck(Base):
    __tablename__ = "quality_checks"
    __table_args__ = (
        UniqueConstraint("case_id", "round"),
        CheckConstraint("result IN ('agreed','disagreed')", name="result"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = _case_fk()  # a trigger in the database picks it, see migration 0004
    round: Mapped[int]
    version: Mapped[str] = mapped_column(String(48))
    chosen_at: Mapped[datetime] = _now()
    result: Mapped[str | None] = mapped_column(String(16))  # empty while it is waiting
    checked_by: Mapped[str | None] = mapped_column(String(64))
    checked_at: Mapped[datetime | None]
    note: Mapped[str | None] = mapped_column(Text)


class RequestedReturn(Base):
    __tablename__ = "requested_returns"
    __table_args__ = (CheckConstraint("problem IN ('not_held','low_score')", name="problem"),)

    return_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    requested_by: Mapped[str] = mapped_column(String(64))
    requested_at: Mapped[datetime] = _now()
    problem: Mapped[str | None] = mapped_column(String(16))  # why there will be no case


class Trace(Base):
    __tablename__ = "traces"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = _case_fk()
    round: Mapped[int]
    actor: Mapped[str] = mapped_column(String(16))  # worker, human or system
    actor_name: Mapped[str] = mapped_column(String(64))  # Worker version or reviewer name
    kind: Mapped[str] = mapped_column(String(32))
    detail: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = _now()
