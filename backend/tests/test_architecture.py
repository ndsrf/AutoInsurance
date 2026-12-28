"""Fronteras entre módulos. Cada error explica la regla y dónde está razonada."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
AIP = ROOT / "backend" / "aip"

# módulo -> (paquetes de `aip` que no puede importar, por qué)
FORBIDDEN = {
    "rules": (
        {"activities", "services", "workflows", "db", "storage", "security"},
        "Las reglas son funciones puras: reciben datos y devuelven una decisión (ADR 001).",
    ),
    "llm": (
        {"rules", "activities", "services", "workflows", "db", "storage"},
        "El agente solo propone datos: no decide, no guarda y no llama a sistemas internos (ADR 001).",
    ),
    "workflows": (
        {"services", "db", "storage"},
        "Un workflow debe ser determinista: la E/S va en activities (ADR 002).",
    ),
    "services": (
        {"workflows"},
        "Los servicios arrancan workflows por nombre, a través de Temporal (ADR 002).",
    ),
}
# Librerías de red: solo donde se hace E/S de forma deliberada.
NETWORK = {"httpx", "requests", "urllib", "socket", "anthropic", "openai", "sqlalchemy", "minio"}


def imports(path: Path) -> set[tuple[int, str]]:
    """Nombres absolutos importados, con su línea."""
    package = path.relative_to(AIP.parent).with_suffix("").parts[:-1]
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {(node.lineno, a.name) for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = ".".join(package[: len(package) - node.level + 1]) if node.level else ""
            module = ".".join(x for x in (base, node.module) if x)
            found |= {(node.lineno, f"{module}.{a.name}") for a in node.names}
    return found


@pytest.mark.parametrize("package", FORBIDDEN)
def test_module_boundaries(package):
    banned, reason = FORBIDDEN[package]
    problems = [
        f"{path.relative_to(ROOT)}:{line} importa {name}"
        for path in sorted((AIP / package).rglob("*.py"))
        for line, name in imports(path)
        if name.startswith("aip.") and name.split(".")[1] in banned
    ]
    assert not problems, f"{reason}\n" + "\n".join(problems)


@pytest.mark.parametrize("package", ["rules", "workflows"])
def test_no_direct_io(package):
    problems = [
        f"{path.relative_to(ROOT)}:{line} importa {name}"
        for path in sorted((AIP / package).rglob("*.py"))
        for line, name in imports(path)
        if name.split(".")[0] in NETWORK
    ]
    assert not problems, "Sin red ni base de datos aquí: usa una activity (ADR 002).\n" + "\n".join(problems)
