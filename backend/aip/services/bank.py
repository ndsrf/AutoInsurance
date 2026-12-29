"""Mock de la API bancaria y del ERP contable."""

import uuid
from decimal import Decimal
from typing import Any, Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .. import config
from ..db import (
    BankAccount,
    BankChaos,
    BankIdempotency,
    ErpEntry,
    IncomingTransfer,
    Transfer,
    dump,
    idempotent,
)
from ..reference import SANCTIONED
from .common import Db, IdempotencyKey, api_key, make_app

app = make_app("Mock Banco + ERP", "Transferencias con deduplicación estricta por Idempotency-Key.")
secured = [Depends(api_key(config.BANK_API_KEY))]


class TransferOrder(BaseModel):
    beneficiary: str
    iban: str
    amount: float = Field(gt=0)
    concept: str


class AccountCheck(BaseModel):
    iban: str
    holder: str


class Incoming(BaseModel):
    reference: str
    amount: float = Field(gt=0)
    status: Literal["IN_TRANSIT", "CONFIRMED"]


class Entry(BaseModel):
    account: str
    reference: str
    amount: float


@app.post("/transfers", tags=["Pagos"], status_code=201, dependencies=secured)
async def create_transfer(body: TransferOrder, s: Db, key: IdempotencyKey) -> dict[str, Any]:
    async def execute() -> dict[str, Any]:
        t = Transfer(
            id=f"TRX-{uuid.uuid4().hex[:10].upper()}",
            idempotency_key=key,
            beneficiary=body.beneficiary,
            iban=body.iban,
            amount=Decimal(str(body.amount)),
            concept=body.concept,
            status="SETTLED",
        )
        s.add(t)
        await s.flush()
        await s.refresh(t)
        return dump(t)

    result, replay = await idempotent(s, BankIdempotency, key, body.model_dump(), execute)
    if not replay:
        chaos = await s.get(BankChaos, 1, with_for_update=True)
        if chaos and chaos.lose_next_responses > 0:
            chaos.lose_next_responses -= 1
            await s.commit()
            # El dinero ya salió: solo se pierde la respuesta.
            raise HTTPException(504, "Tiempo de espera agotado (fallo simulado tras ejecutar)")
    return result | {"replayed": replay}


@app.get("/transfers", tags=["Pagos"])
async def transfers(s: Db) -> list[dict[str, Any]]:
    rows = await s.execute(
        select(Transfer, BankIdempotency.replays)
        .join(BankIdempotency, BankIdempotency.key == Transfer.idempotency_key)
        .order_by(Transfer.at.desc())
        .limit(200)
    )
    return [dump(t) | {"replays": n} for t, n in rows]


@app.get("/transfers/{key}", tags=["Pagos"], dependencies=secured)
async def transfer_by_key(key: str, s: Db) -> dict[str, Any]:
    row = await s.scalar(select(Transfer).where(Transfer.idempotency_key == key))
    if row is None:
        raise HTTPException(404, "No se ha ordenado ninguna transferencia con esa clave")
    return dump(row)


@app.post("/accounts/verify", tags=["Pagos"], dependencies=secured)
async def verify_account(body: AccountCheck, s: Db) -> dict[str, Any]:
    """`holder_match` es null si el banco no conoce la cuenta."""
    acc = await s.get(BankAccount, body.iban)
    match = None if acc is None else acc.holder.casefold() == body.holder.strip().casefold()
    return {"holder_match": match}


@app.post("/sanctions/check", tags=["Pagos"], dependencies=secured)
async def sanctions(body: AccountCheck) -> dict[str, Any]:
    name = body.holder.casefold()
    return {"sanctioned": any(x.casefold() in name for x in SANCTIONED)}


@app.get("/incoming", tags=["Cobros"])
async def incoming_list(s: Db) -> list[dict[str, Any]]:
    rows = await s.scalars(select(IncomingTransfer).order_by(IncomingTransfer.at.desc()).limit(200))
    return [dump(r) for r in rows]


@app.get("/incoming/{reference}", tags=["Cobros"])
async def incoming(reference: str, s: Db) -> dict[str, Any]:
    row = await s.get(IncomingTransfer, reference)
    return dump(row) if row else {"reference": reference, "status": "NOT_FOUND", "amount": None}


@app.post("/erp/entries", tags=["ERP"], status_code=201, dependencies=secured)
async def erp_entry(body: Entry, s: Db, key: IdempotencyKey) -> dict[str, Any]:
    async def execute() -> dict[str, Any]:
        e = ErpEntry(
            idempotency_key=key,
            account=body.account,
            reference=body.reference,
            amount=Decimal(str(body.amount)),
        )
        s.add(e)
        await s.flush()
        await s.refresh(e)
        return dump(e)

    result, replay = await idempotent(s, BankIdempotency, key, body.model_dump(), execute)
    return result | {"replayed": replay}


@app.get("/erp/entries", tags=["ERP"])
async def erp_entries(s: Db) -> list[dict[str, Any]]:
    return [dump(e) for e in await s.scalars(select(ErpEntry).order_by(ErpEntry.id.desc()).limit(200))]


@app.post("/demo/incoming", tags=["Demo"], status_code=201)
async def simulate_incoming(body: Incoming, s: Db) -> dict[str, Any]:
    """Simula una transferencia entrante de un bróker."""
    await s.merge(
        IncomingTransfer(
            reference=body.reference,
            amount=Decimal(str(body.amount)),
            status=body.status,
            at=func.now(),
        )
    )
    await s.commit()
    return body.model_dump()


@app.post("/demo/incoming/{reference}/confirm", tags=["Demo"])
async def confirm_incoming(reference: str, s: Db) -> dict[str, Any]:
    row = await s.get(IncomingTransfer, reference)
    if row is None:
        raise HTTPException(404, "No hay ninguna transferencia con esa referencia")
    row.status = "CONFIRMED"
    await s.commit()
    return dump(row)


@app.post("/demo/lose-next-response", tags=["Demo"])
async def lose_next_response(s: Db) -> dict[str, Any]:
    """La próxima transferencia se ejecuta, pero su respuesta se pierde."""
    await s.merge(BankChaos(id=1, lose_next_responses=1))
    await s.commit()
    return {"lose_next_responses": 1}
