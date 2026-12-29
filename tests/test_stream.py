"""Transfers that Fineract announces itself. The recorded message came from a real Fineract."""

import threading
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

import fastavro
import httpx2 as httpx
import pytest
import sqlalchemy as sa

from investigator.config import StreamSettings
from investigator.sources import TransferRecord
from investigator.stream import DATA_SCHEMA, ENVELOPE, UnreadableError, Withdrawal, listen, read
from investigator.transfer_score import score
from tests.conftest import SENDER, Api

MESSAGE = (Path(__file__).parent / "recorded" / "fineract_withdrawal_event.bin").read_bytes()
SETTINGS = StreamSettings(stream_retry_seconds=0)


def changed(**changes: Any) -> bytes:
    """The recorded message with some fields replaced."""
    envelope: Any = fastavro.schemaless_reader(BytesIO(MESSAGE[10:]), ENVELOPE, None)
    out = BytesIO()
    fastavro.schemaless_writer(out, ENVELOPE, envelope | changes)
    return MESSAGE[:10] + out.getvalue()


# ---------- reading a message ----------


def test_a_real_message_says_which_withdrawal_it_is_about() -> None:
    announced_at = datetime(2026, 12, 29, 8, 4, 15, 481601, tzinfo=UTC)
    assert read(MESSAGE, "default") == Withdrawal(2, 9, announced_at)


def test_other_banks_and_other_events_are_none_of_our_business() -> None:
    assert read(MESSAGE, "another-bank") is None
    assert read(changed(type="SavingsDepositBusinessEvent"), "default") is None


@pytest.mark.parametrize(
    "message",
    [
        b"",
        b"hello",
        MESSAGE[:40],
        changed(data=b""),
        changed(dataschema=DATA_SCHEMA.replace("V1", "V2")),
    ],
    ids=["empty", "not avro", "cut off", "no data", "a newer schema"],
)
def test_a_message_that_cannot_be_read_is_never_skipped_in_silence(message: bytes) -> None:
    with pytest.raises(UnreadableError):
        read(message, "default")


# ---------- from the message to a case ----------


class Message:
    def __init__(self, value: bytes, error: str | None = None) -> None:
        self._value, self._error = value, error

    def value(self) -> bytes:
        return self._value

    def error(self) -> str | None:
        return self._error


class Kafka:
    """Hands out messages, and asks the listener to stop after the last one."""

    def __init__(self, *messages: Message) -> None:
        self.waiting = list(messages)
        self.read: list[Message] = []
        self.stop = threading.Event()

    def poll(self, _: float) -> Message | None:
        if self.waiting:
            return self.waiting.pop(0)
        self.stop.set()
        return None

    def commit(self, message: Message, asynchronous: bool) -> None:
        assert not asynchronous
        self.read.append(message)


class FineractSays:
    """Plays the gateway."""

    def __init__(self, event: dict[str, Any] | None) -> None:
        self.event = event
        self.failures = 0
        self.asked: list[dict[str, str]] = []
        self.http = httpx.Client(transport=httpx.MockTransport(self._answer), base_url="http://g")

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(dict(request.url.params))
        if len(self.asked) <= self.failures:
            return httpx.Response(502)
        return httpx.Response(200, json={"event": self.event})


@pytest.fixture
def fineract() -> Iterator[FineractSays]:
    fake = FineractSays(
        {
            "source": "agent_transfers",
            "event_id": "fineract-withdrawal-9",
            "transaction_id": "TRF-S1",
            "customer_id": "agent-ravi",
            "exposure_inr": "9500.00",
            "risk_score": 50,
            "occurred_at": "2026-12-29T08:04:15Z",
        }
    )
    yield fake
    fake.http.close()


def run(kafka: Any, fineract: FineractSays, api: Api) -> None:
    api.http.headers.update(SENDER)
    listen(kafka, fineract.http, api.http, SETTINGS, kafka.stop)


def cases(database: sa.Engine) -> int:
    with database.connect() as connection:
        return int(connection.scalar(sa.text("SELECT count(*) FROM cases")) or 0)


def test_an_announced_transfer_becomes_one_case_even_if_it_arrives_twice(
    api: Api, clean: sa.Engine, fineract: FineractSays
) -> None:
    kafka = Kafka(Message(MESSAGE), Message(MESSAGE))
    run(kafka, fineract, api)
    assert fineract.asked[0] == {
        "account_id": "2",
        "withdrawal_id": "9",
        "at": "2026-12-29T08:04:15.481601+00:00",
    }
    assert cases(clean) == 1
    assert len(kafka.read) == 2


def test_while_another_system_is_down_the_transfer_waits(
    api: Api, clean: sa.Engine, fineract: FineractSays
) -> None:
    fineract.failures = 3
    kafka = Kafka(Message(MESSAGE))
    run(kafka, fineract, api)
    assert len(fineract.asked) == 4
    assert cases(clean) == 1
    assert len(kafka.read) == 1


def test_stopped_while_waiting_it_does_not_mark_the_transfer_as_read(
    api: Api, clean: sa.Engine, fineract: FineractSays
) -> None:
    fineract.failures = 99
    kafka = Kafka(Message(MESSAGE))
    answer = fineract._answer

    def stop_then_fail(request: httpx.Request) -> httpx.Response:
        kafka.stop.set()
        return answer(request)

    fineract.http = httpx.Client(
        transport=httpx.MockTransport(stop_then_fail), base_url="http://gateway"
    )
    run(kafka, fineract, api)
    assert cases(clean) == 0
    assert kafka.read == []


def test_what_is_not_a_transfer_is_marked_as_read(
    api: Api, clean: sa.Engine, fineract: FineractSays
) -> None:
    fineract.event = None  # reversed before we asked
    kafka = Kafka(
        Message(b"", error="the broker is restarting"),
        Message(changed(type="SavingsDepositBusinessEvent")),
        Message(MESSAGE),
    )
    run(kafka, fineract, api)
    assert cases(clean) == 0
    assert len(kafka.read) == 2, "an error from Kafka is not a message"
    assert len(fineract.asked) == 1, "a deposit is not looked up"


# ---------- the score ----------

ORDINARY = TransferRecord(
    transaction_id="TRF-1",
    customer_id="meena",
    amount_inr=Decimal(2000),
    made_on=date(2026, 12, 29),
    reversed=False,
    account_active=True,
    customer_since=date(2026, 1, 1),
    earlier_transfers=4,
    earlier_transfers_inr=Decimal(8000),
    other_transfers_that_day=0,
    earlier_transfers_to_same_payee=4,
)


def test_an_ordinary_transfer_is_not_worth_a_case() -> None:
    assert score(ORDINARY) == (10, [])


@pytest.mark.parametrize(
    ("change", "points", "reason"),
    [
        ({"customer_since": date(2026, 12, 26)}, 35, "the customer joined 3 days before"),
        ({"other_transfers_that_day": 2}, 35, "2 other transfers on the same day"),
        ({"amount_inr": Decimal(6000)}, 40, "at least 3 times the customer's usual amount"),
        ({"earlier_transfers_to_same_payee": 0}, 25, "the first transfer to this payee"),
    ],
)
def test_one_unusual_thing_alone_opens_no_case(
    change: dict[str, Any], points: int, reason: str
) -> None:
    assert score(ORDINARY.model_copy(update=change)) == (points, [reason])


def test_everything_at_once_stays_within_the_scale() -> None:
    worst = ORDINARY.model_copy(
        update={
            "customer_since": date(2026, 12, 29),
            "other_transfers_that_day": 5,
            "amount_inr": Decimal(90000),
            "earlier_transfers_to_same_payee": 0,
        }
    )
    assert score(worst)[0] == 100
