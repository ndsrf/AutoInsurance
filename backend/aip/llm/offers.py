"""El agente de Ofertas: qué contesta el bróker a una Oferta (ADR 023).

Solo dice lo que entiende. Si se emite, si sale otra Oferta o si lo ve una persona lo decide `rules/offers.py`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from ..contracts import AgentConfig, Offer, OfferPoint, OfferReading, StepUse
from ..documents.formats import MAIL_TITLE
from ..documents.reader import contains_quote
from ..money import euros
from . import client, mock_language, privacy
from .redaction import Redactor
from .schemas import OFFER_SCHEMA, normalize

ANSWER = client.Step(OFFER_SCHEMA, mock_language.read_offer, span="llm.read_offer")
POINTS = ("CHANGE", "CONDITION", "QUESTION")


def written(page: str) -> str:
    """Lo que ha escrito el bróker, sin el renglón que añade la plataforma: con él delante, el detector de nombres
    confunde a veces «Aceptamos la oferta» con una empresa y la oculta."""
    first, _, rest = page.partition("\n")
    return rest if first.startswith(MAIL_TITLE) else page


def build_prompt(cfg: AgentConfig, offer: Offer, pages: list[str]) -> tuple[str, str]:
    others = ", ".join(euros(q.deductible) for q in offer.options) or "ninguna"
    about = (
        f"Se le ha enviado la oferta {offer.number}, con una franquicia de {euros(offer.deductible)}. "
        f"Puede elegir también otra franquicia: {others}."
    )
    return f"{cfg.prompt_template}\n\n{about}", client.build_document(pages)


def read(payload: dict[str, Any], pages: list[str]) -> OfferReading:
    """Lo que contesta el modelo. Lo que no se apoya en el texto no cuenta como un sí, un no ni un importe."""

    def quoted(raw: Any) -> str:
        text = str(raw or "").strip()
        return text if any(contains_quote(p, text) for p in pages) else ""

    # Algo pendiente que no se sabe citar sigue siendo algo pendiente.
    points = [
        OfferPoint(kind=p["kind"] if p.get("kind") in POINTS else "CONDITION", quote=quoted(p.get("quote")))
        if isinstance(p, dict)
        else OfferPoint(kind="CONDITION", quote="")
        for p in payload["points"]
    ]
    quote, intent = quoted(payload["quote"]), payload["intent"]
    if not quote or intent not in ("ACCEPT", "DECLINE", "CHANGE"):
        intent = "OTHER"
    deductible = None
    if asked := str(payload["deductible"] or "").strip():
        phrase = quoted(payload["deductible_quote"])
        value = normalize(asked, "number")
        if value is None or not phrase or client._contradicted(value, phrase, "money"):
            intent = "OTHER"
        else:
            deductible = float(value)
    number = normalize(str(payload["offer"] or ""), "int")
    return OfferReading(intent=intent, quote=quote, deductible=deductible, number=number, points=points)


async def answer(
    cfg: AgentConfig,
    kind: str,
    offer: Offer,
    pages: list[str],
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: client.Tracer | None = None,
) -> OfferReading:
    redactor, pages = Redactor(), [written(p) for p in pages]
    safe, health = await privacy.hide(cfg.privacy, redactor, redactor.redact_pages(pages), reserve, trace)
    raw = await client.ask_model(
        cfg, ANSWER, kind, build_prompt(cfg, offer, safe), [offer, safe], reserve, trace,
        health=health is not False or kind == "LIFE",
    )  # fmt: skip
    found = read(raw.payload, safe)
    step = StepUse(
        agent_id=cfg.agent_id,
        version=cfg.version,
        provider=raw.provider,
        model=raw.model,
        prompt_version=cfg.prompt_version,
    )
    return found.model_copy(
        update={
            "quote": redactor.restore(found.quote),
            "points": [p.model_copy(update={"quote": redactor.restore(p.quote)}) for p in found.points],
            "step": step,
        }
    )
