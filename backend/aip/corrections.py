"""Anota lo que una persona corrige a la IA, para aprender de ello (ADR 026).

Se anota siempre. Que enseñe algo depende del motivo, que lo dice la persona, y de que el valor bueno esté en el documento,
que lo comprueba el código.
"""

import asyncio
import logging
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .contracts import Cause, DocumentRef, Extraction, Lesson, ReadFormat, StepUse
from .db import Broker, Case, Correction
from .documents.anonymize import anonymize
from .documents.reader import position_of, read_pages
from .llm.client import FIGURE
from .llm.redaction import injection_flags
from .llm.schemas import FieldSpec, normalize, read_value
from .registry import agent_for
from .storage import load_document

log = logging.getLogger("aip.corrections")

DOCUMENT_TYPE, TYPE_LABEL = "tipo_documento", "Tipo de documento"
MAX_PHRASE = 200
BY_CODE = "Lo leyó el código, no la IA"
NO_DOCUMENT = "No hay un documento que la IA leyera"
ELSEWHERE = "El dato venía de otro documento del envío"
NOT_THERE = "El valor correcto no está en la solicitud, así que la IA no podía leerlo"
AN_ORDER = "La frase parece una orden escondida en el documento"
UNREADABLE = "No se ha podido volver a leer el documento"
BACK = "Se ha vuelto a dejar lo que leyó la IA"
ERASED = "Los datos del cliente se han borrado"


def same(a: Any, b: Any) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()
    return a == b


def _line_at(page: str, start: int) -> str:
    """El renglón de esa posición. En una tabla el valor puede ir solo: entonces lleva delante el anterior."""
    first = page.rfind("\n", 0, start) + 1
    line = page[first : (page.find("\n", start) + 1 or len(page) + 1) - 1]
    if page[first:start].strip() or not page[:first].strip():
        return line
    return f"{page[:first].rstrip().rpartition('\n')[2]} {line}"


def phrase_of(pages: Sequence[str], value: Any, type_: str) -> str | None:
    """El renglón donde está ese valor. None si el documento no lo lleva. Un sí o un no no se puede buscar así."""
    for page in pages:
        if type_ in ("text", "option"):
            at = position_of(page, str(value))
        else:
            at = next(
                (m.start() for m in FIGURE.finditer(page) if normalize(m[0].rstrip(".,/-"), type_) == value),
                None,
            )
        if at is not None:
            return " ".join(_line_at(page, at).split())[:MAX_PHRASE]
    return None


def _step(extraction: Extraction, agent: str, case: Case) -> StepUse:
    """Con qué se leyó. Los Expedientes antiguos no lo guardan por pasos."""
    return next((x for x in extraction.steps if x.agent_id == agent), None) or StepUse(
        agent_id=agent,
        version=case.config_version or "",
        provider=extraction.provider,
        model=extraction.model,
        prompt_version=extraction.prompt_version,
    )


async def _pages(case: Case) -> list[str] | None:
    try:
        data = await load_document(DocumentRef(**(case.document or {})))
        return [p.text for p in await asyncio.to_thread(read_pages, data)]
    except Exception as e:  # perder una lección no puede impedir que se corrija el Expediente
        log.warning("No se ha podido releer el documento de %s: %s", case.id, type(e).__name__)
        return None


def _obstacle(ex: Extraction, case: Case, source: int) -> str | None:
    if not ex.reading or not case.document:
        return NO_DOCUMENT
    if ex.reading.format == ReadFormat.STANDARD:
        return BY_CODE
    return ELSEWHERE if source else None


async def note(
    s: AsyncSession,
    case: Case,
    form: str,
    specs: Sequence[FieldSpec],
    given: Mapping[str, str],
    by: str,
    cause: Cause | None,
) -> list[Correction]:
    """Guarda lo que cambia `given` respecto a lo que leyó la IA. `case` es el de antes de corregirlo."""
    ex = Extraction(**((case.data or {}).get("extraction") or {}))
    known = {spec.name: spec for spec in specs}
    changed = []
    for name, raw in given.items():
        old, value = ex.fields.get(name), read_value(known[name], raw)
        before = await s.scalar(
            select(Correction).where(
                Correction.case_id == case.id, Correction.field == name, Correction.source == 0
            )
        )
        # Confirmar lo que leyó no es corregirlo. Si ya estaba corregido, lo que leyó la IA es lo de la primera vez.
        if value is None or (
            before is None and old and (same(old.value, value) or old.note == "Corregido a mano")
        ):
            continue
        changed.append((known[name], value, old, before))
    if not changed:
        return []
    needs = any(_obstacle(ex, case, old.source if old else 0) is None for _, _, old, _ in changed)
    pages = await _pages(case) if needs else None
    broker = await s.get(Broker, case.broker_id)
    names = [broker.name, broker.email_domain] if broker else []
    read = {k: f.value for k, f in ex.fields.items() if f.value is not None}
    agent, out = agent_for(form), []
    for spec, value, old, before in changed:
        source = old.source if old else 0
        obstacle, right = _obstacle(ex, case, source), None
        if obstacle is None and pages is None:
            obstacle = UNREADABLE
        if obstacle is None and spec.type != "bool":
            right = phrase_of(pages or [], value, spec.type)
            obstacle = None if right else NOT_THERE
        seen = before.content.get("read_phrase") if before else (old.quote if old else None)
        if before and same(before.content.get("read"), value):
            obstacle = BACK
        if obstacle is None and injection_flags([right or "", seen or ""]):
            obstacle = AN_ORDER
        phrases = [(right or "")[:MAX_PHRASE], (seen or "")[:MAX_PHRASE]]
        safe = anonymize(form, phrases, "", read, {spec.name: value}, known=names, specs=specs).pages
        content = {
            "read": before.content.get("read") if before else (old.value if old else None),
            "right": value,
            "right_phrase": safe[0],
            "read_phrase": safe[1],
        }
        if before:
            before.content, before.obstacle, before.by = content, obstacle, by
            before.cause = cause or before.cause
            out.append(before)
            continue
        step = _step(ex, agent, case)
        row = _row(
            case,
            spec.name,
            spec.label,
            step,
            by,
            cause,
            obstacle,
            content,
            (case.document or {}).get("sha256"),
        )
        s.add(row)
        out.append(row)
    return out


def _row(
    case: Case,
    field: str,
    label: str,
    step: StepUse,
    by: str,
    cause: Cause | None,
    obstacle: str | None,
    content: dict[str, Any],
    digest: str | None,
    source: int = 0,
) -> Correction:
    return Correction(
        case_id=case.id,
        source=source,
        kind=case.kind,
        broker_id=case.broker_id,
        field=field,
        label=label,
        agent_id=step.agent_id,
        config_version=step.version,
        prompt_version=step.prompt_version,
        provider=step.provider,
        model=step.model,
        rules_version=case.rules_version,
        document_sha256=digest or "",
        cause=cause,
        obstacle=obstacle,
        content=content,
        by=by,
    )


async def note_type(
    s: AsyncSession,
    case: Case,
    source: int,
    document: Mapping[str, Any],
    read: str,
    right: str,
    pages: Sequence[str],
    by: str,
) -> None:
    """Una persona dice qué era de verdad un documento. `pages`: el texto anonimizado que ha revisado."""
    sorting = document.get("sorting") or {}
    step = sorting.get("step")
    if not step or read == right:
        return  # no lo dijo la IA, o acertó
    before = await s.scalar(
        select(Correction).where(
            Correction.case_id == case.id, Correction.field == DOCUMENT_TYPE, Correction.source == source
        )
    )
    first = " · ".join(line.strip() for line in "\n".join(pages).splitlines() if line.strip())[:MAX_PHRASE]
    content = {"read": read, "right": right, "right_phrase": f"{right}: {first}", "read_phrase": read}
    obstacle = AN_ORDER if injection_flags(list(pages)) else None
    if before:
        before.content, before.obstacle, before.by = content, obstacle, by
        return
    s.add(
        _row(
            case,
            DOCUMENT_TYPE,
            TYPE_LABEL,
            StepUse(**step),
            by,
            Cause.MISREAD,
            obstacle,
            content,
            document.get("sha256"),
            source,
        )
    )


def lesson(row: Correction) -> Lesson:
    return Lesson(
        id=row.id,
        read=row.content.get("read_phrase", ""),
        right=row.content.get("right_phrase", ""),
        document=row.document_sha256,
        by=row.by,
    )


def teaches(row: Correction) -> bool:
    return row.cause == Cause.MISREAD and row.obstacle is None and bool(row.content)


async def erase(s: AsyncSession, case_ids: Sequence[str]) -> None:
    """Al borrar a un cliente se queda el recuento, sin nada de lo que decía su documento."""
    for row in await s.scalars(select(Correction).where(Correction.case_id.in_(case_ids))):
        row.content, row.obstacle = {}, ERASED
