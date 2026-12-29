"""Qué campos lleva una solicitud en cada Compañía y cuáles son imprescindibles (ADR 014).

Nadie mantiene una lista de obligatorios: salen de la prima y de los criterios. Si una regla deja de usar un
dato, deja de pedirse.
"""

from dataclasses import replace
from typing import Any

from ..lines import is_line
from ..llm.schemas import FieldSpec, specs_of
from ..rulebook import OwnField, Package, section_of
from . import engine

# Sin esto no hay contrato, diga lo que diga la tarifa.
ALWAYS = {
    "PROPERTY": {"tomador", "nif", "direccion", "suma_asegurada"},
    "LIFE": {"tomador", "nif", "capital"},
}
ALWAYS_IN_A_LINE = {"tomador", "nif", "suma_asegurada"}
TYPE = {"texto": "text", "numero": "number", "dinero": "money", "si_no": "bool", "opcion": "option"}


def _spec(f: OwnField) -> FieldSpec:
    return FieldSpec(
        f.id, f.etiqueta, TYPE[f.tipo], f.si_falta == "pedir", question=f.pregunta, options=tuple(f.valores)
    )


def fields(kind: str, package: Package | None, values: dict[str, Any] | None = None) -> tuple[FieldSpec, ...]:
    """Con `values`, lo que no se aplica a ese riesgo deja de ser imprescindible. Sin paquete, los de siempre."""
    if package is None or not (kind in ALWAYS or is_line(kind)):
        return tuple(specs_of(kind))
    section = section_of(kind)
    used = engine.used_fields(section, package) | ALWAYS.get(kind, ALWAYS_IN_A_LINE)
    specs = [replace(s, critical=s.name in used) for s in specs_of(kind)]
    specs += [_spec(f) for f in package.own_fields(section)]
    if values is not None:
        out = engine.own_data(section, package, values).not_applicable
        specs = [replace(s, critical=False) if s.name in out else s for s in specs]
    return tuple(specs)
