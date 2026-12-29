"""Minimización de PII: el agente ve marcadores, nunca el dato original."""

import re

from .schemas import HEDGES, SPECS

PATTERNS = [
    ("IBAN", re.compile(r"\bES\d{2}(?:\s?\d{4}){5}\b")),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("NIF", re.compile(r"\b(?:\d{8}[A-Z]|[XYZ]\d{7}[A-Z]|[A-HJNP-SUVW]\d{7}[0-9A-J])\b")),
    ("TELEFONO", re.compile(r"(?<!\d)(?<!\d[.,-])(?:\+34\s?)?[6789]\d{2}\s?\d{3}\s?\d{3}(?![.,-]?\d)")),
]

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
        return [self.redact(p) for p in pages]

    def hide(self, values: list[str]) -> None:
        for value in values:
            if len(value) >= MIN_NAME:
                self._token("DATO", value)

    def redact(self, text: str) -> str:
        for tok, value in sorted(self.tokens.items(), key=lambda t: -len(t[1])):
            text = text.replace(value, tok)
        for kind, rx in PATTERNS:
            text = rx.sub(lambda m, k=kind: self._token(k, m.group()), text)
        return text

    def _token(self, kind: str, original: str) -> str:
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
