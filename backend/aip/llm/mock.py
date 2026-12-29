"""Sustituto determinista del modelo, para la demo sin claves.

Lee el texto real del PDF y gradúa la confianza según cómo está escrito. Entiende los formatos
de `documents/variants.py`; con otros deja datos sin encontrar. Hace los dos pasos por separado:
`locate` es la Ingesta e `interpret`, la Interpretación.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import zip_longest
from typing import Any

from ..contracts import DocType
from ..documents.classify import Known, classify_document, hints_of, titles_of
from .schemas import HEDGES, FieldSpec, read_value, specs_of

Specs = Sequence[FieldSpec] | None

# Otras formas de llamar a cada dato. Un modelo real no necesita esta lista.
ALIASES = {
    "tomador": ("Nombre o razón social", "Cliente"),
    "asegurado": ("Nombre del cliente", "Cliente"),
    "nif": ("Identificación fiscal", "CIF"),
    "actividad": ("Uso del inmueble",),
    "direccion": ("Situación del inmueble", "Nueva situación"),
    "anio_construccion": ("Edificado en",),
    "cubierta": ("Tipo de tejado",),
    "proteccion": ("Medios contra el fuego",),
    "superficie": ("Metros construidos",),
    "suma_asegurada": ("Capital a asegurar", "Capital solicitado"),
    "efecto": ("Vigencia desde",),
    "edad": ("Años cumplidos",),
    "profesion": ("Ocupación",),
    "fumador": ("Consumo de tabaco",),
    "imc": ("IMC",),
    "antecedentes": ("Enfermedades previas",),
    "capital": ("Capital solicitado",),
    "poliza": ("Contrato n.º",),
    "cobertura": ("Garantía a añadir",),
    "fecha": ("Ocurrió el", "Fecha del abono"),
    "tipo": ("Causa del daño",),
    "descripcion": ("Relato",),
    "factura": ("Factura n.º",),
    "importe": ("Total reclamado", "Total abonado", "Total a pagar"),
    "beneficiario": ("Pagar a",),
    "iban": ("Cuenta de abono",),
    "referencia": ("Contrato n.º",),
    "ordenante": ("Pagado por",),
    "ref_banco": ("Operación",),
}


# Frases con las que una carta o un correo dan cada dato. `v` es el valor y `q` la cita.
# Un nombre llega ya oculto como marcador.
_NAME = r"(?-i:\[\[NOMBRE_\d+\]\]|(?!(?:DNI|NIF|CIF)\b)[A-ZÁÉÍÓÚÑ][\w&-]*(?: (?:(?:de|del|la|las|los|y) )*[A-ZÁÉÍÓÚÑ][\w&-]*)*)"
_MONEY = r"\d{1,3}(?:\.\d{3})+(?:,\d{2})? ?(?:€|EUR|euros)|\d+(?:,\d{2})? ?(?:€|EUR|euros)"
_DATE = r"\d{2}/\d{2}/\d{4}"
_WHO = (
    rf"(?P<q>\b(?:a nombre de|la empresa) (?P<v>{_NAME}))",
    rf"(?P<q>\b(?:mi|nuestr[oa]|el|la) client[ea],? (?P<v>{_NAME}))",
)
PROSE = {
    "tomador": _WHO,
    "asegurado": _WHO,
    "nif": (r"(?P<q>\b(?:NIF|CIF|DNI):? (?P<v>\[\[NIF_\d+\]\]|[A-Z]?\d{7,8}[A-Z]?))",),
    "actividad": (r"(?P<q>\bse dedica a (?P<v>[^,.;]+))", r"(?P<q>\bdestinad[oa] a (?P<v>[^,.;]+))"),
    "direccion": (r"(?P<q>\b(?:situad|ubicad)[oa] en (?P<v>[^.;]+?))(?=[.;]| y (?:fue )?construid|$)",),
    "anio_construccion": (r"(?P<q>\bconstruid[oa] en (?:el año )?(?P<v>\d{4}))",),
    "proteccion": (r"(?P<q>\b(?:dispone de|cuenta con|protegid[oa] con) (?P<v>[^,.;]+))",),
    "superficie": (r"(?P<q>(?P<v>\d[\d.]*) (?:m2|m²|metros cuadrados))",),
    "suma_asegurada": (rf"(?P<q>\b(?:suma asegurada|asegurar\w*|capital)[^.;]{{0,40}}? (?P<v>{_MONEY}))",),
    "efecto": (rf"(?P<q>\b(?:efecto|a partir del|desde el)(?: (?:el|del|desde el))? (?P<v>{_DATE}))",),
    "edad": (r"(?P<q>\b(?:tiene|de) (?P<v>\d{2}) años)(?! de)",),
    "profesion": (r"(?P<q>\btrabaja (?:como|de) (?P<v>[^,.;]+?))(?=[,.;]| y |$)",),
    "fumador": (r"(?P<q>\b(?P<v>no) (?:fuma|es fumador|es fumadora)\b)", r"(?P<q>\b(?P<v>sí),? fuma\b)"),
    "imc": (r"(?P<q>\b(?:IMC|índice de masa corporal)(?: es)?(?: de)? (?P<v>\d{2}(?:,\d+)?))",),
    "antecedentes": (r"(?P<q>\bantecedentes médicos,? (?P<v>ninguno|[^,.;]+))",),
    "capital": (rf"(?P<q>\bcapital[^.;]{{0,40}}? (?P<v>{_MONEY}))",),
    "poliza": (r"(?P<q>\b(?P<v>POL-\d{4}-\d+))",),
    "referencia": (r"(?P<q>\b(?P<v>(?:POL|END)-\d{4}-\d+))",),
    "cobertura": (
        r"(?P<q>\b(?:añadir|incluir) la (?:cobertura|garantía) de (?P<v>[^,.;]+?))(?=[,.;]| y |$)",
    ),
    "fecha": (rf"(?P<q>\b(?:ocurrió|ocurrido|pasado|día|fecha)(?: el)?(?: día)? (?P<v>{_DATE}))",),
    "tipo": (r"(?P<q>\b(?P<v>daños por agua|incendio|robo|rotura de cristales)\b)",),
    "factura": (r"(?P<q>\bfactura (?:n\.º |número )?(?P<v>F-\d{4}-\d+))",),
    "importe": (rf"(?P<q>\b(?:importe|asciende|reclama\w*|transferid\w*)[^.;]{{0,30}}? (?P<v>{_MONEY}))",),
    "beneficiario": (rf"(?P<q>\b(?:abon|pag|ingres)\w+ a (?P<v>{_NAME}))",),
    "iban": (r"(?P<q>\b(?:IBAN|cuenta):? (?P<v>\[\[IBAN_\d+\]\]|ES\d{2}[ \d]{20,24}))",),
    "ordenante": (rf"(?P<q>\bordenad[oa] por (?P<v>{_NAME}))",),
    "ref_banco": (r"(?P<q>\b(?P<v>TRF-\d+))",),
}


LONG = {"descripcion"}  # ocupa varios renglones


def _names(spec: FieldSpec) -> str:
    known = [re.escape(a) for a in (spec.label, *ALIASES.get(spec.name, ()))]
    # Los de la Compañía los escribe una persona: con o sin mayúscula son el mismo.
    return "|".join([*known, *(f"(?i:{re.escape(a)})" for a in spec.also)])


def _continues(spec: FieldSpec, rest: str, others: str) -> bool:
    """Si lo que hay bajo una casilla vacía es su valor, y no ya otra cosa."""
    below = next((line for line in rest.splitlines() if line.strip()), "")
    if not below or re.match(rf"\s*(?:{others}|\d+\. )", below):
        return False
    return spec.type == "text" or read_value(spec, below) is not None


def _find(spec: FieldSpec, pages: list[str], others: str) -> dict[str, Any]:
    # El pie de cada página repite el título.
    title = re.escape(next(iter(pages[0].strip().splitlines()), "") or "\0")
    for number, page in enumerate(pages, 1):
        m = re.search(rf"(?mi)^[ \t]*{re.escape(spec.label)}:[ \t]*(\S.*?)?[ \t]*$", page)
        if m and m.group(1) is None and not _continues(spec, page[m.end() :], rf"{others}|{title}"):
            return _field(spec, "", 0, "", 0.0)
        if m and m.group(1):
            conf = 0.98 if spec.type in ("money", "date", "nif", "iban") else 0.96
            if HEDGES.search(m.group(1)):
                conf -= 0.18
            value = m.group(1) if spec.type == "text" else m.group(1).rstrip(".")
            return _field(spec, value, number, m.group().strip(), conf)
    for number, page in enumerate(pages, 1):
        # Tablas y escaneados: sin dos puntos fiables y, a veces, con el valor en otro renglón.
        # El valor llega hasta el siguiente dato conocido, el siguiente apartado o el final.
        end = rf"(?=\n\s*(?:{others})|\n\s*\d+\. |\Z)" if spec.name in LONG else "$"
        rest = r"\S.*?" if spec.name in LONG else r"\S[^\n]*?"
        if m := re.search(rf"(?ms)^\s*(?:{_names(spec)})\s*[:.]?\s+(?P<v>{rest})\s*{end}", page):
            value = " ".join(m["v"].split())
            conf = 0.92 - (0.18 if HEDGES.search(value) else 0)
            return _field(spec, value, number, m.group().strip(), conf)
    for number, page in enumerate(pages, 1):
        flat = " ".join(page.split()) if spec.name in LONG else _sentences(page)
        for pattern in (*spec.prose, *PROSE.get(spec.name, ())):
            if m := re.search(pattern, flat, re.IGNORECASE):
                quote = m["q"]
                conf = 0.94 - (0.16 if HEDGES.search(quote) else 0)
                return _field(spec, m["v"], number, quote, conf)
    return _field(spec, "", 0, "", 0.0)


def _sentences(page: str) -> str:
    """Une los renglones que se partieron por falta de sitio y separa los que acabaron antes, como un asunto."""
    lines = [line for raw in page.splitlines() if (line := " ".join(raw.split()))]
    width = 0.85 * max(map(len, lines), default=0)
    flat = ""
    for line, following in zip_longest(lines, lines[1:], fillvalue=""):
        ended = len(line) + 1 + len(following.split(" ")[0]) < width
        flat += line + ("; " if ended else " ")
    return flat.strip()


def _field(spec: FieldSpec, value: str, page: int, quote: str, conf: float) -> dict[str, Any]:
    return {
        "name": spec.name,
        "value": value,
        "page": page,
        "quote": quote,
        "confidence": round(conf, 2),
    }


@dataclass(frozen=True)
class Passage:
    """Un trozo literal del documento y el campo del que habla."""

    name: str
    page: int
    quote: str


def locate(kind: str, pages: list[str], specs: Specs = None) -> dict[str, Any]:
    names = _all_names(kind, specs)
    pages = _one_per_line(pages, names)
    found = [_find(s, pages, names) for s in _of(kind, specs)]
    return {"fields": [{k: f[k] for k in ("name", "page", "quote")} for f in found if f["quote"]]}


def interpret(kind: str, passages: list[Passage], specs: Specs = None) -> dict[str, Any]:
    names = _all_names(kind, specs)
    fields = []
    for spec in _of(kind, specs):
        mine = [p for p in passages if p.name == spec.name]
        read = [_find(spec, [p.quote], names) | {"page": p.page} for p in mine]
        if spec.name in LONG and mine and not any(f["value"] for f in read):
            # El apartado entero es el dato: la cita ya no lleva su título.
            read = [_field(spec, p.quote, p.page, p.quote, 0.94) for p in mine]
        fields.append(next((f for f in read if f["value"]), _field(spec, "", 0, "", 0.0)))
    return _answer(fields)


def extract(kind: str, pages: list[str], specs: Specs = None) -> dict[str, Any]:
    """Los dos pasos en uno, como antes de separarlos."""
    names = _all_names(kind, specs)
    pages = _one_per_line(pages, names)
    return _answer([_find(s, pages, names) for s in _of(kind, specs)])


def choose(kind: str, material: list[Any], specs: Specs = None) -> dict[str, Any]:
    """La Investigación: recibe las Consultas permitidas y los pasos ya dados, y propone el siguiente."""
    allowed, steps = material
    done = {(s.tool, s.argument) for s in steps}
    results = [(s.tool, s.result) for s in steps if s.result]
    codes = [c["code"] for _, r in results for c in r.get("codes", [])]
    wanted = [("evaluation.company", "", "Ver qué actividad tiene registrada la empresa")]
    wanted.append(("evaluation.activities", "", "Buscar la actividad declarada en el catálogo"))
    wanted += [("evaluation.cnae", c, f"Ver la clase de tarifa y los peligros de {c}") for c in codes]
    if any(r.get("inspection_required") for _, r in results):
        wanted.append(("evaluation.inspection", "", "Una ficha exige inspección"))
    for tool, argument, why in wanted:
        if tool in allowed and (tool, argument) not in done:
            return {"action": "LOOKUP", "tool": tool, "argument": argument, "why": why}
    return {"action": "FINISH", "tool": "", "argument": "", "why": "Ya no queda nada útil que consultar"}


# Otros títulos con los que llega cada tipo, también en otros idiomas. Un modelo real no necesita esta lista.
OTHER_TITLES = {
    "MEDICAL": r"(?:health|medical) (?:questionnaire|report|history)|qüestionari (?:de salut|mèdic)"
    r"|historial clínico|parte de urgencias|prueba de esfuerzo|tu estado de salud",
    "NO_DATA": r"(?:general )?terms and conditions|folleto|información precontractual",
    "INVOICE": r"invoice|minuta|nota de honorarios|presupuesto n\.º",
    "REPORT": r"survey report|memoria técnica|nota simple|acta de comprobación",
    "OTHER": r"currículum|orden del día|curriculum",
    "LIFE": r"life insurance application|boletín de adhesión",
    "ENDORSEMENT": r"cambios? en (?:mi|la) póliza|policy change request",
    "CLAIM": r"notice of loss|claim form|aviso de avería",
    "PREMIUM": r"remittance advice|comprobante de pago",
    "PROPERTY": r"commercial property proposal|seguro para (?:mi|un) (?:local|comercio|nave)",
}


def sort(kind: str, pages: list[str], ramos: Sequence[Known] = ()) -> dict[str, Any]:
    """La Clasificación: primero otros títulos y después las mismas palabras que la reserva."""
    lines = [line.strip() for page in pages[:1] for line in page.splitlines() if line.strip()]
    for line in lines[:4]:
        for label, titles in OTHER_TITLES.items():
            if len(line) < 90 and re.match(rf"(?:asunto: )?(?:{titles})", line, re.IGNORECASE):
                return _sorted(label, 0.95, line, "Lo dice su título")
    type_, application = classify_document(pages, ramos=ramos)
    text = " ".join(" ".join(pages).split()).lower()
    titled = any(re.search(title, text[:600]) for _, title in titles_of(ramos))
    subjects = sum(sum(h in text for h in hints) >= 2 for hints in hints_of(ramos).values())
    if type_ == DocType.OTHER or (application and not titled and subjects > 1):
        return _sorted("UNKNOWN", 0.3, "", "No hay nada que diga qué es")
    return _sorted(application or type_, 0.95, lines[0], "Lo dicen su título o su contenido")


def _sorted(label: str, confidence: float, quote: str, why: str) -> dict[str, Any]:
    return {"type": str(label), "confidence": confidence, "page": 1, "quote": quote, "why": why}


def _one_per_line(pages: list[str], names: str) -> list[str]:
    """«Edad: 41. Fumador: No», como se escribe en un correo, son dos datos."""
    return [re.sub(rf"(?i)[.;,][ \t\n]+(?=(?:{names}):)", "\n", page) for page in pages]


def _of(kind: str, specs: Specs) -> Sequence[FieldSpec]:
    return specs_of(kind) if specs is None else specs


def _all_names(kind: str, specs: Specs) -> str:
    return "|".join(_names(s) for s in _of(kind, specs))


def _answer(fields: list[dict[str, Any]]) -> dict[str, Any]:
    found = [f for f in fields if f["value"]]
    doubts = [f["name"] for f in found if f["confidence"] < 0.9]
    summary = f"{len(found)} de {len(fields)} campos localizados."
    if doubts:
        summary += f" Redacción ambigua en: {', '.join(doubts)}."
    return {"fields": fields, "summary": summary}
