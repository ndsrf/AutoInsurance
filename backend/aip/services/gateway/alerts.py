"""Alertas abiertas y quién las ha visto."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from ... import alerting
from ...contracts import Identity, Role
from ...db import Alert, AuditEvent, dump
from ...rules.alerts import ACKNOWLEDGED, CRITICAL, OPEN, RESOLVED
from ...security.access import STAFF
from ...security.identity import require
from ..common import Db

router = APIRouter(prefix="/alerts", tags=["Alertas"])
staff = require(*STAFF)


@router.get("")
async def open_alerts(s: Db, _: Identity = Depends(staff)) -> list[dict[str, Any]]:
    rows = await s.scalars(select(Alert).where(Alert.status != RESOLVED))
    # Primero lo que nadie ha visto y, dentro, lo crítico.
    order = sorted(rows, key=lambda a: (a.status != OPEN, a.severity != CRITICAL, a.opened_at))
    return [dump(a) for a in order]


@router.post("/evaluate")
async def evaluate(_: Identity = Depends(require(Role.GOVERNANCE))) -> dict[str, list[str]]:
    """Mide ahora, sin esperar a la siguiente ronda."""
    return {"notified": await alerting.evaluate()}


@router.post("/{key}/ack")
async def acknowledge(key: str, s: Db, ident: Identity = Depends(staff)) -> dict[str, Any]:
    """La alerta sigue abierta, pero ya no se recuerda. Vuelve a avisar si empeora."""
    row = await s.get(Alert, key, with_for_update=True)
    if row is None or row.status == RESOLVED:
        raise HTTPException(404, "No hay ninguna alerta abierta con esa clave")
    row.status, row.acknowledged_by = ACKNOWLEDGED, ident.sub
    s.add(AuditEvent(actor=ident.sub, event="ALERT_ACK", details={"key": key}))
    await s.commit()
    return dump(row)
