"""auditoría encadenada y sin posibilidad de cambio"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "archive_marks",
        sa.Column("name", sa.String(), primary_key=True),
        sa.Column("position", sa.BigInteger(), nullable=False),
        schema="core",
    )
    op.add_column("audit_log", sa.Column("chain_seq", sa.BigInteger()), schema="core")
    op.add_column("audit_log", sa.Column("hash", sa.String()), schema="core")
    op.create_unique_constraint("uq_audit_log_chain_seq", "audit_log", ["chain_seq"], schema="core")
    op.execute("CREATE SEQUENCE core.audit_chain")
    # La huella cubre la anterior y la fila entera: cambiar, borrar o intercalar una rompe la cadena.
    op.execute("""
        CREATE FUNCTION core.audit_digest(previous text, r core.audit_log) RETURNS text
        LANGUAGE sql STABLE AS $$
            SELECT encode(sha256(convert_to(concat_ws('|', previous, r.chain_seq, r.case_id, r.workflow_id,
                r.actor, r.event, r.details::text, extract(epoch FROM r.at)), 'UTF8')), 'hex')
        $$
    """)
    op.execute("""
        CREATE FUNCTION core.audit_chain_row() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE previous text;
        BEGIN
            -- Hasta el commit: dos filas no pueden encadenarse a la misma.
            PERFORM pg_advisory_xact_lock(hashtext('core.audit_log'));
            SELECT hash INTO previous FROM core.audit_log WHERE chain_seq IS NOT NULL
                ORDER BY chain_seq DESC LIMIT 1;
            NEW.chain_seq := nextval('core.audit_chain');
            NEW.hash := core.audit_digest(coalesce(previous, ''), NEW);
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION core.audit_forbid() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'El registro de auditoría no se modifica ni se borra';
        END $$
    """)
    op.execute(
        "CREATE TRIGGER audit_chain BEFORE INSERT ON core.audit_log "
        "FOR EACH ROW EXECUTE FUNCTION core.audit_chain_row()"
    )
    op.execute(
        "CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON core.audit_log "
        "FOR EACH STATEMENT EXECUTE FUNCTION core.audit_forbid()"
    )


def downgrade() -> None:
    op.drop_table("archive_marks", schema="core")
    op.execute("DROP TRIGGER audit_immutable ON core.audit_log")
    op.execute("DROP TRIGGER audit_chain ON core.audit_log")
    op.execute("DROP FUNCTION core.audit_forbid, core.audit_chain_row, core.audit_digest")
    op.execute("DROP SEQUENCE core.audit_chain")
    op.drop_constraint("uq_audit_log_chain_seq", "audit_log", schema="core")
    op.drop_column("audit_log", "hash", schema="core")
    op.drop_column("audit_log", "chain_seq", schema="core")
