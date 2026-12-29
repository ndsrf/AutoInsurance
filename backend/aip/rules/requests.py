"""Qué se le pide al bróker, cuándo puede salir solo y cómo se une lo que contesta."""

import re
from collections.abc import Iterable, Sequence
from typing import Any

from ..contracts import Evidence, Extraction, Gap
from ..llm.schemas import SPECS, FieldSpec, expected
from .reading import confirmation_reason
from .underwriting import FOLLOWS_FROM, unverified

WAIT_SECONDS = 5 * 86400  # si la versión del agente no fija `broker_wait_seconds`


Specs = Sequence[FieldSpec] | None  # los campos de la Compañía, desde la v10. None: los de siempre


def of(kind: str, specs: Specs) -> Sequence[FieldSpec]:
    return SPECS.get(kind, []) if specs is None else specs


def critical(kind: str, specs: Specs = None) -> list[str]:
    return [s.name for s in of(kind, specs) if s.critical]


def labels(kind: str, names: Iterable[str], specs: Specs = None) -> list[str]:
    wanted = set(names)
    return [s.label for s in of(kind, specs) if s.name in wanted]


def gaps(ex: Extraction, needed: Iterable[str]) -> dict[str, list[str]]:
    """`ask`: no está y se puede pedir. `look`: puede que ya lo tengamos, hay que mirar antes."""
    unread = bool(ex.reading and ex.reading.unread_pages)
    ask, look = [], []
    for name in needed:
        f = ex.fields.get(name, Evidence())
        if f.value is None:
            (ask if f.gap in (Gap.ABSENT, Gap.BLANK) and not unread else look).append(name)
    return {"ask": ask, "look": look}


def automatic_request(kind: str, ex: Extraction, reasons: list[str], specs: Specs = None) -> list[str]:
    """Los datos que se pueden pedir sin que nadie lo mire: vacío si queda cualquier otra duda."""
    found = gaps(ex, critical(kind, specs))
    ask = found["ask"]
    if not ask or found["look"]:
        return []
    explained = {unverified(s, ex.fields.get(s.name, Evidence())) for s in of(kind, specs) if s.name in ask}
    explained |= {FOLLOWS_FROM[name] for name in ask if name in FOLLOWS_FROM}
    if ex.reading and ex.reading.only_gaps:
        explained.add(confirmation_reason(ex.reading) or "")
    return ask if set(reasons) <= explained else []


def request_text(case_id: str, kind: str, fields: list[str], message: str = "", specs: Specs = None) -> str:
    parts = [message.strip()] if message.strip() else []
    if fields:
        asked = [s for s in of(kind, specs) if s.name in fields]
        parts.append(
            "Para seguir necesitamos:\n"
            + "\n".join(f"- {s.question or s.label} ({expected(s)})" for s in asked)
        )
        if len(fields) > len(critical(kind, specs)) / 2:
            parts.append("Falta la mayoría de los datos: lo más sencillo es enviar la solicitud completa.")
    parts.append(
        f"Responda a este correo conservando la referencia {case_id} en el asunto. "
        "Puede escribir los datos o adjuntar la solicitud completa."
    )
    return "\n\n".join(parts)


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return re.sub(r"[\W_]+", "", a).casefold() == re.sub(r"[\W_]+", "", b).casefold()
    return a == b


def merge_reply(
    kind: str, current: Extraction, reply: Extraction, source: int, minimum: float, specs: Specs = None
) -> tuple[Extraction, list[str]]:
    """Une una respuesta. Devuelve la extracción nueva y los datos que ha aportado o aclarado.

    Rellena lo vacío y aclara lo dudoso. Lo que contradice un dato fiable queda en `conflicts`.
    """
    fields, conflicts, given = dict(current.fields), dict(current.conflicts), []
    for spec in of(kind, specs):
        old = fields.get(spec.name, Evidence())
        new = reply.fields.get(spec.name, Evidence()).model_copy(update={"source": source})
        sure = new.verified and new.confidence >= minimum
        if new.value is None:
            # Un indicio en la respuesta también se mira antes de volver a preguntar.
            if old.value is None and new.gap == Gap.UNCLEAR:
                fields[spec.name] = new
        elif old.value is None:
            fields[spec.name] = new
            given.append(spec.name)
        elif _same(old.value, new.value):
            conflicts.pop(spec.name, None)
            if sure and not (old.verified and old.confidence >= minimum):
                fields[spec.name] = new
                given.append(spec.name)
        elif sure and not (old.verified and old.confidence >= minimum):
            fields[spec.name] = new
            given.append(spec.name)
        elif new.verified:
            conflicts[spec.name] = new
    flags = list(dict.fromkeys([*current.injection_flags, *reply.injection_flags]))
    merged = current.model_copy(update={"fields": fields, "conflicts": conflicts, "injection_flags": flags})
    return merged, given


def conflict_reasons(kind: str, ex: Extraction, enclosed: int = 0, specs: Specs = None) -> list[str]:
    """`enclosed`: cuántos documentos acompañaban a la solicitud. Los demás son respuestas."""
    return [
        f"{spec.label}: los documentos del envío no coinciden"
        if ex.conflicts[spec.name].source <= enclosed
        else f"{spec.label}: la respuesta del bróker no coincide con lo que ya teníamos"
        for spec in of(kind, specs)
        if spec.name in ex.conflicts
    ]


def conflict_blocker(kind: str, ex: Extraction, specs: Specs = None) -> str | None:
    found = labels(kind, ex.conflicts, specs)
    return f"Elige antes qué valor vale: {', '.join(found)}" if found else None
