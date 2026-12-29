"""Formatos de PDF conocidos. El código los lee sin IA, y solo si encajan del todo.

Cualquier duda (falta una etiqueta, hay texto nuevo, un valor es ambiguo) devuelve diferencias en
vez de datos, y el documento pasa al Agente de extracción. Para admitir otro formato, o una
versión nueva de uno, se añade a `FORMATS`; el anterior se conserva mientras siga llegando.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from ..contracts import Evidence, Gap
from ..lines import form_title, is_line
from ..llm.schemas import HEDGES, FieldSpec, is_blank, read_value, specs_of


@dataclass(frozen=True)
class Format:
    name: str
    kind: str
    title: str
    labels: dict[str, str]  # etiqueta impresa -> campo
    boilerplate: tuple[str, ...] = ()  # expresiones regulares del texto fijo, que no lleva datos
    blocks: dict[str, str] = field(default_factory=dict)  # título de apartado -> campo en prosa


# Primer renglón del PDF en el que se guarda el texto de un correo.
MAIL_TITLE = "Correo del bróker"
COMMON = (r"Presentado por [^\n]+\. Documento ficticio de demostración\.",)


def _standard(
    name: str, kind: str, title: str, boilerplate: tuple[str, ...] = (), blocks: dict[str, str] | None = None
) -> Format:
    blocks = blocks or {}
    labels = {s.label: s.name for s in specs_of(kind) if s.name not in blocks.values()}
    return Format(name, kind, title, labels, (*COMMON, *boilerplate), blocks)


FORMATS = (
    _standard(
        "property-1",
        "PROPERTY",
        "Solicitud de seguro multirriesgo Property",
        (
            r"Contacto: [^\n]+",
            r"Se solicita cobertura para el riesgo descrito en las páginas siguientes\.",
            r"La actividad se desarrolla en horario diurno, con personal propio y accesos controlados\.",
            r"Coberturas solicitadas: incendio, daños por agua, robo y cristales\.",
        ),
    ),
    _standard(
        "life-1",
        "LIFE",
        "Solicitud de seguro de Vida",
        (r"Cobertura solicitada: fallecimiento por cualquier causa\.",),
    ),
    _standard(
        "endorsement-1",
        "ENDORSEMENT",
        "Solicitud de suplemento de póliza",
        (r"El cambio responde a la incorporación de nuevo mobiliario y equipos informáticos\.",),
    ),
    _standard(
        "claim-1",
        "CLAIM",
        "Parte de siniestro",
        blocks={"Descripción de los hechos": "descripcion"},
    ),
    _standard(
        "premium-1",
        "PREMIUM",
        "Justificante de transferencia de prima",
        (r"Orden de transferencia\n", r"Transferencia ordenada en concepto de pago de prima\."),
    ),
)


def formats_of(kind: str) -> tuple[Format, ...]:
    """El de un Ramo que no tiene uno propio se deduce de su definición: sus casillas son sus campos."""
    known = tuple(f for f in FORMATS if f.kind == kind)
    if known or not is_line(kind):
        return known
    return (_standard(f"{kind.lower()}-1", kind, form_title(kind)),)


LABEL = re.compile(r"\s*([^\W\d_][^:]{1,48}):(?:\s+(\S.*?))?\s*")
HEADING = re.compile(r"\s*\d+\.\s+(.+?)\s*")
# El valor entero tiene que ser un dato: «de 30.000 a 40.000 EUR» no lo es.
WHOLE = {
    "money": re.compile(r"(\d{1,3}(\.\d{3})+|\d+)(,\d{2})? (EUR|€)"),
    "int": re.compile(r"\d+( años)?"),
    "number": re.compile(r"\d+(,\d+)?( m2)?"),
    "date": re.compile(r"\d{2}/\d{2}/\d{4}"),
}
FOOTER = re.compile(r" Página \d+ de \d+")


@dataclass(frozen=True)
class Match:
    format: Format | None
    fields: dict[str, Evidence]
    differences: list[str]
    only_gaps: bool = False

    @property
    def exact(self) -> bool:
        return self.format is not None and not self.differences


def match(kind: str, pages: list[str], specs: Sequence[FieldSpec] | None = None) -> Match:
    """El formato conocido que mejor encaja. Solo lleva datos si encaja del todo."""
    head = {line.strip().lower() for line in (pages[0].splitlines() if pages else [])}
    tried = [
        _read(f, pages, specs_of(kind) if specs is None else specs)
        for f in formats_of(kind)
        if f.title.lower() in head
    ]
    if not tried:
        return Match(None, {}, [])
    best = min(tried, key=lambda m: len(m.differences))
    return best if best.exact else Match(best.format, {}, best.differences, best.only_gaps)


def _read(fmt: Format, pages: list[str], wanted: Sequence[FieldSpec]) -> Match:
    specs = {s.name: s for s in wanted}
    known = {*fmt.labels.values(), *fmt.blocks.values()}
    # Lo que se pide se reconoce también por la etiqueta que le ha puesto la Compañía.
    labels = fmt.labels | {s.label: s.name for s in wanted}
    label_of = {name: label for label, name in {**labels, **fmt.blocks}.items()}
    fields: dict[str, Evidence] = {}
    differences: list[str] = []
    gaps: set[str] = set()  # las diferencias que son solo un dato que no está

    def add(name: str, raw: str, page: int, quote: str) -> None:
        if name not in specs:
            return  # una casilla del formulario que la Compañía no pide
        label = label_of[name]
        type_ = specs[name].type
        whole = type_ not in WHOLE or WHOLE[type_].fullmatch(raw)
        value = read_value(specs[name], raw) if whole else None
        if name in fields:
            differences.append(f"«{label}» aparece más de una vez")
        elif is_blank(raw):
            differences.append(f"«{label}» está sin contestar")
            gaps.add(differences[-1])
        elif value is None:
            differences.append(f"«{label}» no lleva un valor válido")
        elif name not in fmt.blocks.values() and HEDGES.search(raw):
            differences.append(f"«{label}» es ambiguo")
        else:
            fields[name] = Evidence(value=value, confidence=1.0, page=page, quote=quote, verified=True)

    for number, page in enumerate(pages, 1):
        for fixed in fmt.boilerplate:
            page = re.sub(fixed.replace(" ", r"\s+"), "\n", page)
        lines = page.splitlines()
        inside: str | None = None
        prose: list[str] = []
        for line in [*lines, ""]:
            heading = HEADING.fullmatch(line)
            closing = heading or not line.strip()
            if inside and closing:
                if prose:
                    add(inside, " ".join(prose), number, " ".join(prose))
                inside, prose = None, []
            if heading:
                inside = fmt.blocks.get(heading[1])
            elif inside:
                prose.append(line.strip())
            elif m := LABEL.fullmatch(line):
                if name := labels.get(m[1]):
                    add(name, m[2] or "", number, line.strip())
                else:
                    differences.append(f"Etiqueta desconocida: «{m[1]}»")
            elif line.strip() and FOOTER.sub("", line.strip()) != fmt.title:
                # Puede ser una aclaración, o un valor que sigue en otro renglón.
                differences.append(f"Texto nuevo en la página {number}")
    for name, spec in specs.items():
        if name in fields:
            continue
        fields[name] = Evidence(note="No aparece en el documento", gap=Gap.ABSENT)
        # El formato no trae los campos de la Compañía: si hace falta uno, se pide, pero el formato no ha cambiado.
        if spec.critical and name in known and not any(f"«{label_of[name]}»" in d for d in differences):
            differences.append(f"Falta «{label_of[name]}»")
            gaps.add(differences[-1])
    return Match(fmt, fields, list(dict.fromkeys(differences)), bool(gaps) and gaps >= set(differences))
