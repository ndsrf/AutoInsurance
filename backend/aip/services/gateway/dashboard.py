"""Resumen del área: lo que un sénior necesita para dirigir a su equipo."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ... import config, dashboard, staffing
from ...contracts import Identity, Role
from ...db import AuditEvent, Case, User
from ...lines import FIXED
from ...security.access import SCREENS, dashboards_for
from ...security.identity import require
from ..common import Db
from .deps import forms_now
from .quality import kpis_for
from .treasury import cap_today

router = APIRouter(prefix="/dashboard", tags=["Resumen del área"])
viewer = require(*SCREENS["/dashboard"])

URGENT = 8
# De quién es el trabajo de cada área.
TEAM = {"UNDERWRITING": Role.UNDERWRITER, "CLAIMS": Role.CLAIMS, "FINANCE": Role.FINANCE}
EVENTS = dashboard.TIMELINE | set(dashboard.ACTIONS) | {"CLAIM_ASSESSED"}


def _in_area(area: str) -> ColumnElement[bool]:
    if area == "UNDERWRITING":
        # Los Ramos no son una lista fija: lo suyo es todo lo que no es de los demás.
        return or_(Case.kind.in_(["ENDORSEMENT", "RENEWAL"]), Case.kind.not_in(FIXED))
    return Case.kind.in_(["CLAIM"] if area == "CLAIMS" else ["PAYOUT", "PREMIUM"])


def _aware(at: datetime | None) -> datetime | None:
    return at.replace(tzinfo=UTC) if at and at.tzinfo is None else at


async def _items(s: AsyncSession, area: str, since: datetime) -> list[dashboard.Item]:
    """Lo abierto y lo que ha entrado o se ha cerrado en el periodo."""
    rows = await s.execute(
        select(
            Case.id, Case.kind, Case.status, Case.route, Case.amount, Case.premium, Case.created_at,
            Case.closed_at, Case.queue, Case.sla_due_at, Case.assigned_to,
        ).where(
            _in_area(area),
            or_(Case.closed_at.is_(None), Case.closed_at >= since, Case.created_at >= since),
        )
    )  # fmt: skip
    return [
        dashboard.Item(
            id=r.id, kind=r.kind, status=r.status, route=r.route, amount=float(r.amount or 0),
            premium=float(r.premium or 0), created_at=_aware(r.created_at), closed_at=_aware(r.closed_at),
            queue=r.queue, sla_due_at=_aware(r.sla_due_at), assigned_to=r.assigned_to,
        )
        for r in rows
    ]  # fmt: skip


async def _events(s: AsyncSession, area: str, since: datetime) -> list[dashboard.Event]:
    """La historia entera de los Expedientes con algo en el periodo: pudieron entrar en la cola antes."""
    recent = (
        select(AuditEvent.case_id)
        .join(Case, Case.id == AuditEvent.case_id)
        .where(_in_area(area), AuditEvent.event.in_(EVENTS), AuditEvent.at >= since)
    )
    rows = await s.execute(
        select(
            AuditEvent.case_id, AuditEvent.event, AuditEvent.actor, AuditEvent.at, AuditEvent.details
        ).where(AuditEvent.case_id.in_(recent), AuditEvent.event.in_(EVENTS))
    )
    return [dashboard.Event(r.case_id, r.event, r.actor, _aware(r.at), r.details or {}) for r in rows]


def _signatures(case: Case) -> tuple[int, int]:
    review = (case.data or {}).get("review") or {}
    signed = sum(a["action"] == "APPROVE" for a in review.get("approvals", []))
    return signed, review.get("required", 1)


async def _urgent(s: AsyncSession, pending: Iterable[Case]) -> list[dict[str, Any]]:
    out = []
    for c in list(pending)[:URGENT]:
        signed, required = _signatures(c)
        who = await staffing.person(s, c.assigned_to)
        out.append(
            {
                "id": c.id,
                "kind": c.kind,
                "title": c.title,
                "amount": float(c.amount) if c.amount is not None else None,
                "sla_due_at": _aware(c.sla_due_at),
                "assigned_to": who.name if who else None,
                "reason": next(iter(((c.data or {}).get("decision") or {}).get("reasons", [])), None),
                "signed": signed,
                "required": required,
            }
        )
    return out


async def _people(
    s: AsyncSession,
    area: str,
    items: list[dashboard.Item],
    events: list[dashboard.Event],
    since: datetime,
    now: datetime,
) -> list[dict[str, Any]]:
    """El equipo de hoy y, detrás, quien haya decidido algo en el periodo y ya no esté en él."""
    signed = dashboard.decisions(events, since)
    members = {m.user.username: m for m in await staffing.team(s, [TEAM[area]])}
    out = []
    for username in [*members, *sorted(signed.keys() - members.keys())]:
        m = members.get(username)
        user = m.user if m else await s.get(User, username)
        mine = [i for i in items if i.assigned_to == username and i.status == "PENDING_REVIEW"]
        out.append(
            {
                "username": username,
                "name": user.name if user else username,
                "title": user.title if user else "",
                "in_team": m is not None,
                "available": bool(m and m.user.available),
                "load": m.load if m else 0,
                "open_cases": len(mine),
                "overdue": sum(bool(i.sla_due_at and i.sla_due_at <= now) for i in mine),
                **{k: signed[username][k] if username in signed else 0 for k in dashboard.ACTIONS.values()},
            }
        )
    return out


async def _finance(s: AsyncSession, items: list[dashboard.Item], pending: list[Case], since: datetime) -> Any:
    paid = [
        i for i in items if i.kind == "PAYOUT" and i.status == "PAID" and i.closed_at and i.closed_at >= since
    ]
    transit = [i for i in items if i.status == "IN_TRANSIT"]
    payouts = [c for c in pending if c.kind == "PAYOUT"]
    return {
        "cap": await cap_today(s),
        "second_signature": sum(_signatures(c)[0] > 0 for c in payouts),
        "payouts_waiting": len(payouts),
        "payouts_waiting_amount": float(sum(c.amount or 0 for c in payouts)),
        "paid_automatic": sum(i.amount for i in paid if dashboard.automatic(i)),
        "paid_signed": sum(i.amount for i in paid if not dashboard.automatic(i)),
        "in_transit": len(transit),
        "in_transit_amount": sum(i.amount for i in transit),
        "premiums_waiting": sum(c.kind == "PREMIUM" for c in pending),
    }


@router.get("")
async def summary(
    s: Db,
    area: str | None = None,
    days: Literal["7", "30"] = "30",
    ident: Identity = Depends(viewer),
) -> dict[str, Any]:
    """Sin `area`, la suya. El superusuario puede consultar cualquiera."""
    areas = dashboards_for(ident.roles)
    area = area or areas[0]
    if area not in areas:
        raise HTTPException(403, "Solo puedes ver el resumen de tu área")
    now, zone = datetime.now(UTC), ZoneInfo(config.TIMEZONE)
    today = now.astimezone(zone).date()
    first = today - timedelta(days=int(days) - 1)
    # Días enteros de Madrid: así las cifras cuadran con la suma de la gráfica.
    since = datetime(first.year, first.month, first.day, tzinfo=zone).astimezone(UTC)
    items, events = await _items(s, area, since), await _events(s, area, since)
    waiting = select(Case).where(_in_area(area), Case.status == "PENDING_REVIEW")
    pending = list(await s.scalars(waiting.order_by(Case.sla_due_at, Case.id)))
    labels = {f.label for form in (await forms_now(s)).values() for f in form}
    out: dict[str, Any] = {
        "area": area,
        "areas": areas,
        "days": int(days),
        "at": now,
        "now": dashboard.queue_now(items, now),
        "flow": dashboard.flow(items, since) | dashboard.attention(events, since),
        "daily": dashboard.by_day(items, first, today, zone),
        "kinds": dashboard.by_kind(items, since),
        "reasons": dashboard.reasons(events, since, labels),
        "people": await _people(s, area, items, events, since, now),
        "unsigned": dashboard.unsigned(items, events, since),
        "urgent": await _urgent(s, pending),
    }
    if area == "UNDERWRITING":
        out["quality"] = await kpis_for(s)
    elif area == "CLAIMS":
        out["fraud"] = dashboard.fraud(events, since)
    else:
        out["finance"] = await _finance(s, items, pending, since)
    return out
