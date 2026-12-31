"""Qué enseña una corrección, cuándo hay bastantes y si el cambio ha servido. Funciones puras (ADR 026)."""

import hashlib
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any

from ..contracts import Change, ChangePart, Lesson
from ..documents.reader import contains_quote
from ..llm.redaction import injection_flags

# Con menos se aprendería un error suelto; con una sola persona, su manera de hacer las cosas.
MIN_LESSONS, MIN_PEOPLE = 5, 2
MAX_STUDIED = 5
# Un nombre que solo está en un documento puede ser casualidad, o algo que alguien ha puesto a propósito.
MIN_SEEN_IN = 2
MIN_EXAM, MIN_EXAM_ACCURACY = 2, 0.8
# Con menos lecturas desde el cambio, la diferencia no dice nada.
MIN_READ_AFTER = 10
MAX_TEXT = 300
FIGURE = re.compile(r"\d[\d.,/-]{2,}")


def missing(lessons: Sequence[Lesson]) -> str | None:
    """Qué falta para poder aprender. None si hay bastante."""
    documents, people = len({x.document for x in lessons}), len({x.by for x in lessons})
    if documents < MIN_LESSONS:
        return f"Hay {documents} de las {MIN_LESSONS} correcciones que hacen falta"
    if people < MIN_PEOPLE:
        return "Todas las ha hecho la misma persona: hace falta otra que lo confirme"
    return None


def split(lessons: Sequence[Lesson]) -> tuple[list[Lesson], list[Lesson]]:
    """Las que verá la IA para proponer y las que se guardan para examinarla.

    El orden sale de la huella del documento: nadie elige con cuáles se examina."""
    one_each = {x.document: x for x in lessons}
    ordered = sorted(one_each.values(), key=lambda x: hashlib.sha256(x.document.encode()).hexdigest())
    studied = min(MAX_STUDIED, (len(ordered) + 1) // 2)
    return ordered[:studied], ordered[studied:]


def objection(change: Change, studied: Sequence[Lesson], hintable: bool) -> str | None:
    """Por qué no se puede usar lo que propone la IA. None si se puede."""
    if change.part == ChangePart.NONE or not change.texts:
        return "La IA no ha encontrado un cambio que lo arregle"
    if (change.part == ChangePart.PROMPT) == hintable:
        return "La IA ha propuesto un cambio que no corresponde a este dato"
    if any(len(t) > MAX_TEXT for t in change.texts):
        return "El cambio que propone la IA es demasiado largo"
    if injection_flags(change.texts):
        return "El cambio que propone la IA parece una orden escondida en un documento"
    if any(FIGURE.search(t) for t in change.texts):
        return "El cambio que propone la IA lleva datos de un documento concreto"
    if change.part in (ChangePart.ALSO, ChangePart.UNLIKE):
        for name in change.texts:
            seen = sum(
                contains_quote(
                    x.right.lower() if change.part == ChangePart.ALSO else x.read.lower(), name.lower()
                )
                for x in studied
            )
            if seen < MIN_SEEN_IN:
                return f"«{name}» no está en al menos {MIN_SEEN_IN} de los documentos corregidos"
    elif len(change.texts) > 1:
        return "La IA ha propuesto más de un cambio a la vez"
    return None


def clusters(proposed: Sequence[Any], known: Collection[int]) -> list[tuple[str, list[int]]]:
    """Los grupos de la IA con cada corrección en uno solo y sin ninguna inventada."""
    left, out = set(known), []
    for item in proposed:
        if not isinstance(item, dict):
            continue
        ids = [i for i in dict.fromkeys(item.get("examples") or []) if i in left]
        left -= set(ids)
        if ids:
            out.append((" ".join(str(item.get("title") or "").split())[:120], ids))
    return out


@dataclass(frozen=True)
class Seen:
    """Una corrección del examen, leída sin el cambio y con él."""

    correction: int
    before: bool
    after: bool


def exam(seen: Sequence[Seen]) -> dict[str, Any]:
    """Aprueba si acierta casi todas las que no ha visto, más que antes, y no estropea ninguna."""
    right, was = sum(x.after for x in seen), sum(x.before for x in seen)
    spoilt = [x.correction for x in seen if x.before and not x.after]
    why = None
    if len(seen) < MIN_EXAM:
        why = f"Hacen falta {MIN_EXAM} documentos que la IA no haya visto, y hay {len(seen)}"
    elif spoilt:
        why = "Lee mal alguno que antes leía bien"
    elif was == len(seen):
        why = "Ya se leen bien sin el cambio"
    elif right <= was:
        why = "No lee mejor que antes"
    elif right / len(seen) < MIN_EXAM_ACCURACY:
        why = f"Acierta {right} de {len(seen)}, y hace falta al menos el {MIN_EXAM_ACCURACY:.0%}"
    return {
        "cases": len(seen),
        "before": was,
        "after": right,
        "spoilt": spoilt,
        "why": why,
        "passed": why is None,
    }


@dataclass(frozen=True)
class Rate:
    read: int
    corrected: int

    @property
    def share(self) -> float | None:
        return self.corrected / self.read if self.read else None


def effect(before: Rate, after: Rate) -> str:
    """WAITING, BETTER, SAME o WORSE: cuánto se corrige el dato desde que rige el cambio."""
    if after.read < MIN_READ_AFTER or after.share is None:
        return "WAITING"
    was = before.share or 0.0
    return "BETTER" if after.share < was else "WORSE" if after.share > was else "SAME"
