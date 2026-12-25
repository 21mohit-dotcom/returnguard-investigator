"""quality checks: a human looks at some of the cases that the Worker cleared alone

The database picks the cases, not the Worker. The Worker may count the checks that are waiting,
because it has to stop when there are too many. It may not see which cases they are about.
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

WORKER = "investigator_worker"
APP = "investigator_app"


def upgrade() -> None:
    op.create_table(
        "quality_checks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("version", sa.String(length=48), nullable=False),
        sa.Column(
            "chosen_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("result", sa.String(length=16), nullable=True),
        sa.Column("checked_by", sa.String(length=64), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "result IN ('agreed','disagreed')", name=op.f("ck_quality_checks_result")
        ),
        sa.ForeignKeyConstraint(
            ["case_id"], ["cases.id"], name=op.f("fk_quality_checks_case_id_cases")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quality_checks")),
        sa.UniqueConstraint("case_id", "round", name=op.f("uq_quality_checks_case_id")),
    )
    op.create_index(op.f("ix_quality_checks_case_id"), "quality_checks", ["case_id"])
    op.execute(f"GRANT SELECT (id, result) ON quality_checks TO {WORKER}")
    op.execute(f"GRANT SELECT, INSERT ON quality_checks TO {APP}")
    op.execute(f"GRANT UPDATE (result, checked_by, checked_at, note) ON quality_checks TO {APP}")
    op.execute(f"GRANT USAGE ON SEQUENCE quality_checks_id_seq TO {APP}")

    # SECURITY DEFINER: it runs with the owner's rights, because the Worker has none on this table.
    op.execute(
        """
        CREATE FUNCTION pick_for_quality_check() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
        DECLARE
            in_force text;
        BEGIN
            IF (SELECT count(*) FROM quality_checks WHERE result IS NULL) >= 10 THEN
                RAISE EXCEPTION 'too many earlier clearances wait for a human check';
            END IF;
            SELECT champion INTO in_force FROM releases ORDER BY id DESC LIMIT 1;
            IF (SELECT count(*) FROM quality_checks WHERE version = in_force) < 10
               OR random() < 0.2 THEN
                INSERT INTO quality_checks (case_id, round, version)
                VALUES (NEW.id, NEW.round, in_force);
            END IF;
            RETURN NULL;
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER pick_for_quality_check AFTER UPDATE ON cases FOR EACH ROW "
        "WHEN (NEW.state = 'auto_cleared' AND OLD.state <> 'auto_cleared') "
        "EXECUTE FUNCTION pick_for_quality_check()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER pick_for_quality_check ON cases")
    op.execute("DROP FUNCTION pick_for_quality_check()")
    op.drop_table("quality_checks")
