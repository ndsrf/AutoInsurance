"""Envío de los eventos a las Integraciones de salida, con reintentos. Nunca dentro de un workflow."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .. import rulebook_store
from ..db import Delivery, OutboxEvent, Session
from ..rulebook import Package
from .adapters.remote_http import IntegrationError, RemoteHttpTranslator
from .canonical.events import CloudEvent

log = logging.getLogger("aip.interop")
PENDING = "PENDING"
MAX_ATTEMPTS = 12
FIRST_WAIT, LONGEST_WAIT = timedelta(seconds=30), timedelta(hours=6)
AT_ONCE = 50


def wait_after(attempts: int) -> timedelta:
    return min(FIRST_WAIT * 2 ** (attempts - 1), LONGEST_WAIT)


async def _rules(s: AsyncSession) -> Package:
    return rulebook_store.package_of(await rulebook_store.active(s))


async def fan_out() -> int:
    """Decide a qué Integraciones va cada evento nuevo, con las reglas que rigen ahora."""
    async with Session() as s:
        package, now, made = await _rules(s), datetime.now(UTC), 0
        new = select(OutboxEvent).where(OutboxEvent.fanned_out.is_(False)).order_by(OutboxEvent.id).limit(500)
        for event in list(await s.scalars(new.with_for_update(skip_locked=True))):
            for i in getattr(package.integraciones, "lista", []):
                if i.wants(event.event_type, event.broker_id):
                    await s.execute(
                        insert(Delivery)
                        .values(
                            connector_id=i.id, outbox_id=event.id, status=PENDING, attempts=0, next_at=now
                        )
                        .on_conflict_do_nothing()
                    )
                    made += 1
            event.fanned_out = True
        await s.commit()
    return made


async def _send(delivery_id: int) -> None:
    async with Session() as s:
        d = await s.scalar(
            select(Delivery)
            .where(Delivery.id == delivery_id, Delivery.status == PENDING)
            .with_for_update(skip_locked=True)
        )
        if d is None:
            return
        row = await s.get(OutboxEvent, d.outbox_id)
        d.attempts += 1
        integration = (await _rules(s)).integration(d.connector_id)
        try:
            if integration is None or not integration.outbound:
                raise IntegrationError("ya no está en las reglas")
            if row is None or not row.payload:
                raise IntegrationError("el contenido se ha borrado")
            ack = await RemoteHttpTranslator(integration).deliver(CloudEvent.model_validate(row.payload))
            d.status, d.reference = ack.status, (ack.reference or "")[:100] or None
            d.detail = "; ".join(ack.errors)[:500] or None
        except IntegrationError as e:
            _failed(d, e)
        await s.commit()


def _failed(d: Delivery, e: IntegrationError) -> None:
    d.detail = str(e)[:500]
    if not e.retry or d.attempts >= MAX_ATTEMPTS:
        d.status = "REJECTED"
        if e.retry:
            d.detail = f"sin éxito tras {d.attempts} intentos: {d.detail}"
    else:
        d.next_at = datetime.now(UTC) + wait_after(d.attempts)


async def send_due() -> int:
    """Lo que toca enviar. Un servicio lento no retrasa a los demás: cada uno va por su lado."""
    async with Session() as s:
        due = list(
            await s.execute(
                select(Delivery.id, Delivery.connector_id)
                .where(Delivery.status == PENDING, Delivery.next_at <= datetime.now(UTC))
                .order_by(Delivery.id)
                .limit(AT_ONCE)
            )
        )
    queues: dict[str, list[int]] = {}
    for delivery_id, connector in due:
        queues.setdefault(connector, []).append(delivery_id)

    async def drain(ids: list[int]) -> None:
        for delivery_id in ids:
            await _send(delivery_id)

    for connector, result in zip(
        queues, await asyncio.gather(*map(drain, queues.values()), return_exceptions=True), strict=True
    ):
        if isinstance(result, BaseException):
            log.error(
                "Integración %s: no se ha podido anotar el envío (%s)", connector, type(result).__name__
            )
    return len(due)
