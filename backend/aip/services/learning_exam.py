"""El examen de un cambio aprendido: los documentos corregidos que la IA no vio al proponerlo (ADR 026).

Se vuelven a leer los originales, cada uno sin el cambio y con él. No se guarda ninguna copia, y el resultado solo dice si se acertó.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import learning
from ..contracts import AgentConfig, Change
from ..corrections import same
from ..db import Case, Correction, LearningGroup
from ..documents.reader import InvalidDocument, Page, read_pages
from ..evals import classification
from ..llm.classify import MAX_PAGE_TEXT, MAX_PAGES
from ..llm.reading import interpret
from ..registry import CLASSIFICATION
from ..rulebook import Package
from ..rules import learning as rules
from ..rules.form import fields
from ..storage import IntegrityError
from .hints_evaluation import READ_BY_MOCK, reads_mocked

MAX_DOCUMENTS = 20
AT_ONCE = 4
Load = Callable[[Case, int], Awaitable[bytes]]


@dataclass(frozen=True)
class Reader:
    """Con qué se lee: la versión del agente y las reglas."""

    cfg: AgentConfig
    package: Package


async def _right(row: Correction, pages: list[Page], who: Reader) -> bool:
    expected = row.content["right"]
    if row.agent_id == CLASSIFICATION:
        case = {
            "id": str(row.id),
            "title": "",
            "pages": [p.text[:MAX_PAGE_TEXT] for p in pages[:MAX_PAGES]],
            "expected": {"label": expected},
        }
        return (await classification.run_case(case, who.cfg, who.package))["ok"]
    ex, _ = await interpret(who.cfg, row.kind, pages, specs=fields(row.kind, who.package))
    found = ex.fields.get(row.field)
    return bool(found and found.verified and same(found.value, expected))


async def examine(
    s: AsyncSession, group: LearningGroup, before: Reader, after: Reader, load: Load
) -> dict[str, Any]:
    """`load` abre el documento de un Expediente. Lo que no se pueda abrir no cuenta."""
    rows = await learning.lessons_of(s, group)
    ready: list[tuple[Correction, list[Page]]] = []
    seen_documents = {c.document_sha256 for c in rows if c.id in group.studied}
    lost = 0
    for row in reversed(rows):
        if row.document_sha256 in seen_documents or len(ready) == MAX_DOCUMENTS:
            continue
        seen_documents.add(row.document_sha256)
        case = await s.get(Case, row.case_id)
        try:
            ready.append((row, await asyncio.to_thread(read_pages, await load(case, row.source))))
        except (HTTPException, IntegrityError, InvalidDocument):
            lost += 1
    limit = asyncio.Semaphore(AT_ONCE)

    async def one(row: Correction, pages: list[Page]) -> rules.Seen:
        async with limit:
            return rules.Seen(row.id, await _right(row, pages, before), await _right(row, pages, after))

    seen = await asyncio.gather(*(one(*x) for x in ready))
    report = rules.exam(seen)
    change = Change(**(group.change or {}))
    if reads_mocked(after.cfg) and str(change.part) not in READ_BY_MOCK:
        report |= {
            "passed": False,
            "why": "La IA simulada no lee este cambio. Evalúa con un modelo real, local o de un proveedor (MOCK_LLM=false)",
        }
    return report | {
        "group": group.id,
        "studied": len(group.studied),
        "lost": lost,
        "results": [{"id": x.correction, "before": x.before, "after": x.after} for x in seen],
    }
