"""Privacidad: qué datos personales se escapan, quién puede verlos sin ocultar y qué se guarda (ADR 020)."""

import pytest

from aip import config, registry
from aip.evals import language
from aip.evals.runner import agent_config
from aip.llm import client, privacy
from aip.llm.redaction import Redactor

CFG = agent_config(registry.PRIVACY, {})
READER = agent_config("claims-agent", {})
# Lo que el detector local no ve por sí solo. Solo puede menguar: si mejora, quita la línea.
MISSED_WITHOUT_AI = {
    "P07": "una empresa sin su forma jurídica", "P17": "un nombre en minúsculas", "P21": "un pasaporte",
    "P22": "una matrícula", "P25": "un usuario de una red", "P26": "una calle sin la palabra «calle»",
}  # fmt: skip


def missed(cases: list[dict], safe: dict[str, str]) -> set[str]:
    return {
        c["id"]
        for c in cases
        for value in c["personal"]
        if value in safe[c["id"]]
        or any(len(w) > 4 and w[0].isupper() and w in safe[c["id"]] for w in value.split())
    }


def test_what_the_local_detector_misses_is_known():
    cases = language.dataset(registry.PRIVACY)
    safe = {c["id"]: Redactor().redact_pages([c["text"]])[0] for c in cases}
    assert missed(cases, safe) == set(MISSED_WITHOUT_AI)


async def test_the_agent_hides_what_the_detector_misses():
    report = await language.run_language(CFG)
    assert report["passed"] and not report["critical"]


def test_what_is_hidden_can_be_restored():
    for case in language.dataset(registry.PRIVACY):
        redactor = Redactor()
        assert redactor.restore(redactor.redact_pages([case["text"]])[0]) == case["text"]


@pytest.fixture
def real(monkeypatch):
    """Proveedores de verdad, que contestan lo que diría la IA simulada. Anota quién recibe cada paso."""
    asked: list[tuple[str, client.Step]] = []

    def provider(name):
        async def call(model, kind, system, user, material, step):
            asked.append((name, step))
            return client.RawAnswer(step.mock(kind, material), name, model, 1, 1, 0)

        return call

    monkeypatch.setattr(config, "MOCK_LLM", False)
    for name in ("anthropic", "openai", "ollama"):
        monkeypatch.setitem(client.PROVIDERS, name, provider(name))
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "a")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "b")
    monkeypatch.setattr(config, "OLLAMA_URL", "http://ollama")
    monkeypatch.setattr(config, "HEALTH_PROVIDERS", frozenset({"anthropic"}))
    monkeypatch.setattr(config, "PII_PROVIDERS", frozenset())
    return asked


async def hide(text: str, cfg=CFG, trace=None):
    redactor = Redactor()
    return await privacy.hide(cfg, redactor, redactor.redact_pages([text]), trace=trace)


async def test_only_an_authorised_provider_sees_the_text_before_hiding(real, monkeypatch):
    text = "Seguro a nombre de lucía vega marín."
    (safe,), health = await hide(text)
    # Sin autorización no se envía, y como nadie ha mirado si habla de salud, se trata como si lo hiciera.
    assert real == [] and "lucía" in safe and health is None
    monkeypatch.setattr(config, "PII_PROVIDERS", frozenset({"openai"}))
    assert privacy.authorised(CFG.model_copy(update={"provider": "openai"})) is None  # le falta la de salud
    monkeypatch.setattr(config, "PII_PROVIDERS", frozenset({"anthropic"}))
    (safe,), health = await hide(text)
    assert real == [("anthropic", client.HIDE)] and "lucía" not in safe and health is False


async def test_a_local_model_needs_no_authorisation(real):
    local = CFG.model_copy(update={"provider": "ollama", "model": "qwen3.5:4b"})
    (safe,), _ = await hide("Seguro a nombre de lucía vega marín.", local)
    assert real == [("ollama", client.HIDE)] and "lucía" not in safe


async def test_each_agent_uses_its_own_provider(real, monkeypatch):
    """Una Compañía puede ocultar los datos en su máquina y leer el documento en la nube."""
    monkeypatch.setattr(config, "HEALTH_PROVIDERS", frozenset({"anthropic", "openai"}))
    cfg = READER.model_copy(
        update={
            "privacy": READER.privacy.model_copy(update={"provider": "ollama", "model": "local"}),
            "verification": READER.verification.model_copy(update={"provider": "openai", "model": "otro"}),
        }
    )
    await client.extract(cfg, "CLAIM", ["Hubo un incendio el 14/12/2026. La factura F-2026-1 es de 850 EUR."])
    assert real == [
        ("ollama", client.HIDE),
        ("anthropic", client.INGEST),
        ("anthropic", client.INTERPRET),
        ("openai", client.CHECK),
    ]


async def test_if_it_fails_nothing_goes_on(real, monkeypatch):
    async def down(*_):
        raise client.ProviderError("caído")

    monkeypatch.setitem(client.PROVIDERS, "ollama", down)
    cfg = READER.model_copy(update={"privacy": CFG.model_copy(update={"provider": "ollama", "model": "x"})})
    with pytest.raises(client.ProviderError):
        await client.extract(cfg, "CLAIM", ["Lo comunica lucía vega marín."])
    assert real == []


async def test_its_text_is_not_kept_in_the_trace():
    attempts: list[client.Attempt] = []

    async def record(a: client.Attempt) -> None:
        attempts.append(a)

    await hide("Seguro a nombre de lucía vega marín.", trace=record)
    (a,) = attempts
    assert a.user == "" and a.response is None and a.tokens_in and "lucía" not in repr(a)
    with pytest.raises(client.ProviderError, match="no se guarda"):
        await client.repeat({"provider": "ollama", "model": "m", "params": {}, "user": "", "system": ""})


async def test_health_data_said_in_any_words_is_recognised():
    for text in ("Tiene diabetes tipo 2.", "The insured suffers from asthma."):
        assert (await hide(text))[1] is True
    assert (await hide("Nave industrial de 900 m2 con cubierta de teja."))[1] is False


def test_only_what_is_in_the_text_is_hidden():
    redactor = Redactor()
    redactor.add("NOMBRE", "lucía vega")
    assert redactor.redact("Lo firma lucía\nvega.") == "Lo firma [[NOMBRE_1]]."
