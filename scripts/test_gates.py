"""Rompe cada regla a propósito y exige que su control falle por el motivo correcto.

Un control que nunca se ha visto fallar es solo una esperanza. Trabaja sobre una copia
temporal: no toca tus ficheros.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTEST = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"]
RUFF = ["ruff", "check", "--no-cache", "."]
EVAL = [sys.executable, "-m", "aip.evals.runner"]


@dataclass(frozen=True)
class Breach:
    rule: str
    path: str
    change: Callable[[str], str]
    command: list[str]
    symptom: str


def append(text: str) -> Callable[[str], str]:
    return lambda source: source + text


def swap(old: str, new: str) -> Callable[[str], str]:
    def change(source: str) -> str:
        if old not in source:
            raise SystemExit(f"La infracción ya no se puede aplicar: falta {old!r}")
        return source.replace(old, new, 1)

    return change


BREACHES = [
    Breach(
        "Las reglas no hacen E/S",
        "backend/aip/rules/claims.py",
        append("\nfrom ..db import Session  # noqa\n"),
        [*PYTEST, "tests/test_architecture.py"],
        "funciones puras",
    ),
    Breach(
        "El agente no decide",
        "backend/aip/llm/client.py",
        append("\nfrom ..rules import underwriting  # noqa\n"),
        [*PYTEST, "tests/test_architecture.py"],
        "solo propone datos",
    ),
    Breach(
        "Un workflow no abre conexiones",
        "backend/aip/workflows/claims.py",
        append("\nimport httpx  # noqa\n"),
        [*PYTEST, "tests/test_architecture.py"],
        "usa una activity",
    ),
    Breach(
        "Nada de eval sobre la salida del modelo",
        "backend/aip/llm/client.py",
        append("\n\ndef parse(text: str) -> object:\n    return eval(text)\n"),
        RUFF,
        "S307",
    ),
    Breach(
        "Cambiar un prompt sube su versión",
        "backend/aip/prompts/claims-agent.md",
        append("\nSé breve.\n"),
        [*PYTEST, "tests/test_docs.py"],
        "la versión sigue en 1",
    ),
    Breach(
        "Se usa el glosario",
        "openspec/specs/endorsements/spec.md",
        append("\nCada endoso se revisa.\n"),
        [*PYTEST, "tests/test_docs.py"],
        "está prohibido",
    ),
    Breach(
        "Una especificación apunta a una prueba real",
        "openspec/specs/claims/spec.md",
        swap("::test_claim_", "::test_inventado_"),
        [*PYTEST, "tests/test_docs.py"],
        "test_inventado_",
    ),
    Breach(
        "Una especificación nombra a personas que existen",
        "openspec/specs/claims/spec.md",
        swap("personas.md#claims_handler", "personas.md#perito"),
        [*PYTEST, "tests/test_docs.py"],
        "la persona «perito» no está",
    ),
    Breach(
        "Personas y especificaciones se enlazan en los dos sentidos",
        "docs/personas.md",
        swap("[Pagos](../openspec/specs/payouts/spec.md), ", ""),
        [*PYTEST, "tests/test_docs.py"],
        "le falta el enlace a payouts",
    ),
    Breach(
        "El manual solo cita comandos que existen",
        "docs/manual.md",
        append("\nEjecuta `./seguros inventado`.\n"),
        [*PYTEST, "tests/test_docs.py"],
        "./seguros inventado no existe",
    ),
    Breach(
        "Relajar umbrales no pasa el Golden Dataset",
        "backend/aip/registry.py",
        swap(
            '"min_confidence": 0.90,\n            "max_sum_auto": 3_000_000,\n            "max_premium_auto": 12_000,',
            '"min_confidence": 0.50,\n            "max_sum_auto": 9_000_000,\n            "max_premium_auto": 90_000,',
        ),
        EVAL,
        "BLOQUEADO",
    ),
    Breach(
        "Una cita inventada no cuenta",
        "backend/aip/llm/client.py",
        swap("if not cited:", "if False:"),
        [*PYTEST, "tests/test_agent.py"],
        "test_invented_figures_are_discarded",
    ),
    Breach(
        "4 ojos son dos personas",
        "backend/aip/rules/finance.py",
        swap(
            "def check_second_pair_of_eyes(",
            "def check_second_pair_of_eyes(*_):\n    return\n\n\ndef _unused(",
        ),
        [*PYTEST, "tests/test_rules.py", "tests/test_properties.py"],
        "FourEyesViolation",
    ),
    Breach(
        "El proveedor no ve nombres ni domicilios",
        "backend/aip/llm/client.py",
        swap("redactor.redact_pages(pages)", "[redactor.redact(p) for p in pages]"),
        [*PYTEST, "tests/test_agent.py", "tests/test_controls.py"],
        "test_agent_never_sees_personal_data",
    ),
    Breach(
        "Una alerta vista no se repite",
        "backend/aip/rules/alerts.py",
        swap("worse = condition.count >= 2 * max(state.notified_count, 1)", "worse = True"),
        [*PYTEST, "tests/test_alerts.py"],
        "assert not",
    ),
    Breach(
        "Subir un límite de la Compañía no pasa sus casos",
        "companias/compania-a/ramos/property/condiciones.yaml",
        swap("automatico_hasta: 3000000", "automatico_hasta: 9000000"),
        EVAL,
        "BLOQUEADO",
    ),
    Breach(
        "Ninguna Compañía quita un control del producto",
        "backend/aip/rules/company.py",
        swap('if fraud["level"] == "RED":', "if False:"),
        [*PYTEST, "tests/test_rulebook.py", "-k", "no_package_removes"],
        "test_no_package_removes_the_controls_of_the_product",
    ),
    Breach(
        "Quien escribe unas reglas no las aprueba",
        "backend/aip/services/gateway/rules.py",
        swap("if ident.sub in _authors(row):", "if False:"),
        [*PYTEST, "tests/test_rules_lifecycle.py"],
        "test_a_version_needs_its_evaluation_and_another_person",
    ),
    Breach(
        "Lo que propone la IA necesita su cita en el manual",
        "backend/aip/llm/manual.py",
        swap("or not contains_quote(pages[page - 1], quote)", ""),
        [*PYTEST, "tests/test_rules_lifecycle.py"],
        "test_a_proposal_without_support_is_discarded_or_flagged",
    ),
    Breach(
        "Un criterio de un ramo necesita su caso",
        "companias/compania-a/ramos/ciber/criterios.yaml",
        append(
            "\n- id: pocas-copias\n  si:\n    - copias = semanales\n  entonces: revisar\n  motivo: Copias semanales\n"
        ),
        EVAL,
        "BLOQUEADO",
    ),
    Breach(
        "Ningún ramo quita un control del producto",
        "backend/aip/rules/company.py",
        swap('if fraud["level"] == "RED":', "if False:"),
        [*PYTEST, "tests/test_lines.py", "-k", "no_line_removes"],
        "test_no_line_removes_the_controls_of_the_product",
    ),
    Breach(
        "Un siniestro sin un documento exigido no se paga solo",
        "backend/aip/rules/company.py",
        swap("if type_ not in have", "if False"),
        [*PYTEST, "tests/test_lines.py", "-k", "without_a_required_document"],
        "test_a_claim_without_a_required_document_needs_a_person",
    ),
]


def run(tree: Path, command: list[str]) -> tuple[int, str]:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run(command, cwd=tree / "backend", env=env, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def copy(target: Path) -> Path:
    ignore = shutil.ignore_patterns("node_modules", ".next", ".git", "__pycache__", "data", ".hypothesis")
    shutil.copytree(ROOT, target, ignore=ignore)
    return target


def attempt(breach: Breach, folder: Path) -> str | None:
    tree = copy(folder)
    path = tree / breach.path
    path.write_text(breach.change(path.read_text(encoding="utf-8")), encoding="utf-8")
    code, output = run(tree, breach.command)
    if code == 0:
        return "el control siguió en verde"
    if breach.symptom not in output:
        return f"falló por otro motivo: {output[-600:]}"
    return None


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        clean = copy(Path(tmp) / "sin-cambios")
        for command in {tuple(b.command) for b in BREACHES}:
            code, output = run(clean, list(command))
            if code:
                print(f"Sin infracción ya falla {' '.join(command)}\n{output[-1500:]}")
                return 1
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(attempt, b, Path(tmp) / str(i)) for i, b in enumerate(BREACHES)]
            results = [j.result() for j in jobs]
    for breach, problem in zip(BREACHES, results, strict=True):
        print(f"{'FALLO' if problem else 'OK   '} {breach.rule}" + (f": {problem}" if problem else ""))
    caught = results.count(None)
    print(f"\n{caught} de {len(BREACHES)} infracciones detectadas")
    return 0 if caught == len(BREACHES) else 1


if __name__ == "__main__":
    sys.exit(main())
