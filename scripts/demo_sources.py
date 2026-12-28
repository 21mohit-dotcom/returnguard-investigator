"""Evidence from the real Fineract and ReturnGuard:  uv run python scripts/demo_sources.py

    1. A transfer that Fineract confirms.
    2. A transfer whose amount was reported wrongly: a human has to check.
    3. A transfer that Fineract has never heard of: a human has to check.
    4. A return that ReturnGuard put on hold, brought in by the feed.

Needs docker-compose.fineract.yml and scripts/seed_fineract.py. Without ReturnGuard, use
`--fineract-only`.
"""

import argparse
import sys
import time
from typing import Any

from demo import Client


def transfer(
    client: Client, title: str, state: str, customer: str, receipt: str, amount: str
) -> dict[str, Any]:
    print(f"\n=== {title} ===")
    event = client.event(
        f"report-{receipt}",
        transaction_id=receipt,
        customer_id=customer,
        exposure_inr=amount,
        risk_score=50,
    )
    file = client.wait_for(event["case_id"], state)
    client.print_trace(event["case_id"])
    if not [e for e in file["evidence"] if e["source_tool"] == "get_core_banking_record"]:
        sys.exit("There is no evidence from Fineract in this case.")
    return file


def held_return(client: Client) -> None:
    print("\n=== 4. A return that ReturnGuard put on hold ===")
    print("Waiting for the feed. A sleeping ReturnGuard needs about a minute to wake up.")
    for _ in range(90):
        for case in client.get("/cases?limit=200"):
            if case["source"] != "returnguard":
                continue
            file = client.get(f"/cases/{case['id']}")
            if [e for e in file["evidence"] if e["source_tool"] == "get_returnguard_record"]:
                client.print_trace(case["id"])
                return
        time.sleep(2)
    sys.exit("No return arrived from ReturnGuard.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8010")
    parser.add_argument("--fineract-only", action="store_true")
    options = parser.parse_args()
    client = Client(options.url)
    client.wait_until_up()
    transfer(client, "1. Fineract confirms", "awaiting_approval", "agent-meena", "TRF-1003", "2000")
    transfer(client, "2. Different amounts", "needs_human", "agent-ravi", "TRF-2003", "950")
    transfer(client, "3. No such transfer", "needs_human", "agent-ravi", "TRF-9999", "9500")
    if not options.fineract_only:
        held_return(client)


if __name__ == "__main__":
    main()
