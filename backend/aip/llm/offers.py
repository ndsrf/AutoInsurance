"""El agente de Ofertas: qué contesta el bróker a una Oferta (ADR 023).

Solo dice lo que entiende. Si se emite, si sale otra Oferta o si lo ve una persona lo decide `rules/offers.py`.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from ..contracts import AgentConfig, Changeable, Offer, OfferChange, OfferPoint, OfferReading, StepUse
from ..documents.formats import MAIL_TITLE
from ..documents.reader import contains_quote
from ..money import euros
from . import client, mock_language, privacy
from .redaction import Redactor
from .schemas import FREQUENCIES, OFFER_SCHEMA, normalize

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
    if offer.changeable:
        can, payment = offer.changeable, offer.billing.frequency if offer.billing else "anual"
        about += (
            f"\nLa oferta empieza el {offer.effective_from} y tiene pago {payment}. "
            f"Coberturas que lleva: {', '.join(offer.coverages) or 'ninguna'}. "
            f"Coberturas que admite en `changes`: quitar, {', '.join(can.remove) or 'ninguna'}; "
            f"añadir, {', '.join(can.add) or 'ninguna'}."
        )
    return f"{cfg.prompt_template}\n\n{about}", client.build_document(pages)


def _names_day(iso: str, quote: str) -> bool:
    """Si las cifras de la cita son las de ese día. El mes escrito con letras lo ve el bróker en la Oferta siguiente."""
    if iso in quote:
        return True
    year, month, day = map(int, iso.split("-"))
    numbers = {int(n) for n in re.findall(r"\d+", quote)}
    years = {n for n in numbers if n >= 1000}
    pairs = {(int(d), int(m)) for d, m in re.findall(r"\b(\d{1,2})[/.-](\d{1,2})\b", quote)}
    return day in numbers and (not years or year in years) and (not pairs or (day, month) in pairs)


def _change(raw: Any, can: Changeable | None, quote: str) -> OfferChange | None:
    """Un cambio con un valor que se puede comparar con las reglas. Sin él, es un punto pendiente más."""
    if not isinstance(raw, dict) or not can or not quote:
        return None
    kind, value = raw.get("kind"), str(raw.get("value") or "").strip()
    found: str | None = None
    if kind == "DATE":
        found = normalize(value, "date")
        found = found if found and _names_day(found, quote) else None
    elif kind == "PAYMENT":
        found = value.lower() if value.lower() in FREQUENCIES else None
    elif kind in ("ADD", "REMOVE"):
        names = can.add if kind == "ADD" else can.remove
        found = next((n for n in names if n.casefold() == value.casefold()), None)
        # Si la llama de otra manera, quien dice que es la misma es una persona.
        found = found if found and found.casefold() in quote.casefold() else None
    return OfferChange(kind=kind, value=found, quote=quote) if found else None


def read(payload: dict[str, Any], pages: list[str], can: Changeable | None = None) -> OfferReading:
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
    changes = []
    for raw in payload.get("changes") or []:
        phrase = quoted(raw.get("quote")) if isinstance(raw, dict) else ""
        if change := _change(raw, can, phrase):
            changes.append(change)
        else:
            points.append(OfferPoint(kind="CHANGE", quote=phrase))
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
    return OfferReading(
        intent=intent, quote=quote, deductible=deductible, number=number, points=points, changes=changes
    )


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
    found = read(raw.payload, safe, offer.changeable)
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
            "changes": [c.model_copy(update={"quote": redactor.restore(c.quote)}) for c in found.changes],
            "step": step,
        }
    )
