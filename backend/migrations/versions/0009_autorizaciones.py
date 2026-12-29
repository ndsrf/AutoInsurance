"""autorizaciones, reparto y responsables de las reglas"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("available", sa.Boolean(), nullable=False, server_default=sa.true()),
        schema="core",
    )
    op.create_table(
        "underwriting_limits",
        sa.Column("username", sa.String(), sa.ForeignKey("core.users.username"), primary_key=True),
        sa.Column("lob", sa.String(), primary_key=True),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("changed_by", sa.String(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        schema="core",
    )
    op.add_column("cases", sa.Column("assigned_to", sa.String()), schema="core")
    op.create_index("ix_core_cases_assigned_to", "cases", ["assigned_to"], schema="core")
    for table in ("agent_versions", "product_versions"):
        op.add_column(table, sa.Column("responsible", sa.String()), schema="core")
        # Las iniciales las crea el arranque: su responsable es el mismo que en una base de datos nueva.
        op.execute(f"UPDATE core.{table} SET responsible = approved_by WHERE approved_by <> 'bootstrap'")
    op.execute("UPDATE core.agent_versions SET responsible = 'admin.arch' WHERE approved_by = 'bootstrap'")
    op.execute(
        "UPDATE core.product_versions SET responsible = "
        "CASE lob WHEN 'LIFE' THEN 'lucia.vida' ELSE 'carlos.qa' END WHERE approved_by = 'bootstrap'"
    )


def downgrade() -> None:
    for table in ("agent_versions", "product_versions"):
        op.drop_column(table, "responsible", schema="core")
    op.drop_index("ix_core_cases_assigned_to", "cases", schema="core")
    op.drop_column("cases", "assigned_to", schema="core")
    op.drop_table("underwriting_limits", schema="core")
    op.drop_column("users", "available", schema="core")
