"""How the Worker earns the right to clear small cases alone, and loses it:

uv run python scripts/demo_autonomy.py

1. Someone sets level 3 at once, and is refused.
2. A human closes 30 small cases exactly as the Worker proposed. Now level 3 is allowed.
3. The Worker clears cases alone. The database picks which ones a human has to check.
4. One check finds a mistake. The Worker is back at level 2 and has to ask again.
"""

import argparse
import sys
from typing import Any

import httpx2 as httpx
from demo import Client

SMALL: dict[str, Any] = {"exposure_inr": "400", "risk_score": 50}
LEVEL_3 = {
    "enabled": True,
    "autonomy_level": 3,
    "auto_clear_max_inr": "500",
    "reason": "It has been right about small cases.",
}


def ask_for_level_3(client: Client) -> bool:
    reply = client.http.post("/limits", json=LEVEL_3)
    print(f"  Level 3? {reply.status_code} {reply.json().get('detail', 'granted')}")
    return reply.status_code == 201


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8010")
    client = Client(parser.parse_args().url)
    client.wait_until_up()
    if client.get("/limits")[0]["autonomy_level"] == 3:
        client.post("/limits", **(LEVEL_3 | {"autonomy_level": 2, "reason": "Demo again."}))

    print("\n=== 1. Level 3 at once? ===")
    if ask_for_level_3(client):
        print("  This system already has the record, from an earlier run of this demo.")
    else:
        print("\n=== 2. Thirty small cases, each decided by a human ===")
        for n in range(30):
            case_id = client.event(f"small-{n}", **SMALL)["case_id"]
            file = client.wait_for(case_id, "awaiting_approval")
            client.decide(file, "approved", "I agree.")
        if not ask_for_level_3(client):
            sys.exit("The record was good, but level 3 was refused.")

    print("\n=== 3. The Worker clears cases alone ===")
    cleared = [client.event(f"alone-{n}", **SMALL)["case_id"] for n in range(3)]
    for case_id in cleared:
        client.wait_for(case_id, "auto_cleared")
    picked = [c["id"] for c in client.get("/work")["cases"] if c["check_waiting"]]
    print(f"  Cleared: {cleared}. Waiting for a check: {picked}.")

    print("\n=== 4. A human finds a mistake ===")
    client.post(f"/cases/{cleared[0]}/check", agrees=False, note="The shop never sold this.")
    client.print_trace(cleared[0])
    now = client.get("/limits")[0]
    print(f"\n  Now level {now['autonomy_level']}: {now['reason']}")
    case_id = client.event("after", **SMALL)["case_id"]
    client.wait_for(case_id, "awaiting_approval")
    print(f"  Case {case_id}, just as small, waits for a human again.")


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPStatusError as error:
        sys.exit(f"{error}\n{error.response.text}")
