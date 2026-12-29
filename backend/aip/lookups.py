"""Catálogo de Consultas que puede pedir la Investigación (ADR 011).

Es la lista de lo que existe. Lo que puede usar cada versión del agente está en su `tool_allowlist`.
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Lookup:
    name: str
    label: str
    use: str  # cómo se le explica al modelo
    path: str
    param: str
    # Dato del Expediente que pone el código. El modelo ni lo ve ni lo elige.
    fact: str | None = None


@dataclass(frozen=True)
class LineLookup(Lookup):
    """Una fuente que puede pedir un Ramo. `param` y `types`, si pregunta con varios datos, van en el mismo orden."""

    param: str | tuple[str, ...]
    types: tuple[str, ...] = ("texto",)
    # Por qué falta lo que aporta, si no lo encuentra y si no se le ha podido preguntar. Vacío: no es una duda.
    unknown: str = ""
    unasked: str = ""
    # De un tercero: si no responde, decide una persona. A las internas se las espera.
    external: bool = False

    def params(self, value: Any) -> dict[str, Any]:
        """`value`: el dato o, si son varios, la lista."""
        if isinstance(self.param, str):
            return {self.param: value}
        return dict(zip(self.param, value, strict=True))


# Las que puede pedir la Investigación: las elige el modelo.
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

UNKNOWN_ADDRESS = "La API de geolocalización no reconoce la dirección"
NO_MORTALITY = "Tabla actuarial sin consultar: falta la edad o si fuma"
# Las que puede pedir un Ramo (ADR 015). Las elige quien escribe el ramo, no un modelo, y se hacen
# siempre. Lo que responden y qué datos salen de ahí está en `rulebook.LOOKUP_FACTS`.
LINE_LOOKUPS: dict[str, LineLookup] = {
    "dominio": LineLookup(
        "evaluation.domain",
        "Análisis externo del dominio",
        "Servicios expuestos, protección del correo y filtraciones conocidas de una web o un dominio",
        "domain",
        "domain",
        unknown="Sin respuesta útil: Análisis externo del dominio",
        external=True,
    ),
    "siniestralidad": LineLookup(
        "evaluation.losses",
        "Siniestralidad previa",
        "Siniestros de los últimos 3 años",
        "losses",
        "nif",
        unknown="Sin respuesta útil: Siniestralidad previa",
    ),
    "ubicacion": LineLookup(
        "evaluation.geo",
        "Geolocalización",
        "Riesgo de inundación y de incendio de una dirección, y distancia a los bomberos",
        "geo",
        "address",
        unknown=UNKNOWN_ADDRESS,
        unasked=UNKNOWN_ADDRESS,
    ),
    "catastro": LineLookup(
        "evaluation.building",
        "Catastro",
        "Año de construcción que consta de un edificio",
        "building",
        "address",
    ),
    "mortalidad": LineLookup(
        "evaluation.actuarial",
        "Tablas actuariales",
        "Mortalidad de una persona según su edad y si fuma",
        "actuarial/mortality",
        ("age", "smoker"),
        types=("entero", "si_no"),
        unknown="Edad fuera de las tablas actuariales",
        unasked=NO_MORTALITY,
    ),
}
CATALOGUE: dict[str, Lookup] = LOOKUPS | {x.name: x for x in LINE_LOOKUPS.values()}
