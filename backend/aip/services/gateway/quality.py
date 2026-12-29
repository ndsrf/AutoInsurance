"""Inspección aleatoria (QA Sampling)."""

import re
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from ...contracts import Identity, Role
from ...db import AuditEvent, Case, GoldenCandidate, QaReview, dump
from ...lines import KIND, is_line
from ...rules.alerts import OVERRIDE_LIMIT as OVERRIDE_ALERT
from ...security.access import SCREENS, UW
from ...security.identity import require
from ..common import Db
from .deps import case_view, require_case_authority

router = APIRouter(prefix="/qa", tags=["QA Sampling"])
viewer = require(*SCREENS["/qa"])
# La muestra son Expedientes; los indicadores y los casos anonimizados, no.
underwriter = require(*UW)
reviewer = require(Role.SENIOR_UNDERWRITER)

# Todo lo que decide suscripción, también los Ramos configurables.
OTHERS = ("CLAIM", "PAYOUT", "PREMIUM")


async def kpis_for(s: Db, kind: str | None = None) -> dict[str, Any]:
    since = datetime.now(UTC) - timedelta(days=30)
    scope = [Case.kind == kind if kind else Case.kind.not_in(OTHERS), Case.created_at >= since]
    closed = await s.scalar(select(func.count()).where(*scope, Case.closed_at.is_not(None)))
    auto = await s.scalar(
        select(func.count()).where(
            *scope, Case.closed_at.is_not(None), Case.route.in_(["AUTO_APPROVE", "AUTO_REJECT"])
        )
    )
    rows = (
        await s.execute(
            select(QaReview.verdict, func.count())
            .join(Case, Case.id == QaReview.case_id)
            .where(*scope)
            .group_by(QaReview.verdict)
        )
    ).all()
    verdicts = dict(rows)
    reviewed = sum(verdicts.values())
    pending = await s.scalar(
        select(func.count())
        .select_from(Case)
        .outerjoin(QaReview, QaReview.case_id == Case.id)
        .where(*scope, Case.qa_sampled, QaReview.case_id.is_(None))
    )
    override = verdicts.get("DISAGREE", 0) / reviewed if reviewed else 0
    return {
        "closed": closed,
        "automatic": auto,
        "stp_rate": auto / closed if closed else 0,
        "reviewed": reviewed,
        "pending": pending,
        "override_rate": override,
        "override_threshold": OVERRIDE_ALERT,
        "alert": override > OVERRIDE_ALERT,
    }


@router.get("/kpis")
async def kpis(s: Db, kind: str | None = None, _: Identity = Depends(viewer)) -> dict[str, Any]:
    if kind in OTHERS or (kind and is_line(kind) and not re.fullmatch(KIND, kind)):
        raise HTTPException(422, "Ramo no válido")
    return await kpis_for(s, kind)


@router.get("/samples")
async def samples(s: Db, _: Identity = Depends(underwriter)) -> list[dict[str, Any]]:
    rows = await s.execute(
        select(Case, QaReview)
        .outerjoin(QaReview, QaReview.case_id == Case.id)
        .where(Case.qa_sampled)
        .order_by(QaReview.case_id.is_not(None), Case.created_at.desc())
        .limit(200)
    )
    return [case_view(c) | {"qa": dump(r) if r else None} for c, r in rows]


class Review(BaseModel):
    verdict: Literal["AGREE", "DISAGREE"]
    category: Literal["EXTRACCION", "RATING", "APETITO", "DOCUMENTACION"] | None = None
    correct_route: Literal["AUTO_APPROVE", "HUMAN_REVIEW", "AUTO_REJECT"] | None = None
    comment: str = ""


@router.post("/samples/{case_id}/review", status_code=201)
async def review(case_id: str, body: Review, s: Db, ident: Identity = Depends(reviewer)) -> dict[str, Any]:
    case = await s.get(Case, case_id, with_for_update=True)
    if case is None or not case.qa_sampled:
        raise HTTPException(404, "El expediente no está en la muestra")
    await require_case_authority(s, ident, case)
    if await s.get(QaReview, case_id):
        raise HTTPException(409, "El expediente ya está auditado")
    if body.verdict == "DISAGREE":
        if not (body.category and body.correct_route and body.comment.strip()):
            raise HTTPException(422, "Una discrepancia necesita categoría, decisión correcta y comentario")
        if body.correct_route == case.route:
            raise HTTPException(422, "La decisión correcta coincide con la automática")
        s.add(
            GoldenCandidate(
                case_id=case_id,
                kind=case.kind,
                automatic_route=case.route or "",
                correct_route=body.correct_route,
                category=body.category,
                comment=body.comment,
                added_by=ident.sub,
            )
        )
    s.add(QaReview(case_id=case_id, reviewer=ident.sub, **body.model_dump()))
    s.add(
        AuditEvent(
            case_id=case_id,
            workflow_id=case_id,
            actor=ident.sub,
            event=f"QA_{body.verdict}",
            details=body.model_dump(),
        )
    )
    await s.commit()
    return await kpis_for(s)


@router.get("/golden-candidates")
async def golden(s: Db, _: Identity = Depends(viewer)) -> list[dict[str, Any]]:
    return [dump(g) for g in await s.scalars(select(GoldenCandidate).order_by(GoldenCandidate.at.desc()))]
