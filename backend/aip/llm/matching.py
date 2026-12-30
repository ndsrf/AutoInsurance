"""El agente de Encaje: cuáles de las palabras de la Compañía describen lo que ha escrito el bróker (ADR 021).

Elige de una lista cerrada. Qué se hace con ello, y con lo que no contesta, lo dice `rules/fitting.py`.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from ..contracts import AgentConfig, Fit
from . import client, mock_language
from .redaction import Redactor
from .schemas import MATCH_SCHEMA

MATCH = client.Step(MATCH_SCHEMA, mock_language.match, span="llm.match")


def build_prompt(cfg: AgentConfig, asked: Mapping[str, Fit], labels: Mapping[str, str]) -> tuple[str, str]:
    lines = "\n".join(
        json.dumps(
            {"name": n, "dato": labels.get(n, n), "texto": f.text, "palabras": f.asked}, ensure_ascii=False
        )
        for n, f in asked.items()
    )
    # Son datos de fuera: que no puedan cerrar la etiqueta que los delimita.
    return cfg.prompt_template, f"<textos>\n{lines.replace('<', '‹').replace('>', '›')}\n</textos>"


def read(payload: dict[str, Any], asked: Mapping[str, Fit]) -> dict[str, Fit]:
    """Un texto sobre el que no contesta, o sobre el que contesta dos veces, se queda sin respuesta."""
    given: dict[str, list[Any]] = {}
    for x in payload["fits"]:
        if isinstance(x, dict) and isinstance(x.get("terms"), list):
            given.setdefault(str(x.get("name")), []).append(x["terms"])
    out = {}
    for name, fit in asked.items():
        answers = given.get(name, [])
        # Una palabra que no está en la lista no es de la Compañía: no se puede saber qué quería decir.
        valid = len(answers) == 1 and set(map(str, answers[0])) <= set(fit.asked)
        out[name] = fit.model_copy(
            update={"terms": [w for w in fit.asked if w in answers[0]] if valid else None}
        )
    return out


async def match(
    cfg: AgentConfig,
    kind: str,
    asked: Mapping[str, Fit],
    labels: Mapping[str, str],
    hide: list[str],
    health: bool,
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: client.Tracer | None = None,
) -> dict[str, Fit]:
    """`hide` son los datos personales del Expediente: el modelo ve un marcador si aparecen en un texto."""
    if not asked:
        return {}
    redactor = Redactor()
    redactor.hide(hide)
    safe = {n: f.model_copy(update={"text": redactor.redact(f.text)}) for n, f in asked.items()}
    prompt = build_prompt(cfg, safe, labels)
    raw = await client.ask_model(cfg, MATCH, kind, prompt, [safe], reserve, trace, health=health)
    return read(raw.payload, asked)
