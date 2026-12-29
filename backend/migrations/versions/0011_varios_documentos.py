"""envíos con varios documentos: canal, trámites propuestos y lo ya repartido"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    empty = sa.text("'[]'::jsonb")
    op.add_column(
        "mails", sa.Column("channel", sa.String(), nullable=False, server_default="EMAIL"), schema="core"
    )
    op.add_column("mails", sa.Column("broker_reference", sa.String()), schema="core")
    op.add_column("mails", sa.Column("kinds", JSONB(), nullable=False, server_default=empty), schema="core")
    op.add_column("mails", sa.Column("parts", JSONB(), nullable=False, server_default=empty), schema="core")


def downgrade() -> None:
    for column in ("parts", "kinds", "broker_reference", "channel"):
        op.drop_column("mails", column, schema="core")
