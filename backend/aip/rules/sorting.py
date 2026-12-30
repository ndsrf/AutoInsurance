"""Qué se hace con lo que propone la Clasificación (ADR 013 y 020).

La IA puede dejar un documento en manos de una persona, pero no quitárselo por su cuenta: una factura y lo que
no lleva datos son los únicos tipos que pueden seguir sin que nadie los mire, y piden más.
"""

from ..contracts import DocType, SortedBy, Sorting, TypeProposal

UNSEEN = (DocType.INVOICE, DocType.NO_DATA)
Sorted = tuple[DocType, str | None, Sorting]


def accepted(p: TypeProposal, min_confidence: float) -> bool:
    return p.type is not None and p.cited and p.confidence >= min_confidence


def _doubt(p: TypeProposal, min_confidence: float, orders: bool) -> str | None:
    if p.type is None:
        return "La IA no sabe qué es"
    if not p.cited:
        return "La IA da una cita que no está en el documento"
    if p.confidence < min_confidence:
        return "La IA no está segura"
    if p.type not in (DocType.MEDICAL, DocType.APPLICATION) and p.health:
        return "La IA dice otra cosa, pero lleva datos de salud"
    if p.type in UNSEEN and (orders or p.orders):
        return "El documento intenta dar instrucciones a la IA"
    if p.type == DocType.NO_DATA and not p.confirmed:
        return "La IA dice que no lleva datos, pero la Comprobación no lo confirma"
    return None


def settle(p: TypeProposal, min_confidence: float, orders: bool) -> Sorted:
    """`orders`: si lleva una de las frases conocidas para dar instrucciones, la vea o no la IA."""
    doubt = _doubt(p, min_confidence, orders)
    sorting = Sorting(
        by=SortedBy.AI,
        why=p.why,
        doubt=doubt,
        proposed=p.type,
        proposed_kind=p.kind,
        confidence=p.confidence,
        health=p.health,
        step=p.step,
    )
    if doubt or p.type is None:
        return DocType.OTHER, None, sorting
    return p.type, p.kind, sorting


def nobody(why: str) -> Sorted:
    """Sin IA nadie sabe qué es: lo dice una persona."""
    return (
        DocType.OTHER,
        None,
        Sorting(by=SortedBy.NOBODY, why=why, doubt="Sin la IA, una persona tiene que decir qué es"),
    )


def may_be_medical(sorting: Sorting) -> bool:
    """Si alguien que no trabaja con datos de salud no debería verlo todavía."""
    if sorting.by == SortedBy.NOBODY:
        return True
    return sorting.doubt is not None and (sorting.proposed == DocType.MEDICAL or bool(sorting.health))
