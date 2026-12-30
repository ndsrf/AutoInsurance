"""Copia opcional en Langfuse de las llamadas a la IA (ADR 022). Sin `LANGFUSE_URL` no hace nada.

La traza que cuenta es la cifrada de cada Expediente. Aquí va una copia para verla y comparar modelos: solo texto ya
redactado y nunca el que puede llevar datos de salud. Si Langfuse no responde se pierde la copia, no el Expediente.
"""

import hashlib
import json
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Any

import httpx
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanContext, Status, StatusCode, TraceFlags
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from . import config
from .db import Case, Customer, LlmCall
from .llm.client import Attempt

RESOURCE = Resource({SERVICE_NAME: "aip"})
BATCH = 500
# Lo que puede tardar en entrar una llamada que ya estaba de camino cuando se borró al cliente.
IN_FLIGHT = timedelta(minutes=5)
TIMEOUT = 10


class Unavailable(Exception):
    """Hay copias que borrar y Langfuse no está."""


def enabled() -> bool:
    return bool(config.LANGFUSE_URL)


def _auth() -> httpx.BasicAuth:
    return httpx.BasicAuth(config.LANGFUSE_PUBLIC_KEY, config.LANGFUSE_SECRET_KEY)


def api() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=f"{config.LANGFUSE_URL}/api/public", auth=_auth(), timeout=TIMEOUT)


@cache
def queue() -> BatchSpanProcessor:
    """Envía desde otro hilo. Si se llena o no hay nadie al otro lado, descarta."""
    signed = next(_auth().auth_flow(httpx.Request("POST", config.LANGFUSE_URL)))
    headers = {"authorization": signed.headers["authorization"], "x-langfuse-ingestion-version": "4"}
    exporter = OTLPSpanExporter(
        f"{config.LANGFUSE_URL}/api/public/otel/v1/traces", headers=headers, timeout=TIMEOUT
    )
    return BatchSpanProcessor(exporter)


# --- Qué se envía -------------------------------------------------------------
def _digest(text: str, size: int) -> int:
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:size])


def trace_id(name: str) -> int:
    """El mismo nombre da siempre la misma traza: para borrarla no hay que buscarla."""
    return _digest(name, 16)


def _ns(at: datetime) -> int:
    return int((at if at.tzinfo else at.replace(tzinfo=UTC)).timestamp() * 1e9)


def span(
    name: str,
    trace: int,
    id_: int,
    parent: int | None,
    start: datetime,
    end: datetime,
    attributes: dict[str, Any],
    error: str | None = None,
) -> ReadableSpan:
    def context(span_id: int) -> SpanContext:
        return SpanContext(trace, span_id, is_remote=False, trace_flags=TraceFlags(TraceFlags.SAMPLED))

    return ReadableSpan(
        name=name,
        context=context(id_),
        parent=context(parent) if parent else None,
        resource=RESOURCE,
        attributes={k: v for k, v in attributes.items() if v is not None},
        status=Status(StatusCode.ERROR, error) if error else Status(),
        start_time=_ns(start),
        end_time=_ns(end),
    )


def shown(a: Attempt) -> bool:
    """Los datos de salud no se copian. Si nadie ha dicho que no los haya, tampoco."""
    return a.params.get("health") is False


def origin(provider: str) -> str:
    """Se filtra por él en Langfuse, para no confundir las cifras de la IA simulada con las de un modelo."""
    return "ia-simulada" if provider == "mock" else "ia-real"


def generation(
    a: Attempt, trace: int, parent: int, end: datetime, common: dict[str, Any], text: bool
) -> ReadableSpan:
    """Una llamada al modelo."""
    messages = [{"role": "system", "content": a.system}, {"role": "user", "content": a.user}]
    params = {k: a.params[k] for k in ("max_tokens", "effort") if k in a.params}
    about = common | {
        "langfuse.observation.type": "generation",
        "langfuse.observation.model.name": a.model,
        "langfuse.observation.model.parameters": json.dumps(params),
        "langfuse.observation.usage_details": json.dumps({"input": a.tokens_in, "output": a.tokens_out}),
        "langfuse.observation.metadata.proveedor": a.provider,
        "langfuse.observation.metadata.version_del_agente": a.config_version,
        "langfuse.observation.metadata.version_del_prompt": a.prompt_version,
        "langfuse.version": a.config_version,
    }
    if text:
        about["langfuse.observation.input"] = json.dumps(messages, ensure_ascii=False)
        about["langfuse.observation.output"] = json.dumps(a.response, ensure_ascii=False)
    else:
        about["langfuse.observation.metadata.texto"] = "No se copia: puede llevar datos de salud"
    start = end - timedelta(milliseconds=a.latency_ms)
    return span(a.agent_id, trace, secrets.randbits(64) or 1, parent, start, end, about, a.error)


async def copy_call(s: AsyncSession, call_id: int, a: Attempt) -> None:
    """Envía la copia de una llamada ya guardada con `copied`. Un Expediente es una traza."""
    if not enabled():
        return
    call = await s.get(LlmCall, call_id)
    case_id = call.workflow_id
    first = await s.scalar(
        select(LlmCall)
        .where(LlmCall.workflow_id == case_id, LlmCall.copied)
        .order_by(LlmCall.at, LlmCall.id)
        .limit(1)
    )
    trace, root = trace_id(case_id), _digest(f"raíz {case_id}", 8)
    common = {
        "langfuse.trace.name": case_id,
        "langfuse.session.id": case_id,
        "langfuse.environment": origin(a.provider),
    }
    # La raíz se repite con cada llamada, siempre con el mismo principio: Langfuse se queda con la última.
    start = first.at - timedelta(milliseconds=first.latency_ms)
    queue().on_end(span(f"Expediente {case_id}", trace, root, None, start, call.at, common))
    queue().on_end(generation(a, trace, root, call.at, common, shown(a)))


# --- Borrado ------------------------------------------------------------------
async def _delete(case_ids: Sequence[str]) -> None:
    if not enabled():
        raise Unavailable("Langfuse está apagado")
    try:
        async with api() as c:
            for i in range(0, len(case_ids), BATCH):
                ids = [f"{trace_id(x):032x}" for x in case_ids[i : i + BATCH]]
                (await c.request("DELETE", "/traces", json={"traceIds": ids})).raise_for_status()
    except httpx.HTTPError as e:
        raise Unavailable(f"Langfuse no ha aceptado el borrado: {type(e).__name__}") from e


async def forget(s: AsyncSession, case_ids: Sequence[str]) -> int:
    """Pide borrar las copias de esos Expedientes. Falla si las hay y Langfuse no está: no se dan por borradas.

    No quita la marca: `expire` lo repite cuando ya no puede quedar ninguna de camino.
    """
    found = list(
        await s.scalars(
            select(LlmCall.workflow_id).where(LlmCall.workflow_id.in_(case_ids), LlmCall.copied).distinct()
        )
    )
    if found:
        await _delete(found)
    return len(found)


async def expire(s: AsyncSession, now: datetime) -> int:
    """Borra las copias que han cumplido su plazo y repasa las de los clientes borrados."""
    if not enabled():
        return 0
    old = (
        select(LlmCall.workflow_id)
        .where(LlmCall.copied)
        .group_by(LlmCall.workflow_id)
        .having(func.max(LlmCall.at) < now - timedelta(days=config.LANGFUSE_RETENTION_DAYS))
    )
    erased = (
        select(LlmCall.workflow_id)
        .join(Case, Case.id == LlmCall.workflow_id)
        .join(Customer, Customer.ref == Case.customer_ref)
        .where(LlmCall.copied, Customer.shredded_at < now - IN_FLIGHT)
    )
    due = sorted({*await s.scalars(old), *await s.scalars(erased)})
    if due:
        await _delete(due)
        await s.execute(update(LlmCall).where(LlmCall.workflow_id.in_(due)).values(copied=False))
        await s.commit()
    return len(due)
