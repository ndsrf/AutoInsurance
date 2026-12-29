"""Qué hacer con los documentos de un mismo envío (ADR 010).

Dos solicitudes solo son la misma si coinciden en el cliente o la póliza y nada de lo que las identifica se
contradice. Ante la duda se proponen por separado y lo confirma una persona.
"""

from dataclasses import dataclass, field

from ..contracts import DocType, Extraction, Kind

# Qué puede decir cada documento. Los que no están aquí pueden aportar cualquier dato.
CONTRIBUTES = {
    # El CIF y la fecha de una factura son del taller, no del siniestro.
    DocType.INVOICE: {"factura", "importe"},
    DocType.MEDICAL: {"tomador", "nif", "edad", "profesion", "fumador", "imc", "antecedentes"},
    DocType.REPORT: {
        "tomador", "nif", "actividad", "direccion", "anio_construccion", "cubierta", "proteccion", "superficie",
        "poliza",
    },
}  # fmt: skip
NAMES = {
    DocType.MEDICAL: "un documento médico",
    DocType.REPORT: "un informe",
    DocType.OTHER: "un documento que no se reconoce",
}
SHOWN = 60  # letras del nombre de un fichero que caben en un motivo


@dataclass(frozen=True)
class Paper:
    """Un documento del envío, visto por lo que dice de sí mismo."""

    type: DocType
    kind: Kind | None = None  # el trámite, si es una solicitud, o el que sugiere su tipo
    subjects: frozenset[str] = frozenset()  # DNI, NIF y pólizas que nombra
    identity: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Part:
    """Documentos que irían a un mismo Expediente. El primero es la solicitud."""

    kind: Kind | None
    files: tuple[int, ...]


def same_request(a: Paper, b: Paper) -> bool:
    if a.kind != b.kind or not a.subjects & b.subjects:
        return False
    return all(a.identity[k] == b.identity[k] for k in a.identity.keys() & b.identity.keys())


def split(papers: list[Paper]) -> tuple[list[Part], list[int]]:
    """Un reparto por solicitud y los documentos que no se sabe de cuál son."""
    groups: list[list[int]] = []
    for n, paper in enumerate(papers):
        if paper.type != DocType.APPLICATION:
            continue
        mine = next((g for g in groups if all(same_request(papers[i], paper) for i in g)), None)
        if mine is None:
            groups.append([n])
        else:
            mine.append(n)
    rest = [n for n, p in enumerate(papers) if p.type != DocType.APPLICATION]
    if len(groups) < 2:
        kind = papers[groups[0][0]].kind if groups else None
        return [Part(kind, (*(groups[0] if groups else ()), *rest))], []
    subjects = [frozenset().union(*(papers[i].subjects for i in g)) for g in groups]
    loose = []
    for n in rest:
        paper = papers[n]
        if paper.type == DocType.NO_DATA:
            groups[0].append(n)
            continue
        owners = [g for g, s in zip(groups, subjects, strict=True) if paper.subjects & s]
        if not paper.subjects or (paper.type == DocType.INVOICE and not owners):
            owners = groups  # una factura lleva el CIF del taller
        if paper.kind:
            owners = [g for g in owners if papers[g[0]].kind == paper.kind]
        if len(owners) == 1:
            owners[0].append(n)
        else:
            loose.append(n)
    return [Part(papers[g[0]].kind, tuple(g)) for g in groups], loose


def contribution(type_: DocType | None, read: Extraction) -> Extraction:
    """Deja de lo leído solo lo que ese tipo de documento puede decir."""
    allowed = CONTRIBUTES.get(type_) if type_ else None
    if allowed is None:
        return read
    return read.model_copy(update={"fields": {k: f for k, f in read.fields.items() if k in allowed}})


def named(filename: str) -> str:
    return f"«{filename if len(filename) <= SHOWN else filename[: SHOWN - 1] + '…'}»"


def look_reason(type_: DocType | None, filename: str) -> str | None:
    """Lo que puede llevar algo que ninguna casilla recoge lo mira una persona, aunque no aporte datos."""
    what = NAMES.get(type_ or DocType.OTHER)
    return f"El envío trae {what}: míralo antes de decidir, {named(filename)}" if what else None


def unchecked_invoice(type_: DocType | None, kind: str, read: Extraction, filename: str) -> str | None:
    """Una factura que confirma el parte no hace falta mirarla. Si no se ha podido cotejar, sí."""
    if type_ != DocType.INVOICE:
        return None
    found = [read.fields.get(name) for name in ("factura", "importe")]
    if kind == Kind.CLAIM and all(f and f.value is not None and f.verified for f in found):
        return None
    return f"No se ha podido cotejar la factura con lo demás: {named(filename)}"
