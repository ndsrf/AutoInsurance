"""Activity que lee los documentos (tq-llm-agents). No tiene credenciales de PAS ni de banco."""

from temporalio import activity
from temporalio.exceptions import ApplicationError

from ..contracts import AgentConfig, DocumentRef, Extraction, Kind
from ..db import LlmCall, Session
from ..llm.reading import read_document
from ..security.crypto import KeyDestroyed
from ..storage import IntegrityError, load_document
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
    result, latency = await read_document(cfg, kind, data, reserve)
    if result.provider == "none":
        return result
    async with Session() as s:
        s.add(
            LlmCall(
                workflow_id=workflow_id,
                agent_id=cfg.agent_id,
                config_version=cfg.version,
                prompt_version=cfg.prompt_version,
                provider=result.provider,
                model=result.model,
                document_sha256=doc.sha256,
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                latency_ms=latency,
            )
        )
        await s.commit()
    return result


ACTIVITIES = [extract_document]
