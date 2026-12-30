"""Lo que Langfuse necesita antes de arrancar: su base de datos y su bucket, cada uno con un usuario que solo ve lo suyo.

Se puede repetir: lo que ya existe se deja como está.
"""

import json
import logging

import psycopg
from minio.commonconfig import ENABLED, Filter
from minio.credentials import StaticProvider
from minio.lifecycleconfig import Expiration, LifecycleConfig, Rule
from minio.minioadmin import MinioAdmin
from psycopg import sql

from . import config
from .storage import client as minio_client

log = logging.getLogger("aip.langfuse_setup")
NAME = "langfuse"
POLICY = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": ["s3:*"],
            "Resource": [f"arn:aws:s3:::{NAME}", f"arn:aws:s3:::{NAME}/*"],
        }
    ],
}


def setup_database(password: str) -> None:
    url = config.DATABASE_URL.replace("+psycopg", "")
    with psycopg.connect(url, autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [NAME]).fetchone():
            c.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(NAME), sql.Literal(password)
                )
            )
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", [NAME]).fetchone():
            c.execute(sql.SQL("CREATE DATABASE {0} OWNER {0}").format(sql.Identifier(NAME)))


def setup_bucket(password: str) -> None:
    c = minio_client()
    if not c.bucket_exists(NAME):
        c.make_bucket(NAME)
    # Langfuse deja aquí cada envío en bruto y no lo quita al borrar una traza. MinIO no admite menos de un día.
    c.set_bucket_lifecycle(
        NAME,
        LifecycleConfig([Rule(ENABLED, rule_filter=Filter(prefix="otel/"), expiration=Expiration(days=1))]),
    )
    keys = StaticProvider(config.MINIO_ACCESS_KEY, config.MINIO_SECRET_KEY)
    admin = MinioAdmin(endpoint=config.MINIO_ENDPOINT, credentials=keys, secure=False)
    admin.policy_add(NAME, policy=POLICY)
    admin.user_add(NAME, password)
    if NAME not in json.loads(admin.user_info(NAME)).get("policyName", ""):
        admin.policy_set(NAME, user=NAME)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    setup_database(config.env("LANGFUSE_DB_PASSWORD"))
    setup_bucket(config.env("LANGFUSE_S3_PASSWORD"))
    log.info("Base de datos y bucket de Langfuse listos")
