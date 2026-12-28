"""versión de workflow del expediente"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nula en lo que ya existía: no hay que rellenar nada.
    op.add_column("cases", sa.Column("workflow_version", sa.Integer(), nullable=True), schema="core")


def downgrade() -> None:
    op.drop_column("cases", "workflow_version", schema="core")
