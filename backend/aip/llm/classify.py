"""La Clasificación: el modelo dice qué es un documento, de una lista cerrada. No lo reparte ni decide (ADR 013)."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from functools import partial

from .. import lines
from ..contracts import AgentConfig, DocType, Kind, StepUse, TypeProposal
from ..documents.classify import Known
from ..documents.reader import contains_quote
from . import mock
from .client import Step, Tracer, ask_model, build_document
from .redaction import Redactor
from .schemas import TYPE_SCHEMA

SORT = Step(TYPE_SCHEMA, mock.sort, span="llm.classify")
UNKNOWN = "UNKNOWN"
# Lo que puede contestar el modelo: qué significa, y el tipo y el trámite que le corresponden.
LABELS: dict[str, tuple[str, DocType, str | None]] = {
    "PROPERTY": ("Solicitud de seguro de un edificio, local o nave", DocType.APPLICATION, Kind.PROPERTY),
    "LIFE": ("Solicitud de seguro de vida", DocType.APPLICATION, Kind.LIFE),
    "ENDORSEMENT": ("Petición de cambiar una póliza vigente", DocType.APPLICATION, Kind.ENDORSEMENT),
    "CLAIM": ("Parte o relato de un siniestro que se reclama", DocType.APPLICATION, Kind.CLAIM),
    "PREMIUM": ("Justificante del pago de una prima", DocType.APPLICATION, Kind.PREMIUM),
    "MEDICAL": ("Cuestionario de salud, informe o prueba médica", DocType.MEDICAL, None),
    "REPORT": ("Informe, peritaje, certificado o tasación, sin datos de salud", DocType.REPORT, None),
    "INVOICE": ("Factura o presupuesto de quien hace un trabajo o vende algo", DocType.INVOICE, None),
    "NO_DATA": ("Condiciones generales, avisos legales o publicidad", DocType.NO_DATA, None),
    "OTHER": ("Está claro qué es, y no es nada de lo anterior", DocType.OTHER, None),
}
# Para saber qué es basta con el principio, y así se envía menos.
MAX_PAGES, MAX_PAGE_TEXT = 4, 3_000
MAX_WHY = 200  # acaba en el Expediente


def labels(ramos: Sequence[Known] = ()) -> dict[str, tuple[str, DocType, str | None]]:
    """La lista cerrada de esta Compañía: la del producto y sus Ramos configurables."""
    own = {
        lines.kind(x.id): (f"Solicitud de seguro. {x.descripcion}", DocType.APPLICATION, lines.kind(x.id))
        for x in ramos
    }
    return own | LABELS


def label_of(type_: DocType | None, kind: str | None) -> str:
    if type_ == DocType.APPLICATION and kind and lines.is_line(kind):
        return kind
    return next((name for name, (_, t, k) in LABELS.items() if (t, k) == (type_, kind)), UNKNOWN)


def build_prompt(cfg: AgentConfig, pages: list[str], ramos: Sequence[Known] = ()) -> tuple[str, str]:
    kinds = "\n".join(f"- {name}: {use}" for name, (use, *_) in labels(ramos).items())
    return f"{cfg.prompt_template}\n\nTipos:\n{kinds}\n- {UNKNOWN}: No está claro", build_document(pages)


async def propose(
    cfg: AgentConfig,
    pages: list[str],
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: Tracer | None = None,
    ramos: Sequence[Known] = (),
) -> TypeProposal:
    redactor = Redactor()
    safe = [p[:MAX_PAGE_TEXT] for p in redactor.redact_pages(pages)[:MAX_PAGES]]
    step = replace(SORT, mock=partial(SORT.mock, ramos=ramos)) if ramos else SORT
    raw = await ask_model(cfg, step, "DOCUMENT", build_prompt(cfg, safe, ramos), safe, reserve, trace)
    p = raw.payload
    _, type_, kind = labels(ramos).get(p["type"].strip().upper(), ("", None, None))
    page = p["page"]
    return TypeProposal(
        type=type_,
        kind=kind,
        confidence=min(max(float(p["confidence"]), 0), 1),
        cited=bool(p["quote"].strip())
        and 1 <= page <= len(safe)
        and contains_quote(safe[page - 1], p["quote"]),
        # Con los marcadores puestos: lo que se guarda no nombra a nadie.
        why=redactor.redact(p["why"])[:MAX_WHY],
        step=StepUse(
            agent_id=cfg.agent_id,
            version=cfg.version,
            provider=raw.provider,
            model=raw.model,
            prompt_version=cfg.prompt_version,
        ),
    )
