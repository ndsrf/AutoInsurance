"""De PDF a datos: el formato conocido lo lee el código y todo lo demás, el Agente de extracción."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence

from ..contracts import AgentConfig, Extraction, ReadFormat, Reading
from ..documents.formats import MAIL_TITLE, match
from ..documents.reader import Page, read_pages
from .client import Tracer, extract
from .redaction import injection_flags
from .schemas import FieldSpec


def classify_format(
    kind: str, pages: list[Page], specs: Sequence[FieldSpec] | None = None
) -> tuple[Reading, Extraction | None]:
    """El formato y, si es uno conocido, sus datos."""
    texts = [p.text for p in pages]
    first = next((line for line in texts[0].splitlines() if line.strip()), "") if texts else ""
    if first.strip().startswith(MAIL_TITLE):
        # Aunque lleve pegada una solicitud entera, lo ha escrito alguien a mano.
        return Reading(format=ReadFormat.EMAIL), None
    found = match(kind, texts, specs)
    ocr_pages = [i for i, p in enumerate(pages, 1) if p.ocr]
    if ocr_pages:
        fmt = ReadFormat.SCANNED
    elif found.exact:
        fmt = ReadFormat.STANDARD
    else:
        fmt = ReadFormat.CHANGED if found.format else ReadFormat.OTHER
    reading = Reading(
        format=fmt,
        name=found.format.name if found.format else None,
        differences=found.differences if fmt == ReadFormat.CHANGED else [],
        only_gaps=found.only_gaps and fmt == ReadFormat.CHANGED,
        ocr_pages=ocr_pages,
        unread_pages=[i for i, p in enumerate(pages, 1) if p.unread],
    )
    if fmt != ReadFormat.STANDARD:
        return reading, None
    return reading, Extraction(
        fields=found.fields,
        reading=reading,
        summary=f"Formato conocido ({reading.name}): leído sin IA.",
        injection_flags=injection_flags(texts),
        provider="none",
    )


async def interpret(
    cfg: AgentConfig,
    kind: str,
    pages: list[Page],
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: Tracer | None = None,
    specs: Sequence[FieldSpec] | None = None,
) -> tuple[Extraction, int]:
    """Los datos con su cita y la latencia del modelo en ms, 0 si no se ha llamado."""
    reading, known = classify_format(kind, pages, specs)
    if known:
        return known, 0
    ex, latency = await extract(cfg, kind, [p.text for p in pages], reserve, trace, specs)
    return ex.model_copy(update={"reading": reading}), latency


async def read_document(
    cfg: AgentConfig,
    kind: str,
    data: bytes,
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: Tracer | None = None,
    specs: Sequence[FieldSpec] | None = None,
) -> tuple[Extraction, int]:
    return await interpret(cfg, kind, await asyncio.to_thread(read_pages, data), reserve, trace, specs)
