"""Resumen de Finanzas: tope diario, transferencias y Kill Switch de pagos."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from ... import config
from ...contracts import Identity, Role
from ...db import AgentVersion, DailyPayout, KillSwitch
from ...security.identity import require
from ..common import Db
from .deps import http

router = APIRouter(prefix="/finance", tags=["Finanzas"])
viewer = require(Role.FINANCE, Role.CLAIMS, Role.GOVERNANCE)


@router.get("/summary")
async def summary(s: Db, _: Identity = Depends(viewer)) -> dict[str, Any]:
    today = datetime.now(ZoneInfo(config.TIMEZONE)).date()
    used, count = (
        await s.execute(
            select(func.coalesce(func.sum(DailyPayout.amount), 0), func.count()).where(
                DailyPayout.day == today
            )
        )
    ).one()
    limits = await s.scalar(
        select(AgentVersion.thresholds).where(
            AgentVersion.agent_id == "finance-payout-agent", AgentVersion.status == "active"
        )
    )
    transfers = await http("GET", f"{config.BANK_URL}/transfers")
    return {
        "day": today.isoformat(),
        "used": float(used),
        "automatic_count": count,
        "daily_cap": limits["daily_cap"],
        "max_auto_payout": limits["max_auto_payout"],
        "kill_switch": await s.scalar(
            select(KillSwitch.engaged).where(KillSwitch.agent_id == "finance-payout-agent")
        ),
        # Reintentos que el banco reconoció por su clave y no volvió a pagar.
        "deduplicated": sum(t["replays"] for t in transfers),
    }


@router.get("/transfers")
async def transfers(_: Identity = Depends(viewer)) -> list[dict[str, Any]]:
    return await http("GET", f"{config.BANK_URL}/transfers")
