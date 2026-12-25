"""case vectors: what a case looked like, as numbers, to find similar ones

There is no index on purpose. Postgres compares with every case, which is exact and takes
milliseconds for tens of thousands of them. An approximate index is for millions.
"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

WORKER = "investigator_worker"
APP = "investigator_app"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "case_vectors",
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("vector", Vector(11), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["case_id"], ["cases.id"], name=op.f("fk_case_vectors_case_id_cases")
        ),
        sa.PrimaryKeyConstraint("case_id", name=op.f("pk_case_vectors")),
    )
    # The Worker adds a case once. It cannot change afterwards what a precedent looked like.
    op.execute(f"GRANT SELECT, INSERT ON case_vectors TO {WORKER}")
    op.execute(f"GRANT SELECT ON case_vectors TO {APP}")


def downgrade() -> None:
    op.drop_table("case_vectors")
    op.execute("DROP EXTENSION vector")
