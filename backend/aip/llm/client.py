"""Cliente del agente de extracción.

El modelo propone valores con cita. Este módulo (código determinista) comprueba que
cada cita existe en la página indicada y convierte los tipos; lo que no se verifica
queda con confianza 0.
"""

import json
import re
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from opentelemetry import trace as otel

from .. import config
from ..contracts import AgentConfig, Evidence, Extraction, Gap
from ..documents.reader import contains_quote
from . import mock, traces
from .redaction import Redactor, injection_flags
from .schemas import EXPECTED, OUTPUT_SCHEMA, SPECS, is_blank, normalize

MAX_OUTPUT_TOKENS = 8000
tracer = otel.get_tracer("aip.llm")
# Lo que queda del presupuesto para la respuesta de la llamada en curso.
OUTPUT_LIMIT: ContextVar[int] = ContextVar("aip_output_limit", default=MAX_OUTPUT_TOKENS)


class ProviderError(Exception):
    """El proveedor falló o devolvió una respuesta inutilizable."""


@dataclass
class RawAnswer:
    payload: dict[str, Any]
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    latency_ms: int


@dataclass
class Attempt:
    """Una llamada a un proveedor, con lo que se le envió (ya redactado) y lo que contestó."""

    provider: str
    model: str
    system: str
    user: str
    response: dict[str, Any] | None
    error: str | None
    tokens_in: int
    tokens_out: int
    latency_ms: int


Tracer = Callable[[Attempt], Awaitable[None]]


def build_prompt(cfg: AgentConfig, kind: str, pages: list[str]) -> tuple[str, str]:
    wanted = "\n".join(f"- {s.name}: {s.label} ({s.type})" for s in SPECS[kind])
    system = f"{cfg.prompt_template}\n\nCampos a extraer:\n{wanted}"
    body = "\n\n".join(f'<pagina numero="{i}">\n{p}\n</pagina>' for i, p in enumerate(pages, 1))
    return system, f"<documento_externo>\n{body}\n</documento_externo>"


def estimate_tokens(text: str) -> int:
    return len(text) // 4 + 1


async def _call_mock(model: str, kind: str, system: str, user: str, pages: list[str]) -> RawAnswer:
    payload = mock.extract(kind, pages)
    return RawAnswer(
        payload,
        "mock",
        "mock-deterministic-1",
        estimate_tokens(system + user),
        estimate_tokens(json.dumps(payload)),
        0,
    )


async def _call_anthropic(model: str, kind: str, system: str, user: str, pages: list[str]) -> RawAnswer:
    import anthropic

    # Sin `fallbacks` del servidor: en este entorno el modelo exacto está fijado en el
    # registro, y un cambio silencioso rompería la trazabilidad. El respaldo es explícito.
    async with anthropic.AsyncAnthropic(api_key=config.ANTHROPIC_API_KEY, timeout=90) as c:
        try:
            r = await c.messages.create(
                model=model,
                max_tokens=OUTPUT_LIMIT.get(),
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={
                    "effort": "medium",
                    "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
                },
            )
        except anthropic.AnthropicError as e:
            raise ProviderError(f"anthropic: {type(e).__name__}") from e
    if r.stop_reason != "end_turn":
        raise ProviderError(f"anthropic: respuesta no utilizable ({r.stop_reason})")
    text = "".join(b.text for b in r.content if b.type == "text")
    return RawAnswer(_parse(text), "anthropic", r.model, r.usage.input_tokens, r.usage.output_tokens, 0)


async def _call_openai(model: str, kind: str, system: str, user: str, pages: list[str]) -> RawAnswer:
    import openai

    async with openai.AsyncOpenAI(api_key=config.OPENAI_API_KEY, timeout=90) as c:
        try:
            r = await c.chat.completions.create(
                model=model,
                max_completion_tokens=OUTPUT_LIMIT.get(),
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "extraction", "strict": True, "schema": OUTPUT_SCHEMA},
                },
            )
        except openai.OpenAIError as e:
            raise ProviderError(f"openai: {type(e).__name__}") from e
    choice = r.choices[0]
    if choice.finish_reason != "stop" or not choice.message.content:
        raise ProviderError(f"openai: respuesta no utilizable ({choice.finish_reason})")
    usage = r.usage
    return RawAnswer(
        _parse(choice.message.content),
        "openai",
        r.model,
        usage.prompt_tokens if usage else 0,
        usage.completion_tokens if usage else 0,
        0,
    )


def _parse(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ProviderError("JSON no válido") from e
    if not isinstance(data, dict) or not isinstance(data.get("fields"), list):
        raise ProviderError("La respuesta no cumple el esquema")
    return data


PROVIDERS: dict[str, Callable[..., Awaitable[RawAnswer]]] = {
    "mock": _call_mock,
    "anthropic": _call_anthropic,
    "openai": _call_openai,
}


def _chain(cfg: AgentConfig) -> list[tuple[str, str]]:
    """Proveedor principal y respaldo, según el registro y las claves disponibles."""
    if config.MOCK_LLM:
        return [("mock", "")]
    keys = {"anthropic": config.ANTHROPIC_API_KEY, "openai": config.OPENAI_API_KEY}
    options = [(cfg.provider, cfg.model), (cfg.fallback_provider, cfg.fallback_model)]
    chain = [(p, m) for p, m in options if p and m and keys.get(p)]
    if not chain:
        raise ProviderError("MOCK_LLM=false, pero no hay ninguna API key configurada")
    return chain


async def extract(
    cfg: AgentConfig,
    kind: str,
    pages: list[str],
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: Tracer | None = None,
) -> tuple[Extraction, int]:
    """Devuelve la extracción verificada y la latencia en ms.

    `reserve` recibe la estimación de tokens antes de cada llamada y puede vetarla.
    """
    redactor = Redactor()
    safe = redactor.redact_pages(pages)
    system, user = build_prompt(cfg, kind, safe)
    last: ProviderError | None = None
    for provider, model in _chain(cfg):
        if reserve:
            await reserve(estimate_tokens(system + user))
        started = time.monotonic()
        with tracer.start_as_current_span("llm.extract") as span:
            span.set_attributes(
                {
                    "gen_ai.system": provider,
                    "gen_ai.request.model": model,
                    "aip.agent": cfg.agent_id,
                    "aip.prompt_version": cfg.prompt_version,
                    "aip.kind": kind,
                }
            )
            try:
                raw = await PROVIDERS[provider](model, kind, system, user, safe)
            except ProviderError as e:
                last = e
                span.set_status(otel.StatusCode.ERROR, str(e))
                if trace:
                    elapsed = int((time.monotonic() - started) * 1000)
                    await trace(Attempt(provider, model, system, user, None, str(e), 0, 0, elapsed))
                continue
            span.set_attributes(
                {"gen_ai.usage.input_tokens": raw.tokens_in, "gen_ai.usage.output_tokens": raw.tokens_out}
            )
        latency = int((time.monotonic() - started) * 1000)
        if trace:
            await trace(
                Attempt(
                    raw.provider,
                    raw.model,
                    system,
                    user,
                    raw.payload,
                    None,
                    raw.tokens_in,
                    raw.tokens_out,
                    latency,
                )
            )
        result = Extraction(
            fields=traces.explain_gaps(kind, verify(kind, raw.payload["fields"], pages, redactor), pages),
            summary=redactor.restore(str(raw.payload.get("summary", ""))),
            injection_flags=injection_flags(pages),
            redacted=redactor.counts,
            provider=raw.provider,
            model=raw.model,
            prompt_version=cfg.prompt_version,
            tokens_in=raw.tokens_in,
            tokens_out=raw.tokens_out,
        )
        return result, latency
    raise last or ProviderError("Sin proveedor")


FIGURE = re.compile(r"[A-Z]?\d[\d.,/-]*[A-Z]?")


def _supported(value: Any, quote: str, kind: str) -> bool:
    """Cifras, fechas y NIF tienen que leerse en la propia cita, no solo en la misma página."""
    if kind not in ("money", "int", "number", "date", "nif"):
        return True
    return any(normalize(t.rstrip(".,/-"), kind) == value for t in FIGURE.findall(quote))


def verify(
    kind: str, proposed: list[dict[str, Any]], pages: list[str], redactor: Redactor
) -> dict[str, Evidence]:
    by_name = {f.get("name"): f for f in proposed if isinstance(f, dict)}
    out: dict[str, Evidence] = {}
    for spec in SPECS[kind]:
        f = by_name.get(spec.name) or {}
        raw = redactor.restore(str(f.get("value") or ""))
        if is_blank(raw):
            out[spec.name] = Evidence(note="No aparece en el documento", gap=Gap.ABSENT)
            continue
        quote = redactor.restore(str(f.get("quote") or ""))
        page = f.get("page")
        cited = isinstance(page, int) and 1 <= page <= len(pages) and contains_quote(pages[page - 1], quote)
        value = normalize(raw, spec.type)
        if not cited:
            note = "La cita no aparece en la página indicada"
        elif value is None:
            note = f"Lo escrito no se entiende como {EXPECTED[spec.type]}"
        elif not _supported(value, quote, spec.type):
            note = "La cita no contiene ese valor"
        else:
            note = None
        conf = min(max(float(f.get("confidence") or 0), 0), 1) if note is None else 0.0
        out[spec.name] = Evidence(
            value=value,
            confidence=conf,
            page=page if cited else None,
            quote=quote or None,
            verified=note is None,
            note=note,
            gap=Gap.UNCLEAR if value is None else None,
        )
    return out


def from_structured(kind: str, data: dict[str, Any]) -> Extraction:
    """API propietaria: sin IA. Los tipos se validan con el mismo contrato."""
    fields = {}
    for spec in SPECS[kind]:
        v = data.get(spec.name)
        if v is None:
            fields[spec.name] = Evidence(note="No informado", gap=Gap.ABSENT)
            continue
        value = v if not isinstance(v, str) else normalize(v, spec.type)
        ok = value is not None
        fields[spec.name] = Evidence(value=value, confidence=1.0 if ok else 0.0, verified=ok)
    return Extraction(fields=fields, summary="Entrada estructurada: sin IA", provider="none")
