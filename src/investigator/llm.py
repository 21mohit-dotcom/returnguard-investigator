"""Asks a language model, wherever it runs.

OpenRouter and Ollama speak the same protocol, so a provider is only an address and its habits. To
add one, add an entry to PROVIDERS. Which model a Worker version uses is fixed in versions.py:
another model is another version, because it judges differently.

Free tiers allow few requests, so three things keep them from being wasted: every answer can be
saved and used again, requests are spaced out, and once a daily limit is reached nobody asks any
more.
"""

import hashlib
import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2 as httpx

from investigator.config import WorkerSettings

log = logging.getLogger("investigator.llm")
TRIES = 4
LONGEST_WAIT_SECONDS = 90  # told to wait longer than this, we give up and say so


class ModelUnavailableError(Exception):
    """There is no answer: no key, no connection, or the free requests are used up."""


@dataclass(frozen=True)
class Provider:
    address: Callable[[WorkerSettings], str]
    key: Callable[[WorkerSettings], str | None]  # None: it needs no key
    per_minute: int  # 0: as fast as it can
    takes_schema: bool  # it can force the answer into a JSON schema
    one_at_a_time: bool  # a laptop gets slower, not faster, when it answers several at once


PROVIDERS = {
    "openrouter": Provider(
        address=lambda s: s.openrouter_url,
        key=lambda s: s.openrouter_api_key,
        per_minute=15,  # the free limit is 20
        takes_schema=False,  # depends on who serves the free model that day, so do not rely on it
        one_at_a_time=False,
    ),
    "ollama": Provider(
        address=lambda s: s.ollama_url,
        key=lambda _: None,
        per_minute=0,
        takes_schema=True,
        one_at_a_time=True,
    ),
}


@dataclass(frozen=True)
class Model:
    provider: str
    name: str
    max_tokens: int = 700


@dataclass(frozen=True)
class ModelRequest:
    model: Model
    messages: list[dict[str, str]]
    schema: dict[str, Any]

    @property
    def key(self) -> str:
        """The same question to the same model has the same key, whichever case it came from."""
        parts = [self.model.provider, self.model.name, self.model.max_tokens]
        text = json.dumps([*parts, self.messages, self.schema], sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(text.encode()).hexdigest()[:32]


@dataclass(frozen=True)
class ModelAnswer:
    text: str
    prompt_tokens: int
    completion_tokens: int
    seconds: float
    saved: bool = False  # it came from a file, and cost nothing this time


def ask(request: ModelRequest, settings: WorkerSettings) -> ModelAnswer:
    path = _path(request, settings.llm_answers_dir)
    if path is not None and path.exists():
        stored = json.loads(path.read_text(encoding="utf-8"))["answer"]
        return ModelAnswer(**stored, saved=True)
    if settings.llm_only_saved:
        raise ModelUnavailableError("There is no saved answer, and new requests are switched off.")
    if PROVIDERS[request.model.provider].one_at_a_time:
        with _single_file:
            answer = _send(request, settings)
    else:
        answer = _send(request, settings)
    if path is not None:
        _save(path, request, answer, PROVIDERS[request.model.provider].address(settings))
    return answer


# ---------- saved answers ----------


def _path(request: ModelRequest, folder: str) -> Path | None:
    if not folder:
        return None
    model = re.sub(r"[^A-Za-z0-9.]+", "-", f"{request.model.provider}-{request.model.name}")
    return Path(folder) / model / f"{request.key}.json"


def _save(path: Path, request: ModelRequest, answer: ModelAnswer, address: str) -> None:
    content = {
        "answered_by": address,  # shows at a glance if it was not the real model
        "messages": request.messages,
        "answer": {
            "text": answer.text,
            "prompt_tokens": answer.prompt_tokens,
            "completion_tokens": answer.completion_tokens,
            "seconds": answer.seconds,
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    # Written aside and then renamed, so a crash cannot leave half an answer behind.
    draft = path.with_suffix(f".{os.getpid()}-{threading.get_ident()}")
    text = json.dumps(content, indent=1, ensure_ascii=False) + "\n"
    draft.write_text(text, encoding="utf-8", newline="\n")
    draft.replace(path)


# ---------- asking ----------

_lock = threading.Lock()
_single_file = threading.Lock()
_next_turn: dict[str, float] = {}
_closed_until: dict[str, float] = {}


def _wait_for_turn(name: str, per_minute: int) -> None:
    with _lock:
        now = time.monotonic()
        if _closed_until.get(name, 0) > now:
            raise ModelUnavailableError(f"{name} has no requests left for now.")
        turn = max(now, _next_turn.get(name, 0))
        _next_turn[name] = turn + (60 / per_minute if per_minute else 0)
    time.sleep(turn - now)


def _send(request: ModelRequest, settings: WorkerSettings) -> ModelAnswer:
    name = request.model.provider
    provider = PROVIDERS[name]
    key = provider.key(settings)
    if key == "":
        raise ModelUnavailableError(f"There is no API key for {name}.")
    body: dict[str, Any] = {
        "model": request.model.name,
        "messages": request.messages,
        "temperature": 0,
        "seed": 1,
        "max_tokens": request.model.max_tokens,
        "reasoning_effort": "none",
    }
    if provider.takes_schema:
        schema = {"name": "assessment", "strict": True, "schema": request.schema}
        body["response_format"] = {"type": "json_schema", "json_schema": schema}
    problem = ""
    for attempt in range(1, TRIES + 1):
        _wait_for_turn(name, settings.llm_requests_per_minute or provider.per_minute)
        started = time.monotonic()
        wait = settings.llm_retry_seconds * 2 ** (attempt - 1)
        try:
            reply = httpx.post(
                f"{provider.address(settings).rstrip('/')}/chat/completions",
                json=body,
                headers={"Authorization": f"Bearer {key}"} if key else {},
                timeout=settings.llm_timeout_seconds,
            )
        except httpx.HTTPError as error:
            problem = f"{type(error).__name__}"
        else:
            if reply.status_code == 200:
                answer = _read(reply, time.monotonic() - started)
                if answer is not None:
                    return answer
                problem = "an empty answer"
            elif reply.status_code == 429:
                problem = "too many requests"
                wait = max(wait, _told_to_wait(reply))
                if wait > LONGEST_WAIT_SECONDS:
                    with _lock:
                        _closed_until[name] = time.monotonic() + wait
                    raise ModelUnavailableError(
                        f"{name} has no requests left for {wait / 3600:.1f} hours."
                    )
            elif reply.status_code >= 500:
                problem = f"error {reply.status_code}"
            else:  # a wrong key or an unknown model does not get better by asking again
                raise ModelUnavailableError(f"{name} refused: error {reply.status_code}.")
        log.warning("%s, try %s of %s: %s", name, attempt, TRIES, problem)
        if attempt < TRIES:
            time.sleep(wait)
    raise ModelUnavailableError(f"{name} gave no answer after {TRIES} tries: {problem}.")


def _told_to_wait(reply: httpx.Response) -> float:
    """Seconds, from whichever header is there. A reset is a moment, in milliseconds."""
    try:
        if after := reply.headers.get("Retry-After"):
            return float(after)
        if reset := reply.headers.get("X-RateLimit-Reset"):
            return float(reset) / 1000 - time.time()
    except ValueError:
        pass
    return 0


def _read(reply: httpx.Response, seconds: float) -> ModelAnswer | None:
    """OpenRouter can answer 200 with an error inside, so look before believing it."""
    try:
        data = reply.json()
        text = data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        return None
    if not isinstance(text, str) or not text.strip():
        return None
    usage = data.get("usage") or {}
    return ModelAnswer(
        text=text,
        prompt_tokens=usage.get("prompt_tokens", 0),
        completion_tokens=usage.get("completion_tokens", 0),
        seconds=round(seconds, 2),
    )
