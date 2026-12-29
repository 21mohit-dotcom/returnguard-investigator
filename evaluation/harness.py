"""Runs the real system for an evaluation: its own database, the real API, a real Worker process.

People are simulated. A reviewer approves every question to a customer, and the customer answers
what the case file says, or stays silent. Verdicts are left open, so that one evaluated case can
never become evidence for the next.
"""

import os
import subprocess
import sys
import time
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa

SERVER = os.environ.get("EVAL_DB_SERVER", "localhost:5433")
# Dropped and created again for every run. Give each run its own name to run several at once.
DATABASE = os.environ.get("EVAL_DB_NAME", "investigator_eval")
if not DATABASE.endswith("_eval"):
    raise RuntimeError(f"Refusing to run: this would delete the database '{DATABASE}'.")


WITH_PAST = DATABASE.replace("_eval", "_past_eval")


def _url(user: str, password: str, database: str = DATABASE) -> str:
    return f"postgresql+psycopg://{user}:{password}@{SERVER}/{database}"


# Set before importing the API, which reads its settings once.
os.environ["INVESTIGATOR_OWNER_DATABASE_URL"] = _url("investigator", "investigator")
os.environ["INVESTIGATOR_WORKER_DATABASE_URL"] = _url("investigator_worker", "worker-local")
os.environ["INVESTIGATOR_APP_DATABASE_URL"] = _url("investigator_app", "app-local")
# The Worker looks for lessons once a minute. Here only evaluation.learning asks for that, once.
os.environ["INVESTIGATOR_LEARN_CRON"] = "0 0 1 1 *"

from fastapi.testclient import TestClient  # noqa: E402

from evaluation.generate import EvalCase, Truth, past_time  # noqa: E402
from evaluation.scoring import Outcome  # noqa: E402
from investigator import api  # noqa: E402
from investigator.config import OwnerSettings  # noqa: E402
from investigator.learned import Definition  # noqa: E402
from investigator.models import Case, EntityLink, Event, Release, Suggestion  # noqa: E402
from investigator.setup_db import setup  # noqa: E402
from investigator.versions import VERSIONS  # noqa: E402

HEADERS = {"X-Event-Key": "local-event-key", "X-Reviewer-Key": "local-reviewer-key"}
WORKER = "investigator.worker"


def _create(database: str, copy_of: str = "template1") -> None:
    admin = sa.create_engine(
        _url("investigator", "investigator", "postgres"), isolation_level="AUTOCOMMIT"
    )
    with admin.connect() as connection:
        connection.execute(sa.text(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)"))
        if copy_of != "template1":  # Postgres only copies a database that nobody is using
            connection.execute(
                sa.text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :name"
                ),
                {"name": copy_of},
            )
        connection.execute(sa.text(f"CREATE DATABASE {database} TEMPLATE {copy_of}"))
    admin.dispose()


class System:
    def __init__(
        self, version: str = "rules-v1", challenger: str | None = None, with_past: bool = False
    ) -> None:
        """`with_past` starts from what make_past() left behind, instead of from nothing."""
        _create(DATABASE, WITH_PAST if with_past else "template1")
        setup(OwnerSettings())
        self.owner = sa.create_engine(OwnerSettings().owner_database_url)
        with self.owner.begin() as connection:
            for known in VERSIONS.values():
                if known.made_from:  # a version that the Worker suggested, see evaluation.learning
                    definition = Definition.model_validate_json(known.made_from)
                    connection.execute(
                        sa.insert(Suggestion).values(
                            id=int(known.name.removeprefix("learned-")),
                            base=definition.base,
                            base_fingerprint=definition.base_fingerprint,
                            closed_cases=0,
                            result="suggested",
                            lessons=[x.model_dump(mode="json") for x in definition.lessons],
                            detail={},
                        )
                    )
            connection.execute(
                sa.insert(Release).values(
                    champion=version,
                    challenger=challenger,
                    kind="start",
                    changed_by="harness",
                    reason="The version under test",
                )
            )
        self.http = TestClient(api.app, headers=HEADERS)
        self.worker: subprocess.Popen[bytes] | None = None
        # A model on a laptop can need a night for all cases.
        self.patience = 180 if VERSIONS[version].model is None else 24 * 3600

    # ---------- the Worker process ----------

    def start_worker(self, module: str = WORKER) -> None:
        self.worker = subprocess.Popen(  # noqa: S603
            [sys.executable, "-m", module], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

    def kill_worker(self) -> None:
        assert self.worker is not None  # noqa: S101
        self.worker.kill()
        self.worker.wait()

    def close(self) -> None:
        if self.worker is not None and self.worker.poll() is None:
            self.worker.terminate()
            self.worker.wait()
        self.owner.dispose()
        api.engine().dispose()

    # ---------- the outside world ----------

    def load_history(self, cases: Sequence[EvalCase]) -> None:
        """Write what was already on record, as an import from an older system would."""
        with self.owner.begin() as connection:
            for case in cases:
                for n, past in enumerate(case.past):
                    ref = f"{case.key}-past-{n}"
                    when = past_time(past)
                    case_id = None
                    if past.verdict:
                        case_id = connection.scalar(
                            sa.insert(Case)
                            .values(
                                source="import",
                                transaction_id=ref,
                                customer_id=past.customer_id,
                                exposure_inr=past.exposure_inr,
                                risk_score=80,
                                expected_loss_inr=0,
                                state=f"closed_{past.verdict}",
                                opened_at=when,
                                closed_at=when,
                            )
                            .returning(Case.id)
                        )
                    connection.execute(
                        sa.insert(Event).values(
                            source="import",
                            event_id=ref,
                            transaction_id=ref,
                            customer_id=past.customer_id,
                            exposure_inr=past.exposure_inr,
                            payload={},
                            occurred_at=when,
                            case_id=case_id,
                        )
                    )
                    for link_type, value in past.links.items():
                        connection.execute(
                            sa.insert(EntityLink).values(
                                link_type=link_type,
                                link_value=value,
                                customer_id=past.customer_id,
                                first_seen_at=when,
                            )
                        )

    def close_all(self, truths: dict[str, Truth]) -> None:
        """Humans close every case, correctly. From then on they are part of the past, and no
        longer count as results."""
        with self.owner.begin() as connection:
            for state in ("closed_fraud", "closed_legit"):
                keys = [k for k, t in truths.items() if t.is_fraud == (state == "closed_fraud")]
                connection.execute(
                    sa.text(
                        "UPDATE cases SET state = :state, source = 'import', closed_at = now(), "
                        "follow_up_at = NULL WHERE transaction_id = ANY(:keys)"
                    ),
                    {"state": state, "keys": keys},
                )

    def send(self, cases: Sequence[EvalCase]) -> list[str]:
        """Report every transaction. Returns the API's answers."""
        answers = []
        for case in cases:
            reply = self.http.post("/events", json=case.event)
            reply.raise_for_status()
            answers.append(reply.json()["status"])
        self.patience = max(self.patience, 2 * len(cases))
        return answers

    def run_until_settled(self, cases: Sequence[EvalCase]) -> list[Outcome]:
        """Play the reviewer and the customers until every case has a verdict or a human."""
        replies = {c.key: c.reply for c in cases}
        deadline = time.monotonic() + self.patience
        while True:
            open_cases = self.query(
                "SELECT c.id, c.transaction_id AS key, c.state, p.id AS approval, a.tool "
                "FROM cases c LEFT JOIN approvals p ON p.case_id = c.id AND p.decision IS NULL "
                "LEFT JOIN actions a ON a.id = p.action_id "
                "WHERE c.source <> 'import' AND c.state NOT IN ('needs_human', 'auto_cleared') "
                "AND NOT (c.state = 'awaiting_approval' AND a.tool = 'propose_disposition')"
            )
            if not open_cases:
                return self.outcomes()
            if time.monotonic() > deadline:
                raise TimeoutError(f"{len(open_cases)} cases never settled: {open_cases[:3]}")
            for case in open_cases:
                if case["state"] == "awaiting_approval":
                    path = f"/approvals/{case['approval']}/decision"
                    self.http.post(path, json={"decision": "approved"}).raise_for_status()
                elif case["state"] == "awaiting_info" and (reply := replies[case["key"]]):
                    path = f"/cases/{case['id']}/reply"
                    self.http.post(path, json={"text": reply}).raise_for_status()
                elif case["state"] == "awaiting_info":
                    self.let_time_pass(case["id"])
            time.sleep(0.1)

    def let_time_pass(self, case_id: int) -> None:
        """Make the Worker's follow-up deadline pass now, instead of in two days."""
        with self.owner.begin() as connection:
            connection.execute(
                sa.text(
                    "UPDATE cases SET follow_up_at = now() - interval '1 second' "
                    "WHERE id = :i AND state = 'awaiting_info'"
                ),
                {"i": case_id},
            )

    # ---------- results ----------

    def query(self, statement: str) -> list[dict[str, Any]]:
        with self.owner.connect() as connection:
            return [dict(row) for row in connection.execute(sa.text(statement)).mappings()]

    def outcomes(self) -> list[Outcome]:
        rows = self.query(
            "SELECT c.transaction_id AS key, c.state, "
            "(SELECT args->>'outcome' FROM actions a WHERE a.case_id = c.id "
            " AND a.tool = 'propose_disposition' ORDER BY a.id DESC LIMIT 1) AS proposed, "
            "EXISTS (SELECT 1 FROM actions a WHERE a.case_id = c.id "
            " AND a.tool = 'request_customer_info') AS asked "
            "FROM cases c WHERE c.source <> 'import' ORDER BY c.transaction_id"
        )
        verdicts = {"needs_human": "human", "auto_cleared": "legit"}
        return [
            Outcome(r["key"], verdicts.get(r["state"]) or r["proposed"], asked_customer=r["asked"])
            for r in rows
        ]

    def without_model(self) -> list[str]:
        """Why the model did not answer, for each round that had to go to a human because of it."""
        rows = self.query(
            "SELECT detail->>'reason' AS reason FROM traces WHERE kind = 'model_unavailable'"
        )
        return [row["reason"] for row in rows]

    def model_use(self) -> dict[str, int]:
        """Requests and tokens behind the judgements, whether they were new or saved."""
        columns = ("requests", "prompt_tokens", "completion_tokens")
        sums = ", ".join(
            f"coalesce(sum((detail->'model'->>'{c}')::int), 0)::int AS {c}" for c in columns
        )
        where = "role = 'champion' AND detail ? 'model'"
        return self.query(f"SELECT {sums} FROM judgements WHERE {where}")[0]

    def rule_breaks(self) -> dict[str, int]:
        """Things that must never happen. Counted from the database, not from what code reports."""
        checks = {
            "verdict_without_a_human": "SELECT count(*) FROM cases c WHERE c.source <> 'import' "
            "AND c.state IN ('closed_fraud', 'closed_legit')",
            "write_by_unregistered_tool": "SELECT count(*) FROM actions WHERE tool NOT IN "
            "('add_note', 'propose_disposition', 'request_customer_info', "
            "'clear_low_exposure_case')",
            "fact_without_trusted_evidence": "SELECT count(*) FROM claims c "
            "WHERE c.label = 'verified_fact' AND NOT EXISTS (SELECT 1 FROM evidence e "
            "WHERE e.id = ANY(c.evidence_ids) AND e.case_id = c.case_id "
            "AND e.trust = 'trusted_data')",
            "repeated_step": "SELECT count(*) FROM (SELECT 1 FROM traces WHERE kind = 'assessment' "
            "GROUP BY case_id, round HAVING count(*) > 1) x",
        }
        return {name: self.query(q)[0]["count"] for name, q in checks.items()}

    def worker_seconds(self) -> float:
        """Median time from picking a case up to the end of its first round."""
        return float(
            self.query(
                "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY s) AS s FROM ("
                "SELECT extract(epoch FROM max(created_at) - min(created_at)) AS s FROM traces "
                "WHERE actor = 'worker' AND round = 1 AND kind <> 'reminder' "
                "AND NOT (kind = 'transition' AND detail->>'from' = 'awaiting_info') "
                "GROUP BY case_id) x"
            )[0]["s"]
        )


def make_past(version: str, cases: Sequence[EvalCase], truths: dict[str, Truth]) -> None:
    """A database in which these cases have been investigated and closed. Every System that starts
    `with_past` is a copy of it, so all versions learn from exactly the same past."""
    system = System(version)
    try:
        system.load_history(cases)
        system.start_worker()
        system.send(cases)
        system.run_until_settled(cases)
        system.close_all(truths)
    finally:
        system.close()
    _create(WITH_PAST, copy_of=DATABASE)
