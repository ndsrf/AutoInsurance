"""Compara modelos en Langfuse con el Golden Dataset de lectura: `python -m aip.langfuse_compare perfecto inventor`.

Sube una copia de los casos, que son ficticios, y una ejecución por modelo. No aprueba nada: lo que deja pasar una
versión sigue siendo la evaluación de la plataforma.
"""

import argparse
import asyncio
import json
import secrets
import sys
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from . import config, langfuse, registry
from .evals.reading import AT_ONCE, _judge, dataset, pages_of
from .evals.runner import agent_config, case_package
from .llm import mock_models
from .llm.client import Attempt
from .llm.reading import interpret
from .rules.form import fields

NAME = "Lectura de documentos"
DEFAULT = [mock_models.PERFECT, "inventor", "descuidado"]


def parse_model(text: str) -> tuple[str, str]:
    """«inventor» es simulado; «ollama/qwen3.5:4b» o «anthropic/…» llevan su proveedor."""
    provider, _, model = text.rpartition("/")
    if not provider and model not in mock_models.MODELS:
        raise argparse.ArgumentTypeError(f"no existe «{model}»: usa {', '.join(mock_models.MODELS)}")
    return provider or "mock", model


def configs(model: tuple[str, str]) -> dict[str, Any]:
    """Cambia solo el de la Interpretación: con los demás pasos iguales, la diferencia es suya."""
    return {agent: agent_config(agent, {}, model) for agent in registry.READERS}


async def upload(c: httpx.AsyncClient, cases: list[dict[str, Any]]) -> str:
    """La copia de los casos. Repetirlo no los duplica."""
    about = {"name": NAME, "description": "Copia. El original está en backend/aip/evals/reading_dataset"}
    r = await c.post("/v2/datasets", json=about)
    r.raise_for_status()
    for case in cases:
        item = {
            "id": f"lectura-{case['id']}",
            "datasetName": NAME,
            "input": shown(case),
            "expectedOutput": case["expected"],
            "metadata": {"caso": case["id"], "titulo": case["title"], "formato": case["layout"]},
        }
        (await c.post("/dataset-items", json=item)).raise_for_status()
    return r.json()["id"]


def shown(case: dict[str, Any]) -> dict[str, str]:
    text = "\n\n".join(p.text for p in pages_of(case["file"]))
    return {"caso": case["title"], "documento": text}


async def run_item(
    c: httpx.AsyncClient, case: dict[str, Any], model: tuple[str, str], run: dict[str, str]
) -> dict[str, Any]:
    calls: list[tuple[datetime, Attempt]] = []

    async def note(a: Attempt) -> None:
        calls.append((datetime.now(UTC), a))

    start = datetime.now(UTC)
    cfg = configs(model)[registry.agent_for(case["kind"])]
    specs = fields(case["kind"], case_package(case, None))
    read, _ = await interpret(cfg, case["kind"], list(pages_of(case["file"])), trace=note, specs=specs)
    end = datetime.now(UTC)
    # El mismo juicio que la evaluación: no puede haber dos.
    wrong = {name: w for name, value in case["expected"].items() if (w := _judge(name, value, read))}
    got = {name: read.fields[name] for name in case["expected"]}
    # Lo que ningún control ha detenido: un valor que no es, dado por bueno.
    false = sum(got[name].value is not None and got[name].verified for name in wrong)
    trace, root = secrets.randbits(128) or 1, secrets.randbits(64) or 1
    common = run | {
        "langfuse.experiment.item.id": f"lectura-{case['id']}",
        "langfuse.experiment.item.root_observation_id": f"{root:016x}",
        "langfuse.trace.name": case["title"],
        "langfuse.environment": langfuse.origin(model[0]),
    }
    answer = {
        name: f.value if f.verified or f.value is None else f"{f.value} (sin verificar)"
        for name, f in got.items()
    }
    about = common | {
        "langfuse.observation.input": json.dumps(shown(case), ensure_ascii=False),
        "langfuse.observation.output": json.dumps(answer, ensure_ascii=False, default=str),
        "langfuse.experiment.item.expected_output": json.dumps(case["expected"], ensure_ascii=False),
    }
    langfuse.queue().on_end(langfuse.span(case["title"], trace, root, None, start, end, about))
    for at, a in calls:
        # Los casos son ficticios: aquí sí se puede enviar el texto.
        langfuse.queue().on_end(langfuse.generation(a, trace, root, at, common, text=bool(a.user)))
    right = 1 - len(wrong) / len(case["expected"])
    for name, value in {"aciertos": right, "falsos dados por buenos": false}.items():
        score = {
            "traceId": f"{trace:032x}",
            "observationId": f"{root:016x}",
            "name": name,
            "value": round(value, 4),
            "dataType": "NUMERIC",
            "environment": langfuse.origin(model[0]),
        }
        (await c.post("/scores", json=score)).raise_for_status()
    return {"fields": len(case["expected"]), "wrong": len(wrong), "false": false}


async def compare(models: list[tuple[str, str]]) -> None:
    mock_models.DELAY.set(0)
    # Los que lee el código dan igual con cualquier modelo.
    cases = [c for c in dataset() if c["format"] != "STANDARD"]
    now = datetime.now(ZoneInfo(config.TIMEZONE))
    async with langfuse.api() as c:
        dataset_id = await upload(c, cases)
        limit = asyncio.Semaphore(AT_ONCE)
        for model in models:
            name = f"{model[1]} · {now:%d/%m %H:%M:%S}"
            run = {
                "langfuse.experiment.id": secrets.token_hex(8),
                "langfuse.experiment.name": name,
                "langfuse.experiment.dataset.id": dataset_id,
                "langfuse.experiment.metadata.modelo": "/".join(model),
            }

            async def one(case: dict[str, Any], model=model, run=run) -> dict[str, Any]:
                async with limit:
                    return await run_item(c, case, model, run)

            done = await asyncio.gather(*(one(case) for case in cases))
            fields, wrong = sum(r["fields"] for r in done), sum(r["wrong"] for r in done)
            print(
                f"{model[1]:<20} {1 - wrong / fields:>4.0%} de {fields} datos, "
                f"{sum(r['false'] for r in done)} falsos dados por buenos"
            )
    if not langfuse.queue().force_flush():
        raise langfuse.Unavailable("Langfuse no ha recibido todas las trazas")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modelos", nargs="*", type=parse_model)
    models = parser.parse_args().modelos or [parse_model(m) for m in DEFAULT]
    if not langfuse.enabled():
        print("Langfuse está apagado: arráncalo con make langfuse", file=sys.stderr)
        return 1
    try:
        asyncio.run(compare(models))
    except (httpx.HTTPError, langfuse.Unavailable) as e:
        print(f"Langfuse no responde ({e}). Arráncalo con make langfuse", file=sys.stderr)
        return 1
    print(f"\nMíralo en http://localhost:3001, en Datasets, «{NAME}»")
    return 0


if __name__ == "__main__":
    sys.exit(main())
