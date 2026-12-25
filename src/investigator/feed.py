"""Brings returns that ReturnGuard has put on hold into the case system:

    python -m investigator.feed

It reads from the gateway and reports to the API like any other sender. It keeps nothing on disk:
the API recognises an event it has already seen, so starting again is safe.
"""

import logging
import signal
import threading
from itertools import count

import httpx2 as httpx

from investigator.config import FeedSettings

log = logging.getLogger("investigator.feed")


def poll(gateway: httpx.Client, api: httpx.Client, seen: set[str], batch: int) -> int:
    """Open up to `batch` new cases, highest score first. Returns how many were opened."""
    opened = 0
    for page in count(1):
        events = gateway.get("/returnguard/held", params={"page": page}).raise_for_status().json()
        if not events:
            return opened
        for event in events:
            if event["event_id"] in seen:
                continue
            reply = api.post("/events", json=event)
            if reply.status_code == 422:
                # It would be refused every time, so it must not hold up the others.
                log.error("The API refused %s: %s", event["event_id"], reply.text)
            else:
                reply.raise_for_status()
            seen.add(event["event_id"])
            opened += reply.status_code == 201
            if opened == batch:
                return opened
    raise AssertionError("unreachable")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    settings = FeedSettings()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    seen: set[str] = set()
    with (
        httpx.Client(
            base_url=settings.gateway_url,
            headers={"X-Gateway-Key": settings.gateway_key},
            timeout=settings.gateway_timeout_seconds,
        ) as gateway,
        httpx.Client(
            base_url=settings.api_url, headers={"X-Event-Key": settings.event_api_key}, timeout=30
        ) as api,
    ):
        while not stop.is_set():
            wait = settings.feed_seconds
            try:
                log.info("Opened %s new cases.", poll(gateway, api, seen, settings.feed_batch))
            except httpx.HTTPError as error:
                log.warning("Will try again: %s: %s", type(error).__name__, error)
                wait = min(wait, 15)
            stop.wait(wait)


if __name__ == "__main__":
    main()
