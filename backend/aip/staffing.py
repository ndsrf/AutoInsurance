"""Suscriptores: sus autorizaciones y su carga, tal como están ahora en la base de datos."""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .contracts import AssignRequest, Authority, Person, Role
from .db import Case, UnderwritingLimit, User
from .rules import authority

LOCK = "aip:reparto"


@dataclass(frozen=True)
class Member:
    user: User
    limits: dict[str, float]
    load: int
    open_cases: int

    def authority(self, lob: str | None) -> Authority:
        return Authority(
            sub=self.user.username,
            name=self.user.name,
            limit=authority.in_lob(self.limits, lob),
            available=self.user.available,
        )


async def limits_of(s: AsyncSession, username: str) -> dict[str, float]:
    rows = await s.scalars(select(UnderwritingLimit).where(UnderwritingLimit.username == username))
    return {r.lob: float(r.amount) for r in rows}


async def authority_of(s: AsyncSession, sub: str, lob: str | None) -> Authority:
    """Un usuario desconocido o sin rol de suscripción no tiene ninguna."""
    user = await s.get(User, sub)
    if user is None or Role.UNDERWRITER not in user.roles:
        return Authority(sub=sub, name=user.name if user else sub)
    limit = authority.in_lob(await limits_of(s, sub), lob)
    return Authority(sub=sub, name=user.name, limit=limit, available=user.available)


async def team(s: AsyncSession, without: str | None = None) -> list[Member]:
    """Todos los suscriptores con su carga, sin contar el Expediente `without`."""
    now = datetime.now(UTC)
    load: Counter[str] = Counter()
    count: Counter[str] = Counter()
    pending = select(Case).where(Case.status == "PENDING_REVIEW", Case.assigned_to.is_not(None))
    for case in await s.scalars(pending):
        if case.id == without:
            continue
        data = case.data or {}
        left = (case.sla_due_at - now).total_seconds() if case.sla_due_at else None
        load[case.assigned_to] += authority.effort(
            len((data.get("decision") or {}).get("reasons", [])),
            (data.get("review") or {}).get("required", 1),
            left,
        )
        count[case.assigned_to] += 1
    limits: dict[str, dict[str, float]] = {}
    for row in await s.scalars(select(UnderwritingLimit)):
        limits.setdefault(row.username, {})[row.lob] = float(row.amount)
    users = await s.scalars(select(User).order_by(User.username))
    return [
        Member(u, limits.get(u.username, {}), load[u.username], count[u.username])
        for u in users
        if Role.UNDERWRITER in u.roles
    ]


async def assign(s: AsyncSession, req: AssignRequest) -> Authority | None:
    """Elige y anota al Responsable. El bloqueo hace que cada reparto vea la carga del anterior."""
    await s.execute(select(func.pg_advisory_xact_lock(func.hashtext(LOCK))))
    members = await team(s, without=req.case_id)
    if req.to:
        members = [m for m in members if m.user.username == req.to]
    found = authority.choose(
        (authority.Candidate(m.authority(req.lob), m.load) for m in members),
        req.amount,
        req.exclude,
        req.keep,
    )
    if found or not req.manual:
        case = await s.get(Case, req.case_id, with_for_update=True)
        case.assigned_to = found.sub if found else None
    await s.commit()
    return found


async def person(s: AsyncSession, username: str | None) -> Person | None:
    if not username:
        return None
    user = await s.get(User, username)
    return Person(sub=username, name=user.name if user else username)
