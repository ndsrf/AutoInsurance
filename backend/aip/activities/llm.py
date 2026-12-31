"""Activities que llaman al modelo (tq-llm-agents): leer un documento, elegir una Consulta, encajar un texto en las reglas y entender la respuesta a una Oferta. No tienen credenciales de PAS ni de banco."""

import asyncio
from dataclasses import asdict

from temporalio import activity
from temporalio.exceptions import ApplicationError

from .. import langfuse
from ..contracts import (
    AgentConfig,
    DocumentRef,
    Extraction,
    Fit,
    LookupChoice,
    LookupStep,
    Offer,
    OfferReading,
)
from ..db import LlmCall, RuleVersion, Session
from ..documents.reader import read_pages
from ..llm import matching, offers, research
from ..llm.client import Attempt, Tracer
from ..llm.reading import read_document
from ..rulebook_store import package_of
from ..rules.form import fields
from ..security.crypto import KeyDestroyed, key_id_for
from ..storage import IntegrityError, load_document, store_trace
from .budget import check_kill_switch, reservation


def _tracer(workflow_id: str, document_sha256: str | None) -> Tracer:
    """Deja constancia de cada llamada, también de las que fallan y pasan al respaldo."""

    async def trace(a: Attempt) -> None:
        key_id = key_id_for(workflow_id)
        uri, digest = await store_trace(key_id, asdict(a))
        async with Session() as s:
            call = LlmCall(
                workflow_id=workflow_id,
                agent_id=a.agent_id,
                config_version=a.config_version,
                prompt_version=a.prompt_version,
                provider=a.provider,
                model=a.model,
                document_sha256=document_sha256,
                tokens_in=a.tokens_in,
                tokens_out=a.tokens_out,
                latency_ms=a.latency_ms,
                error=a.error,
                trace_uri=uri,
                trace_sha256=digest,
                copied=langfuse.enabled(),
            )
            s.add(call)
            await s.commit()
            await langfuse.copy_call(s, call.id, a)

    return trace


@activity.defn
async def extract_document(
    kind: str,
    doc: DocumentRef,
    cfg: AgentConfig,
    rules_version: str | None = None,
    contract: bool = False,
) -> Extraction:
    """`rules_version`: la que dice qué campos lleva la solicitud. Sin ella, los de siempre. `contract`: también los
    del contrato."""
    await check_kill_switch(cfg.agent_id)
    workflow_id = activity.info().workflow_id
    reserve = reservation(cfg, workflow_id)

    specs = None
    if rules_version:
        async with Session() as s:
            specs = fields(kind, package_of(await s.get_one(RuleVersion, rules_version)), contract=contract)

    try:
        data = await load_document(doc)
    except (IntegrityError, KeyDestroyed) as e:
        raise ApplicationError(
            f"Documento no legible: {e}", type="DocumentIntegrity", non_retryable=True
        ) from e

    result, _ = await read_document(cfg, kind, data, reserve, _tracer(workflow_id, doc.sha256), specs)
    return result


@activity.defn
async def choose_lookup(
    kind: str, about: dict[str, str], steps: list[LookupStep], cfg: AgentConfig, on_behalf: str
) -> LookupChoice:
    """La siguiente Consulta que propone el modelo. `on_behalf` es el agente del ramo: su pausa también cuenta."""
    await check_kill_switch(on_behalf)
    workflow_id = activity.info().workflow_id
    hide = [str(v) for k, v in about.items() if k != "actividad"]
    trace = _tracer(workflow_id, None)
    return await research.choose(
        cfg, kind, about["actividad"], steps, hide, reservation(cfg, workflow_id), trace
    )


@activity.defn
async def match_terms(
    kind: str, asked: dict[str, Fit], labels: dict[str, str], hide: list[str], health: bool, cfg: AgentConfig
) -> dict[str, Fit]:
    """Con qué palabras de las reglas encaja cada texto."""
    workflow_id = activity.info().workflow_id
    trace = _tracer(workflow_id, None)
    return await matching.match(cfg, kind, asked, labels, hide, health, reservation(cfg, workflow_id), trace)


@activity.defn
async def read_offer_reply(
    kind: str, docs: list[DocumentRef], offer: Offer, cfg: AgentConfig, on_behalf: str
) -> OfferReading:
    """Qué contesta el bróker a una Oferta. La pausa del agente del ramo (`on_behalf`) también cuenta."""
    await check_kill_switch(on_behalf)
    workflow_id = activity.info().workflow_id
    try:
        data = [await load_document(doc) for doc in docs]
    except (IntegrityError, KeyDestroyed) as e:
        raise ApplicationError(
            f"Documento no legible: {e}", type="DocumentIntegrity", non_retryable=True
        ) from e
    pages = [p for each in data for p in await asyncio.to_thread(read_pages, each)]
    trace = _tracer(workflow_id, docs[0].sha256)
    said = await offers.answer(
        cfg, kind, offer, [p.text for p in pages], reservation(cfg, workflow_id), trace
    )
    return said.model_copy(update={"unread": any(p.unread for p in pages)})


ACTIVITIES = [extract_document, choose_lookup, match_terms, read_offer_reply]
