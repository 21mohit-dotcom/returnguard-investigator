"""What the Worker may learn from ReturnGuard and Fineract.

These models are the whole contract: a field that is not listed here never reaches the Worker. The
gateway fills them in, and the Worker checks them again when they arrive. Names, emails and free
text are left out on purpose.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

import httpx2 as httpx
from pydantic import BaseModel, ConfigDict


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transaction_id: str
    customer_id: str
    amount_inr: Decimal


class ReturnRecord(Record):
    status: str
    inspection_result: str | None
    review_decision: str | None
    # As they were when the return was requested. None if ReturnGuard has not scored it.
    earlier_returns: int | None
    earlier_refunds_inr: Decimal | None
    earlier_vague_reasons: int | None
    confirmed_fraud_cases: int


class TransferRecord(Record):
    made_on: date
    reversed: bool
    account_active: bool
    customer_since: date | None
    earlier_transfers: int
    earlier_transfers_inr: Decimal
    other_transfers_that_day: int
    # None if the transfer does not say who was paid.
    earlier_transfers_to_same_payee: int | None


@dataclass(frozen=True)
class Lookup:
    """One question to the gateway."""

    path: str
    params: Mapping[str, str]


def fetch(base_url: str, key: str, lookup: Lookup, timeout: float) -> dict[str, Any] | None:
    """The record, or None if the source has no such record. Raises if there was no answer."""
    reply = httpx.get(
        base_url.rstrip("/") + lookup.path,
        params=dict(lookup.params),
        headers={"X-Gateway-Key": key},
        timeout=timeout,
    )
    record: dict[str, Any] | None = reply.raise_for_status().json()["record"]
    return record
