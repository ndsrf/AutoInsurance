"""Compara un borrador de producto con el activo sobre los casos del Golden Dataset de su ramo."""

import json
import random
from typing import Any

from ..contracts import AgentConfig, Extraction, ProductConfig, ProductTerms, Route
from ..documents.generator import GENERATORS
from ..documents.reader import pages_text
from ..evals.runner import DATASET, MIN_ROUTE_ACCURACY
from ..llm.client import extract
from ..rules import underwriting as rules
from ..samples import SCENARIOS
from . import evaluation


def _assess(kind: str, ex: Extraction, terms: ProductTerms, t: dict[str, float]) -> tuple[str, float]:
    risk = rules.risk_values(ex)
    if kind == "LIFE":
        enrichment = {
            "actuarial": evaluation.mortality(int(risk.get("edad") or 0), bool(risk.get("fumador")))
        }
    else:
        address = str(risk.get("direccion") or "")
        enrichment = {
            "geo": evaluation.geo(address),
            "building": evaluation.building(address),
            "losses": evaluation.losses(str(risk.get("nif") or "")),
        }
    rating = rules.rate(kind, risk, enrichment, terms)
    return str(rules.decide(kind, ex, enrichment, rating, t).route), rating.premium


async def compare(active: ProductConfig, draft: ProductTerms, agent: AgentConfig) -> dict[str, Any]:
    """Decide con los umbrales y el prompt activos del agente: solo cambia el producto."""
    cases = []
    for case in json.loads(DATASET.read_text(encoding="utf-8")):
        if case["kind"] != active.lob:
            continue
        data = SCENARIOS[case["scenario"]].build(random.Random(case["id"])) | case["data"]
        ex, _ = await extract(agent, active.lob, pages_text(GENERATORS[active.lob](data)))
        if rules.missing_facts(active.lob, rules.risk_values(ex)):
            continue  # sin todos los datos no hay prima que comparar
        before, premium_before = _assess(active.lob, ex, active.terms, agent.thresholds)
        after, premium_after = _assess(active.lob, ex, draft, agent.thresholds)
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
    unsafe = [
        c["id"] for c in cases if c["after"] == Route.AUTO_APPROVE and c["expected"] != Route.AUTO_APPROVE
    ]
    return {
        "compared_with": active.version,
        "route_accuracy": round(accuracy, 4),
        "unsafe_approvals": unsafe,
        "passed": accuracy >= MIN_ROUTE_ACCURACY and not unsafe,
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
