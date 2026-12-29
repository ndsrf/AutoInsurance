"""Correos sin asignar: una persona dice a qué Expediente pertenece cada uno, abre otro o lo descarta."""

import base64
import json
import logging
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...contracts import Identity, Kind
from ...db import AuditEvent, Case, Mail, Session, dump
from ...llm.schemas import SPECS
from ...rules.matching import awaited
from ...rules.requests import labels
from ...security.access import CASEWORK
from ...security.crypto import KeyDestroyed
from ...security.identity import require
from ...storage import delete_sealed, load_sealed
from ..common import Db
from .deps import check_visible, visible_kinds
from .ingest import KEYED, join_mail, open_mail
from .placement import Attachment, mail_key

router = APIRouter(prefix="/mails", tags=["Correos sin asignar"])
caseworker = require(*CASEWORK)
log = logging.getLogger(__name__)


async def _cases(s: AsyncSession, mails: list[Mail]) -> dict[str, Case]:
    ids = {case_id for m in mails for case_id in m.candidates}
    return {c.id: c for c in await s.scalars(select(Case).where(Case.id.in_(ids)))}


def _visible(mail: Mail, cases: dict[str, Case], ident: Identity) -> bool:
    """Lo ve quien puede abrir alguno de sus posibles Expedientes. Si no hay ninguna pista, todos."""
    kinds = {cases[i].kind for i in mail.candidates if i in cases} | ({mail.kind} if mail.kind else set())
    return bool(visible_kinds(ident)) and (not kinds or bool(kinds & set(visible_kinds(ident))))


def _view(mail: Mail, cases: dict[str, Case], ident: Identity) -> dict[str, Any]:
    found = [cases[i] for i in mail.candidates if i in cases]
    seen = [c for c in found if c.kind in visible_kinds(ident)]
    return dump(mail, "candidates", "content_uri", "content_sha256") | {
        "id": mail_key(mail.id),
        "candidates": [
            {
                "id": c.id,
                "kind": c.kind,
                "title": c.title,
                "status": c.status,
                "broker_reference": c.broker_reference,
                "awaiting": labels(c.kind, awaited(c.status, c.data or {})),
                "open": c.closed_at is None,
            }
            for c in seen
        ],
        "hidden_candidates": len(found) - len(seen),
    }


@router.get("")
async def list_mails(
    s: Db, status: Literal["pending", "resolved"] = "pending", ident: Identity = Depends(caseworker)
) -> list[dict[str, Any]]:
    pending = Mail.status == "UNASSIGNED"
    q = select(Mail).where(pending if status == "pending" else ~pending)
    q = q.order_by(Mail.received_at if status == "pending" else Mail.resolved_at.desc()).limit(200)
    mails = list(await s.scalars(q))
    cases = await _cases(s, mails)
    return [_view(m, cases, ident) for m in mails if _visible(m, cases, ident)]


async def _find(s: AsyncSession, mail_id: str, ident: Identity, lock: bool = False) -> Mail:
    number = mail_id.removeprefix("MAIL-")
    mail = await s.get(Mail, int(number), with_for_update=lock) if number.isdecimal() else None
    if mail is None:
        raise HTTPException(404, "Correo inexistente")
    if not _visible(mail, await _cases(s, [mail]), ident):
        raise HTTPException(403, "Tu rol no da acceso a este correo")
    return mail


async def _content(mail: Mail) -> tuple[str, list[Attachment]]:
    if not mail.content_uri or not mail.content_sha256:
        raise HTTPException(410, f"El contenido está en el Expediente {mail.case_id}")
    try:
        record = json.loads(await load_sealed(mail.content_uri, mail.content_sha256))
    except KeyDestroyed as e:
        raise HTTPException(410, "Correo ilegible: la clave del cliente se destruyó") from e
    return record["text"], [(f["filename"], base64.b64decode(f["data"]), f["pages"]) for f in record["files"]]


@router.get("/{mail_id}")
async def get_mail(mail_id: str, s: Db, ident: Identity = Depends(caseworker)) -> dict[str, Any]:
    mail = await _find(s, mail_id, ident)
    out = _view(mail, await _cases(s, [mail]), ident)
    if not mail.content_uri:
        return out | {"text": None, "files": []}
    text, files = await _content(mail)
    return out | {"text": text, "files": [{"filename": name, "pages": n} for name, _, n in files]}


@router.get("/{mail_id}/files/{number}.pdf")
async def attachment(mail_id: str, number: int, s: Db, ident: Identity = Depends(caseworker)) -> Response:
    _, files = await _content(await _find(s, mail_id, ident))
    if not 0 <= number < len(files):
        raise HTTPException(404, "El correo no tiene ese adjunto")
    return Response(files[number][1], media_type="application/pdf")


class Assign(BaseModel):
    case_id: str


class Open(BaseModel):
    kind: Kind


class Discard(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


async def _pending(s: AsyncSession, mail_id: str, ident: Identity) -> Mail:
    """Bloquea el correo: dos personas no pueden asignarlo a la vez. Uno descartado se puede recuperar."""
    mail = await _find(s, mail_id, ident, lock=True)
    if mail.status == "ASSIGNED":
        raise HTTPException(409, f"El correo ya está en el Expediente {mail.case_id}")
    return mail


async def _settle(s: AsyncSession, mail: Mail, ident: Identity, case_id: str) -> None:
    """El contenido ya está en el Expediente, con la clave de su cliente: aquí no queda copia."""
    uri, mail.content_uri = mail.content_uri, None
    mail.status, mail.case_id, mail.note = "ASSIGNED", case_id, ""
    mail.resolved_by, mail.resolved_at = ident.sub, datetime.now(UTC)
    await s.commit()
    try:
        await delete_sealed(uri)
    except Exception:  # el correo ya está asignado: la copia cifrada se queda, pero no se pierde nada
        log.exception("No se ha podido borrar %s", uri)


@router.post("/{mail_id}/assign", status_code=202)
async def assign(mail_id: str, body: Assign, ident: Identity = Depends(caseworker)) -> dict[str, Any]:
    """Une el correo al Expediente elegido, como una Respuesta del bróker: sus datos los confirma una persona."""
    async with KEYED, Session() as s:
        mail = await _pending(s, mail_id, ident)
        case = check_visible(await s.get(Case, body.case_id.strip().upper()), ident)
        if case.broker_id != mail.broker_id:
            raise HTTPException(409, f"El Expediente {case.id} es de otro bróker")
        if case.seeded:
            raise HTTPException(409, f"El Expediente {case.id} no admite correos")
        text, files = await _content(mail)
        result = await join_mail(
            case,
            text,
            files,
            key=f"{mail_key(mail.id)}:{case.id}",
            event="MAIL_ASSIGNED",
            actor=ident.sub,
            reason=f"Correo {mail_key(mail.id)} asignado a mano",
        )
        await _settle(s, mail, ident, case.id)
    return result


@router.post("/{mail_id}/open", status_code=202)
async def open_new(mail_id: str, body: Open, ident: Identity = Depends(caseworker)) -> dict[str, Any]:
    """Abre un Expediente nuevo con el correo."""
    if body.kind not in SPECS or body.kind not in visible_kinds(ident):
        raise HTTPException(403, "Tu rol no puede abrir ese tipo de expediente")
    async with KEYED, Session() as s:
        mail = await _pending(s, mail_id, ident)
        text, files = await _content(mail)
        result = await open_mail(body.kind, mail.broker_id, text, files)
        reason = f"Abierto a mano con el correo {mail_key(mail.id)}"
        s.add(
            AuditEvent(
                case_id=result["case_id"], actor=ident.sub, event="MAIL_ASSIGNED", details={"reason": reason}
            )
        )
        await _settle(s, mail, ident, result["case_id"])
    return result


@router.post("/{mail_id}/discard")
async def discard(
    mail_id: str, body: Discard, s: Db, ident: Identity = Depends(caseworker)
) -> dict[str, Any]:
    """No es de ningún Expediente. Se conserva, por si hay que recuperarlo."""
    mail = await _pending(s, mail_id, ident)
    if mail.status == "DISCARDED":
        raise HTTPException(409, "El correo ya está descartado")
    mail.status, mail.note = "DISCARDED", body.reason.strip()
    mail.resolved_by, mail.resolved_at = ident.sub, datetime.now(UTC)
    details = {"mail": mail_key(mail.id), "reason": mail.note}
    s.add(AuditEvent(actor=ident.sub, event="MAIL_DISCARDED", details=details))
    await s.commit()
    return _view(mail, await _cases(s, [mail]), ident)
