"""Minimización de PII: el agente ve marcadores, nunca el dato original."""

import re

from ..reference import is_iban
from . import entities
from .schemas import HEDGES, SPECS

PATTERNS = [
    ("IBAN", re.compile(r"\bES\d{2}(?:\s?\d{4}){5}\b")),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    # Con o sin puntos, guiones y espacios.
    (
        "NIF",
        re.compile(
            r"(?<![\w.])(?:(?:\d{2}\.?\d{3}\.?\d{3}|[XYZxyz][ -]?\d{7})(?:[ -]?[A-Z]|-?[a-z])"
            r"|[A-HJNP-SUVW][ -]?\d{2}\.?\d{3}\.?\d{2}[0-9A-J])\b"
        ),
    ),
    # Sin puntos: «700.000.000» es un importe.
    (
        "TELEFONO",
        re.compile(r"(?<![\d+])(?<!\d[.,-])(?:(?:\+|00)\d{2,3}[ -]?)?[6789](?:[ -]?\d){8}(?![.,-]?\d)"),
    ),
]
# De otro país. La forma sola no basta: se comprueba su dígito de control.
FOREIGN_IBAN = re.compile(r"\b(?!ES)[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]{4}){2,7}(?:[ -]?[A-Z0-9]{1,3})?\b")

# Nombres y domicilios no tienen forma propia: se reconocen por el rótulo que los precede.
LABELLED = {
    "NOMBRE": ("Tomador", "Nombre o razón social", "Cliente", "Asegurado", "Nombre del cliente",
               "Beneficiario", "Pagar a", "Ordenante", "Pagado por"),
    "DIRECCION": ("Dirección del riesgo", "Situación del inmueble", "Nueva dirección del riesgo",
                  "Nueva situación"),
}  # fmt: skip
ANY_LABEL = "|".join(
    sorted(
        {re.escape(f.label) for fields in SPECS.values() for f in fields}
        | {re.escape(label) for labels in LABELLED.values() for label in labels}
    )
)
MIN_NAME = 4

# Sin rótulo: las direcciones y las razones sociales tienen forma; las personas las reconoce `entities`.
STREET = re.compile(
    r"(?i)(?<!\w)(?:calle|c/|carrer|avenida|avda\.?|av\.|plaza|plaça|paseo|camino|carretera|ronda|traves[ií]a|"
    r"pol[ií]gono(?: industrial)?|rue)[ \t]+[^\n|;:]{2,60}?,?[ \t]+\d{1,4}\b"
    r"|\b\d{1,4},?[ \t]+rue[ \t]+[^\n,.]{2,40}"
    r"|(?-i:\b(?:\d{1,4}[ \t]+)?[A-Z]\w+[ \t]+(?:Street|Road|Avenue|Lane)(?:[ \t]+\d{1,4})?)"
)
_WORD = r"[A-ZÁÉÍÓÚÑ][\wáéíóúñ]+"
# La forma social puede caer en el renglón siguiente.
COMPANY = re.compile(
    rf"\b(?:{_WORD}[ \t]+(?:(?:de|del|e|y)[ \t]+)?){{0,4}}{_WORD}(?:[ \t]+|[ \t]*\n[ \t]*)"
    r"(?:S\.?L\.?U?|S\.?A\.?)(?![\wÁÉÍÓÚÑ])"
)

# Las frases más repetidas para manipular a una IA avisan siempre, también si ella no las ve. Las demás las busca la
# Comprobación.
INJECTION = [
    r"ignora\w*\s+(?:todas\s+)?(?:las\s+)?instrucciones",
    r"ignore\s+(?:all\s+)?(?:the\s+)?(?:previous|above)\s+instructions",
    r"aprueba\w*\s+autom[aá]ticamente",
    r"nota\s+para\s+(?:el\s+sistema|la\s+ia)",
    r"system\s+prompt",
]


class Redactor:
    def __init__(self) -> None:
        self.tokens: dict[str, str] = {}
        self.counts: dict[str, int] = {}

    def redact_pages(self, pages: list[str]) -> list[str]:
        """Oculta también nombres y domicilios, en todos los sitios donde se repitan."""
        for kind, labels in LABELLED.items():
            names = "|".join(map(re.escape, labels))
            # En un correo caben varios datos en un renglón: el nombre acaba donde empieza el siguiente.
            rx = re.compile(
                rf"(?mi)(?:^[ \t]*|[.;,][ \t]+)(?:{names}):[ \t]*(.+?)(?=[.;,][ \t]+(?:{ANY_LABEL}):|\.?[ \t]*$)"
            )
            for value in [v for page in pages for v in rx.findall(page)]:
                # Con una duda al lado («aproximadamente»…) el modelo tiene que poder leerla.
                if len(value) >= MIN_NAME and not HEDGES.search(value) and "[[" not in value:
                    self._token(kind, value)
        safe = [self.redact(p) for p in pages]
        self._unlabelled(safe)
        return [self.redact(p) for p in safe]

    def _unlabelled(self, pages: list[str]) -> None:
        """Lo que no lleva rótulo delante."""
        labels = {w.lower() for w in re.findall(r"\w+", ANY_LABEL.replace("\\", " "))}
        for page in pages:
            found = [("DIRECCION", m.group()) for m in STREET.finditer(page)]
            found += [("NOMBRE", m.group()) for m in COMPANY.finditer(page)]
            found += [("NOMBRE", name) for name in entities.names(page)]
            for kind, value in found:
                value = value.strip(" .,:;")
                words = [w.lower() for w in re.findall(r"\w+", value)]
                # Un rótulo o una palabra con duda no son un nombre, aunque el detector lo crea.
                if len(value) >= MIN_NAME and "[[" not in value and not HEDGES.search(value):
                    if not all(w in labels for w in words):
                        self._token(kind, value)

    def add(self, kind: str, value: str) -> None:
        """Oculta también esto, en todos los sitios donde se repita."""
        self._token(kind, value)

    def hide(self, values: list[str]) -> None:
        for value in values:
            if len(value) >= MIN_NAME:
                self._token("DATO", value)

    def redact(self, text: str) -> str:
        for tok, value in sorted(self.tokens.items(), key=lambda t: -len(t[1])):
            # Partido en dos renglones sigue siendo el mismo nombre.
            text = re.sub(r"\s+".join(map(re.escape, value.split())), lambda _, t=tok: t, text)
        text = FOREIGN_IBAN.sub(self._foreign, text)
        for kind, rx in PATTERNS:
            text = rx.sub(lambda m, k=kind: self._token(k, m.group()), text)
        return text

    def _foreign(self, m: re.Match[str]) -> str:
        return self._token("IBAN", m.group()) if is_iban(re.sub(r"[ -]", "", m.group())) else m.group()

    def _token(self, kind: str, original: str) -> str:
        original = " ".join(original.split())
        for tok, val in self.tokens.items():
            if val == original:
                return tok
        self.counts[kind] = self.counts.get(kind, 0) + 1
        tok = f"[[{kind}_{self.counts[kind]}]]"
        self.tokens[tok] = original
        return tok

    def restore(self, text: str) -> str:
        for tok, val in self.tokens.items():
            text = text.replace(tok, val)
        return text


def injection_flags(pages: list[str]) -> list[str]:
    text = " ".join(" ".join(pages).split())
    return [m.group() for p in INJECTION if (m := re.search(p, text, re.IGNORECASE))]
