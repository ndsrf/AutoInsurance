"""El hook de edición protege lo que define qué es «correcto»."""

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
HOOK = ROOT / ".agents/hooks/pre-tool-guard.sh"


def run(path: str, **env: str) -> int:
    payload = json.dumps({"tool_input": {"file_path": path}})
    return subprocess.run(
        ["bash", str(HOOK)],
        input=payload,
        text=True,
        capture_output=True,
        cwd=ROOT,
        env={**os.environ, **env},
    ).returncode


@pytest.mark.parametrize(
    "path",
    [
        "backend/aip/evals/golden_dataset.json",
        "backend/aip/rules/../evals/golden_dataset.json",
        str(ROOT / "scripts/test_gates.py"),
        "backend/tests/test_architecture.py",
        ".agents/skills/grilling/SKILL.md",
        "openspec/specs/inventada/spec.md",
    ],
)
def test_blocks(path):
    assert run(path) == 2


@pytest.mark.parametrize(
    "path", ["backend/aip/rules/claims.py", "openspec/specs/claims/spec.md", "README.md"]
)
def test_allows(path):
    assert run(path) == 0


def test_a_person_can_authorise_the_edit():
    assert run("backend/aip/evals/golden_dataset.json", ALLOW_HARNESS_EDIT="1") == 0
