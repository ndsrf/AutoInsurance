"""alertas"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    at = sa.DateTime(timezone=True)
    op.create_table(
        "alerts",
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("notified_count", sa.Integer(), nullable=False),
        sa.Column("notifications", sa.Integer(), nullable=False),
        sa.Column("acknowledged_by", sa.String()),
        sa.Column("opened_at", at, nullable=False),
        sa.Column("updated_at", at, nullable=False),
        sa.Column("notified_at", at, nullable=False),
        sa.Column("resolved_at", at),
        schema="core",
    )


def downgrade() -> None:
    op.drop_table("alerts", schema="core")
