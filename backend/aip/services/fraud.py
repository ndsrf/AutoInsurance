"""Mock del motor externo de fraude. Recuerda facturas para detectar duplicados."""

from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select, text

from ..db import FraudCheck, dump
from ..reference import KNOWN_INVOICE
from .common import Db, make_app

app = make_app("Mock Motor de Fraude", "Score, semáforo, duplicidades y derivación a SIU.")

EARLY_CLAIM_DAYS = 15
HIGH_AMOUNT = 20_000


class ClaimCheck(BaseModel):
    claim_id: str
    policy_id: str
    invoice: str | None = None
    amount: float
    occurred: date | None = None
    policy_start: date


@app.post("/score", tags=["Fraude"])
async def score(body: ClaimCheck, s: Db) -> dict[str, Any]:
    """Repetir la misma consulta devuelve el mismo resultado; con datos corregidos, se recalcula."""
    amount = Decimal(str(body.amount))
    # Dos partes simultáneos con la misma factura se evalúan en serie.
    await s.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": body.invoice or ""})
    existing = await s.get(FraudCheck, body.claim_id)
    if existing and existing.invoice == body.invoice and existing.amount == amount:
        return existing.result
    value, alerts = 0.04, []
    if body.invoice:
        previous = await s.scalar(
            select(FraudCheck.claim_id)
            .where(FraudCheck.invoice == body.invoice, FraudCheck.claim_id != body.claim_id)
            .limit(1)
        )
        if previous or body.invoice == KNOWN_INVOICE:
            value += 0.88
            alerts.append(
                f"Factura {body.invoice} ya presentada en "
                + (previous or "otra aseguradora (base sectorial)")
            )
    if body.occurred and 0 <= (body.occurred - body.policy_start).days <= EARLY_CLAIM_DAYS:
        value += 0.35
        alerts.append(f"Siniestro en los primeros {EARLY_CLAIM_DAYS} días de vigencia")
    if body.amount > HIGH_AMOUNT:
        value += 0.3
        alerts.append("Importe atípico para el ramo")
    value = round(min(value, 0.99), 2)
    level = "RED" if value >= 0.7 else "AMBER" if value >= 0.3 else "GREEN"
    result = {"score": value, "level": level, "alerts": alerts, "refer_to_siu": level == "RED"}
    await s.merge(
        FraudCheck(
            claim_id=body.claim_id,
            invoice=body.invoice,
            policy_id=body.policy_id,
            amount=amount,
            result=result,
        )
    )
    await s.commit()
    return result


@app.get("/checks", tags=["Fraude"])
async def checks(s: Db) -> list[dict[str, Any]]:
    return [dump(r) for r in await s.scalars(select(FraudCheck).order_by(FraudCheck.at.desc()).limit(200))]
