"""Lote diario de EIAC: un fichero por aseguradora, bróker, bloque y día, solo si hay movimientos (ADR 030)."""

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import rulebook_store
from ..db import AuditEvent, EiacBatch, OutboxEvent, Policy, Session
from ..rulebook import EiacTerms
from .adapters import eiac
from .canonical.catalogs import Block
from .canonical.events import CloudEvent
from .outbox import EXPORTED, NOT_APPLICABLE, PENDING, REJECTED
from .ports import TransportConnector
from .transport import LocalFileTransport

log = logging.getLogger("aip.interop")
LOCK = "aip:eiac"
CODE = {Block.POLICIES: "POL", Block.RECEIPTS: "REC", Block.CLAIMS: "SIN"}


class NotConfigured(RuntimeError):
    """La Compañía no ha dicho cuáles son sus códigos."""


@dataclass
class _Lot:
    """Los movimientos de un bróker en un bloque, separados por si se pueden entregar."""

    good: list[tuple[OutboxEvent, CloudEvent]] = field(default_factory=list)
    bad: list[tuple[OutboxEvent, CloudEvent | None, list[str]]] = field(default_factory=list)


def end_of(day: date) -> datetime:
    """El primer instante del día siguiente, en hora de España."""
    return datetime.combine(day + timedelta(1), time(), eiac.ZONE).astimezone(UTC)


async def _known(s: AsyncSession) -> set[str]:
    """Pólizas firmadas que el bróker ya tiene: salieron en un lote, o son de antes de que los recibiera."""
    signed = await s.scalars(
        select(Policy.id).where(Policy.signed_at.is_not(None), Policy.status != "REJECTED")
    )
    waiting = await s.scalars(
        select(OutboxEvent.policy_id).where(
            OutboxEvent.event_type == "policy.bound", OutboxEvent.status.in_([PENDING, REJECTED])
        )
    )
    return set(signed) - set(waiting)


def _sort(rows: Sequence[OutboxEvent], block: Block, terms: EiacTerms, known: set[str]) -> _Lot:
    lot = _Lot()
    for row in rows:
        if not row.payload:
            lot.bad.append((row, None, row.errors or ["El movimiento no tiene contenido"]))
            continue
        try:
            event = CloudEvent.model_validate(row.payload)
        except ValueError:
            lot.bad.append((row, None, ["Lo guardado no cumple el CDR"]))
            continue
        writer = _writer(block, terms, row, "COMPROBACION", 1, datetime.now(UTC))
        if errors := [*eiac.quality(event, terms, known), *writer.check(event)]:
            lot.bad.append((row, event, errors))
            continue
        lot.good.append((row, event))
        if event.type == "policy.bound":
            known.add(event.subject)
    return lot


def _writer(
    block: Block, terms: EiacTerms, row: OutboxEvent, lot: str, sequence: int, at: datetime
) -> eiac.EiacTranslator:
    return eiac.EiacTranslator(
        block, terms, company=row.company_id, broker=row.broker_id, lot=lot, sequence=sequence, at=at
    )


async def _deliver(
    s: AsyncSession,
    transport: TransportConnector,
    terms: EiacTerms,
    block: Block,
    day: date,
    rows: list[OutboxEvent],
    events: list[CloudEvent],
    errors: list[dict[str, Any]],
    run_by: str,
    number: int,
) -> EiacBatch:
    """`number`: qué fichero es de esta ejecución. Sin él, los bloques de un bróker se llamarían igual."""
    first, now = rows[0], datetime.now(UTC)
    same = select(func.max(EiacBatch.sequence)).where(
        EiacBatch.company_id == first.company_id,
        EiacBatch.broker_id == first.broker_id,
        EiacBatch.block == block,
        EiacBatch.day == day,
    )
    sequence = (await s.scalar(same) or 0) + 1
    name = f"{day:%Y%m%d}-{first.broker_id}-{CODE[block]}-{sequence}"
    xml = ""
    if first.broker_id in terms.mediadores and events:
        try:
            xml = _writer(block, terms, first, name, sequence, now).translate(events)
            file = eiac.file_name(terms, first.broker_id, now, number)
        except KeyError:  # a un movimiento rechazado le falta un código: no hay fichero, solo el acuse
            xml = ""
    if not xml:
        file = f"{name}.XML"
    if not errors:
        errors = [{"level": 1, "message": x} for x in eiac.structure(xml)]
    path = f"{first.company_id}/{day.isoformat()}/{name}"
    content = xml and f'<?xml version="1.0" encoding="UTF-8"?>\n{xml}'
    ack = await transport.deliver(
        path,
        content.encode(),
        {
            "batch_id": name,
            "file": file,
            "standard": f"EIAC {eiac.VERSION}",
            "company": first.company_id,
            "broker": first.broker_id,
            "block": block,
            "day": day.isoformat(),
            "movements": len(rows),
            "errors": errors,
        },
    )
    batch = EiacBatch(
        id=name,
        company_id=first.company_id,
        broker_id=first.broker_id,
        block=block,
        day=day,
        sequence=sequence,
        status=ack.status,
        movements=len(rows),
        errors=errors,
        content={"xml": content} if content else {},
        sha256=hashlib.sha256(content.encode()).hexdigest(),
        path=f"{path}/{file}",
        run_by=run_by,
        created_at=now,
    )
    s.add(batch)
    for row in rows:
        row.status = EXPORTED if ack.status == "ACCEPTED" else REJECTED
        row.batch_id = name
        row.errors = [e["message"] for e in errors if e.get("subject") in (None, row.subject)]
    await s.flush()
    return batch


async def run_daily_eiac_batch(
    day: date,
    *,
    run_by: str = "sistema",
    retry: bool = False,
    transport: TransportConnector | None = None,
) -> list[EiacBatch]:
    """Exporta lo pendiente hasta el final de `day`. Repetirlo sin movimientos nuevos no hace nada.

    Un movimiento que no pasa la validación va a un lote rechazado, con su motivo, y no detiene a los demás. Con `retry`
    se vuelven a mirar los rechazados: por ejemplo, tras añadir un código que faltaba.
    """
    transport = transport or LocalFileTransport()
    async with Session() as s:
        await s.execute(select(func.pg_advisory_xact_lock(func.hashtext(LOCK))))
        package = rulebook_store.package_of(await rulebook_store.active(s))
        if package.integraciones is None or (terms := package.integraciones.eiac) is None:
            raise NotConfigured("Las reglas en vigor no tienen la parte «eiac» de integraciones.yaml")
        # Lo que se anotó antes de decir que ese bróker no usa EIAC deja de esperar.
        await s.execute(
            update(OutboxEvent)
            .where(OutboxEvent.broker_id.in_(terms.sin_eiac), OutboxEvent.status.in_([PENDING, REJECTED]))
            .values(status=NOT_APPLICABLE)
        )
        wanted = [OutboxEvent.status == PENDING]
        # Rechazado al escribirse: todavía no ha salido en ningún lote.
        rejected = OutboxEvent.status == REJECTED
        wanted.append(rejected if retry else rejected & OutboxEvent.batch_id.is_(None))
        pending = list(
            await s.scalars(
                select(OutboxEvent)
                .where(or_(*wanted), OutboxEvent.block.is_not(None), OutboxEvent.occurred_at < end_of(day))
                .order_by(OutboxEvent.occurred_at, OutboxEvent.id)
            )
        )
        known, out = await _known(s), []
        for broker in sorted({r.broker_id for r in pending}):
            for block in Block:
                rows = [r for r in pending if r.broker_id == broker and r.block == block]
                lot = _sort(rows, block, terms, known)
                if lot.good:
                    good = [r for r, _ in lot.good], [e for _, e in lot.good]
                    out.append(
                        await _deliver(s, transport, terms, block, day, *good, [], run_by, len(out) + 1)
                    )
                if lot.bad:
                    errors = [
                        {"level": 2, "subject": r.subject, "event": r.event_type, "message": why}
                        for r, _, found in lot.bad
                        for why in found
                    ]
                    bad = [r for r, _, _ in lot.bad], [e for _, e, _ in lot.bad if e]
                    out.append(
                        await _deliver(s, transport, terms, block, day, *bad, errors, run_by, len(out) + 1)
                    )
        if out:
            s.add(
                AuditEvent(
                    actor=run_by,
                    event="EIAC_BATCH_RUN",
                    details={"day": str(day), "batches": [b.id for b in out]},
                )
            )
        await s.commit()
    log.info("EIAC %s: %d lotes", day, len(out))
    return out
