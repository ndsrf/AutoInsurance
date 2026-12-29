"""Reconoce nombres de personas y empresas con un modelo pequeño que corre aquí: nada sale de la máquina."""

import re
from functools import cache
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


def names(text: str) -> list[str]:
    """Los nombres tal como están escritos en `text`."""
    model = _model()
    if not model:
        return []
    # A un formulario en mayúsculas no le encuentra nombres: se repite con la inicial en mayúscula.
    readings = {text, CAPITALS.sub(lambda m: m.group().capitalize(), text)}
    return [text[e.start_char : e.end_char] for r in readings for e in model(r).ents if e.label_ in LABELS]
