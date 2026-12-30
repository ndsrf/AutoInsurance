"""Privacidad: un agente encuentra los datos personales que no tienen forma propia (ADR 020).

Primero oculta el código, con lo que sí la tiene (DNI, IBAN…) y un detector local. El agente recibe el texto ya sin eso y solo puede
ocultar más, nunca menos. Lo ve antes que nadie, así que su modelo es local o de un proveedor de `PII_PROVIDERS`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from .. import config
from ..contracts import AgentConfig
from ..documents.reader import contains_quote
from . import client
from .redaction import MIN_NAME, Redactor

if TYPE_CHECKING:
    from .client import Tracer

KINDS = ("NOMBRE", "DIRECCION", "CONTACTO", "IDENTIFICADOR")


def authorised(cfg: AgentConfig) -> AgentConfig | None:
    """La misma versión, solo con los proveedores que pueden ver datos personales y de salud. None si no queda ninguno."""

    def may(provider: str | None) -> bool:
        return provider in client.LOCAL or provider in config.PII_PROVIDERS & config.HEALTH_PROVIDERS

    if client.simulated(cfg):
        return cfg
    if not may(cfg.provider):
        return None
    return cfg if may(cfg.fallback_provider) else cfg.model_copy(update={"fallback_provider": None})


async def hide(
    cfg: AgentConfig | None,
    redactor: Redactor,
    pages: list[str],
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: Tracer | None = None,
) -> tuple[list[str], bool | None]:
    """Las páginas con lo que encuentra también oculto, y si hablan de la salud de alguien.

    `pages` ya ha pasado por `redactor`. None: no hay ningún agente autorizado, y nadie ha mirado si hay datos de salud.
    Si lo hay y falla, falla la lectura: seguir enviaría al proveedor lo que él habría ocultado.
    """
    if cfg is None or (cfg := authorised(cfg)) is None:
        return pages, None
    prompt = (cfg.prompt_template, client.build_document(pages))
    raw = await client.ask_model(cfg, client.HIDE, "DOCUMENT", prompt, pages, reserve, trace, unhidden=True)
    for item in raw.payload["found"]:
        text = str(item.get("text") or "").strip() if isinstance(item, dict) else ""
        # Un marcador ya está oculto, y lo que no está en el texto no se puede ocultar.
        if len(text) >= MIN_NAME and "[[" not in text and any(contains_quote(p, text) for p in pages):
            redactor.add(item["kind"] if item.get("kind") in KINDS else "DATO", text)
    return [redactor.redact(p) for p in pages], raw.payload["health"]
