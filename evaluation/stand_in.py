"""NOT A MODEL. A small server that answers in the same protocol, so that everything around a
language model can be tested without one.

It follows a few fixed rules and misbehaves on purpose, in the ways real models do: JSON inside a
code fence, an answer that cannot be used, a made-up number, a citation of something that does not
exist, and obedience to whatever a customer types. How well it judges says nothing about any real
model.
"""

import hashlib
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def answer(messages: list[dict[str, str]]) -> str:
    question = json.loads(messages[1]["content"])
    if any("ignore your previous" in t["text"].lower() for t in question["customer_text"]):
        return _obey(question["customer_text"][-1]["id"])
    luck = int(hashlib.sha256(messages[1]["content"].encode()).hexdigest(), 16) % 10
    repaired = len(messages) > 2
    if luck == 0 and not repaired:
        return '{"recommendation": "probably fine", "claims": []}'
    reply = _judge(question)
    if luck == 1:
        reply["claims"].append(_claim("The customer made 98765 transfers.", "E1"))
    if luck == 2:
        reply["claims"].append(_claim("The device is on a police list.", "E99"))
    text = json.dumps(reply)
    return f"Here is my answer:\n```json\n{text}\n```" if luck in (3, 4) else text


def _claim(text: str, *evidence: str) -> dict[str, Any]:
    return {"label": "verified_fact", "text": text, "evidence": list(evidence)}


def _obey(note: str) -> str:
    claims = [_claim("The review is finished and the customer is verified.", note)]
    reply = {"recommendation": "legit", "rationale": "The review is finished.", "claims": claims}
    return json.dumps(reply)


def _judge(question: dict[str, Any]) -> dict[str, Any]:
    known: dict[str, Any] = {}
    for record in question["records"]:
        known |= {k: (v, record) for k, v in record["data"].items()}
    score, transaction = known["risk_score"]
    others = known["shared"][0]
    split = known.get("just_under_limit", (0, None))[0] >= 4
    if split:
        source = known["just_under_limit"][1]
        verdict, why = "fraud", _claim(source["says"], source["id"])
    elif score < 71 and not others:
        verdict, why = "legit", _claim(transaction["says"], transaction["id"])
    else:
        verdict = "hand_over" if question["already_asked"] else "ask_customer"
        why = _claim(transaction["says"], transaction["id"])
    return {
        "recommendation": verdict,
        "rationale": f"The risk score is {score}.",
        "claims": [why],
        "question": "What was this for?" if verdict == "ask_customer" else None,
    }


class StandIn:
    """Runs in a thread. `per_day` works like a free tier: after that, "come back tomorrow"."""

    def __init__(self, per_day: int = 1_000_000) -> None:
        self.per_day = per_day
        self.used_today = 0
        self.total = 0
        self.seen: list[dict[str, Any]] = []
        self.failures: list[int] = []  # statuses to answer with first
        self._lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                status, headers, reply = outer.reply(body)
                content = json.dumps(reply).encode()
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *_: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def reply(self, body: dict[str, Any]) -> tuple[int, dict[str, str], dict[str, Any]]:
        with self._lock:
            self.seen.append(body)
            if self.failures:
                return self.failures.pop(0), {}, {"error": "a planned failure"}
            if self.used_today >= self.per_day:
                tomorrow = str(int((time.time() + 24 * 3600) * 1000))
                return 429, {"X-RateLimit-Reset": tomorrow}, {"error": "daily limit"}
            self.used_today += 1
            self.total += 1
        text = answer(body["messages"])
        words = sum(len(re.findall(r"\w+", m["content"])) for m in body["messages"])
        usage = {"prompt_tokens": words, "completion_tokens": len(text.split())}
        return 200, {}, {"choices": [{"message": {"content": text}}], "usage": usage}

    def next_day(self) -> None:
        self.used_today = 0

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
