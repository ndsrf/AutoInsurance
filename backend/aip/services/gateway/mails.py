"""Correos sin asignar: una persona dice a qué Expediente pertenece cada uno, abre otro o lo descarta."""

import json
import logging
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...contracts import Channel, Identity, KindCode
from ...db import AuditEvent, Case, Mail, Session, dump
from ...documents.reader import MAX_DOCUMENTS
from ...llm.schemas import is_read
from ...rules.matching import awaited
from ...rules.requests import labels
from ...security.access import CASEWORK, kinds_for
from ...security.crypto import KeyDestroyed
from ...security.identity import require
from ...storage import delete_sealed, load_sealed
from ..common import Db
from .deps import accepts, check_visible, form_of, opens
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
    kinds = {cases[i].kind for i in mail.candidates if i in cases} | set(mail.kinds or [])
    kinds |= {mail.kind} if mail.kind else set()
    return any(opens(ident, k) for k in kinds) if kinds else bool(kinds_for(ident.roles))


def _view(mail: Mail, cases: dict[str, Case], ident: Identity) -> dict[str, Any]:
    found = [cases[i] for i in mail.candidates if i in cases]
    seen = [c for c in found if opens(ident, c.kind)]
    return dump(mail, "candidates", "content_uri", "content_sha256") | {
        "id": mail_key(mail.id),
        "candidates": [
            {
                "id": c.id,
                "kind": c.kind,
                "title": c.title,
                "status": c.status,
                "broker_reference": c.broker_reference,
                "awaiting": labels(form_of(c), awaited(c.status, c.data or {})),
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
    return record["text"], [Attachment.restore(f) for f in record["files"]]


def _placed(mail: Mail) -> dict[int, str]:
    """Documentos que ya están en un Expediente."""
    return {n: part["case_id"] for part in mail.parts or [] for n in part["files"]}


def _may_open(file: Attachment, ident: Identity) -> bool:
    """El cuestionario médico de una solicitud de Life no lo ve quien solo tramita el siniestro que la acompaña."""
    return file.kind is None or opens(ident, file.kind)


@router.get("/{mail_id}")
async def get_mail(mail_id: str, s: Db, ident: Identity = Depends(caseworker)) -> dict[str, Any]:
    mail = await _find(s, mail_id, ident)
    out = _view(mail, await _cases(s, [mail]), ident)
    if not mail.content_uri:
        return out | {"text": None, "files": [], "hidden_files": 0}
    text, files = await _content(mail)
    placed = _placed(mail)
    shown = [
        {
            "number": n,
            "filename": f.filename,
            "pages": f.pages,
            "type": f.type,
            "kind": f.kind,
            "part": f.part,
            "sorting": f.sorting.model_dump(mode="json") if f.sorting else None,
            "case_id": placed.get(n),
        }
        for n, f in enumerate(files)
        if _may_open(f, ident)
    ]
    return out | {"text": text, "files": shown, "hidden_files": len(files) - len(shown)}


@router.get("/{mail_id}/files/{number}.pdf")
async def attachment(mail_id: str, number: int, s: Db, ident: Identity = Depends(caseworker)) -> Response:
    _, files = await _content(await _find(s, mail_id, ident))
    if not 0 <= number < len(files):
        raise HTTPException(404, "El correo no tiene ese adjunto")
    if not _may_open(files[number], ident):
        raise HTTPException(403, "Ese documento es de otra área")
    return Response(files[number].data, media_type="application/pdf")


class Assign(BaseModel):
    case_id: str


class Open(BaseModel):
    kind: KindCode


class SplitPart(BaseModel):
    """Documentos que van juntos: a un Expediente abierto o a uno nuevo de ese tipo."""

    files: list[int]
    case_id: str | None = None
    kind: KindCode | None = None

    @model_validator(mode="after")
    def _one_target(self) -> "SplitPart":
        if bool(self.case_id) == bool(self.kind):
            raise ValueError("Indica un Expediente o el tipo del que hay que abrir")
        return self


class Split(BaseModel):
    parts: list[SplitPart] = Field(min_length=1, max_length=MAX_DOCUMENTS)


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
    """Une el correo entero al Expediente elegido, como una Respuesta del bróker: sus datos los confirma una persona."""
    return (await _distribute(mail_id, ident, case_id=body.case_id))[0]


@router.post("/{mail_id}/open", status_code=202)
async def open_new(mail_id: str, body: Open, ident: Identity = Depends(caseworker)) -> dict[str, Any]:
    """Abre un Expediente nuevo con el correo entero."""
    return (await _distribute(mail_id, ident, kind=body.kind))[0]


@router.post("/{mail_id}/split", status_code=202)
async def split_mail(mail_id: str, body: Split, ident: Identity = Depends(caseworker)) -> dict[str, Any]:
    """Reparte los documentos entre varios Expedientes. Lo que no se reparte sigue en la bandeja."""
    return {"cases": await _distribute(mail_id, ident, body.parts)}


async def _distribute(
    mail_id: str,
    ident: Identity,
    parts: list[SplitPart] | None = None,
    *,
    case_id: str | None = None,
    kind: KindCode | None = None,
) -> list[dict[str, Any]]:
    """Con `case_id` o `kind`, todo lo que queda va junto."""
    for opened in [kind] if parts is None else [p.kind for p in parts]:
        if opened and not (is_read(opened) and opens(ident, opened)):
            raise HTTPException(403, "Tu rol no puede abrir ese tipo de expediente")
        async with Session() as s:
            if opened and not await accepts(s, opened):
                raise HTTPException(422, f"La Compañía no tiene el ramo {opened.capitalize()}")
    results = []
    async with KEYED, Session() as s:
        mail = await _pending(s, mail_id, ident)
        text, files = await _content(mail)
        placed = _placed(mail)
        left = [n for n in range(len(files)) if n not in placed]
        whole = parts is None
        parts = parts or [SplitPart(files=left, case_id=case_id, kind=kind)]
        cases = await _check_parts(s, mail, ident, files, left, parts, whole)
        for part, case in zip(parts, cases, strict=True):
            chosen = [files[n] for n in sorted(part.files, key=lambda n: (files[n].type != "APPLICATION", n))]
            try:
                result = await _place(mail, ident, text, chosen, part, case, whole and not placed)
            except HTTPException as e:
                if not results:
                    raise
                # Lo anterior ya está en su Expediente: se queda anotado y el resto sigue esperando.
                done = ", ".join(r["case_id"] for r in results)
                raise HTTPException(e.status_code, f"Repartido solo en parte ({done}). {e.detail}") from e
            results.append(result)
            mail.parts = [*(mail.parts or []), {"case_id": result["case_id"], "files": part.files}]
            left = [n for n in left if n not in part.files]
            if left:
                mail.status, mail.note = "UNASSIGNED", ""
                mail.kinds = sorted({k for n in left if (k := files[n].kind)})
                await s.commit()
                seen = mail.parts
                mail = await s.get(Mail, mail.id, with_for_update=True, populate_existing=True)
                assert mail
                if mail.parts != seen:
                    raise HTTPException(409, "Otra persona está repartiendo este envío: vuelve a mirarlo")
            else:
                await _settle(s, mail, ident, result["case_id"])
    return results


async def _check_parts(
    s: AsyncSession,
    mail: Mail,
    ident: Identity,
    files: list[Attachment],
    left: list[int],
    parts: list[SplitPart],
    whole: bool,
) -> list[Case | None]:
    """Todo se comprueba antes de mover el primer documento."""
    asked = [n for part in parts for n in part.files]
    if not whole and any(not part.files for part in parts):
        raise HTTPException(422, "Cada Expediente necesita al menos un documento")
    if len(set(asked)) != len(asked) or not set(asked) <= set(left):
        raise HTTPException(409, "Cada documento va a un solo Expediente, y alguno ya está repartido")
    if any(not _may_open(files[n], ident) for n in asked):
        raise HTTPException(403, "El envío trae documentos de otra área: reparte solo los que ves")
    cases: list[Case | None] = []
    for part in parts:
        if part.kind:
            cases.append(None)
            continue
        assert part.case_id
        case = check_visible(await s.get(Case, part.case_id.strip().upper()), ident)
        if case.broker_id != mail.broker_id:
            raise HTTPException(409, f"El Expediente {case.id} es de otro bróker")
        if case.seeded:
            raise HTTPException(409, f"El Expediente {case.id} no admite correos")
        if case.closed_at:
            raise HTTPException(409, f"El Expediente {case.id} ya está cerrado")
        cases.append(case)
    return cases


async def _place(
    mail: Mail,
    ident: Identity,
    text: str,
    files: list[Attachment],
    part: SplitPart,
    case: Case | None,
    whole: bool,
) -> dict[str, Any]:
    key = mail_key(mail.id)
    if case:
        numbers = "" if whole else ":" + "-".join(map(str, sorted(part.files)))
        return await join_mail(
            case,
            # En un reparto el texto puede hablar de otro cliente: no se une a ninguno.
            text if whole else "",
            files,
            key=f"{key}:{case.id}{numbers}",
            event="MAIL_ASSIGNED",
            actor=ident.sub,
            reason=f"Correo {key} asignado a mano",
        )
    assert part.kind
    result = await open_mail(
        part.kind,
        mail.broker_id,
        text if whole else "",
        files,
        channel=Channel(mail.channel or Channel.EMAIL),
        own_reference=mail.broker_reference if whole else None,
    )
    async with Session() as s:
        reason = f"Abierto a mano con el correo {key}"
        s.add(
            AuditEvent(
                case_id=result["case_id"], actor=ident.sub, event="MAIL_ASSIGNED", details={"reason": reason}
            )
        )
        await s.commit()
    return result


@router.post("/{mail_id}/discard")
async def discard(
    mail_id: str, body: Discard, s: Db, ident: Identity = Depends(caseworker)
) -> dict[str, Any]:
    """No es de ningún Expediente. Se conserva, por si hay que recuperarlo."""
    mail = await _pending(s, mail_id, ident)
    if mail.status == "DISCARDED":
        raise HTTPException(409, "El correo ya está descartado")
    if len(mail.kinds or []) > 1:
        _, files = await _content(mail)
        placed = _placed(mail)
        if any(not _may_open(f, ident) for n, f in enumerate(files) if n not in placed):
            raise HTTPException(403, "El envío trae documentos de otra área: no lo puedes descartar entero")
    mail.status, mail.note = "DISCARDED", body.reason.strip()
    mail.resolved_by, mail.resolved_at = ident.sub, datetime.now(UTC)
    details = {"mail": mail_key(mail.id), "reason": mail.note}
    s.add(AuditEvent(actor=ident.sub, event="MAIL_DISCARDED", details=details))
    await s.commit()
    return _view(mail, await _cases(s, [mail]), ident)
