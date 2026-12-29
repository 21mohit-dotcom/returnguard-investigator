"""Let the Worker learn from its own cases:  uv run python -m evaluation.learning rules-v2

1. The version works through 360 made-up cases, and people close all of them, correctly.
2. The Worker looks for lessons, with the same code and the same database rights as when it runs.

Writes the suggested version to evaluation/learned/<version>.json, and what happened to
evaluation/results/learned-by-<version>.md. With --check it fails if the result differs. This does
not say whether the new version is better: that is for evaluation.compare, on other cases.
"""

import argparse
import json
import sys
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.orm import Session

from evaluation.generate import EXPERIENCE, load
from evaluation.run import RESULTS, _table, configure
from investigator.learned import Definition

LEARNED = Path(__file__).parent / "learned"


def learn(version: str) -> tuple[Definition | None, list[list[str]]]:
    configure()
    from evaluation.harness import System, _url
    from investigator import learned

    cases, truths = load(EXPERIENCE)
    system = System(version)
    worker = sa.create_engine(_url("investigator_worker", "worker-local"))
    try:
        system.load_history(cases)
        system.start_worker()
        system.send(cases)
        system.run_until_settled(cases)
        system.close_all(truths)
        with Session(worker) as session, session.begin():
            number = learned.look_for_lessons(session)
        look = system.query(f"SELECT * FROM suggestions WHERE id = {number}")[0]
        found = None
        if look["result"] == "suggested":
            with Session(worker) as session:
                found = learned.find(session, f"learned-{number}")
    finally:
        worker.dispose()
        system.close()
    rows = [
        [
            f"{lesson.instead_of} → {lesson.say}".replace("_", " "),
            str(lesson),
            str(lesson.older),
            str(lesson.newer),
        ]
        for lesson in (found.lessons if found else ())
    ]
    last = look["detail"]["steps"][-1]
    if last["contradicted"]:
        idea = f"The next idea fitted {len(last['older'])} older cases, but not the newer ones"
        rows.append(
            ["dropped", idea, str(len(last["older"])), f"{len(last['contradicted'])} wrong"]
        )
    elif not rows:
        rows.append(["none", "Nothing found that holds without a contradiction", "", ""])
    return found, rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    definition, rows = learn(options.version)
    head = ["Change", "When", "Older cases behind it", "Newer cases that confirm it"]
    text = (
        f"# What {options.version} learned from {len(load(EXPERIENCE)[0])} closed cases\n\n"
        "Written by `python -m evaluation.learning`. Do not edit. "
        "[How it learns](../../docs/learning.md).\n\n" + _table(head, rows) + "\n"
    )
    print(text)
    results = {RESULTS / f"learned-by-{options.version}.md": text}
    if definition is not None:
        content = json.dumps(definition.model_dump(mode="json"), indent=2, ensure_ascii=False)
        results[LEARNED / f"{options.version}.json"] = content + "\n"
    for path, new in results.items():
        if options.check:
            if path.read_text(encoding="utf-8") != new:
                sys.exit(f"The results differ from {path}.")
        else:
            path.parent.mkdir(exist_ok=True)
            path.write_text(new, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
