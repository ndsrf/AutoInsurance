"""Llamadas a las Herramientas de la Compañía: servicios suyos que contestan a una Consulta (ADR 029).

Nada de lo que contestan se da por bueno sin comprobar su tipo, y sus errores no llevan ni lo enviado ni la clave.
"""

import asyncio
import json
import os
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

import httpx

from . import config
from .rulebook import Package, Tool, ToolExample

MAX_BYTES = 64_000


class ToolError(RuntimeError):
    """Por qué no vale lo que ha contestado. `retry`: si puede ser algo pasajero."""

    def __init__(self, why: str, retry: bool = False) -> None:
        super().__init__(why)
        self.retry = retry


def key_name(tool: Tool) -> str:
    return f"TOOL_KEY_{tool.id.upper()}"


def _headers(tool: Tool) -> dict[str, str]:
    if not tool.clave:
        return {}
    if not (key := os.environ.get(key_name(tool))):
        raise ToolError(f"falta su clave: defínela en {key_name(tool)}")
    return {"Authorization": f"Bearer {key}"}


async def _post(tool: Tool, url: str, body: Any, headers: dict[str, str]) -> tuple[int, bytes]:
    try:
        async with (
            asyncio.timeout(tool.segundos),  # el de httpx es por lectura: contestar a gotas lo alargaría
            httpx.AsyncClient(timeout=tool.segundos, follow_redirects=False) as c,
            c.stream("POST", url, json=body, headers=headers) as r,
        ):
            data = b""
            async for part in r.aiter_bytes():
                data += part
                if len(data) > MAX_BYTES:
                    raise ToolError(f"contesta con más de {MAX_BYTES // 1000} KB")
            return r.status_code, data
    except (TimeoutError, httpx.TimeoutException) as e:
        raise ToolError(f"no contesta en {tool.segundos:g} segundos", retry=True) from e
    except httpx.HTTPError as e:
        raise ToolError("no se puede conectar con el servicio", retry=True) from e


def _answer(tool: Tool, status: int, data: bytes) -> dict[str, Any]:
    if status != 200:
        raise ToolError(
            f"contesta con el código {status}, no 200", retry=status >= 500 or status in (408, 429)
        )
    try:
        raw = json.loads(data)
    except ValueError as e:
        raise ToolError("no contesta con JSON válido") from e
    if not isinstance(raw, dict) or not isinstance(raw.get("found"), bool):
        raise ToolError("la respuesta tiene que ser un objeto JSON con «found», true o false")
    told = {"found": raw["found"], "label": tool.nombre, "labels": {x.key: x.etiqueta for x in tool.devuelve}}
    if not raw["found"]:
        return told
    for x in tool.devuelve:
        if (value := raw.get(x.key)) is None:
            continue
        if not x.accepts(value):
            options = f", uno de estos: {', '.join(x.valores)}" if x.valores else ""
            raise ToolError(f"«{x.key}» no es de tipo {x.tipo}{options}")
        told[x.key] = value
    return told


async def ask(tool: Tool, values: Sequence[Any], url: str | None = None) -> dict[str, Any]:
    """Solo se envía lo que declara `recibe`. Con `url` se prueba en otro sitio, sin mirar la lista de servidores."""
    if url is None and urlsplit(tool.url).netloc.lower() not in config.TOOL_HOSTS:
        raise ToolError(f"{urlsplit(tool.url).netloc} no está en TOOL_HOSTS, los servidores autorizados")
    body = {x.nombre: value for x, value in zip(tool.recibe, values, strict=True)}
    return _answer(tool, *await _post(tool, url or tool.url, body, _headers(tool)))


# --- Prueba ----------------------------------------------------------------------------------------------------
async def _example(tool: Tool, e: ToolExample, url: str | None) -> str | None:
    try:
        got = await ask(tool, [e.envia[x.nombre] for x in tool.recibe], url)
    except ToolError as error:
        return str(error)
    if got["found"] != bool(e.responde):
        return "dice que le consta y no debería" if got["found"] else "dice que no le consta y debería"
    wrong = [f"en «{k}» contesta {got.get(k)!r} y no {v!r}" for k, v in e.responde.items() if got.get(k) != v]
    return "; ".join(wrong) or None


async def _without_key(tool: Tool, url: str | None) -> str | None:
    first = tool.ejemplos[0]
    try:
        status, _ = await _post(tool, url or tool.url, first.envia, {})
    except ToolError as e:
        return str(e)
    return None if status in (401, 403) else f"sin la clave contesta {status}: tiene que contestar 401"


async def probe(tool: Tool, url: str | None = None) -> dict[str, Any]:
    """Prueba el servicio de verdad con los ejemplos del fichero. Dice qué hay que corregir."""
    found = [
        {"check": f"Ejemplo {n}", "problem": await _example(tool, e, url)}
        for n, e in enumerate(tool.ejemplos, 1)
    ]
    if tool.clave and any(f["problem"] is None for f in found):
        found.append({"check": "Rechaza a quien no trae la clave", "problem": await _without_key(tool, url)})
    return {
        "tool": tool.id,
        "label": tool.nombre,
        "checks": found,
        "ok": all(f["problem"] is None for f in found),
    }


def changed(draft: Package, active: Package) -> list[Tool]:
    """Las que un borrador añade o cambia: son las que hay que probar."""
    return [t for t in getattr(draft.herramientas, "lista", []) if active.tool(t.id) != t]
