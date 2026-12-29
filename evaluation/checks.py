"""Overfitting, underfitting, copied cases:  uv run python -m evaluation.checks

The limits below were committed before the `final` cases were run (docs/final-test.md). Most checks
read the saved comparisons. Only the one about near copies runs the Worker again, on the final set.
Writes evaluation/results/checks.md. With --check it fails if the result differs from the saved one.
"""

import argparse
import sys
from dataclasses import dataclass

from evaluation.generate import PAST, SEEDS, load
from evaluation.run import RESULTS, _table, configure
from evaluation.scoring import join
from investigator.release import Report

MAX_GAP = 0.05  # right calls on the cases a version was built with, minus those on unseen ones
MIN_RIGHT = 0.8
MIN_RIGHT_IN_A_KIND = 0.5
NEAR_COPY = 0.02  # distance; 1 is a big difference in one of the eleven numbers
MIN_RIGHT_WITHOUT_NEAR_COPY = 0.9
# Medium score, and a confirmed fraudster two or three steps away: the records do not settle it.
LEAVE_TO_A_PERSON = {"friend_of_a_ring", "layered_ring"}

# version, the cases it was built with, unseen cases of the same kinds
SEEN_AND_UNSEEN = (
    ("rules-v2", "dev", "heldout"),
    ("rings-v1", "dev-links", "final"),
    ("precedents-v1", "dev", "heldout-3"),
    ("nemotron-v2", "dev", "heldout-2"),
    ("precedents-v2", "dev-links", "final"),
    ("precedents-v3", "dev-links", "final-2"),
)
# version, the version to beat, cases with kinds that are not in the past it learns from
NEW_PATTERNS = (
    ("precedents-v1", "rings-v1", "dev-links"),
    ("precedents-v2", "rings-v1", "final"),
    ("precedents-v3", "rings-v1", "final-2"),
)


@dataclass(frozen=True)
class Check:
    name: str
    version: str
    passed: bool
    measured: str


def _reports(split: str, version: str) -> list[Report]:
    found = [
        Report.model_validate_json(path.read_text(encoding="utf-8"))
        for path in sorted(RESULTS.glob(f"{split}-*-vs-*.json"))
    ]
    return [
        r
        for r in found
        if r.case_set == split and version in (r.champion.version, r.challenger.version)
    ]


def _right(split: str, version: str) -> tuple[float, dict[str, tuple[int, int]]]:
    """Share of right calls, and (right, cases) by kind."""
    report = _reports(split, version)[0]
    if version == report.champion.version:
        return report.champion.right, {
            kind: (k.champion_right, k.cases) for kind, k in report.kinds.items()
        }
    return report.challenger.right, {
        kind: (k.challenger_right, k.cases) for kind, k in report.kinds.items()
    }


def overfitting(version: str, seen: str, unseen: str) -> Check:
    before, after = _right(seen, version)[0], _right(unseen, version)[0]
    detail = f"{before:.0%} on `{seen}`, {after:.0%} on `{unseen}`"
    return Check("Overfitting", version, before - after <= MAX_GAP, detail)


def underfitting(version: str, _: str, unseen: str) -> Check:
    right, kinds = _right(unseen, version)
    weak = [
        f"{kind} {good} of {cases}"
        for kind, (good, cases) in sorted(kinds.items())
        if good / cases < MIN_RIGHT_IN_A_KIND and kind not in LEAVE_TO_A_PERSON
    ]
    detail = f"{right:.0%} on `{unseen}`; " + (
        f"weak: {', '.join(weak)}" if weak else "no weak kind"
    )
    return Check("Underfitting", version, right >= MIN_RIGHT and not weak, detail)


def new_patterns(version: str, other: str, split: str) -> Check:
    report = next(r for r in _reports(split, version) if r.champion.version == other)
    old, new = report.champion, report.challenger
    return Check(
        "New patterns",
        version,
        new.honest_accused <= old.honest_accused
        and new.fraud_value_missed <= old.fraud_value_missed,
        f"on `{split}`, next to {other}: honest accused {new.honest_accused:.1%} and "
        f"{old.honest_accused:.1%}, fraud missed {new.fraud_value_missed:.1%} and "
        f"{old.fraud_value_missed:.1%}",
    )


def copies() -> Check:
    """Nothing in a test set may also be in the past that versions learn from."""

    def marks(split: str) -> set[tuple[str, str]]:
        found = set()
        for case in load(split)[0]:
            event = case.event
            found |= {(k, event[k]) for k in ("customer_id", "device", "address", "payout_account")}
            found |= {("customer_id", p.customer_id) for p in case.past}
            found.add(("score and amount", f"{event['risk_score']} {event['exposure_inr']}"))
        return found

    past = marks(PAST)
    shared = sorted(mark for split in SEEDS for mark in marks(split) & past)
    detail = f"{len(shared)} found in {len(SEEDS)} sets"
    return Check("Copies", "all", not shared, detail)


def near_copies(version: str, split: str) -> Check:
    configure()
    from evaluation.harness import System, make_past

    make_past("rings-v1", *load(PAST))
    cases, truths = load(split)
    system = System(version, with_past=True)
    try:
        system.load_history(cases)
        system.start_worker()
        system.send(cases)
        right = {
            s.outcome.key: s.right for s in join(cases, truths, system.run_until_settled(cases))
        }
        # Every verdict that rests on past cases says so in a claim of its own.
        rows = system.query(
            "SELECT DISTINCT c.transaction_id AS key, "
            "(e.payload->'cases'->0->>'distance')::float AS nearest "
            "FROM cases c JOIN claims l ON l.case_id = c.id "
            "JOIN evidence e ON e.id = ANY(l.evidence_ids) "
            "WHERE c.source <> 'import' AND e.source_tool = 'find_similar_cases' "
            "AND l.text LIKE 'What was true of those cases%'"
        )
    finally:
        system.close()
    far = [right[r["key"]] for r in rows if r["nearest"] >= NEAR_COPY]
    share = sum(far) / len(far) if far else 0.0
    return Check(
        "Near copies",
        version,
        share >= MIN_RIGHT_WITHOUT_NEAR_COPY,
        f"{len(rows)} verdicts on `{split}` rest on past cases, {len(far)} of them without a near "
        f"copy, and {share:.0%} of those are right",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    checks = [
        *(overfitting(*row) for row in SEEN_AND_UNSEEN),
        *(underfitting(*row) for row in SEEN_AND_UNSEEN),
        *(new_patterns(*row) for row in NEW_PATTERNS),
        copies(),
        near_copies("precedents-v2", "final"),
        near_copies("precedents-v3", "final-2"),
    ]
    rows = [[c.name, c.version, "pass" if c.passed else "**FAIL**", c.measured] for c in checks]
    text = (
        "# Overfitting, underfitting and copies\n\n"
        "Written by `python -m evaluation.checks`. Do not edit. "
        "[The limits, and why](../../docs/final-test.md).\n\n"
        + _table(["Check", "Version", "Result", "Measured"], rows)
        + "\n"
    )
    print(text)
    path = RESULTS / "checks.md"
    if options.check:
        if path.read_text(encoding="utf-8") != text:
            sys.exit(f"The results differ from {path}.")
        return
    path.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
