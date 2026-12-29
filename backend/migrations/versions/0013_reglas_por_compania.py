"""paquetes de reglas de la Compañía, versionados"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013"
down_revision = "0012"

# Lo que ya ha regido no cambia nunca. Lo programado solo puede volver a borrador, sin tocar su contenido.
FROZEN = """
CREATE FUNCTION core.rule_versions_frozen() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Una versión de reglas no se borra';
  END IF;
  IF OLD.approved_at IS NOT NULL AND OLD.effective_at <= now() THEN
    RAISE EXCEPTION 'La versión % ya ha estado en vigor: no se modifica', OLD.version;
  END IF;
  IF OLD.approved_at IS NOT NULL AND (NEW.content, NEW.digest) IS DISTINCT FROM (OLD.content, OLD.digest) THEN
    RAISE EXCEPTION 'La versión % está programada: cancélala antes de cambiarla', OLD.version;
  END IF;
  RETURN NEW;
END $$
"""


def upgrade() -> None:
    op.create_table(
        "rule_versions",
        sa.Column("version", sa.String, primary_key=True),
        sa.Column("number", sa.Integer, nullable=False, unique=True),
        sa.Column("company", sa.String, nullable=False),
        sa.Column("content", JSONB, nullable=False),
        sa.Column("digest", sa.String, nullable=False),
        sa.Column("notes", sa.String, nullable=False, server_default=""),
        sa.Column("origin", JSONB, nullable=False),
        sa.Column("created_by", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("evaluation", JSONB),
        sa.Column("approvals", JSONB, nullable=False, server_default="[]"),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("effective_at", sa.DateTime(timezone=True)),
        sa.Column("responsibles", JSONB, nullable=False, server_default="{}"),
        schema="core",
    )
    op.execute(FROZEN)
    op.execute(
        "CREATE TRIGGER rule_versions_frozen BEFORE UPDATE OR DELETE ON core.rule_versions "
        "FOR EACH ROW EXECUTE FUNCTION core.rule_versions_frozen()"
    )
    op.add_column("cases", sa.Column("rules_version", sa.String), schema="core")
    op.add_column("policies", sa.Column("rules_version", sa.String), schema="pas")


def downgrade() -> None:
    op.drop_column("policies", "rules_version", schema="pas")
    op.drop_column("cases", "rules_version", schema="core")
    op.drop_table("rule_versions", schema="core")
    op.execute("DROP FUNCTION core.rule_versions_frozen()")
