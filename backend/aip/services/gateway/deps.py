"""Permisos y utilidades del gateway."""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from typing import Any

import httpx
from fastapi import HTTPException
from sqlalchemy import ColumnElement, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from temporalio.client import WorkflowUpdateFailedError
from temporalio.exceptions import ApplicationError
from temporalio.service import RPCError, RPCStatusCode

from ... import corrections, rulebook_store, staffing, workflow_versions
from ...contracts import Cause, Fit, Identity
from ...db import Case, LlmCall, dump
from ...lines import FIXED, is_line
from ...llm.client import Attempt, Tracer
from ...llm.schemas import CONTRACT, SPECS, FieldSpec, is_read
from ...rulebook import Package, kind_of, section_of
from ...rules import authority, fitting
from ...rules.form import fields
from ...security.access import UW, can_open, can_see, kinds_for
from ...storage import store_trace, unfiled_key
from ...temporal import connect

log = logging.getLogger("aip.gateway")


def opens(ident: Identity, kind: str) -> bool:
    return can_open(ident.roles, kind)


def visible(ident: Identity) -> ColumnElement[bool]:
    """Los Expedientes que puede abrir. Los de un Ramo retirado siguen ahí: no depende de cuáles rigen hoy."""
    fixed = kinds_for(ident.roles)
    if can_see(ident.roles, UW):
        return or_(Case.kind.in_(fixed), Case.kind.not_in(FIXED))
    return Case.kind.in_(fixed)


def check_visible(case: Case | None, ident: Identity) -> Case:
    if case is None:
        raise HTTPException(404, "Expediente inexistente")
    if not opens(ident, case.kind):
        raise HTTPException(403, "Tu rol no da acceso a este expediente")
    return case


def form_of(case: Case) -> str:
    """De qué trámite son sus campos. Una renovación usa los del Ramo de su póliza."""
    return ((case.data or {}).get("policy") or {})["lob"] if case.kind == "RENEWAL" else case.kind


async def require_authority(
    s: AsyncSession, ident: Identity, area: str | None, amount: float | None = None
) -> None:
    """El rol no basta: hace falta autorización en esa área y, si se aprueba, para ese importe."""
    who = await staffing.authority_of(s, ident.sub, area)
    if why := authority.denial(who, area, amount):
        raise HTTPException(403, why)


def area_of(case: Case) -> str | None:
    """Área que autoriza el Expediente. El de un Suplemento es el de su póliza, si se ha localizado."""
    if case.kind in authority.AREAS or is_line(case.kind):
        return case.kind
    data = case.data or {}
    known = (data.get("review") or {}).get("area") or (data.get("product") or {}).get("lob")
    return known or (form_of(case) if case.kind == "RENEWAL" else None)


async def require_case_authority(
    s: AsyncSession, ident: Identity, case: Case, approving: bool = False
) -> None:
    """Primer control, en la API. El workflow lo repite con sus propios datos."""
    amount = ((case.data or {}).get("review") or {}).get("amount", case.amount) or 0
    await require_authority(s, ident, area_of(case), float(amount) if approving else None)


async def rules_now(s: AsyncSession) -> Package:
    return rulebook_store.package_of(await rulebook_store.active(s))


async def accepts(s: AsyncSession, kind: str | None) -> bool:
    """Si hoy se puede enviar una solicitud de ese tipo: un trámite fijo o un Ramo que la Compañía tiene."""
    if kind is None or not is_line(kind):
        return is_read(kind)
    return section_of(kind) in (await rules_now(s)).sections()


async def fields_now(s: AsyncSession, kind: str) -> tuple[FieldSpec, ...]:
    """Los que pide hoy la Compañía en una solicitud nueva."""
    return fields(kind, await rules_now(s))


async def forms_now(s: AsyncSession) -> dict[str, tuple[FieldSpec, ...]]:
    package, fixed = await rules_now(s), [kind for kind in SPECS if not is_line(kind)]
    return {kind: fields(kind, package) for kind in [*fixed, *(kind_of(x.id) for x in package.ramos)]}


def fits_of(case: Case) -> dict[str, Fit]:
    """Cómo se entendió cada texto al decidir."""
    data = case.data or {}
    return fitting.of(data.get("fits") or (data.get("enrichment") or {}).get("fits"))


async def fields_of(s: AsyncSession, case: Case) -> tuple[FieldSpec, ...]:
    """Los de las reglas que el Expediente tiene fijadas. Lo que no se aplica a ese riesgo no es obligatorio."""
    read = ((case.data or {}).get("extraction") or {}).get("fields", {})
    values = {k: f["value"] for k, f in read.items() if f.get("value") is not None}
    contract = not read or any(name in read for name in CONTRACT)
    package = await rulebook_store.of_case(s, case)
    return fields(form_of(case), package, values, fits_of(case), contract=contract)


def counter(s: AsyncSession, source: str, digest: str | None, key_id: str | None = None) -> Tracer:
    """Anota cada llamada al modelo hecha desde el portal. `key_id`: la clave de su Expediente, si es sobre uno."""

    async def count(a: Attempt) -> None:
        uri, sha = await store_trace(key_id or unfiled_key(), asdict(a))
        s.add(
            LlmCall(
                workflow_id=source,
                agent_id=a.agent_id,
                config_version=a.config_version,
                prompt_version=a.prompt_version,
                provider=a.provider,
                model=a.model,
                document_sha256=digest,
                tokens_in=a.tokens_in,
                tokens_out=a.tokens_out,
                latency_ms=a.latency_ms,
                error=a.error,
                trace_uri=uri,
                trace_sha256=sha,
            )
        )
        await s.commit()

    return count


def _waiting_until(case: Case, data: dict[str, Any]) -> str | None:
    if case.status == "WAITING_BROKER" and data.get("request"):
        return data["request"]["due_at"]
    if case.status == "OFFER_SENT" and data.get("offers"):
        return data["offers"][-1]["valid_until"]
    return None


def case_view(case: Case, full: bool = False) -> dict[str, Any]:
    out = dump(case)
    out["workflow_version"] = workflow_versions.of_case(
        case.workflow_version, case.config_version, case.seeded
    )
    if not full:
        data = out.pop("data") or {}
        out["reasons"] = (data.get("decision") or {}).get("reasons", [])
        out["review"] = data.get("review")
        out["waiting_until"] = _waiting_until(case, data)
        out["fraud"] = data.get("fraud")
        out["payout"] = data.get("payout")
        out["reconciliation"] = data.get("reconciliation")
        out["pas_status"] = data.get("pas_status")
        out["sla_breached"] = data.get("sla_breached", False)
    return out


async def workflow_update(
    case: Case, name: str, arg: Any, result_type: type | None = None, id: str | None = None
) -> Any:
    """Envía un Update. Un rechazo del validador vuelve como 409 con su mensaje.

    Con `id`, Temporal lo ejecuta una sola vez aunque se repita la llamada.
    """
    client = await connect(case.namespace)
    try:
        return await client.get_workflow_handle(case.id).execute_update(
            name, arg, result_type=result_type, id=id
        )
    except WorkflowUpdateFailedError as e:
        cause = e.cause
        raise HTTPException(409, cause.message if isinstance(cause, ApplicationError) else str(cause)) from e
    except RPCError as e:
        if e.status == RPCStatusCode.NOT_FOUND:
            raise HTTPException(409, "El expediente ya está cerrado") from e
        raise HTTPException(503, "Temporal no está disponible") from e


async def learn_from(
    s: AsyncSession,
    case: Case,
    specs: Sequence[FieldSpec],
    given: Mapping[str, str],
    ident: Identity,
    cause: Cause | None,
) -> None:
    """Anota lo corregido. El Expediente ya está bien: si esto falla, solo se pierde la lección."""
    try:
        await corrections.note(s, case, form_of(case), specs, given, ident.sub, cause)
        await s.commit()
    except SQLAlchemyError as e:
        log.warning("No se ha anotado la corrección de %s: %s", case.id, type(e).__name__)
        await s.rollback()


async def http(method: str, url: str, **kw: Any) -> Any:
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.request(method, url, **kw)
    except httpx.HTTPError as e:
        raise HTTPException(503, f"Servicio no disponible: {url.split('/')[2]}") from e
    if r.is_error:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise HTTPException(r.status_code if r.status_code < 500 else 502, detail)
    return r.json()
