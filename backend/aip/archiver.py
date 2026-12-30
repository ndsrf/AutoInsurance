"""Archivo WORM: copia los Event Histories cerrados a MinIO con Object Lock.

Proceso propio: `python -m aip.archiver`. Admite varias copias, que se reparten los expedientes.
"""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta

from minio.error import S3Error
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from temporalio.client import WorkflowExecutionStatus
from temporalio.service import RPCError

from . import alerting, config, langfuse
from .db import ArchiveMark, AuditEvent, Case, DataKey, LlmCall, Session, calls_about, dump
from .storage import UNFILED, archive
from .temporal import connect

log = logging.getLogger("aip.archiver")
PERIOD_SECONDS = 15
BATCH = 50
SEGMENT = 500


async def archive_case(case_id: str) -> bool:
    async with Session() as s:
        # El bloqueo dura hasta el commit. No bloquea la fila: el portal puede seguir usándola.
        lock = func.pg_try_advisory_xact_lock(func.hashtext(f"archive:{case_id}"))
        if not await s.scalar(select(lock)):
            return False
        case = await s.get(Case, case_id)
        if case.archived_at:  # otra copia lo archivó después de que esta leyera la lista
            return False
        client = await connect(case.namespace)
        handle = client.get_workflow_handle(case_id)
        info = await handle.describe()
        if info.status == WorkflowExecutionStatus.RUNNING:
            return False
        # El historial se guarda tal cual, con los payloads cifrados: destruir la clave
        # del cliente también vuelve ilegible el archivo inmutable.
        history = await handle.fetch_history()
        calls = await s.scalars(select(LlmCall).where(calls_about(case_id)))
        events = await s.scalars(
            select(AuditEvent).where(AuditEvent.case_id == case_id).order_by(AuditEvent.id)
        )
        record = {
            "workflow_id": case_id,
            "run_id": info.run_id,
            "namespace": case.namespace,
            "status": info.status.name if info.status else None,
            "document_sha256": (case.document or {}).get("sha256"),
            "llm_calls": [dump(c) for c in calls],
            "audit": [{"at": e.at.isoformat(), "actor": e.actor, "event": e.event} for e in events],
            "history": json.loads(history.to_json()),
        }
        name = f"{case.namespace}/{case_id}/{info.run_id}.json"
        await archive(name, json.dumps(record, ensure_ascii=False).encode())
        case.archived_at = datetime.now(UTC)
        await s.commit()
    return True


async def archive_audit() -> int:
    """Copia a WORM, por tramos, todo el registro de auditoría: también lo que no es de un Expediente."""
    async with Session() as s:
        if not await s.scalar(select(func.pg_try_advisory_xact_lock(func.hashtext("archive:audit")))):
            return 0
        done = await s.scalar(select(ArchiveMark.position).where(ArchiveMark.name == "audit")) or 0
        rows = list(
            await s.scalars(
                select(AuditEvent)
                .where(AuditEvent.chain_seq > done)
                .order_by(AuditEvent.chain_seq)
                .limit(SEGMENT)
            )
        )
        if not rows:
            return 0
        first, last = rows[0].chain_seq, rows[-1].chain_seq
        body = json.dumps([dump(r, "dedupe_key") for r in rows], ensure_ascii=False, default=str)
        await archive(f"audit/{first:012d}-{last:012d}.json", body.encode())
        await s.merge(ArchiveMark(name="audit", position=last))
        await s.commit()
    return len(rows)


async def expire_unfiled_traces(now: datetime) -> int:
    """Destruye las claves de las trazas sin Expediente que han cumplido su plazo."""
    async with Session() as s:
        done = await s.execute(
            update(DataKey)
            .where(
                DataKey.key_id.like(f"{UNFILED}%"),
                DataKey.created_at < now - timedelta(days=config.UNFILED_TRACE_DAYS),
                DataKey.destroyed_at.is_(None),
            )
            .values(wrapped=None, destroyed_at=now)
        )
        await s.commit()
    return done.rowcount


async def archive_loop() -> None:
    while True:
        archived = 0
        async with Session() as s:
            pending = list(
                await s.scalars(
                    select(Case.id)
                    .where(
                        Case.closed_at.is_not(None),
                        Case.archived_at.is_(None),
                        Case.seeded.is_(False),
                    )
                    .order_by(Case.closed_at)
                    .limit(BATCH)
                )
            )
        await expire_unfiled_traces(datetime.now(UTC))
        try:
            async with Session() as s:
                await langfuse.expire(s, datetime.now(UTC))
        except langfuse.Unavailable as e:
            log.warning("Copias pendientes de borrar: %s", e)
        try:
            await alerting.evaluate()
        except SQLAlchemyError as e:
            log.warning("No se han podido evaluar las alertas: %s", e)
        try:
            await archive_audit()
        except (S3Error, OSError) as e:
            log.warning("Auditoría pendiente de archivar: %s", e)
        for case_id in pending:
            try:
                archived += await archive_case(case_id)
            except (S3Error, OSError, RuntimeError, RPCError) as e:
                log.warning("Archivo WORM pendiente para %s: %s", case_id, e)
        # Con un lote lleno queda trabajo atrasado: sigue sin esperar.
        if not archived or len(pending) < BATCH:
            await asyncio.sleep(PERIOD_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(archive_loop())
