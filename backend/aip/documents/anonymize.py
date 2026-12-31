"""Anonimiza el texto de un documento para guardarlo como caso del Golden Dataset.

Sustituye lo que identifica a alguien por datos ficticios del mismo tipo, para que el Agente de
extracción lo lea igual. Ante la duda oculta de más. No reconoce cualquier nombre: por eso devuelve
también las palabras dudosas, y una persona revisa el resultado antes de guardarlo.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ..llm.client import FIGURE
from ..llm.mock import ALIASES
from ..llm.redaction import PATTERNS
from ..llm.schemas import SPECS, FieldSpec, contract_specs, normalize
from ..reference import EXCLUDED_ACTIVITIES
from .formats import FORMATS

HOLDER = "Titular Ficticio"
NAME = "[nombre]"
HIDDEN = "[oculto]"
REFERENCE = "[referencia]"
ADDRESS = "Calle Ficticia 1, Localidad Ficticia"
NIF_PERSON, NIF_COMPANY = "00000000T", "B00000000"
FAKES = {
    "IBAN": "ES00 0000 0000 0000 0000 0000",
    "EMAIL": "correo@ficticio.example",
    "TELEFONO": "600 000 000",
}
# Se borran del todo: dicen quién es, no cómo es el riesgo.
IDENTIFYING = ("tomador", "nif", "direccion", "persona_asegurada", "nif_asegurado", "beneficiarios")
# Su valor describe el riesgo. No se ocultan sus mayúsculas, pero se avisa de ellas.
DESCRIPTIVE = ("actividad", "cubierta", "proteccion", "profesion")

UPPER, LOWER = "A-ZÁÉÍÓÚÜÑÇ", "a-záéíóúüñç"
WORD = rf"[{UPPER}][{UPPER}{LOWER}\d'’-]+"
# Palabras en mayúscula seguidas, con sus partículas: «María de la Fuente Gil».
RUN = re.compile(rf"(?<![\w\[]){WORD}(?:[ \t]+(?:(?:de|del|la|las|los|y|i)[ \t]+)*{WORD})*")
HONORIFIC = re.compile(r"\b(?:Don|Doña|D|Dña|Sra?|Dra?|Srta)\.?[ \t]+$", re.IGNORECASE)
STREET = re.compile(
    rf"\b(?:calle|c/|avda\.?|avenida|paseo|plaza|camino|camí|carretera|ctra\.?|ronda|travesía|polígono|urbanización)"
    rf"\s*(?:de\s+|del\s+|la\s+|las\s+|los\s+)*(?-i:[{UPPER}])[^\n,.;]*(?:,?\s*(?:n\.?[º°]?\s*)?\d+\b)?",
    re.IGNORECASE,
)
MONTHS = "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre"
MONEY = r"(?!\s?(?:EUR|€|euros))"
# Lo que la redacción previa al modelo no cubre porque no necesita ser tan estricta.
STRICTER: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:https?://|www\.)\S+", re.IGNORECASE), REFERENCE),
    # El OCR lee a veces la arroba como una Q: «maria Q clinica.es».
    (re.compile(r"(?:[\w.+-]+\s*[@qQ©]\s*)?\b[\w-]+(?:\.[\w-]+)*\.[a-z]{2,10}\b(?!\.\w)"), FAKES["EMAIL"]),
    (re.compile(r"\b[XYZ]?\d{1,2}[.\s]?\d{3}[.\s]?\d{3}[\s-]?[A-Z]\b"), NIF_PERSON),
    (re.compile(r"\b[A-HJNP-SUVW][\s-]?\d{2}[.\s]?\d{3}[.\s]?\d{2,3}[0-9A-J]?\b" + MONEY), NIF_COMPANY),
    (re.compile(r"(?<![\w.,])(?:\+\d{2}[\s-]?)?\d{2,3}(?:[\s-]\d{2,3}){2,3}(?![\w.,]?\d)" + MONEY), FAKES["TELEFONO"]),
    (re.compile(r"\b[A-Z]{1,5}-\d{2,4}-\d{2,}\b"), REFERENCE),
    (re.compile(rf"\b\d{{5}}(?=[ \t]+[{UPPER}\ue000-\uefff])" + MONEY), "00000"),
]  # fmt: skip
DATES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b\d{1,2}([/.-])\d{1,2}\1(\d{4})\b"), r"01\g<1>01\g<1>\2"),
    (re.compile(r"\b(\d{4})-\d{2}-\d{2}\b"), r"\1-01-01"),
    (re.compile(rf"\b\d{{1,2}} de (?:{MONTHS}) (del? )(\d{{4}})\b", re.IGNORECASE), r"1 de enero \1\2"),
    (re.compile(rf"\b\d{{1,2}} de (?:{MONTHS})\b(?! del? \d{{4}})", re.IGNORECASE), "1 de enero"),
]
LONG_CODE = re.compile(r"(?<![\w.,-])(?=(?:[A-Za-z-]*\d){7})[A-Za-z\d-]+(?![\w-]|[.,]\d)" + MONEY)


def _words(text: str) -> set[str]:
    return {w.casefold() for w in re.findall(rf"[{UPPER}{LOWER}]+", text)}


def _printed_labels() -> list[str]:
    return [
        *(s.label for specs in SPECS.values() for s in specs),
        *(s.label for s in contract_specs(True)),
        *(a for names in ALIASES.values() for a in names),
    ]


def _vocabulary() -> frozenset[str]:
    """Lo que ya imprimen los formularios y las siglas del ramo: no identifica a nadie."""
    fixed = [
        *_printed_labels(),
        *(text for f in FORMATS for text in (f.title, *f.boilerplate)),
        *EXCLUDED_ACTIVITIES,
        "Datos del tomador Datos de la persona asegurada Actividad y ubicación Características constructivas",
        "Suma Cuestionario de salud Capital Capitales Coberturas Contacto Presentado Página Documento Descripción",
        "Hormigón Madera Teja Chapa Panel Sándwich Poliuretano Rociadores Extintores Cubierta Ninguno Sí No",
        "Don Doña Dña Sr Sra Srta Dr Dra Hospital Clínica Centro Doctor Doctora Señor Señora",
        "NIF CIF IBAN IMC EUR SL SA SLU BIE BIEs PDF IA RGPD",
    ]
    return frozenset().union(*map(_words, fixed))


VOCABULARY = _vocabulary()


# En una tabla el dato va detrás de su etiqueta sin dos puntos: su mayúscula no es la de un nombre.
AFTER_LABEL = re.compile(
    rf"(?:{'|'.join(re.escape(n) for n in _printed_labels())})\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Anonymous:
    pages: list[str]
    title: str
    doubts: list[str]  # palabras que siguen ahí y podrían ser un nombre
    values: dict[str, Any]  # los datos correctos, ya anonimizados


def _loose(value: str) -> str:
    """El mismo texto aunque cambien los espacios, los puntos o los guiones."""
    return r"[\s.-]*".join(re.escape(c) for c in value if c.isalnum())


class _Mask:
    """Cambia cada hallazgo por una marca de un carácter, para no volver a tocar lo ya sustituido."""

    def __init__(self) -> None:
        self.found: list[str] = []

    def put(self, text: str) -> str:
        if text not in self.found:
            self.found.append(text)
        return chr(0xE000 + self.found.index(text))

    def sub(self, rx: re.Pattern[str], by: str, text: str) -> str:
        return rx.sub(lambda m: self.put(m.expand(by) if "\\" in by else by), text)

    def expand(self, text: str) -> str:
        return re.sub("[\ue000-\uefff]", lambda m: self.found[ord(m[0]) - 0xE000], text)


def anonymize(
    kind: str,
    pages: list[str],
    title: str,
    read: dict[str, Any],
    correct: dict[str, Any],
    *,
    known: Iterable[str] = (),
    hide: Iterable[str] = (),
    specs: Iterable[FieldSpec] | None = None,
) -> Anonymous:
    """`read` es lo que entendió la plataforma y `correct` lo que confirma la persona.

    `known` son otros nombres que se sabe que están, como el del bróker, y `hide` lo que añade a mano
    quien revisa.
    """
    mask = _Mask()
    both = (read, correct)
    descriptive = {str(d[k]) for d in both for k in DESCRIPTIVE if d.get(k)}
    keep = VOCABULARY | frozenset().union(*map(_words, descriptive))
    figures = {str(int(v)) for d in both for v in d.values() if isinstance(v, int | float)}
    exact: list[tuple[re.Pattern[str], str]] = []
    parts: set[str] = set()

    for term in hide:
        if len(term.strip()) >= 2:
            exact.append(
                (re.compile(rf"(?<!\w){r'\s+'.join(map(re.escape, term.split()))}(?!\w)", re.I), HIDDEN)
            )
    for name in sorted({str(d[k]) for d in both for k in IDENTIFYING if d.get(k)}, key=len, reverse=True):
        if normalize(name, "nif"):
            fake = NIF_COMPANY if name[0] in "ABCDEFGHJNPQRSUVW" else NIF_PERSON
            exact.append((re.compile(rf"(?<!\w){_loose(name)}(?!\w)", re.I), fake))
            continue
        fake = ADDRESS if name in {d.get("direccion") for d in both} else HOLDER
        exact.append((re.compile(rf"(?<!\w){r'\s+'.join(map(re.escape, name.split()))}(?!\w)", re.I), fake))
        parts |= {w for w in re.findall(rf"[{UPPER}{LOWER}]{{3,}}", name) if w.casefold() not in keep}
    for name in known:
        exact.append((re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.I), NAME))
    # Un apellido suelto también identifica, pero solo si va en mayúscula: «Prado» y no «prado».
    for part in sorted(parts, key=len, reverse=True):
        body = f"{part[0].upper()}(?i:{re.escape(part[1:])})"
        exact.append((re.compile(rf"(?<!\w){body}(?!\w)"), NAME))

    doubts: dict[str, None] = {}

    def names(text: str) -> str:
        def run(m: re.Match[str]) -> str:
            unknown = [w for w in re.findall(WORD, m[0]) if not _words(w) <= VOCABULARY]
            strange = [w for w in unknown if not _words(w) <= keep]
            if not unknown:
                return m[0]
            if strange and (len(strange) > 1 or _inside_sentence(text, m.start())):
                return mask.put(NAME)
            doubts.update(dict.fromkeys(unknown))
            return m[0]

        return RUN.sub(run, text)

    def clean(text: str) -> str:
        for rx, fake in exact:
            text = mask.sub(rx, fake, text)
        for label, rx in PATTERNS:
            text = _pattern(mask, label, rx, text)
        for rx, fake in (*DATES, *STRICTER):
            text = mask.sub(rx, fake, text)
        text = mask.sub(STREET, ADDRESS, text)
        text = LONG_CODE.sub(lambda m: m[0] if m[0] in figures else mask.put(REFERENCE), text)
        return names(text)

    masked = [clean(p) for p in pages]
    masked_title = clean(title)
    specs = {s.name: s for s in (SPECS[kind] if specs is None else specs)}
    values: dict[str, Any] = {}
    for name, value in correct.items():
        if specs[name].type == "text":
            values[name] = " ".join(mask.expand(clean(str(value))).split())
        elif specs[name].type in ("nif", "iban"):
            values[name] = normalize(mask.expand(clean(str(value))), specs[name].type)
        else:
            values[name] = value
    return Anonymous(
        pages=[mask.expand(p) for p in masked],
        title=mask.expand(masked_title),
        doubts=list(doubts),
        values=values,
    )


def _pattern(mask: _Mask, label: str, rx: re.Pattern[str], text: str) -> str:
    def fake(m: re.Match[str]) -> str:
        person = m[0][-1].isalpha() and m[0][0] in "0123456789XYZ"
        return mask.put(FAKES.get(label) or (NIF_PERSON if person else NIF_COMPANY))

    return rx.sub(fake, text)


def _inside_sentence(text: str, start: int) -> bool:
    """Una mayúscula a mitad de frase suele ser un nombre; al empezar, no dice nada."""
    before = text[:start]
    if HONORIFIC.search(before):
        return True
    if AFTER_LABEL.search(before):
        return False
    line = before.rpartition("\n")[2]
    if not line.strip():
        # Un renglón largo sigue en el siguiente; uno corto es una etiqueta o un título.
        previous = before.rstrip().rpartition("\n")[2]
        if len(previous) < 60:
            return False
    return re.search(r"[:.;!?¿¡«\"(•-]\s*$", before) is None and bool(before.strip())


def printed(pages: list[str], value: Any, type_: str) -> Any:
    """El valor tal como lo lee el agente, si el documento lo lleva. None si no está."""
    if type_ == "bool":
        return value
    if type_ == "text":
        body = r"\s+".join(map(re.escape, str(value).split()))
        for page in pages:
            if m := re.search(rf"(?<!\w){body}(?!\w)", page, re.IGNORECASE):
                return " ".join(m[0].split())
        return None
    found = any(normalize(t.rstrip(".,/-"), type_) == value for p in pages for t in FIGURE.findall(p))
    return value if found else None
