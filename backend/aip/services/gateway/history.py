"""Historial de pólizas y Expedientes. Solo lee: no hay nada nuevo que guardar."""

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ... import config
from ...contracts import Identity
from ...db import AuditEvent, Case, Notification
from ...history import timeline
from ...security.access import CASEWORK
from ...security.identity import require
from ..common import Db
from .deps import case_view, check_visible, http, opens

router = APIRouter(tags=["Historial"])
caseworker = require(*CASEWORK)


async def _timeline(
    s: AsyncSession, cases: list[Case], ident: Identity, pas: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    ids = [c.id for c in cases]
    events = await s.scalars(select(AuditEvent).where(AuditEvent.case_id.in_(ids)))
    notices = await s.scalars(select(Notification).where(Notification.case_id.in_(ids)))
    return timeline(
        cases, events, notices, visible={c.kind for c in cases if opens(ident, c.kind)}, pas=pas or []
    )


@router.get("/cases/{case_id}/history")
async def case_history(case_id: str, s: Db, ident: Identity = Depends(caseworker)) -> dict[str, Any]:
    return await history_of(s, check_visible(await s.get(Case, case_id), ident), ident)


async def history_of(s: AsyncSession, case: Case, ident: Identity) -> dict[str, Any]:
    """Un siniestro y su orden de pago comparten historial: son la misma operación."""
    ids = {case.id}
    if case.kind == "CLAIM":
        ids.add(f"payout-{case.id}")
    elif case.kind == "PAYOUT":
        ids.add(case.id.removeprefix("payout-"))
    return await _timeline(s, list(await s.scalars(select(Case).where(Case.id.in_(ids)))), ident)


@router.get("/policies/{policy_id}/history")
async def policy_history(policy_id: str, s: Db, ident: Identity = Depends(caseworker)) -> dict[str, Any]:
    """Todo lo ocurrido con una póliza: solicitud, Suplementos, siniestros, pagos y primas."""
    policy = await http("GET", f"{config.PAS_URL}/policies/{policy_id}")
    endorsements = [
        e for e in await http("GET", f"{config.PAS_URL}/endorsements") if e["policy_id"] == policy_id
    ]
    renewals = await http("GET", f"{config.PAS_URL}/renewals", params={"policy_id": policy_id})
    # Su primera prima: la de cada renovación es un cobro aparte, con su propio número.
    if applied := [r for r in renewals if r["applied_at"]]:
        first = min(applied, key=lambda r: r["effective_from"])["previous"]
        policy = {**policy, "premium_paid_at": first["premium_paid_at"]}
    # La prima de un Suplemento o de una renovación se concilia con su referencia.
    references = [policy_id, *(x["id"] for x in [*endorsements, *renewals])]
    cases = list(
        await s.scalars(select(Case).where(Case.policy_id.in_(references)).order_by(Case.created_at))
    )
    return {
        "policy": {k: v for k, v in policy.items() if k not in ("holder_nif", "insured_nif")},
        "cases": [case_view(c) for c in cases if opens(ident, c.kind)],
        **await _timeline(s, cases, ident, [policy, *endorsements, *renewals]),
    }
