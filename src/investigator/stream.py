"""Hears of every transfer from Fineract itself, through its event stream in Kafka:

    python -m investigator.stream

Fineract saves an event together with the transaction, so no transfer can go missing there. This
reads the events in order and marks one as read only after the API has it. A crash in between means
that an event arrives twice, and the API recognises the second one.

A message only says THAT there was a withdrawal. Everything else is asked from Fineract, through the
read-only gateway. So whoever can write to the stream cannot make up a transfer.

What it cannot read stops it: a transfer must never be skipped in silence.
"""

import json
import logging
import signal
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import fastavro
import httpx2 as httpx
from confluent_kafka import Consumer, KafkaException

from investigator.config import StreamSettings

log = logging.getLogger("investigator.stream")
WITHDRAWAL = "SavingsWithdrawalBusinessEvent"
DATA_SCHEMA = "org.apache.fineract.avro.savings.v1.SavingsAccountTransactionDataV1"

# Copied from Fineract: fineract-avro-schemas/src/main/avro/MessageV1.avsc
ENVELOPE = fastavro.parse_schema(
    json.loads(Path(__file__).with_name("fineract_message.avsc").read_text(encoding="utf-8"))
)


def _optional(name: str, kind: Any) -> dict[str, Any]:
    return {"name": name, "type": ["null", kind], "default": None}


_FLAGS = [
    *("deposit", "dividendPayout", "withdrawal", "interestPosting", "feeDeduction"),
    *("initiateTransfer", "approveTransfer", "withdrawTransfer", "rejectTransfer"),
    *("overdraftInterest", "writtenoff", "overdraftFee", "withholdTax", "escheat"),
    *("amountHold", "amountRelease"),
]
# The first three fields of DATA_SCHEMA. Avro writes fields one after the other, so the start can be
# read alone, and Fineract never changes a published schema: a change gets a new name, with V2.
WITHDRAWAL_START = fastavro.parse_schema(
    {
        "name": "SavingsAccountTransactionDataV1",
        "type": "record",
        "fields": [
            _optional("id", "long"),
            _optional(
                "transactionType",
                {
                    "name": "SavingsAccountTransactionEnumDataV1",
                    "type": "record",
                    "fields": [
                        _optional("id", "long"),
                        _optional("code", "string"),
                        _optional("value", "string"),
                        *(_optional(flag, "boolean") for flag in _FLAGS),
                    ],
                },
            ),
            _optional("accountId", "long"),
        ],
    }
)


class UnreadableError(Exception):
    pass


@dataclass(frozen=True)
class Withdrawal:
    account_id: int
    withdrawal_id: int
    announced_at: datetime


def _decode(message: bytes, schema: Any) -> Any:
    """Java's Avro puts a mark (C3 01) and the schema's fingerprint, 8 bytes, before the data."""
    if message[:2] != b"\xc3\x01":
        raise ValueError("This is not an Avro message.")
    return fastavro.schemaless_reader(BytesIO(message[10:]), schema, None)


def read(message: bytes, tenant: str) -> Withdrawal | None:
    """None if the message is about something else."""
    try:
        envelope = _decode(message, ENVELOPE)
        if envelope["type"] != WITHDRAWAL or envelope["tenantId"] != tenant:
            return None
        if envelope["dataschema"] != DATA_SCHEMA:
            raise ValueError(f"Fineract now uses {envelope['dataschema']}.")
        data = _decode(envelope["data"], WITHDRAWAL_START)
        return Withdrawal(
            account_id=int(data["accountId"]),
            withdrawal_id=int(data["id"]),
            announced_at=datetime.fromisoformat(envelope["createdAt"]).replace(tzinfo=UTC),
        )
    except (ValueError, TypeError, KeyError, IndexError, EOFError) as error:
        raise UnreadableError(str(error)) from error


def report(withdrawal: Withdrawal, gateway: httpx.Client, api: httpx.Client) -> str:
    """Look the withdrawal up and hand it to the API. Raises if either of them did not answer."""
    question: dict[str, str | int] = {
        "account_id": withdrawal.account_id,
        "withdrawal_id": withdrawal.withdrawal_id,
        "at": withdrawal.announced_at.isoformat(),
    }
    reply = gateway.get("/fineract/reported", params=question).raise_for_status().json()
    if reply["event"] is None:
        return "reversed or gone"
    status: str = api.post("/events", json=reply["event"]).raise_for_status().json()["status"]
    return status


def listen(
    consumer: Consumer,
    gateway: httpx.Client,
    api: httpx.Client,
    settings: StreamSettings,
    stop: threading.Event,
) -> None:
    while not stop.is_set():
        message = consumer.poll(1.0)
        if message is None:
            continue
        if (problem := message.error()) is not None:
            log.warning("Kafka: %s", problem)
            stop.wait(settings.stream_retry_seconds)
            continue
        withdrawal = read(message.value() or b"", settings.fineract_tenant)
        while withdrawal is not None:
            try:
                log.info("%s: %s", withdrawal, report(withdrawal, gateway, api))
                break
            except httpx.HTTPError as error:
                log.warning("Will try again: %s: %s", type(error).__name__, error)
            if stop.wait(settings.stream_retry_seconds):
                return  # not marked as read, so it comes again
        try:
            consumer.commit(message=message, asynchronous=False)
        except KafkaException as error:
            log.warning("Not marked as read, so it will come again: %s", error)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    settings = StreamSettings()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    consumer = Consumer(
        {
            "bootstrap.servers": settings.kafka_servers,
            "group.id": "investigator",
            "enable.auto.commit": False,
            "auto.offset.reset": "earliest",
        }
    )
    consumer.subscribe([settings.kafka_topic])
    with (
        httpx.Client(
            base_url=settings.gateway_url,
            headers={"X-Gateway-Key": settings.gateway_key},
            timeout=settings.gateway_timeout_seconds,
        ) as gateway,
        httpx.Client(
            base_url=settings.api_url, headers={"X-Event-Key": settings.event_api_key}, timeout=30
        ) as api,
    ):
        try:
            listen(consumer, gateway, api, settings, stop)
        finally:
            consumer.close()


if __name__ == "__main__":
    main()
