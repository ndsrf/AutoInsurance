"""Resumen de Finanzas: tope diario, transferencias y Kill Switch de pagos."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ... import config, rulebook_store
from ...contracts import Identity
from ...db import DailyPayout, KillSwitch
from ...security.access import OPS
from ...security.identity import require
from ..common import Db
from .deps import http

router = APIRouter(prefix="/finance", tags=["Finanzas"])
viewer = require(*OPS)


async def cap_today(s: AsyncSession) -> dict[str, Any]:
    """Lo que han gastado hoy los pagos automáticos, de lo que permite la Compañía."""
    today = datetime.now(ZoneInfo(config.TIMEZONE)).date()
    used, count = (
        await s.execute(
            select(func.coalesce(func.sum(DailyPayout.amount), 0), func.count()).where(
                DailyPayout.day == today
            )
        )
    ).one()
    limits = rulebook_store.package_of(await rulebook_store.active(s)).pagos.condiciones
    return {
        "day": today.isoformat(),
        "used": float(used),
        "automatic_count": count,
        "daily_cap": limits.tope_diario,
        "max_auto_payout": limits.automatico_hasta,
        "kill_switch": await s.scalar(
            select(KillSwitch.engaged).where(KillSwitch.agent_id == "finance-payout-agent")
        ),
    }


@router.get("/summary")
async def summary(s: Db, _: Identity = Depends(viewer)) -> dict[str, Any]:
    transfers = await http("GET", f"{config.BANK_URL}/transfers")
    return await cap_today(s) | {
        # Reintentos que el banco reconoció por su clave y no volvió a pagar.
        "deduplicated": sum(t["replays"] for t in transfers),
    }


@router.get("/transfers")
async def transfers(_: Identity = Depends(viewer)) -> list[dict[str, Any]]:
    return await http("GET", f"{config.BANK_URL}/transfers")
