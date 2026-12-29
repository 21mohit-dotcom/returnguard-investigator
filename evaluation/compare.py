"""Compare two versions of the Worker:  uv run python -m evaluation.compare rules-v1 rules-v2

Runs both on the same cases, the champion with the challenger in shadow, and then the adverse
scenarios on the challenger. Saves the report next to the other results, or with --check fails if
it differs from the saved one.

A language model may stop answering halfway, because free requests are used up. Its answers so far
are saved in evaluation/answers: run the same command again later, and it goes on from there.
--cases 10 tries out only the first ten cases, and saves no report.

With `--learned FILE` it also knows the version in that file, which the Worker suggested itself.
Either evaluation.learning wrote the file, or it comes from GET /versions/learned-1/definition.

With `--submit URL` it runs nothing. It sends the saved report to a running system, where a human
can use it to promote the challenger.
"""

import argparse
import json
import os
import sys
from pathlib import Path

import httpx2 as httpx

from evaluation.generate import PAST, SEEDS, load
from evaluation.run import (
    BASELINE,
    RESULTS,
    OutOfAnswersError,
    _table,
    configure,
    run_adverse,
    run_version,
)
from evaluation.scoring import Scored, by_kind, difference, join, summarise
from investigator.learned import Definition, register
from investigator.release import Gain, Kind, LiveRecord, Measured, Report, gates
from investigator.versions import VERSIONS


def compare(split: str, champion: str, challenger: str, first: int | None = None) -> Report:
    cases, truths = load(split)
    cases = cases[:first]
    # A model in shadow would be asked about rounds that it would never have started itself.
    shadow = challenger if VERSIONS[challenger].model is None else None
    # Both get the same past, or a difference would not say anything about the versions.
    learns = any("find_similar_cases" in VERSIONS[v].reads for v in (champion, challenger))
    if learns:
        configure()
        from evaluation.harness import make_past

        make_past(champion, *load(PAST))
    old_run = run_version(champion, cases, shadow, learns)
    new_run = run_version(challenger, cases, with_past=learns)
    old, new = (join(cases, truths, r.outcomes) for r in (old_run, new_run))
    old_kinds, new_kinds = by_kind(old), by_kind(new)
    for name, run in ((champion, old_run), (challenger, new_run)):
        if run.model_use["requests"]:
            print(f"{name} needed: " + ", ".join(f"{v} {k}" for k, v in run.model_use.items()))
    adverse = {"none were run in this try-out": False}
    if not first:
        results = run_adverse(challenger, cases, new_run.outcomes, learns)
        adverse = {a["name"]: a["passed"] for a in results}
    return Report(
        case_set=split,
        cases=len(cases),
        champion=_measured(champion, old),
        challenger=_measured(challenger, new),
        right_gain=Gain(**difference(new, old, lambda s: s.right)),
        kinds={
            kind: Kind(
                cases=row["cases"],
                champion_right=row["right"],
                challenger_right=new_kinds[kind]["right"],
            )
            for kind, row in old_kinds.items()
        },
        rules_broken=sum(new_run.rule_breaks.values()),
        adverse=adverse,
    )


def _measured(version: str, scored: list[Scored]) -> Measured:
    summary = summarise(scored)
    return Measured(
        version=version,
        fingerprint=VERSIONS[version].fingerprint,
        **{k: summary[k] for k in Measured.model_fields if k in summary},
    )


ROWS = {
    "right": ("Right call", "{:.0%}"),
    "honest_accused": ("Honest customers accused", "{:.0%}"),
    "honest_asked": ("Honest customers questioned", "{:.0%}"),
    "fraud_value_missed": ("Fraud value missed", "{:.0%}"),
    "human_minutes_per_case": ("Human minutes per case (assumed)", "{:.1f}"),
    "cost_inr_per_case": ("Assumed cost per case", "₹{:.0f}"),
}


def to_markdown(report: Report) -> str:
    old, new = report.champion, report.challenger
    rows = [
        [title, form.format(getattr(old, key)), form.format(getattr(new, key))]
        for key, (title, form) in ROWS.items()
    ]
    kinds = [
        [name, str(k.cases), str(k.champion_right), str(k.challenger_right)]
        for name, k in sorted(report.kinds.items())
    ]
    # The three gates about live cases can only be answered by a running system.
    measured = gates(report, LiveRecord(0, 0, 0, 0, 0, 0, 0), 0)[:-3]
    checked = [[g.name, "pass" if g.passed else "**FAIL**", g.detail] for g in measured]
    return (
        "\n\n".join(
            [
                f"# {old.version} against {new.version}, {report.case_set} cases",
                "Written by `python -m evaluation.compare`. Do not edit. "
                "[What this means and does not mean](../../docs/versions.md).",
                f"{report.cases} made-up cases.",
                _table(["", f"{old.version} (champion)", f"{new.version} (challenger)"], rows),
                "## The gates",
                _table(["Gate", "Result", "Measured"], checked),
                "Three more gates look at live cases, in the running system.",
                "## Right calls, by kind of case",
                _table(["Kind", "Cases", old.version, new.version], kinds),
            ]
        )
        + "\n"
    )


def load_learned(path: Path) -> None:
    register(Definition.model_validate_json(path.read_text(encoding="utf-8")))


def submit(report: Report, url: str, key: str) -> None:
    reply = httpx.post(
        f"{url.rstrip('/')}/versions/comparisons",
        json=report.model_dump(mode="json"),
        headers={"X-Reviewer-Key": key},
        timeout=30,
    )
    print(reply.raise_for_status().json())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("champion", nargs="?", default=BASELINE)
    parser.add_argument("challenger", nargs="?", default="rules-v2")
    parser.add_argument("--learned", type=Path, metavar="FILE")
    parser.add_argument("--split", choices=list(SEEDS), default="dev")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--cases", type=int, metavar="N", help="try out the first N cases")
    parser.add_argument("--submit", metavar="URL")
    parser.add_argument("--reviewer-key", default="local-reviewer-key")
    options = parser.parse_args()
    if options.learned:
        load_learned(options.learned)
    for version in (options.champion, options.challenger):
        if version not in VERSIONS:
            parser.error(f"There is no version '{version}'. Known: {', '.join(VERSIONS)}.")

    name = f"{options.split}-{options.champion}-vs-{options.challenger}.json"
    path: Path = RESULTS / name
    if options.submit:
        saved = Report.model_validate_json(path.read_text(encoding="utf-8"))
        submit(saved, options.submit, options.reviewer_key)
        return
    if options.cases and not options.split.startswith("dev"):
        parser.error("Trying things out is for the dev cases. A held-out set is run once, whole.")
    if options.check:
        os.environ["INVESTIGATOR_LLM_ONLY_SAVED"] = "true"
    try:
        report = compare(options.split, options.champion, options.challenger, options.cases)
    except OutOfAnswersError as error:
        sys.exit(f"{error}\nThe answers so far are saved. Run the same command again to go on.")
    text = to_markdown(report)
    print(text)
    if options.cases:
        print(f"Only a try-out on {options.cases} cases, without adverse scenarios. Not saved.")
        return
    data = report.model_dump(mode="json")
    if options.check:
        if data != json.loads(path.read_text(encoding="utf-8")):
            sys.exit(f"The results differ from {path}. If that is intended, run without --check.")
        return
    content = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_text(content, encoding="utf-8", newline="\n")
    path.with_suffix(".md").write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
