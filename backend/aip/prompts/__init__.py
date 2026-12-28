"""Prompts versionados: ficheros Markdown con cabecera `id` y `version`.

Cambiar el texto obliga a subir la versión: `prompts.lock.json` guarda la huella de cada una.
Tras editar un prompt, sube `version` y ejecuta `python -m aip.prompts`.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

FOLDER = Path(__file__).parent
LOCK = FOLDER / "prompts.lock.json"


@dataclass(frozen=True)
class Prompt:
    id: str
    version: int
    text: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


def read(prompt_id: str) -> Prompt:
    _, header, body = (FOLDER / f"{prompt_id}.md").read_text(encoding="utf-8").split("---\n", 2)
    meta = dict(line.split(": ", 1) for line in header.splitlines())
    if meta["id"] != prompt_id:
        raise ValueError(f"{prompt_id}.md declara el id {meta['id']}")
    return Prompt(prompt_id, int(meta["version"]), body.strip())


def load(prompt_id: str) -> tuple[str, str]:
    """Versión y texto completo, con las normas comunes ya incluidas."""
    prompt, guard = read(prompt_id), read("guardrails")
    version = f"p-{prompt.version}.{guard.version}"
    return version, prompt.text.replace("{{guardrails}}", guard.text)


def unversioned_changes(lock: dict[str, dict[str, str]]) -> list[str]:
    """Prompts cuyo texto cambió sin subir de versión."""
    problems = []
    for path in sorted(FOLDER.glob("*.md")):
        p = read(path.stem)
        known = lock.get(p.id, {})
        if known.get(str(p.version), p.sha256) != p.sha256:
            problems.append(f"{path.name}: el texto cambió y la versión sigue en {p.version}. Súbela.")
    return problems


def updated_lock(lock: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    prompts = [read(path.stem) for path in sorted(FOLDER.glob("*.md"))]
    return {p.id: {**lock.get(p.id, {}), str(p.version): p.sha256} for p in prompts}


def read_lock() -> dict[str, dict[str, str]]:
    return json.loads(LOCK.read_text())
