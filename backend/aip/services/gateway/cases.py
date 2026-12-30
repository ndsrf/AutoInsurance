"""Expedientes: colas, evidencias y decisiones."""

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import func, select

from ... import config, rulebook_store, workflow_versions
from ...contracts import (
    Action,
    Cause,
    ChangeRules,
    DocumentRef,
    Identity,
    OfferRecord,
    ReassignRequest,
    ReviewAck,
    ReviewRequest,
)
from ...db import AuditEvent, Case, LlmCall, Notification, calls_about, dump
from ...documents.reader import InvalidDocument, render_page
from ...llm.client import ProviderError, repeat
from ...rulebook import kind_of
from ...security.access import CASEWORK, STAFF
from ...security.crypto import KeyDestroyed
from ...security.identity import Role, require
from ...storage import load_document, load_sealed
from ..common import Db
from .deps import (
    case_view,
    check_visible,
    fields_of,
    http,
    learn_from,
    require_case_authority,
    rules_now,
    visible,
    workflow_update,
)

router = APIRouter(tags=["Expedientes"])
staff = require(*STAFF)
caseworker = require(*CASEWORK)


@router.get("/me")
async def me(ident: Identity = Depends(staff)) -> dict[str, Any]:
    return ident.model_dump()


@router.get("/lines")
async def lines(s: Db, _: Identity = Depends(staff)) -> list[dict[str, Any]]:
    """Los Ramos que ha habido y cómo se llaman. `active`: la Compañía lo ofrece hoy."""
    now = {x.id for x in (await rules_now(s)).ramos}
    names = {
        x.id: x.nombre
        for row in reversed(await rulebook_store.every(s))
        if row.approved_at
        for x in rulebook_store.package_of(row).ramos
    }
    return [{"kind": kind_of(i), "label": name, "active": i in now} for i, name in names.items()]


@router.get("/cases")
async def list_cases(
    s: Db,
    kind: str | None = None,
    queue: str | None = None,
    status: str | None = None,
    limit: int = 100,
    ident: Identity = Depends(caseworker),
) -> list[dict[str, Any]]:
    """`kind` y `status` admiten varios valores separados por comas."""
    q = select(Case).where(visible(ident))
    if kind:
        q = q.where(Case.kind.in_(kind.split(",")))
    if queue:
        # Cola priorizada: primero lo que antes vence y, a igualdad, la prima mayor.
        q = q.where(Case.queue == queue).order_by(Case.sla_due_at, Case.premium.desc().nulls_last())
    else:
        q = q.order_by(Case.created_at.desc())
    if status:
        q = q.where(Case.status.in_(status.split(",")))
    return [case_view(c) for c in await s.scalars(q.limit(min(limit, 500)))]


@router.get("/cases/{case_id}")
async def get_case(case_id: str, s: Db, ident: Identity = Depends(caseworker)) -> dict[str, Any]:
    case = check_visible(await s.get(Case, case_id), ident)
    out = case_view(case, full=True)
    out["field_specs"] = [
        {
            "name": f.name,
            "label": f.label,
            "type": f.type,
            "critical": f.critical,
            "question": f.question,
            "options": f.options,
        }
        for f in await fields_of(s, case)
    ]
    events = await s.scalars(select(AuditEvent).where(AuditEvent.case_id == case_id).order_by(AuditEvent.id))
    out["audit"] = [dump(e, "dedupe_key", "case_id") for e in events]
    out["llm_calls"] = [
        dump(c)
        for c in await s.scalars(select(LlmCall).where(calls_about(case_id)).order_by(LlmCall.at, LlmCall.id))
    ]
    out["notifications"] = [
        dump(n) for n in await s.scalars(select(Notification).where(Notification.case_id == case_id))
    ]
    return out


@router.get("/cases/{case_id}/llm/{call_id}")
async def llm_trace(
    case_id: str, call_id: int, s: Db, ident: Identity = Depends(require(Role.GOVERNANCE))
) -> dict[str, Any]:
    """Lo que se envió al modelo y lo que contestó. Lo ve Gobierno IA y queda anotado."""
    call = await s.get(LlmCall, call_id)
    if not call or call.workflow_id.split("/")[0] != case_id or not call.trace_uri:
        raise HTTPException(404, "Esa llamada no tiene traza")
    try:
        data = await load_sealed(call.trace_uri, call.trace_sha256)
    except KeyDestroyed as e:
        raise HTTPException(410, "Traza ilegible: la clave del cliente se destruyó") from e
    s.add(AuditEvent(case_id=case_id, actor=ident.sub, event="LLM_TRACE_READ", details={"call": call_id}))
    await s.commit()
    return dump(call) | {"trace": json.loads(data)}


@router.post("/cases/{case_id}/llm/{call_id}/repeat")
async def repeat_call(
    case_id: str, call_id: int, s: Db, ident: Identity = Depends(require(Role.GOVERNANCE))
) -> dict[str, Any]:
    """Reenvía una llamada guardada y compara la respuesta. No cambia el Expediente."""
    recorded = (await llm_trace(case_id, call_id, s, ident))["trace"]
    try:
        answer = await repeat(recorded)
    except ProviderError as e:
        raise HTTPException(409, str(e)) from e
    before, after = recorded["response"], answer.payload
    s.add(
        AuditEvent(
            case_id=case_id,
            actor=ident.sub,
            event="LLM_CALL_REPEATED",
            details={"call": call_id, "same": before == after, "model": answer.model},
        )
    )
    await s.commit()
    return {"same": before == after, "model": answer.model, "recorded": before, "repeated": after}


async def document_of(case: Case, source: int = 0) -> bytes:
    """`source`: 0 es el documento que abrió el Expediente; n, el n-ésimo de las respuestas del bróker."""
    replies = [r["document"] for r in (case.data or {}).get("replies", [])]
    ref = [case.document, *replies][source] if 0 <= source <= len(replies) else None
    if not ref:
        raise HTTPException(404, "Este expediente no tiene ese documento")
    try:
        return await load_document(DocumentRef(**ref))
    except KeyDestroyed as e:
        raise HTTPException(410, "Documento ilegible: la clave del cliente se destruyó") from e


@router.get("/cases/{case_id}/document.pdf")
async def document(case_id: str, s: Db, source: int = 0, ident: Identity = Depends(caseworker)) -> Response:
    data = await document_of(check_visible(await s.get(Case, case_id), ident), source)
    return Response(data, media_type="application/pdf")


@router.get("/cases/{case_id}/pages/{number}.png")
async def page(
    case_id: str,
    number: int,
    s: Db,
    quote: str | None = None,
    source: int = 0,
    ident: Identity = Depends(caseworker),
) -> Response:
    """Página renderizada con la cita del agente resaltada."""
    data = await document_of(check_visible(await s.get(Case, case_id), ident), source)
    try:
        png = await asyncio.to_thread(render_page, data, number, quote)
    except InvalidDocument as e:
        raise HTTPException(404, str(e)) from e
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.post("/cases/{case_id}/decision")
async def decide(
    case_id: str, body: ReviewRequest, s: Db, ident: Identity = Depends(caseworker)
) -> ReviewAck:
    """El workflow valida turno, rol, autorización, 4 ojos y justificación con sus propios datos."""
    case = check_visible(await s.get(Case, case_id), ident)
    await require_case_authority(s, ident, case, approving=body.action == Action.APPROVE)
    return await workflow_update(case, "submit_decision", body, ReviewAck)


@router.post("/cases/{case_id}/offer")
async def record_offer(
    case_id: str, body: OfferRecord, s: Db, ident: Identity = Depends(caseworker)
) -> dict[str, str]:
    """Registra lo que el bróker ha contestado a la Oferta por otra vía, o la retira. No la envía ni cambia su precio."""
    case = check_visible(await s.get(Case, case_id), ident)
    await require_case_authority(s, ident, case)
    return {"id": case_id, "answer": await workflow_update(case, "record_answer", body, str)}


class Corrections(BaseModel):
    fields: dict[str, str]
    cause: Cause | None = None  # por qué: solo lo que la IA leyó mal sirve para aprender


@router.post("/cases/{case_id}/corrections", status_code=202)
async def correct(
    case_id: str, body: Corrections, s: Db, ident: Identity = Depends(caseworker)
) -> dict[str, str]:
    case = check_visible(await s.get(Case, case_id), ident)
    await require_case_authority(s, ident, case)
    specs = await fields_of(s, case)
    await workflow_update(case, "correct_fields", body.fields)
    await learn_from(s, case, specs, body.fields, ident, body.cause)
    return {"status": "recalculando"}


@router.post("/cases/{case_id}/assignee")
async def reassign(
    case_id: str, body: ReassignRequest, s: Db, ident: Identity = Depends(require(Role.SENIOR_UNDERWRITER))
) -> dict[str, str]:
    case = check_visible(await s.get(Case, case_id), ident)
    await require_case_authority(s, ident, case)
    return {"assigned_to": await workflow_update(case, "reassign", body, str)}


@router.post("/cases/{case_id}/rules")
async def change_rules(
    case_id: str,
    body: ChangeRules,
    s: Db,
    ident: Identity = Depends(require(Role.SENIOR_UNDERWRITER, Role.SENIOR_CLAIMS)),
) -> dict[str, str]:
    """Pasa un Expediente abierto a las reglas que rigen hoy. Se recalcula y se anulan las firmas dadas.

    Lo hace el sénior del área. Un pago y un cobro siguen con las suyas hasta el final."""
    case = await s.get(Case, case_id)
    if case is None:
        raise HTTPException(404, "Expediente inexistente")
    await require_case_authority(s, ident, check_visible(case, ident))
    version = await workflow_update(case, "change_rules", body, str)
    return {"id": case_id, "rules_version": version}


@router.get("/workflows/versions")
async def versions(s: Db, _: Identity = Depends(staff)) -> list[dict[str, Any]]:
    """Recuento global: sirve para saber cuándo se puede retirar una versión."""
    rows = await s.execute(
        select(Case.workflow_version, func.count())
        .where(Case.closed_at.is_(None), Case.seeded.is_(False), Case.config_version.is_not(None))
        .group_by(Case.workflow_version)
    )
    counts: dict[int, int] = {}
    for recorded, total in rows:
        number = workflow_versions.of_case(recorded, "fijada", seeded=False)
        counts[number] = counts.get(number, 0) + total
    return workflow_versions.summary(counts)


@router.get("/pas/policies")
async def policies(_: Identity = Depends(caseworker)) -> list[dict[str, Any]]:
    return await http("GET", f"{config.PAS_URL}/policies")
