"""Golden Dataset de lectura: documentos y correos reales de formato, con los datos que hay que sacar.

El otro Golden Dataset (`runner.py`) pregunta si se decide bien; este, si se lee bien. Sigue el mismo
camino que un envío: texto por página, OCR, tipo de documento, Ingesta e Interpretación. Mide el acierto
por formato y dice en qué paso se perdió cada dato, para saber qué versión hay que mejorar.
"""

import asyncio
import json
import sys
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

from .. import registry
from ..contracts import AgentConfig, Extraction
from ..documents.classify import classify
from ..documents.generator import mail_pdf
from ..documents.reader import Page, read_pages
from ..lines import is_line
from ..llm.reading import interpret
from ..rulebook import Package
from ..rules.form import fields
from .runner import MIN_FIELD_ACCURACY, agent_config, case_package, offered

FOLDER = Path(__file__).with_name("reading_dataset")
AT_ONCE = 6  # llamadas simultáneas al proveedor


def dataset(agent_id: str | None = None) -> list[dict[str, Any]]:
    """Los casos de un agente. La Ingesta es de todos los ramos: le tocan todos."""
    cases = json.loads((FOLDER / "cases.json").read_text(encoding="utf-8"))
    if agent_id in (None, registry.INGESTION):
        return cases
    return [c for c in cases if registry.agent_for(c["kind"]) == agent_id]


@lru_cache(maxsize=64)
def pages_of(name: str) -> tuple[Page, ...]:
    """Un `.txt` es un correo sin PDF: el asunto en el primer renglón y el cuerpo en los demás."""
    path = FOLDER / name
    if path.suffix == ".txt":
        subject, _, body = path.read_text(encoding="utf-8").partition("\n")
        return tuple(read_pages(mail_pdf(subject.removeprefix("Asunto: "), body)))
    return tuple(read_pages(path.read_bytes()))


def _same(got: Any, expected: Any) -> bool:
    if isinstance(got, str) and isinstance(expected, str):
        return " ".join(got.split()).casefold() == " ".join(expected.split()).casefold()
    return got == expected


def _judge(name: str, expected: Any, ex: Extraction) -> dict[str, Any] | None:
    """None si está bien. Si no, qué ha pasado y en qué paso."""
    field = ex.fields[name]
    if _same(field.value, expected) and (expected is None or field.verified):
        return None
    step = "ingestion" if expected is not None and ex.steps and name not in ex.located else "interpretation"
    return {
        "expected": expected,
        "got": field.value,
        "step": step,
        # Peor que no encontrarlo: afirmar un valor que no es.
        "invented": field.value is not None,
    }


async def run_case(case: dict[str, Any], cfg: AgentConfig, package: Package | None = None) -> dict[str, Any]:
    pages = list(await asyncio.to_thread(pages_of, case["file"]))
    own = case_package(case, package) if is_line(case["kind"]) else None
    ex, _ = await interpret(cfg, case["kind"], pages, specs=fields(case["kind"], own) if own else None)
    assert ex.reading
    found = {name: _judge(name, value, ex) for name, value in case["expected"].items()}
    kind = classify([p.text for p in pages], own.ramos if own else ())
    return {
        "id": case["id"],
        "title": case["title"],
        "kind": case["kind"],
        "layout": case["layout"],
        "fields": len(found),
        "wrong": {name: w for name, w in found.items() if w},
        # Lo hace el código, no la IA: un fallo aquí no es de ninguna de las dos versiones.
        "kind_ok": kind == case["kind"],
        "format_ok": ex.reading.format == case["format"],
    }


def _field_accuracy(results: list[dict[str, Any]]) -> float:
    total = sum(r["fields"] for r in results)
    return 1 - sum(len(r["wrong"]) for r in results) / total if total else 0.0


async def run_reading(
    configs: dict[str, AgentConfig], cases: Iterable[dict[str, Any]], package: Package | None = None
) -> dict[str, Any]:
    """`configs` lleva, por agente de ramo, la Interpretación con su Ingesta dentro."""
    limit = asyncio.Semaphore(AT_ONCE)

    async def one(case: dict[str, Any]) -> dict[str, Any]:
        async with limit:
            return await run_case(case, configs[registry.agent_for(case["kind"])], package)

    results = await asyncio.gather(*(one(c) for c in cases if offered(c["kind"], package)))
    layouts: dict[str, dict[str, int]] = {}
    for r in results:
        g = layouts.setdefault(r["layout"], {"cases": 0, "fields": 0, "right": 0})
        g["cases"] += 1
        g["fields"] += r["fields"]
        g["right"] += r["fields"] - len(r["wrong"])
    wrong = [w for r in results for w in r["wrong"].values()]
    return {
        "cases": len(results),
        "field_accuracy": round(_field_accuracy(results), 4),
        "layouts": layouts,
        "lost_in": {s: sum(w["step"] == s for w in wrong) for s in ("ingestion", "interpretation")},
        "results": results,
    }


def _invented(report: dict[str, Any]) -> set[str]:
    return {f"{r['id']}.{name}" for r in report["results"] for name, w in r["wrong"].items() if w["invented"]}


def compare(candidate: dict[str, Any], active: dict[str, Any]) -> dict[str, Any]:
    """Lee peor si acierta menos datos en algún formato o afirma un valor falso que la activa no afirmaba.

    Se mira formato a formato: mejorar con los correos no compensa empeorar con los escaneados.
    """
    before = active["layouts"]
    worse = [k for k, g in candidate["layouts"].items() if g["right"] < before[k]["right"]]
    invented = sorted(_invented(candidate) - _invented(active))
    return candidate | {
        "active": {k: g["right"] for k, g in before.items()},
        "worse": worse,
        "newly_invented": invented,
        "passed": not worse and not invented,
    }


def main() -> int:
    """Control de CI: la configuración inicial del registro, sin versión activa con la que comparar."""
    configs = {agent: agent_config(agent, {}) for agent in registry.READERS}
    report = asyncio.run(run_reading(configs, dataset()))
    broken = []
    for r in report["results"]:
        good = not r["wrong"] and r["kind_ok"] and r["format_ok"]
        print(f"{'OK   ' if good else 'FALLO'} {r['id']} {r['layout']:<16} {r['title']}")
        if not r["kind_ok"] or not r["format_ok"]:
            broken.append(r["id"])
            print("        no se reconoce el tipo o el formato")
        for name, w in r["wrong"].items():
            print(f"        {name}: se esperaba {w['expected']!r}, se obtuvo {w['got']!r} ({w['step']})")
    print()
    for name, g in report["layouts"].items():
        print(f"{name:<16} {g['right']}/{g['fields']} datos en {g['cases']} casos")
    invented = _invented(report)
    print(
        f"\nDatos {report['field_accuracy']:.0%} (mínimo {MIN_FIELD_ACCURACY:.0%}) | "
        f"Valores falsos {len(invented)} | Tipo o formato sin reconocer {len(broken)}"
    )
    # Los de un Ramo configurable no pueden diluir un fallo de los demás, ni al revés.
    alone = [
        _field_accuracy([r for r in report["results"] if is_line(r["kind"]) is own]) for own in (False, True)
    ]
    passed = min(report["field_accuracy"], *alone) >= MIN_FIELD_ACCURACY and not invented and not broken
    print("RESULTADO:", "APTO" if passed else "BLOQUEADO")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
