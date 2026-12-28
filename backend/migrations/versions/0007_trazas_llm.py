"""traza de cada llamada al modelo"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    for name in ("error", "trace_uri", "trace_sha256"):
        op.add_column("llm_calls", sa.Column(name, sa.String()), schema="core")


def downgrade() -> None:
    for name in ("error", "trace_uri", "trace_sha256"):
        op.drop_column("llm_calls", name, schema="core")
