"""Qué cambia un borrador de reglas: los casos de la Compañía, el Golden Dataset y sus Expedientes recientes."""

import json
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from ..contracts import AgentConfig, ClaimsRecord, Extraction, Route
from ..db import Case, RuleVersion
from ..evals.runner import (
    DATASET,
    MIN_ROUTE_ACCURACY,
    agent_config,
    assess,
    decides,
    expected_route,
    groups,
    pages_of,
    understand,
)
from ..lines import is_line
from ..llm.client import extract
from ..registry import MATCHING, agent_for
from ..rulebook import Package, section_of
from ..rules import claims, company, fitting, renewals
from ..rules.engine import try_example, untried
from ..rules.finance import RULES_ENGINE
from ..rules.form import fields
from ..rules.underwriting import risk_values
from .hints_evaluation import evaluate_hints, hints_blocker

SHOWN = 100  # Expedientes que se listan uno a uno


def _money(rating: Any) -> float | None:
    return rating.premium if rating else None


async def _decided(
    case: dict[str, Any], ex: Extraction, minimum: float, p: Package, matcher: AgentConfig
) -> tuple[Any, Any]:
    return assess(case, ex, minimum, p, await understand(case, ex, p, matcher))


async def _documents(
    active: Package, draft: Package, agents: dict[str, AgentConfig], saved: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    out, matcher = [], agents.get(MATCHING) or agent_config(MATCHING, {})
    source = json.loads(DATASET.read_text(encoding="utf-8"))
    for case in [*source, *saved]:
        cfg, kind = agents[agent_for(case["kind"])], case["kind"]
        if not decides(case, draft):
            continue
        pages, minimum = pages_of(case, draft), cfg.thresholds["min_confidence"]
        # Se lee una vez por paquete: cada uno busca sus propios campos.
        before, after = [
            await _decided(
                case, (await extract(cfg, kind, pages, specs=fields(kind, p)))[0], minimum, p, matcher
            )
            # Un ramo que hoy no existe solo se puede leer con el borrador.
            for p in (active if decides(case, active) else draft, draft)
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
    found = company.without_tools(case.kind, case.data["enrichment"], p)
    rating, decision = company.underwrite(case.kind, ex, found, p, minimum)
    return str(decision.route), _money(rating)


def _claim(case: Case, p: Package, minimum: float) -> tuple[str, float | None]:
    ex, policy = Extraction(**case.data["extraction"]), case.data["policy"]
    fits = fitting.of(case.data.get("fits"))
    cover = claims.coverage(
        risk_values(ex), policy, company.coverage_types(p, policy.get("lob")), fits.get("tipo")
    )
    sent = company.papers_of(case.data.get("replies", []))
    return str(
        company.decide_claim(ex, policy, cover, case.data["fraud"], p, minimum, sent, fits).route
    ), None


def _payout(case: Case, p: Package, _: float) -> tuple[str, float | None]:
    was = case.data["payout"]
    by_rules = was["claim_approved_by"] == RULES_ENGINE
    found = company.payout_reviews(float(case.amount or 0), was["fraud_level"], by_rules, p)
    return str(Route.HUMAN_REVIEW if found else Route.AUTO_APPROVE), None


def _premium(case: Case, p: Package, _: float) -> tuple[str, float | None]:
    was = case.data["reconciliation"]
    found = company.premium_reviews(was["expected"], was["received"], p)
    return str(Route.HUMAN_REVIEW if found else Route.AUTO_APPROVE), None


def _renewal(case: Case, p: Package, minimum: float) -> tuple[str, float | None]:
    was = case.data["renewal"]
    _, found, _ = renewals.propose(
        case.data["policy"]["lob"],
        Extraction(**case.data["extraction"]),
        company.without_tools(case.data["policy"]["lob"], case.data["enrichment"], p),
        case.data["policy"],
        ClaimsRecord(**was["claims"]),
        p,
        p,
        minimum,
        was["added"],
    )
    return str(found.outcome), found.premium


Replay = Callable[[Case, Package, float], tuple[str, float | None]]
# Cómo se vuelve a decidir cada tipo y qué datos hacen falta. Un Suplemento no guarda los suficientes.
REPLAYS: dict[str, tuple[Replay, tuple[str, ...]]] = {
    "CLAIM": (_claim, ("extraction", "policy", "fraud")),
    "PAYOUT": (_payout, ("payout",)),
    "PREMIUM": (_premium, ("reconciliation",)),
    "RENEWAL": (_renewal, ("extraction", "enrichment", "policy", "renewal")),
}


APPLICATION: tuple[Replay, tuple[str, ...]] = (_application, ("extraction", "enrichment"))


def _replay_of(kind: str) -> tuple[Replay, tuple[str, ...]] | None:
    return APPLICATION if is_line(kind) else REPLAYS.get(kind)


def _lob(case: Case) -> str:
    """El Ramo del que trata, también si es de una póliza."""
    of_policy = case.kind in ("CLAIM", "RENEWAL")
    return ((case.data or {}).get("policy") or {}).get("lob") if of_policy else case.kind


def _replayable(case: Case, packages: Sequence[Package]) -> bool:
    data, how = case.data or {}, _replay_of(case.kind)
    if how is None or not all(data.get(k) is not None for k in how[1]):
        return False
    if case.kind == "RENEWAL" and any(p.renovaciones is None for p in packages):
        return False
    lob = _lob(case)
    if lob and is_line(lob) and any(section_of(lob) not in p.sections() for p in packages):
        return False  # uno de los dos no tiene ese ramo: no hay nada que comparar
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
        how = _replay_of(case.kind)
        if how is None or not _replayable(case, (active, draft)):
            skipped += 1
            continue
        kind = _lob(case) if case.kind == "RENEWAL" else case.kind
        replay, low = how[0], minimum.get(agent_for(kind), 1.0)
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
    tools: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    """`tools`: qué han contestado de verdad las Herramientas que cambian."""
    own = [try_example(s, draft, c) for s in draft.sections() for c in draft.section(s).pruebas.casos]
    documents = await _documents(before, draft, agents, saved)
    accuracy = sum(d["ok"] for d in documents) / len(documents)
    source = [c for c in json.loads(DATASET.read_text()) if decides(c, draft)]
    alone = min(sum(documents[i]["ok"] for i in g) / len(g) for g in groups(source))
    unsafe = [
        d["id"] for d in documents if d["after"] == Route.AUTO_APPROVE and d["expected"] != Route.AUTO_APPROVE
    ]
    failed = [c for c in own if not c["ok"]]
    # Unas reglas sin ningún caso no las ha probado nadie.
    missing = untried(draft, before)
    reading = await evaluate_hints(before, draft, agents, saved)
    minimum = {
        agent: cfg.thresholds["min_confidence"]
        for agent, cfg in agents.items()
        if "min_confidence" in cfg.thresholds
    }
    return {
        "compared_with": active.version,
        "digest": draft.digest(),
        "own": own,
        "untried": missing,
        "documents": documents,
        "saved": [c["id"] for c in saved],
        "route_accuracy": round(accuracy, 4),
        "unsafe_approvals": unsafe,
        "reading": reading,
        "tools": list(tools),
        "impact": impact(before, draft, recent, minimum),
        "passed": not failed
        and not missing
        and min(accuracy, alone) >= MIN_ROUTE_ACCURACY
        and not unsafe
        and all(t["ok"] for t in tools)
        and (reading is None or reading["passed"]),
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
    if why := hints_blocker(report.get("reading")):
        return why
    if bad := [t["label"] for t in report.get("tools", []) if not t["ok"]]:
        return f"Bloqueado: no contesta como debe la herramienta {', '.join(bad)}"
    if not report["passed"]:
        return "Bloqueado: el borrador no ha superado sus pruebas"
    return None
