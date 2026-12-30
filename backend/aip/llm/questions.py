"""El agente de Preguntas: contesta a una persona con lo que consta en un Expediente (ADR 025).

El modelo propone frases con sus citas. Solo se enseña una frase si el código encuentra cada cita en su fuente, si sus cifras están
en lo citado y si la Comprobación dice que la cita la apoya. Lo demás se retira y se cuenta.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from ..contracts import AgentConfig, Answer, Outcome, Place, Quoted, Source, Statement, StepUse
from ..documents.reader import contains_quote
from . import check, client, mock_language, privacy
from .redaction import Redactor, injection_flags
from .schemas import ANSWER_SCHEMA, normalize

ASK = client.Step(ANSWER_SCHEMA, mock_language.answer, span="llm.answer")
MAX_STATEMENTS = 5
STATEMENT = "statement"
FIGURE = re.compile(r"\d+(?:[.,]\d+)*")


def _data(text: str) -> str:
    """Son datos de fuera: que no puedan cerrar la etiqueta que los delimita."""
    return text.replace("<", "‹").replace(">", "›")


def build_prompt(cfg: AgentConfig, question: str, sources: Sequence[Source]) -> tuple[str, str]:
    body = "\n".join(f'<fuente id="{s.id}" titulo="{_data(s.title)}">\n{s.text}\n</fuente>' for s in sources)
    return cfg.prompt_template, f"<fuentes>\n{body}\n</fuentes>\n\n<pregunta>\n{_data(question)}\n</pregunta>"


def _figures(text: str) -> set[float]:
    found = (normalize(x, "number") for x in FIGURE.findall(text))
    return {x for x in found if x is not None}


def invented_figures(statement: str, cited: Sequence[str]) -> bool:
    """Si alguna cifra de la frase no está en lo citado. Se admite contar las citas y escribir miles o millones."""
    known = _figures(" ".join(cited))
    return any(x != len(cited) and not {x, x * 1_000, x * 1_000_000} & known for x in _figures(statement))


def supported(payload: dict[str, Any], sources: Sequence[Source]) -> tuple[list[Statement], int]:
    """Las frases con todas sus citas en su sitio, y cuántas no las tienen."""
    by_id, good, dropped = {s.id: s for s in sources}, [], 0
    for item in payload["statements"]:
        text = str(item.get("text") or "").strip() if isinstance(item, dict) else ""
        quotes = _quotes(item.get("citations"), by_id) if text else []
        if quotes and not invented_figures(text, [q.quote for q in quotes]):
            good.append(Statement(text=text, quotes=quotes))
        else:
            dropped += 1
    return good, dropped


def _quotes(citations: Any, by_id: dict[str, Source]) -> list[Quoted]:
    """Vacía si falla una sola: una frase con una cita inventada no es de fiar aunque lleve otra buena."""
    out = []
    for c in citations if isinstance(citations, list) else []:
        source = by_id.get(str(c.get("source"))) if isinstance(c, dict) else None
        quote = str(c.get("quote") or "").strip() if source else ""
        if not source or not contains_quote(source.text, quote):
            return []
        # Una orden escondida en un documento no apoya nada. Que la haya sí consta entre lo anotado.
        if source.is_document and injection_flags([quote]):
            return []
        place = source.place
        if source.is_document and place:
            place = Place(source=place.source, page=place.page, quote=quote)
        out.append(Quoted(source=source.id, title=source.title, quote=quote, place=place))
    return out


async def _confirmed(
    cfg: AgentConfig,
    kind: str,
    statements: list[Statement],
    sources: Sequence[Source],
    ask: Callable[..., Awaitable[client.RawAnswer]],
) -> list[Statement]:
    """Las que la Comprobación da por buenas. La frase puede decir lo contrario que su cita sin cambiar una cifra."""
    cited = {q.source for x in statements for q in x.quotes}
    used = [s for s in sources if s.id in cited]
    number = {s.id: i for i, s in enumerate(used, 1)}
    claims = [
        check.Claim(
            name=f"frase_{i}",
            label="Respuesta a una pregunta sobre el expediente",
            value=x.text,
            page=number[x.quotes[0].source],
            quote=" / ".join(q.quote for q in x.quotes),
            type=STATEMENT,
        )
        for i, x in enumerate(statements, 1)
    ]
    pages = [s.text for s in used]
    prompt = check.build_prompt(cfg, claims, [], pages)
    raw = await ask(cfg, client.CHECK, prompt, [kind, claims, [], pages])
    seen = check.read(raw.payload, pages)
    documents = {i for i, s in enumerate(used, 1) if s.is_document}
    return [
        x
        for c, x in zip(claims, statements, strict=True)
        if seen.verdicts.get(c.name) == check.SUPPORTS
        and not (c.page in documents and any(contains_quote(o, c.quote) for o in seen.orders))
    ]


async def answer(
    cfg: AgentConfig,
    kind: str,
    question: str,
    sources: Sequence[Source],
    hide: Sequence[str] = (),
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: client.Tracer | None = None,
) -> Answer:
    """`hide` son los datos personales que ya se conocen. El modelo ve un marcador en su lugar, también en la pregunta."""
    redactor = Redactor()
    redactor.hide(list(hide))
    pages = redactor.redact_pages([question, *(s.text for s in sources)])
    (asked, *texts), health = await privacy.hide(cfg.privacy, redactor, pages, reserve, trace)
    safe = [s.model_copy(update={"text": _data(t)}) for s, t in zip(sources, texts, strict=True)]
    sensitive = health is not False or kind == "LIFE"

    async def ask(who: AgentConfig, step: client.Step, prompt: tuple[str, str], material: list[Any]):
        return await client.ask_model(who, step, kind, prompt, material, reserve, trace, health=sensitive)

    raw = await ask(cfg, ASK, build_prompt(cfg, asked, safe), [asked, safe])
    step = StepUse(
        agent_id=cfg.agent_id,
        version=cfg.version,
        provider=raw.provider,
        model=raw.model,
        prompt_version=cfg.prompt_version,
    )
    outcome = raw.payload["outcome"]
    if outcome not in (Outcome.ANSWERED, Outcome.DECISION):
        return Answer(outcome=Outcome.NOT_FOUND, step=step)
    good, dropped = supported(raw.payload, safe)
    good, dropped = good[:MAX_STATEMENTS], dropped + len(good[MAX_STATEMENTS:])
    if good and cfg.verification:
        sure = await _confirmed(cfg.verification, kind, good, safe, ask)
        good, dropped = sure, dropped + len(good) - len(sure)
    if not good and outcome == Outcome.ANSWERED:
        return Answer(outcome=Outcome.UNSUPPORTED, dropped=dropped, step=step)
    return Answer(
        outcome=outcome, statements=[_restored(x, redactor) for x in good], dropped=dropped, step=step
    )


def _restored(x: Statement, redactor: Redactor) -> Statement:
    quotes = []
    for q in x.quotes:
        place = q.place and q.place.model_copy(
            update={"quote": redactor.restore(q.place.quote or "") or None}
        )
        quotes.append(q.model_copy(update={"quote": redactor.restore(q.quote), "place": place}))
    return Statement(text=redactor.restore(x.text), quotes=quotes)
