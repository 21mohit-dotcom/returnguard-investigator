"""Can the Worker reach anything it should not?  uv run python scripts/check_network.py

Runs inside the Worker's container and tries to open connections. Needs a running system, without
docker-compose.model.yml. An internet address is tried directly, so a missing DNS answer cannot
make a hole look closed.
"""

import subprocess
import sys

# name, host, port, should the Worker reach it?
TARGETS = [
    ("the database", "db", 5432, True),
    ("the API, where humans decide", "api", 8000, False),
    ("the internet", "1.1.1.1", 443, False),
    ("a language model", "openrouter.ai", 443, False),
]
NO_WAY = 42  # its own exit code, so a check that did not run is never taken for a closed door
TRY = f"""
import socket, sys
try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), 5)
except OSError:
    sys.exit({NO_WAY})
"""


def reaches(host: str, port: int) -> bool:
    command = ["docker", "compose", "exec", "-T", "worker", "python", "-c", TRY, host, str(port)]
    done = subprocess.run(command, capture_output=True, text=True)  # noqa: S603
    if done.returncode not in (0, NO_WAY):
        sys.exit(f"The check itself did not run: {done.stderr}")
    return done.returncode == 0


def main() -> None:
    wrong = False
    for name, host, port, allowed in TARGETS:
        reached = reaches(host, port)
        wrong |= reached != allowed
        verdict = "ok  " if reached == allowed else "FAIL"
        print(f"  {verdict}  {name}: {'reached' if reached else 'no way there'}")
    if wrong:
        sys.exit(1)


if __name__ == "__main__":
    main()
