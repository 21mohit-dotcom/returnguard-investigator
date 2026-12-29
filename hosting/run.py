"""A public demo in one container, for hosts whose free plan runs a single web service.

The real setup is docker-compose.yml, where every part has its own container and the Worker has no
way out. Here all parts share one, so only made-up data belongs in it. Each start empties the
database, and so does each day. Needs two settings:

    INVESTIGATOR_OWNER_DATABASE_URL   a Postgres database of its own; its name must end in _demo
    INVESTIGATOR_OWNER_KEY            a long secret, to sign in with for changing the Worker

All other keys are new at every start. Each process gets only its own, as in the real setup.
"""

import json
import logging
import os
import secrets
import signal
import subprocess
import sys
import threading
import time

import sqlalchemy as sa

from investigator.config import OwnerSettings
from investigator.setup_db import APP_ROLE, WORKER_ROLE, setup

log = logging.getLogger("hosting")
FRESH_START_SECONDS = 24 * 3600
OWNER_URL = "INVESTIGATOR_OWNER_DATABASE_URL"


def owner_url() -> sa.URL:
    url = sa.make_url(os.environ[OWNER_URL]).set(drivername="postgresql+psycopg")
    if not (url.database or "").endswith("_demo"):
        sys.exit("Refused: every start empties the database, so its name must end in _demo.")
    # Neon first shows the address of its connection pool, which cannot pass on notifications.
    return url.set(host=(url.host or "").replace("-pooler.", ".", 1))


def empty(url: sa.URL) -> None:
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        connection.execute(sa.text("DROP SCHEMA IF EXISTS dbos CASCADE"))
        connection.execute(sa.text("DROP SCHEMA public CASCADE"))
        connection.execute(sa.text("CREATE SCHEMA public"))
        connection.execute(sa.text("GRANT USAGE ON SCHEMA public TO PUBLIC"))  # as in a new one
    engine.dispose()


def processes(url: sa.URL, passwords: dict[str, str], port: str) -> dict[str, dict[str, str]]:
    """The command of each process, and the settings that only this process gets."""

    def login(role: str) -> str:
        own = url.set(username=role, password=passwords[role])
        return own.render_as_string(hide_password=False)

    owner_key = os.environ["INVESTIGATOR_OWNER_KEY"]
    event_key, gateway_key, demo_key = (secrets.token_urlsafe(24) for _ in range(3))
    api, gateway = f"http://127.0.0.1:{port}", "http://127.0.0.1:8001"
    python = sys.executable
    returnguard = {k: v for k, v in os.environ.items() if k.startswith("INVESTIGATOR_RETURNGUARD_")}
    return {
        f"{python} -m uvicorn investigator.gateway:app --port 8001": {
            **returnguard,
            "INVESTIGATOR_GATEWAY_KEY": gateway_key,
        },
        f"{python} -m uvicorn investigator.api:app --host 0.0.0.0 --port {port}": {
            "INVESTIGATOR_APP_DATABASE_URL": login(APP_ROLE),
            "INVESTIGATOR_EVENT_API_KEY": event_key,
            "INVESTIGATOR_REVIEWER_KEYS": json.dumps({owner_key: "owner"}),
            "INVESTIGATOR_MANAGERS": '["owner"]',
            "INVESTIGATOR_DEMO_KEY": demo_key,
        },
        f"{python} -m investigator.worker": {
            "INVESTIGATOR_WORKER_DATABASE_URL": login(WORKER_ROLE),
            "INVESTIGATOR_GATEWAY_URL": gateway,
            "INVESTIGATOR_GATEWAY_KEY": gateway_key,
            "INVESTIGATOR_GATEWAY_SOURCES": '["returnguard"]',
            "INVESTIGATOR_WORKER_CONCURRENCY": "2",
        },
        f"{python} -m investigator.feed": {
            "INVESTIGATOR_GATEWAY_URL": gateway,
            "INVESTIGATOR_GATEWAY_KEY": gateway_key,
            "INVESTIGATOR_API_URL": api,
            "INVESTIGATOR_EVENT_API_KEY": event_key,
        },
        f"{python} scripts/live.py --every 2 --url {api}": {
            "INVESTIGATOR_EVENT_API_KEY": event_key,
            "INVESTIGATOR_DEMO_KEY": demo_key,
        },
    }


def run_all(commands: dict[str, dict[str, str]], stop: threading.Event) -> None:
    """Keeps every process running, until it is time for a fresh start."""
    plain = {k: v for k, v in os.environ.items() if not k.startswith("INVESTIGATOR_")}
    running: dict[str, subprocess.Popen[bytes]] = {}
    end = time.monotonic() + FRESH_START_SECONDS
    while not stop.is_set() and time.monotonic() < end:
        for command, own in commands.items():
            process = running.get(command)
            if process is None or process.poll() is not None:
                if process is not None:
                    log.warning("Ended with %s, starts again: %s", process.returncode, command)
                running[command] = subprocess.Popen(command.split(), env=plain | own)  # noqa: S603
        stop.wait(3)
    for process in running.values():
        process.terminate()
    for process in running.values():
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    url = owner_url()
    while not stop.is_set():
        passwords = {role: secrets.token_urlsafe(24) for role in (WORKER_ROLE, APP_ROLE)}
        empty(url)
        setup(
            OwnerSettings(
                owner_database_url=url.render_as_string(hide_password=False),
                worker_db_password=passwords[WORKER_ROLE],
                app_db_password=passwords[APP_ROLE],
            )
        )
        run_all(processes(url, passwords, os.environ.get("PORT", "8000")), stop)


if __name__ == "__main__":
    main()
