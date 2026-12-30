"""Qué campos lleva una solicitud en cada Compañía y cuáles son imprescindibles (ADR 014).

Nadie mantiene una lista de obligatorios: salen de la prima y de los criterios. Si una regla deja de usar un
dato, deja de pedirse.
"""

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from ..contracts import Fit
from ..lines import is_line
from ..llm.schemas import FieldSpec, specs_of
from ..rulebook import OwnField, Package, section_of
from . import engine

TYPE = {
    "texto": "text",
    "numero": "number",
    "entero": "int",
    "dinero": "money",
    "si_no": "bool",
    "opcion": "option",
}


def _spec(f: OwnField, used: set[str], prose: dict[str, tuple[str, ...]]) -> FieldSpec:
    wanted = f.si_falta == "pedir" or (f.si_falta == "si_se_usa" and f.id in used)
    return FieldSpec(
        f.id, f.etiqueta, TYPE[f.tipo], wanted, prose.get(f.id, ()), f.pregunta, tuple(f.valores), **f.hints()
    )


def fields(
    kind: str,
    package: Package | None,
    values: dict[str, Any] | None = None,
    fits: Mapping[str, Fit] | None = None,
) -> tuple[FieldSpec, ...]:
    """Con `values`, lo que no se aplica a ese riesgo deja de ser imprescindible. Sin paquete, los de siempre."""
    if package is None or not is_line(kind):
        return tuple(specs_of(kind))
    section = section_of(kind)
    used = engine.used_fields(section, package)
    # Sin quién, cuánto y con qué NIF no hay contrato, diga lo que diga la tarifa.
    specs = package.section(section).specs()
    # De un campo que ya está en el formulario estándar, el producto sabe además cómo se escribe en un párrafo.
    prose = {s.name: s.prose for s in specs_of(kind)}
    specs += [_spec(f, used, prose) for f in package.own_fields(section)]
    if values is not None:
        out = engine.own_data(section, package, values, fits=fits).not_applicable
        specs = [replace(s, critical=False) if s.name in out else s for s in specs]
    return tuple(specs)
