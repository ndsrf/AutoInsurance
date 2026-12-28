"""Activity del agente de extracción (tq-llm-agents). No tiene credenciales de PAS ni de banco."""

import asyncio

from sqlalchemy import func, select
from temporalio import activity
from temporalio.exceptions import ApplicationError

from ..contracts import AgentConfig, DocumentRef, Extraction, Kind
from ..db import LlmCall, Session
from ..documents.reader import pages_text
from ..llm.client import extract
from ..security.crypto import KeyDestroyed
from ..storage import IntegrityError, load_document
from .core import kill_switch_engaged


@activity.defn
async def extract_document(kind: Kind, doc: DocumentRef, cfg: AgentConfig) -> Extraction:
    if await kill_switch_engaged(cfg.agent_id):
        raise ApplicationError(
            "Kill Switch activado para este agente", type="KillSwitchActive", non_retryable=True
        )
    workflow_id = activity.info().workflow_id
    budget = int(cfg.thresholds.get("token_budget", 0))

    async def reserve(estimate: int) -> None:
        async with Session() as s:
            used = await s.scalar(
                select(func.coalesce(func.sum(LlmCall.tokens_in + LlmCall.tokens_out), 0)).where(
                    LlmCall.workflow_id == workflow_id
                )
            )
        if used + estimate > budget:
            raise ApplicationError(
                f"Presupuesto de tokens agotado: {used} usados + {estimate} previstos > {budget}",
                type="TokenBudgetExceeded",
                non_retryable=True,
            )

    try:
        data = await load_document(doc)
    except (IntegrityError, KeyDestroyed) as e:
        raise ApplicationError(
            f"Documento no legible: {e}", type="DocumentIntegrity", non_retryable=True
        ) from e
    pages = await asyncio.to_thread(pages_text, data)
    result, latency = await extract(cfg, kind, pages, reserve)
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
