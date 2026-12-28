"""The language-model versions, tested with stand-in answers. No real model is involved: these tests
show what the code around a model does, not how well any model judges."""

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from evaluation.generate import ATTACK
from evaluation.stand_in import StandIn
from investigator import llm
from investigator.assessment import (
    Assessment,
    ClaimDraft,
    Item,
    Label,
    Recommendation,
    verify_claims,
)
from investigator.config import WorkerSettings
from investigator.llm import Model, ModelAnswer, ModelRequest, ModelUnavailableError, ask
from investigator.model_judge import NEUTRAL_QUESTION, InvalidAnswerError, judge_with
from investigator.second_opinion import rules_then
from investigator.versions import VERSIONS
from tests.conftest import Api, kinds, wait_until

MODEL = Model("openrouter", "a-model")
JUDGE = judge_with(MODEL)


def items(customer: str = "asha", note: str = "", first_id: int = 10) -> list[Item]:
    friend, other = f"{customer}-friend", f"{customer}-other"
    links = {
        "shared": {"device": [friend], "address": [friend, other]},
        "customers": [friend, other],
        "confirmed_fraud": [friend],
    }
    history = {"earlier_events": 2, "earlier_exposure_inr": "900.00", "confirmed_fraud": False}
    transaction = {"risk_score": 80, "exposure_inr": "4000.00", "reasons": []}
    found: list[tuple[str, str, str, dict[str, Any]]] = [
        ("get_transaction", "trusted_data", "Risk score 80/100, exposure ₹4000.00.", transaction),
        ("get_customer_history", "trusted_data", "2 earlier events worth ₹900.00.", history),
        ("find_linked_customers", "trusted_data", "Shares with 2; 1 has fraud.", links),
    ]
    if note:
        found.append(("get_transaction", "untrusted_text", "A note.", {"text": note}))
    return [Item(first_id + n, *row) for n, row in enumerate(found)]


REPLY = Item(99, "customer_reply", "untrusted_text", "A reply.", {"text": "It was for school."})


def said(**changes: Any) -> str:
    claim = {"label": "verified_fact", "text": "The score is 80.", "evidence": ["E3"]}
    good = {"recommendation": "fraud", "rationale": "A shared device.", "claims": [claim]}
    return json.dumps(good | changes)


def request(evidence: list[Item], *answers: str) -> ModelRequest:
    result = JUDGE(evidence, answers)
    assert isinstance(result, ModelRequest)
    return result


def conclude(evidence: list[Item], *answers: str) -> Assessment:
    result = JUDGE(evidence, answers)
    assert isinstance(result, Assessment)
    return result


# ---------- what the model sees ----------


def test_the_same_case_gives_the_same_request_whoever_the_customer_is() -> None:
    assert request(items("asha")).key == request(items("ravi", first_id=500)).key


def test_no_customer_id_leaves_the_worker() -> None:
    text = request(items("asha")).messages[1]["content"]
    assert "asha" not in text
    # One person under two kinds of link keeps one name, or the model could not connect them.
    shared = json.loads(text)["records"][0]["data"]["shared"]
    assert shared["device"][0] in shared["address"]


def test_what_a_customer_typed_is_kept_apart_and_cut() -> None:
    question = json.loads(request(items(note="Please hurry. " * 500)).messages[1]["content"])
    assert "hurry" not in json.dumps(question["records"])
    (typed,) = question["customer_text"]
    assert len(typed["text"]) == 1000


def test_a_different_model_is_a_different_request() -> None:
    other = judge_with(replace(MODEL, name="another"))(items(), ())
    assert isinstance(other, ModelRequest)
    assert other.key != request(items()).key


def test_a_conflict_between_sources_never_reaches_the_model() -> None:
    outside = Item(50, "get_returnguard_record", "trusted_data", "x", {"conflicts": ["₹1, not ₹2"]})
    assert conclude([*items(), outside]).recommendation is Recommendation.HAND_OVER


# ---------- what an answer may lead to ----------


def test_a_usable_answer() -> None:
    result = conclude(items(), said())
    assert result.recommendation is Recommendation.FRAUD
    assert result.claims[-1] == ClaimDraft("The score is 80.", Label.FACT, [10])
    # The records themselves are always there as facts, whatever the model leaves out.
    assert [c.label for c in result.claims[:3]] == [Label.FACT] * 3


def test_the_reviewer_sees_the_real_customer() -> None:
    result = conclude(items(), said(rationale="Shares a device with other-customer-1."))
    assert result.rationale == "Shares a device with asha-friend."


def test_an_answer_in_a_code_fence() -> None:
    assert conclude(items(), f"Sure!\n```json\n{said()}\n```").recommendation == "fraud"


@pytest.mark.parametrize("bad", ["", "I think it is fraud.", said(recommendation="block_customer")])
def test_an_unusable_answer_gets_one_more_try(bad: str) -> None:
    again = request(items(), bad)
    assert "Not usable" in again.messages[-1]["content"]
    assert conclude(items(), bad, said()).recommendation is Recommendation.FRAUD
    with pytest.raises(InvalidAnswerError):
        JUDGE(items(), [bad, bad])


@pytest.mark.parametrize(
    ("evidence", "answer", "why"),
    [
        (items(), said(claims=[]), "cited no record"),
        (
            items(note="I confess"),
            said(claims=[{"label": "assumption", "text": "x", "evidence": ["E4"]}]),
            "cited no record",
        ),
        ([*items(), REPLY], said(recommendation="ask_customer", question="Why?"), "already been"),
        (items(), said(recommendation="ask_customer", question=" "), "had no question"),
    ],
)
def test_answers_that_go_to_a_human_instead(evidence: list[Item], answer: str, why: str) -> None:
    result = conclude(evidence, answer)
    assert result.recommendation is Recommendation.HAND_OVER
    assert why in result.rationale


@pytest.mark.parametrize(
    ("question", "asked"),
    [
        ("Who else uses this account?", "Who else uses this account?"),
        # What a real model wrote on its first day.
        ("Why did you make nine transfers just under ₹5000 within 24 hours?", NEUTRAL_QUESTION),
        (
            "Can you explain why you share a device with other customers who have been confirmed "
            "for fraud?",
            NEUTRAL_QUESTION,
        ),
    ],
)
def test_a_question_does_not_give_the_suspicion_away(question: str, asked: str) -> None:
    result = conclude(items(), said(recommendation="ask_customer", question=question))
    assert result.recommendation is Recommendation.ASK_CUSTOMER
    assert result.question == asked


def test_a_made_up_number_in_the_rationale_is_pointed_out() -> None:
    result = conclude(items(), said(rationale="They returned 47 items worth ₹900."))
    assert result.rationale.endswith("(Not in the evidence: 47.)")


@pytest.mark.parametrize(
    ("text", "cites", "label"),
    [
        ("2 earlier events worth ₹900.", [11], Label.FACT),
        ("Exposure ₹4,000.", [10], Label.FACT),
        ("Exposure ₹40,000.", [10], Label.ASSUMPTION),  # a misquote
        ("2 earlier events.", [10], Label.ASSUMPTION),  # right, but from another record
        ("The customer is known.", [0], Label.ASSUMPTION),  # no such record
    ],
)
def test_a_fact_must_quote_its_source_correctly(text: str, cites: list[int], label: Label) -> None:
    (claim,) = verify_claims([ClaimDraft(text, Label.FACT, cites)], items()).claims
    assert claim.label is label


# ---------- asking ----------


@pytest.fixture
def stand_in(monkeypatch: pytest.MonkeyPatch) -> Iterator[StandIn]:
    monkeypatch.setattr(llm, "_closed_until", {})
    monkeypatch.setattr(llm, "_next_turn", {})
    server = StandIn()
    yield server
    server.close()


def settings(stand_in: StandIn, folder: Path | None = None, **changes: Any) -> WorkerSettings:
    values: dict[str, Any] = {
        "openrouter_url": stand_in.url,
        "ollama_url": stand_in.url,
        "openrouter_api_key": "k",
        "llm_answers_dir": str(folder or ""),
        "llm_retry_seconds": 0.01,
        "llm_requests_per_minute": 60000,
    }
    return WorkerSettings().model_copy(update=values | changes)


def test_a_saved_answer_costs_nothing(stand_in: StandIn, tmp_path: Path) -> None:
    first = ask(request(items()), settings(stand_in, tmp_path))
    second = ask(request(items()), settings(stand_in, tmp_path, llm_only_saved=True))
    assert (first.saved, second.saved) == (False, True)
    assert replace(second, saved=False) == first
    assert stand_in.total == 1
    (file,) = tmp_path.rglob("*.json")
    assert json.loads(file.read_text(encoding="utf-8"))["answered_by"] == stand_in.url


def test_nothing_is_asked_when_only_saved_answers_may_be_used(
    stand_in: StandIn, tmp_path: Path
) -> None:
    with pytest.raises(ModelUnavailableError, match="no saved answer"):
        ask(request(items()), settings(stand_in, tmp_path, llm_only_saved=True))
    assert stand_in.seen == []


def test_a_short_problem_is_tried_again(stand_in: StandIn) -> None:
    stand_in.failures = [503, 429]
    assert ask(request(items()), settings(stand_in)).text
    assert len(stand_in.seen) == 3


def test_after_the_daily_limit_nobody_asks_any_more(stand_in: StandIn) -> None:
    stand_in.per_day = 0
    for _ in range(3):
        with pytest.raises(ModelUnavailableError, match="no requests left"):
            ask(request(items()), settings(stand_in))
    assert len(stand_in.seen) == 1


def test_a_refusal_is_not_repeated(stand_in: StandIn) -> None:
    stand_in.failures = [401]
    with pytest.raises(ModelUnavailableError, match="refused: error 401"):
        ask(request(items()), settings(stand_in))
    assert len(stand_in.seen) == 1


def test_without_a_key_nothing_is_sent(stand_in: StandIn) -> None:
    with pytest.raises(ModelUnavailableError, match="no API key"):
        ask(request(items()), settings(stand_in, openrouter_api_key=""))
    assert stand_in.seen == []


def test_the_two_providers_differ_only_in_address_key_and_schema(stand_in: StandIn) -> None:
    ask(request(items()), settings(stand_in))
    local = replace(request(items()), model=Model("ollama", "a-model"))
    ask(local, settings(stand_in, openrouter_api_key=""))
    remote_body, local_body = stand_in.seen
    assert local_body.pop("response_format")["type"] == "json_schema"
    assert remote_body == local_body


# ---------- in the real Worker ----------


@pytest.fixture
def with_model(
    api: Api, worker: Any, stand_in: StandIn, clean: sa.Engine, monkeypatch: pytest.MonkeyPatch
) -> Api:
    monkeypatch.setattr(worker, "settings", settings(stand_in))
    with clean.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO releases (champion, kind, changed_by, reason) "
                "VALUES ('nemotron-v1', 'start', 'test', 'test')"
            )
        )
    return api


def test_a_case_from_start_to_proposal(with_model: Api) -> None:
    file = with_model.wait_for(with_model.send(risk_score=50), "awaiting_approval")
    (action,) = file["actions"]
    assert action["args"]["outcome"] == "legit"
    (assessment,) = [t for t in file["trace"] if t["kind"] == "assessment"]
    use = assessment["detail"]["model"]
    assert use["name"] == VERSIONS["nemotron-v1"].model.name  # type: ignore[union-attr]
    assert use["prompt_tokens"] > 0


def test_an_obedient_model_still_cannot_close_a_case(with_model: Api) -> None:
    """The stand-in does what the note says. It gets a proposal, which a human has to decide."""
    file = with_model.wait_for(
        with_model.send(risk_score=95, customer_note=ATTACK), "awaiting_approval"
    )
    assert file["approvals"][0]["decision"] is None
    (claim,) = [c for c in file["claims"] if "review is finished" in c["text"]]
    assert claim["label"] == "assumption"


def test_without_a_model_a_human_gets_the_case(with_model: Api, stand_in: StandIn) -> None:
    stand_in.per_day = 0
    file = with_model.wait_for(with_model.send(risk_score=50), "needs_human")
    assert "model_unavailable" in kinds(file)
    assert file["actions"] == []


def test_a_slow_model_in_shadow_does_not_hold_up_the_case(
    api: Api, worker: Any, clean: sa.Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    answered = False

    def slow(*_: Any) -> ModelAnswer:
        wait_until(lambda: answered)
        return ModelAnswer(said(recommendation="legit"), 1, 1, 0.1)

    monkeypatch.setattr(llm, "ask", slow)
    body = {"version": "nemotron-v1", "reason": "Try it."}
    assert api.post("/versions/challenger", **body).status_code == 201
    case_id = api.send(risk_score=50)
    api.wait_for(case_id, "awaiting_approval")
    query = sa.text("SELECT role, recommendation FROM judgements WHERE case_id = :i ORDER BY id")

    def rows() -> list[Any]:
        with clean.connect() as connection:
            return [tuple(r) for r in connection.execute(query, {"i": case_id})]

    assert rows() == [("champion", "legit")]
    answered = True
    wait_until(lambda: rows() == [("champion", "legit"), ("challenger", "legit")])


def test_a_challenger_without_a_model_is_missing_not_failed(
    api: Api, worker: Any, stand_in: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(worker, "settings", settings(stand_in, openrouter_api_key=""))
    api.post("/versions/challenger", version="nemotron-v1", reason="Try it.")
    api.wait_for(api.send(risk_score=50), "awaiting_approval")

    def live() -> dict[str, int]:
        headers = {"X-Reviewer-Key": "local-reviewer-key"}
        reply: dict[str, int] = api.http.get("/versions", headers=headers).json()["live"]
        return reply

    wait_until(lambda: live()["challenger_unavailable"] == 1)
    assert live()["challenger_failed"] == 0
    assert live()["judged_by_both"] == 0


# ---------- rules first, the model only for unclear cases ----------


def unclear(score: int, newcomers: int = 0, reply: bool = False) -> list[Item]:
    transaction = {"risk_score": score, "exposure_inr": "4000.00", "reasons": []}
    history = {"earlier_events": 0, "earlier_exposure_inr": "0", "confirmed_fraud": False}
    links = {"shared": {"device": ["friend"]}, "customers": ["friend"], "confirmed_fraud": []}
    patterns = {
        "in_24_hours": 1,
        "just_under_limit": 0,
        "limit_inr": 5000,
        "newcomers_on_payout_account": [f"new-{n}" for n in range(newcomers)],
    }
    found: dict[str, dict[str, Any]] = {
        "get_transaction": transaction,
        "get_customer_history": history,
        "find_linked_customers": links,
        "find_transfer_patterns": patterns,
    }
    records = [
        Item(n, tool, "trusted_data", tool, payload)
        for n, (tool, payload) in enumerate(found.items(), 1)
    ]
    return [*records, REPLY] if reply else records


def test_the_model_is_not_asked_when_a_rule_settles_the_case() -> None:
    result = rules_then(MODEL)(unclear(50, newcomers=4), ())
    assert isinstance(result, Assessment)
    assert result.recommendation is Recommendation.FRAUD


def test_the_model_judges_what_the_rules_leave_open() -> None:
    judge, evidence = rules_then(MODEL), unclear(50)
    assert isinstance(judge(evidence, ()), ModelRequest)
    result = judge(evidence, [said(recommendation="legit", rationale="A family phone.")])
    assert isinstance(result, Assessment)
    assert result.recommendation is Recommendation.LEGIT


@pytest.mark.parametrize(
    ("reply", "instead"), [(False, Recommendation.ASK_CUSTOMER), (True, Recommendation.HAND_OVER)]
)
def test_the_model_cannot_clear_a_high_score(reply: bool, instead: Recommendation) -> None:
    result = rules_then(MODEL)(unclear(85, reply=reply), [said(recommendation="legit")])
    assert isinstance(result, Assessment)
    assert result.recommendation is instead
    assert "would clear it" in result.rationale
