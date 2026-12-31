"""El agente de Aprendizaje: junta correcciones del mismo fallo y propone un cambio pequeño (ADR 026).

Son dos llamadas separadas. La que propone solo ve una parte de las correcciones: con las demás se examina el cambio.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Sequence

from pydantic import ValidationError

from ..contracts import AgentConfig, Change, ChangePart, Lesson, StepUse
from . import client, mock_language, privacy
from .redaction import Redactor
from .schemas import CHANGE_SCHEMA, GROUPS_SCHEMA

GROUP = client.Step(GROUPS_SCHEMA, mock_language.group, span="llm.group_corrections")
PROPOSE = client.Step(CHANGE_SCHEMA, mock_language.propose_change, span="llm.propose_change")
MAX_AT_ONCE = 60  # correcciones de un mismo dato en una llamada
MAX_NAMES = 3
Reserve = Callable[[int], Awaitable[None]] | None


def build_prompt(
    cfg: AgentConfig, task: str, label: str, examples: Sequence[Lesson], hintable: bool
) -> tuple[str, str]:
    told = "" if task == "agrupar" else f"\nEste dato {'admite' if hintable else 'no admite'} indicaciones."
    lines = "\n".join(
        json.dumps({"numero": x.id, "leido": x.read, "correcto": x.right}, ensure_ascii=False)
        for x in examples
    )
    return cfg.prompt_template, f"Tarea: {task}\nDato: {label}{told}\n\n<ejemplos>\n{lines}\n</ejemplos>"


async def _hidden(
    cfg: AgentConfig, lessons: Sequence[Lesson], reserve: Reserve, trace: client.Tracer | None
) -> tuple[list[Lesson], Redactor]:
    """Las frases ya se anonimizaron al guardarlas. Privacidad busca lo que se escapara entonces."""
    redactor = Redactor()
    plain = [t.replace("<", "‹").replace(">", "›") for x in lessons for t in (x.read, x.right)]
    safe, _ = await privacy.hide(cfg.privacy, redactor, redactor.redact_pages(plain), reserve, trace)
    pairs = zip(safe[::2], safe[1::2], strict=True)
    return [
        Lesson(id=x.id, read=read, right=right) for x, (read, right) in zip(lessons, pairs, strict=True)
    ], redactor


async def group(
    cfg: AgentConfig,
    kind: str,
    label: str,
    lessons: Sequence[Lesson],
    reserve: Reserve = None,
    trace: client.Tracer | None = None,
) -> list[object]:
    """Los grupos tal como los da el modelo: `rules.learning.clusters` dice cuáles valen."""
    safe, _ = await _hidden(cfg, lessons, reserve, trace)
    raw = await client.ask_model(
        cfg, GROUP, kind, build_prompt(cfg, "agrupar", label, safe, False), [safe], reserve, trace
    )
    return raw.payload["groups"]


async def propose(
    cfg: AgentConfig,
    kind: str,
    label: str,
    studied: Sequence[Lesson],
    hintable: bool,
    reserve: Reserve = None,
    trace: client.Tracer | None = None,
) -> tuple[Change, StepUse]:
    """Lo que propone el modelo, sin comprobar: `rules.learning.objection` dice si se puede usar."""
    safe, _ = await _hidden(cfg, studied, reserve, trace)
    prompt = build_prompt(cfg, "proponer", label, safe, hintable)
    raw = await client.ask_model(cfg, PROPOSE, kind, prompt, [label, safe, hintable], reserve, trace)
    step = StepUse(
        agent_id=cfg.agent_id,
        version=cfg.version,
        provider=raw.provider,
        model=raw.model,
        prompt_version=cfg.prompt_version,
    )
    try:
        change = Change.model_validate(raw.payload)
    except ValidationError:
        return Change(part=ChangePart.NONE), step
    texts = list(dict.fromkeys(" ".join(t.split()) for t in change.texts if t.strip()))
    return Change(part=change.part, texts=texts[:MAX_NAMES], why=" ".join(change.why.split())[:300]), step
