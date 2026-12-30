"""La Comprobación: otra llamada mira si cada cita dice lo que se afirma y busca lo que se ha dejado (ADR 020).

No propone valores. Sus respuestas solo quitan confianza o explican un hueco: que la cita exista, y que lleve escrito lo
que se puede leer tal cual, lo comprueba el código en `client.verify`.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..contracts import AgentConfig
from ..documents.reader import contains_quote
from . import client, privacy
from .redaction import Redactor
from .schemas import FieldSpec, expected

SUPPORTS, CONTRADICTS, UNCLEAR, BLANK = VERDICTS = ("SUPPORTS", "CONTRADICTS", "UNCLEAR", "BLANK")


@dataclass(frozen=True)
class Claim:
    """Lo que otro agente afirma, con la cita en la que se apoya."""

    name: str
    label: str
    value: str
    page: int
    quote: str
    type: str = "text"
    options: tuple[str, ...] = ()


@dataclass(frozen=True)
class Seen:
    """Dónde habla el documento de un dato que se ha quedado vacío."""

    page: int
    quote: str
    blank: bool


@dataclass(frozen=True)
class Checked:
    verdicts: dict[str, str] = field(default_factory=dict)
    gaps: dict[str, Seen] = field(default_factory=dict)
    orders: list[str] = field(default_factory=list)


def to_check(
    specs: Sequence[FieldSpec], proposed: list[Any], pages: list[str]
) -> tuple[list[Claim], list[FieldSpec]]:
    """Lo que hay que comprobar y los datos que nadie ha encontrado. Una cita inventada no llega a preguntarse."""
    by_name = {f.get("name"): f for f in proposed if isinstance(f, dict)}
    claims, missing = [], []
    for s in specs:
        f = by_name.get(s.name) or {}
        value, quote, page = str(f.get("value") or "").strip(), str(f.get("quote") or ""), f.get("page")
        if not value:
            missing.append(s)
        elif isinstance(page, int) and 1 <= page <= len(pages) and contains_quote(pages[page - 1], quote):
            claims.append(Claim(s.name, s.label, value, page, quote, s.type, s.options))
    return claims, missing


def _data(text: str) -> str:
    """Son datos de fuera: que no puedan cerrar la etiqueta que los delimita."""
    return text.replace("<", "‹").replace(">", "›")


def build_prompt(
    cfg: AgentConfig, claims: Sequence[Claim], missing: Sequence[FieldSpec], pages: list[str]
) -> tuple[str, str]:
    wanted = "\n".join(f"- {s.name}: {s.label} ({expected(s)}){client._hints(s)}" for s in missing)
    system = f"{cfg.prompt_template}\n\nDatos sin encontrar:\n{wanted or '- ninguno'}"
    said = "\n".join(
        json.dumps(
            {"name": c.name, "dato": c.label, "valor": c.value, "pagina": c.page, "cita": c.quote},
            ensure_ascii=False,
        )
        for c in claims
    )
    return system, f"<afirmaciones>\n{_data(said)}\n</afirmaciones>\n\n{client.build_document(pages)}"


def _quoted(item: Any, pages: list[str]) -> bool:
    page = item.get("page") if isinstance(item, dict) else None
    return (
        isinstance(page, int)
        and 1 <= page <= len(pages)
        and contains_quote(pages[page - 1], str(item.get("quote") or ""))
    )


def quoted(items: list[Any], pages: list[str]) -> list[str]:
    return [str(x["quote"]) for x in items if _quoted(x, pages)]


def read(payload: dict[str, Any], pages: list[str]) -> Checked:
    """Lo que contesta el modelo, sin lo que no cumple el contrato ni lo que cita mal."""
    verdicts: dict[str, str] = {}
    for c in payload["checks"]:
        if isinstance(c, dict) and c.get("verdict") in VERDICTS:
            # Si dice dos cosas del mismo dato, no dice ninguna.
            verdicts[c["name"]] = (
                c["verdict"] if verdicts.get(c["name"], c["verdict"]) == c["verdict"] else UNCLEAR
            )
    gaps = {
        m["name"]: Seen(m["page"], str(m["quote"]), m.get("state") == BLANK)
        for m in payload["missing"]
        if _quoted(m, pages)
    }
    return Checked(verdicts, gaps, quoted(payload["orders"], pages))


async def mentions(
    cfg: AgentConfig,
    kind: str,
    specs: Sequence[FieldSpec],
    pages: list[str],
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: client.Tracer | None = None,
) -> list[str]:
    """De cuáles de esos datos habla el texto. No dice cuánto valen."""
    if not specs:
        return []
    redactor = Redactor()
    safe, health = await privacy.hide(cfg.privacy, redactor, redactor.redact_pages(pages), reserve, trace)
    prompt = build_prompt(cfg, [], specs, safe)
    raw = await client.ask_model(
        cfg, client.CHECK, kind, prompt, [kind, [], list(specs), safe], reserve, trace,
        health=health is not False or kind == "LIFE",
    )  # fmt: skip
    gaps = read(raw.payload, safe).gaps
    return [s.name for s in specs if s.name in gaps and not gaps[s.name].blank]
