"""The read-only gateway to ReturnGuard and Fineract:   uvicorn investigator.gateway:app

It holds the logins to both systems, so the Worker does not have to. That matters most for
ReturnGuard, whose only suitable login may also approve and reject refunds. The gateway can read:
apart from logging in, the code below sends nothing but GET requests.
"""

import hmac
import logging
import re
from datetime import UTC, date, datetime
from decimal import Decimal
from functools import lru_cache
from itertools import count
from typing import Annotated, Any

import httpx2 as httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel

from investigator.config import GatewaySettings
from investigator.intake import EventIn
from investigator.sources import ReturnRecord, TransferRecord
from investigator.transfer_score import score

log = logging.getLogger("investigator.gateway")
WITHDRAWAL_PREFIX = "withdrawal-"  # for a transfer without a receipt number
CUSTOMER_PREFIX = "rg-"  # ReturnGuard numbers its customers 1, 2, 3; keep them apart from others
_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_PAGE_SIZE = 50


class NotConfiguredError(Exception):
    pass


def _found(reply: httpx.Response) -> Any | None:
    if reply.status_code == 404:
        return None
    return reply.raise_for_status().json()


class ReturnGuard:
    def __init__(self, settings: GatewaySettings, transport: httpx.BaseTransport | None = None):
        if not settings.returnguard_url:
            raise NotConfiguredError("ReturnGuard")
        self._settings = settings
        self._http = httpx.Client(
            base_url=settings.returnguard_url.rstrip("/") + "/api/v1",
            timeout=settings.source_timeout_seconds,
            transport=transport,
        )
        self._token = ""

    def _get(self, path: str, **params: str | int) -> Any | None:
        if not self._token:
            self._log_in()
        reply = self._try(path, params)
        if reply.status_code == 401:  # the login has expired
            self._log_in()
            reply = self._try(path, params)
        return _found(reply)

    def _try(self, path: str, params: dict[str, str | int]) -> httpx.Response:
        return self._http.get(
            path, params=params, headers={"Authorization": f"Bearer {self._token}"}
        )

    def _log_in(self) -> None:
        form = {
            "username": self._settings.returnguard_username,
            "password": self._settings.returnguard_password,
        }
        reply = self._http.post("/auth/login", data=form).raise_for_status()
        self._token = reply.json()["access_token"]

    def _inr(self, amount: float | Decimal) -> Decimal:
        """ReturnGuard's public dataset is in Brazilian reais. The rate is fixed, for the demo."""
        return (Decimal(str(amount)) * self._settings.inr_per_brl).quantize(Decimal("0.01"))

    def return_record(self, return_id: str) -> ReturnRecord | None:
        if not return_id.isdecimal() or len(return_id) > 9:
            return None
        found = self._get(f"/returns/{return_id}")
        if found is None:
            return None
        customer = self._get(f"/customers/{found['customer_id']}") or {}
        # `features` is what was known when the return was requested. The totals on the customer's
        # profile include later returns, so they would leak the future into the evidence.
        past = found["features"] or {}
        refunds = past.get("refund_sum_before")
        return ReturnRecord(
            transaction_id=return_id,
            customer_id=f"{CUSTOMER_PREFIX}{found['customer_id']}",
            amount_inr=self._inr(found["refund_amount"]),
            status=found["status"],
            inspection_result=found["inspection_result"],
            review_decision=found["review_decision"],
            earlier_returns=past.get("returns_before"),
            earlier_refunds_inr=None if refunds is None else self._inr(refunds),
            earlier_vague_reasons=past.get("vague_reasons_before"),
            confirmed_fraud_cases=customer.get("confirmed_fraud_cases", 0),
        )

    def held_returns(self, page: int) -> list[EventIn]:
        """Returns that ReturnGuard has put on hold for review, highest score first."""
        found = self._get("/review-queue", sort="-score", page=page, size=_PAGE_SIZE)
        return [
            EventIn(
                source="returnguard",
                event_id=f"review-case-{item['id']}",
                transaction_id=str(item["return_id"]),
                customer_id=f"{CUSTOMER_PREFIX}{item['customer_id']}",
                exposure_inr=self._inr(item["refund_amount"]),
                original_amount=f"BRL {Decimal(str(item['refund_amount'])):.2f}",
                risk_score=item["score"],
                reasons=item["reasons"][:10],
                customer_note=item["reason_text"][:2000],
                occurred_at=_utc(item["requested_at"]),
            )
            for item in (found or {"items": []})["items"]
            if item["refund_amount"] > 0
        ]

    def held_return(self, return_id: str) -> EventIn | None:
        """One of them. ReturnGuard cannot be asked for it, so this looks through its queue."""
        for page in count(1):
            held = self.held_returns(page)
            if not held:
                return None
            for event in held:
                if event.transaction_id == return_id:
                    return event
        raise AssertionError("unreachable")


def _utc(text: str) -> datetime:
    when = datetime.fromisoformat(text)
    return when if when.tzinfo else when.replace(tzinfo=UTC)


class Fineract:
    """A transfer is a withdrawal from the customer's wallet, a Fineract savings account.

    The customer id is the client's external id, and the transaction id is the receipt number.
    """

    def __init__(self, settings: GatewaySettings, transport: httpx.BaseTransport | None = None):
        if not settings.fineract_url:
            raise NotConfiguredError("Fineract")
        self._http = httpx.Client(
            base_url=settings.fineract_url.rstrip("/") + "/fineract-provider/api/v1",
            auth=(settings.fineract_username, settings.fineract_password),
            headers={"Fineract-Platform-TenantId": settings.fineract_tenant},
            timeout=settings.source_timeout_seconds,
            transport=transport,
        )

    def _get(self, path: str, **params: str) -> Any | None:
        return _found(self._http.get(path, params=params))

    def transfer_record(self, customer_id: str, transaction_id: str) -> TransferRecord | None:
        if not _SAFE_ID.fullmatch(customer_id):
            return None
        client = self._get(f"/clients/external-id/{customer_id}")
        if client is None:
            return None
        accounts = self._get(f"/clients/{client['id']}/accounts") or {}
        for summary in accounts.get("savingsAccounts", []):
            account = self._get(f"/savingsaccounts/{summary['id']}", associations="transactions")
            if account is None:
                continue
            transfers = _transfers(account)
            for transfer in transfers:
                if _transfer_id(transfer) == transaction_id:
                    return _transfer_record(
                        customer_id, transaction_id, client, account, transfer, transfers
                    )
        return None

    def reported(self, account_id: int, withdrawal_id: int, at: datetime) -> EventIn | None:
        """The event for a withdrawal that Fineract has announced. None: nothing to look into."""
        account = self._get(f"/savingsaccounts/{account_id}", associations="transactions")
        if account is None:
            return None
        client_id, transfers = account["clientId"], _transfers(account)
        transfer = next((t for t in transfers if t["id"] == withdrawal_id), None)
        if transfer is None or transfer["reversed"]:
            return None
        client = self._get(f"/clients/{client_id}")
        if client is None or not client.get("externalId"):
            raise ValueError(f"The owner of account {account_id} has no external id.")
        customer_id, transaction_id = client["externalId"], _transfer_id(transfer)
        record = _transfer_record(customer_id, transaction_id, client, account, transfer, transfers)
        risk_score, reasons = score(record)
        return EventIn(
            source="agent_transfers",
            event_id=f"fineract-{WITHDRAWAL_PREFIX}{withdrawal_id}",
            transaction_id=transaction_id,
            customer_id=customer_id,
            exposure_inr=record.amount_inr,
            risk_score=risk_score,
            reasons=reasons,
            payout_account=_payment(transfer).get("accountNumber") or None,
            occurred_at=at,
        )


def _transfers(account: dict[str, Any]) -> list[dict[str, Any]]:
    return [t for t in account.get("transactions", []) if t["withdrawal"]]


def _transfer_id(transfer: dict[str, Any]) -> str:
    receipt: str = _payment(transfer).get("receiptNumber") or ""
    return receipt or f"{WITHDRAWAL_PREFIX}{transfer['id']}"


def _transfer_record(
    customer_id: str,
    transaction_id: str,
    client: dict[str, Any],
    account: dict[str, Any],
    transfer: dict[str, Any],
    transfers: list[dict[str, Any]],
) -> TransferRecord:
    if account["currency"]["code"] != "INR":
        raise ValueError(f"Expected an INR account, got {account['currency']['code']}.")
    # Fineract stores the day but not the time, so ids decide what came first.
    valid = [t for t in transfers if not t["reversed"]]
    earlier = [t for t in valid if (t["date"], t["id"]) < (transfer["date"], transfer["id"])]
    same_day = [t for t in valid if t["date"] == transfer["date"] and t["id"] != transfer["id"]]
    payee = _payment(transfer).get("accountNumber")
    since = client.get("activationDate")
    return TransferRecord(
        transaction_id=transaction_id,
        customer_id=customer_id,
        amount_inr=_money(transfer["amount"]),
        made_on=date(*transfer["date"]),
        reversed=transfer["reversed"],
        account_active=account["status"]["active"],
        customer_since=date(*since) if since else None,
        earlier_transfers=len(earlier),
        earlier_transfers_inr=sum((_money(t["amount"]) for t in earlier), Decimal("0.00")),
        other_transfers_that_day=len(same_day),
        earlier_transfers_to_same_payee=(
            sum(_payment(t).get("accountNumber") == payee for t in earlier) if payee else None
        ),
    )


def _payment(transaction: dict[str, Any]) -> dict[str, Any]:
    return transaction.get("paymentDetailData") or {}


def _money(amount: float) -> Decimal:
    return Decimal(str(amount)).quantize(Decimal("0.01"))


# ---------- the API ----------

app = FastAPI(title="Read-only gateway")


@lru_cache
def gateway_settings() -> GatewaySettings:
    return GatewaySettings()


@lru_cache
def returnguard() -> ReturnGuard:
    return ReturnGuard(gateway_settings())


@lru_cache
def fineract() -> Fineract:
    return Fineract(gateway_settings())


def caller(x_gateway_key: Annotated[str, Header()] = "") -> None:
    if not hmac.compare_digest(gateway_settings().gateway_key.encode(), x_gateway_key.encode()):
        raise HTTPException(401, "A valid X-Gateway-Key header is required.")


@app.exception_handler(NotConfiguredError)
def _not_configured(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": f"{error} is not configured."}, 503)


@app.exception_handler(httpx.HTTPError)
@app.exception_handler(KeyError)
@app.exception_handler(ValueError)
def _no_usable_answer(_: Request, error: Exception) -> JSONResponse:
    """Down, refusing us, or answering in a shape we do not know. Never the same as 'no record'."""
    log.warning("No usable answer from the source: %s: %s", type(error).__name__, error)
    return JSONResponse({"detail": "No usable answer from the source."}, 502)


class ReturnReply(BaseModel):
    record: ReturnRecord | None


class HeldReply(BaseModel):
    held: EventIn | None


class ReportedReply(BaseModel):
    event: EventIn | None


class TransferReply(BaseModel):
    record: TransferRecord | None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/returnguard/return", dependencies=[Depends(caller)])
def get_return(
    transaction_id: str, source: Annotated[ReturnGuard, Depends(returnguard)]
) -> ReturnReply:
    return ReturnReply(record=source.return_record(transaction_id))


@app.get("/returnguard/held", dependencies=[Depends(caller)])
def get_held_returns(
    source: Annotated[ReturnGuard, Depends(returnguard)], page: Annotated[int, Query(ge=1)] = 1
) -> list[EventIn]:
    return source.held_returns(page)


@app.get("/returnguard/held/{return_id}", dependencies=[Depends(caller)])
def get_held_return(
    return_id: str, source: Annotated[ReturnGuard, Depends(returnguard)]
) -> HeldReply:
    return HeldReply(held=source.held_return(return_id))


@app.get("/fineract/transfer", dependencies=[Depends(caller)])
def get_transfer(
    customer_id: str, transaction_id: str, source: Annotated[Fineract, Depends(fineract)]
) -> TransferReply:
    return TransferReply(record=source.transfer_record(customer_id, transaction_id))


@app.get("/fineract/reported", dependencies=[Depends(caller)])
def get_reported_transfer(
    account_id: int,
    withdrawal_id: int,
    at: AwareDatetime,
    source: Annotated[Fineract, Depends(fineract)],
) -> ReportedReply:
    return ReportedReply(event=source.reported(account_id, withdrawal_id, at))
