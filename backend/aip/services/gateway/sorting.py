"""Lo que se le pregunta a la IA al recibir un envío, antes de que haya Expediente. Si no responde, decide una persona."""

import asyncio
import hashlib
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field

from sqlalchemy import update
from temporalio.exceptions import ApplicationError

from ... import langfuse
from ...activities.budget import reservation
from ...activities.core import load_agent_config
from ...contracts import DocType, SortedBy, Sorting
from ...db import LlmCall, Session
from ...documents.classify import identity, known_kind, nothing_to_read
from ...documents.reader import Page
from ...llm import check, mail
from ...llm.classify import propose
from ...llm.client import Attempt, ProviderError, Tracer
from ...llm.mail import MailText
from ...llm.redaction import injection_flags
from ...llm.schemas import FieldSpec
from ...registry import CLASSIFICATION, MAIL, VERIFICATION
from ...rules.sorting import Sorted, nobody, settle
from ...security.crypto import key_id_for
from ...storage import store_trace, unfiled_key
from .deps import forms_now, rules_now

AT_ONCE = asyncio.Semaphore(8)  # llamadas simultáneas de todos los envíos
MAX_SECONDS = 60  # leer un correo, o ver si contesta a lo que se pidió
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
        made = self.made
        await self._store(key_id_for(case_id), workflow_id=case_id, copied=langfuse.enabled())
        for id_, attempt in made:
            async with Session() as s:
                await langfuse.copy_call(s, id_, attempt)

    async def keep(self) -> None:
        """Lo que no acaba en ningún Expediente se guarda por un tiempo limitado."""
        await self._store(unfiled_key())

    async def _store(self, key_id: str, **values: str | bool) -> None:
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


@dataclass(frozen=True)
class Examined:
    """Qué es un documento y lo que de él sirve para saber de quién es."""

    type: DocType
    kind: str | None
    sorting: Sorting
    reference: str | None = None  # cómo llama el bróker a esa solicitud
    identity: dict[str, str] = field(default_factory=dict)


async def examine(pages: list[Page], sha256: str, calls: Calls) -> Examined:
    texts = [p.text for p in pages]
    async with Session() as s:
        forms, ramos = await forms_now(s), (await rules_now(s)).ramos
    if kind := known_kind(pages, forms):
        how = Sorting(by=SortedBy.CODE, why="Formato conocido")
        return Examined(DocType.APPLICATION, kind, how, identity=identity(kind, texts))
    if nothing_to_read(texts):
        # Una página que no se ha podido leer no es una página vacía.
        type_ = DocType.OTHER if any(p.unread for p in pages) else DocType.NO_DATA
        return Examined(type_, None, Sorting(by=SortedBy.CODE, why="No tiene texto que se pueda leer"))
    cfg = await load_agent_config(CLASSIFICATION)
    trace = calls.tracer(sha256)
    limit = cfg.thresholds["max_seconds"]
    async with AT_ONCE:
        try:
            async with asyncio.timeout(limit):
                p = await propose(cfg, texts, reservation(cfg, None), trace, ramos)
        except TimeoutError:
            await trace(
                Attempt(
                    cfg.provider, cfg.model, "", "", None, f"Sin respuesta en {limit:.0f} s", 0, 0,
                    int(limit * 1000), cfg.agent_id, cfg.version, cfg.prompt_version,
                )
            )  # fmt: skip
            return Examined(*nobody("La IA no ha respondido a tiempo"))
        except ProviderError:
            return Examined(*nobody("La IA no ha respondido"))
        except ApplicationError as e:
            return Examined(*nobody(UNAVAILABLE.get(e.type or "", "La IA no ha respondido")))
    found = settle(p, cfg.thresholds["min_confidence"], bool(injection_flags(texts)))
    return Examined(*found, reference=p.reference, identity=p.identity if found[1] else {})


async def sort(pages: list[Page], sha256: str, calls: Calls) -> Sorted:
    x = await examine(pages, sha256, calls)
    return x.type, x.kind, x.sorting


async def read_mail(subject: str, body: str, calls: Calls) -> MailText:
    """Si el agente no responde no se corta nada ni se supone ninguna referencia: el correo se trata entero."""
    cfg = await load_agent_config(MAIL)
    digest = hashlib.sha256(f"{subject}\n{body}".encode()).hexdigest()
    try:
        async with AT_ONCE, asyncio.timeout(MAX_SECONDS):
            return await mail.read(cfg, subject, body, reservation(cfg, None), calls.tracer(digest))
    except (TimeoutError, ProviderError, ApplicationError):
        return MailText(body.strip())


async def mentioned(
    kind: str, names: Sequence[str], pages: Sequence[str], specs: Sequence[FieldSpec], calls: Calls
) -> list[str]:
    """De cuáles de esos datos habla el texto. Si nadie puede decirlo, de ninguno: lo mira una persona."""
    wanted = [x for x in specs if x.name in names]
    if not wanted:
        return []
    cfg = await load_agent_config(VERIFICATION)
    digest = hashlib.sha256("\n".join(pages).encode()).hexdigest()
    try:
        async with AT_ONCE, asyncio.timeout(MAX_SECONDS):
            return await check.mentions(
                cfg, kind, wanted, list(pages), reservation(cfg, None), calls.tracer(digest)
            )
    except (TimeoutError, ProviderError, ApplicationError):
        return []
