"""The Worker learns from people's decisions:  uv run python scripts/demo_learning.py

    1. The Worker asks families that share an address, and rings that share an account, the same
       question. People close the families as genuine and the rings as fraud, 105 cases in all.
    2. Within a minute the Worker finds what tells them apart, and suggests a version.
    3. It cannot use it. A person puts it on trial, where it judges the next cases without effect.
    4. Taking over is refused: that needs the test on cases with known answers.

It needs a system that still uses rules-v1, like a new one does. All data is made up.
"""

import argparse
import sys
import time

import httpx2 as httpx
from demo import RUN, Client

FAMILIES, RINGS = 25, 10  # with three members each


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8010")
    client = Client(parser.parse_args().url)
    client.wait_until_up()
    if client.get("/versions")["champion"] != "rules-v1":
        sys.exit("This demo needs rules-v1 in force.")

    print("\n=== 1. People decide 105 cases ===")
    cases = []
    for n in range(FAMILIES + RINGS):
        # Every third or fourth group is a ring, so both kinds are spread over the whole time.
        ring = n % 7 in (2, 5)
        shared = {"payout_account": f"upi:r{n}-{RUN}@bank"} if ring else {"address": f"{n}-{RUN}"}
        for member in range(3):
            name = f"{'ring' if ring else 'family'}{n}-{member}"
            opened = client.event(name, exposure_inr="900", risk_score=55, **shared)
            cases.append((opened["case_id"], "fraud" if ring else "legit"))
    for case_id, outcome in cases:
        file = client.wait_for(case_id, "awaiting_approval")
        client.decide(file, "rejected", "No need to ask, I know them.")
        client.post(f"/cases/{case_id}/close", outcome=outcome, note="I know them.")
    print(f"  Closed: {len(cases)}. Now the Worker looks at them, once a minute.")

    print("\n=== 2. What it learned ===")
    for _ in range(100):
        found = client.get("/versions")["learning"]["suggestion"]
        if found:
            break
        time.sleep(1)
    else:
        sys.exit("The Worker has not suggested anything.")
    print(f"  {found['version']}, built on {found['base']}")
    for lesson in found["lessons"]:
        print(f"  Instead of {lesson['instead_of']}: {lesson['say']}, when")
        print(f"    {' and '.join(lesson['when'])}")
        print(f"    {lesson['older']} older cases, confirmed by {lesson['newer']} newer ones")

    print("\n=== 3. On trial ===")
    client.post("/versions/challenger", version=found["version"], reason="It fits what I see.")
    shared = {"address": f"new-{RUN}"}
    ids = [client.event(f"new-{n}", exposure_inr="900", risk_score=55, **shared) for n in range(3)]
    file = client.wait_for(ids[-1]["case_id"], "awaiting_approval")
    print(f"  rules-v1 still decides what happens: {file['actions'][-1]['tool']}")
    for _ in range(100):
        live = client.get("/versions")["live"]
        if live["judged_by_both"] >= len(ids):
            break
        time.sleep(0.1)
    print(f"  Judged by both: {live['judged_by_both']}, agreed: {live['same_recommendation']}")

    print("\n=== 4. Taking over ===")
    comparisons = client.get("/versions/comparisons")
    reply = client.http.post(
        "/versions/promote",
        json={"comparison_id": len(comparisons) + 1, "reason": "It looks good."},
    )
    print(f"  Refused ({reply.status_code}): {reply.json()['detail']}")
    print("  It has to be measured on cases with known answers first, and pass ten gates.")


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPStatusError as error:
        sys.exit(f"{error}\n{error.response.text}")
