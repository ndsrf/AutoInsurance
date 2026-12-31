"""correcciones a lo que lee la IA y los cambios que salen de ellas"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0016"
down_revision = "0015"


def upgrade() -> None:
    op.create_table(
        "corrections",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("case_id", sa.String, nullable=False),
        sa.Column("source", sa.Integer, nullable=False, server_default="0"),
        *(
            sa.Column(name, sa.String, nullable=False)
            for name in (
                "kind", "broker_id", "field", "label", "agent_id", "config_version", "prompt_version",
                "provider", "model", "document_sha256",
            )
        ),
        sa.Column("rules_version", sa.String),
        sa.Column("cause", sa.String),
        sa.Column("obstacle", sa.String),
        sa.Column("group_id", sa.BigInteger),
        sa.Column("content", postgresql.JSONB, nullable=False),
        sa.Column("by", sa.String, nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("case_id", "field", "source"),
        schema="core",
    )  # fmt: skip
    op.create_index("ix_core_corrections_case_id", "corrections", ["case_id"], schema="core")
    op.create_index("ix_core_corrections_group_id", "corrections", ["group_id"], schema="core")
    op.create_table(
        "learning_groups",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        *(
            sa.Column(name, sa.String, nullable=False)
            for name in ("kind", "field", "label", "agent_id", "title")
        ),
        sa.Column("studied", postgresql.JSONB, nullable=False),
        sa.Column("change", postgresql.JSONB),
        sa.Column("step", postgresql.JSONB),
        *(
            sa.Column(name, sa.String)
            for name in ("problem", "draft", "base", "proposed_by", "dismissed_by", "dismissed_reason")
        ),
        sa.Column("proposed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="core",
    )


def downgrade() -> None:
    op.drop_table("learning_groups", schema="core")
    op.drop_table("corrections", schema="core")
