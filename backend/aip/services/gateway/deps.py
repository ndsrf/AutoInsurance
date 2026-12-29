"""Permisos y utilidades del gateway."""

from typing import Any

import httpx
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from temporalio.client import WorkflowUpdateFailedError
from temporalio.exceptions import ApplicationError
from temporalio.service import RPCError, RPCStatusCode

from ... import rulebook_store, staffing, workflow_versions
from ...contracts import Identity
from ...db import Case, LlmCall, dump
from ...llm.client import Attempt, Tracer
from ...llm.schemas import SPECS, FieldSpec
from ...rules import authority
from ...rules.form import fields
from ...security.access import kinds_for
from ...temporal import connect


def visible_kinds(ident: Identity) -> list[str]:
    return kinds_for(ident.roles)


def check_visible(case: Case | None, ident: Identity) -> Case:
    if case is None:
        raise HTTPException(404, "Expediente inexistente")
    if case.kind not in visible_kinds(ident):
        raise HTTPException(403, "Tu rol no da acceso a este expediente")
    return case


async def require_authority(
    s: AsyncSession, ident: Identity, area: str | None, amount: float | None = None
) -> None:
    """El rol no basta: hace falta autorización en esa área y, si se aprueba, para ese importe."""
    who = await staffing.authority_of(s, ident.sub, area)
    if why := authority.denial(who, area, amount):
        raise HTTPException(403, why)


def area_of(case: Case) -> str | None:
    """Área que autoriza el Expediente. El de un Suplemento es el de su póliza, si se ha localizado."""
    if case.kind in authority.AREAS:
        return case.kind
    data = case.data or {}
    return (data.get("review") or {}).get("area") or (data.get("product") or {}).get("lob")


async def require_case_authority(
    s: AsyncSession, ident: Identity, case: Case, approving: bool = False
) -> None:
    """Primer control, en la API. El workflow lo repite con sus propios datos."""
    amount = ((case.data or {}).get("review") or {}).get("amount", case.amount) or 0
    await require_authority(s, ident, area_of(case), float(amount) if approving else None)


async def fields_now(s: AsyncSession, kind: str) -> tuple[FieldSpec, ...]:
    """Los que pide hoy la Compañía en una solicitud nueva."""
    return fields(kind, rulebook_store.package_of(await rulebook_store.active(s)))


async def forms_now(s: AsyncSession) -> dict[str, tuple[FieldSpec, ...]]:
    package = rulebook_store.package_of(await rulebook_store.active(s))
    return {kind: fields(kind, package) for kind in SPECS}


async def fields_of(s: AsyncSession, case: Case) -> tuple[FieldSpec, ...]:
    """Los de las reglas que el Expediente tiene fijadas. Lo que no se aplica a ese riesgo no es obligatorio."""
    read = ((case.data or {}).get("extraction") or {}).get("fields", {})
    values = {k: f["value"] for k, f in read.items() if f.get("value") is not None}
    return fields(case.kind, await rulebook_store.of_case(s, case), values)


def counter(s: AsyncSession, source: str, digest: str) -> Tracer:
    """Anota cada llamada al modelo hecha desde el portal. Sin Expediente, pero el consumo cuenta igual."""

    async def count(a: Attempt) -> None:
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
            )
        )
        await s.commit()

    return count


def case_view(case: Case, full: bool = False) -> dict[str, Any]:
    out = dump(case)
    out["workflow_version"] = workflow_versions.of_case(
        case.workflow_version, case.config_version, case.seeded
    )
    if not full:
        data = out.pop("data") or {}
        out["reasons"] = (data.get("decision") or {}).get("reasons", [])
        out["review"] = data.get("review")
        out["waiting_until"] = (
            data["request"]["due_at"] if case.status == "WAITING_BROKER" and data.get("request") else None
        )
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
