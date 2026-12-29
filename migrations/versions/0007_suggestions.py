"""suggestions: better versions of itself that the Worker has found

The Worker may add one. It may not change one afterwards, and it still has no right to `releases`,
so it cannot put its own idea on trial or in force. The API can only read them.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

WORKER = "investigator_worker"
APP = "investigator_app"


def upgrade() -> None:
    op.create_table(
        "suggestions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("base", sa.String(length=48), nullable=False),
        sa.Column("base_fingerprint", sa.String(length=16), nullable=False),
        sa.Column("closed_cases", sa.Integer(), nullable=False),
        sa.Column("result", sa.String(length=16), nullable=False),
        sa.Column("lessons", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("detail", postgresql.JSONB(), nullable=False),
        sa.Column(
            "looked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "result IN ('suggested','not_confirmed','nothing_new')",
            name=op.f("ck_suggestions_result"),
        ),
        sa.CheckConstraint(
            "(result = 'suggested') = (lessons IS NOT NULL)",
            name=op.f("ck_suggestions_only_a_suggestion_has_lessons"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suggestions")),
    )
    op.execute(f"GRANT SELECT, INSERT ON suggestions TO {WORKER}")
    op.execute(f"GRANT USAGE ON SEQUENCE suggestions_id_seq TO {WORKER}")
    op.execute(f"GRANT SELECT ON suggestions TO {APP}")


def downgrade() -> None:
    op.drop_table("suggestions")
