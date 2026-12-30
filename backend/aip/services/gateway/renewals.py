"""Renovaciones: qué pólizas vencen pronto y en qué punto está cada una (ADR 024)."""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select

from ... import config
from ... import renewals as scanner
from ...contracts import Identity
from ...db import Case
from ...rules.renewals import notice_limit
from ...security.access import SCREENS
from ...security.identity import SYSTEM, current_identity, require
from ..common import Db
from .deps import case_view, http, rules_now

router = APIRouter(prefix="/renewals", tags=["Renovaciones"])
viewer = require(*SCREENS["/renewals"])
RECENT = 200


@router.get("")
async def upcoming(s: Db, _: Identity = Depends(viewer)) -> dict[str, Any]:
    """Las pólizas que vencen dentro del plazo de la Compañía y las renovaciones ya abiertas, con su propuesta."""
    package = await rules_now(s)
    cases = {
        c.id: c
        for c in await s.scalars(
            select(Case).where(Case.kind == "RENEWAL").order_by(Case.created_at.desc()).limit(RECENT)
        )
    }
    policies = {p["id"]: p for p in await http("GET", f"{config.PAS_URL}/policies")}
    waiting = [p for p in await scanner.due() if scanner.case_id_of(p) not in cases]
    today = date.today()

    def row(policy_id: str, lob: str, holder: str, expires: str, case: Case | None) -> dict[str, Any]:
        end = date.fromisoformat(expires)
        data = (case.data or {}) if case else {}
        return {
            "policy_id": policy_id,
            "lob": lob,
            "holder_name": holder,
            "effective_to": expires,
            "days_left": (end - today).days,
            "notice_limit": notice_limit(end).isoformat(),
            "case": case_view(case) if case else None,
            "proposal": data.get("renewal"),
        }

    rows = [row(p["id"], p["lob"], p["holder_name"], p["effective_to"], None) for p in waiting]
    for c in cases.values():
        of = (c.data or {}).get("policy") or {}
        policy = policies.get(c.policy_id or "", {})
        # El vencimiento es el del periodo que se revisó: al renovarse, el de la póliza ya es otro.
        expires = of.get("effective_to") or policy.get("effective_to")
        if expires:
            rows.append(row(c.policy_id or "", of.get("lob", ""), c.title, expires, c))
    rows.sort(key=lambda r: (r["case"] is not None and r["case"]["closed_at"] is not None, r["effective_to"]))
    terms = package.renovaciones.condiciones if package.renovaciones else None
    return {"search_days": terms.buscar_con_dias if terms else None, "renewals": rows}


@router.post("/scan", status_code=202)
async def scan(_: Identity = Depends(viewer)) -> dict[str, Any]:
    """Busca ahora, sin esperar a la próxima hora. Los Expedientes que abre los abre el sistema, no quien lo pide."""
    token = current_identity.set(SYSTEM)
    try:
        return {"opened": await scanner.scan()}
    finally:
        current_identity.reset(token)
