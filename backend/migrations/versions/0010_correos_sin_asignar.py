"""correos sin asignar, referencia del bróker y referencia interna de la póliza"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    at = sa.DateTime(timezone=True)
    op.create_table(
        "mails",
        sa.Column("id", sa.Integer(), sa.Identity(start=100), primary_key=True),
        sa.Column("broker_id", sa.String(), nullable=False),
        sa.Column("kind", sa.String()),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("candidates", JSONB(), nullable=False),
        sa.Column("attachments", sa.Integer(), nullable=False),
        sa.Column("content_uri", sa.String()),
        sa.Column("content_sha256", sa.String()),
        sa.Column("received_at", at, server_default=sa.func.now(), nullable=False),
        sa.Column("case_id", sa.String()),
        sa.Column("resolved_by", sa.String()),
        sa.Column("resolved_at", at),
        sa.Column("note", sa.String(), nullable=False),
        schema="core",
    )
    op.create_index("ix_core_mails_status", "mails", ["status"], schema="core")
    op.add_column("cases", sa.Column("broker_reference", sa.String()), schema="core")
    # Con un valor por defecto que cambia en cada fila, PostgreSQL numera también las que ya existen.
    op.execute("CREATE SEQUENCE pas.policy_internal_ref START 100001")
    op.execute(
        "ALTER TABLE pas.policies ADD COLUMN internal_ref varchar NOT NULL UNIQUE "
        "DEFAULT 'PAS-' || lpad(nextval('pas.policy_internal_ref')::text, 8, '0')"
    )


def downgrade() -> None:
    op.drop_column("policies", "internal_ref", schema="pas")
    op.execute("DROP SEQUENCE pas.policy_internal_ref")
    op.drop_column("cases", "broker_reference", schema="core")
    op.drop_table("mails", schema="core")
