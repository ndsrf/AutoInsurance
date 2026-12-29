"""Mock PAS (Policy Administration System) con estado persistente e idempotencia."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, lines
from ..db import Endorsement, PasIdempotency, Policy, PolicySequence, dump, idempotent
from .common import Db, IdempotencyKey, api_key, make_app

app = make_app("Mock PAS", "Pólizas y suplementos. Las escrituras exigen X-Api-Key e Idempotency-Key.")
write = [Depends(api_key(config.PAS_API_KEY))]


class NewPolicy(BaseModel):
    lob: str = Field(pattern=lines.KIND)
    broker_id: str
    holder_name: str
    holder_nif: str
    terms: dict[str, Any]
    premium: float = Field(gt=0)
    deductible: float = Field(default=0, ge=0)
    effective_from: date
    source_case: str
    product_version: str | None = None
    rules_version: str | None = None


class NewEndorsement(BaseModel):
    changes: dict[str, Any] = Field(min_length=1)
    premium_delta: float
    source_case: str


class PremiumPayment(BaseModel):
    amount: float = Field(gt=0)
    bank_reference: str | None = None
    source_case: str


class Signature(BaseModel):
    action: Literal["SIGN", "REJECT"] = "SIGN"


def policy_view(p: Policy) -> dict[str, Any]:
    signed = p.signed_at is not None and p.status != "REJECTED"
    return dump(p) | {"in_force": signed and date.today() <= p.effective_to}


def _settle(row: Policy | Endorsement) -> None:
    """Firma y cobro son independientes; PREMIUM_PAID exige ambas."""
    if row.signed_at:
        row.status = "PREMIUM_PAID" if row.premium_paid_at else "SIGNED"


async def _find(s: AsyncSession, reference: str) -> Policy | Endorsement:
    model = Endorsement if reference.startswith("END-") else Policy
    row = await s.get(model, reference, with_for_update=True)
    if row is None:
        raise HTTPException(404, f"{reference} no existe en el PAS")
    return row


@app.get("/policies", tags=["Consulta"])
async def list_policies(s: Db) -> list[dict[str, Any]]:
    return [
        policy_view(p) for p in await s.scalars(select(Policy).order_by(Policy.created_at.desc(), Policy.id))
    ]


@app.get("/policies/{policy_id}", tags=["Consulta"])
async def get_policy(policy_id: str, s: Db) -> dict[str, Any]:
    p = await s.get(Policy, policy_id)
    if p is None:
        raise HTTPException(404, "Póliza inexistente")
    return policy_view(p)


@app.get("/endorsements", tags=["Consulta"])
async def list_endorsements(s: Db) -> list[dict[str, Any]]:
    return [dump(e) for e in await s.scalars(select(Endorsement).order_by(Endorsement.created_at.desc()))]


@app.get("/receivables/{reference}", tags=["Consulta"])
async def receivable(reference: str, s: Db) -> dict[str, Any]:
    """Prima pendiente de una póliza o suplemento."""
    row = await _find(s, reference)
    end = isinstance(row, Endorsement)
    parent = await s.get(Policy, row.policy_id) if end else row
    return {
        "reference": reference,
        "policy_id": parent.id,
        "expected": float(row.premium_delta if end else row.premium),
        "paid": row.premium_paid_at is not None,
        "status": row.status,
        "holder_name": parent.holder_name,
        "holder_nif": parent.holder_nif,
    }


@app.post("/policies", tags=["Escritura"], status_code=201, dependencies=write)
async def create_policy(body: NewPolicy, s: Db, key: IdempotencyKey) -> dict[str, Any]:
    async def execute() -> dict[str, Any]:
        seq = PolicySequence()
        s.add(seq)
        await s.flush()
        p = Policy(
            **body.model_dump(exclude={"premium", "deductible"}),
            id=f"POL-{date.today().year}-{seq.id}",
            premium=Decimal(str(body.premium)),
            deductible=Decimal(str(body.deductible)),
            effective_to=body.effective_from + timedelta(days=365),
            status="PENDING_SIGNATURE",
        )
        s.add(p)
        await s.flush()
        await s.refresh(p)
        return policy_view(p)

    # Sin los nulos, la huella de una petición antigua no cambia al añadir campos opcionales.
    payload = body.model_dump(mode="json", exclude_none=True)
    result, replay = await idempotent(s, PasIdempotency, key, payload, execute)
    return result | {"replayed": replay}


@app.post("/policies/{policy_id}/endorsements", tags=["Escritura"], status_code=201, dependencies=write)
async def create_endorsement(
    policy_id: str, body: NewEndorsement, s: Db, key: IdempotencyKey
) -> dict[str, Any]:
    async def execute() -> dict[str, Any]:
        p = await _find(s, policy_id)
        if not policy_view(p)["in_force"]:
            raise HTTPException(409, "La póliza no está firmada y vigente")
        seq = PolicySequence()
        s.add(seq)
        await s.flush()
        e = Endorsement(
            id=f"END-{date.today().year}-{seq.id}",
            policy_id=policy_id,
            status="PENDING_SIGNATURE",
            changes=body.changes,
            premium_delta=Decimal(str(body.premium_delta)),
            source_case=body.source_case,
        )
        s.add(e)
        await s.flush()
        await s.refresh(e)
        return dump(e)

    payload = {"policy_id": policy_id, **body.model_dump(mode="json")}
    result, replay = await idempotent(s, PasIdempotency, key, payload, execute)
    return result | {"replayed": replay}


@app.post("/receivables/{reference}/payment", tags=["Escritura"], dependencies=write)
async def register_payment(
    reference: str, body: PremiumPayment, s: Db, key: IdempotencyKey
) -> dict[str, Any]:
    async def execute() -> dict[str, Any]:
        row = await _find(s, reference)
        if row.status == "REJECTED":
            raise HTTPException(409, f"{reference} está rechazada")
        if row.premium_paid_at:
            raise HTTPException(409, f"La prima de {reference} ya consta cobrada")
        row.premium_paid_at = datetime.now(UTC)
        _settle(row)
        await s.flush()
        return {"reference": reference, "status": row.status, "premium_paid": True}

    payload = {"reference": reference, **body.model_dump(mode="json")}
    result, replay = await idempotent(s, PasIdempotency, key, payload, execute)
    return result | {"replayed": replay}


@app.post("/demo/sign/{reference}", tags=["Demo"])
async def simulate_signature(reference: str, body: Signature, s: Db) -> dict[str, Any]:
    """Simula el circuito externo de firma. Un suplemento firmado se aplica a la póliza."""
    row = await _find(s, reference)
    if row.status != "PENDING_SIGNATURE":
        raise HTTPException(409, f"{reference} no está pendiente de firma ({row.status})")
    if body.action == "REJECT":
        row.status = "REJECTED"
    else:
        row.signed_at = datetime.now(UTC)
        _settle(row)
        if isinstance(row, Endorsement):
            policy = await _find(s, row.policy_id)
            policy.terms = {**policy.terms, **row.changes}
            policy.premium += row.premium_delta
    await s.commit()
    return {"reference": reference, "status": row.status}
