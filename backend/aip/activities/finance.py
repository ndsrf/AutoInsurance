"""Activities financieras (tq-finance-payouts). Único pool con la clave del banco."""

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, text
from temporalio import activity
from temporalio.exceptions import ApplicationError

from .. import config
from ..contracts import PayoutInput
from ..db import Case, DailyPayout, Session
from ..rules.finance import payout_key, valid_iban
from .core import kill_switch_engaged
from .http import call


def _headers(key: str | None = None) -> dict[str, str]:
    return {"X-Api-Key": config.BANK_API_KEY} | ({"Idempotency-Key": key} if key else {})


@activity.defn
async def validate_payout(order: PayoutInput) -> dict[str, Any]:
    async with Session() as s:
        claim = await s.get(Case, order.claim_id)
    account = {"iban": order.iban, "holder": order.beneficiary}
    ok = valid_iban(order.iban)
    holder: dict[str, Any] = {"holder_match": None}
    if ok:
        holder = await call("POST", f"{config.BANK_URL}/accounts/verify", json=account, headers=_headers())
    listed = await call("POST", f"{config.BANK_URL}/sanctions/check", json=account, headers=_headers())
    return {
        "claim_status": claim.status if claim else "UNKNOWN",
        "iban_valid": ok,
        **holder,
        **listed,
    }


@activity.defn
async def reserve_daily_cap(day: str, amount: float, cap: float) -> bool:
    """Reserva atómica contra el tope diario. False si no queda margen."""
    workflow_id = activity.info().workflow_id
    d, value = date.fromisoformat(day), Decimal(str(amount))
    async with Session() as s:
        await s.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"daily-payouts:{day}"})
        if await s.get(DailyPayout, workflow_id):
            return True
        used = await s.scalar(
            select(func.coalesce(func.sum(DailyPayout.amount), 0)).where(DailyPayout.day == d)
        )
        if used + value > Decimal(str(cap)):
            return False
        s.add(DailyPayout(workflow_id=workflow_id, day=d, amount=value))
        await s.commit()
    return True


@activity.defn
async def release_daily_cap() -> None:
    async with Session() as s:
        await s.execute(delete(DailyPayout).where(DailyPayout.workflow_id == activity.info().workflow_id))
        await s.commit()


@activity.defn
async def execute_transfer(order: PayoutInput, automatic: bool, agent_id: str) -> dict[str, Any]:
    """Ordena la transferencia. El Kill Switch se lee aquí, en el último instante."""
    key = payout_key(order.claim_id)
    if automatic and await kill_switch_engaged(agent_id):
        # Un intento anterior pudo ejecutarla y perder la respuesta: parar ahora no la deshace.
        if sent := await call(
            "GET", f"{config.BANK_URL}/transfers/{key}", headers=_headers(), missing_ok=True
        ):
            return sent | {"replayed": True}
        raise ApplicationError("Kill Switch de pagos activado", type="KillSwitchActive", non_retryable=True)
    return await call(
        "POST",
        f"{config.BANK_URL}/transfers",
        json={
            "beneficiary": order.beneficiary,
            "iban": order.iban,
            "amount": order.amount,
            "concept": f"Siniestro {order.claim_id}",
        },
        headers=_headers(key),
    )


@activity.defn
async def post_erp_entry(account: str, reference: str, amount: float, step: str = "erp") -> dict[str, Any]:
    """`step`: distingue los asientos de un mismo Expediente."""
    return await call(
        "POST",
        f"{config.BANK_URL}/erp/entries",
        json={"account": account, "reference": reference, "amount": amount},
        headers=_headers(f"{activity.info().workflow_id}:{step}"),
    )


@activity.defn
async def get_incoming_transfer(reference: str) -> dict[str, Any]:
    return await call("GET", f"{config.BANK_URL}/incoming/{reference}")


ACTIVITIES = [
    validate_payout,
    reserve_daily_cap,
    release_daily_cap,
    execute_transfer,
    post_erp_entry,
    get_incoming_transfer,
]
