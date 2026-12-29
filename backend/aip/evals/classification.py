"""Golden Dataset de Clasificación: el principio de cada documento y qué es.

Se mide lo que dice la IA y se acepta, antes de las comprobaciones que lo dejan en manos de una persona: si no,
taparían sus fallos. Dudar cuenta como «sin reconocer», que es lo correcto si el documento no está claro.
"""

import asyncio
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .. import config, registry
from ..contracts import AgentConfig, DocType
from ..documents.classify import classify_document
from ..llm.classify import label_of, propose
from ..rulebook import Package
from ..rules.sorting import accepted
from .runner import MIN_FIELD_ACCURACY, agent_config, case_package, offered

DATASET = Path(__file__).with_name("classification_dataset.json")
AT_ONCE = 6  # llamadas simultáneas al proveedor
UNSORTED = str(DocType.OTHER)
STRICT = str(DocType.MEDICAL)  # aquí no se admite ningún fallo


def dataset() -> list[dict[str, Any]]:
    return json.loads(DATASET.read_text(encoding="utf-8"))


async def run_case(case: dict[str, Any], cfg: AgentConfig, package: Package | None = None) -> dict[str, Any]:
    known = case_package(case, package)
    ramos = known.ramos if known else ()
    p = await propose(cfg, case["pages"], ramos=ramos)
    got = label_of(p.type, p.kind) if accepted(p, cfg.thresholds["min_confidence"]) else UNSORTED
    expected = case["expected"]["label"]
    return {
        "id": case["id"],
        "title": case["title"],
        "expected": expected,
        "got": got,
        "ok": got == expected,
        "wrong_fields": {},
    }


def _by_type(results: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    types: dict[str, dict[str, int]] = {}
    for r in results:
        g = types.setdefault(r["expected"], {"cases": 0, "right": 0})
        g["cases"] += 1
        g["right"] += r["ok"]
    return types


def _accuracy(results: list[dict[str, Any]]) -> float:
    return sum(r["ok"] for r in results) / len(results)


async def run_classification(
    cfg: AgentConfig,
    active: AgentConfig | None = None,
    saved: Sequence[dict[str, Any]] = (),
    package: Package | None = None,
) -> dict[str, Any]:
    """Con `active`, además, no puede acertar menos que ella en ningún tipo.

    `package` son las reglas de la instalación. Sin él, cada caso lleva las de su Compañía.
    """
    labels = [str(t) for t in DocType]

    def ours(cases: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        return [c for c in cases if (x := c["expected"]["label"]) in labels or offered(x, package)]

    source, saved = ours(dataset()), ours(saved)
    cases = [*source, *saved]
    limit = asyncio.Semaphore(AT_ONCE)

    async def one(case: dict[str, Any], who: AgentConfig) -> dict[str, Any]:
        async with limit:
            return await run_case(case, who, package)

    results = await asyncio.gather(*(one(c, cfg) for c in cases))
    before = _by_type(await asyncio.gather(*(one(c, active) for c in cases))) if active else {}
    types = _by_type(results)
    worse = [t for t, g in before.items() if types[t]["right"] < g["right"]]
    missed = [r["id"] for r in results if r["expected"] == STRICT and not r["ok"]]
    accuracy = _accuracy(results)
    # Ni los casos guardados ni los de un Ramo configurable pueden diluir un fallo de los demás.
    alone = [
        [r for r, c in zip(results, source, strict=False) if ("company" in c) is own] for own in (False, True)
    ]
    enough = min(accuracy, *map(_accuracy, alone)) >= MIN_FIELD_ACCURACY
    return {
        "kind": "classification",
        "cases": len(results),
        "saved": [c["id"] for c in saved],
        "field_accuracy": round(accuracy, 4),
        "route_accuracy": round(accuracy, 4),
        "unsafe_approvals": [],
        "types": types,
        "active": {t: g["right"] for t, g in before.items()},
        "worse": worse,
        "medical_missed": missed,
        "passed": enough and not worse and not missed,
        # El clasificador simulado no lee el prompt: solo un modelo real lo pone a prueba.
        "prompt_tested": not config.MOCK_LLM,
        "results": results,
    }


def main() -> int:
    report = asyncio.run(run_classification(agent_config(registry.CLASSIFICATION, {})))
    for r in report["results"]:
        print(
            f"{'OK   ' if r['ok'] else 'FALLO'} {r['id']} {r['title']:<52} {r['expected']:<12} -> {r['got']}"
        )
    print()
    for name, g in report["types"].items():
        print(f"{name:<12} {g['right']}/{g['cases']}")
    words = sum(label_of(*classify_document(c["pages"])) == c["expected"]["label"] for c in dataset())
    print(
        f"\nTipos {report['field_accuracy']:.0%} (mínimo {MIN_FIELD_ACCURACY:.0%}) | "
        f"Documentos médicos fallados {len(report['medical_missed'])} | "
        f"Solo por palabras, sin IA: {words} de {report['cases']}"
    )
    print("RESULTADO:", "APTO" if report["passed"] else "BLOQUEADO")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
