"""Archivo WORM: copia los Event Histories cerrados a MinIO con Object Lock."""

import asyncio
import json
import logging
from datetime import UTC, datetime

from minio.error import S3Error
from sqlalchemy import select
from temporalio.client import WorkflowExecutionStatus

from .db import AuditEvent, Case, LlmCall, Session, dump
from .storage import archive
from .temporal import connect

log = logging.getLogger("aip.archiver")
PERIOD_SECONDS = 15


async def archive_case(case_id: str) -> bool:
    async with Session() as s:
        case = await s.get(Case, case_id)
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
        async with Session() as s:
            pending = list(
                await s.scalars(
                    select(Case.id)
                    .where(
                        Case.closed_at.is_not(None),
                        Case.archived_at.is_(None),
                        Case.seeded.is_(False),
                    )
                    .limit(50)
                )
            )
        for case_id in pending:
            try:
                await archive_case(case_id)
            except (S3Error, OSError, RuntimeError) as e:
                log.warning("Archivo WORM pendiente para %s: %s", case_id, e)
        await asyncio.sleep(PERIOD_SECONDS)
