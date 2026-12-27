"""requested returns: which ReturnGuard returns a reviewer asked the Worker to investigate next

Only the API writes here. The Worker has no use for it, so it gets no right to it.
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

APP = "investigator_app"


def upgrade() -> None:
    op.create_table(
        "requested_returns",
        sa.Column("return_id", sa.String(length=64), nullable=False),
        sa.Column("requested_by", sa.String(length=64), nullable=False),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("problem", sa.String(length=16), nullable=True),
        sa.CheckConstraint(
            "problem IN ('not_held','low_score')", name=op.f("ck_requested_returns_problem")
        ),
        sa.PrimaryKeyConstraint("return_id", name=op.f("pk_requested_returns")),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON requested_returns TO {APP}")


def downgrade() -> None:
    op.drop_table("requested_returns")
