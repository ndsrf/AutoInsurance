"""Codec Server para Temporal Web UI y KMS simulado con crypto-shredding."""

import base64
import hmac
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from google.protobuf import json_format
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from temporalio.api.common.v1 import Payload, Payloads

from .. import config
from ..contracts import Identity, Role
from ..db import Case, DataKey, Session, dump
from ..security.access import can_see
from ..security.codec import EncryptionCodec
from ..security.crypto import KeyDestroyed, key_id_for, seal, unseal
from ..security.identity import SESSION_COOKIE, require, verify_token
from .common import Db, make_app

app: FastAPI = make_app("Codec Server + KMS Mock", "Descifrado autorizado y ciclo de vida de claves.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8233", "http://127.0.0.1:8233"],
    allow_credentials=True,
    allow_methods=["POST", "OPTIONS"],
    allow_headers=["content-type", "x-namespace", "authorization"],
)

# Quién puede ver en claro cada namespace.
NAMESPACE_ROLES: dict[str, set[Role]] = {
    config.NS_PROPERTY: {Role.UNDERWRITER, Role.SENIOR_UNDERWRITER},
    config.NS_LIFE: {Role.UNDERWRITER, Role.SENIOR_UNDERWRITER},
    config.NS_LINES: {Role.UNDERWRITER, Role.SENIOR_UNDERWRITER},
    config.NS_CLAIMS: {Role.CLAIMS},
    config.NS_FINANCE: {Role.FINANCE},
}
SHREDDED = '"[Dato personal borrado: clave destruida por solicitud RGPD]"'


def _master_key() -> bytes:
    path = Path(config.KEYS_DIR) / "kms-master.key"
    if path.exists():
        return path.read_bytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    key = AESGCM.generate_key(256)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key)
    return key


MASTER = _master_key()


async def key_material(s: AsyncSession, key_id: str, create: bool) -> bytes:
    if create:
        wrapped = base64.b64encode(seal(MASTER, key_id, AESGCM.generate_key(256))).decode()
        await s.execute(insert(DataKey).values(key_id=key_id, wrapped=wrapped).on_conflict_do_nothing())
        await s.commit()
    row = await s.get(DataKey, key_id)
    if row is None or row.wrapped is None:
        raise KeyDestroyed(key_id)
    return unseal(MASTER, key_id, base64.b64decode(row.wrapped))


class _DbKeys:
    """El Codec Server lee la clave en cada petición: un borrado se nota al instante."""

    async def get(self, key_id: str, create: bool) -> bytes:
        async with Session() as s:
            return await key_material(s, key_id, create)


async def _authorize(request: Request) -> Identity:
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else None
    token = token or request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(401, "Abre primero el portal en http://localhost:3000")
    ident = await verify_token(token)
    allowed = NAMESPACE_ROLES.get(request.headers.get("x-namespace", ""))
    if allowed is None or not can_see(ident.roles, allowed):
        raise HTTPException(403, f"{ident.sub} no puede ver datos de este namespace")
    return ident


async def _belongs(key_id: str, namespace: str) -> bool:
    """La clave es de un Expediente de ese namespace. El pago comparte la clave del siniestro."""
    async with Session() as s:
        ids = [key_id, f"payout-{key_id}"]
        found = await s.scalar(select(Case.id).where(Case.id.in_(ids), Case.namespace == namespace).limit(1))
    return found is not None


@app.post("/decode", tags=["Codec"])
async def decode(request: Request) -> dict[str, Any]:
    """Protocolo de Remote Codec de Temporal."""
    await _authorize(request)
    namespace = request.headers.get("x-namespace", "")
    body = json_format.ParseDict(await request.json(), Payloads(), ignore_unknown_fields=True)
    for key_id in {
        p.metadata["encryption-key-id"].decode() for p in body.payloads if "encryption-key-id" in p.metadata
    }:
        if not await _belongs(key_id_for(key_id), namespace):
            raise HTTPException(403, f"El dato no pertenece al namespace {namespace}")
    codec = EncryptionCodec(_DbKeys())
    out = []
    for p in body.payloads:
        try:
            out += await codec.decode([p])
        except KeyDestroyed:
            out.append(Payload(metadata={"encoding": b"json/plain"}, data=SHREDDED.encode()))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
    return json_format.MessageToDict(Payloads(payloads=out))


# --- KMS --------------------------------------------------------------------
async def service_token(x_kms_token: Annotated[str, Header()] = "") -> None:
    if not config.KMS_TOKEN or not hmac.compare_digest(x_kms_token, config.KMS_TOKEN):
        raise HTTPException(401, "X-Kms-Token no válido")


class Binding(BaseModel):
    customer_ref: str


@app.post("/kms/keys/{key_id}/material", tags=["KMS"], dependencies=[Depends(service_token)])
async def material(key_id: str, s: Db, create: bool = False) -> dict[str, str]:
    try:
        return {"material": base64.b64encode(await key_material(s, key_id, create)).decode()}
    except KeyDestroyed as e:
        raise HTTPException(410, "Clave destruida o inexistente") from e


@app.post("/kms/keys/{key_id}/bind", tags=["KMS"], dependencies=[Depends(service_token)])
async def bind(key_id: str, body: Binding, s: Db) -> dict[str, str]:
    """Asocia la clave del expediente a su cliente."""
    row = await s.get(DataKey, key_id)
    if row is None:
        raise HTTPException(404, "Clave inexistente")
    row.customer_ref = body.customer_ref
    await s.commit()
    return {"key_id": key_id, "customer_ref": body.customer_ref}


@app.get("/kms/customers/{customer_ref}/keys", tags=["KMS"])
async def customer_keys(
    customer_ref: str, s: Db, _: Identity = Depends(require(Role.GOVERNANCE))
) -> list[dict[str, Any]]:
    rows = await s.scalars(select(DataKey).where(DataKey.customer_ref == customer_ref))
    return [dump(r, "wrapped") for r in rows]


@app.post("/kms/customers/{customer_ref}/shred", tags=["KMS"])
async def shred(customer_ref: str, s: Db, _: Identity = Depends(require(Role.GOVERNANCE))) -> dict[str, Any]:
    """Destruye todas las claves de un cliente. Irreversible."""
    rows = list(
        await s.scalars(
            select(DataKey).where(DataKey.customer_ref == customer_ref, DataKey.destroyed_at.is_(None))
        )
    )
    for r in rows:
        r.wrapped = None
        r.destroyed_at = datetime.now(UTC)
    await s.commit()
    return {"customer_ref": customer_ref, "destroyed": [r.key_id for r in rows]}
