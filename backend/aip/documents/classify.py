"""Tipo de documento a partir de su texto, sin IA.

Con seguridad solo dice lo que es un Formato conocido. Las palabras son la reserva de la Clasificación.
"""

import re
from collections.abc import Mapping, Sequence
from typing import Protocol

from ..contracts import DocType, Kind
from ..lines import form_title
from ..lines import kind as kind_of
from ..llm.schemas import SPECS, FieldSpec, specs_of
from .formats import match
from .reader import Page

# Primero, cómo se titula. El orden importa: un suplemento o un justificante también mencionan la póliza.
TITLES = [
    (Kind.PREMIUM, r"justificante de transferencia|bordereau"),
    (Kind.CLAIM, r"parte de siniestro|declaración de siniestro"),
    (Kind.ENDORSEMENT, r"suplemento"),
    (Kind.LIFE, r"seguro de vida"),
    (Kind.PROPERTY, r"multirriesgo|property"),
]
# Después, de qué habla. Hacen falta dos indicios y que ningún otro tipo tenga tantos.
HINTS = {
    Kind.PREMIUM: ("transferencia", "ordenante", "recibo de prima", "pago de la prima", "concepto"),
    Kind.CLAIM: ("siniestro", "factura", "daños", "reparación", "ocurrencia", "reclama", "indemniza"),
    Kind.ENDORSEMENT: ("modificar", "modificación", "ampliar la", "ampliación", "póliza vigente"),
    Kind.LIFE: ("fumador", "tabaco", "antecedentes médicos", "fallecimiento", "masa corporal", "profesión"),
    Kind.PROPERTY: ("cubierta", "inmueble", "edificio", "superficie", "contra incendios", "construcción"),
}


class Known(Protocol):
    """Lo que hace falta saber de un Ramo configurable para reconocer sus solicitudes."""

    @property
    def id(self) -> str: ...
    @property
    def descripcion(self) -> str: ...
    @property
    def titulos(self) -> list[str]: ...
    @property
    def palabras(self) -> list[str]: ...


def titles_of(ramos: Sequence[Known] = ()) -> list[tuple[str, str]]:
    """Los del producto van antes: un parte de siniestro de Ciber es un siniestro, no una solicitud."""
    return [
        *TITLES,
        *(
            (kind_of(x.id), "|".join(re.escape(t.lower()) for t in [form_title(kind_of(x.id)), *x.titulos]))
            for x in ramos
        ),
    ]


def hints_of(ramos: Sequence[Known] = ()) -> dict[str, Sequence[str]]:
    return {**HINTS, **{kind_of(x.id): x.palabras for x in ramos}}


def classify(pages: list[str], ramos: Sequence[Known] = ()) -> str | None:
    """None si no está claro: es mejor preguntar que abrir el proceso equivocado."""
    text = " ".join(" ".join(pages).split()).lower()
    for kind, pattern in titles_of(ramos):
        if re.search(pattern, text[:600]):
            return kind
    scores = sorted(
        ((sum(h in text for h in hints), kind) for kind, hints in hints_of(ramos).items()), reverse=True
    )
    (best, kind), (second, _) = scores[:2]
    return kind if best >= 2 and best > second else None


# Cómo empieza el título de lo que acompaña a una solicitud.
SUPPORTING = [
    (
        DocType.NO_DATA,
        r"condiciones (generales|particulares)|nota informativa|aviso legal|política de privacidad"
        r"|información sobre protección de datos",
    ),
    (
        DocType.MEDICAL,
        r"(cuestionario|declaración) (médic[oa]|de salud)|informe (médico|clínico|de alta)"
        r"|historia clínica|reconocimiento médico|analítica|resultados? de análisis",
    ),
    (DocType.REPORT, r"informe|peritaje|dictamen|certificado|tasación|acta de inspección"),
    (DocType.INVOICE, r"factura(?! de reparación\b)"),
]
TITLE_LINES, TITLE_LENGTH = 8, 90
# Con menos letras no hay nada que leer: un logotipo o una firma.
MIN_TEXT = 20
# De qué trámite es lo que llega sin su solicitud, si solo puede ser de uno.
SUGGESTS = {DocType.MEDICAL: Kind.LIFE, DocType.INVOICE: Kind.CLAIM}

POLICY = re.compile(r"\b(?:POL|END)-\d{4}-\d+\b", re.IGNORECASE)
# Lo que distingue a dos solicitudes del mismo tipo.
IDENTITY = {
    Kind.PROPERTY: ("nif", "direccion"),
    Kind.LIFE: ("nif",),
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


def classify_document(
    pages: list[str], unread: bool = False, ramos: Sequence[Known] = ()
) -> tuple[DocType, str | None]:
    """Qué es cada documento de un envío y, si es una solicitud, de qué trámite."""
    text = " ".join(pages)
    if nothing_to_read(pages):
        return (DocType.OTHER if unread else DocType.NO_DATA), None
    lines = [" ".join(line.split()).lower() for line in text.splitlines() if line.strip()]
    for line in lines[:TITLE_LINES]:
        if len(line) > TITLE_LENGTH:
            continue
        for type_, pattern in SUPPORTING:
            if re.match(rf"(?:{pattern})\b", line):
                return type_, None
        if any(re.search(pattern, line) for _, pattern in titles_of(ramos)):
            break
    kind = classify(pages, ramos)
    return (DocType.APPLICATION, kind) if kind else (DocType.OTHER, None)


def identity(kind: str, pages: list[str]) -> dict[str, str]:
    """Lo que identifica a una solicitud, leído de sus casillas. Vacío si no las lleva."""
    found = {}
    for spec in specs_of(kind):
        if spec.name not in IDENTITY.get(kind, ("nif",)):
            continue
        for page in pages:
            if m := re.search(rf"(?mi)^[ \t]*{re.escape(spec.label)}:?[ \t]+(\S.*?)[ \t]*$", page):
                found[spec.name] = re.sub(r"[\W_]+", "", m[1]).casefold()
                break
    return found
