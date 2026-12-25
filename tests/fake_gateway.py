"""A stand-in for the gateway, used by the tests that run whole investigations."""

import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx2 as httpx

TRANSFER = {
    "transaction_id": "TRF-1",
    "customer_id": "meena",
    "amount_inr": "4000.00",
    "made_on": "2026-12-20",
    "reversed": False,
    "account_active": True,
    "customer_since": "2026-01-01",
    "earlier_transfers": 2,
    "earlier_transfers_inr": "8000.00",
    "other_transfers_that_day": 0,
    "earlier_transfers_to_same_payee": 2,
}


class Gateway:
    """A real HTTP server, so that timeouts and refused calls are real as well."""

    def __init__(self) -> None:
        self.record: dict[str, Any] | None = TRANSFER
        self.failures = 0
        self.asked: list[tuple[str, dict[str, str]]] = []
        self.on_ask: Callable[[], None] = lambda: None
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                url = urlsplit(self.path)
                fake.asked.append((url.path, dict(parse_qsl(url.query))))
                fake.on_ask()
                failed = len(fake.asked) <= fake.failures
                body = httpx.Response(200, json={"record": fake.record}).content
                self.send_response(502 if failed else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
