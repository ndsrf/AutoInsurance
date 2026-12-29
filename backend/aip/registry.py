"""Valores iniciales del Agent & Policy Registry."""

from typing import Any

from . import prompts
from .lookups import LINE_LOOKUPS, LOOKUPS

# Modelo exacto, nunca un alias `latest`. Opus 5.5 admite Zero Data Retention,
# requisito de la sección 5.2 del documento de arquitectura.
MODEL = ("anthropic", "claude-opus-5-5")
FALLBACK = ("openai", "gpt-5-2025-08-07")
PRICES = {"claude-opus-5-5": (4.0, 20.0)}  # USD por millón de tokens (entrada, salida)


def _agent(agent_id: str, label: str, tools: list[str], thresholds: dict[str, float]) -> dict[str, Any]:
    prompt_version, prompt = prompts.load(agent_id)
    return {
        "agent_id": agent_id,
        "label": label,
        "prompt_version": prompt_version,
        "prompt_template": prompt,
        "tool_allowlist": tools,
        "thresholds": thresholds,
    }


# Primer paso de toda lectura con IA, común a todos los ramos. El segundo, la Interpretación, es del
# agente de cada ramo.
INGESTION = "ingestion-agent"
# Dice qué es cada documento al recibirlo, antes de que haya Expediente.
CLASSIFICATION = "classification-agent"
# Elige Consultas cuando la tarifa no reconoce una actividad. Es el único que elige: las listas de los
# demás describen lo que su workflow consulta siempre.
RESEARCH = "research-agent"
# Propone reglas a partir de un manual. Lo que escribe es un borrador que prueba y aprueba una persona.
RULES_WRITER = "rules-agent"

AGENTS = [
    # Los máximos son por documento.
    _agent(
        CLASSIFICATION,
        "Clasificación",
        [],
        {"min_confidence": 0.90, "max_seconds": 30, "token_budget": 20_000},
    ),
    # Sin umbrales: no decide. Sus llamadas cuentan en el presupuesto del agente del ramo.
    _agent(INGESTION, "Ingesta", [], {}),
    _agent(
        RESEARCH,
        "Investigación",
        list(LOOKUPS),
        {"max_lookups": 8, "max_seconds": 300, "token_budget": 20_000},
    ),
    _agent(RULES_WRITER, "Redacción de reglas", [], {"token_budget": 120_000}),
    _agent(
        "property-uw-agent",
        "Property",
        ["evaluation.geo", "evaluation.building", "evaluation.losses"],
        {
            "min_confidence": 0.90,
            "max_sum_auto": 3_000_000,
            "max_premium_auto": 12_000,
            "max_losses": 2,
            "four_eyes_sum": 10_000_000,
            "qa_sampling_rate": 0.10,
            "sla_seconds": 4 * 3600,
            "broker_wait_seconds": 5 * 86400,
            "token_budget": 60_000,
        },
    ),
    _agent(
        "life-uw-agent",
        "Life",
        ["evaluation.actuarial"],
        {
            "min_confidence": 0.92,
            "max_sum_auto": 300_000,
            "max_age": 70,
            "four_eyes_sum": 1_000_000,
            "qa_sampling_rate": 0.10,
            "sla_seconds": 8 * 3600,
            "broker_wait_seconds": 5 * 86400,
            "token_budget": 60_000,
        },
    ),
    # Uno para todos los Ramos que no tienen el suyo: qué campos busca se lo dice la definición de cada uno.
    _agent(
        "line-uw-agent",
        "Otros ramos",
        [x.name for x in LINE_LOOKUPS.values()],
        {
            "min_confidence": 0.90,
            "qa_sampling_rate": 0.10,
            "sla_seconds": 8 * 3600,
            "broker_wait_seconds": 5 * 86400,
            "token_budget": 60_000,
        },
    ),
    _agent(
        "endorsement-agent",
        "Suplementos",
        ["pas.read", "evaluation.geo"],
        {
            "min_confidence": 0.90,
            "max_sum_auto": 3_000_000,
            "max_increase": 0.25,
            "qa_sampling_rate": 0.10,
            "sla_seconds": 8 * 3600,
            "broker_wait_seconds": 5 * 86400,
            "token_budget": 40_000,
        },
    ),
    _agent(
        "claims-agent",
        "Siniestros",
        ["pas.read", "fraud.score"],
        {
            "min_confidence": 0.90,
            "max_auto_amount": 3_000,
            "sla_seconds": 6 * 3600,
            "broker_wait_seconds": 5 * 86400,
            "token_budget": 60_000,
        },
    ),
    _agent(
        "finance-payout-agent",
        "Pagos",
        ["bank.verify_account", "bank.sanctions"],
        {"max_auto_payout": 1_000, "daily_cap": 50_000, "sla_seconds": 24 * 3600, "token_budget": 0},
    ),
    _agent(
        "premium-recon-agent",
        "Primas",
        ["pas.read", "bank.incoming"],
        {
            "min_confidence": 0.90,
            "tolerance": 1.0,
            "poll_seconds": 20,
            "max_wait_seconds": 3 * 86400,
            "sla_seconds": 24 * 3600,
            "broker_wait_seconds": 5 * 86400,
            "token_budget": 20_000,
        },
    ),
]

# Umbrales que desde la versión 10 de los workflows fija el paquete de reglas de la Compañía (ADR 014). Siguen
# guardados porque los Expedientes anteriores todavía deciden con ellos.
GOVERNED_BY_RULES = {
    "property-uw-agent": {"max_sum_auto", "max_premium_auto", "max_losses", "four_eyes_sum"},
    "life-uw-agent": {"max_sum_auto", "max_age", "four_eyes_sum"},
    "endorsement-agent": {"max_sum_auto", "max_increase"},
    "claims-agent": {"max_auto_amount"},
    "finance-payout-agent": {"max_auto_payout", "daily_cap"},
    "premium-recon-agent": {"tolerance"},
}

# El que lee cada trámite. Un Ramo sin agente propio usa `LINE_AGENT`.
AGENT_BY_KIND = {
    "PROPERTY": "property-uw-agent",
    "LIFE": "life-uw-agent",
    "ENDORSEMENT": "endorsement-agent",
    "CLAIM": "claims-agent",
    "PAYOUT": "finance-payout-agent",
    "PREMIUM": "premium-recon-agent",
}
LINE_AGENT = "line-uw-agent"
# Los que interpretan documentos: todos menos el de pagos.
READERS = [*(agent for kind, agent in AGENT_BY_KIND.items() if kind != "PAYOUT"), LINE_AGENT]


def agent_for(kind: str) -> str:
    return AGENT_BY_KIND.get(kind, LINE_AGENT)
