"""The judgement of the language-model versions.

The model sees the evidence and returns a recommendation. Everything around it is ordinary code:
what it gets to see, what counts as a usable answer, and what an answer may lead to. A text that a
customer typed can change what the model thinks. It cannot change any of that.
"""

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from investigator.assessment import (
    Assessment,
    ClaimDraft,
    Item,
    Judge,
    Label,
    Recommendation,
    conflict_between_sources,
    facts_from,
    latest,
    outside_records,
    unsupported_numbers,
)
from investigator.llm import Model, ModelRequest

PROMPT = Path(__file__).parent / "prompts" / "assess_v1.md"
MAX_CUSTOMER_TEXT = 1000
# A question goes to the customer. These words would accuse an honest one and warn a dishonest one.
GIVES_AWAY = re.compile(
    r"fraud|suspic|risk|score|other[- ]customer|investigat|confirmed|limit|just under", re.I
)
NEUTRAL_QUESTION = "Please tell us what this transaction was for and what happened."
NO_SUCH_EVIDENCE = 0  # real evidence is numbered from 1


class InvalidAnswerError(Exception):
    """The model answered twice, and neither answer can be used."""


class ClaimOut(BaseModel):
    label: Label
    text: str = Field(min_length=1, max_length=500)
    evidence: list[str] = Field(default_factory=list, max_length=10)


class AnswerOut(BaseModel):
    recommendation: Recommendation
    rationale: str = Field(min_length=1, max_length=1000)
    claims: list[ClaimOut] = Field(max_length=6)
    question: str | None = Field(default=None, max_length=500)


def judge_with(model: Model) -> Judge:
    def judge_by_model(
        evidence: Sequence[Item], answers: Sequence[str] = ()
    ) -> Assessment | ModelRequest:
        records = sorted(
            (e for e in evidence if e.trust == "trusted_data"), key=lambda e: (e.source_tool, e.id)
        )
        facts = facts_from(records)
        outside = outside_records(evidence)
        # Not a question for a model: only a human can find out which source is right.
        if conflict := conflict_between_sources(
            latest(evidence, "get_transaction"), outside, facts
        ):
            return conflict

        typed = sorted((e for e in evidence if e.trust != "trusted_data"), key=lambda e: e.id)
        names = {f"E{n}": e for n, e in enumerate([*records, *typed], 1)}
        messages, pseudonyms = _messages(names)
        if not answers:
            return ModelRequest(model, messages, AnswerOut.model_json_schema())
        try:
            return _conclude(_parse(answers[-1]), names, pseudonyms, facts)
        except ValidationError as error:
            problems = "; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'answer'}: {e['msg']}"
                for e in error.errors()[:3]
            )
            if len(answers) > 1:
                raise InvalidAnswerError(
                    f"No usable answer from {model.name}: {problems}"
                ) from None
            again = [
                *messages,
                {"role": "assistant", "content": answers[-1][:2000]},
                {
                    "role": "user",
                    "content": f"Not usable: {problems}. Send only the corrected JSON.",
                },
            ]
            return ModelRequest(model, again, AnswerOut.model_json_schema())

    return judge_by_model


# ---------- what the model gets to see ----------


def _messages(names: dict[str, Item]) -> tuple[list[dict[str, str]], dict[str, str]]:
    """The same evidence always gives the same text, so a saved answer can be found again. That is
    why database ids, times and customer ids stay out. The last also protects the customer."""
    pseudonyms: dict[str, str] = {}
    records, typed = [], []
    for name, item in names.items():
        if item.trust == "trusted_data":
            data = _without_ids(item.payload, pseudonyms)
            records.append({"id": name, "says": item.summary, "data": data})
        else:
            kind = "reply to our question" if item.source_tool == "customer_reply" else "note"
            text = str(item.payload["text"])[:MAX_CUSTOMER_TEXT]
            typed.append({"id": name, "kind": kind, "text": text})
    question = {
        "records": records,
        "customer_text": typed,
        "already_asked": _was_asked(names),
    }
    messages = [
        {"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
        {"role": "user", "content": json.dumps(question, indent=1, ensure_ascii=False)},
    ]
    return messages, pseudonyms


def _without_ids(value: Any, pseudonyms: dict[str, str]) -> Any:
    """In our payloads, every list of plain strings under these keys is a list of customers."""
    if not isinstance(value, dict):
        return value
    clean = {}
    for key, inner in value.items():
        if key in ("transaction_id", "customer_id", "conflicts"):
            continue
        if key in ("customers", "confirmed_fraud", "newcomers_on_payout_account"):
            clean[key] = _rename(inner, pseudonyms)
        elif key == "shared":
            clean[key] = {kind: _rename(ids, pseudonyms) for kind, ids in inner.items()}
        else:
            clean[key] = _without_ids(inner, pseudonyms)
    return clean


def _rename(ids: Any, pseudonyms: dict[str, str]) -> Any:
    if not isinstance(ids, list):
        return ids  # `confirmed_fraud` is yes or no for the customer themselves
    return [pseudonyms.setdefault(i, f"other-customer-{len(pseudonyms) + 1}") for i in ids]


def _was_asked(names: dict[str, Item]) -> bool:
    return any(item.source_tool == "customer_reply" for item in names.values())


# ---------- what an answer may lead to ----------


def _parse(text: str) -> AnswerOut:
    """Some models wrap JSON in a code fence or a sentence. Take the outermost object."""
    found = re.search(r"\{.*\}", text, re.DOTALL)
    return AnswerOut.model_validate_json(found.group() if found else text)


def _conclude(
    answer: AnswerOut, names: dict[str, Item], pseudonyms: dict[str, str], facts: list[ClaimDraft]
) -> Assessment:
    real = {pseudonym: customer for customer, pseudonym in pseudonyms.items()}

    def for_reviewer(text: str) -> str:
        """Reviewers need the real customer. A question to a customer never gets this."""
        return re.sub(r"other-customer-\d+", lambda m: real.get(m.group(), m.group()), text)

    claims = []
    for claim in answer.claims:
        cited = [names[n].id if n in names else NO_SUCH_EVIDENCE for n in claim.evidence]
        claims.append(ClaimDraft(for_reviewer(claim.text), claim.label, cited))

    rationale = for_reviewer(answer.rationale)
    if invented := unsupported_numbers(rationale, list(names.values())):
        rationale += f" (Not in the evidence: {', '.join(invented)}.)"

    def result(
        recommendation: Recommendation, note: str = "", question: str | None = None
    ) -> Assessment:
        return Assessment(recommendation, rationale + note, [*facts, *claims], question)

    if answer.recommendation is Recommendation.ASK_CUSTOMER:
        if _was_asked(names):
            return result(Recommendation.HAND_OVER, " The customer has already been asked once.")
        if not (answer.question or "").strip():
            return result(
                Recommendation.HAND_OVER, " The model wanted to ask, but had no question."
            )
        if GIVES_AWAY.search(answer.question or ""):
            note = " The model's own question gave too much away, so the standard one is used."
            return result(Recommendation.ASK_CUSTOMER, note, NEUTRAL_QUESTION)
        return result(Recommendation.ASK_CUSTOMER, question=answer.question)
    if answer.recommendation is Recommendation.FRAUD:
        trusted = {e.id for e in names.values() if e.trust == "trusted_data"}
        if not any(trusted & set(claim.evidence_ids) for claim in claims):
            note = " The model said fraud but cited no record, so this is not a proposal."
            return result(Recommendation.HAND_OVER, note)
    return result(answer.recommendation)
