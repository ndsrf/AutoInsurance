"""Tipo de documento a partir de su texto."""

import re

from ..contracts import Kind

# Primero, cómo se titula. El orden importa: un suplemento o un justificante también mencionan la póliza.
TITLES = [
    (Kind.PREMIUM, r"justificante de transferencia|bordereau"),
    (Kind.CLAIM, r"parte de siniestro|declaración de siniestro"),
    (Kind.ENDORSEMENT, r"suplemento"),
    (Kind.LIFE, r"seguro de vida"),
    (Kind.PROPERTY, r"multirriesgo|property"),
]
# Después, de qué habla. Hacen falta dos indicios y que ningún otro tipo tenga tantos.
HINTS = {
    Kind.PREMIUM: ("transferencia", "ordenante", "recibo de prima", "pago de la prima", "concepto"),
    Kind.CLAIM: ("siniestro", "factura", "daños", "reparación", "ocurrencia", "reclama", "indemniza"),
    Kind.ENDORSEMENT: ("modificar", "modificación", "ampliar la", "ampliación", "póliza vigente"),
    Kind.LIFE: ("fumador", "tabaco", "antecedentes médicos", "fallecimiento", "masa corporal", "profesión"),
    Kind.PROPERTY: ("cubierta", "inmueble", "edificio", "superficie", "contra incendios", "construcción"),
}


def classify(pages: list[str]) -> Kind | None:
    """None si no está claro: es mejor preguntar que abrir el proceso equivocado."""
    text = " ".join(" ".join(pages).split()).lower()
    for kind, pattern in TITLES:
        if re.search(pattern, text[:600]):
            return kind
    scores = sorted(((sum(h in text for h in hints), kind) for kind, hints in HINTS.items()), reverse=True)
    (best, kind), (second, _) = scores[:2]
    return kind if best >= 2 and best > second else None
