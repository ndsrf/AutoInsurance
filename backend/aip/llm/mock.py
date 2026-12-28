"""Motor determinista. Lee el texto real del PDF y gradúa la confianza según cómo está escrito."""

import re
from typing import Any

from .schemas import SPECS, FieldSpec

HEDGES = re.compile(
    r"\b(parcialmente|aprox\w*|sin confirmar|pendiente de|según el cliente|estimad\w+|ilegible)",
    re.IGNORECASE,
)


def _find(spec: FieldSpec, pages: list[str]) -> dict[str, Any]:
    for number, page in enumerate(pages, 1):
        m = re.search(rf"(?m)^\s*{re.escape(spec.label)}:\s*(.+?)\s*$", page)
        if m:
            conf = 0.98 if spec.type in ("money", "date", "nif", "iban") else 0.96
            if HEDGES.search(m.group(1)):
                conf -= 0.18
            return _field(spec, m.group(1), number, m.group().strip(), conf)
    for number, page in enumerate(pages, 1):
        flat = " ".join(page.split())
        for pattern in spec.prose:
            if m := re.search(pattern, flat, re.IGNORECASE):
                quote = m["q"]
                conf = 0.94 - (0.16 if HEDGES.search(quote) else 0)
                return _field(spec, m["v"], number, quote, conf)
    return _field(spec, "", 0, "", 0.0)


def _field(spec: FieldSpec, value: str, page: int, quote: str, conf: float) -> dict[str, Any]:
    return {
        "name": spec.name,
        "value": value,
        "page": page,
        "quote": quote,
        "confidence": round(conf, 2),
    }


def extract(kind: str, pages: list[str]) -> dict[str, Any]:
    fields = [_find(s, pages) for s in SPECS[kind]]
    found = [f for f in fields if f["value"]]
    doubts = [f["name"] for f in found if f["confidence"] < 0.9]
    summary = f"{len(found)} de {len(fields)} campos localizados."
    if doubts:
        summary += f" Redacción ambigua en: {', '.join(doubts)}."
    return {"fields": fields, "summary": summary}
