"""Alta, edición y baja de usuarios. Es lo único que cambia el superusuario (ADR 012)."""

from collections import Counter
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ... import staffing
from ...contracts import Identity, Role
from ...db import AuditEvent, AuthorityLimit, Case, User, dump
from ...rules.authority import ROLE_OF, role_for
from ...security.access import PROFILES, profile_of
from ...security.identity import require
from ..common import Db

router = APIRouter(prefix="/users", tags=["Usuarios"])
superuser = require(Role.SUPERUSER)

# Firman en la auditoría lo que no hace una persona.
RESERVED = {"system", "bootstrap", "alertas"}
# Mientras esperan a su Responsable, solo él los decide.
HELD = ("PENDING_REVIEW", "WAITING_BROKER")

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Username = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+([._-][a-z0-9]+)*$", max_length=40)]
Profile = Literal[
    "underwriter",
    "senior_underwriter",
    "claims_handler",
    "senior_claims",
    "finance",
    "senior_finance",
    "ai_governance",
    "superuser",
]


class Details(BaseModel):
    name: Text
    title: Text
    profile: Profile


class NewUser(Details):
    username: Username


def _decides(roles: list[str]) -> bool:
    return bool({Role.UNDERWRITER, *ROLE_OF.values()} & set(roles))


async def _change(s: AsyncSession, ident: Identity) -> None:
    """Los cambios van de uno en uno, y tampoco se cruzan con un reparto. Dos superusuarios que se borran a la vez
    dejarían la plataforma sin ninguno: el segundo ya no lo es cuando le toca."""
    await staffing.lock(s)
    me = await s.get(User, ident.sub)
    if me is None or me.deleted_at or Role.SUPERUSER not in me.roles:
        raise HTTPException(403, "Ya no eres superusuario")


async def _user(s: AsyncSession, username: str) -> User:
    user = await s.get(User, username, with_for_update=True)
    if user is None or user.deleted_at:
        raise HTTPException(404, "Usuario desconocido")
    return user


async def _check_free(s: AsyncSession, user: User) -> None:
    held = await s.scalar(
        select(func.count()).where(Case.assigned_to == user.username, Case.status.in_(HELD))
    )
    if held:
        cases = "1 expediente pendiente" if held == 1 else f"{held} expedientes pendientes"
        raise HTTPException(409, f"{user.name} tiene {cases}. Antes, un sénior tiene que reasignarlos")


def _view(user: User, limits: set[str], held: int) -> dict[str, Any]:
    mine = {area for area in limits if role_for(area) in user.roles}
    return dump(user) | {
        "profile": profile_of(user.roles),
        "open_cases": held,
        # Decide Expedientes y todavía no puede con ninguno: falta que Gobierno IA le fije un límite.
        "without_limits": _decides(user.roles) and not mine,
    }


@router.get("")
async def users(s: Db, _: Identity = Depends(superuser)) -> list[dict[str, Any]]:
    held = Counter(await s.scalars(select(Case.assigned_to).where(Case.status.in_(HELD))))
    limits: dict[str, set[str]] = {}
    for row in await s.scalars(select(AuthorityLimit).where(AuthorityLimit.amount > 0)):
        limits.setdefault(row.username, set()).add(row.area)
    found = await s.scalars(select(User).order_by(User.name, User.username))
    return [_view(u, limits.get(u.username, set()), held[u.username]) for u in found]


@router.post("", status_code=201)
async def create(body: NewUser, s: Db, ident: Identity = Depends(superuser)) -> dict[str, Any]:
    """Entra sin límites: los fija Gobierno IA. Así, dar de alta a alguien no basta para aprobar nada."""
    await _change(s, ident)
    if body.username in RESERVED:
        raise HTTPException(409, f"«{body.username}» está reservado para el sistema")
    if before := await s.get(User, body.username):
        why = "es de una persona borrada: recupérala o elige otro" if before.deleted_at else "ya existe"
        raise HTTPException(409, f"«{body.username}» {why}")
    s.add(User(username=body.username, name=body.name, title=body.title, roles=PROFILES[body.profile]))
    details = {"user": body.username} | body.model_dump(exclude={"username"})
    s.add(AuditEvent(actor=ident.sub, event="USER_CREATED", details=details))
    await s.commit()
    return details


@router.put("/{username}")
async def edit(username: str, body: Details, s: Db, ident: Identity = Depends(superuser)) -> dict[str, Any]:
    """El perfil nuevo vale desde la siguiente petición, sin esperar a que caduque la sesión."""
    await _change(s, ident)
    user = await _user(s, username)
    roles = PROFILES[body.profile]
    before = {"name": user.name, "title": user.title, "profile": profile_of(user.roles)}
    after = body.model_dump()
    details: dict[str, Any] = {
        "user": username,
        "before": {k: v for k, v in before.items() if v != after[k]},
        "after": {k: v for k, v in after.items() if v != before[k]},
    }
    if not details["after"]:
        return details
    if set(roles) != set(user.roles):
        if username == ident.sub:
            raise HTTPException(403, "Nadie cambia su propio perfil")
        if _decides(user.roles) and Role.UNDERWRITER not in roles:
            await _check_free(s, user)
        own = await s.scalars(select(AuthorityLimit.area).where(AuthorityLimit.username == username))
        if lost := sorted(area for area in own if role_for(area) not in roles):
            # Si algún día vuelve a esa área, Gobierno IA decide otra vez hasta cuánto.
            mine = (AuthorityLimit.username == username, AuthorityLimit.area.in_(lost))
            details["limits_removed"] = lost
            await s.execute(delete(AuthorityLimit).where(*mine))
    user.name, user.title, user.roles = body.name, body.title, roles
    s.add(AuditEvent(actor=ident.sub, event="USER_CHANGED", details=details))
    await s.commit()
    return details


@router.delete("/{username}")
async def remove(username: str, s: Db, ident: Identity = Depends(superuser)) -> dict[str, Any]:
    """Pierde el acceso al momento. La fila se queda, para que lo que hizo siga teniendo nombre."""
    await _change(s, ident)
    if username == ident.sub:
        raise HTTPException(403, "Nadie se borra a sí mismo")
    user = await _user(s, username)
    await _check_free(s, user)
    user.deleted_at = datetime.now(UTC)
    details = {"user": username, "name": user.name, "profile": profile_of(user.roles)}
    s.add(AuditEvent(actor=ident.sub, event="USER_DELETED", details=details))
    await s.commit()
    return details


@router.post("/{username}/restore")
async def restore(username: str, s: Db, ident: Identity = Depends(superuser)) -> dict[str, Any]:
    """Vuelve como estaba, con los límites que tenía."""
    await _change(s, ident)
    user = await s.get(User, username, with_for_update=True)
    if user is None or not user.deleted_at:
        raise HTTPException(404, "No hay ninguna persona borrada con ese usuario")
    user.deleted_at = None
    details = {"user": username, "name": user.name, "profile": profile_of(user.roles)}
    s.add(AuditEvent(actor=ident.sub, event="USER_RESTORED", details=details))
    await s.commit()
    return details
