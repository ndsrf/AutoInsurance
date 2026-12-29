"""Qué cambia un borrador de reglas: los casos de la Compañía, el Golden Dataset y sus Expedientes recientes."""

import json
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from ..contracts import AgentConfig, Extraction, Route
from ..db import Case, RuleVersion
from ..evals.runner import DATASET, MIN_ROUTE_ACCURACY, assess, expected_route, pages_of
from ..llm.client import extract
from ..registry import AGENT_BY_KIND
from ..rulebook import SECTION_OF, SECTIONS, Package
from ..rules import claims, company
from ..rules.engine import try_example
from ..rules.finance import RULES_ENGINE
from ..rules.form import fields
from ..rules.underwriting import risk_values

KINDS = ("PROPERTY", "LIFE", "CLAIM")
SHOWN = 100  # Expedientes que se listan uno a uno


def _money(rating: Any) -> float | None:
    return rating.premium if rating else None


async def _documents(
    active: Package, draft: Package, agents: dict[str, AgentConfig], saved: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    out = []
    source = json.loads(DATASET.read_text(encoding="utf-8"))
    for case in [*source, *saved]:
        cfg, kind = agents[AGENT_BY_KIND[case["kind"]]], case["kind"]
        pages, minimum = pages_of(case), cfg.thresholds["min_confidence"]
        # Se lee una vez por paquete: cada uno busca sus propios campos.
        before, after = [
            assess(case, (await extract(cfg, kind, pages, specs=fields(kind, p)))[0], minimum, p)
            for p in (active, draft)
        ]
        expected = expected_route(case, draft)
        out.append(
            {
                "id": case["id"],
                "title": case["title"],
                "kind": kind,
                "saved": case in saved,
                "expected": expected,
                "before": str(before[1].route),
                "after": str(after[1].route),
                "ok": after[1].route == expected,
                "premium_before": _money(before[0]),
                "premium_after": _money(after[0]),
            }
        )
    return out


# --- Expedientes que ya se han decidido ---------------------------------------------------------
def _application(case: Case, p: Package, minimum: float) -> tuple[str, float | None]:
    ex = Extraction(**case.data["extraction"])
    rating, decision = company.underwrite(case.kind, ex, case.data["enrichment"], p, minimum)
    return str(decision.route), _money(rating)


def _claim(case: Case, p: Package, minimum: float) -> tuple[str, float | None]:
    ex, policy = Extraction(**case.data["extraction"]), case.data["policy"]
    cover = claims.coverage(risk_values(ex), policy, company.coverage_types(p))
    return str(company.decide_claim(ex, policy, cover, case.data["fraud"], p, minimum).route), None


def _payout(case: Case, p: Package, _: float) -> tuple[str, float | None]:
    was = case.data["payout"]
    by_rules = was["claim_approved_by"] == RULES_ENGINE
    found = company.payout_reviews(float(case.amount or 0), was["fraud_level"], by_rules, p)
    return str(Route.HUMAN_REVIEW if found else Route.AUTO_APPROVE), None


def _premium(case: Case, p: Package, _: float) -> tuple[str, float | None]:
    was = case.data["reconciliation"]
    found = company.premium_reviews(was["expected"], was["received"], p)
    return str(Route.HUMAN_REVIEW if found else Route.AUTO_APPROVE), None


Replay = Callable[[Case, Package, float], tuple[str, float | None]]
# Cómo se vuelve a decidir cada tipo y qué datos hacen falta. Un Suplemento no guarda los suficientes.
REPLAYS: dict[str, tuple[Replay, tuple[str, ...]]] = {
    "PROPERTY": (_application, ("extraction", "enrichment")),
    "LIFE": (_application, ("extraction", "enrichment")),
    "CLAIM": (_claim, ("extraction", "policy", "fraud")),
    "PAYOUT": (_payout, ("payout",)),
    "PREMIUM": (_premium, ("reconciliation",)),
}


def _replayable(case: Case) -> bool:
    data = case.data or {}
    if case.kind not in REPLAYS or not all(data.get(k) for k in REPLAYS[case.kind][1]):
        return False
    return case.kind != "PREMIUM" or None not in (
        data["reconciliation"].get("expected"),
        data["reconciliation"].get("received"),
    )


def impact(
    active: Package, draft: Package, cases: Iterable[Case], minimum: dict[str, float]
) -> dict[str, Any]:
    """Qué habría pasado con Expedientes de verdad. Solo lleva su número: el detalle lo abre quien puede verlo.

    Los dos paquetes deciden con lo mismo, lo que se leyó entonces: lo que cambia es solo por las reglas."""
    kinds: dict[str, dict[str, Any]] = {}
    changed, skipped = [], 0
    for case in cases:
        if not _replayable(case):
            skipped += 1
            continue
        replay, low = REPLAYS[case.kind][0], minimum.get(case.kind, 1.0)
        (before, was), (after, now) = replay(case, active, low), replay(case, draft, low)
        k = kinds.setdefault(
            case.kind,
            {"kind": case.kind, "seen": 0, "changed": 0, "premium_before": 0.0, "premium_after": 0.0},
        )
        k["seen"] += 1
        if was is not None and now is not None:
            k["premium_before"] = round(k["premium_before"] + was, 2)
            k["premium_after"] = round(k["premium_after"] + now, 2)
        if (before, was) != (after, now):
            k["changed"] += 1
            changed.append(
                {
                    "id": case.id,
                    "kind": case.kind,
                    "open": case.closed_at is None,
                    "before": before,
                    "after": after,
                    "premium_before": was,
                    "premium_after": now,
                }
            )
    return {"kinds": list(kinds.values()), "changed": changed[:SHOWN], "skipped": skipped}


async def evaluate(
    active: RuleVersion,
    before: Package,
    draft: Package,
    agents: dict[str, AgentConfig],
    saved: Sequence[dict[str, Any]],
    recent: Iterable[Case],
) -> dict[str, Any]:
    own = [try_example(s, draft, c) for s in SECTIONS for c in draft.section(s).pruebas.casos]
    documents = await _documents(before, draft, agents, saved)
    accuracy = sum(d["ok"] for d in documents) / len(documents)
    # Los casos guardados no diluyen un fallo en los del código.
    fixed = [d["ok"] for d in documents if not d["saved"]]
    alone = sum(fixed) / len(fixed)
    unsafe = [
        d["id"] for d in documents if d["after"] == Route.AUTO_APPROVE and d["expected"] != Route.AUTO_APPROVE
    ]
    failed = [c for c in own if not c["ok"]]
    # Unas reglas sin ningún caso no las ha probado nadie.
    untried = [label for s, label in SECTIONS.items() if not draft.section(s).pruebas.casos]
    minimum = {
        kind: agents[agent].thresholds["min_confidence"]
        for kind, agent in AGENT_BY_KIND.items()
        if kind in SECTION_OF and "min_confidence" in agents[agent].thresholds
    }
    return {
        "compared_with": active.version,
        "digest": draft.digest(),
        "own": own,
        "untried": untried,
        "documents": documents,
        "saved": [c["id"] for c in saved],
        "route_accuracy": round(accuracy, 4),
        "unsafe_approvals": unsafe,
        "impact": impact(before, draft, recent, minimum),
        "passed": not failed and not untried and min(accuracy, alone) >= MIN_ROUTE_ACCURACY and not unsafe,
    }


def blocker(report: dict[str, Any] | None, digest: str, active: str) -> str | None:
    """Por qué un borrador no se puede aprobar todavía. None si se puede."""
    if not report:
        return "Bloqueado: evalúa el borrador antes de aprobarlo"
    if report["digest"] != digest:
        return "El borrador ha cambiado después de evaluarlo: evalúalo de nuevo"
    if report["compared_with"] != active:
        return (
            f"Se evaluó contra la {report['compared_with']} y la que rige es la {active}: evalúalo de nuevo"
        )
    if not report["passed"]:
        return "Bloqueado: el borrador no ha superado sus pruebas"
    return None
