"""bandeja de salida de eventos, lotes EIAC y envíos a las Integraciones"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0018"
down_revision = "0017"

SCHEMA = "interop"


def _now(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _list(name: str) -> sa.Column:
    return sa.Column(name, postgresql.JSONB, nullable=False, server_default="[]")


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    op.create_table(
        "outbox",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("idempotency_key", sa.String, nullable=False, unique=True),
        *(sa.Column(n, sa.String, nullable=False) for n in ("company_id", "broker_id", "event_type")),
        sa.Column("block", sa.String),
        sa.Column("subject", sa.String, nullable=False),
        sa.Column("policy_id", sa.String, index=True),
        sa.Column("case_id", sa.String, index=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", postgresql.JSONB, nullable=False),
        sa.Column("status", sa.String, nullable=False, index=True),
        _list("errors"),
        sa.Column("batch_id", sa.String, index=True),
        sa.Column("fanned_out", sa.Boolean, nullable=False, server_default=sa.false()),
        _now("created_at"),
        schema=SCHEMA,
    )
    op.create_table(
        "eiac_batches",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("company_id", sa.String, nullable=False),
        sa.Column("broker_id", sa.String, nullable=False, index=True),
        sa.Column("block", sa.String, nullable=False),
        sa.Column("day", sa.Date, nullable=False, index=True),
        sa.Column("sequence", sa.Integer, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("movements", sa.Integer, nullable=False),
        _list("errors"),
        sa.Column("content", postgresql.JSONB, nullable=False),
        *(sa.Column(n, sa.String, nullable=False) for n in ("sha256", "path", "run_by")),
        _now("created_at"),
        schema=SCHEMA,
    )
    op.create_table(
        "deliveries",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("connector_id", sa.String, nullable=False),
        sa.Column(
            "outbox_id", sa.BigInteger, sa.ForeignKey(f"{SCHEMA}.outbox.id"), nullable=False, index=True
        ),
        sa.Column("status", sa.String, nullable=False, index=True),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("detail", sa.String),
        sa.Column("reference", sa.String),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=False),
        _now("updated_at"),
        sa.UniqueConstraint("connector_id", "outbox_id"),
        schema=SCHEMA,
    )


def downgrade() -> None:
    for table in ("deliveries", "eiac_batches", "outbox"):
        op.drop_table(table, schema=SCHEMA)
