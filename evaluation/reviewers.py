"""What if reviewers are sometimes wrong?  uv run python -m evaluation.reviewers

precedents-v3 learns from cases that people closed, and in the other tests those people never err.
Here some of the past verdicts are wrong. Everything else stays the same: the version, its limits,
and the test cases, which are `final-2` again. Nothing is chosen or tuned with this, so a used-up
set is fine. Writes evaluation/results/reviewers.md. With --check it fails if the result differs.
"""

import argparse
import json
import os
import random
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from evaluation.generate import PAST, Truth, load
from evaluation.run import RESULTS, _table, configure, run_version
from evaluation.scoring import join, summarise

VERSION, SAFE, SPLIT = "precedents-v3", "rings-v1", "final-2"
AT_ONCE = 3
Truths = dict[str, Truth]


def careless(share: float) -> Callable[[Truths], Truths]:
    """This share of all verdicts is wrong, in both directions."""

    def flip(truths: Truths) -> Truths:
        chosen = random.Random(1).sample(sorted(truths), round(share * len(truths)))  # noqa: S311
        return {
            k: replace(t, is_fraud=not t.is_fraud) if k in chosen else t for k, t in truths.items()
        }

    return flip


def lenient(truths: Truths) -> Truths:
    """Half of the fraud is waved through as harmless. Nobody is accused by mistake."""
    fraud = sorted(k for k, t in truths.items() if t.is_fraud)
    chosen = random.Random(1).sample(fraud, len(fraud) // 2)  # noqa: S311
    return {k: replace(t, is_fraud=False) if k in chosen else t for k, t in truths.items()}


REVIEWERS: tuple[tuple[str, Callable[[Truths], Truths]], ...] = (
    ("Always right", careless(0)),
    ("Wrong in 5% of cases", careless(0.05)),
    ("Wrong in 10%", careless(0.10)),
    ("Wrong in 20%", careless(0.20)),
    ("Wave half of the fraud through", lenient),
)


def measure(number: int) -> list[str]:
    configure()
    from evaluation.harness import make_past

    past, truths = load(PAST)
    if number == len(REVIEWERS):
        make_past(SAFE, past, truths)
        return row(f"For comparison: {SAFE}, which does not learn", SAFE)
    name, spoil = REVIEWERS[number]
    make_past(SAFE, past, spoil(truths))
    return row(name, VERSION)


def in_its_own_process(number: int) -> list[str]:
    """With its own databases, so that several can run at once."""
    time.sleep(8 * number if number < AT_ONCE else 0)  # they would clash while creating roles
    command = [sys.executable, "-m", "evaluation.reviewers", "--row", str(number)]
    base = os.environ.get("EVAL_DB_NAME", "investigator_eval").removesuffix("_eval")
    env = os.environ | {"EVAL_DB_NAME": f"{base}_{number}_eval"}
    done = subprocess.run(command, env=env, stdout=subprocess.PIPE, check=True)  # noqa: S603
    result: list[str] = json.loads(done.stdout.splitlines()[-1])
    print(result, flush=True)
    return result


def row(name: str, version: str) -> list[str]:
    cases, truths = load(SPLIT)
    result = summarise(join(cases, truths, run_version(version, cases, with_past=True).outcomes))
    return [
        name,
        f"{result['right']:.0%}",
        f"{result['honest_accused']:.1%}",
        f"{result['honest_asked']:.0%}",
        f"{result['fraud_value_missed']:.1%}",
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--row", type=int, help=argparse.SUPPRESS)
    options = parser.parse_args()
    if options.row is not None:
        print(json.dumps(measure(options.row)))
        return
    with ThreadPoolExecutor(AT_ONCE) as pool:
        rows = list(pool.map(in_its_own_process, range(len(REVIEWERS) + 1)))
    head = ["Reviewers in the past", "Right call", "Honest accused", "Questioned", "Fraud missed"]
    text = (
        f"# When reviewers are wrong: {VERSION} on {SPLIT}\n\n"
        "Written by `python -m evaluation.reviewers`. Do not edit. "
        "[What it means](../../docs/precedents.md#when-reviewers-are-wrong).\n\n"
        + _table(head, rows)
        + "\n"
    )
    print(text)
    path = RESULTS / "reviewers.md"
    if options.check:
        if path.read_text(encoding="utf-8") != text:
            sys.exit(f"The results differ from {path}.")
        return
    path.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
