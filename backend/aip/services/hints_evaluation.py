"""Qué cambia en la lectura unas Indicaciones de lectura nuevas: con ellas y sin ellas, en los Golden Datasets (ADR 017)."""

import json
from collections.abc import Sequence
from typing import Any

from ..contracts import AgentConfig, ReadFormat
from ..evals import reading
from ..evals.runner import DATASET, decides, run_case
from ..llm.client import simulated
from ..registry import agent_for
from ..rulebook import Package, hint_changes, kind_of, with_hints_of
from ..rules.form import fields

# El lector simulado busca los otros nombres de un dato, pero no entiende una explicación.
READ_BY_MOCK = {"tambien_aparece_como"}


def reads_mocked(cfg: AgentConfig) -> bool:
    """Si alguno de los dos pasos es simulado: con uno basta para que no se haya probado."""
    return any(simulated(c) for c in (cfg, cfg.ingestion) if c)


def untested(package: Package, line: str, name: str, parts: Sequence[str], mocked: bool) -> list[str]:
    """Lo escrito en `parts` que el lector en uso no tiene en cuenta. Quitar una indicación no deja nada sin probar."""
    if not mocked or not parts:
        return []
    found = package.section(line).readable()[name]
    return [k for k in parts if getattr(found, k) and k not in READ_BY_MOCK]


def readers(agents: dict[str, AgentConfig], kinds: Sequence[str]) -> dict[str, str]:
    """Con qué versiones se lee cada tipo."""
    mine = [agents[agent_for(k)] for k in kinds]
    return {c.agent_id: c.version for a in mine for c in (a, a.ingestion) if c}


def _wrong(result: dict[str, Any]) -> dict[str, Any]:
    needless = {"needless": {"expected": [], "got": result["needless"]}} if result["needless"] else {}
    return {k: w for k, w in result["wrong_fields"].items() if k not in ("ask", "look")} | needless


async def evaluate_hints(
    active: Package, draft: Package, agents: dict[str, AgentConfig], saved: Sequence[dict[str, Any]]
) -> dict[str, Any] | None:
    """None si no cambia ninguna. Compara el borrador consigo mismo, con las indicaciones que rigen."""
    changed = hint_changes(active, draft)
    if not changed:
        return None
    before, kinds = with_hints_of(draft, active), [kind_of(x) for x in changed]
    asked = {k: {s.name for s in fields(k, draft)} for k in kinds}

    def mine(case: dict[str, Any], expected: dict[str, Any]) -> dict[str, Any]:
        """Un documento puede traer datos que esta Compañía no pide."""
        return {k: v for k, v in expected.items() if k in asked[case["kind"]]}

    to_read = [c | {"expected": mine(c, c["expected"])} for c in reading.dataset() if c["kind"] in kinds]
    source = [*json.loads(DATASET.read_text(encoding="utf-8")), *saved]
    to_decide = [c for c in source if c["kind"] in kinds and decides(c, draft)]
    report: dict[str, Any] = {"cases": 0, "layouts": {}, "active": {}, "worse": [], "newly_invented": []}
    if to_read:
        now, was = [await reading.run_reading(agents, to_read, p) for p in (draft, before)]
        compared = reading.compare(now, was)
        report = {k: compared[k] for k in report}

    regressions = []
    for case in to_decide:
        cfg = agents[agent_for(case["kind"])]
        now, was = [_wrong(await run_case(case, cfg, p)) for p in (draft, before)]
        regressions += [
            {"case": case["id"], "title": case["title"], "field": name, **w}
            for name, w in now.items()
            if name not in was
        ]

    def measured(kind: str, name: str) -> int:
        """Documentos leídos con IA que traen ese dato. Un Formato conocido no pasa por ella."""
        read = [c for c in to_read if c["kind"] == kind and c["format"] != ReadFormat.STANDARD]
        return sum(c["expected"].get(name) is not None for c in read) + sum(
            c["expected"]["fields"].get(name) is not None for c in to_decide if c["kind"] == kind
        )

    found = []
    for line, names in changed.items():
        now_told = draft.section(line).readable()
        for name, parts in names.items():
            told = any(getattr(now_told[name], k) for k in parts)
            count = measured(kind_of(line), name)
            found.append(
                {
                    "section": line,
                    "field": name,
                    "label": now_told[name].etiqueta,
                    "parts": parts,
                    "cases": count,
                    "unmeasured": told and not count,
                    "untested": untested(
                        draft, line, name, parts, reads_mocked(agents[agent_for(kind_of(line))])
                    ),
                }
            )
    return report | {
        "fields": found,
        "decision_cases": len(to_decide),
        "regressions": regressions,
        "readers": readers(agents, kinds),
        "passed": not report["worse"]
        and not report["newly_invented"]
        and not regressions
        and not any(f["unmeasured"] for f in found),
    }


def hints_blocker(report: dict[str, Any] | None) -> str | None:
    """Lo que la evaluación no ha podido probar no se aprueba."""
    fields_ = (report or {}).get("fields", [])
    if missing := [f["label"] for f in fields_ if f["unmeasured"]]:
        return (
            f"Bloqueado: ningún caso del Golden Dataset trae {', '.join(missing)}, "
            "así que nadie ha probado sus indicaciones de lectura"
        )
    if ignored := [f["label"] for f in fields_ if f["untested"]]:
        return (
            f"Bloqueado: el lector simulado no lee las indicaciones de {', '.join(ignored)}. "
            "Evalúa con un modelo real, local o de un proveedor (MOCK_LLM=false)"
        )
    return None
