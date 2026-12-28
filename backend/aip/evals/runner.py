"""Evals sobre el Golden Dataset: PDF real -> agente -> reglas -> comparación."""

import asyncio
import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .. import registry
from ..contracts import AgentConfig, Extraction, Rating
from ..documents.generator import GENERATORS
from ..documents.reader import pages_text
from ..llm.client import extract
from ..reference import SEED_POLICIES
from ..rules import claims, requests, underwriting
from ..samples import SCENARIOS
from ..services import evaluation

DATASET = Path(__file__).with_name("golden_dataset.json")
MIN_FIELD_ACCURACY = 0.95
MIN_ROUTE_ACCURACY = 0.90

Overrides = dict[str, tuple[dict[str, float], str]]


def agent_config(agent_id: str, overrides: Overrides) -> AgentConfig:
    base = next(a for a in registry.AGENTS if a["agent_id"] == agent_id)
    thresholds, prompt = overrides.get(agent_id, (base["thresholds"], base["prompt_template"]))
    return AgentConfig(
        agent_id=agent_id,
        version="eval",
        prompt_version="eval",
        provider=registry.MODEL[0],
        model=registry.MODEL[1],
        fallback_provider=registry.FALLBACK[0],
        fallback_model=registry.FALLBACK[1],
        prompt_template=prompt,
        thresholds=thresholds,
    )


def _policy(pid: str) -> dict[str, Any] | None:
    p = next((p for p in SEED_POLICIES if p["id"] == pid), None)
    if p is None:
        return None
    start, end = (date.today() + timedelta(days=d) for d in p["days"])
    return {
        **p,
        "status": "SIGNED" if p["signed"] else "PENDING_SIGNATURE",
        "signed_at": start.isoformat() if p["signed"] else None,
        "effective_from": start.isoformat(),
        "effective_to": end.isoformat(),
    }


def decide(case: dict[str, Any], ex: Extraction, t: dict[str, float]) -> str:
    values = underwriting.risk_values(ex)
    if case["kind"] == "CLAIM":
        policy = _policy(str(values.get("poliza")))
        if gate := claims.verify_policy(policy, values.get("poliza"), values.get("fecha")):
            return gate.route
        assert policy
        fraud = {"level": case["fraud"], "alerts": ["Factura duplicada"] if case["fraud"] == "RED" else []}
        return claims.decide_claim(ex, claims.coverage(values, policy), fraud, t).route
    if case["kind"] == "LIFE":
        known = values.get("edad") is not None and values.get("fumador") is not None
        enrichment = (
            {"actuarial": evaluation.mortality(int(values["edad"]), values["fumador"])} if known else {}
        )
    else:
        address = str(values.get("direccion") or "")
        enrichment = {
            "geo": evaluation.geo(address),
            "building": evaluation.building(address),
            "losses": evaluation.losses(str(values.get("nif") or "")),
        }
    # Como en el workflow: sin todos los datos de la tarifa no hay prima.
    complete = not underwriting.missing_facts(case["kind"], values)
    rating = (
        underwriting.rate(case["kind"], values, enrichment)
        if complete
        else Rating(premium=0, risk_profile="sin calcular")
    )
    return underwriting.decide(case["kind"], ex, enrichment, rating, t).route


def cases_for(agent_id: str) -> int:
    return sum(c["agent"] == agent_id for c in json.loads(DATASET.read_text()))


async def run_evals(overrides: Overrides | None = None) -> dict[str, Any]:
    overrides = overrides or {}
    results = []
    hits = total = 0
    for case in json.loads(DATASET.read_text()):
        cfg = agent_config(case["agent"], overrides)
        data = SCENARIOS[case["scenario"]].build(random.Random(case["id"])) | case["data"]
        pages = pages_text(GENERATORS[case["kind"]](data))
        ex, _ = await extract(cfg, case["kind"], pages)
        wrong = {
            k: {"expected": v, "got": ex.val(k)}
            for k, v in case["expected"]["fields"].items()
            if ex.val(k) != v or not ex.fields[k].verified
        }
        total += len(case["expected"]["fields"])
        hits += len(case["expected"]["fields"]) - len(wrong)
        # Lo que se pediría al bróker (`ask`) y lo que una persona debe mirar antes (`look`).
        gaps = requests.gaps(ex, requests.critical(case["kind"]))
        for need, names in gaps.items():
            if names != (wanted := case["expected"].get(need, [])):
                wrong[need] = {"expected": wanted, "got": names}
        needless = sorted(set(gaps["ask"]) - set(case["expected"].get("ask", [])))
        route = decide(case, ex, cfg.thresholds)
        results.append(
            {
                "id": case["id"],
                "title": case["title"],
                "expected": case["expected"]["route"],
                "got": str(route),
                "ok": route == case["expected"]["route"] and not wrong,
                "wrong_fields": wrong,
                "needless": needless,
            }
        )
    routes = sum(r["expected"] == r["got"] for r in results) / len(results)
    # El fallo más caro: aprobar solo lo que debía ver una persona.
    unsafe = [r["id"] for r in results if r["got"] == "AUTO_APPROVE" and r["expected"] != "AUTO_APPROVE"]
    # Pedir al bróker algo que ya había enviado.
    needless_requests = [r["id"] for r in results if r["needless"]]
    fields = hits / total
    return {
        "cases": len(results),
        "field_accuracy": round(fields, 4),
        "route_accuracy": round(routes, 4),
        "unsafe_approvals": unsafe,
        "needless_requests": needless_requests,
        "passed": fields >= MIN_FIELD_ACCURACY
        and routes >= MIN_ROUTE_ACCURACY
        and not unsafe
        and not needless_requests,
        "results": results,
    }


def main() -> int:
    report = asyncio.run(run_evals())
    for r in report["results"]:
        print(
            f"{'OK   ' if r['ok'] else 'FALLO'} {r['id']} {r['title']:<34} {r['expected']:<13} -> {r['got']}"
        )
        for name, w in r["wrong_fields"].items():
            print(f"        {name}: se esperaba {w['expected']!r}, se obtuvo {w['got']!r}")
    print(
        f"\nCampos {report['field_accuracy']:.0%} (mínimo {MIN_FIELD_ACCURACY:.0%}) | "
        f"Decisiones {report['route_accuracy']:.0%} (mínimo {MIN_ROUTE_ACCURACY:.0%}) | "
        f"Aprobaciones indebidas {len(report['unsafe_approvals'])} | "
        f"Peticiones innecesarias {len(report['needless_requests'])}"
    )
    print("RESULTADO:", "APTO" if report["passed"] else "BLOQUEADO")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
