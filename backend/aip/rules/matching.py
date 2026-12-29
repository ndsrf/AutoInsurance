"""A qué Expediente pertenece un correo que no trae nuestra referencia (ADR 009).

Un DNI puede tener una errata o ser de alguien con varias solicitudes: por sí solo nunca une nada. Solo
se une a un Expediente que esperaba justo lo que trae el correo. Ante cualquier duda elige una persona.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ..contracts import Kind


class Place(StrEnum):
    JOIN = "JOIN"
    NEW = "NEW"
    INBOX = "INBOX"


@dataclass(frozen=True)
class Candidate:
    """Expediente abierto del mismo bróker que coincide en el cliente o en la referencia del bróker."""

    id: str
    kind: str
    answers: tuple[str, ...] = ()  # datos que se le pidieron al bróker, siguen vacíos y trae el correo
    by_customer: bool = False
    by_reference: bool = False
    other_reference: bool = False  # el bróker lo llama de otra manera


@dataclass(frozen=True)
class Verdict:
    place: Place
    reason: str
    case_id: str | None = None


def awaited(status: str, data: dict[str, Any]) -> list[str]:
    """Lo que se le pidió al bróker y sigue sin valor, también si ya ha vencido su plazo."""
    if status not in ("WAITING_BROKER", "PENDING_REVIEW"):
        return []
    fields = (data.get("extraction") or {}).get("fields", {})
    asked = (data.get("request") or {}).get("fields", [])
    return [name for name in asked if (fields.get(name) or {}).get("value") is None]


def place(
    found: list[Candidate], *, kind: Kind | None, complete: bool, pdf: bool, identified: bool
) -> Verdict:
    """`kind`: lo que parece pedir el correo. `complete`: trae la solicitud entera, no un dato suelto."""
    if kind and complete:
        same = [c for c in found if c.kind == kind]
        # Un PDF entero solo es dudoso si puede ser la respuesta a una petición. Un texto, siempre que
        # haya otra solicitud abierta: el bróker suele repetir los datos al contestar.
        if any(c.answers for c in same) if pdf else same:
            return Verdict(Place.INBOX, "Parece una solicitud entera, pero el cliente ya tiene otra abierta")
        return Verdict(Place.NEW, "Solicitud nueva")
    if not found:
        if kind:
            return Verdict(Place.NEW, "Solicitud nueva")
        if identified:
            return Verdict(Place.INBOX, "El bróker no tiene ningún Expediente abierto con esos datos")
        return Verdict(Place.INBOX, "No trae referencia, DNI ni NIF, y no se reconoce qué pide")
    if len(found) > 1:
        return Verdict(Place.INBOX, "Puede ser de varios Expedientes abiertos")
    (only,) = found
    if only.other_reference:
        return Verdict(Place.INBOX, "La referencia del bróker no es la del Expediente abierto de ese cliente")
    if not only.answers or kind not in (None, only.kind):
        return Verdict(Place.INBOX, "El cliente tiene un Expediente abierto, pero no esperaba estos datos")
    clues = [
        text
        for text, holds in (
            ("mismo DNI o NIF", only.by_customer),
            ("misma referencia del bróker", only.by_reference),
        )
        if holds
    ]
    return Verdict(Place.JOIN, f"Unido por {' y '.join(clues)}, y trae un dato que se había pedido", only.id)
