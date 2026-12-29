"""The gateway against recorded answers from the real ReturnGuard and the real Fineract.

tests/recorded holds what the live systems sent, with names replaced and unused fields of Fineract's
transactions removed. scripts/demo_sources.py checks the same things against running systems.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from investigator import gateway
from investigator.config import GatewaySettings
from investigator.gateway import Fineract, ReturnGuard

RECORDED = Path(__file__).parent / "recorded"
SETTINGS = GatewaySettings(
    returnguard_url="http://returnguard",
    returnguard_username="analyst",
    returnguard_password="secret",  # noqa: S106
    fineract_url="http://fineract",
    fineract_username="reader",
    fineract_password="secret",  # noqa: S106
)
KEY = {"X-Gateway-Key": SETTINGS.gateway_key}


def recorded(system: str) -> dict[str, Any]:
    answers: dict[str, Any] = json.loads((RECORDED / f"{system}.json").read_text(encoding="utf-8"))
    return answers


class Upstream(httpx.MockTransport):
    """Plays both systems, and remembers what it was asked."""

    def __init__(self, answers: dict[str, Any]) -> None:
        super().__init__(self._answer)
        self.answers = answers
        self.asked: list[tuple[str, str]] = []
        self.token = "token-1"  # noqa: S105

    def _answer(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.split("/api/v1", 1)[1]
        self.asked.append((request.method, path))
        if path == "/auth/login":
            return httpx.Response(200, json={"access_token": self.token})
        if request.headers["Authorization"] not in (f"Bearer {self.token}", _basic()):
            return httpx.Response(401)
        if path not in self.answers:
            return httpx.Response(404)
        return httpx.Response(200, json=self.answers[path])


def _basic() -> str:
    request = httpx.Request("GET", "http://x")
    return next(httpx.BasicAuth("reader", "secret").auth_flow(request)).headers["Authorization"]


@pytest.fixture
def guard() -> Upstream:
    return Upstream(recorded("returnguard"))


@pytest.fixture
def bank() -> Upstream:
    return Upstream(recorded("fineract"))


def test_a_return_shows_only_what_was_known_when_it_was_requested(guard: Upstream) -> None:
    record = ReturnGuard(SETTINGS, guard).return_record("8137")
    assert record is not None
    # The customer's profile says 8 returns in total. Four of them came before this one.
    assert guard.answers["/customers/1107"]["returns_count"] == 8
    assert record.earlier_returns == 4
    assert record.amount_inr == Decimal("207.46") * 16
    assert record.customer_id == "rg-1107"


def test_a_return_that_was_never_scored_has_no_history(guard: Upstream) -> None:
    guard.answers["/returns/8137"]["features"] = None
    record = ReturnGuard(SETTINGS, guard).return_record("8137")
    assert record is not None
    assert record.earlier_returns is None


def test_names_and_emails_stay_behind(guard: Upstream, bank: Upstream) -> None:
    api = ReturnGuard(SETTINGS, guard)
    seen: list[BaseModel | None] = [api.return_record("8137"), *api.held_returns(1)]
    seen.append(Fineract(SETTINGS, bank).transfer_record("agent-ravi", "TRF-2003"))
    text = " ".join(item.model_dump_json() for item in seen if item is not None)
    assert "Made-up" not in text
    assert "@" not in text


def test_held_returns_become_events(guard: Upstream) -> None:
    first = ReturnGuard(SETTINGS, guard).held_returns(1)[0]
    assert first.event_id == "review-case-121"
    assert first.transaction_id == "8137"
    assert first.customer_id == "rg-1107"
    assert first.customer_note == "bad"
    assert first.original_amount == "BRL 207.46", "so that a person finds it in ReturnGuard"
    assert first.occurred_at.tzinfo is not None


def test_one_held_return_is_found_on_whatever_page_it_is(guard: Upstream) -> None:
    queue = guard.answers["/review-queue"]
    pages = {1: [{**queue["items"][0], "id": 1, "return_id": 1}], 2: queue["items"]}

    def paged(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/review-queue"):
            items = pages.get(int(request.url.params["page"]), [])
            return httpx.Response(200, json={"items": items})
        return guard._answer(request)

    source = ReturnGuard(SETTINGS, httpx.MockTransport(paged))
    found = source.held_return("8137")
    assert found is not None
    assert found.event_id == "review-case-121"
    assert source.held_return("5") is None


def test_an_expired_login_is_renewed_once(guard: Upstream) -> None:
    api = ReturnGuard(SETTINGS, guard)
    assert api.return_record("8137") is not None
    guard.token = "token-2"  # noqa: S105
    assert api.return_record("8137") is not None
    assert guard.asked.count(("POST", "/auth/login")) == 2


def test_a_transfer_is_seen_in_the_context_of_earlier_ones(bank: Upstream) -> None:
    api = Fineract(SETTINGS, bank)
    third = api.transfer_record("agent-ravi", "TRF-2003")
    first = api.transfer_record("agent-ravi", "TRF-2001")
    assert third is not None
    assert first is not None
    assert (third.earlier_transfers, third.other_transfers_that_day) == (2, 2)
    assert (first.earlier_transfers, first.other_transfers_that_day) == (0, 2)
    assert third.earlier_transfers_inr == Decimal("19000.00")
    assert third.earlier_transfers_to_same_payee == 0


@pytest.mark.parametrize(
    ("customer", "transaction"),
    [
        ("nobody", "TRF-2003"),
        ("agent-ravi", "TRF-9999"),
        ("../users", "TRF-2003"),
        ("agent-ravi/accounts", "TRF-2003"),
        ("", ""),
    ],
)
def test_no_such_transfer(bank: Upstream, customer: str, transaction: str) -> None:
    assert Fineract(SETTINGS, bank).transfer_record(customer, transaction) is None
    assert ("GET", "/users") not in bank.asked


@pytest.mark.parametrize("return_id", ["99", "../review-queue", "8137/compare", "", "٣"])
def test_no_such_return(guard: Upstream, return_id: str) -> None:
    assert ReturnGuard(SETTINGS, guard).return_record(return_id) is None
    assert ("GET", "/review-queue") not in guard.asked


def test_nothing_is_ever_written_to_either_system(guard: Upstream, bank: Upstream) -> None:
    api = ReturnGuard(SETTINGS, guard)
    api.return_record("8137")
    api.held_returns(1)
    Fineract(SETTINGS, bank).transfer_record("agent-ravi", "TRF-2003")
    writes = [call for call in guard.asked + bank.asked if call[0] != "GET"]
    assert writes == [("POST", "/auth/login")]


def test_an_announced_withdrawal_becomes_an_event(bank: Upstream) -> None:
    bank.answers["/clients/3"] = bank.answers["/clients/external-id/agent-ravi"]
    at = datetime(2026, 12, 24, 9, 30, tzinfo=UTC)
    event = Fineract(SETTINGS, bank).reported(3, 10, at)
    assert event is not None
    assert (event.event_id, event.transaction_id) == ("fineract-withdrawal-10", "TRF-2003")
    assert (event.customer_id, event.exposure_inr) == ("agent-ravi", Decimal("9500.00"))
    assert (event.payout_account, event.occurred_at) == ("new-payee-3", at)
    assert event.risk_score == 75
    assert event.reasons == [
        "the customer joined 2 days before",
        "2 other transfers on the same day",
        "the first transfer to this payee",
    ]


def test_an_announced_withdrawal_that_is_gone_or_reversed_is_no_event(bank: Upstream) -> None:
    source = Fineract(SETTINGS, bank)
    at = datetime(2026, 12, 24, tzinfo=UTC)
    assert source.reported(3, 999, at) is None
    assert source.reported(999, 10, at) is None
    for transaction in bank.answers["/savingsaccounts/3"]["transactions"]:
        transaction["reversed"] = True
    assert source.reported(3, 10, at) is None


def test_a_withdrawal_without_a_receipt_can_still_be_found(bank: Upstream) -> None:
    bank.answers["/clients/3"] = bank.answers["/clients/external-id/agent-ravi"]
    for transaction in bank.answers["/savingsaccounts/3"]["transactions"]:
        transaction["paymentDetailData"] = None
    source = Fineract(SETTINGS, bank)
    event = source.reported(3, 10, datetime(2026, 12, 24, tzinfo=UTC))
    assert event is not None
    assert event.transaction_id == "withdrawal-10"
    assert source.transfer_record("agent-ravi", event.transaction_id) is not None


# ---------- over HTTP ----------


@pytest.fixture
def http(guard: Upstream, bank: Upstream) -> Any:
    gateway.app.dependency_overrides[gateway.returnguard] = lambda: ReturnGuard(SETTINGS, guard)
    gateway.app.dependency_overrides[gateway.fineract] = lambda: Fineract(SETTINGS, bank)
    yield TestClient(gateway.app, raise_server_exceptions=False)
    gateway.app.dependency_overrides.clear()


RETURN = "/returnguard/return?transaction_id=8137"
HELD = "/returnguard/held/8137"
REPORTED = "/fineract/reported?account_id=3&withdrawal_id=10&at=2026-12-24T09:30:00Z"
TRANSFER = "/fineract/transfer?customer_id=agent-ravi&transaction_id=TRF-2003"


@pytest.mark.parametrize("path", [RETURN, TRANSFER, "/returnguard/held", HELD])
def test_a_key_is_required(http: TestClient, path: str) -> None:
    assert http.get(path).status_code == 401
    assert http.get(path, headers=KEY).status_code == 200


def test_the_gateway_has_no_way_to_write(http: TestClient) -> None:
    methods = {m for route in gateway.app.routes for m in getattr(route, "methods", ())}
    assert methods <= {"GET", "HEAD"}


def _down(_: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused")


@pytest.mark.parametrize(
    "answer",
    [
        _down,
        lambda _: httpx.Response(500),
        lambda _: httpx.Response(403),
        lambda _: httpx.Response(200, json={"unexpected": True}),
        lambda _: httpx.Response(200, text="<html>maintenance</html>"),
    ],
)
def test_a_broken_source_is_never_reported_as_no_record(
    http: TestClient, answer: Callable[[httpx.Request], httpx.Response]
) -> None:
    broken = httpx.MockTransport(answer)
    gateway.app.dependency_overrides[gateway.fineract] = lambda: Fineract(SETTINGS, broken)
    gateway.app.dependency_overrides[gateway.returnguard] = lambda: ReturnGuard(SETTINGS, broken)
    for path in (RETURN, TRANSFER, HELD, REPORTED):
        assert http.get(path, headers=KEY).status_code == 502


def test_a_source_that_is_not_set_up(http: TestClient) -> None:
    gateway.app.dependency_overrides[gateway.fineract] = lambda: Fineract(
        GatewaySettings(fineract_url="")
    )
    assert http.get(TRANSFER, headers=KEY).status_code == 503
