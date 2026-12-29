"""Registro de producto: versiones de tarifas, coberturas y Franquicia (ADR 006)."""

from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ... import products
from ...activities.core import load_agent_config
from ...contracts import Identity, ProductConfig, ProductTerms, Role
from ...db import AuditEvent, ProductVersion, dump
from ...registry import AGENT_BY_KIND
from ...security.access import SCREENS
from ...security.identity import require
from ..common import Db
from ..product_evaluation import compare, promotion_blocker
from .deps import require_authority
from .golden import new_cases_blocker, saved_cases

router = APIRouter(prefix="/product", tags=["Producto"])
viewer = require(*SCREENS["/product"])
# Un precio es una decisión de negocio, no del agente: Gobierno IA lo ve, pero no lo cambia.
owner = require(Role.SENIOR_UNDERWRITER)
Lob = Literal["PROPERTY", "LIFE"]


class Draft(BaseModel):
    terms: ProductTerms
    notes: str = ""


def _audit(s: AsyncSession, who: Identity, event: str, row: ProductVersion, **details: Any) -> None:
    body = {"lob": row.lob, "version": row.version, **details}
    s.add(AuditEvent(actor=who.sub, event=event, details=body))


async def _versions(s: AsyncSession, lob: str) -> list[ProductVersion]:
    """Todas las del ramo, bloqueadas: dos cambios a la vez se ordenan."""
    q = select(ProductVersion).where(ProductVersion.lob == lob).order_by(ProductVersion.number.desc())
    return list(await s.scalars(q.with_for_update()))


def _pick(rows: list[ProductVersion], version: str) -> tuple[ProductVersion, ProductVersion]:
    row = next((r for r in rows if r.version == version), None)
    if row is None:
        raise HTTPException(404, "Versión inexistente")
    return row, next(r for r in rows if r.status == "active")


@router.get("")
async def catalogue(s: Db, _: Identity = Depends(viewer)) -> list[dict[str, Any]]:
    rows = list(await s.scalars(select(ProductVersion).order_by(ProductVersion.number.desc())))
    return [
        {
            "lob": lob,
            "label": label,
            "factors": [{"key": k, "label": v} for k, v in products.FACTORS[lob].items()],
            "coverages": products.COVERAGES[lob],
            "versions": [dump(r) for r in rows if r.lob == lob],
        }
        for lob, label in products.LABELS.items()
    ]


@router.post("/{lob}/drafts", status_code=201)
async def create_draft(lob: Lob, body: Draft, s: Db, ident: Identity = Depends(owner)) -> dict[str, Any]:
    await require_authority(s, ident, lob)
    if found := products.problems(lob, body.terms):
        raise HTTPException(422, found)
    number = (await _versions(s, lob))[0].number + 1
    row = ProductVersion(
        lob=lob,
        version=f"v{number}",
        number=number,
        status="draft",
        terms=body.terms.model_dump(),
        notes=body.notes,
        created_by=ident.sub,
    )
    s.add(row)
    _audit(s, ident, "PRODUCT_DRAFT", row)
    await s.commit()
    await s.refresh(row)
    return dump(row)


@router.post("/{lob}/versions/{version}/evaluate")
async def evaluate(lob: Lob, version: str, s: Db, ident: Identity = Depends(owner)) -> dict[str, Any]:
    await require_authority(s, ident, lob)
    row, active = _pick(await _versions(s, lob), version)
    if row.status != "draft":
        raise HTTPException(409, f"La versión está en estado {row.status}")
    baseline = ProductConfig(lob=lob, version=active.version, terms=active.terms)
    agent = await load_agent_config(AGENT_BY_KIND[lob])
    row.evaluation = await compare(
        baseline, ProductTerms(**row.terms), agent, await saved_cases(s, AGENT_BY_KIND[lob])
    )
    _audit(s, ident, "PRODUCT_EVALUATED", row, passed=row.evaluation["passed"])
    await s.commit()
    return dump(row)


@router.post("/{lob}/versions/{version}/promote")
async def promote(lob: Lob, version: str, s: Db, ident: Identity = Depends(owner)) -> dict[str, Any]:
    await require_authority(s, ident, lob)
    row, active = _pick(await _versions(s, lob), version)
    if blocker := promotion_blocker(row.status, row.evaluation, active.version):
        raise HTTPException(409, blocker)
    if row.created_by == ident.sub:
        raise HTTPException(409, "4 ojos: promociona una persona distinta de quien creó la versión")
    if blocker := await new_cases_blocker(s, AGENT_BY_KIND[lob], row.evaluation):
        raise HTTPException(409, blocker)
    active.status = "retired"
    row.status, row.approved_by, row.approved_at = "active", ident.sub, datetime.now(UTC)
    row.responsible = ident.sub
    _audit(s, ident, "PRODUCT_ACTIVE", row, replaces=active.version)
    await s.commit()
    return dump(row)
