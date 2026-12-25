"""How a new version of the Worker earns its place:  uv run python scripts/demo_versions.py

    1. rules-v2 starts in shadow. rules-v1 still handles every case.
    2. Someone tries to promote it at once, and the gates refuse.
    3. Live cases arrive, and a human closes the split transfers as fraud.
    4. The gates pass, and a human promotes rules-v2. It now handles the next case.
    5. The human goes back to rules-v1 with one call.

The comparison it submits was made with `python -m evaluation.compare --split heldout`.
"""

import argparse
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2 as httpx
from demo import RUN, Client

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "evaluation" / "results" / "heldout-rules-v1-vs-rules-v2.json"
ORDINARY, SPLITTERS = 17, 4


def split_transfers(client: Client, customer: str) -> int:
    """Four transfers just under ₹5,000 within three hours. Only the last one is flagged."""
    now = datetime.now(UTC)
    for hours in (3, 2, 1):
        client.event(
            f"{customer}-{hours}h",
            customer_id=f"{customer}-{RUN}",
            risk_score=20,
            occurred_at=(now - timedelta(hours=hours)).isoformat(),
        )
    case_id: int = client.event(customer, risk_score=62)["case_id"]
    return case_id


def show_live(client: Client) -> None:
    live = client.get("/versions")["live"]
    print("  Live so far: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in live.items()))


def try_to_promote(client: Client, comparison: int) -> bool:
    for gate in client.get(f"/versions/comparisons/{comparison}/gates"):
        print(f"  {'pass' if gate['passed'] else 'FAIL'}  {gate['name']}: {gate['detail']}")
    body = {"comparison_id": comparison, "reason": "It sees split transfers and new rings."}
    reply = client.http.post("/versions/promote", json=body)
    print(f"  Promote: {reply.status_code} {json.dumps(reply.json(), ensure_ascii=False)}")
    return reply.status_code == 201


def wait_for_shadow(client: Client, before: int, new: int) -> None:
    for _ in range(300):
        if client.get("/versions")["live"]["judged_by_both"] >= before + new:
            return
        time.sleep(0.1)
    sys.exit("The challenger did not judge every case.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8010")
    client = Client(parser.parse_args().url)
    client.wait_until_up()
    if client.get("/versions")["champion"] != "rules-v1":
        client.post("/versions/rollback", reason="Start the demo again.")

    print("\n=== 1. rules-v2 starts in shadow ===")
    client.post("/versions/challenger", version="rules-v2", reason="Try it next to rules-v1.")
    report: dict[str, Any] = json.loads(REPORT.read_text(encoding="utf-8"))
    comparison = client.post("/versions/comparisons", **report)["comparison_id"]
    before = client.get("/versions")["live"]["judged_by_both"]

    if before == 0:
        print("\n=== 2. Promote it at once? ===")
        if try_to_promote(client, comparison):
            sys.exit("It was promoted without any live cases.")

    print("\n=== 3. Live cases, handled by rules-v1 ===")
    for n in range(ORDINARY):
        client.event(f"ordinary-{n}", risk_score=50)
    for case_id in [split_transfers(client, f"splitter-{n}") for n in range(SPLITTERS)]:
        file = client.wait_for(case_id, "awaiting_approval")
        client.decide(file, "rejected", "Four transfers just under the limit.")
        client.post(f"/cases/{case_id}/close", outcome="fraud", note="Split transfers.")
    wait_for_shadow(client, before, ORDINARY + SPLITTERS)
    show_live(client)

    print("\n=== 4. Promote it now? ===")
    if not try_to_promote(client, comparison):
        sys.exit("The gates did not pass.")
    case_id = split_transfers(client, "next")
    file = client.wait_for(case_id, "awaiting_approval")
    client.print_trace(case_id)
    if file["actions"][0]["args"].get("outcome") != "fraud":
        sys.exit("rules-v2 did not handle this case.")

    print("\n=== 5. Back to rules-v1 ===")
    print(" ", client.post("/versions/rollback", reason="End of the demo."))
    for row in reversed(client.get("/versions/history")):
        print(
            f"  {row['changed_at'][11:19]}  {row['kind']:<10}  champion {row['champion']}, "
            f"challenger {row['challenger']}, by {row['changed_by']}: {row['reason']}"
        )


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPStatusError as error:
        sys.exit(f"{error}\n{error.response.text}")
