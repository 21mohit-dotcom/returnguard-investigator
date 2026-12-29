"""Nobody reports this transfer. Fineract announces it itself:  uv run python scripts/demo_stream.py

    1. Agent Ravi, a customer for three days, sends ₹9,500 to somebody new, in Fineract.
    2. Fineract announces it in Kafka, once a minute. The listener looks it up and gives it a score.
    3. A case opens, and the Worker investigates it.

Needs docker-compose.fineract.yml and scripts/seed_fineract.py. To see that nothing gets lost while
the listener is down:

    docker compose stop stream
    uv run python scripts/demo_stream.py --receipt TRF-7001 --only-send
    docker compose start stream
    uv run python scripts/demo_stream.py --receipt TRF-7001 --only-wait
"""

import argparse
import sys
import time

from demo import Client
from seed_fineract import ADMIN, FORMAT, TODAY, connect, send

CUSTOMER = "agent-ravi"


def make_transfer(receipt: str) -> None:
    with connect(ADMIN) as http:
        accounts = http.get(f"/clients/external-id/{CUSTOMER}/accounts").raise_for_status().json()
        account = accounts["savingsAccounts"][0]["id"]
        path = f"/savingsaccounts/{account}/transactions"
        payment = {"transactionDate": str(TODAY), "transactionAmount": 9500, "paymentTypeId": 1}
        # First a deposit, so that the wallet never runs dry. Deposits are not announced.
        send(http, "POST", f"{path}?command=deposit", **payment, **FORMAT)
        send(
            http,
            "POST",
            f"{path}?command=withdrawal",
            **payment,
            receiptNumber=receipt,
            accountNumber=f"payee-of-{receipt}",
            **FORMAT,
        )
    print(f"{CUSTOMER} has sent ₹9,500 in Fineract, receipt {receipt}. Nobody told the Worker.")


def wait_for_case(client: Client, receipt: str) -> None:
    print("Waiting for Fineract to announce it. It does that once a minute.")
    for _ in range(90):
        for case in client.get("/cases?limit=200"):
            if case["transaction_id"] == receipt and case["state"] in (
                "awaiting_approval",
                "needs_human",
            ):
                client.print_trace(case["id"])
                return
        time.sleep(2)
    sys.exit("The transfer did not become a case.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    parser.add_argument("--url", default="http://127.0.0.1:8010")
    parser.add_argument("--receipt", default=f"TRF-{int(time.time())}")
    parser.add_argument("--only-send", action="store_true")
    parser.add_argument("--only-wait", action="store_true")
    options = parser.parse_args()
    if not options.only_wait:
        make_transfer(options.receipt)
    if not options.only_send:
        wait_for_case(Client(options.url), options.receipt)


if __name__ == "__main__":
    main()
