"""guardrails: what each database user may do

The Python policy decides first. These rules repeat the most important limits inside Postgres, so
that a bug, a bad tool or a manipulated language model still cannot approve its own proposal,
close a case, raise its own autonomy or rewrite history.
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

WORKER = "investigator_worker"
APP = "investigator_app"
READ_ALL = (
    "events, cases, evidence, claims, actions, approvals, entity_links, worker_settings, traces"
)


def upgrade() -> None:
    op.execute(f"GRANT SELECT ON {READ_ALL} TO {WORKER}, {APP}")
    op.execute(f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {WORKER}, {APP}")

    # The Worker adds findings. It never deletes, and never edits what it has already written.
    op.execute(f"GRANT INSERT ON evidence, claims, actions, traces TO {WORKER}")
    # It can ask for an approval, but has no right to the columns that hold the answer.
    op.execute(f"GRANT INSERT (case_id, action_id) ON approvals TO {WORKER}")
    # It can move a case along, but not change the money at risk or whose case it is.
    op.execute(
        "GRANT UPDATE (state, needs_human_reason, follow_up_at, reminders_sent, closed_at) "
        f"ON cases TO {WORKER}"
    )

    # The API stores events and human decisions. It cannot delete or edit history either.
    op.execute(
        f"GRANT INSERT ON events, cases, evidence, entity_links, worker_settings, traces TO {APP}"
    )
    op.execute(f"GRANT UPDATE (case_id) ON events TO {APP}")
    op.execute(f"GRANT UPDATE ON cases TO {APP}")
    op.execute(f"GRANT UPDATE (decision, decided_by, decided_at, note) ON approvals TO {APP}")

    op.execute(
        f"""
        CREATE FUNCTION guard_worker_case_changes() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            allowed boolean;
        BEGIN
            IF current_user <> '{WORKER}' OR NEW.state = OLD.state THEN
                RETURN NEW;
            END IF;
            IF OLD.state IN ('auto_cleared', 'closed_legit', 'closed_fraud') THEN
                RAISE EXCEPTION 'the Worker cannot reopen a closed case';
            END IF;
            IF NEW.state IN ('closed_legit', 'closed_fraud') THEN
                RAISE EXCEPTION 'only a human can close a case';
            END IF;
            IF NEW.state = 'auto_cleared' THEN
                SELECT enabled AND autonomy_level >= 3 AND NEW.exposure_inr <= auto_clear_max_inr
                INTO allowed FROM worker_settings ORDER BY id DESC LIMIT 1;
                IF allowed IS NOT TRUE THEN
                    RAISE EXCEPTION 'the Worker may not clear this case without approval';
                END IF;
            END IF;
            RETURN NEW;
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER guard_worker_case_changes BEFORE UPDATE ON cases "
        "FOR EACH ROW EXECUTE FUNCTION guard_worker_case_changes()"
    )
    # Without this, the Worker could write "a human approved it" into the trace.
    op.execute(
        f"""
        CREATE FUNCTION guard_worker_traces() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF current_user = '{WORKER}' AND NEW.actor <> 'worker' THEN
                RAISE EXCEPTION 'the Worker can only sign the trace as itself';
            END IF;
            RETURN NEW;
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER guard_worker_traces BEFORE INSERT ON traces "
        "FOR EACH ROW EXECUTE FUNCTION guard_worker_traces()"
    )
    # Start at level 2: the Worker may propose, and a human approves everything.
    op.execute(
        "INSERT INTO worker_settings "
        "(enabled, autonomy_level, auto_clear_max_inr, changed_by, reason) "
        "VALUES (true, 2, 500, 'setup', 'Starting limits')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM worker_settings")
    op.execute("DROP TRIGGER guard_worker_case_changes ON cases")
    op.execute("DROP FUNCTION guard_worker_case_changes()")
    op.execute("DROP TRIGGER guard_worker_traces ON traces")
    op.execute("DROP FUNCTION guard_worker_traces()")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {WORKER}, {APP}")
    op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {WORKER}, {APP}")
