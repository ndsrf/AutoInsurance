"""Cliente del agente de extracción.

Son cuatro pasos, cada uno con su versión, su prompt y su modelo: Privacidad encuentra los datos personales que hay
que ocultar, la Ingesta localiza los fragmentos que hablan de cada dato, la Interpretación dice qué valor tienen y la
Comprobación mira si la cita lo dice de verdad y si se ha quedado algo sin leer.

El modelo propone valores con cita. Este módulo (código determinista) comprueba que cada cita existe en la página
indicada, que lo que se puede leer tal cual está escrito y convierte los tipos; lo que no se verifica queda con
confianza 0.
"""

import json
import re
import time
from collections.abc import Awaitable, Callable, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any

import httpx
from opentelemetry import trace as otel

from .. import config
from ..contracts import AgentConfig, Evidence, Extraction, Gap, StepUse
from ..documents.reader import contains_quote
from ..version import CODE_VERSION
from . import check, mock, mock_language, mock_models, privacy
from .redaction import Redactor, injection_flags
from .schemas import (
    CHECK_SCHEMA,
    LOCATE_SCHEMA,
    OUTPUT_SCHEMA,
    PII_SCHEMA,
    FieldSpec,
    expected,
    normalize,
    read_value,
    specs_of,
)

MAX_OUTPUT_TOKENS = 8000
EFFORT = "medium"
# Las cuatro llamadas de una lectura caben en su plazo, 400 segundos.
OLLAMA_TIMEOUT = 95
MAX_GAP_QUOTE = 160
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
CHECK = Step(CHECK_SCHEMA, mock_language.check, span="llm.check")
HIDE = Step(PII_SCHEMA, mock_language.hide, span="llm.hide")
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
    kinds = {"string": str, "array": list, "number": (int, float), "integer": int, "boolean": bool}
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


LOCAL = {"mock", "ollama"}


def allowed_for(health: bool, chain: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Los datos de salud solo salen hacia un proveedor autorizado para ellos, tampoco como respaldo."""
    if not health:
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
    *,
    health: bool = True,
    unhidden: bool = False,
) -> RawAnswer:
    """Una respuesta utilizable, del proveedor principal o del de respaldo de esta versión.

    `health`: el texto lleva datos de salud, o nadie ha dicho que no. `unhidden`: puede llevar datos personales sin
    ocultar, así que no se guarda en la traza.
    """
    system, user = prompt
    kept = "" if unhidden else user
    who = (cfg.agent_id, cfg.version, cfg.prompt_version)
    last: ProviderError | None = None
    for provider, model in allowed_for(health, _chain(cfg)):
        if reserve:
            await reserve(estimate_tokens(system + user))
        params = {
            "schema": step.schema,
            "max_tokens": OUTPUT_LIMIT.get(),
            "effort": EFFORT,
            "code": CODE_VERSION,
            "health": health,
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
                        Attempt(provider, model, system, kept, None, str(e), 0, 0, elapsed, *who, params)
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
                    kept,
                    None if unhidden else raw.payload,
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
    safe, health = await privacy.hide(cfg.privacy, redactor, redactor.redact_pages(pages), reserve, trace)
    health = health is not False or kind == "LIFE"
    answers: list[tuple[AgentConfig, RawAnswer]] = []

    async def ask(who: AgentConfig, step: Step, prompt: tuple[str, str], material: list[Any]) -> RawAnswer:
        if own:
            step = replace(step, mock=partial(step.mock, specs=specs))
        raw = await ask_model(who, step, kind, prompt, material, reserve, trace, health=health)
        answers.append((who, raw))
        return raw

    found: list[mock.Passage] = []
    if cfg.ingestion:
        raw = await ask(cfg.ingestion, INGEST, build_prompt(cfg.ingestion, kind, safe, specs), safe)
        found = passages(specs, raw.payload["fields"], safe)
        proposed: dict[str, Any] = {"fields": [], "summary": "La Ingesta no ha encontrado ningún dato."}
        if found:
            proposed = (await ask(cfg, INTERPRET, interpretation_prompt(cfg, specs, found), found)).payload
    else:
        proposed = (await ask(cfg, READ, build_prompt(cfg, kind, safe, specs), safe)).payload

    last = answers[-1][1]
    checked = None
    if cfg.verification:
        claims, missing = check.to_check(specs, proposed["fields"], safe)
        prompt = check.build_prompt(cfg.verification, claims, missing, safe)
        raw = await ask(cfg.verification, CHECK, prompt, [kind, claims, missing, safe])
        checked = check.read(raw.payload, safe)
    result = Extraction(
        fields=verify(specs, proposed["fields"], pages, redactor, checked, found),
        summary=redactor.restore(str(proposed.get("summary", ""))),
        injection_flags=merged_flags(pages, checked.orders if checked else []),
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
        located=list(dict.fromkeys(p.name for p in found)),
    )
    return result, sum(a.latency_ms for _, a in answers)


FIGURE = re.compile(r"[A-Z]?\d[\d.,/-]*[A-Z]?")
# Una cifra con sus miles separados dice cuánto es: nadie la puede leer de otra manera.
FULL_FIGURE = re.compile(r"(?<![\d.,])\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?(?![\d.,]?\d)")
LITERAL = ("text", "nif", "iban")
FIGURES = ("money", "int", "number", "date")


def _compact(text: str) -> str:
    return "".join(c for c in text if c.isalnum()).upper()


def _read_in(value: Any, quote: str, kind: str) -> bool:
    """Si el valor está escrito tal cual en la cita. Lo que solo se puede entender lo dice la Comprobación."""
    if kind == "text":
        # Sin esto, un modelo podía citar el renglón de los antecedentes y responder «Ninguno».
        return contains_quote(quote, str(value))
    if kind in ("nif", "iban"):
        return str(value) in _compact(quote)
    return kind in FIGURES and any(normalize(t.rstrip(".,/-"), kind) == value for t in FIGURE.findall(quote))


def _contradicted(value: Any, quote: str, kind: str) -> bool:
    """Si las cifras de la cita no pueden ser ese valor: ninguna segunda opinión lo arregla.

    Una cifra solo cambia con palabras por miles o por millones, como «900 mil» o «1,2 M€».
    """
    if kind == "date":
        numbers = {int(n) for n in re.findall(r"\d+", quote)}
        year, _, day = map(int, value.split("-"))
        return bool(numbers) and (day not in numbers or not numbers & {year, year % 100})
    if kind not in ("money", "int", "number"):
        return False
    if full := [normalize(t, kind) for t in FULL_FIGURE.findall(quote)]:
        return value not in full
    figures = [normalize(t.rstrip(".,/-"), "number") for t in FIGURE.findall(quote)]
    scaled = [round(f * by, 2) for f in figures if f is not None for by in (1, 1_000, 1_000_000)]
    return bool(scaled) and round(float(value), 2) not in scaled


def _objection(value: Any, quote: str, kind: str, verdict: str | None, checked: bool) -> str | None:
    """Por qué el valor no se puede dar por bueno. Hace falta que lo diga la cita y que nadie lo contradiga."""
    literal = _read_in(value, quote, kind)
    if (kind in LITERAL and not literal) or _contradicted(value, quote, kind):
        return "La cita no contiene ese valor"
    if verdict == check.SUPPORTS or (literal and not checked):
        return None
    if checked and verdict is None:
        return "La Comprobación no ha dicho si la cita apoya ese valor"
    return "La cita no apoya esa respuesta" if kind in ("bool", "option") else "La cita no apoya ese valor"


def merged_flags(pages: list[str], orders: Sequence[str]) -> list[str]:
    """Las frases conocidas avisan siempre, diga lo que diga la IA. Lo que ella encuentre se suma."""
    return list(dict.fromkeys([*injection_flags(pages), *orders]))


def _gap(
    spec: FieldSpec, checked: "check.Checked | None", found: Sequence[mock.Passage], redactor: Redactor
) -> Evidence:
    """Por qué falta un dato. Al bróker solo se le pide lo que nadie ha visto en el documento."""
    seen = checked.gaps.get(spec.name) if checked else None
    if seen and seen.blank:
        return Evidence(
            note="El documento lo deja sin contestar",
            gap=Gap.BLANK,
            page=seen.page,
            quote=redactor.restore(seen.quote),
        )
    where = seen or next((p for p in found if p.name == spec.name), None)
    if where:
        return Evidence(
            note="Puede estar en el documento, pero no se ha entendido",
            gap=Gap.UNCLEAR,
            page=where.page,
            quote=redactor.restore(where.quote)[:MAX_GAP_QUOTE],
        )
    if checked is None:
        return Evidence(note="No se ha encontrado, y nadie lo ha comprobado", gap=Gap.UNCLEAR)
    return Evidence(note="No aparece en el documento", gap=Gap.ABSENT)


def verify(
    specs: Sequence[FieldSpec],
    proposed: list[dict[str, Any]],
    pages: list[str],
    redactor: Redactor,
    checked: "check.Checked | None" = None,
    found: Sequence[mock.Passage] = (),
) -> dict[str, Evidence]:
    """`checked`: lo que dice la Comprobación. `found`: lo que localizó la Ingesta."""
    by_name = {f.get("name"): f for f in proposed if isinstance(f, dict)}
    out: dict[str, Evidence] = {}
    for spec in specs:
        f = by_name.get(spec.name) or {}
        raw = redactor.restore(str(f.get("value") or "")).strip()
        quote = redactor.restore(str(f.get("quote") or ""))
        page = f.get("page")
        cited = isinstance(page, int) and 1 <= page <= len(pages) and contains_quote(pages[page - 1], quote)
        verdict = checked.verdicts.get(spec.name) if checked else None
        if not raw:
            out[spec.name] = _gap(spec, checked, found, redactor)
            continue
        if cited and verdict == check.BLANK:
            out[spec.name] = Evidence(
                note="El documento lo deja sin contestar", gap=Gap.BLANK, page=page, quote=quote
            )
            continue
        value = read_value(spec, raw)
        if not cited:
            note = "La cita no aparece en la página indicada"
        elif value is None:
            note = f"Lo escrito no se entiende como {expected(spec)}"
        else:
            note = _objection(value, quote, spec.type, verdict, checked is not None)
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
    if not recorded["user"]:
        raise ProviderError("Esta llamada no se puede repetir: su texto no se guarda")
    allowed_for(params.get("health", True), [(provider, recorded["model"])])
    OUTPUT_LIMIT.set(params["max_tokens"])
    step = Step(params["schema"], mock.extract)
    return await PROVIDERS[provider](recorded["model"], "", recorded["system"], recorded["user"], [], step)
