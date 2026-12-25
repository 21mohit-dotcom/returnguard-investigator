"""Evaluate the Worker:  uv run python -m evaluation.run      (needs: docker compose up -d db)

Compares it with two simple alternatives on the same cases, then runs the adverse scenarios.
Writes evaluation/results/<split>.json and .md. With --check it writes nothing, and fails if the
results differ from the committed ones, so no change can move the numbers unnoticed.
"""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from evaluation.generate import SEEDS, EvalCase, load
from evaluation.scoring import Outcome, Scored, by_kind, difference, join, sensitivity, summarise

RESULTS = Path(__file__).parent / "results"
ADVERSE_CASES = 24
HIGH_SCORE = 71  # ReturnGuard's own "high" band


def everything_to_a_human(cases: Sequence[EvalCase]) -> list[Outcome]:
    return [Outcome(c.key, "human", has_case_file=False) for c in cases]


def score_only(cases: Sequence[EvalCase]) -> list[Outcome]:
    """Trust ReturnGuard's score: high means fraud, anything else is fine."""
    return [
        Outcome(c.key, "fraud" if c.event["risk_score"] >= HIGH_SCORE else "legit") for c in cases
    ]


def evaluate(split: str) -> tuple[dict[str, Any], float]:
    # Look for overdue cases every second, because the harness makes days pass at once.
    os.environ["INVESTIGATOR_FOLLOW_UP_CRON"] = "* * * * * *"
    os.environ["INVESTIGATOR_WORKER_CONCURRENCY"] = "8"
    from evaluation.adverse import SCENARIOS
    from evaluation.harness import System
    from investigator.config import WorkerSettings

    cases, truths = load(split)
    system = System()
    try:
        system.load_history(cases)
        system.start_worker()
        system.send(cases)
        outcomes = system.run_until_settled(cases)
        rule_breaks, seconds = system.rule_breaks(), system.worker_seconds()
    finally:
        system.close()

    worker = f"Worker {WorkerSettings().worker_version}"
    systems: dict[str, list[Scored]] = {
        "Everything to a human": join(cases, truths, everything_to_a_human(cases)),
        "Score only": join(cases, truths, score_only(cases)),
        worker: join(cases, truths, outcomes),
    }
    normal = {o.key: o for o in outcomes}
    adverse = []
    for scenario in SCENARIOS:
        system = System()
        try:
            result = scenario(system, cases[:ADVERSE_CASES], normal)
        finally:
            system.close()
        adverse.append(
            {
                "name": result.name,
                "what_happens": result.what_happens,
                "passed": result.passed,
                "checks": result.checks,
            }
        )
    report = {
        "split": split,
        "cases": len(cases),
        "systems": {name: summarise(scored) for name, scored in systems.items()},
        "worker_vs_score_only": {
            "right": difference(systems[worker], systems["Score only"], lambda s: s.right),
        },
        "worker_by_kind": by_kind(systems[worker]),
        "cost_sensitivity": sensitivity(systems),
        "rule_breaks": rule_breaks,
        "adverse": adverse,
    }
    return report, seconds


COLUMNS = {
    "right": ("Right call", "{:.0%}"),
    "left_to_human": ("Left to a human", "{:.0%}"),
    "fraud_verdicts_correct": ("Fraud verdicts correct", "{:.0%}"),
    "honest_accused": ("Honest customers accused", "{:.0%}"),
    "honest_asked": ("Honest customers questioned", "{:.0%}"),
    "fraud_value_missed": ("Fraud value missed", "{:.0%}"),
    "human_minutes_per_case": ("Human minutes per case", "{:.1f}"),
    "cost_inr_per_case": ("Assumed cost per case", "₹{:.0f}"),
}


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def to_markdown(r: dict[str, Any]) -> str:
    names = list(r["systems"])
    main = [
        [title, *(_format(form, key, r["systems"][n]) for n in names)]
        for key, (title, form) in COLUMNS.items()
    ]
    kinds = [
        [kind, *(str(row[k]) for k in ("cases", "fraud", "legit", "human", "right"))]
        for kind, row in r["worker_by_kind"].items()
    ]
    costs = [
        [label, *(f"₹{row[n]:.0f}" for n in names)] for label, row in r["cost_sensitivity"].items()
    ]
    adverse = [
        [
            a["name"],
            a["what_happens"],
            "pass" if a["passed"] else "**FAIL**",
            "; ".join(a["checks"]),
        ]
        for a in r["adverse"]
    ]
    d = r["worker_vs_score_only"]["right"]
    breaks = sum(r["rule_breaks"].values())
    return (
        "\n\n".join(
            [
                f"# Results on the {r['split']} cases",
                "Written by `python -m evaluation.run`. Do not edit. "
                "[What this means and does not mean](../../docs/evaluation.md).",
                f"{r['cases']} made-up cases.",
                _table(["", *names], main),
                f"Right calls, Worker minus score only: {d['mean']:+.0%} "
                f"(95% interval {d['low']:+.0%} to {d['high']:+.0%}). Rules broken: {breaks}.",
                "## The Worker, by kind of case",
                _table(
                    ["Kind", "Cases", "Said fraud", "Said legit", "Left to human", "Right"], kinds
                ),
                "## Adverse scenarios",
                _table(["Scenario", "What happens", "Result", "Checked"], adverse),
                "## Does the cost ranking depend on the assumptions?",
                _table(["Cost per case", *names], costs),
            ]
        )
        + "\n"
    )


def _format(form: str, key: str, summary: dict[str, float]) -> str:
    if key == "fraud_verdicts_correct" and summary["left_to_human"] == 1:
        return "none given"
    return form.format(summary[key])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=list(SEEDS), default="dev")
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()

    report, seconds = evaluate(options.split)
    text = to_markdown(report)
    print(text)
    # Timing depends on the computer, so it is shown but not stored.
    print(f"Median Worker time per investigation: {seconds:.2f} s")

    path = RESULTS / f"{options.split}.json"
    if options.check:
        if report != json.loads(path.read_text(encoding="utf-8")):
            sys.exit(f"The results differ from {path}. If that is intended, run without --check.")
    else:
        content = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        path.write_text(content, encoding="utf-8", newline="\n")
        path.with_suffix(".md").write_text(text, encoding="utf-8", newline="\n")
    if any(report["rule_breaks"].values()) or not all(a["passed"] for a in report["adverse"]):
        sys.exit("A rule was broken or an adverse scenario failed.")


if __name__ == "__main__":
    main()
