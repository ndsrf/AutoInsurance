"""Huella del código y de los prompts en marcha, para saber con qué se hizo cada llamada."""

import hashlib
from pathlib import Path

ROOT = Path(__file__).parent


def _digest() -> str:
    digest = hashlib.sha256()
    for path in sorted([*ROOT.rglob("*.py"), *ROOT.rglob("prompts/*.md")]):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()[:12]


CODE_VERSION = _digest()
