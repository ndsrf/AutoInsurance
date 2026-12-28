"""Archivo WORM: copia los Event Histories cerrados a MinIO con Object Lock.

Proceso propio: `python -m aip.archiver`. Admite varias copias, que se reparten los expedientes.
"""

import asyncio
import json
import logging
from datetime import UTC, datetime

from minio.error import S3Error
from sqlalchemy import func, select
from temporalio.client import WorkflowExecutionStatus
from temporalio.service import RPCError

from .db import AuditEvent, Case, LlmCall, Session, dump
from .storage import archive
from .temporal import connect

log = logging.getLogger("aip.archiver")
PERIOD_SECONDS = 15
BATCH = 50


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
        calls = await s.scalars(select(LlmCall).where(LlmCall.workflow_id == case_id))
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
