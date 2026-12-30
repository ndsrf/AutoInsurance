"""La Oferta al bróker: qué precios lleva, cómo se escribe y qué se puede hacer con lo que contesta (ADR 023).

La póliza se emite sola en un único caso: el bróker acepta, sin añadir nada, la última Oferta que ha recibido.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .. import config
from ..contracts import Offer, OfferEnd, OfferReading, Proposal, Quote
from ..money import euros
from ..rulebook import DeductibleOption

# A partir de aquí, el siguiente cambio lo atiende una persona. También corta un bucle entre dos respuestas automáticas.
MAX_OFFERS = 5
POINTS = {
    "CHANGE": "pide otro cambio",
    "CONDITION": "pone una condición",
    "QUESTION": "hace una pregunta",
}


@dataclass(frozen=True)
class Move:
    """Qué se hace con una respuesta. Sin `end`, sale otra Oferta con la Franquicia `deductible`."""

    end: OfferEnd | None
    reason: str = ""
    deductible: float | None = None
    # Puede traer datos del Expediente: hay que leerla como cualquier otra respuesta del bróker.
    data: bool = False


def options(premium: float, others: Sequence[DeductibleOption], minimum: float) -> list[Quote]:
    """La prima con cada una de las demás Franquicias del Ramo, sin bajar de la mínima ni subir de la ofrecida."""
    return [
        Quote(deductible=o.importe, premium=min(premium, round(max(premium * o.vale, minimum), 2)))
        for o in others
    ]


def day(iso: str) -> str:
    """Un día, en español y en la hora de la aseguradora."""
    if len(iso) <= 10:
        return date.fromisoformat(iso).strftime("%d/%m/%Y")
    return datetime.fromisoformat(iso).astimezone(ZoneInfo(config.TIMEZONE)).strftime("%d/%m/%Y a las %H:%M")


def text(case_id: str, number: int, p: Proposal, deductible: float, valid_until: str) -> str:
    priced = p.priced()
    terms = [
        f"Prima anual: {euros(priced[deductible])}",
        *(f"{name}: {value}" for name, value in p.lines),
        f"Franquicia: {euros(deductible)}",
        *([f"Coberturas: {', '.join(p.coverages)}"] if p.coverages else []),
        f"Fecha de efecto: {day(p.effective_from)}, o el día en que acepte si es posterior",
        f"Válida hasta: {day(valid_until)}",
    ]
    out = [f"{p.title}. Es la oferta {number}:\n" + "\n".join(f"- {t}" for t in terms)]
    if others := [(d, premium) for d, premium in priced.items() if d != deductible]:
        listed = "\n".join(f"- {euros(d)}: {euros(premium)} al año" for d, premium in others)
        out.append(f"También puede elegir otra franquicia:\n{listed}")
    out.append(
        "No emitimos la póliza hasta que acepte. Responda a este correo conservando la referencia "
        f"{case_id} en el asunto y díganos si acepta la oferta {number}, si prefiere otra franquicia o si "
        "necesita algún otro cambio."
    )
    return "\n\n".join(out)


def judge(said: OfferReading, offer: Offer, *, heard: int | None, documents: int, more: bool) -> Move:
    """`heard`: la última Oferta que había salido al llegar la respuesta. `more`: hay otra sin leer detrás."""
    which = f"la oferta {offer.number}"
    if said.unread:
        return Move(OfferEnd.REVIEW, "La respuesta del bróker tiene páginas sin leer", data=True)
    if documents > 1:
        return Move(OfferEnd.REVIEW, f"El bróker contesta a {which} con documentos adjuntos", data=True)
    if said.points:
        kinds = list(dict.fromkeys(POINTS[p.kind] for p in said.points))
        reason = f"El bróker contesta a {which} y {', '.join(kinds)}"
        return Move(OfferEnd.REVIEW, reason, data=any(p.kind == "CHANGE" for p in said.points))
    if heard != offer.number:
        return Move(OfferEnd.REVIEW, f"El bróker escribió antes de recibir {which}")
    if said.number not in (None, offer.number):
        return Move(
            OfferEnd.REVIEW, f"El bróker habla de la oferta {said.number} y la última es la {offer.number}"
        )
    if more:
        return Move(OfferEnd.REVIEW, f"El bróker ha enviado varios mensajes seguidos sobre {which}")
    other = said.deductible is not None and said.deductible != offer.deductible
    if said.intent == "DECLINE" and said.deductible is None:
        return Move(OfferEnd.DECLINED, f"El bróker rechaza {which}")
    if said.intent == "ACCEPT" and not other:
        return Move(OfferEnd.ACCEPTED, f"El bróker acepta {which}")
    if said.intent in ("ACCEPT", "CHANGE") and other:
        # También si dice que la acepta «con» esa Franquicia: lo que se emite es siempre una Oferta que ya ha visto.
        assert said.deductible is not None
        if said.deductible not in {q.deductible for q in offer.options}:
            asked = euros(said.deductible)
            return Move(OfferEnd.REVIEW, f"El bróker pide una franquicia de {asked}, que este ramo no ofrece")
        if offer.number >= MAX_OFFERS:
            return Move(OfferEnd.REVIEW, f"El bróker ha pedido ya {MAX_OFFERS} cambios")
        return Move(None, f"El bróker pide una franquicia de {euros(said.deductible)}", said.deductible)
    if said.intent == "CHANGE":
        return Move(OfferEnd.REVIEW, f"El bróker pide un cambio sobre {which}", data=True)
    return Move(OfferEnd.REVIEW, f"No está claro si el bróker acepta {which}", data=True)
