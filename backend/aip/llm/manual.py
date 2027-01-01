"""La Redacción de reglas: el modelo propone y este módulo comprueba cada propuesta (ADR 014).

Una propuesta sin cita literal se descarta. Una que no encaja en el paquete se enseña con el motivo, y una cifra
que no está en la cita se avisa. Nada de lo que sale de aquí decide: acaba en un borrador.
"""

import re
from collections.abc import Awaitable, Callable
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from .. import rulebook
from ..contracts import AgentConfig
from ..documents.reader import contains_quote
from ..rulebook import OPERATORS_FOR, OwnField, Package, Rule, actions_of, is_claims, is_cover, line_of
from ..rulebook import Step as PriceStep
from ..rulebook_files import InvalidPackage, check, dump, load
from . import mock_manual, privacy
from .client import FIGURE, Step, Tracer, ask_model
from .redaction import Redactor, injection_flags
from .schemas import RULES_SCHEMA, normalize

WRITE = Step(RULES_SCHEMA, mock_manual.propose, span="llm.write_rules")
MAX_PROPOSALS = 80
Part = Literal["criterio", "condicion", "prima", "paso", "valor", "campo"]
PRICE_TERMS = ("prima_minima", "recargo_por_cobertura")


class Proposal(BaseModel):
    section: str
    part: Part
    content: dict[str, Any]
    page: int
    quote: str
    doubts: list[str] = []
    invalid: str | None = None  # por qué no se puede usar


class Reading(BaseModel):
    proposals: list[Proposal]
    discarded: int  # sin cita en el manual
    warnings: list[str] = []


# Dicen a qué servidores se llama.
CONNECTED = ("herramientas", "integraciones")


def _writable(package: Package) -> list[str]:
    """La IA no propone a qué servidores se llama."""
    return [name for name in package.sections() if name not in CONNECTED]


def _catalogue(package: Package) -> str:
    out = []
    for name in _writable(package):
        facts = "\n".join(
            f"- {f.name}: {f.label} ({' '.join(OPERATORS_FOR[f.type])}"
            f"{'; ' + ', '.join(f.options) if f.options else ''})"
            for f in package.facts(name).values()
        )
        out.append(f"## {name}\nResultados: {', '.join(actions_of(name))}\nDatos:\n{facts}")
    return "\n\n".join(out)


def build_prompt(cfg: AgentConfig, pages: list[str], package: Package) -> tuple[str, str]:
    now = "\n".join(
        f"# {name}\n{text}"
        for name, text in dump(package).items()
        if not name.endswith("casos.yaml") and not name.startswith(CONNECTED)
    )
    system = f"{cfg.prompt_template}\n\nDatos por sección:\n{_catalogue(package)}\n\nReglas actuales:\n{now}"
    safe = [p.replace("<", "‹").replace(">", "›") for p in pages]
    body = "\n\n".join(f'<pagina numero="{i}">\n{p}\n</pagina>' for i, p in enumerate(safe, 1))
    return system, f"<manual>\n{body}\n</manual>"


async def propose(
    cfg: AgentConfig,
    pages: list[str],
    package: Package,
    reserve: Callable[[int], Awaitable[None]] | None = None,
    trace: Tracer | None = None,
) -> Reading:
    redactor = Redactor()
    safe, _ = await privacy.hide(cfg.privacy, redactor, redactor.redact_pages(pages), reserve, trace)
    # Habla de enfermedades, pero no de las de nadie.
    prompt = build_prompt(cfg, safe, package)
    raw = await ask_model(cfg, WRITE, "RULES", prompt, safe, reserve, trace, health=False)
    found, discarded = [], 0
    for item in raw.payload["proposals"][:MAX_PROPOSALS]:
        if p := _verified(item, pages, package, redactor):
            found.append(p)
        else:
            discarded += 1
    flags = injection_flags(pages)
    return Reading(
        proposals=found,
        discarded=discarded,
        warnings=[f"El manual contiene texto que parece una instrucción: {', '.join(flags)}"]
        if flags
        else [],
    )


def _verified(item: Any, pages: list[str], package: Package, redactor: Redactor) -> Proposal | None:
    if not isinstance(item, dict) or item.get("section") not in _writable(package):
        return None
    quote, page = redactor.restore(str(item.get("quote") or "")), item.get("page")
    if not isinstance(page, int) or not 1 <= page <= len(pages) or not contains_quote(pages[page - 1], quote):
        return None
    try:
        content = load("propuesta", redactor.restore(str(item.get("content") or "")))
        out = Proposal(section=item["section"], part=item["part"], content=content, page=page, quote=quote)
    except (InvalidPackage, ValidationError):
        return None
    out.doubts = [f"{n:g} no aparece en la cita" for n in _numbers(out.content) if not _supported(n, quote)]
    try:
        apply(package, [out])
    except InvalidPackage as e:
        out.invalid = ". ".join(e.problems)
    return out


def _numbers(content: Any) -> list[float]:
    if isinstance(content, bool):
        return []
    if isinstance(content, int | float):
        return [float(content)]
    if isinstance(content, dict):
        return [n for k, v in content.items() if k not in ("id", "decimales") for n in _numbers(v)]
    if isinstance(content, list):
        return [n for v in content for n in _numbers(v)]
    # Las condiciones son frases: `suma_asegurada > 2000000`.
    m = re.search(r"[<>=]\s*(-?\d+(?:\.\d+)?)\s*$", str(content))
    return [float(m[1])] if m else []


def _supported(value: float, quote: str) -> bool:
    """La cifra, o el factor que sale de su porcentaje."""
    seen = {
        n
        for t in FIGURE.findall(quote)
        for kind in ("money", "number")
        if isinstance(n := normalize(t.rstrip(".,/-"), kind), int | float)
    }
    return any(abs(value - x) < 1e-6 for n in seen for x in (n, n / 100, 1 + n / 100, 1 - n / 100))


# --- Del manual al borrador -------------------------------------------------------------------------------
def _put(items: list[dict[str, Any]], key: str, new: dict[str, Any]) -> None:
    """Sustituye al que se llama igual o se añade al final."""
    at = next((i for i, x in enumerate(items) if x[key] == new[key]), len(items))
    items[at : at + 1] = [new]


def apply(package: Package, chosen: list[Proposal]) -> Package:
    """El paquete con las propuestas elegidas. Pasa las mismas comprobaciones que si lo escribiera una persona."""
    content = package.model_dump(mode="json")
    for p in chosen:
        where = package.sections()[p.section]
        try:
            _apply(_section(content, p.section), p, where)
        except ValidationError as e:
            raise InvalidPackage([f"{where}: {x['msg']}" for x in e.errors()]) from e
        except KeyError as e:
            raise InvalidPackage([f"{where}: falta {e} en la propuesta"]) from e
    return check(content)


def _section(content: dict[str, Any], name: str) -> dict[str, Any]:
    if (line := line_of(name)) is None:
        return content[name]
    found = next(x for x in content["ramos"] if x["id"] == line)
    return found["siniestros"] if is_claims(name) else found


def _apply(section: dict[str, Any], p: Proposal, where: str) -> None:
    if p.part in ("prima", "paso", "valor", "campo") and not is_cover(p.section):
        raise InvalidPackage([f"{where}: esta sección no lleva prima ni campos propios"])
    if p.part == "criterio":
        _put(section["criterios"], "id", Rule.model_validate(p.content).model_dump(mode="json"))
    elif p.part == "campo":
        _put(section["campos"], "id", OwnField.model_validate(p.content).model_dump(mode="json"))
    elif p.part == "paso":
        _put(section["prima"]["pasos"], "nombre", PriceStep.model_validate(p.content).model_dump(mode="json"))
    elif p.part == "valor":
        _value(section["prima"]["pasos"], p.content, where)
    else:
        target = section["condiciones"] if p.part == "condicion" else section["prima"]
        allowed = set(target) if p.part == "condicion" else set(PRICE_TERMS)
        if unknown := set(p.content) - allowed or not p.content:
            raise InvalidPackage([f"{where}: no se reconoce {unknown}"])
        target |= p.content


def _value(steps: list[dict[str, Any]], content: dict[str, Any], where: str) -> None:
    step = next((s for s in steps if s["nombre"].lower() == str(content["paso"]).lower()), None)
    if step is None or step["valores"] is None:
        raise InvalidPackage([f"{where}: no hay ningún paso «{content['paso']}» con valores"])
    named = rulebook.Named(es=content["es"], vale=content["vale"])
    _put(step["valores"], "es", named.model_dump(mode="json"))
