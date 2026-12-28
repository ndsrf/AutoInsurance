"""Compara un borrador de producto con el activo sobre los casos del Golden Dataset de su ramo."""

import json
from collections.abc import Sequence
from typing import Any

from ..contracts import AgentConfig, Extraction, ProductConfig, ProductTerms, Route
from ..evals.runner import DATASET, MIN_ROUTE_ACCURACY, pages_of
from ..llm.client import extract
from ..rules import underwriting as rules
from . import evaluation


def _assess(
    case: dict[str, Any], ex: Extraction, terms: ProductTerms, t: dict[str, float]
) -> tuple[str, float]:
    kind = case["kind"]
    risk = rules.risk_values(ex)
    if kind == "LIFE":
        enrichment = {
            "actuarial": evaluation.mortality(int(risk.get("edad") or 0), bool(risk.get("fumador")))
        }
    elif "enrichment" in case:
        enrichment = case["enrichment"]
    else:
        address = str(risk.get("direccion") or "")
        enrichment = {
            "geo": evaluation.geo(address),
            "building": evaluation.building(address),
            "losses": evaluation.losses(str(risk.get("nif") or "")),
        }
    rating = rules.rate(kind, risk, enrichment, terms)
    return str(rules.decide(kind, ex, enrichment, rating, t).route), rating.premium


async def compare(
    active: ProductConfig, draft: ProductTerms, agent: AgentConfig, saved: Sequence[dict[str, Any]] = ()
) -> dict[str, Any]:
    """Decide con los umbrales y el prompt activos del agente: solo cambia el producto."""
    cases = []
    source = [c for c in json.loads(DATASET.read_text(encoding="utf-8")) if c["kind"] == active.lob]
    for case in [*source, *saved]:
        ex, _ = await extract(agent, active.lob, pages_of(case))
        if rules.missing_facts(active.lob, rules.risk_values(ex)):
            continue  # sin todos los datos no hay prima que comparar
        before, premium_before = _assess(case, ex, active.terms, agent.thresholds)
        after, premium_after = _assess(case, ex, draft, agent.thresholds)
        expected = case["expected"]["route"]
        cases.append(
            {
                "id": case["id"],
                "title": case["title"],
                "expected": expected,
                "before": before,
                "after": after,
                "ok": after == expected,
                "premium_before": premium_before,
                "premium_after": premium_after,
            }
        )
    accuracy = sum(c["ok"] for c in cases) / len(cases)
    # Igual que en los agentes: los casos guardados no diluyen un fallo de los del código.
    ids = {c["id"] for c in source}
    own = [c["ok"] for c in cases if c["id"] in ids]
    alone = sum(own) / len(own)
    unsafe = [
        c["id"] for c in cases if c["after"] == Route.AUTO_APPROVE and c["expected"] != Route.AUTO_APPROVE
    ]
    return {
        "compared_with": active.version,
        "saved": [c["id"] for c in saved],
        "route_accuracy": round(accuracy, 4),
        "unsafe_approvals": unsafe,
        "passed": min(accuracy, alone) >= MIN_ROUTE_ACCURACY and not unsafe,
        "cases": cases,
    }


def promotion_blocker(status: str, report: dict[str, Any] | None, active: str) -> str | None:
    """Por qué una versión no se puede promocionar. None si se puede."""
    if status != "draft":
        return f"La versión está en estado {status}"
    if not report or not report["passed"]:
        return "Bloqueado: la versión no ha superado el Golden Dataset"
    if report["compared_with"] != active:
        return f"Se evaluó contra {report['compared_with']} y la activa es {active}: evalúala de nuevo"
    return None
