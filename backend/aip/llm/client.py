"""Cliente del agente de extracción.

Son dos pasos, cada uno con su versión, su prompt y su modelo: la Ingesta localiza los fragmentos que
hablan de cada dato y la Interpretación dice qué valor tienen.

El modelo propone valores con cita. Este módulo (código determinista) comprueba que
cada cita existe en la página indicada y convierte los tipos; lo que no se verifica
queda con confianza 0.
"""

import json
import re
import time
import unicodedata
from collections.abc import Awaitable, Callable, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any

import httpx
from opentelemetry import trace as otel

from .. import config
from ..contracts import AgentConfig, Evidence, Extraction, Gap, StepUse
from ..documents.reader import contains_quote, whole_phrases
from ..version import CODE_VERSION
from . import mock, mock_models, traces
from .redaction import Redactor, injection_flags
from .schemas import (
    LOCATE_SCHEMA,
    OUTPUT_SCHEMA,
    FieldSpec,
    expected,
    is_blank,
    normalize,
    read_value,
    specs_of,
)

MAX_OUTPUT_TOKENS = 8000
EFFORT = "medium"
# Dos llamadas, una por paso, caben en el plazo de la lectura.
OLLAMA_TIMEOUT = 95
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
    agent_id: str
    config_version: str
    prompt_version: str
    # Lo que hace falta, además del texto, para repetir la llamada.
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Step:
    """Qué se le pide al modelo en una llamada."""

    schema: dict[str, Any]
    # El lector simulado de este paso: recibe el tipo y el mismo material que el modelo.
    mock: Callable[[str, list[Any], Sequence[FieldSpec] | None], dict[str, Any]]
    span: str = "llm.extract"


INGEST = Step(LOCATE_SCHEMA, mock.locate)
INTERPRET = Step(OUTPUT_SCHEMA, mock.interpret)
READ = Step(OUTPUT_SCHEMA, mock.extract)  # los dos a la vez: Expedientes anteriores a la separación

Tracer = Callable[[Attempt], Awaitable[None]]


def _wanted(specs: Sequence[FieldSpec]) -> str:
    return "\n".join(
        f"- {s.name}: {s.label} ({f'opción: {expected(s)}' if s.options else s.type}){_hints(s)}"
        for s in specs
    )


def _hints(s: FieldSpec) -> str:
    """Lo que la Compañía explica de un campo, debajo de su nombre. Vacío si no explica nada."""
    told = {
        "Cómo leerlo": s.how,
        "También aparece como": ", ".join(s.also),
        "No confundir con": ", ".join(s.unlike),
        "Ejemplo": s.example,
    }
    return "".join(f"\n  {name}: {text}" for name, text in told.items() if text)


def build_prompt(
    cfg: AgentConfig, kind: str, pages: list[str], specs: Sequence[FieldSpec] | None = None
) -> tuple[str, str]:
    wanted = _wanted(specs_of(kind) if specs is None else specs)
    system = f"{cfg.prompt_template}\n\nCampos a extraer:\n{wanted}"
    return system, build_document(pages)


def build_document(pages: list[str]) -> str:
    body = "\n\n".join(f'<pagina numero="{i}">\n{p}\n</pagina>' for i, p in enumerate(pages, 1))
    return f"<documento_externo>\n{body}\n</documento_externo>"


def interpretation_prompt(
    cfg: AgentConfig, specs: Sequence[FieldSpec], found: list[mock.Passage]
) -> tuple[str, str]:
    system = (
        f"{cfg.prompt_template}\n\nDel documento recibes solo los fragmentos que hablan de cada campo. "
        f"Cita el texto del fragmento y su página.\n\nCampos a extraer:\n{_wanted(specs)}"
    )
    body = "\n\n".join(
        f'<fragmento campo="{p.name}" pagina="{p.page}">\n{p.quote}\n</fragmento>' for p in found
    )
    return system, f"<documento_externo>\n{body}\n</documento_externo>"


def estimate_tokens(text: str) -> int:
    return len(text) // 4 + 1


async def _call_mock(
    model: str, kind: str, system: str, user: str, material: list[Any], step: Step
) -> RawAnswer:
    if model == mock_models.DOWN:
        raise ProviderError("simulado: el modelo no responde")
    payload = await mock_models.spoil(model, step.mock(kind, material), user)
    return RawAnswer(
        payload,
        "mock",
        model or mock_models.PERFECT,
        estimate_tokens(system + user),
        estimate_tokens(json.dumps(payload)),
        0,
    )


async def _call_anthropic(
    model: str, kind: str, system: str, user: str, material: list[Any], step: Step
) -> RawAnswer:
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
                    "effort": EFFORT,
                    "format": {"type": "json_schema", "schema": step.schema},
                },
            )
        except anthropic.AnthropicError as e:
            raise ProviderError(f"anthropic: {type(e).__name__}") from e
    if r.stop_reason != "end_turn":
        raise ProviderError(f"anthropic: respuesta no utilizable ({r.stop_reason})")
    text = "".join(b.text for b in r.content if b.type == "text")
    return RawAnswer(
        _parse(text, step.schema), "anthropic", r.model, r.usage.input_tokens, r.usage.output_tokens, 0
    )


async def _call_openai(
    model: str, kind: str, system: str, user: str, material: list[Any], step: Step
) -> RawAnswer:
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
                    "json_schema": {"name": "extraction", "strict": True, "schema": step.schema},
                },
            )
        except openai.OpenAIError as e:
            raise ProviderError(f"openai: {type(e).__name__}") from e
    choice = r.choices[0]
    if choice.finish_reason != "stop" or not choice.message.content:
        raise ProviderError(f"openai: respuesta no utilizable ({choice.finish_reason})")
    usage = r.usage
    return RawAnswer(
        _parse(choice.message.content, step.schema),
        "openai",
        r.model,
        usage.prompt_tokens if usage else 0,
        usage.completion_tokens if usage else 0,
        0,
    )


def is_cloud(model: str) -> bool:
    """Ollama también sirve modelos de su nube, y con ellos el texto saldría de la máquina."""
    return re.search(r"[:-]cloud$", model.strip().lower()) is not None


async def _call_ollama(
    model: str, kind: str, system: str, user: str, material: list[Any], step: Step
) -> RawAnswer:
    if is_cloud(model):
        raise ProviderError("ollama: solo se admiten modelos locales")
    output = OUTPUT_LIMIT.get()
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "format": step.schema,
        "stream": False,
        "think": False,
        # Con el contexto por defecto, un documento largo se recortaría sin avisar.
        "options": {
            "temperature": 0,
            "num_predict": output,
            "num_ctx": 2 * estimate_tokens(system + user) + output,
        },
    }
    try:
        async with httpx.AsyncClient(base_url=config.OLLAMA_URL, timeout=OLLAMA_TIMEOUT) as c:
            r = await c.post("/api/chat", json=body)
        r.raise_for_status()
        answer = r.json()
        text, reason = answer["message"]["content"], answer.get("done_reason")
    except httpx.HTTPStatusError as e:
        missing = e.response.status_code == 404
        detail = f"no tiene el modelo {model}" if missing else f"error {e.response.status_code}"
        raise ProviderError(f"ollama: {detail}") from e
    except httpx.HTTPError as e:
        raise ProviderError(f"ollama: {type(e).__name__}") from e
    except (ValueError, KeyError, TypeError) as e:
        raise ProviderError("ollama: respuesta no utilizable") from e
    if reason != "stop" or not text:
        raise ProviderError(f"ollama: respuesta no utilizable ({reason})")
    tokens_in, tokens_out = answer.get("prompt_eval_count") or 0, answer.get("eval_count") or 0
    return RawAnswer(_parse(text, step.schema), "ollama", model, tokens_in, tokens_out, 0)


async def ollama_models() -> list[str] | None:
    """Los descargados en este Ollama. None si no responde."""
    if not config.OLLAMA_URL:
        return None
    try:
        async with httpx.AsyncClient(base_url=config.OLLAMA_URL, timeout=2) as c:
            r = await c.get("/api/tags")
        r.raise_for_status()
        return sorted(m["name"] for m in r.json()["models"] if not is_cloud(m["name"]))
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None


def _parse(text: str, schema: dict[str, Any]) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ProviderError("JSON no válido") from e
    kinds = {"string": str, "array": list, "number": (int, float), "integer": int}
    if not isinstance(data, dict) or not all(
        isinstance(data.get(name), kinds[schema["properties"][name]["type"]]) for name in schema["required"]
    ):
        raise ProviderError("La respuesta no cumple el esquema")
    return data


PROVIDERS: dict[str, Callable[..., Awaitable[RawAnswer]]] = {
    "mock": _call_mock,
    "anthropic": _call_anthropic,
    "openai": _call_openai,
    "ollama": _call_ollama,
}


def simulated(cfg: AgentConfig) -> bool:
    """Si contesta un modelo simulado. Un modelo local es de verdad aunque los demás sean simulados."""
    return config.MOCK_LLM and cfg.provider != "ollama"


def _available(provider: str, model: str) -> tuple[str, str] | None:
    """Quién contesta de verdad cuando el registro nombra ese modelo."""
    if provider == "ollama":
        return (provider, model) if config.OLLAMA_URL else None
    if config.MOCK_LLM:
        return "mock", model if provider == "mock" else mock_models.PERFECT
    keys = {"anthropic": config.ANTHROPIC_API_KEY, "openai": config.OPENAI_API_KEY}
    return (provider, model) if keys.get(provider) else None


def _chain(cfg: AgentConfig) -> list[tuple[str, str]]:
    """Proveedor principal y respaldo, según el registro y las claves disponibles."""
    options = [(cfg.provider, cfg.model)]
    if cfg.provider != "ollama":
        # Quien elige un modelo local no espera que, si falla, el texto salga a un proveedor.
        options.append((cfg.fallback_provider or "", cfg.fallback_model or ""))
    chain = list(dict.fromkeys(x for p, m in options if p and m and (x := _available(p, m))))
    if not chain:
        if cfg.provider == "ollama":
            raise ProviderError("Falta OLLAMA_URL, la dirección del Ollama con los modelos locales")
        raise ProviderError("MOCK_LLM=false, pero no hay ninguna API key configurada")
    return chain


# Documentos que traen datos de salud aunque el ramo aún no se sepa.
HEALTH = re.compile(
    r"(?i)antecedentes m[eé]dicos|cuestionario (?:m[eé]dico|de salud)|informe m[eé]dico|fumador"
)
LOCAL = {"mock", "ollama"}


def allowed_for(kind: str, text: str, chain: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Los datos de salud solo salen hacia un proveedor autorizado para ellos, tampoco como respaldo."""
    if kind != "LIFE" and not HEALTH.search(text):
        return chain
    allowed = [(p, m) for p, m in chain if p in LOCAL or p in config.HEALTH_PROVIDERS]
    if not allowed:
        raise ProviderError("Ningún proveedor disponible está autorizado para datos de salud")
    return allowed


async def ask_model(
    cfg: AgentConfig,
    step: Step,
    kind: str,
    prompt: tuple[str, str],
    material: list[Any],
    reserve: Callable[[int], Awaitable[None]] | None,
    trace: Tracer | None,
) -> RawAnswer:
    """Una respuesta utilizable, del proveedor principal o del de respaldo de esta versión."""
    system, user = prompt
    who = (cfg.agent_id, cfg.version, cfg.prompt_version)
    last: ProviderError | None = None
    for provider, model in allowed_for(kind, user, _chain(cfg)):
        if reserve:
            await reserve(estimate_tokens(system + user))
        params = {
            "schema": step.schema,
            "max_tokens": OUTPUT_LIMIT.get(),
            "effort": EFFORT,
            "code": CODE_VERSION,
        }
        started = time.monotonic()
        with tracer.start_as_current_span(step.span) as span:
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
                raw = await PROVIDERS[provider](model, kind, system, user, material, step)
            except ProviderError as e:
                last = e
                span.set_status(otel.StatusCode.ERROR, str(e))
                if trace:
                    elapsed = int((time.monotonic() - started) * 1000)
                    await trace(
                        Attempt(provider, model, system, user, None, str(e), 0, 0, elapsed, *who, params)
                    )
                continue
            span.set_attributes(
                {"gen_ai.usage.input_tokens": raw.tokens_in, "gen_ai.usage.output_tokens": raw.tokens_out}
            )
        raw.latency_ms = int((time.monotonic() - started) * 1000)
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
                    raw.latency_ms,
                    *who,
                    params,
                )
            )
        return raw
    raise last or ProviderError("Sin proveedor")


def passages(specs: Sequence[FieldSpec], proposed: list[Any], pages: list[str]) -> list[mock.Passage]:
    """Los fragmentos que de verdad están en su página. Uno inventado no llega al segundo paso."""
    names = {s.name for s in specs}
    out = []
    for f in proposed:
        if not isinstance(f, dict) or f.get("name") not in names:
            continue
        page, quote = f.get("page"), str(f.get("quote") or "")
        if isinstance(page, int) and 1 <= page <= len(pages) and contains_quote(pages[page - 1], quote):
            out.append(mock.Passage(f["name"], page, quote))
    return list(dict.fromkeys(out))


async def extract(
    cfg: AgentConfig,
    kind: str,
    pages: list[str],
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: Tracer | None = None,
    specs: Sequence[FieldSpec] | None = None,
) -> tuple[Extraction, int]:
    """Devuelve la extracción verificada y la latencia en ms. `specs`: los campos de la Compañía.

    `reserve` recibe la estimación de tokens antes de cada llamada y puede vetarla.
    """
    own, specs = specs is not None, specs_of(kind) if specs is None else specs
    redactor = Redactor()
    safe = redactor.redact_pages(pages)
    answers: list[tuple[AgentConfig, RawAnswer]] = []

    async def ask(who: AgentConfig, step: Step, prompt: tuple[str, str], material: list[Any]) -> RawAnswer:
        if own:
            step = replace(step, mock=partial(step.mock, specs=specs))
        raw = await ask_model(who, step, kind, prompt, material, reserve, trace)
        answers.append((who, raw))
        return raw

    located: list[str] = []
    if cfg.ingestion:
        raw = await ask(cfg.ingestion, INGEST, build_prompt(cfg.ingestion, kind, safe, specs), safe)
        found = passages(specs, raw.payload["fields"], safe)
        located = list(dict.fromkeys(p.name for p in found))
        proposed: dict[str, Any] = {"fields": [], "summary": "La Ingesta no ha encontrado ningún dato."}
        if found:
            proposed = (await ask(cfg, INTERPRET, interpretation_prompt(cfg, specs, found), found)).payload
    else:
        proposed = (await ask(cfg, READ, build_prompt(cfg, kind, safe, specs), safe)).payload

    last = answers[-1][1]
    result = Extraction(
        fields=traces.explain_gaps(kind, verify(specs, proposed["fields"], pages, redactor), pages, specs),
        summary=redactor.restore(str(proposed.get("summary", ""))),
        injection_flags=injection_flags(pages),
        redacted=redactor.counts,
        provider=last.provider,
        model=last.model,
        prompt_version=cfg.prompt_version,
        tokens_in=sum(a.tokens_in for _, a in answers),
        tokens_out=sum(a.tokens_out for _, a in answers),
        steps=[
            StepUse(
                agent_id=who.agent_id,
                version=who.version,
                provider=a.provider,
                model=a.model,
                prompt_version=who.prompt_version,
            )
            for who, a in answers
        ],
        located=located,
    )
    return result, sum(a.latency_ms for _, a in answers)


FIGURE = re.compile(r"[A-Z]?\d[\d.,/-]*[A-Z]?")
# «Si» sin tilde solo es una respuesta si no sigue nada: «Si fuma, indique cuánto» es una condición.
YES = re.compile(r"\b(?:sí|yes|true)\b|\bsi(?=\s*(?:[.,;)\n]|$))", re.IGNORECASE)
NO = re.compile(r"\b(?:no|not|nunca|jamás|false)\b", re.IGNORECASE)
NOT_AN_ANSWER = re.compile(
    r"\bno\s+(?:(?:lo\s+)?(?:sé|sabe)|consta|contest\w+|respond\w+|aplica|procede|(?:se\s+)?(?:indica|informa|especifica"
    r"|facilita)\w*|disponible)\b",
    re.IGNORECASE,
)


def _answer_in(phrase: str) -> bool | None:
    """Lo que contesta una frase a una pregunta de sí o no. None si no lo dice, o si dice las dos cosas."""
    phrase = unicodedata.normalize("NFC", phrase)
    yes, no = YES.search(phrase), NO.search(phrase)
    return None if NOT_AN_ANSWER.search(phrase) or bool(yes) == bool(no) else bool(yes)


def _answers(value: bool, quote: str, page: str) -> bool:
    """La cita dice de qué habla, y su frase entera contesta lo mismo que el modelo."""
    if not re.search(r"\w", NO.sub("", YES.sub("", unicodedata.normalize("NFC", quote)))):
        return False
    return all(_answer_in(phrase) is value for phrase in whole_phrases(page, quote))


def _supported(value: Any, quote: str, kind: str, page: str) -> bool:
    """El valor tiene que leerse en la propia cita, no solo en la misma página."""
    if kind == "text":
        # Sin esto, un modelo podía citar el renglón de los antecedentes y responder «Ninguno».
        return contains_quote(quote, str(value))
    if kind == "bool":
        return _answers(value, quote, page)
    if kind not in ("money", "int", "number", "date", "nif"):
        return True
    return any(normalize(t.rstrip(".,/-"), kind) == value for t in FIGURE.findall(quote))


def verify(
    specs: Sequence[FieldSpec], proposed: list[dict[str, Any]], pages: list[str], redactor: Redactor
) -> dict[str, Evidence]:
    by_name = {f.get("name"): f for f in proposed if isinstance(f, dict)}
    out: dict[str, Evidence] = {}
    for spec in specs:
        f = by_name.get(spec.name) or {}
        raw = redactor.restore(str(f.get("value") or ""))
        if is_blank(raw):
            out[spec.name] = Evidence(note="No aparece en el documento", gap=Gap.ABSENT)
            continue
        quote = redactor.restore(str(f.get("quote") or ""))
        page = f.get("page")
        cited = isinstance(page, int) and 1 <= page <= len(pages) and contains_quote(pages[page - 1], quote)
        value = read_value(spec, raw)
        if not cited:
            note = "La cita no aparece en la página indicada"
        elif value is None:
            note = f"Lo escrito no se entiende como {expected(spec)}"
        elif not _supported(value, quote, spec.type, pages[page - 1]):
            note = (
                "La cita no apoya esa respuesta" if spec.type == "bool" else "La cita no contiene ese valor"
            )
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


def from_structured(kind: str, data: dict[str, Any], specs: Sequence[FieldSpec] | None = None) -> Extraction:
    """API propietaria: sin IA. Los tipos se validan con el mismo contrato."""
    fields = {}
    for spec in specs_of(kind) if specs is None else specs:
        v = data.get(spec.name)
        if v is None:
            fields[spec.name] = Evidence(note="No informado", gap=Gap.ABSENT)
            continue
        value = v if not isinstance(v, str) else read_value(spec, v)
        ok = value is not None
        fields[spec.name] = Evidence(value=value, confidence=1.0 if ok else 0.0, verified=ok)
    return Extraction(fields=fields, summary="Entrada estructurada: sin IA", provider="none")


async def repeat(recorded: dict[str, Any]) -> RawAnswer:
    """Vuelve a enviar, tal cual, una llamada guardada al mismo proveedor y modelo."""
    provider, params = recorded["provider"], recorded["params"]
    if provider == "mock":
        raise ProviderError("El lector simulado no se repite: ya responde siempre igual")
    # La autorización para datos de salud se comprueba con la lista de hoy, no con la de entonces.
    allowed_for("", recorded["user"], [(provider, recorded["model"])])
    OUTPUT_LIMIT.set(params["max_tokens"])
    step = Step(params["schema"], mock.extract)
    return await PROVIDERS[provider](recorded["model"], "", recorded["system"], recorded["user"], [], step)
