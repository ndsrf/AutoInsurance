"""Permisos y utilidades del gateway."""

from typing import Any

import httpx
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from temporalio.client import WorkflowUpdateFailedError
from temporalio.exceptions import ApplicationError
from temporalio.service import RPCError, RPCStatusCode

from ... import staffing, workflow_versions
from ...contracts import Identity, Role
from ...db import Case, dump
from ...rules import authority
from ...temporal import connect

UW = {Role.UNDERWRITER, Role.SENIOR_UNDERWRITER, Role.GOVERNANCE}
OPS = {Role.CLAIMS, Role.FINANCE, Role.GOVERNANCE}
VIEW: dict[str, set[Role]] = {
    "PROPERTY": UW,
    "LIFE": UW,
    "ENDORSEMENT": UW,
    "CLAIM": OPS,
    "PAYOUT": OPS,
    "PREMIUM": OPS,
}


def visible_kinds(ident: Identity) -> list[str]:
    return [k for k, roles in VIEW.items() if roles & set(ident.roles)]


def check_visible(case: Case | None, ident: Identity) -> Case:
    if case is None:
        raise HTTPException(404, "Expediente inexistente")
    if case.kind not in visible_kinds(ident):
        raise HTTPException(403, "Tu rol no da acceso a este expediente")
    return case


async def require_authority(
    s: AsyncSession, ident: Identity, lob: str | None, amount: float | None = None
) -> None:
    """Ser suscriptor no basta: hace falta autorización en ese ramo y, si se aprueba, para esa suma."""
    who = await staffing.authority_of(s, ident.sub, lob)
    if why := authority.denial(who, lob, amount):
        raise HTTPException(403, why)


def lob_of(case: Case) -> str | None:
    """Ramo que autoriza el Expediente. El de un Suplemento es el de su póliza, si se ha localizado."""
    if case.kind in authority.LOBS:
        return case.kind
    data = case.data or {}
    return (data.get("review") or {}).get("lob") or (data.get("product") or {}).get("lob")


async def require_case_authority(
    s: AsyncSession, ident: Identity, case: Case, approving: bool = False
) -> None:
    """Primer control, en la API. El workflow lo repite con sus propios datos."""
    if VIEW[case.kind] is not UW:
        return
    amount = ((case.data or {}).get("review") or {}).get("amount", case.amount) or 0
    await require_authority(s, ident, lob_of(case), float(amount) if approving else None)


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
