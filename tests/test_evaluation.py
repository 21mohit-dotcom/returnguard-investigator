"""The yardstick needs checking too."""

from pathlib import Path

import pytest

import investigator
from evaluation.generate import (
    EXPERIENCE,
    MIX,
    MIX_LINKS,
    PAST,
    SEEDS,
    EvalCase,
    Truth,
    build,
    files,
)
from evaluation.scoring import ASSUMPTIONS, Outcome, Scored, difference, join, summarise


@pytest.mark.parametrize("split", [*SEEDS, PAST, EXPERIENCE])
def test_the_committed_cases_are_exactly_what_the_generator_makes(split: str) -> None:
    for path, content in files(split).items():
        assert path.read_text(encoding="utf-8") == content


@pytest.mark.parametrize("split", [*SEEDS, PAST, EXPERIENCE])
def test_the_cases_given_to_the_worker_do_not_reveal_the_answer(split: str) -> None:
    cases, truths = build(split)
    assert {c.key for c in cases} == {t.key for t in truths}
    text = files(split)[next(p for p in files(split) if ".cases." in p.name)]
    for word in ["is_fraud", "needs_human", *(builder.__name__ for builder, *_ in MIX + MIX_LINKS)]:
        assert word not in text


def test_the_splits_do_not_share_customers_or_identifiers() -> None:
    def ids(split: str) -> set[str]:
        cases, _ = build(split)
        return {v for c in cases for k in ("customer_id", "device") for v in [c.event[k]]}

    splits = [ids(split) for split in (*SEEDS, PAST, EXPERIENCE)]
    assert sum(map(len, splits)) == len(set().union(*splits))


def test_the_worker_cannot_see_the_evaluation() -> None:
    for path in Path(investigator.__file__).parent.rglob("*.py"):
        assert "evaluation" not in path.read_text(encoding="utf-8"), path


def scored(verdict: str, *, fraud: bool, needs_human: bool = False, asked: bool = False) -> Scored:
    return Scored("k", fraud, needs_human, 1000.0, Outcome("k", verdict, asked_customer=asked))


@pytest.mark.parametrize(
    ("row", "right", "cost"),
    [  # a checked proposal costs 3 minutes x ₹5, a prepared case 10 x ₹5
        (scored("fraud", fraud=True), True, 15),
        (scored("legit", fraud=False), True, 15),
        (scored("legit", fraud=True), False, 15 + 1000),
        (scored("fraud", fraud=False), False, 15 + 500),
        (scored("human", fraud=True), False, 50),  # safe, but the records could settle it
        (scored("human", fraud=False, needs_human=True), True, 50),
        (scored("legit", fraud=False, needs_human=True), False, 15),  # lucky, not right
        (scored("human", fraud=False, asked=True), False, 50 + 5 + 20),
    ],
)
def test_how_one_case_is_scored(row: Scored, right: bool, cost: float) -> None:
    assert row.right is right
    assert row.cost(ASSUMPTIONS) == cost


def test_the_summary() -> None:
    rows = [
        scored("fraud", fraud=True),
        scored("legit", fraud=True),
        scored("fraud", fraud=False),
        scored("human", fraud=False, needs_human=True),
    ]
    result = summarise(rows)
    assert result["right"] == 0.5
    assert result["fraud_verdicts_correct"] == 0.5
    assert result["honest_accused"] == 0.5
    assert result["fraud_value_missed"] == 0.5


def test_a_missing_outcome_is_an_error_not_a_better_score() -> None:
    case = EvalCase("a", {"exposure_inr": "1"}, [], None)
    with pytest.raises(ValueError, match="exactly one outcome"):
        join([case], {"a": Truth("a", "k", True, False)}, [])


def test_the_interval_contains_zero_when_systems_are_the_same() -> None:
    rows = [scored("fraud", fraud=True), scored("legit", fraud=True)] * 20
    assert difference(rows, rows, lambda s: s.right) == {"mean": 0, "low": 0, "high": 0}
    worse = [scored("legit", fraud=True)] * 40
    assert difference(rows, worse, lambda s: s.right)["low"] > 0
