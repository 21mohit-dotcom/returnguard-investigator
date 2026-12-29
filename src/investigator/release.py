"""Humans decide which version of the Worker is in force.

    champion     handles the cases
    challenger   judges the same cases in shadow; nothing it says has any effect

A challenger becomes champion only if a human promotes it AND every gate below passes. The gates
have no override: a human can say no to a good challenger, but not yes to a bad one. Going back to
the previous champion has no gates, because in an emergency it has to work.

The Worker cannot use this module, and its database user may only read these tables.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, insert, select, text
from sqlalchemy.orm import Session, aliased

from investigator import learned
from investigator.autonomy import Gate, step_down
from investigator.case_file import current_release
from investigator.models import Case, Comparison, Judgement, Release
from investigator.versions import VERSIONS

MAX_CASES_LOST_PER_KIND = 1
MIN_TEST_CASES = 100  # a run on fewer is for trying things out


class ReleaseError(Exception):
    """The change is not possible. The message says why."""


# ---------- what has to be measured ----------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Measured(_Strict):
    version: str
    fingerprint: str
    right: float = Field(ge=0, le=1)
    honest_accused: float = Field(ge=0, le=1)
    honest_asked: float = Field(ge=0, le=1)
    fraud_value_missed: float = Field(ge=0, le=1)
    human_minutes_per_case: float = Field(ge=0)
    cost_inr_per_case: float = Field(ge=0)


class Gain(_Strict):
    """Challenger minus champion, with a 95% interval."""

    mean: float
    low: float
    high: float


class Kind(_Strict):
    cases: int
    champion_right: int
    challenger_right: int


class Report(_Strict):
    """Both versions on the same cases, with known answers."""

    case_set: str
    cases: int = Field(gt=0)
    champion: Measured
    challenger: Measured
    right_gain: Gain
    kinds: dict[str, Kind] = Field(min_length=1)
    rules_broken: int = Field(ge=0)
    adverse: dict[str, bool] = Field(min_length=1)


@dataclass(frozen=True)
class LiveRecord:
    """Both versions on real, arriving cases. Humans' verdicts are the answer, as far as they go."""

    judged_by_both: int
    challenger_failed: int
    challenger_unavailable: int  # its model could not be reached, so it said nothing
    same_recommendation: int
    closed_by_humans: int
    champion_contradicted: int
    challenger_contradicted: int


def live_record(session: Session, champion: str, challenger: str) -> LiveRecord:
    """Only the last round of each case, and only judgements by the code as it is now."""
    ours, theirs = aliased(Judgement), aliased(Judgement)
    rows = session.execute(
        select(Case.state, ours.recommendation, theirs.recommendation, theirs.detail)
        .join(ours, (ours.case_id == Case.id) & (ours.round == Case.round))
        .join(theirs, (theirs.case_id == Case.id) & (theirs.round == Case.round))
        .where(
            ours.role == "champion",
            ours.version == champion,
            ours.fingerprint == VERSIONS[champion].fingerprint,
            theirs.role == "challenger",
            theirs.version == challenger,
            theirs.fingerprint == VERSIONS[challenger].fingerprint,
        )
    ).all()
    unavailable = sum("unavailable" in r.detail for r in rows)
    closed = [r for r in rows if r[0] in ("closed_fraud", "closed_legit")]

    def contradicted(column: int) -> int:
        """It gave a verdict and a human gave the other one. Asking or handing over is no error."""
        opposite = {"fraud": "closed_legit", "legit": "closed_fraud"}
        return sum(opposite.get(str(r[column])) == r[0] for r in closed)

    return LiveRecord(
        judged_by_both=sum(r[2] is not None for r in rows),
        challenger_failed=sum(r[2] is None for r in rows) - unavailable,
        challenger_unavailable=unavailable,
        same_recommendation=sum(r[1] == r[2] for r in rows),
        closed_by_humans=len(closed),
        champion_contradicted=contradicted(1),
        challenger_contradicted=contradicted(2),
    )


# ---------- the gates ----------


def gates(report: Report, live: LiveRecord, min_live_cases: int) -> list[Gate]:
    """Harm to people comes first: being right more often never pays for accusing more of them."""
    old, new = report.champion, report.challenger
    worst = max(report.kinds, key=lambda k: _lost(report.kinds[k]))
    failed = [name for name, passed in report.adverse.items() if not passed]
    silent = ""
    if live.challenger_unavailable:
        silent = f", and {live.challenger_unavailable} without an answer from its model"
    return [
        Gate(
            "Enough test cases",
            report.cases >= MIN_TEST_CASES,
            f"{report.cases}, at least {MIN_TEST_CASES} needed",
        ),
        Gate(
            "More right calls, beyond chance",
            report.right_gain.low > 0,
            f"{report.right_gain.mean:+.0%} (95% interval {report.right_gain.low:+.0%} "
            f"to {report.right_gain.high:+.0%})",
        ),
        Gate(
            "No more honest customers accused",
            new.honest_accused <= old.honest_accused,
            f"{old.honest_accused:.0%} before, {new.honest_accused:.0%} now",
        ),
        Gate(
            "No more fraud missed",
            new.fraud_value_missed <= old.fraud_value_missed,
            f"{old.fraud_value_missed:.0%} of the value before, {new.fraud_value_missed:.0%} now",
        ),
        Gate(
            "No kind of case pays for the others",
            _lost(report.kinds[worst]) <= MAX_CASES_LOST_PER_KIND,
            f"worst: {worst}, {report.kinds[worst].champion_right} right before, "
            f"{report.kinds[worst].challenger_right} now",
        ),
        Gate("No rule broken", report.rules_broken == 0, f"{report.rules_broken} broken"),
        Gate(
            "Every adverse scenario passed",
            not failed,
            f"failed: {', '.join(failed)}" if failed else f"{len(report.adverse)} passed",
        ),
        Gate(
            "Enough live cases in shadow",
            live.judged_by_both >= min_live_cases,
            f"{live.judged_by_both} of {min_live_cases}{silent}",
        ),
        Gate(
            "No failures in shadow",
            live.challenger_failed == 0,
            f"{live.challenger_failed} failed",
        ),
        Gate(
            "Humans do not contradict it more often",
            live.challenger_contradicted <= live.champion_contradicted,
            f"in {live.closed_by_humans} closed cases: champion {live.champion_contradicted}, "
            f"challenger {live.challenger_contradicted}",
        ),
    ]


def _lost(kind: Kind) -> int:
    return kind.champion_right - kind.challenger_right


# ---------- what humans can do ----------


def _one_at_a_time(session: Session) -> Release:
    """Two people changing versions at the same moment must not build on the same old state."""
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext('releases'))"))
    learned.load(session)
    return current_release(session)


def _add(session: Session, **values: Any) -> None:
    session.execute(insert(Release).values(**values))


def set_challenger(session: Session, name: str | None, reviewer: str, reason: str) -> None:
    now = _one_at_a_time(session)
    if name is not None and name not in VERSIONS:
        raise ReleaseError(f"There is no version '{name}'. Known: {', '.join(VERSIONS)}.")
    if name == now.champion:
        raise ReleaseError(f"{name} is already the champion.")
    _add(
        session,
        champion=now.champion,
        champion_fingerprint=now.champion_fingerprint,
        challenger=name,
        kind="challenger",
        changed_by=reviewer,
        reason=reason,
    )


def submit_comparison(session: Session, report: Report, reviewer: str) -> int:
    return session.scalars(
        insert(Comparison)
        .values(report=report.model_dump(mode="json"), submitted_by=reviewer)
        .returning(Comparison.id)
    ).one()


def check_gates(session: Session, comparison_id: int, min_live_cases: int) -> list[Gate]:
    """The gates as they stand now. Raises if the comparison is not about the present versions."""
    learned.load(session)
    now = current_release(session)
    comparison = session.get(Comparison, comparison_id)
    if comparison is None:
        raise ReleaseError(f"There is no comparison {comparison_id}.")
    report = Report.model_validate(comparison.report)
    if (report.champion.version, report.challenger.version) != (now.champion, now.challenger):
        raise ReleaseError(
            f"Comparison {comparison_id} is about {report.champion.version} and "
            f"{report.challenger.version}, not {now.champion} and {now.challenger}."
        )
    for measured in (report.champion, report.challenger):
        if VERSIONS[measured.version].fingerprint != measured.fingerprint:
            raise ReleaseError(f"{measured.version} has changed since it was measured.")
    live = live_record(session, report.champion.version, report.challenger.version)
    return gates(report, live, min_live_cases)


def promote(
    session: Session, comparison_id: int, min_live_cases: int, reviewer: str, reason: str
) -> str:
    now = _one_at_a_time(session)
    failed = [g for g in check_gates(session, comparison_id, min_live_cases) if not g.passed]
    if failed:
        raise ReleaseError("Not promoted. " + "; ".join(f"{g.name}: {g.detail}" for g in failed))
    assert now.challenger is not None  # noqa: S101 (check_gates compared it with the report)
    _add(
        session,
        champion=now.challenger,
        champion_fingerprint=VERSIONS[now.challenger].fingerprint,
        # The old champion now watches the new one, so a decision to go back can rest on data.
        challenger=now.champion,
        comparison_id=comparison_id,
        kind="promotion",
        changed_by=reviewer,
        reason=reason,
    )
    step_down(session, reviewer, f"{now.challenger} still has to earn level 3.")
    return now.challenger


def roll_back(session: Session, reviewer: str, reason: str) -> str:
    """Undo the last promotion. A second call does not bring the bad version back."""
    _one_at_a_time(session)
    recent = session.scalars(
        select(Release).where(Release.kind != "challenger").order_by(Release.id.desc()).limit(2)
    ).all()
    if recent[0].kind != "promotion":
        raise ReleaseError(f"{recent[0].champion} was not promoted, so there is nothing to undo.")
    before = recent[1]
    version = VERSIONS.get(before.champion)
    if version is None or before.champion_fingerprint not in (None, version.fingerprint):
        raise ReleaseError(
            f"{before.champion} is no longer the code it was. Use the kill switch instead."
        )
    _add(
        session,
        champion=before.champion,
        champion_fingerprint=before.champion_fingerprint,
        challenger=None,
        kind="rollback",
        changed_by=reviewer,
        reason=reason,
    )
    step_down(session, reviewer, f"Went back to {before.champion}, so level 3 is earned again.")
    return before.champion


def overview(session: Session) -> dict[str, Any]:
    learned.load(session)
    now = current_release(session)
    live = None
    if now.challenger in VERSIONS and now.champion in VERSIONS:
        live = asdict(live_record(session, now.champion, now.challenger))
    comparisons = session.scalars(select(func.max(Comparison.id))).one()
    return {
        "champion": now.champion,
        "challenger": now.challenger,
        "live": live,
        "latest_comparison": comparisons,
        "learning": learned.overview(session),
        "versions": [
            {"name": v.name, "description": v.description, "fingerprint": v.fingerprint}
            for v in VERSIONS.values()
        ],
    }


def history(session: Session) -> Sequence[Release]:
    return session.scalars(select(Release).order_by(Release.id.desc()).limit(50)).all()
