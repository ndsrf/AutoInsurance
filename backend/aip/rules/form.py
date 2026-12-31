"""Qué campos lleva una solicitud en cada Compañía y cuáles son imprescindibles (ADR 014).

Nadie mantiene una lista de obligatorios: salen de la prima y de los criterios. Si una regla deja de usar un
dato, deja de pedirse.
"""

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from ..contracts import Extraction, Fit
from ..lines import is_line
from ..llm.schemas import CONTRACT, FieldSpec, contract_specs, specs_of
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
    contract: bool = True,
) -> tuple[FieldSpec, ...]:
    """Con `values`, lo que no se aplica a ese riesgo deja de ser imprescindible. Sin paquete, los de siempre.

    `contract`: con la duración, el pago y las personas del contrato. Un Expediente anterior a ellos no los pide."""
    if package is None or not is_line(kind):
        return tuple(specs_of(kind))
    section = section_of(kind)
    used = engine.used_fields(section, package)
    # Sin quién, cuánto y con qué NIF no hay contrato, diga lo que diga la tarifa.
    specs = package.section(section).specs()
    # De un campo que ya está en el formulario estándar, el producto sabe además cómo se escribe en un párrafo.
    prose = {s.name: s.prose for s in specs_of(kind)}
    specs += [_spec(f, used, prose) for f in package.own_fields(section)]
    if contract:
        # Un campo propio que ya se llamara igual sigue siendo el de la Compañía.
        people, taken = package.section(section).on_people, {s.name for s in specs}
        specs += [s for s in contract_specs(people) if s.name not in taken]
        if people and values and other_insured(values):
            specs = [replace(s, critical=True) if s.name == "nif_asegurado" else s for s in specs]
    if values is not None:
        out = engine.own_data(section, package, values, fits=fits).not_applicable
        specs = [replace(s, critical=False) if s.name in out else s for s in specs]
    return tuple(specs)


def has_contract(ex: Extraction) -> bool:
    """Si a este Expediente se le preguntó por los datos del contrato."""
    return any(name in ex.fields for name in CONTRACT)


def other_insured(values: Mapping[str, Any]) -> bool:
    """Si la persona asegurada no es el tomador. Con el mismo NIF, lo es aunque el nombre esté escrito de otra manera."""
    insured, nif = values.get("persona_asegurada"), values.get("nif_asegurado")
    if nif and values.get("nif"):
        return nif != values["nif"]
    return insured is not None and _plain(insured) != _plain(values.get("tomador"))


def _plain(name: Any) -> str:
    return "".join(c for c in str(name or "").casefold() if c.isalnum())
