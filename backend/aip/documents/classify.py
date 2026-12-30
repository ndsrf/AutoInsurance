"""Lo que se sabe de un documento sin interpretar lo que dice: si es un Formato conocido y si tiene texto.

Qué es todo lo demás lo dice la Clasificación (`llm/classify.py`), nunca una lista de palabras (ADR 020).
"""

import re
from collections.abc import Mapping, Sequence
from typing import Protocol

from ..contracts import DocType, Kind
from ..llm.schemas import SPECS, FieldSpec, specs_of
from .formats import match
from .reader import Page


class Known(Protocol):
    """Lo que hace falta saber de un Ramo para reconocer sus solicitudes."""

    @property
    def id(self) -> str: ...
    @property
    def descripcion(self) -> str: ...
    @property
    def titulos(self) -> list[str]: ...
    @property
    def palabras(self) -> list[str]: ...


# Con menos letras no hay nada que leer: un logotipo o una firma.
MIN_TEXT = 20
# De qué trámite es lo que llega sin su solicitud, si solo puede ser de uno.
SUGGESTS = {DocType.MEDICAL: Kind.LIFE, DocType.INVOICE: Kind.CLAIM}

POLICY = re.compile(r"\b(?:POL|END)-\d{4}-\d+\b", re.IGNORECASE)
# Lo que distingue a dos solicitudes del mismo tipo. En un Ramo, el tomador y, si la pide, la dirección.
IDENTITY = {
    Kind.ENDORSEMENT: ("poliza",),
    Kind.CLAIM: ("poliza", "fecha", "factura"),
    Kind.PREMIUM: ("referencia", "ref_banco"),
}


def known_kind(pages: list[Page], forms: Mapping[str, Sequence[FieldSpec]] = SPECS) -> str | None:
    """El trámite, si es un Formato conocido que encaja entero. Con OCR nunca lo es.

    `forms`: los campos de la Compañía. Sus casillas propias no hacen desconocido al formulario."""
    if any(p.ocr for p in pages):
        return None
    texts = [p.text for p in pages]
    return next((kind for kind, specs in forms.items() if match(kind, texts, specs).exact), None)


def nothing_to_read(pages: list[str]) -> bool:
    return len("".join("".join(pages).split())) < MIN_TEXT


def identity_fields(kind: str) -> tuple[str, ...]:
    return IDENTITY.get(kind, ("nif", "direccion"))


def plain(text: str) -> str:
    """Para comparar: el mismo dato con otros espacios, signos o mayúsculas."""
    return re.sub(r"[\W_]+", "", text).casefold()


def identity(kind: str, pages: list[str]) -> dict[str, str]:
    """Lo que identifica a una solicitud, leído de las casillas de un Formato conocido y listo para comparar."""
    return {name: plain(value) for name, value in boxes(kind, pages).items()}


def boxes(kind: str, pages: list[str]) -> dict[str, str]:
    found = {}
    for spec in specs_of(kind):
        if spec.name not in identity_fields(kind):
            continue
        for page in pages:
            if m := re.search(rf"(?mi)^[ \t]*{re.escape(spec.label)}:?[ \t]+(\S.*?)[ \t]*$", page):
                found[spec.name] = m[1]
                break
    return found
