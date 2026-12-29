"""usuarios que se borran sin perder su rastro"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True)), schema="core")
    op.execute(
        "UPDATE core.users SET title = 'Lo ve todo y gestiona usuarios' "
        "WHERE username = 'super.lectura' AND title = 'Lo ve todo, solo lectura'"
    )


def downgrade() -> None:
    op.drop_column("users", "deleted_at", schema="core")
