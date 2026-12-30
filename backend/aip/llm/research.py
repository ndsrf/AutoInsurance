"""La Investigación: el modelo elige la siguiente Consulta. Ni la ejecuta ni saca conclusiones (ADR 011)."""

import json
from collections.abc import Awaitable, Callable

from ..contracts import AgentConfig, LookupChoice, LookupStep
from ..lookups import LOOKUPS
from . import mock
from .client import Step, Tracer, ask_model
from .redaction import Redactor
from .schemas import CHOICE_SCHEMA

CHOOSE = Step(CHOICE_SCHEMA, mock.choose, span="llm.choose_lookup")
MAX_TEXT = 200  # lo que escribe el modelo acaba en el Expediente y en una consulta


def build_prompt(cfg: AgentConfig, declared: str, steps: list[LookupStep]) -> tuple[str, str]:
    allowed = "\n".join(f"- {n}: {LOOKUPS[n].use}" for n in cfg.tool_allowlist if n in LOOKUPS)
    system = f"{cfg.prompt_template}\n\nConsultas permitidas:\n{allowed or '- ninguna'}"
    left = int(cfg.thresholds["max_lookups"]) - len(steps)
    done = json.dumps([s.model_dump(exclude={"why"}) for s in steps], ensure_ascii=False)
    # Son datos de fuera: que no puedan cerrar la etiqueta que los delimita.
    done, declared = (x.replace("<", "‹").replace(">", "›") for x in (done, declared))
    user = (
        f"<actividad_declarada>\n{declared}\n</actividad_declarada>\n"
        f"<consultas_hechas>\n{done}\n</consultas_hechas>\n"
        f"Te quedan {left} Consultas."
    )
    return system, user


async def choose(
    cfg: AgentConfig,
    kind: str,
    declared: str,
    steps: list[LookupStep],
    hide: list[str],
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: Tracer | None = None,
) -> LookupChoice:
    """`hide` son los datos personales del Expediente: el modelo ve un marcador si aparecen en la actividad."""
    redactor = Redactor()
    redactor.hide(hide)
    system, user = build_prompt(cfg, redactor.redact(declared), steps)
    prompt = (system, redactor.redact(user))
    raw = await ask_model(
        cfg, CHOOSE, kind, prompt, [cfg.tool_allowlist, steps], reserve, trace, health=kind == "LIFE"
    )
    p = raw.payload
    if p["action"] != "LOOKUP":
        return LookupChoice(action="FINISH", why=p["why"][:MAX_TEXT])
    return LookupChoice(
        action="LOOKUP",
        tool=p["tool"].strip()[:MAX_TEXT],
        argument=p["argument"].strip()[:MAX_TEXT],
        why=p["why"][:MAX_TEXT],
    )
