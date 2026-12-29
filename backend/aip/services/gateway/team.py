"""Quién decide: autorizaciones de cada persona y, en suscripción, disponibilidad y carga (ADR 007)."""

from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ... import lines, staffing
from ...contracts import Identity, Role
from ...db import AuditEvent, AuthorityLimit, Case, User
from ...rulebook import kind_of
from ...rules.authority import AREAS, ROLE_OF, role_for
from ...security.access import STAFF, can_see
from ...security.identity import require
from ..common import Db
from .deps import rules_now

router = APIRouter(prefix="/team", tags=["Equipo"])
viewer = require(*STAFF)
# Quien decide no fija límites, tampoco los suyos.
owner = require(Role.GOVERNANCE)
underwriting = require(Role.UNDERWRITER)


async def _areas(s: AsyncSession) -> dict[str, str]:
    """Las fijas y una por cada Ramo configurable en vigor, detrás de Property y Life."""
    own = {kind_of(x.id): x.nombre for x in (await rules_now(s)).ramos}
    fixed = list(AREAS.items())
    return dict([*fixed[:2], *own.items(), *fixed[2:]])


def _view(m: staffing.Member, areas: Iterable[str]) -> dict[str, Any]:
    """`limits` solo trae las áreas de su rol. El reparto, la carga y la disponibilidad son de suscripción."""
    return {
        "username": m.user.username,
        "name": m.user.name,
        "title": m.user.title,
        "senior": Role.SENIOR_UNDERWRITER in m.user.roles,
        "available": m.user.available,
        "limits": {a: m.limits.get(a, 0) for a in areas if role_for(a) in m.user.roles},
        "load": m.load,
        "open_cases": m.open_cases,
    }


async def _member(s: AsyncSession, username: str, role: Role) -> User:
    """Bloqueada: dos cambios a la vez se ordenan."""
    user = await s.get(User, username, with_for_update=True)
    if user is None or user.deleted_at or role not in user.roles:
        raise HTTPException(404, "Esa persona no trabaja en esa área")
    return user


@router.get("")
async def members(s: Db, ident: Identity = Depends(viewer)) -> dict[str, Any]:
    """Cada persona ve a quienes comparten su rol; Gobierno IA y el superusuario, a todas."""
    deciders = set(ROLE_OF.values())
    roles = deciders if can_see(ident.roles, {Role.GOVERNANCE}) else deciders & set(ident.roles)
    unassigned = await s.scalar(
        select(func.count()).where(
            Case.status == "PENDING_REVIEW", Case.queue == "UNDERWRITING", Case.assigned_to.is_(None)
        )
    )
    areas = await _areas(s)
    return {
        "members": [_view(m, areas) for m in await staffing.team(s, roles)],
        "unassigned": unassigned,
        "areas": [{"area": a, "label": label, "line": lines.is_line(a)} for a, label in areas.items()],
    }


class Limit(BaseModel):
    limit: float = Field(ge=0, le=1e11, allow_inf_nan=False)
    reason: str = Field(min_length=1, max_length=500, pattern=r"\S")


@router.put("/{username}/limits/{area}")
async def set_limit(
    username: str, area: str, body: Limit, s: Db, ident: Identity = Depends(owner)
) -> dict[str, Any]:
    """Vale desde la siguiente acción: el workflow la vuelve a leer cada vez."""
    if username == ident.sub:
        raise HTTPException(403, "Nadie cambia su propio límite")
    if area not in await _areas(s):
        raise HTTPException(422, f"No existe el área {area}")
    await _member(s, username, role_for(area))
    row = await s.get(AuthorityLimit, (username, area))
    before = float(row.amount) if row else 0
    if row is None:
        row = AuthorityLimit(username=username, area=area)
        s.add(row)
    row.amount, row.changed_by, row.changed_at = Decimal(str(body.limit)), ident.sub, datetime.now(UTC)
    details = {"user": username, "area": area, "before": before, "after": body.limit, "reason": body.reason}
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
    user = await _member(s, username, Role.UNDERWRITER)
    user.available = body.available
    details = {"user": username, "available": body.available}
    s.add(AuditEvent(actor=ident.sub, event="AVAILABILITY_CHANGED", details=details))
    await s.commit()
    return details
