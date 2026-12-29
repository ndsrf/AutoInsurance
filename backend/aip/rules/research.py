"""Qué puede consultar la Investigación y qué se concluye de lo que encuentra (ADR 011).

El modelo elige Consultas; aquí se decide si se admiten y si bastan para clasificar la actividad.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from ..contracts import AgentConfig, Extraction, LookupChoice, LookupStep, ProductTerms, Research, ResearchEnd
from ..lookups import LOOKUPS
from .underwriting import activity_rate, excluded_activity, missing_facts, risk_values, sure

COMPANY, ACTIVITIES, CNAE, INSPECTION = (
    "evaluation.company",
    "evaluation.activities",
    "evaluation.cnae",
    "evaluation.inspection",
)
ENDS = {
    ResearchEnd.MAX_LOOKUPS: "se agotó el máximo de Consultas",
    ResearchEnd.MAX_TOKENS: "se agotó su presupuesto de tokens",
    ResearchEnd.MAX_TIME: "se agotó su tiempo",
    ResearchEnd.PAUSED: "Kill Switch activado",
    ResearchEnd.FAILED: "el agente o una Consulta no responden",
}


def needed(ex: Extraction, enrichment: dict[str, Any], terms: ProductTerms, minimum: float) -> bool:
    """Solo si la actividad se ha leído bien, la tarifa no la reconoce y el Expediente no se va a rechazar."""
    risk = risk_values(ex)
    if missing_facts("PROPERTY", risk) or ex.injection_flags or not sure(ex, "actividad", minimum):
        return False
    geo = enrichment.get("geo") or {}
    if excluded_activity(risk["actividad"]) or (geo.get("found") and not geo.get("covered")):
        return False
    return activity_rate(risk["actividad"], terms) is None


def _seen_codes(steps: list[LookupStep]) -> set[str]:
    return {c["code"] for s in steps if s.result for c in s.result.get("codes", [])}


def refusal(choice: LookupChoice, allowed: list[str], steps: list[LookupStep]) -> str | None:
    """Por qué no se hace la Consulta. None si se puede hacer."""
    if choice.tool not in allowed or choice.tool not in LOOKUPS:
        return "No está en la lista de Consultas permitidas"
    if choice.argument and choice.tool in (COMPANY, INSPECTION):
        return "Esta Consulta no admite argumento: el dato lo pone el Expediente"
    if choice.tool == CNAE and choice.argument not in _seen_codes(steps):
        return "El código no ha salido en ninguna Consulta anterior"
    if any((s.tool, s.argument) == (choice.tool, choice.argument) and not s.refused for s in steps):
        return "Ya está hecha"
    return None


def value_for(choice: LookupChoice, risk: dict[str, Any]) -> str:
    """Lo que se envía a la fuente."""
    fact = LOOKUPS[choice.tool].fact
    return choice.argument or str(risk[fact] if fact else "")


async def explore(
    out: Research,
    cfg: AgentConfig,
    about: dict[str, Any],
    choose: Callable[[list[LookupStep]], Awaitable[LookupChoice]],
    look_up: Callable[[str, str], Awaitable[dict[str, Any]]],
) -> None:
    """El bucle, sin E/S propia: lo usan el workflow y la evaluación, así que se examina lo mismo que se ejecuta."""
    while len(out.steps) < cfg.thresholds["max_lookups"]:
        choice = await choose(out.steps)
        if choice.action == "FINISH":
            out.end = ResearchEnd.DONE
            return
        taken = LookupStep(tool=choice.tool, argument=choice.argument, why=choice.why)
        taken.refused = refusal(choice, cfg.tool_allowlist, out.steps)
        out.steps.append(taken)  # antes de consultar: si falla, consta que se pidió
        if not taken.refused:
            taken.result = await look_up(choice.tool, value_for(choice, about))
    out.end = ResearchEnd.MAX_LOOKUPS


def conclude(research: Research, terms: ProductTerms) -> tuple[dict[str, Any] | None, list[str]]:
    """Actividad clasificada, si dos fuentes coinciden, y motivos para que decida una persona.

    Solo cuentan las Consultas cuyo dato puso el Expediente. Si el modelo deja de mirar algo, falta un
    requisito y el Expediente va a una persona: nunca sale más barato ni más rápido.
    """
    if research.end != ResearchEnd.DONE:
        return None, [f"Actividad sin clasificar: la Investigación no terminó, {ENDS[research.end]}"]
    found = {(s.tool, s.argument): s.result for s in research.steps if s.result is not None}
    company, declared = found.get((COMPANY, "")), found.get((ACTIVITIES, ""))
    if company is None or declared is None:
        missing = [LOOKUPS[t].label for t, r in ((COMPANY, company), (ACTIVITIES, declared)) if r is None]
        return None, [f"Actividad sin clasificar: no se ha consultado {' ni '.join(missing)}"]
    codes = {c["code"]: c["label"] for c in declared["codes"]}
    if not codes:
        return None, ["Actividad sin clasificar: el catálogo de actividades no la reconoce"]
    if len(codes) > 1:
        return None, [
            f"Actividad sin clasificar: encaja con varios códigos CNAE ({', '.join(sorted(codes))})"
        ]
    [(code, label)] = codes.items()
    if code not in {c["code"] for c in company["codes"]}:
        return None, [f"Actividad sin clasificar: la empresa no tiene registrado el CNAE {code} ({label})"]
    sheet = found.get((CNAE, code))
    if not sheet or not sheet["found"]:
        return None, [f"Actividad sin clasificar: falta la ficha del CNAE {code} ({label})"]

    reasons = [f"Peligro de la actividad: {h}" for h in sheet["hazards"]]
    inspection = found.get((INSPECTION, ""))
    if inspection and inspection["found"]:
        if not inspection["favourable"]:
            reasons.append(f"Inspección desfavorable ({inspection['date']}): {inspection['notes']}")
    elif sheet["inspection_required"]:
        reasons.append("La actividad exige una inspección y no consta ninguna")
    if activity_rate(sheet["tariff_class"], terms) is None:
        return None, [
            f"Actividad sin clasificar: la tarifa no tiene tasa para el CNAE {code} ({label})",
            *reasons,
        ]
    return {"code": code, "label": label, "tariff_class": sheet["tariff_class"]}, reasons
