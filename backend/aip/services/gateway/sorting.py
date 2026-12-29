"""Clasifica lo que llega, antes de que haya Expediente: el código, la IA o, si no responde, la reserva."""

import asyncio
from dataclasses import asdict

from sqlalchemy import update
from temporalio.exceptions import ApplicationError

from ...activities.budget import reservation
from ...activities.core import load_agent_config
from ...contracts import DocType, SortedBy, Sorting
from ...db import LlmCall, Session
from ...documents.classify import classify_document, known_kind, nothing_to_read
from ...documents.reader import Page
from ...llm.classify import propose
from ...llm.client import Attempt, ProviderError, Tracer
from ...llm.redaction import injection_flags
from ...registry import CLASSIFICATION
from ...rules.sorting import Sorted, fall_back, settle
from ...security.crypto import key_id_for
from ...storage import store_trace, unfiled_key
from .deps import forms_now, rules_now

AT_ONCE = asyncio.Semaphore(8)  # llamadas simultáneas de todos los envíos
UNAVAILABLE = {
    "KillSwitchActive": "La Clasificación está en pausa",
    "TokenBudgetExceeded": "Presupuesto de tokens agotado",
}


class Calls:
    """Las llamadas de un envío. Se anotan al hacerlas, y pasan al Expediente cuando existe."""

    def __init__(self, owner: str = "envelope") -> None:
        self.owner = owner
        self.made: list[tuple[int, Attempt]] = []

    def tracer(self, sha256: str) -> Tracer:
        async def trace(a: Attempt) -> None:
            async with Session() as s:
                row = LlmCall(
                    workflow_id=self.owner,
                    agent_id=a.agent_id,
                    config_version=a.config_version,
                    prompt_version=a.prompt_version,
                    provider=a.provider,
                    model=a.model,
                    document_sha256=sha256,
                    tokens_in=a.tokens_in,
                    tokens_out=a.tokens_out,
                    latency_ms=a.latency_ms,
                    error=a.error,
                )
                s.add(row)
                await s.flush()
                self.made.append((row.id, a))
                await s.commit()

        return trace

    async def adopt(self, case_id: str) -> None:
        """Con Expediente hay clave: ya se puede guardar, cifrado, lo que se envió y lo que se contestó."""
        await self._store(key_id_for(case_id), workflow_id=case_id)

    async def keep(self) -> None:
        """Lo que no acaba en ningún Expediente se guarda por un tiempo limitado."""
        await self._store(unfiled_key())

    async def _store(self, key_id: str, **values: str) -> None:
        for id_, attempt in self.made:
            uri, digest = await store_trace(key_id, asdict(attempt))
            async with Session() as s:
                await s.execute(
                    update(LlmCall)
                    .where(LlmCall.id == id_)
                    .values(trace_uri=uri, trace_sha256=digest, **values)
                )
                await s.commit()
        self.made = []


async def sort(pages: list[Page], sha256: str, calls: Calls) -> Sorted:
    texts = [p.text for p in pages]
    async with Session() as s:
        forms, ramos = await forms_now(s), (await rules_now(s)).ramos
    if kind := known_kind(pages, forms):
        return DocType.APPLICATION, kind, Sorting(by=SortedBy.CODE, why="Formato conocido")
    words = classify_document(texts, any(p.unread for p in pages), ramos)
    if nothing_to_read(texts):
        return *words, Sorting(by=SortedBy.CODE, why="No tiene texto que se pueda leer")
    cfg = await load_agent_config(CLASSIFICATION)
    trace = calls.tracer(sha256)
    limit = cfg.thresholds["max_seconds"]
    async with AT_ONCE:
        try:
            async with asyncio.timeout(limit):
                proposal = await propose(cfg, texts, reservation(cfg, None), trace, ramos)
        except TimeoutError:
            await trace(
                Attempt(
                    cfg.provider, cfg.model, "", "", None, f"Sin respuesta en {limit:.0f} s", 0, 0,
                    int(limit * 1000), cfg.agent_id, cfg.version, cfg.prompt_version,
                )
            )  # fmt: skip
            return fall_back(words, "La IA no ha respondido a tiempo")
        except ProviderError:
            return fall_back(words, "La IA no ha respondido")
        except ApplicationError as e:
            return fall_back(words, UNAVAILABLE.get(e.type or "", "La IA no ha respondido"))
    return settle(proposal, words, cfg.thresholds["min_confidence"], bool(injection_flags(texts)))
