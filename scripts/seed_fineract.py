"""Fill a local Fineract with made-up customers:  uv run python scripts/seed_fineract.py

Also creates the user that the gateway logs in with. It may read clients and savings accounts, and
nothing else. Running this twice is safe.
"""

import os
import sys
import time
from datetime import date, timedelta
from typing import Any

import httpx2 as httpx

URL = os.environ.get("FINERACT_URL", "http://127.0.0.1:8012")
ADMIN = ("mifos", "password")  # the login every new Fineract starts with
READER = ("investigator-reader", "Reader-local-2026!")
FORMAT = {"locale": "en", "dateFormat": "yyyy-MM-dd"}
TODAY = date.today()

# customer -> (days since joining, [(receipt, days ago, amount in rupees, paid to)])
CUSTOMERS: dict[str, tuple[int, list[tuple[str, int, int, str]]]] = {
    "agent-meena": (
        300,
        [
            ("TRF-1001", 60, 2000, "landlord"),
            ("TRF-1002", 30, 2000, "landlord"),
            ("TRF-1003", 1, 2000, "landlord"),
        ],
    ),
    "agent-ravi": (
        3,
        [
            ("TRF-2001", 1, 9500, "new-payee-1"),
            ("TRF-2002", 1, 9500, "new-payee-2"),
            ("TRF-2003", 1, 9500, "new-payee-3"),
        ],
    ),
}


def connect(login: tuple[str, str]) -> httpx.Client:
    return httpx.Client(
        base_url=f"{URL}/fineract-provider/api/v1",
        auth=login,
        headers={"Fineract-Platform-TenantId": "default"},
        timeout=60,
    )


def wait_until_up(http: httpx.Client) -> None:
    for _ in range(100):
        try:
            if http.get("/offices").status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(3)
    sys.exit("Fineract did not start.")


def send(http: httpx.Client, method: str, path: str, **body: Any) -> dict[str, Any]:
    reply = http.request(method, path, json=body)
    if reply.is_error:
        sys.exit(f"{method} {path} failed: {reply.text}")
    result: dict[str, Any] = reply.json()
    return result


def find(http: httpx.Client, path: str, field: str, value: str) -> int | None:
    rows = http.get(path).raise_for_status().json()
    return next((row["id"] for row in rows if row[field] == value), None)


def seed_reader(http: httpx.Client) -> None:
    if find(http, "/users", "username", READER[0]) is not None:
        return
    name = "Investigator, read only"
    role = find(http, "/roles", "name", name)
    if role is None:
        role = send(http, "POST", "/roles", name=name, description=name)["resourceId"]
    allowed = {"READ_CLIENT": True, "READ_SAVINGSACCOUNT": True}
    send(http, "PUT", f"/roles/{role}/permissions", permissions=allowed)
    send(
        http,
        "POST",
        "/users",
        username=READER[0],
        password=READER[1],
        repeatPassword=READER[1],
        firstname="Investigator",
        lastname="Reader",
        email="reader@example.com",
        sendPasswordToEmail=False,
        officeId=1,
        roles=[role],
    )


def seed_product(http: httpx.Client) -> int:
    product = find(http, "/savingsproducts", "shortName", "WALT")
    if product is not None:
        return product
    send(http, "PUT", "/currencies", currencies=["INR"])
    result: int = send(
        http,
        "POST",
        "/savingsproducts",
        name="Agent wallet",
        shortName="WALT",
        currencyCode="INR",
        digitsAfterDecimal=2,
        inMultiplesOf=0,
        locale="en",
        nominalAnnualInterestRate=0,
        interestCompoundingPeriodType=1,
        interestPostingPeriodType=4,
        interestCalculationType=1,
        interestCalculationDaysInYearType=365,
        accountingRule=1,
    )["resourceId"]
    return result


def seed_customer(http: httpx.Client, product: int, customer_id: str) -> None:
    if http.get(f"/clients/external-id/{customer_id}").status_code == 200:
        return
    age, transfers = CUSTOMERS[customer_id]
    joined = str(TODAY - timedelta(days=age))
    client = send(
        http,
        "POST",
        "/clients",
        officeId=1,
        legalFormId=1,
        firstname="Made-up",
        lastname=customer_id,
        externalId=customer_id,
        active=True,
        activationDate=joined,
        **FORMAT,
    )["clientId"]
    account = send(
        http,
        "POST",
        "/savingsaccounts",
        clientId=client,
        productId=product,
        submittedOnDate=joined,
        **FORMAT,
    )["savingsId"]
    path = f"/savingsaccounts/{account}"
    send(http, "POST", f"{path}?command=approve", approvedOnDate=joined, **FORMAT)
    send(http, "POST", f"{path}?command=activate", activatedOnDate=joined, **FORMAT)
    payment = {"paymentTypeId": 1, **FORMAT}
    send(
        http,
        "POST",
        f"{path}/transactions?command=deposit",
        transactionDate=joined,
        transactionAmount=50000,
        **payment,
    )
    for receipt, days_ago, amount, payee in transfers:
        send(
            http,
            "POST",
            f"{path}/transactions?command=withdrawal",
            transactionDate=str(TODAY - timedelta(days=days_ago)),
            transactionAmount=amount,
            receiptNumber=receipt,
            accountNumber=payee,
            **payment,
        )


def check_reader_cannot_write() -> None:
    with connect(READER) as http:
        if http.get("/clients/external-id/agent-meena").status_code != 200:
            sys.exit("The reader cannot read.")
        reply = http.post("/clients", json={"officeId": 1})
        if reply.status_code != 403:
            sys.exit(f"The reader is not read-only: {reply.status_code} {reply.text}")


def main() -> None:
    with connect(ADMIN) as http:
        wait_until_up(http)
        seed_reader(http)
        product = seed_product(http)
        for customer_id in CUSTOMERS:
            seed_customer(http, product, customer_id)
        # Announce withdrawals from now on. Fineract announces nothing by default.
        announce = {"SavingsWithdrawalBusinessEvent": True}
        send(http, "PUT", "/externalevents/configuration", externalEventConfigurations=announce)
    check_reader_cannot_write()
    print(f"Fineract has {len(CUSTOMERS)} made-up customers and a read-only user.")


if __name__ == "__main__":
    main()
