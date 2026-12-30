"""Reconoce nombres de personas y empresas con un modelo pequeño que corre aquí: nada sale de la máquina."""

import re
from functools import cache, lru_cache
from typing import Any

from .. import config

LABELS = {"PER", "ORG"}


@cache
def _model() -> Any:
    if not config.PII_MODEL:
        return None
    import spacy

    # Si falta, falla: seguir sin él enviaría nombres al proveedor sin que nadie lo supiera.
    return spacy.load(config.PII_MODEL, exclude=["parser", "lemmatizer", "morphologizer", "attribute_ruler"])


CAPITALS = re.compile(r"\b[A-ZÁÉÍÓÚÑ]{2,}\b")
SHOUTED = re.compile(r"\b[A-ZÁÉÍÓÚÑ]{2,}[ \t]+[A-ZÁÉÍÓÚÑ]{2,}\b")
NOT_A_NAME = re.compile(r"[\d_\[\]]|\bEUR\b")


def names(text: str) -> list[str]:
    """Nombres de al menos dos palabras, tal como están escritos en `text`.

    Con una sola palabra el modelo confunde materiales o diagnósticos con personas."""
    return list(_names(text)) if _model() else []


@lru_cache(maxsize=512)
def _names(text: str) -> tuple[str, ...]:
    readings = [text]
    # A un formulario en mayúsculas no le encuentra nombres: se repite con la inicial en mayúscula.
    if SHOUTED.search(text):
        readings.append(CAPITALS.sub(lambda m: m.group().capitalize(), text))
    found = []
    for reading in readings:
        for e in _model()(reading).ents:
            if e.label_ not in LABELS:
                continue
            # Un nombre no salta de renglón.
            for part in re.split(r"[\n|:]", text[e.start_char : e.end_char]):
                if len(part.split()) >= 2 and not NOT_A_NAME.search(part):
                    found.append(part.strip())
    return tuple(found)
