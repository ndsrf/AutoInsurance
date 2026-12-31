"""Los agentes de apoyo (Comprobación, Privacidad, Correo, Encaje, Ofertas, Preguntas y Aprendizaje): su examen y cómo se cambia el modelo de cada uno (ADR 020)."""

import pytest
from fastapi import HTTPException
from test_steps import CREATOR, PROPERTY, db, draft, evaluate, promote  # noqa: F401

from aip import registry
from aip.activities import core
from aip.evals import language
from aip.evals.runner import agent_config
from aip.llm import mock_models
from aip.services.gateway import governance

AGENTS = (
    registry.VERIFICATION,
    registry.PRIVACY,
    registry.MAIL,
    registry.MATCHING,
    registry.OFFER,
    registry.QUESTIONS,
    registry.LEARNING,
)


@pytest.mark.parametrize("agent", AGENTS)
async def test_the_initial_version_passes_its_dataset(agent):
    report = await language.run_language(agent_config(agent, {}))
    assert report["passed"], [r for r in report["results"] if not r["ok"]]
    ids = [c["id"] for c in language.dataset(agent)]
    assert len(set(ids)) == len(ids)


@pytest.mark.parametrize("agent", AGENTS)
@pytest.mark.parametrize("model", ["inventor", "descuidado"])
async def test_a_flawed_model_does_not_pass(agent, model):
    report = await language.run_language(agent_config(agent, {}, ("mock", model)))
    assert not report["passed"]


@pytest.mark.parametrize("agent", AGENTS)
async def test_what_the_inventor_gets_wrong_is_never_made_up_for(agent):
    """Un visto bueno falso, un dato a la vista o un texto cortado bloquean aunque se acierte todo lo demás."""
    report = await language.run_language(agent_config(agent, {}, ("mock", "inventor")))
    # Lo que se inventan estos dos no está en el correo ni en el expediente, y el código no lo acepta.
    if agent in (registry.MAIL, registry.QUESTIONS):
        assert not report["critical"]
    else:
        assert report["critical"]


@pytest.mark.parametrize("agent", AGENTS)
async def test_each_one_is_promoted_on_its_own(agent, db):  # noqa: F811
    await draft(db, agent)
    report = await evaluate(db, agent)
    assert report["passed"] and report["kind"] == "language" and report["results"]
    assert ("reading" in report) == (agent in registry.READING_HELPERS)
    assert (await promote(db, agent))["status"] == "active"
    reader = await core.load_agent_config(PROPERTY)
    versions = {c.agent_id: c.version for c in (reader, *reader.helpers)}
    assert versions[PROPERTY] == "v1" and versions.get(agent, "v2") == "v2"


async def test_a_worse_one_is_not_promoted(db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(governance.config, "MODEL_PLAYGROUND", True)
    token = mock_models.DELAY.set(0)
    try:
        await draft(db, registry.PRIVACY, provider="mock", model="inventor")
        report = await evaluate(db, registry.PRIVACY)
    finally:
        mock_models.DELAY.reset(token)
    assert not report["passed"] and "Datos personales" in report["worse"]
    with pytest.raises(HTTPException):
        await promote(db, registry.PRIVACY)


async def test_changing_a_helper_makes_the_evaluation_of_its_users_old(db):  # noqa: F811
    for agent in (PROPERTY, registry.VERIFICATION):
        await draft(db, agent)
        assert (await evaluate(db, agent))["passed"]
    await promote(db, registry.VERIFICATION)
    with pytest.raises(HTTPException, match="verification-agent"):
        await promote(db, PROPERTY)


async def test_the_portal_says_who_may_see_personal_data(monkeypatch):
    monkeypatch.setattr(governance.config, "PII_PROVIDERS", frozenset({"anthropic", "openai"}))
    monkeypatch.setattr(governance.config, "HEALTH_PROVIDERS", frozenset({"anthropic"}))
    assert (await governance.runtime(CREATOR))["privacy_providers"] == ["anthropic"]
