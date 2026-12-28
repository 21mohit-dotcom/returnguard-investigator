"""Score alone against Worker, for the Results screen: uv run python -m evaluation.published

Runs nothing. It takes each version's saved comparison, and adds what trusting ReturnGuard's score
alone would have done on the same cases. Unseen cases come before those a version was built with.
A test checks that the written file still belongs to the saved results.
"""

import json
from pathlib import Path
from typing import Any

import investigator
from evaluation.generate import load
from evaluation.run import RESULTS, score_only
from evaluation.scoring import join, summarise
from investigator.release import Report

FILE = Path(investigator.__file__).parent / "web" / "tested.json"
MEASURES = ("right", "honest_accused", "fraud_value_missed", "human_minutes_per_case")


def published() -> list[dict[str, Any]]:
    """One entry per case set, sets with unseen cases first."""
    sets: dict[str, dict[str, Any]] = {}
    for path in sorted(RESULTS.glob("*-vs-*.json"), key=lambda p: (p.name[:3] == "dev", p.name)):
        report = Report.model_validate_json(path.read_text(encoding="utf-8"))
        name = report.case_set
        if name not in sets:
            cases, truths = load(name)
            alone = summarise(join(cases, truths, score_only(cases)))
            sets[name] = {
                "case_set": name,
                "cases": report.cases,
                "unseen": not name.startswith("dev"),
                "score_only": {m: alone[m] for m in MEASURES},
                "versions": {},
            }
        for measured in (report.champion, report.challenger):
            sets[name]["versions"][measured.version] = {m: getattr(measured, m) for m in MEASURES}
    return list(sets.values())


def main() -> None:
    text = json.dumps(published(), indent=1) + "\n"
    FILE.write_text(text, encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
