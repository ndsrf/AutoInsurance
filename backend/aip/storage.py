"""Claim Check: documentos cifrados en MinIO, referenciados por URI + SHA-256."""

import asyncio
import hashlib
import io
import json
from datetime import UTC, datetime, timedelta

from minio import Minio
from minio.commonconfig import COMPLIANCE
from minio.retention import Retention

from . import config
from .contracts import DocType, DocumentRef, Sorting
from .security.crypto import KeyProvider, KmsKeys, seal, unseal

_keys: KeyProvider = KmsKeys()
UNFILED = "sin-expediente-"


class IntegrityError(Exception):
    """El documento almacenado no coincide con el hash que viaja por Temporal."""


def client() -> Minio:
    return Minio(
        config.MINIO_ENDPOINT,
        access_key=config.MINIO_ACCESS_KEY,
        secret_key=config.MINIO_SECRET_KEY,
        secure=False,
    )


async def store_document(
    case_id: str,
    filename: str,
    data: bytes,
    pages: int,
    type: DocType | None = None,
    sorting: Sorting | None = None,
) -> DocumentRef:
    digest = hashlib.sha256(data).hexdigest()
    blob = seal(await _keys.get(case_id, create=True), case_id, data)
    name = f"{case_id}/{digest}.pdf.enc"
    await asyncio.to_thread(client().put_object, config.BUCKET_DOCUMENTS, name, io.BytesIO(blob), len(blob))
    return DocumentRef(
        uri=f"s3://{config.BUCKET_DOCUMENTS}/{name}",
        sha256=digest,
        filename=filename,
        pages=pages,
        type=type,
        sorting=sorting,
    )


async def store_trace(key_id: str, record: dict) -> tuple[str, str]:
    """Lo enviado al modelo y lo que contestó, cifrado con la clave del expediente."""
    return await store_record(key_id, "llm", record)


async def store_record(key_id: str, folder: str, record: dict) -> tuple[str, str]:
    data = json.dumps(record, ensure_ascii=False, sort_keys=True).encode()
    digest = hashlib.sha256(data).hexdigest()
    blob = seal(await _keys.get(key_id, create=True), key_id, data)
    name = f"{key_id}/{folder}/{digest}.json.enc"
    await asyncio.to_thread(client().put_object, config.BUCKET_DOCUMENTS, name, io.BytesIO(blob), len(blob))
    return f"s3://{config.BUCKET_DOCUMENTS}/{name}", digest


def unfiled_key() -> str:
    """Clave de las trazas sin Expediente: una por día, para poder destruirlas por antigüedad."""
    return f"{UNFILED}{datetime.now(UTC).date().isoformat()}"


async def load_document(ref: DocumentRef) -> bytes:
    return await load_sealed(ref.uri, ref.sha256)


async def load_sealed(uri: str, sha256: str) -> bytes:
    bucket, name = uri.removeprefix("s3://").split("/", 1)

    def read() -> bytes:
        r = client().get_object(bucket, name)
        try:
            return r.read()
        finally:
            r.close()
            r.release_conn()

    key_id = name.split("/", 1)[0]
    data = unseal(await _keys.get(key_id, create=False), key_id, await asyncio.to_thread(read))
    if hashlib.sha256(data).hexdigest() != sha256:
        raise IntegrityError(uri)
    return data


async def delete_sealed(uri: str) -> None:
    bucket, name = uri.removeprefix("s3://").split("/", 1)
    await asyncio.to_thread(client().remove_object, bucket, name)


async def archive(name: str, data: bytes) -> None:
    """Escribe en el bucket WORM con Object Lock en modo COMPLIANCE."""
    until = datetime.now(UTC) + timedelta(days=config.WORM_RETENTION_DAYS)
    await asyncio.to_thread(
        client().put_object,
        config.BUCKET_AUDIT,
        name,
        io.BytesIO(data),
        len(data),
        content_type="application/json",
        retention=Retention(COMPLIANCE, until),
    )
