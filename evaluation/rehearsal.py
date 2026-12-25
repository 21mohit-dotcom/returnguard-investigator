"""Rehearse a language-model version without a language model:

    uv run python -m evaluation.rehearsal

The answers come from evaluation/stand_in.py, which is NOT a model. So this prints no scores and
saves no results. It checks the machinery: a run that hits a daily limit goes on the next day, no
request is made twice, and a run on saved answers alone gives the same outcomes.
"""

import argparse
import os
import sys
import tempfile
from pathlib import Path

from evaluation.generate import load
from evaluation.run import OutOfAnswersError, Run, run_version
from evaluation.stand_in import StandIn

LABEL = "STAND-IN ANSWERS: no real model was asked, and this says nothing about how good one is."
VERSION = "nemotron-v1"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=int, default=25)
    parser.add_argument("--per-day", type=int, default=15)
    options = parser.parse_args()
    print(LABEL)

    cases = load("dev")[0][: options.cases]
    model = StandIn(options.per_day)
    with tempfile.TemporaryDirectory() as folder:
        os.environ |= {
            "INVESTIGATOR_OPENROUTER_URL": model.url,
            "INVESTIGATOR_OPENROUTER_API_KEY": "stand-in",
            "INVESTIGATOR_LLM_ANSWERS_DIR": folder,
            "INVESTIGATOR_LLM_REQUESTS_PER_MINUTE": "6000",
        }

        def saved() -> int:
            return len(list(Path(folder).rglob("*.json")))

        finished: Run | None = None
        for day in range(1, 30):
            try:
                finished = run_version(VERSION, cases)
            except OutOfAnswersError as error:
                print(f"Day {day}: {saved()} answers saved. {error}")
                model.next_day()
                continue
            print(f"Day {day}: finished {len(cases)} cases with {saved()} answers.")
            break
        if finished is None:
            sys.exit("It never finished.")

        asked = model.total
        os.environ["INVESTIGATOR_LLM_ONLY_SAVED"] = "true"
        again = run_version(VERSION, cases)
        checks = {
            "it took more than one day": day > 1,
            "no request was made twice": asked == saved(),
            "a run on saved answers asks nothing": model.total == asked,
            "and gives the same outcomes": again.outcomes == finished.outcomes,
            "no rule broken": not any(finished.rule_breaks.values()),
        }
    model.close()
    for name, passed in checks.items():
        print(f"  {'pass' if passed else 'FAIL'}  {name}")
    print(LABEL)
    if not all(checks.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
