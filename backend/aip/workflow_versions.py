"""Versiones del código de workflow que admite esta imagen (ADR 005).

Cambiar el comportamiento de un workflow es añadir una versión al final. El código decide
con `self.version`; la anterior se conserva mientras le queden Expedientes abiertos.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Version:
    number: int
    patch: str | None  # marca de `workflow.patched`; la 1 no tiene
    change: str


VERSIONS = (
    Version(1, None, "Comportamiento anterior a las versiones"),
    Version(2, "workflow-v2", "Search attribute WorkflowVersion y versión anotada en el Expediente"),
    Version(
        3,
        "workflow-v3",
        "Tarifas, coberturas y Franquicia del Registro de producto; pide los datos que faltan",
    ),
    Version(4, "workflow-v4", "Una persona confirma lo leído de un PDF que no lleva un formato conocido"),
    Version(5, "workflow-v5", "Pide al bróker los datos que faltan, le espera y une su respuesta"),
    Version(
        6,
        "workflow-v6",
        "Cambiar los datos anula la prima ajustada; un aviso del banco no anula una decisión ya firmada",
    ),
    Version(
        7,
        "workflow-v7",
        "Límite por persona y área, reparto entre suscriptores; en Life solo rechaza una persona",
    ),
    Version(
        8,
        "workflow-v8",
        "Una actividad que la tarifa no reconoce se investiga con Consultas; sin clasificar, decide una persona",
    ),
    Version(9, "workflow-v9", "Lee todos los documentos del envío y junta sus datos"),
    Version(
        10,
        "workflow-v10",
        "Decide con el paquete de reglas de la Compañía, fijado al empezar; pide solo los campos que usa",
    ),
    Version(11, "workflow-v11", "Tramita los Ramos configurables y sus siniestros"),
    Version(12, "workflow-v12", "Property y Life son Ramos: sus Consultas salen de su definición"),
    Version(13, "workflow-v13", "Un Suplemento con una cobertura que el ramo no ofrece lo ve una persona"),
    Version(
        14,
        "workflow-v14",
        "Un agente dice con qué palabras de las reglas encaja cada texto; si cambia algo, decide una persona",
    ),
    Version(
        15,
        "workflow-v15",
        "Una solicitud aprobada sale como Oferta y la póliza se emite solo si el bróker la acepta",
    ),
    Version(
        16,
        "workflow-v16",
        "Las pólizas se renuevan, y un siniestro se comprueba con la póliza del día en que ocurrió",
    ),
    Version(
        17,
        "workflow-v17",
        "El contrato lleva duración, forma de pago con impuestos y recargos, persona asegurada y beneficiarios",
    ),
    Version(
        18,
        "workflow-v18",
        "El bróker cambia sin una persona lo que las reglas del Ramo dejan cambiar en su Oferta",
    ),
)
CURRENT = VERSIONS[-1].number


def of_case(recorded: int | None, config_version: str | None, seeded: bool) -> int | None:
    """Versión de un Expediente a partir de la proyección; None si no tiene workflow.

    La versión 1 no anota nada: se reconoce porque su workflow ya fijó la configuración.
    """
    if seeded:
        return None
    return recorded or (1 if config_version else None)


def summary(open_cases: dict[int, int]) -> list[dict]:
    """Cada versión con lo que cambió y cuántos Expedientes abiertos le quedan."""
    return [
        {
            "version": v.number,
            "change": v.change,
            "current": v.number == CURRENT,
            "open_cases": open_cases.get(v.number, 0),
        }
        for v in VERSIONS
    ]
