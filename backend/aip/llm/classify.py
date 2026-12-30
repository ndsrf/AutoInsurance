"""La Clasificación: el modelo dice qué es un documento, de una lista cerrada. No lo reparte ni decide (ADR 013)."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from functools import partial
from typing import Any

from .. import lines
from ..contracts import AgentConfig, DocType, Kind, StepUse, TypeProposal
from ..documents.classify import IDENTITY, Known, identity_fields, plain
from ..documents.reader import contains_quote
from . import check, mail, mock_language, privacy
from .client import CHECK, Step, Tracer, ask_model, build_document
from .redaction import Redactor
from .schemas import TYPE_SCHEMA

SORT = Step(TYPE_SCHEMA, mock_language.sort, span="llm.classify")
UNKNOWN = "UNKNOWN"
# Lo que puede contestar el modelo: qué significa, y el tipo y el trámite que le corresponden.
LABELS: dict[str, tuple[str, DocType, str | None]] = {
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


NOTHING_ABOUT_THEM = "El documento no dice nada de este cliente ni de este riesgo"


def _described(x: Known) -> str:
    also = f" A veces se titula: {', '.join(x.titulos)}." if x.titulos else ""
    about = f" Suele hablar de: {', '.join(x.palabras)}." if x.palabras else ""
    return f"Solicitud de seguro. {x.descripcion}{also}{about}"


def labels(ramos: Sequence[Known] = ()) -> dict[str, tuple[str, DocType, str | None]]:
    """La lista cerrada de esta Compañía: los trámites del producto y sus Ramos."""
    own = {lines.kind(x.id): (_described(x), DocType.APPLICATION, lines.kind(x.id)) for x in ramos}
    return own | LABELS


def label_of(type_: DocType | None, kind: str | None) -> str:
    if type_ == DocType.APPLICATION and kind and lines.is_line(kind):
        return kind
    return next((name for name, (_, t, k) in LABELS.items() if (t, k) == (type_, kind)), UNKNOWN)


def build_prompt(cfg: AgentConfig, pages: list[str], ramos: Sequence[Known] = ()) -> tuple[str, str]:
    kinds = "\n".join(f"- {name}: {use}" for name, (use, *_) in labels(ramos).items())
    names = ", ".join(sorted({"direccion", *(n for fields in IDENTITY.values() for n in fields)}))
    return (
        f"{cfg.prompt_template}\n\nTipos:\n{kinds}\n- {UNKNOWN}: No está claro\n\nNombres para `identity`: {names}",
        build_document(pages),
    )


async def propose(
    cfg: AgentConfig,
    pages: list[str],
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: Tracer | None = None,
    ramos: Sequence[Known] = (),
) -> TypeProposal:
    redactor = Redactor()
    beginning = [p[:MAX_PAGE_TEXT] for p in redactor.redact_pages(pages)[:MAX_PAGES]]
    safe, health = await privacy.hide(cfg.privacy, redactor, beginning, reserve, trace)
    step = replace(SORT, mock=partial(SORT.mock, ramos=ramos)) if ramos else SORT
    sensitive = health is not False
    raw = await ask_model(
        cfg, step, "DOCUMENT", build_prompt(cfg, safe, ramos), safe, reserve, trace, health=sensitive
    )
    p = raw.payload
    _, type_, kind = labels(ramos).get(p["type"].strip().upper(), ("", None, None))
    page, quote = p["page"], p["quote"].strip()
    cited = bool(quote) and 1 <= page <= len(safe) and contains_quote(safe[page - 1], quote)
    confirmed = False
    if type_ == DocType.NO_DATA and cited and cfg.verification:
        claim = check.Claim(DocType.NO_DATA, "Tipo de documento", NOTHING_ABOUT_THEM, page, quote)
        prompt = check.build_prompt(cfg.verification, [claim], [], safe)
        second = await ask_model(
            cfg.verification, CHECK, "DOCUMENT", prompt, ["DOCUMENT", [claim], [], safe], reserve, trace,
            health=sensitive,
        )  # fmt: skip
        confirmed = check.read(second.payload, safe).verdicts.get(claim.name) == check.SUPPORTS
    text = "\n".join(safe)
    return TypeProposal(
        type=type_,
        kind=kind,
        confidence=min(max(float(p["confidence"]), 0), 1),
        cited=cited,
        confirmed=confirmed,
        # Con los marcadores puestos: lo que se guarda no nombra a nadie.
        orders=check.quoted(p["orders"], safe),
        health=health,
        reference=mail.valid_reference(redactor.restore(p["reference"]), redactor.restore(text)),
        identity=_identity(kind, p["identity"], text, redactor),
        why=redactor.redact(p["why"])[:MAX_WHY],
        step=StepUse(
            agent_id=cfg.agent_id,
            version=cfg.version,
            provider=raw.provider,
            model=raw.model,
            prompt_version=cfg.prompt_version,
        ),
    )


def _identity(kind: str | None, found: list[Any], text: str, redactor: Redactor) -> dict[str, str]:
    """Solo lo que está escrito, y con los nombres que sirven para ese trámite."""
    wanted = identity_fields(kind) if kind else ()
    return {
        x["name"]: plain(redactor.restore(x["value"]))
        for x in found
        if isinstance(x, dict) and x.get("name") in wanted and contains_quote(text, str(x.get("value") or ""))
    }
