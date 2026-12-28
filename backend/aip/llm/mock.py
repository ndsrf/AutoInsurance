"""Sustituto determinista del modelo, para la demo sin claves.

Lee el texto real del PDF y gradúa la confianza según cómo está escrito. Entiende los formatos
de `documents/variants.py`; con otros deja datos sin encontrar.
"""

import re
from typing import Any

from .schemas import HEDGES, SPECS, FieldSpec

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
    "importe": ("Total reclamado", "Total abonado"),
    "beneficiario": ("Pagar a",),
    "iban": ("Cuenta de abono",),
    "referencia": ("Contrato n.º",),
    "ordenante": ("Pagado por",),
    "ref_banco": ("Operación",),
}


LONG = {"descripcion"}  # ocupa varios renglones


def _names(spec: FieldSpec) -> str:
    return "|".join(re.escape(a) for a in (spec.label, *ALIASES.get(spec.name, ())))


def _find(spec: FieldSpec, pages: list[str], others: str) -> dict[str, Any]:
    for number, page in enumerate(pages, 1):
        m = re.search(rf"(?m)^\s*{re.escape(spec.label)}:\s*(.+?)\s*$", page)
        if m:
            conf = 0.98 if spec.type in ("money", "date", "nif", "iban") else 0.96
            if HEDGES.search(m.group(1)):
                conf -= 0.18
            return _field(spec, m.group(1), number, m.group().strip(), conf)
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
    names = "|".join(_names(s) for s in SPECS[kind])
    fields = [_find(s, pages, names) for s in SPECS[kind]]
    found = [f for f in fields if f["value"]]
    doubts = [f["name"] for f in found if f["confidence"] < 0.9]
    summary = f"{len(found)} de {len(fields)} campos localizados."
    if doubts:
        summary += f" Redacción ambigua en: {', '.join(doubts)}."
    return {"fields": fields, "summary": summary}
