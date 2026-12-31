"""Lo que el bróker puede cambiar en una Oferta sin que lo vea nadie (ADR 028).

La lista es de cada Ramo, en `condiciones.yaml`. El agente de Ofertas dice qué pide el bróker; aquí se compara con la
lista y se aplica. El precio y la decisión salen de las reglas de siempre, con el cambio ya hecho.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from ..contracts import Changeable, Decision, Evidence, Extraction, Offer, OfferChange, Rating
from ..rulebook import Covers, LineTerms
from .billing import moved


@dataclass(frozen=True)
class Amended:
    """El Expediente con los cambios aplicados: todavía no se ha tocado nada."""

    ex: Extraction
    covers: Covers
    rating: Rating | None
    decision: Decision


def changeable(
    terms: LineTerms, covers: Covers, approved: date, today: date, payment: str
) -> Changeable | None:
    """`approved`: la fecha de efecto que se aprobó. El margen cuenta desde ella, no desde la última Oferta."""
    allowed, days = terms.cambios_del_broker, timedelta(days=terms.cambios_del_broker.efecto_dias)
    out = Changeable(
        dates=(max(today, approved - days).isoformat(), (approved + days).isoformat()) if days else None,
        payments=[p for p in terms.payments if p != payment] if allowed.forma_de_pago else [],
        remove=[c.cobertura for c in allowed.quitar_coberturas if c.cobertura not in covers.removed]
        + covers.added,
        add=covers.removed
        + [c.cobertura for c in allowed.anadir_coberturas if c.cobertura not in covers.added],
    )
    return out if out != Changeable() else None


def _day(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def spoken(c: OfferChange) -> str:
    return {
        "DATE": lambda: f"empezar el {_day(c.value)}",
        "PAYMENT": lambda: f"pago {c.value}",
        "ADD": lambda: f"añadir la cobertura {c.value}",
        "REMOVE": lambda: f"quitar la cobertura {c.value}",
    }[c.kind]()


def objection(asked: Sequence[OfferChange], offer: Offer) -> str | None:
    """Por qué lo que pide no se puede hacer sin una persona. None si todo está en la lista del Ramo."""
    allowed = offer.changeable or Changeable()
    for kind in ("DATE", "PAYMENT"):
        if len({c.value for c in asked if c.kind == kind}) > 1:
            return "El bróker pide dos cosas que no pueden ser a la vez"
    for c in asked:
        now = {"DATE": offer.effective_from, "PAYMENT": offer.billing.frequency if offer.billing else None}
        if c.value == now.get(c.kind):
            return f"El bróker pide {spoken(c)}, que es lo que ya dice la oferta {offer.number}"
        if c.kind == "DATE":
            ok = allowed.dates is not None and allowed.dates[0] <= c.value <= allowed.dates[1]
        else:
            ok = (
                c.value in {"PAYMENT": allowed.payments, "ADD": allowed.add, "REMOVE": allowed.remove}[c.kind]
            )
        if not ok:
            return f"El bróker pide {spoken(c)}, que las reglas no dejan cambiar sin una persona"
    return None


def with_covers(covers: Covers, asked: Sequence[OfferChange]) -> Covers:
    """Volver a pedir una que se quitó la devuelve; quitar una que se añadió la retira."""
    removed, added = list(covers.removed), list(covers.added)
    for c in asked:
        if c.kind == "REMOVE":
            added.remove(c.value) if c.value in added else removed.append(c.value)
        elif c.kind == "ADD":
            removed.remove(c.value) if c.value in removed else added.append(c.value)
    return Covers(removed=list(dict.fromkeys(removed)), added=list(dict.fromkeys(added)))


def with_data(ex: Extraction, asked: Sequence[OfferChange], offer: Offer, source: int) -> Extraction:
    """La fecha y el pago son datos del Expediente. Si cambia la fecha, la póliza dura lo mismo."""
    fields = dict(ex.fields)
    for c in asked:
        if c.kind not in ("DATE", "PAYMENT"):
            continue
        said = Evidence(
            value=c.value,
            confidence=1.0,
            verified=True,
            page=1,
            quote=c.quote,
            source=source,
            note=f"Lo pide el bróker al contestar a la oferta {offer.number}",
        )
        if c.kind == "PAYMENT":
            fields["forma_pago"] = said
            continue
        start, end = ex.val("efecto"), ex.val("vencimiento")
        if start and end:
            until = moved(date.fromisoformat(start), date.fromisoformat(end), date.fromisoformat(c.value))
            note = "Se mueve con la fecha de efecto: la póliza dura lo mismo"
            fields["vencimiento"] = Evidence(
                value=until.isoformat(), confidence=1.0, verified=True, note=note
            )
        fields["efecto"] = said
    # Lo que contesta ahora resuelve lo que hubiera en duda de esos datos.
    conflicts = {n: e for n, e in ex.conflicts.items() if fields.get(n) is ex.fields.get(n)}
    return ex.model_copy(update={"fields": fields, "conflicts": conflicts})
