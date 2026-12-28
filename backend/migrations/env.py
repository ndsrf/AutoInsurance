"""Migraciones con driver síncrono (psycopg admite ambos modos con la misma URL)."""

from alembic import context
from sqlalchemy import create_engine, text

from aip import config
from aip.db import SCHEMAS, Base


def include(obj, name, type_, reflected, compare_to):
    return type_ != "table" or obj.schema in SCHEMAS


engine = create_engine(config.DATABASE_URL)
with engine.connect() as connection:
    for schema in SCHEMAS:
        connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
    connection.commit()
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_schemas=True,
        include_object=include,
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
