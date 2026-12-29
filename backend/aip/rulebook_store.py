"""Versiones del paquete de reglas guardadas en PostgreSQL y cuál rige en cada momento (ADR 014).

Una versión publicada no se edita ni se borra: lo impide un disparador de la base de datos. El estado no se
guarda, se deduce de las fechas, así que una activación programada no depende de ningún proceso que despierte.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import Case, RuleVersion
from .rulebook import Package

LOCK = "aip:reglas"
_CACHE: dict[str, Package] = {}


def package_of(row: RuleVersion) -> Package:
    """El contenido ya se validó al guardarlo. La huella evita rehacerlo en cada consulta."""
    if row.digest not in _CACHE:
        if len(_CACHE) > 64:
            _CACHE.clear()
        _CACHE[row.digest] = Package.model_validate(row.content)
    return _CACHE[row.digest]


def current(rows: Sequence[RuleVersion], now: datetime) -> RuleVersion | None:
    """La última que ha entrado en vigor."""
    live = [r for r in rows if r.approved_at and r.effective_at and r.effective_at <= now]
    return max(live, key=lambda r: (r.effective_at, r.number), default=None)


def status(row: RuleVersion, rows: Sequence[RuleVersion], now: datetime) -> str:
    if not row.approved_at or not row.effective_at:
        return "draft"
    if row.effective_at > now:
        return "scheduled"
    return "active" if row is current(rows, now) else "retired"


async def every(s: AsyncSession) -> list[RuleVersion]:
    return list(await s.scalars(select(RuleVersion).order_by(RuleVersion.number.desc())))


async def active(s: AsyncSession) -> RuleVersion:
    row = (
        await s.scalars(
            select(RuleVersion)
            .where(RuleVersion.approved_at.is_not(None), RuleVersion.effective_at <= datetime.now(UTC))
            .order_by(RuleVersion.effective_at.desc(), RuleVersion.number.desc())
            .limit(1)
        )
    ).first()
    if row is None:
        raise RuntimeError("No hay ninguna versión de reglas en vigor: ejecuta bootstrap")
    return row


async def of_case(s: AsyncSession, case: Case) -> Package | None:
    """Las que tiene fijadas. None en los Expedientes anteriores a los paquetes."""
    if not case.rules_version:
        return None
    row = await s.get(RuleVersion, case.rules_version)
    return package_of(row) if row else None


async def add_draft(
    s: AsyncSession, package: Package, *, notes: str, origin: dict[str, Any], created_by: str
) -> RuleVersion:
    """Guarda un borrador con el número siguiente. Quien llama tiene el cerrojo `LOCK`."""
    number = (await s.scalar(select(func.max(RuleVersion.number))) or 0) + 1
    row = RuleVersion(
        version=f"v{number}",
        number=number,
        company=package.compania,
        content=package.model_dump(mode="json"),
        digest=package.digest(),
        notes=notes,
        origin=origin,
        created_by=created_by,
    )
    s.add(row)
    return row
