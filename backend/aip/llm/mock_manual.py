"""Redactor simulado: reconoce unas pocas frases de manual, siempre igual. No sustituye a un modelo real."""

import json
import re
import unicodedata
from collections.abc import Callable, Iterator
from typing import Any

_N = r"(\d[\d.]*(?:,\d+)?)"


def _number(text: str) -> float:
    value = float(text.replace(".", "").replace(",", "."))
    return int(value) if value == int(value) else value


def _slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60].strip("-")


def _stem(word: str) -> str:
    """Restaurantes -> restaurante: la regla busca el texto dentro de la actividad declarada."""
    return re.sub(r"(?<=[lnrd])es$|(?<=[aeiou])s$", "", word.strip().lower())


def _excluded(m: re.Match[str]) -> dict[str, Any]:
    names = [n.strip().lower() for n in re.split(r",| y | ni | o ", m[1]) if n.strip()]
    return {
        "id": f"excluida-{_slug(names[0])}",
        "si": [f"actividad contiene [{', '.join(names)}]"],
        "entonces": "rechazar",
        "motivo": "Actividad excluida por el manual: {coincide}",
    }


def _limit(fact: str, reason: str, op: str = ">") -> Callable[[re.Match[str]], dict[str, Any]]:
    def build(m: re.Match[str]) -> dict[str, Any]:
        return {
            "id": f"manual-{_slug(fact)}",
            "si": [f"{fact} {op} {_number(m[1])}"],
            "entonces": "revisar",
            "motivo": reason,
        }

    return build


Pattern = tuple[str, str, str, Callable[[re.Match[str]], dict[str, Any]]]
# Frase, sección (vacía: la que diga el título), parte y contenido.
PATTERNS: list[Pattern] = [
    (r"No se aseguran (?:actividades de )?([^.]+)", "property", "criterio", _excluded),
    (rf"m[áa]s de {_N} siniestros", "property", "criterio", _limit("siniestros_previos", "Demasiados siniestros previos")),
    (rf"a m[áa]s de {_N} kil[óo]metros de un parque de bomberos", "property", "criterio",
     _limit("km_bomberos", "Lejos de un parque de bomberos")),
    (rf"[Ll]os mayores de {_N} años", "life", "criterio", _limit("edad", "Edad por encima de la del manual")),
    (rf"índice de masa corporal (?:superior a|de más de) {_N}", "life", "criterio",
     _limit("imc", "Índice de masa corporal elevado")),
    (rf"[Pp]rima mínima(?: es de|:) {_N}", "", "prima", lambda m: {"prima_minima": _number(m[1])}),
    (rf"[Ff]ranquicia(?: general)?(?: es de|:) {_N}", "", "condicion", lambda m: {"franquicia": _number(m[1])}),
    (rf"sin intervención hasta {_N}", "", "condicion", lambda m: {"automatico_hasta": _number(m[1])}),
    (rf"[Ll]os ([a-záéíóúñ]+) (?:tienen|llevan) una tasa del {_N} por mil", "property", "valor",
     lambda m: {"paso": "Actividad", "es": _stem(m[1]), "vale": _number(m[2])}),
]  # fmt: skip
HEADINGS = {
    "property": r"\bproperty\b|\bmultirriesgo\b",
    "life": r"\blife\b|\bvida\b",
    "suplementos": r"\bsuplementos?\b",
    "siniestros": r"\bsiniestros\b",
    "pagos": r"\bpagos\b",
}


def _sentences(pages: list[str]) -> Iterator[tuple[int, str | None, str]]:
    section: str | None = None
    for number, page in enumerate(pages, 1):
        for block in re.split(r"\n\s*\n|\n(?=\d+\.\s)", page):
            title = block.strip().splitlines()[0] if block.strip() else ""
            if re.match(r"(?:#+|\d+\.)\s", title) and len(title) < 80:
                section = next((s for s, rx in HEADINGS.items() if re.search(rx, title.lower())), None)
                block = block.strip()[len(title) :]
            for sentence in re.split(r"(?<=[.;])\s+(?=[A-ZÁÉÍÓÚ])", " ".join(block.split())):
                if sentence:
                    yield number, section, sentence


def propose(kind: str, pages: list[str], specs: Any = None) -> dict[str, Any]:
    out = []
    for number, section, sentence in _sentences(pages):
        for pattern, fixed, part, build in PATTERNS:
            where = fixed or section
            if where and (m := re.search(pattern, sentence)):
                out.append(
                    {
                        "section": where,
                        "part": part,
                        "content": json.dumps(build(m), ensure_ascii=False),  # JSON es YAML
                        "page": number,
                        "quote": sentence,
                    }
                )
    return {"proposals": out}
