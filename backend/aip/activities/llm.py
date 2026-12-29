"""Activity que lee los documentos (tq-llm-agents). No tiene credenciales de PAS ni de banco."""

from dataclasses import asdict

from temporalio import activity
from temporalio.exceptions import ApplicationError

from ..contracts import AgentConfig, DocumentRef, Extraction, Kind
from ..db import LlmCall, Session
from ..llm.client import Attempt
from ..llm.reading import read_document
from ..security.crypto import KeyDestroyed, key_id_for
from ..storage import IntegrityError, load_document, store_trace
from .budget import check_kill_switch, reservation


@activity.defn
async def extract_document(kind: Kind, doc: DocumentRef, cfg: AgentConfig) -> Extraction:
    await check_kill_switch(cfg.agent_id)
    workflow_id = activity.info().workflow_id
    reserve = reservation(cfg, workflow_id)

    try:
        data = await load_document(doc)
    except (IntegrityError, KeyDestroyed) as e:
        raise ApplicationError(
            f"Documento no legible: {e}", type="DocumentIntegrity", non_retryable=True
        ) from e

    async def trace(a: Attempt) -> None:
        """Deja constancia de cada llamada, también de las que fallan y pasan al respaldo."""
        key_id = key_id_for(workflow_id)
        uri, digest = await store_trace(key_id, asdict(a) | {"prompt_version": cfg.prompt_version})
        async with Session() as s:
            s.add(
                LlmCall(
                    workflow_id=workflow_id,
                    agent_id=cfg.agent_id,
                    config_version=cfg.version,
                    prompt_version=cfg.prompt_version,
                    provider=a.provider,
                    model=a.model,
                    document_sha256=doc.sha256,
                    tokens_in=a.tokens_in,
                    tokens_out=a.tokens_out,
                    latency_ms=a.latency_ms,
                    error=a.error,
                    trace_uri=uri,
                    trace_sha256=digest,
                )
            )
            await s.commit()

    result, _ = await read_document(cfg, kind, data, reserve, trace)
    return result


ACTIVITIES = [extract_document]
