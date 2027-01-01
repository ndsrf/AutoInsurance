"""Interoperabilidad: lotes EIAC, registros CDR y traductores de la Compañía (ADR 030)."""

import hashlib
import json
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ...contracts import Channel, Identity, Role
from ...db import Case, Delivery, EiacBatch, Endorsement, OutboxEvent, Policy, Renewal
from ...interop import batch as eiac_batch
from ...interop import outbox
from ...interop.adapters import cdr
from ...interop.adapters.eiac import ZONE
from ...interop.adapters.remote_http import IntegrationError, RemoteHttpTranslator
from ...interop.canonical.catalogs import Block, ClaimStatus
from ...interop.canonical.events import EVENTS, CloudEvent
from ...interop.canonical.models import (
    ENTITIES,
    Claim,
    ClaimPayment,
    Quote,
    Receipt,
    Submission,
)
from ...interop.canonical.models import Endorsement as CdrEndorsement
from ...interop.canonical.models import Policy as CdrPolicy
from ...interop.canonical.models import Renewal as CdrRenewal
from ...interop.ports import TranslationError
from ...lines import is_line, kind
from ...rulebook import Integration
from ...security.access import CASEWORK, OPS, SCREENS, SENIORS, STAFF, can_see
from ...security.identity import require
from ..common import Db
from .deps import check_visible, opens, rules_now
from .ingest import Key, acting_broker, submit, validate_structured

router = APIRouter(prefix="/interop", tags=["Interoperabilidad"])
webhooks = APIRouter(tags=["Interoperabilidad"])
viewer = require(*SCREENS["/integrations"])
# Los lotes llevan datos de clientes: Gobierno IA ve los conectores, no lo que pasa por ellos.
caseworker = require(*CASEWORK)
senior = require(*SENIORS)
RECENT = 200


def _blocks(ident: Identity) -> list[str]:
    """Los siniestros, solo quien puede abrirlos."""
    return [b for b in Block if b != Block.CLAIMS or can_see(ident.roles, OPS)]


def _batch(b: EiacBatch) -> dict[str, Any]:
    return {
        "id": b.id,
        "company": b.company_id,
        "broker": b.broker_id,
        "block": b.block,
        "date": b.day,
        "sequence": b.sequence,
        "movements": b.movements,
        "status": b.status,
        "errors": len(b.errors),
        "run_by": b.run_by,
        "created_at": b.created_at,
    }


# --- EIAC ----------------------------------------------------------------------------------------------------------
@router.get("/eiac/batches")
async def batches(
    s: Db,
    ident: Identity = Depends(caseworker),
    day: Annotated[date | None, Query(alias="date")] = None,
    broker: str | None = None,
    block: Block | None = None,
    status: str | None = None,
    subject: str | None = None,
) -> dict[str, Any]:
    """Los lotes, del más reciente al más antiguo, y lo que queda por exportar.

    `subject`: solo los que llevan algo de esa póliza o ese Expediente."""
    seen = _blocks(ident)
    found = select(EiacBatch).where(EiacBatch.block.in_(seen))
    for column, value in (
        (EiacBatch.day, day),
        (EiacBatch.broker_id, broker),
        (EiacBatch.block, block),
        (EiacBatch.status, status),
    ):
        if value is not None:
            found = found.where(column == value)
    if subject:
        about = select(OutboxEvent.batch_id).where(
            (OutboxEvent.policy_id == subject) | (OutboxEvent.case_id == subject)
        )
        found = found.where(EiacBatch.id.in_(about))
    rows = await s.scalars(found.order_by(EiacBatch.created_at.desc(), EiacBatch.id.desc()).limit(RECENT))
    counted = await s.execute(
        select(OutboxEvent.status, OutboxEvent.block, func.count())
        .where(OutboxEvent.block.in_(seen), OutboxEvent.status.in_([outbox.PENDING, outbox.REJECTED]))
        .group_by(OutboxEvent.status, OutboxEvent.block)
    )
    left = {outbox.PENDING: dict.fromkeys(seen, 0), outbox.REJECTED: dict.fromkeys(seen, 0)}
    for state, name, n in counted:
        left[state][name] = n
    package = await rules_now(s)
    return {
        "configured": bool(package.integraciones and package.integraciones.eiac),
        "pending": left[outbox.PENDING],
        "rejected": left[outbox.REJECTED],
        "batches": [_batch(b) for b in rows],
    }


@router.get("/eiac/batches/{batch_id}")
async def batch_detail(batch_id: str, s: Db, ident: Identity = Depends(caseworker)) -> dict[str, Any]:
    """El informe de validación, los movimientos y el XML tal como se entregó."""
    found = await s.get(EiacBatch, batch_id)
    if found is None:
        raise HTTPException(404, "Lote inexistente")
    if found.block not in _blocks(ident):
        raise HTTPException(403, "Tu rol no da acceso a los siniestros")
    rows = await s.scalars(
        select(OutboxEvent).where(OutboxEvent.batch_id == batch_id).order_by(OutboxEvent.id)
    )
    return {
        **_batch(found),
        "errors": found.errors,
        "path": found.path,
        "sha256": found.sha256,
        "xml": (found.content or {}).get("xml", ""),
        "events": [
            {"type": r.event_type, "subject": r.subject, "policy_id": r.policy_id, "at": r.occurred_at}
            for r in rows
        ],
    }


class RunRequest(BaseModel):
    day: date | None = Field(default=None, alias="date")  # sin ella, hoy
    retry_rejected: bool = False


@router.post("/eiac/batches/run")
async def run_batch(body: RunRequest, ident: Identity = Depends(senior)) -> dict[str, Any]:
    """Exporta ahora lo pendiente hasta ese día, sin esperar a la noche. Repetirlo no duplica nada."""
    today = datetime.now(ZONE).date()
    day = body.day or today
    if day > today:
        raise HTTPException(422, "Ese día todavía no ha llegado")
    try:
        made = await eiac_batch.run_daily_eiac_batch(day, run_by=ident.sub, retry=body.retry_rejected)
    except eiac_batch.NotConfigured as e:
        raise HTTPException(409, str(e)) from e
    return {"date": day, "batches": [_batch(b) for b in made if b.block in _blocks(ident)]}


# --- CDR -----------------------------------------------------------------------------------------------------------
AnyEntity = Submission | Quote | CdrPolicy | CdrEndorsement | CdrRenewal | Receipt | Claim | ClaimPayment


class Record(BaseModel):
    entity: str
    data: AnyEntity


class Records(BaseModel):
    id: str
    records: list[Record]


@router.get("/cdr/cases/{case_id}", response_model=Records, response_model_exclude_none=True)
async def case_records(case_id: str, s: Db, ident: Identity = Depends(caseworker)) -> Any:
    """Un Expediente o una póliza, en CDR. Se calcula ahora: no es lo que se envió en su día."""
    try:
        if case := await s.get(Case, case_id):
            found = await _of_case(s, check_visible(case, ident), ident)
        elif policy := await s.get(Policy, case_id):
            found = await _of_policy(s, policy, ident)
        else:
            raise HTTPException(404, "No hay ningún Expediente ni póliza con esa referencia")
    except ValueError as e:
        why = cdr.problems_of(e) if hasattr(e, "errors") else ["le faltan datos"]
        raise HTTPException(422, [f"Todavía no se puede expresar en CDR: {x}" for x in why]) from e
    return {"id": case_id, "records": [{"entity": type(x).__name__, "data": x} for x in found]}


async def _of_policy(s: Db, policy: Policy, ident: Identity) -> list[Any]:
    ctx, today = await outbox.context(s), date.today()
    row = await outbox.policy_row(s, policy)
    out: list[Any] = [cdr.policy_to_cdr(row, ctx, today)]
    changes = list(
        await s.scalars(
            select(Endorsement).where(Endorsement.policy_id == policy.id, Endorsement.signed_at.is_not(None))
        )
    )
    renewals = list(
        await s.scalars(select(Renewal).where(Renewal.policy_id == policy.id, Renewal.signed_at.is_not(None)))
    )
    out += [cdr.endorsement_to_cdr(outbox.columns(e), row, ctx, today) for e in changes]
    out += [cdr.renewal_to_cdr(outbox.columns(r), row, ctx, today) for r in renewals]
    period = await outbox.period_of(s, policy)
    charged = [period, *changes, *(r for r in renewals if r is not period)]
    out += [r for x in charged for r in outbox.receipts(x, row, ctx)]
    if opens(ident, "CLAIM"):
        claims = await s.scalars(select(Case).where(Case.kind == "CLAIM", Case.policy_id == policy.id))
        for c in claims:
            out += await _of_claim(s, c)
    return out


async def _of_claim(s: Db, case: Case) -> list[Any]:
    ctx, at = await outbox.context(s), case.updated_at or datetime.now(UTC)
    status = {
        "PAID": ClaimStatus.PAID,
        "REJECTED": ClaimStatus.REJECTED,
        "PAYMENT_PENDING": ClaimStatus.APPROVED,
    }
    found = await outbox.claim_of(s, case, status.get(case.status, ClaimStatus.OPEN), at, ctx)
    return [found[1]()] if found else []


async def _of_case(s: Db, case: Case, ident: Identity) -> list[Any]:
    if (case.data or {}).get("shredded"):
        raise HTTPException(410, "El contenido de este Expediente se ha borrado")
    if case.kind in ("CLAIM", "PAYOUT"):
        claim = case if case.kind == "CLAIM" else await s.get(Case, case.id.removeprefix("payout-"))
        return await _of_claim(s, claim) if claim else []
    out = await outbox.of_submission(s, case) if is_line(case.kind) else []
    policy_id = (case.policy_id or "").split("-R")[0]
    if policy := await s.get(Policy, policy_id):
        out += await _of_policy(s, policy, ident)
    return out


class Candidate(BaseModel):
    entity: str  # una entidad del CDR, o «CloudEvent»
    data: dict[str, Any]


@router.post("/cdr/validate")
async def validate(body: Candidate, _: Identity = Depends(require(Role.BROKER, *STAFF))) -> dict[str, Any]:
    """Si un JSON cumple el CDR. No guarda nada, y los errores no repiten los valores."""
    try:
        if body.entity == "CloudEvent":
            cdr.validate_event(body.data)
        else:
            cdr.validate(body.entity, body.data)
    except TranslationError as e:
        return {"valid": False, "errors": e.problems}
    return {"valid": True, "errors": []}


@router.get("/cdr/schemas/{entity}")
async def entity_schema(entity: str, _: Identity = Depends(require(Role.BROKER, *STAFF))) -> dict[str, Any]:
    """El JSON Schema de una entidad del CDR, o de «CloudEvent»."""
    if model := {**ENTITIES, "CloudEvent": CloudEvent}.get(entity):
        return model.model_json_schema()
    raise HTTPException(404, f"Hay {', '.join(ENTITIES)} y CloudEvent")


# --- Conectores ------------------------------------------------------------------------------------------------------
@router.get("/connectors")
async def connectors(s: Db, _: Identity = Depends(viewer)) -> dict[str, Any]:
    """Los traductores de la Compañía y cómo han ido sus últimos envíos. Sin contenido."""
    package = await rules_now(s)
    section = package.integraciones
    counted = await s.execute(
        select(Delivery.connector_id, Delivery.status, func.count()).group_by(
            Delivery.connector_id, Delivery.status
        )
    )
    counts: dict[str, dict[str, int]] = {}
    for connector, state, n in counted:
        counts.setdefault(connector, {})[state] = n
    out = []
    for i in section.lista if section else []:
        last = await s.execute(
            select(Delivery, OutboxEvent)
            .join(OutboxEvent, OutboxEvent.id == Delivery.outbox_id)
            .where(Delivery.connector_id == i.id)
            .order_by(Delivery.updated_at.desc(), Delivery.id.desc())
            .limit(10)
        )
        recent = [
            {
                "id": d.id,
                "event": e.event_type,
                "subject": e.subject,
                "status": d.status,
                "attempts": d.attempts,
                "detail": d.detail,
                "reference": d.reference,
                "at": d.updated_at,
                "next_at": d.next_at if d.status == "PENDING" else None,
            }
            for d, e in last
        ]
        out.append(
            {**_connector(i), "counts": counts.get(i.id, {}), "state": _state(recent), "recent": recent}
        )
    return {
        "company": package.compania,
        "company_name": package.nombre,
        "eiac": section.eiac.model_dump() if section and section.eiac else None,
        "events": list(EVENTS),
        "connectors": out,
    }


def _connector(i: Integration) -> dict[str, Any]:
    return i.model_dump(include={"id", "nombre", "descripcion", "direccion", "url", "eventos", "brokers"})


def _state(recent: list[dict[str, Any]]) -> str:
    """`FAILING`: el último envío no ha salido bien."""
    tried = [d for d in recent if d["attempts"]]
    if not tried:
        return "UNUSED"
    return "OK" if tried[0]["status"] == "ACCEPTED" else "FAILING"


@router.post("/deliveries/{delivery_id}/retry")
async def retry_delivery(
    delivery_id: int, s: Db, _: Identity = Depends(require(*SENIORS, Role.GOVERNANCE))
) -> dict[str, Any]:
    """Vuelve a poner en cola un envío rechazado, con la misma Clave de idempotencia."""
    d = await s.get(Delivery, delivery_id, with_for_update=True)
    if d is None:
        raise HTTPException(404, "Envío inexistente")
    if d.status != "REJECTED":
        raise HTTPException(409, "Solo se repite un envío rechazado")
    d.status, d.attempts, d.next_at = "PENDING", 0, datetime.now(UTC)
    await s.commit()
    return {"id": d.id, "status": d.status}


@router.post("/inbound/{connector}", status_code=202)
async def inbound(
    connector: str,
    s: Db,
    payload: Annotated[dict[str, Any], Body()],
    broker_id: str | None = None,
    key: Key = None,
    ident: Identity = Depends(require(Role.BROKER, *CASEWORK)),
) -> dict[str, Any]:
    """Una solicitud en el formato de un bróker. La traduce su Integración y entra como cualquier envío estructurado.

    De quién es lo dice la sesión, no el documento."""
    package, broker = await rules_now(s), acting_broker(ident, broker_id)
    i = package.integration(connector)
    if i is None or not i.inbound or broker not in (i.brokers or [broker]):
        raise HTTPException(404, "No hay ninguna Integración de entrada con ese id para este bróker")
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    try:
        found = await RemoteHttpTranslator(i).to_cdr(payload, key=f"{broker}:{key or digest}")
        line = package.line(found.line.id)
        if line is None:
            raise TranslationError([f"line.id: no hay ningún ramo «{found.line.id}»"])
        data = cdr.submission_from_cdr(found, line.suma.campo)
    except TranslationError as e:
        raise HTTPException(422, e.problems) from e
    except IntegrationError as e:
        refused = e.status == 422
        raise HTTPException(422 if refused else 503, f"La Integración {i.nombre} {e}") from e
    code = kind(line.id)
    return await submit(
        channel=Channel.API_JSON,
        broker_id=broker,
        kind=code,
        structured=await validate_structured(code, data),
        key=key,
        own_reference=found.broker.reference,
    )


@webhooks.post("/evento")
def event_webhook(body: CloudEvent) -> None:
    """Lo que recibe una Integración de salida, con `X-Idempotency-Key` y `Authorization: Bearer`.

    Contesta `200` con `{"status": "ACCEPTED"}` o `{"status": "REJECTED", "errors": [...]}`, o `503` para que se repita."""
