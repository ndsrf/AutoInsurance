"""Equipo de suscripción: autorizaciones, disponibilidad y carga (ADR 007)."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ... import staffing
from ...contracts import Identity, Role
from ...db import AuditEvent, Case, UnderwritingLimit, User
from ...rules.authority import LOBS
from ...security.identity import require
from ..common import Db

router = APIRouter(prefix="/team", tags=["Equipo"])
viewer = require(Role.UNDERWRITER, Role.SENIOR_UNDERWRITER, Role.GOVERNANCE)
# Quien suscribe no fija límites, tampoco los suyos.
owner = require(Role.GOVERNANCE)
underwriting = require(Role.UNDERWRITER)
Lob = Literal["PROPERTY", "LIFE"]


def _view(m: staffing.Member) -> dict[str, Any]:
    return {
        "username": m.user.username,
        "name": m.user.name,
        "title": m.user.title,
        "senior": Role.SENIOR_UNDERWRITER in m.user.roles,
        "available": m.user.available,
        "limits": {lob: m.limits.get(lob, 0) for lob in LOBS},
        "load": m.load,
        "open_cases": m.open_cases,
    }


async def _member(s: AsyncSession, username: str) -> User:
    """Bloqueada: dos cambios a la vez se ordenan."""
    user = await s.get(User, username, with_for_update=True)
    if user is None or Role.UNDERWRITER not in user.roles:
        raise HTTPException(404, "Esa persona no es suscriptora")
    return user


@router.get("")
async def members(s: Db, _: Identity = Depends(viewer)) -> dict[str, Any]:
    unassigned = await s.scalar(
        select(func.count()).where(
            Case.status == "PENDING_REVIEW", Case.queue == "UNDERWRITING", Case.assigned_to.is_(None)
        )
    )
    return {"members": [_view(m) for m in await staffing.team(s)], "unassigned": unassigned}


class Limit(BaseModel):
    limit: float = Field(ge=0, le=1e11, allow_inf_nan=False)
    reason: str = Field(min_length=1, max_length=500, pattern=r"\S")


@router.put("/{username}/limits/{lob}")
async def set_limit(
    username: str, lob: Lob, body: Limit, s: Db, ident: Identity = Depends(owner)
) -> dict[str, Any]:
    """Vale desde la siguiente acción: el workflow la vuelve a leer cada vez."""
    if username == ident.sub:
        raise HTTPException(403, "Nadie cambia su propio límite")
    await _member(s, username)
    row = await s.get(UnderwritingLimit, (username, lob))
    before = float(row.amount) if row else 0
    if row is None:
        row = UnderwritingLimit(username=username, lob=lob)
        s.add(row)
    row.amount, row.changed_by, row.changed_at = Decimal(str(body.limit)), ident.sub, datetime.now(UTC)
    details = {"user": username, "lob": lob, "before": before, "after": body.limit, "reason": body.reason}
    s.add(AuditEvent(actor=ident.sub, event="LIMIT_CHANGED", details=details))
    await s.commit()
    return details


class Availability(BaseModel):
    available: bool


@router.put("/{username}/availability")
async def set_availability(
    username: str, body: Availability, s: Db, ident: Identity = Depends(underwriting)
) -> dict[str, Any]:
    """Entra o sale del reparto. Los Expedientes que ya tiene siguen siendo suyos."""
    if username != ident.sub and Role.SENIOR_UNDERWRITER not in ident.roles:
        raise HTTPException(403, "Solo la propia persona o un sénior cambia la disponibilidad")
    user = await _member(s, username)
    user.available = body.available
    details = {"user": username, "available": body.available}
    s.add(AuditEvent(actor=ident.sub, event="AVAILABILITY_CHANGED", details=details))
    await s.commit()
    return details
