"""El agente de Correo: qué ha escrito el bróker, qué arrastra de mensajes anteriores y cómo llama a su solicitud (ADR 020)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from ..contracts import AgentConfig
from ..documents.reader import contains_quote, position_of
from . import client, mock_language, privacy
from .redaction import Redactor
from .schemas import MAIL_SCHEMA

READ = client.Step(MAIL_SCHEMA, mock_language.read_mail, span="llm.read_mail")
MAX_REFERENCE = 40


@dataclass(frozen=True)
class MailText:
    written: str  # lo que ha escrito el bróker en este correo
    previous: str = ""  # lo que arrastra
    reference: str | None = None


def valid_reference(raw: str, text: str) -> str | None:
    """La referencia tiene que estar escrita y llevar alguna cifra. Sin eso no sirve para unir un correo."""
    ref = raw.strip()
    if not 3 <= len(ref) <= MAX_REFERENCE or " " in ref or not any(c.isdigit() for c in ref):
        return None
    return ref.upper() if contains_quote(text, ref) else None


async def read(
    cfg: AgentConfig,
    subject: str,
    body: str,
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: client.Tracer | None = None,
) -> MailText:
    text = f"{subject.strip()}\n{body.strip()}".strip()
    redactor = Redactor()
    safe, health = await privacy.hide(cfg.privacy, redactor, redactor.redact_pages([text]), reserve, trace)
    prompt = (cfg.prompt_template, client.build_document(safe))
    raw = await client.ask_model(cfg, READ, "MAIL", prompt, safe, reserve, trace, health=health is not False)
    # El código corta por donde empieza la cita. Si no está en el cuerpo, no se corta nada.
    at = position_of(body, redactor.restore(raw.payload["previous"]))
    return MailText(
        written=(body if at is None else body[:at]).strip(),
        previous="" if at is None else body[at:],
        reference=valid_reference(redactor.restore(raw.payload["reference"]), text),
    )
