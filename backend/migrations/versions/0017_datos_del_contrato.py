"""recibos, persona asegurada, beneficiarios y cuenta del tomador de cada póliza"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0017"
down_revision = "0016"

TEXTS = ("insured_name", "insured_nif", "beneficiaries")


def upgrade() -> None:
    for table in ("policies", "renewals"):
        for name in TEXTS:
            op.add_column(table, sa.Column(name, sa.String), schema="pas")
        op.add_column(table, sa.Column("iban", postgresql.JSONB), schema="pas")
        op.add_column(table, sa.Column("billing", postgresql.JSONB), schema="pas")
    op.add_column("endorsements", sa.Column("receipt", postgresql.JSONB), schema="pas")


def downgrade() -> None:
    op.drop_column("endorsements", "receipt", schema="pas")
    for table in ("policies", "renewals"):
        for name in ("billing", "iban", *TEXTS):
            op.drop_column(table, name, schema="pas")
