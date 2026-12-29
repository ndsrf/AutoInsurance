"""Qué campos lleva una solicitud en cada Compañía y cuáles son imprescindibles (ADR 013).

Nadie mantiene una lista de obligatorios: salen de la prima y de los criterios. Si una regla deja de usar un
dato, deja de pedirse.
"""

from dataclasses import replace
from typing import Any

from ..llm.schemas import SPECS, FieldSpec
from ..rulebook import SECTION_OF, OwnField, Package
from . import engine

# Sin esto no hay contrato, diga lo que diga la tarifa.
ALWAYS = {
    "PROPERTY": {"tomador", "nif", "direccion", "suma_asegurada"},
    "LIFE": {"tomador", "nif", "capital"},
}
TYPE = {"texto": "text", "numero": "number", "dinero": "money", "si_no": "bool", "opcion": "option"}


def _spec(f: OwnField) -> FieldSpec:
    return FieldSpec(
        f.id, f.etiqueta, TYPE[f.tipo], f.si_falta == "pedir", question=f.pregunta, options=tuple(f.valores)
    )


def fields(kind: str, package: Package | None, values: dict[str, Any] | None = None) -> tuple[FieldSpec, ...]:
    """Con `values`, lo que no se aplica a ese riesgo deja de ser imprescindible. Sin paquete, los de siempre."""
    if package is None or kind not in ALWAYS:
        return tuple(SPECS.get(kind, []))
    section = SECTION_OF[kind]
    used = engine.used_fields(section, package) | ALWAYS[kind]
    specs = [replace(s, critical=s.name in used) for s in SPECS[kind]]
    specs += [_spec(f) for f in package.own_fields(section)]
    if values is not None:
        out = engine.own_data(section, package, values).not_applicable
        specs = [replace(s, critical=False) if s.name in out else s for s in specs]
    return tuple(specs)
