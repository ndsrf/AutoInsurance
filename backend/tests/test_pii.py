"""Qué datos personales se escapan al proveedor. Los textos son ficticios y van sin rótulos."""

import json
from pathlib import Path

from aip.llm.redaction import Redactor

DATASET = json.loads((Path(__file__).parents[1] / "aip/evals/pii_dataset.json").read_text())
# Lo que hoy se escapa. Solo puede menguar: si el detector mejora, quita la línea.
KNOWN_MISSES = {"Ferretería Ibáñez"}


def leaked() -> set[str]:
    missed = set()
    for case in DATASET:
        safe = Redactor().redact_pages([case["text"]])[0]
        for value in case["personal"]:
            words = [w for w in value.split() if len(w) > 4 and w[0].isupper()]
            if value in safe or any(w in safe for w in words):
                missed.add(value)
    return missed


def test_personal_data_without_a_label_stays_at_home():
    assert leaked() == KNOWN_MISSES


def test_what_is_hidden_can_be_restored():
    for case in DATASET:
        redactor = Redactor()
        assert redactor.restore(redactor.redact_pages([case["text"]])[0]) == case["text"]
