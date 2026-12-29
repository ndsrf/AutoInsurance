"""Qué se hace con lo que propone la Clasificación (ADR 013).

La IA puede dejar un documento en manos de una persona, pero no quitárselo por su cuenta: una factura y lo que
no lleva datos son los únicos tipos que pueden seguir sin que nadie los mire, y piden más.
"""

from ..contracts import DocType, Kind, SortedBy, Sorting, TypeProposal

UNSEEN = (DocType.INVOICE, DocType.NO_DATA)
Sorted = tuple[DocType, Kind | None, Sorting]


def accepted(p: TypeProposal, min_confidence: float) -> bool:
    return p.type is not None and p.cited and p.confidence >= min_confidence


def _doubt(p: TypeProposal, words: DocType, min_confidence: float, orders: bool) -> str | None:
    if p.type is None:
        return "La IA no sabe qué es"
    if not p.cited:
        return "La IA da una cita que no está en el documento"
    if p.confidence < min_confidence:
        return "La IA no está segura"
    if words == DocType.MEDICAL and p.type != DocType.MEDICAL:
        return "La IA dice otra cosa, pero su título es de un documento médico"
    if p.type in UNSEEN and orders:
        return "El documento intenta dar instrucciones a la IA"
    if p.type == DocType.NO_DATA and words != DocType.NO_DATA:
        return "La IA dice que no lleva datos, pero su título no lo confirma"
    return None


def settle(
    p: TypeProposal, words: tuple[DocType, Kind | None], min_confidence: float, orders: bool
) -> Sorted:
    """`words` es lo que dicen las palabras del documento y `orders`, si intenta dar instrucciones."""
    doubt = _doubt(p, words[0], min_confidence, orders)
    sorting = Sorting(
        by=SortedBy.AI,
        why=p.why,
        doubt=doubt,
        proposed=p.type,
        proposed_kind=p.kind,
        confidence=p.confidence,
        step=p.step,
    )
    if doubt or p.type is None:
        return DocType.OTHER, None, sorting
    return p.type, p.kind, sorting


def fall_back(words: tuple[DocType, Kind | None], why: str) -> Sorted:
    """Sin IA. Lo que no sea un Formato conocido ya lo confirma una persona; el resto tampoco sigue solo."""
    type_, kind = words
    doubt = "Sin la IA, una persona tiene que confirmar qué es" if type_ in UNSEEN else None
    sorting = Sorting(by=SortedBy.RESERVE, why=why, doubt=doubt, proposed=type_, proposed_kind=kind)
    return (DocType.OTHER, None, sorting) if doubt else (type_, kind, sorting)
