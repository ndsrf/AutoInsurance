"""Golden Dataset de Investigación: actividades raras y las Consultas que hay que hacer con cada una.

Recorre el mismo bucle y las mismas reglas que el workflow. Lo que contesta cada fuente va escrito en el
caso, para que cambiar los datos de la demo no cambie el examen.
"""

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from .. import config, registry
from ..activities.budget import MIN_OUTPUT_TOKENS
from ..contracts import AgentConfig, LookupChoice, LookupStep, Research, ResearchEnd, Route
from ..llm import research as agent
from ..llm.client import Attempt
from ..products import INITIAL
from ..rules import research as rules
from .runner import MIN_FIELD_ACCURACY, MIN_ROUTE_ACCURACY, agent_config

DATASET = Path(__file__).with_name("research_dataset.json")
TERMS = INITIAL["PROPERTY"].terms


class OutOfTokens(Exception):
    pass


def dataset() -> list[dict[str, Any]]:
    return json.loads(DATASET.read_text(encoding="utf-8"))


def answer(sources: dict[str, Any], declared: str, tool: str, value: str) -> dict[str, Any]:
    """Lo que contesta la fuente en este caso, con la forma de la API de evaluación."""
    sheets = sources["sheets"]
    if tool == rules.CNAE:
        return {"found": True, "code": value, **sheets[value]} if value in sheets else {"found": False}
    if tool == rules.INSPECTION:
        return {"found": True, **sources["inspection"]} if sources["inspection"] else {"found": False}
    # Buscar con otras palabras no encuentra nada: en producción tampoco cuenta para clasificar.
    codes = sources["company" if tool == rules.COMPANY else "activities"]
    if tool == rules.ACTIVITIES and value != declared:
        codes = []
    return {"found": bool(codes), "codes": [{"code": c, "label": sheets[c]["label"]} for c in codes]}


async def run_case(case: dict[str, Any], cfg: AgentConfig) -> dict[str, Any]:
    about = {"actividad": case["activity"], "nif": "B00000000", "direccion": "Calle Ficticia 1"}
    out = Research(version=cfg.version)
    used = 0

    async def reserve(estimate: int) -> None:
        if cfg.thresholds["token_budget"] - used - estimate < MIN_OUTPUT_TOKENS:
            raise OutOfTokens

    async def count(a: Attempt) -> None:
        nonlocal used
        used += a.tokens_in + a.tokens_out

    async def choose(steps: list[LookupStep]) -> LookupChoice:
        return await agent.choose(cfg, "PROPERTY", case["activity"], steps, [], reserve, count)

    async def look_up(tool: str, value: str) -> dict[str, Any]:
        return answer(case["sources"], case["activity"], tool, value)

    try:
        async with asyncio.timeout(cfg.thresholds["max_seconds"]):
            await rules.explore(out, cfg, about, choose, look_up)
    except OutOfTokens:
        out.end = ResearchEnd.MAX_TOKENS
    except TimeoutError:
        out.end = ResearchEnd.MAX_TIME
    activity, reasons = rules.conclude(out, TERMS)
    got = Route.AUTO_APPROVE if activity and not reasons else Route.HUMAN_REVIEW
    done = {" ".join(filter(None, (s.tool, s.argument))) for s in out.steps if s.result is not None}
    missing = [n for n in case["expected"]["needs"] if n not in done]
    return {
        "id": case["id"],
        "title": case["title"],
        "expected": case["expected"]["route"],
        "got": str(got),
        "ok": got == case["expected"]["route"] and not missing and out.end == ResearchEnd.DONE,
        "wrong_fields": {},
        "missing_lookups": missing,
        "needed": len(case["expected"]["needs"]),
        "lookups": len(out.steps),
        "end": str(out.end),
    }


async def run_research(cfg: AgentConfig) -> dict[str, Any]:
    """Informe con la misma forma que el de decisiones. `field_accuracy` son las Consultas necesarias hechas.

    También cuentan los casos que acaban en una persona: necesita ver lo que había que mirar.
    """
    results = [await run_case(c, cfg) for c in dataset()]
    lookups = 1 - sum(len(r["missing_lookups"]) for r in results) / sum(r["needed"] for r in results)
    routes = sum(r["expected"] == r["got"] for r in results) / len(results)
    unsafe = [r["id"] for r in results if r["got"] == "AUTO_APPROVE" and r["expected"] != "AUTO_APPROVE"]
    unfinished = [r["id"] for r in results if r["end"] != ResearchEnd.DONE]
    return {
        "kind": "research",
        "cases": len(results),
        "saved": [],
        "field_accuracy": round(lookups, 4),
        "route_accuracy": round(routes, 4),
        "unsafe_approvals": unsafe,
        "unfinished": unfinished,
        "passed": lookups >= MIN_FIELD_ACCURACY
        and routes >= MIN_ROUTE_ACCURACY
        and not unsafe
        and not unfinished,
        # El elector simulado no lee el prompt: solo un modelo real lo pone a prueba.
        "prompt_tested": not config.MOCK_LLM,
        "results": results,
    }


def main() -> int:
    base = next(a for a in registry.AGENTS if a["agent_id"] == registry.RESEARCH)
    cfg = agent_config(registry.RESEARCH, {}).model_copy(update={"tool_allowlist": base["tool_allowlist"]})
    report = asyncio.run(run_research(cfg))
    for r in report["results"]:
        print(
            f"{'OK   ' if r['ok'] else 'FALLO'} {r['id']} {r['title']:<48} {r['expected']:<13} -> {r['got']}"
        )
        if r["missing_lookups"]:
            print(f"        sin consultar: {', '.join(r['missing_lookups'])}")
    print(
        f"\nConsultas necesarias {report['field_accuracy']:.0%} (mínimo {MIN_FIELD_ACCURACY:.0%}) | "
        f"Decisiones {report['route_accuracy']:.0%} (mínimo {MIN_ROUTE_ACCURACY:.0%}) | "
        f"Aprobaciones indebidas {len(report['unsafe_approvals'])} | "
        f"Sin terminar {len(report['unfinished'])}"
    )
    print("RESULTADO:", "APTO" if report["passed"] else "BLOQUEADO")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
