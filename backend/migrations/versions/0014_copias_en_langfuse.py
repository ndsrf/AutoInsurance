"""qué llamadas al modelo tienen copia en Langfuse, para poder borrarla"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade() -> None:
    op.add_column(
        "llm_calls",
        sa.Column("copied", sa.Boolean, nullable=False, server_default=sa.false()),
        schema="core",
    )


def downgrade() -> None:
    op.drop_column("llm_calls", "copied", schema="core")
