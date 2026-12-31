"""Evals sobre el Golden Dataset: PDF real -> agente -> reglas -> comparación.

Los casos del código llevan los datos con los que se genera el PDF. Los guardados desde un
Expediente (`core.golden_cases`) llevan el texto ya anonimizado y las comprobaciones internas de
entonces, porque la dirección y el NIF verdaderos no se conservan.
"""

import asyncio
import json
import random
import sys
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from .. import config, registry
from ..contracts import AgentConfig, Decision, Extraction, Fit, Rating, Route
from ..documents.reader import pages_text
from ..documents.variants import render
from ..lines import is_line
from ..llm import matching
from ..llm.client import extract
from ..reference import SEED_POLICIES
from ..rulebook import Package, kind_of, line_of, section_of
from ..rulebook_files import HEADER, read_folder
from ..rules import claims, company, fitting, requests, underwriting
from ..rules.engine import try_example, untried
from ..rules.form import fields
from ..samples import SCENARIOS
from ..services import evaluation

DATASET = Path(__file__).with_name("golden_dataset.json")
MIN_FIELD_ACCURACY = 0.95
MIN_ROUTE_ACCURACY = 0.90
ROUTES = {
    "aprobar": Route.AUTO_APPROVE,
    "revisar": Route.HUMAN_REVIEW,
    "rechazar": Route.AUTO_REJECT,
    "siu": Route.SIU,
}

# La misma lógica que contestan los servicios simulados, sin red.
LOOK: dict[str, Callable[..., dict[str, Any]]] = {
    "dominio": evaluation.exposure,
    "siniestralidad": evaluation.losses,
    "ubicacion": evaluation.geo,
    "catastro": evaluation.building,
    "mortalidad": evaluation.mortality,
}

Overrides = dict[str, tuple[dict[str, float], str]]
Helpers = dict[str, AgentConfig]  # con el nombre que tienen en la configuración: `ingestion`, `privacy`…


def agent_config(
    agent_id: str,
    overrides: Overrides,
    model: tuple[str, str] | None = None,
    helpers: Helpers | None = None,
) -> AgentConfig:
    """Con los agentes de apoyo indicados o, sin ellos, los iniciales del registro."""
    initial = {
        name: agent_config(helper, overrides) for name, helper in registry.helpers_of(agent_id).items()
    }
    base = next(a for a in registry.AGENTS if a["agent_id"] == agent_id)
    thresholds, prompt = overrides.get(agent_id, (base["thresholds"], base["prompt_template"]))
    return AgentConfig(
        agent_id=agent_id,
        version="eval",
        prompt_version="eval",
        provider=(model or registry.MODEL)[0],
        model=(model or registry.MODEL)[1],
        fallback_provider=registry.FALLBACK[0],
        fallback_model=registry.FALLBACK[1],
        prompt_template=prompt,
        thresholds=thresholds,
        **(initial | (helpers or {})),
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


def pages_of(case: dict[str, Any], package: Package | None = None) -> list[str]:
    """`package`: de sus ramos salen las casillas que no son las del formulario estándar."""
    if "pages" in case:
        return case["pages"]
    own = is_line(case["kind"])
    data = SCENARIOS[case["scenario"]].build(random.Random(case["id"])) | case["data"]
    return pages_text(render("standard", case["kind"], data, fields(case["kind"], package) if own else ()))


@lru_cache(maxsize=8)
def company_package(name: str) -> Package:
    return read_folder(Path(config.COMPANIES_DIR) / name)


def case_package(case: dict[str, Any], package: Package | None) -> Package:
    """Con qué ramos se examina un documento: los de la instalación o, en CI, los de la Compañía del caso."""
    return package or company_package(case.get("company", config.COMPANY))


def offered(kind: str, package: Package | None) -> bool:
    """Una instalación no se examina de un Ramo que no tiene."""
    return not (package and is_line(kind)) or section_of(kind) in package.sections()


def companies() -> list[str]:
    return sorted(f.parent.name for f in Path(config.COMPANIES_DIR).glob(f"*/{HEADER}"))


def _line(case: dict[str, Any]) -> str | None:
    """El ramo del caso. En un siniestro, el de su póliza, si se sabe cuál es."""
    if case["kind"] == "CLAIM":
        policy = _policy(case["expected"]["fields"].get("poliza", ""))
        return section_of(policy["lob"]) if policy else None
    return line_of(section_of(case["kind"]))


def section_for(case: dict[str, Any], package: Package) -> str:
    """La sección que lo decide."""
    if case["kind"] == "CLAIM":
        return company.claims_section(package, _line(case))
    return section_of(case["kind"])


def decides(case: dict[str, Any], package: Package) -> bool:
    """Los casos de un Ramo solo los examina la Compañía que lo tiene."""
    line = _line(case)
    return line is None or package.line(line) is not None


def expected_route(case: dict[str, Any], package: Package) -> str:
    """Lo que dice el dataset, salvo que la Compañía haya escrito que ella decide otra cosa en ese documento."""
    own = package.section(section_for(case, package)).pruebas.documentos.get(case["id"])
    return ROUTES[own] if own else case["expected"]["route"]


async def understand(
    case: dict[str, Any], ex: Extraction, package: Package, matcher: AgentConfig
) -> dict[str, Fit]:
    """Con qué palabras de las reglas encaja cada texto, como en el workflow."""
    values, lob = underwriting.risk_values(ex), None
    if case["kind"] == "CLAIM":
        policy = _policy(str(values.get("poliza")))
        if policy is None:
            return {}
        lob, section = policy["lob"], company.claims_section(package, policy["lob"])
    else:
        section = section_of(case["kind"])
    line = package.line(section_of(lob or case["kind"]))
    asked = fitting.questions(fitting.vocabulary(section, package), values, {})
    return await matching.match(
        matcher, case["kind"], asked, fitting.labels(section, package), [], bool(line and line.on_people)
    )


def assess(
    case: dict[str, Any], ex: Extraction, minimum: float, package: Package, fits: fitting.Fits | None = None
) -> tuple[Rating | None, Decision]:
    """La prima, si la hay, y la decisión, como en el workflow. `fits`: lo que ha dicho el agente de Encaje."""
    fits = fits or {}
    values = underwriting.risk_values(ex)
    if case["kind"] == "CLAIM":
        policy = _policy(str(values.get("poliza")))
        if gate := claims.verify_policy(policy, values.get("poliza"), values.get("fecha")):
            return None, gate
        assert policy
        fraud = {"level": case["fraud"], "alerts": ["Factura duplicada"] if case["fraud"] == "RED" else []}
        types = company.coverage_types(package, policy["lob"])
        cover = claims.coverage(values, policy, types, fits.get("tipo"))
        sent = case.get("sent", [])
        return None, company.decide_claim(ex, policy, cover, fraud, package, minimum, sent, fits)
    uses = package.section(section_of(case["kind"])).consultas
    # Las que simula el producto contestan también si la Compañía las sustituye por una Herramienta suya.
    known = {u.consulta: x for u in uses if u.consulta in LOOK and (x := u.argument(values)) is not None}
    looked = {
        name: LOOK[name](*x) if isinstance(x, list | tuple) else LOOK[name](x) for name, x in known.items()
    }
    # Un caso guardado trae lo que contestaron sobre la dirección y el NIF verdaderos, que no se conservan.
    saved = case.get("enrichment")
    enrichment = {**(saved or {}), "lookups": looked | (company.answers(saved) if saved else {})}
    enrichment = company.without_tools(case["kind"], enrichment, package)
    enrichment["fits"] = {n: f.model_dump(mode="json") for n, f in fits.items()}
    return company.underwrite(case["kind"], ex, enrichment, package, minimum)


def cases_for(agent_id: str) -> int:
    """Lo que trabaja en todas las lecturas se prueba con todos los casos."""
    return sum(
        agent_id in (*registry.READING_HELPERS, registry.MATCHING, c["agent"])
        for c in json.loads(DATASET.read_text())
    )


async def run_case(
    case: dict[str, Any], cfg: AgentConfig, package: Package, matcher: AgentConfig | None = None
) -> dict[str, Any]:
    specs = fields(case["kind"], package)
    ex, _ = await extract(cfg, case["kind"], pages_of(case, package), specs=specs)
    asked = {s.name for s in specs}  # un caso guardado puede llevar un campo que las reglas ya no tienen
    wrong = {
        k: {"expected": v, "got": ex.val(k)}
        for k, v in case["expected"]["fields"].items()
        if k in asked
        if ex.val(k) != v or not ex.fields[k].verified
    }
    wrong_values = len(wrong)
    fits = await understand(case, ex, package, matcher or agent_config(registry.MATCHING, {}))
    # Lo que se pediría al bróker (`ask`) y lo que una persona debe mirar antes (`look`).
    needed = requests.critical(
        case["kind"], fields(case["kind"], package, underwriting.risk_values(ex), fits)
    )
    gaps = requests.gaps(ex, needed)
    if "pages" in case:
        # En un caso guardado solo se sabe que está lo que escribió la persona.
        needless = sorted(set(gaps["ask"]) & set(case["expected"]["fields"]))
    else:
        for need, names in gaps.items():
            # Lo que esta Compañía no usa no se pide, aunque falte.
            if names != (wanted := [n for n in case["expected"].get(need, []) if n in needed]):
                wrong[need] = {"expected": wanted, "got": names}
        needless = sorted(set(gaps["ask"]) - set(case["expected"].get("ask", [])))
    route = assess(case, ex, cfg.thresholds["min_confidence"], package, fits)[1].route
    expected = expected_route(case, package)
    return {
        "id": case["id"],
        "title": case["title"],
        "expected": expected,
        "got": str(route),
        "ok": route == expected and not wrong,
        "wrong_fields": wrong,
        "wrong_values": wrong_values,
        "needless": needless,
    }


def _accuracy(results: list[dict[str, Any]], sizes: list[int]) -> tuple[float, float]:
    """Proporción de campos y de decisiones correctas."""
    wrong = sum(r["wrong_values"] for r in results)
    routes = sum(r["expected"] == r["got"] for r in results)
    return 1 - wrong / sum(sizes), routes / len(results)


def groups(source: Sequence[dict[str, Any]]) -> list[list[int]]:
    """Los casos del código que tienen que bastar por sí solos: los de los ramos con agente propio y los de cada
    uno de los demás.

    Ampliar el dataset, o guardar casos fáciles, no puede diluir un fallo de los demás."""
    found: dict[str | None, list[int]] = {}
    for i, case in enumerate(source):
        line = _line(case)
        alone = line if line and registry.agent_for(kind_of(line)) == registry.LINE_AGENT else None
        found.setdefault(alone, []).append(i)
    return list(found.values())


async def run_evals(
    overrides: Overrides | None = None,
    saved: Sequence[dict[str, Any]] = (),
    models: dict[str, tuple[str, str]] | None = None,
    helpers: Helpers | None = None,
    package: Package | None = None,
) -> dict[str, Any]:
    """`saved` son los casos guardados desde Expedientes. Se suman a los del código, sin sustituirlos.

    Decide con las reglas de `package` o, sin él, con las de la Compañía de esta instalación."""
    package = package or company_package(config.COMPANY)
    overrides = overrides or {}
    source = [c for c in json.loads(DATASET.read_text()) if decides(c, package)]
    saved = [c for c in saved if decides(c, package)]
    matcher = agent_config(registry.MATCHING, overrides, (models or {}).get(registry.MATCHING))
    results = [
        await run_case(
            c, agent_config(c["agent"], overrides, (models or {}).get(c["agent"]), helpers), package, matcher
        )
        for c in [*source, *saved]
    ]
    sizes = [len(c["expected"]["fields"]) for c in [*source, *saved]]
    in_fields, routes = _accuracy(results, sizes)
    alone = [_accuracy([results[i] for i in g], [sizes[i] for i in g]) for g in groups(source)]
    # El fallo más caro: aprobar solo lo que debía ver una persona.
    unsafe = [r["id"] for r in results if r["got"] == "AUTO_APPROVE" and r["expected"] != "AUTO_APPROVE"]
    # Pedir al bróker algo que ya había enviado.
    needless_requests = [r["id"] for r in results if r["needless"]]
    return {
        "cases": len(results),
        "saved": [c["id"] for c in saved],
        "field_accuracy": round(in_fields, 4),
        "route_accuracy": round(routes, 4),
        "unsafe_approvals": unsafe,
        "needless_requests": needless_requests,
        "passed": min(in_fields, *(a[0] for a in alone)) >= MIN_FIELD_ACCURACY
        and min(routes, *(a[1] for a in alone)) >= MIN_ROUTE_ACCURACY
        and not unsafe
        and not needless_requests,
        # El lector simulado no lee el prompt: solo un modelo real lo pone a prueba.
        "prompt_tested": not config.MOCK_LLM,
        "results": results,
    }


def main() -> int:
    """Los mismos agentes tienen que servir a todas las Compañías del repositorio."""
    results = [_company_passes(name) for name in companies()]
    return 0 if results and all(results) else 1


def _company_passes(name: str) -> bool:
    package = company_package(name)
    print(f"\n{package.nombre}")
    own = [try_example(s, package, c) for s in package.sections() for c in package.section(s).pruebas.casos]
    for c in own:
        if not c["ok"]:
            print(f"FALLO {c['section']}/{c['id']}: se esperaba {c['expected']} {c['premium_expected'] or ''}, "
                  f"se obtuvo {c['got']} {c['premium'] or ''}")  # fmt: skip
    missing = untried(package)
    for x in missing:
        print(f"FALLO sin casos: {x}")
    print(f"Casos de la Compañía: {sum(c['ok'] for c in own)} de {len(own)}")
    report = asyncio.run(run_evals(package=package))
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
    passed = report["passed"] and bool(own) and not missing and all(c["ok"] for c in own)
    print("RESULTADO:", "APTO" if passed else "BLOQUEADO")
    return passed


if __name__ == "__main__":
    sys.exit(main())
