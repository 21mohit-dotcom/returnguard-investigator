"""Versions that the Worker suggests itself.

The Worker looks at the cases that people closed, whenever enough new ones have come in. What it
finds becomes a row in `suggestions`, and from then on a version named `learned-<id>` exists. That
is all the Worker can do. Its database user cannot change a suggestion or put a version on trial or
in force. A person does, through the same gates as for every other version (release.py).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from investigator.assessment import Assessment, Item, Judge
from investigator.case_file import current_limits, current_release
from investigator.lessons import Closed, Lesson, describe, find_lesson, judge_with
from investigator.models import Case, Evidence, Suggestion
from investigator.states import CaseState
from investigator.versions import VERSIONS, Version

MIN_CASES = 100  # closed by people. With fewer there is nothing to learn from, only to guess
MIN_NEW_CASES = 20  # since the last look, or it would find the same again
MAX_CASES = 2000
MAX_LESSONS = 3  # at once, so that a person can still read what changes
OUTCOMES = {CaseState.CLOSED_FRAUD: "fraud", CaseState.CLOSED_LEGIT: "legit"}


class Definition(BaseModel):
    """Everything that makes a learned version. The same definition gives the same fingerprint, so
    it can be tested on another computer and then promoted here."""

    model_config = ConfigDict(extra="forbid")

    name: str
    base: str
    base_fingerprint: str
    lessons: tuple[Lesson, ...]


class UnknownBaseError(Exception):
    pass


def register(definition: Definition) -> Version:
    """Make it one of the VERSIONS. A definition never changes, so doing this again is harmless."""
    base = VERSIONS.get(definition.base)
    if base is None or base.fingerprint != definition.base_fingerprint:
        raise UnknownBaseError(f"{definition.name} builds on another {definition.base}.")
    judge = base.judge
    for lesson in definition.lessons:
        judge = judge_with(lesson, judge)
    count = len(definition.lessons)
    version = Version(
        name=definition.name,
        description=f"{base.name}, with {count} lesson{'s' if count > 1 else ''} that the Worker "
        "learned from closed cases.",
        reads=base.reads,
        judge=judge,
        max_customer_reminders=base.max_customer_reminders,
        made_from=definition.model_dump_json(),
    )
    VERSIONS[version.name] = version
    return version


def definition_of(row: Suggestion) -> Definition:
    return Definition(
        name=f"learned-{row.id}",
        base=row.base,
        base_fingerprint=row.base_fingerprint,
        lessons=tuple(Lesson.model_validate(x) for x in row.lessons or ()),
    )


class NoSuchSuggestionError(Exception):
    pass


def find(session: Session, name: str) -> Definition:
    number = name.removeprefix("learned-")
    row = session.get(Suggestion, int(number)) if number.isdecimal() else None
    if row is None or row.lessons is None:
        raise NoSuchSuggestionError(f"The Worker has not suggested a version '{name}'.")
    return definition_of(row)


def load(session: Session) -> None:
    """Add every suggestion in the database to VERSIONS. Older first, because a learned version can
    build on another one."""
    rows = session.scalars(
        select(Suggestion).where(Suggestion.lessons.is_not(None)).order_by(Suggestion.id)
    )
    for row in rows:
        try:
            register(definition_of(row))
        except UnknownBaseError:
            # Its base was edited or removed. What was measured no longer holds, so it is gone too.
            VERSIONS.pop(f"learned-{row.id}", None)


# ---------- the Worker looks at its own work ----------


@dataclass(frozen=True)
class Seen:
    """A closed case with the evidence the Worker had. Replies are left out, because they came
    after the question: a lesson is about what the records show before anyone is bothered."""

    case_id: int
    outcome: str
    evidence: list[Item]


def closed_cases(session: Session, reads: Sequence[str]) -> list[Seen]:
    """From old to new."""
    cases = session.scalars(
        select(Case)
        .where(Case.state.in_(OUTCOMES))
        .order_by(Case.closed_at.desc(), Case.id.desc())
        .limit(MAX_CASES)
    ).all()
    evidence: dict[int, list[Item]] = {}
    for row in session.scalars(
        select(Evidence)
        .join(Case, (Case.id == Evidence.case_id) & (Case.round == Evidence.round))
        .where(
            Evidence.case_id.in_([c.id for c in cases]), Evidence.source_tool != "customer_reply"
        )
        .order_by(Evidence.id)
    ):
        item = Item(row.id, row.source_tool, row.trust, row.summary, row.payload)
        evidence.setdefault(row.case_id, []).append(item)
    return [
        Seen(case.id, OUTCOMES[CaseState(case.state)], evidence[case.id])
        for case in reversed(cases)
        # Without all reads it is an import, or from a time when the Worker read less than now.
        if {i.source_tool for i in evidence.get(case.id, [])} >= set(reads)
    ]


def judge_again(judge: Judge, cases: Sequence[Seen]) -> list[Closed]:
    """What this judgement makes of each case today."""
    found = []
    for case in cases:
        result = judge(case.evidence, ())
        assert isinstance(result, Assessment)  # noqa: S101 (no model: see look_for_lessons)
        found.append(
            Closed(case.case_id, result.recommendation, case.outcome, describe(case.evidence))
        )
    return found


def look_for_lessons(session: Session) -> int | None:
    """One look. Returns the id of its row, also if the result is "nothing new".

    After each lesson it looks at the cases as the improved version would judge them. One lesson
    alone is often no gain: dropping an accusation only pays once it also knows whom to clear.
    """
    if not current_limits(session).enabled:
        return None
    load(session)
    version = VERSIONS.get(current_release(session).champion)
    if version is None or version.model is not None:
        return None  # judging a thousand old cases again would cost a thousand requests
    closed = session.scalars(select(func.count(Case.id)).where(Case.state.in_(OUTCOMES))).one()
    last = session.scalars(select(Suggestion).order_by(Suggestion.id.desc()).limit(1)).first()
    if closed < MIN_CASES or (
        last is not None
        and last.base_fingerprint == version.fingerprint
        and closed < last.closed_cases + MIN_NEW_CASES
    ):
        return None

    cases, judge = closed_cases(session, version.reads), version.judge
    lessons: list[Lesson] = []
    steps: list[dict[str, Any]] = []
    while True:
        search = find_lesson(judge_again(judge, cases))
        steps.append(
            {"older": search.older, "newer": search.newer, "contradicted": search.contradicted}
        )
        if search.lesson is None:
            break
        lessons.append(search.lesson)
        if len(lessons) == MAX_LESSONS:
            break
        judge = judge_with(search.lesson, judge)

    if lessons and not _known(session, version, lessons):
        result = "suggested"
    else:
        result = "nothing_new" if lessons or not steps[-1]["older"] else "not_confirmed"
    return session.scalars(
        insert(Suggestion)
        .values(
            base=version.name,
            base_fingerprint=version.fingerprint,
            closed_cases=closed,
            result=result,
            lessons=[x.model_dump(mode="json") for x in lessons] if result == "suggested" else None,
            detail={"judged_again": len(cases), "steps": steps},
        )
        .returning(Suggestion.id)
    ).one()


def _known(session: Session, version: Version, lessons: Sequence[Lesson]) -> bool:
    """The same lessons with a few more cases behind them are not a new version."""

    def core(items: Sequence[Lesson]) -> list[tuple[Any, ...]]:
        return [(x.when, x.instead_of, x.say) for x in items]

    rows = session.scalars(
        select(Suggestion).where(
            Suggestion.base_fingerprint == version.fingerprint, Suggestion.lessons.is_not(None)
        )
    )
    return any(core(definition_of(row).lessons) == core(lessons) for row in rows)


# ---------- what people see ----------


def overview(session: Session) -> dict[str, Any]:
    """The last look, and the newest suggestion that still fits the version in force."""
    release = current_release(session)
    last = session.scalars(select(Suggestion).order_by(Suggestion.id.desc()).limit(1)).first()
    newest = session.scalars(
        select(Suggestion)
        .where(Suggestion.lessons.is_not(None), Suggestion.base == release.champion)
        .order_by(Suggestion.id.desc())
        .limit(1)
    ).first()
    suggestion = None
    if newest is not None and f"learned-{newest.id}" in VERSIONS:
        name = f"learned-{newest.id}"
        suggestion = {
            "version": name,
            "base": newest.base,
            "found_at": newest.looked_at,
            "on_trial": release.challenger == name,
            "lessons": [
                {
                    "when": [str(c) for c in lesson.when],
                    "instead_of": lesson.instead_of,
                    "say": lesson.say,
                    "older": lesson.older,
                    "newer": lesson.newer,
                    "examples": step["newer"][:5],
                }
                for lesson, step in zip(
                    definition_of(newest).lessons, newest.detail["steps"], strict=False
                )
            ],
        }
    return {
        "needed": MIN_CASES,
        "closed": session.scalars(
            select(func.count(Case.id)).where(Case.state.in_(OUTCOMES))
        ).one(),
        "last_look": last
        and {
            "at": last.looked_at,
            "result": last.result,
            "cases": last.detail["judged_again"],
            "contradicted": len(last.detail["steps"][-1]["contradicted"]),
        },
        "suggestion": suggestion,
    }
