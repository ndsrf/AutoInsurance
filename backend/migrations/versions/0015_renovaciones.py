"""el periodo siguiente de una póliza, desde que se acepta hasta que entra en vigor"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    op.create_table(
        "renewals",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("policy_id", sa.String, sa.ForeignKey("pas.policies.id"), nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("terms", postgresql.JSONB, nullable=False),
        sa.Column("premium", sa.Numeric(14, 2), nullable=False),
        sa.Column("deductible", sa.Numeric(14, 2), nullable=False),
        sa.Column("effective_from", sa.Date, nullable=False),
        sa.Column("effective_to", sa.Date, nullable=False),
        sa.Column("rules_version", sa.String),
        sa.Column("signed_at", sa.DateTime(timezone=True)),
        sa.Column("premium_paid_at", sa.DateTime(timezone=True)),
        sa.Column("source_case", sa.String),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("applied_at", sa.DateTime(timezone=True)),
        sa.Column("previous", postgresql.JSONB),
        schema="pas",
    )
    op.create_index("ix_pas_renewals_policy_id", "renewals", ["policy_id"], schema="pas")


def downgrade() -> None:
    op.drop_table("renewals", schema="pas")
