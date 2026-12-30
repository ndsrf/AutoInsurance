"""Datos de salud: cómo se guardan y a quién se envían."""

import json

import pytest
from sqlalchemy import select, text
from test_model_support import Database

from aip import config
from aip.db import Case
from aip.llm import client

DATA = {"extraction": {"fields": {"antecedentes": {"value": "Diabetes"}}, "reading": {"format": "SCANNED"}}}


def test_case_data_is_stored_encrypted_and_still_filterable_by_format(monkeypatch):
    monkeypatch.setattr(config, "DATA_KEY", "clave-de-prueba")
    db = Database()
    db.seed(Case(id="SOL-1", kind="LIFE", namespace="n", channel="EMAIL", broker_id="B", data=DATA))
    with db.engine.connect() as c:
        stored = c.execute(text("SELECT data FROM core.cases")).scalar()
    assert "Diabetes" not in stored and json.loads(stored)["extraction"] == {"reading": {"format": "SCANNED"}}
    (case,) = db.rows(select(Case))
    assert case.data == DATA
    path = Case.data["extraction"]["reading"]["format"].as_string()
    assert db.rows(select(Case.id).where(path == "SCANNED")) == ["SOL-1"]


CHAIN = [("anthropic", "a"), ("openai", "b")]


def test_health_data_only_reaches_authorised_providers(monkeypatch):
    monkeypatch.setattr(config, "HEALTH_PROVIDERS", frozenset({"anthropic"}))
    assert client.allowed_for("PROPERTY", "Nave industrial", CHAIN) == CHAIN
    assert client.allowed_for("LIFE", "", CHAIN) == CHAIN[:1]
    assert client.allowed_for("CLASSIFICATION", "Cuestionario médico", CHAIN) == CHAIN[:1]
    with pytest.raises(client.ProviderError):
        client.allowed_for("LIFE", "", CHAIN[1:])
