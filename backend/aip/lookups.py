"""Catálogo de Consultas que puede pedir la Investigación (ADR 011).

Es la lista de lo que existe. Lo que puede usar cada versión del agente está en su `tool_allowlist`.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Lookup:
    name: str
    label: str
    use: str  # cómo se le explica al modelo
    path: str
    param: str
    # Dato del Expediente que pone el código. El modelo ni lo ve ni lo elige.
    fact: str | None = None


LOOKUPS = {
    x.name: x
    for x in (
        Lookup(
            "evaluation.company",
            "Registro mercantil",
            "Códigos CNAE que la empresa tiene registrados. Sin argumento.",
            "company",
            "nif",
            fact="nif",
        ),
        Lookup(
            "evaluation.activities",
            "Catálogo de actividades",
            "Códigos CNAE que encajan con un texto. Sin argumento busca la actividad declarada entera. Con otro "
            "texto, por ejemplo un sinónimo, el resultado solo orienta a la persona que decide.",
            "activities",
            "text",
            fact="actividad",
        ),
        Lookup(
            "evaluation.cnae",
            "Ficha CNAE",
            "Clase de tarifa y peligros de un código. El argumento es un código que haya salido antes.",
            "cnae",
            "code",
        ),
        Lookup(
            "evaluation.inspection",
            "Última inspección",
            "Resultado de la última inspección del edificio. Sin argumento.",
            "inspection",
            "address",
            fact="direccion",
        ),
    )
}
