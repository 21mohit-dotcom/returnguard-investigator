"""versions: champion, challenger, comparisons and judgements

The Worker may add its judgements and read which version is in force. It cannot choose the version,
submit a comparison or change a judgement afterwards.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

WORKER = "investigator_worker"
APP = "investigator_app"


def _created(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "comparisons",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("report", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("submitted_by", sa.String(length=64), nullable=False),
        _created("submitted_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_comparisons")),
    )
    op.create_table(
        "releases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("champion", sa.String(length=48), nullable=False),
        sa.Column("champion_fingerprint", sa.String(length=16), nullable=True),
        sa.Column("challenger", sa.String(length=48), nullable=True),
        sa.Column("comparison_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("changed_by", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        _created("changed_at"),
        sa.ForeignKeyConstraint(
            ["comparison_id"],
            ["comparisons.id"],
            name=op.f("fk_releases_comparison_id_comparisons"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_releases")),
    )
    op.create_table(
        "judgements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("version", sa.String(length=48), nullable=False),
        sa.Column("fingerprint", sa.String(length=16), nullable=False),
        sa.Column("recommendation", sa.String(length=16), nullable=True),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _created("created_at"),
        sa.CheckConstraint("role IN ('champion','challenger')", name=op.f("ck_judgements_role")),
        sa.ForeignKeyConstraint(
            ["case_id"], ["cases.id"], name=op.f("fk_judgements_case_id_cases")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_judgements")),
        sa.UniqueConstraint("case_id", "round", "role", name=op.f("uq_judgements_case_id")),
    )
    op.create_index(op.f("ix_judgements_case_id"), "judgements", ["case_id"], unique=False)

    op.execute(f"GRANT SELECT ON releases, judgements, comparisons TO {WORKER}, {APP}")
    op.execute(f"GRANT INSERT ON judgements TO {WORKER}")
    op.execute(f"GRANT INSERT ON releases, comparisons TO {APP}")
    op.execute(f"GRANT USAGE ON SEQUENCE judgements_id_seq TO {WORKER}")
    op.execute(f"GRANT USAGE ON SEQUENCE releases_id_seq, comparisons_id_seq TO {APP}")
    op.execute(
        "INSERT INTO releases (champion, kind, changed_by, reason) "
        "VALUES ('rules-v1', 'start', 'setup', 'The first version')"
    )


def downgrade() -> None:
    op.drop_table("judgements")
    op.drop_table("releases")
    op.drop_table("comparisons")
