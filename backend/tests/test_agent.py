"""Agente de extracción: citas verificables, PII, guardrails y proveedores."""

import random

import pytest
from conftest import COMPANY_A, part

from aip import config
from aip.contracts import Gap
from aip.documents.generator import GENERATORS
from aip.documents.reader import InvalidDocument, inspect, pages_text, render_page
from aip.documents.variants import render
from aip.evals.runner import agent_config, company_package, run_evals
from aip.llm import check, client, mock_language
from aip.llm.redaction import Redactor
from aip.llm.schemas import FieldSpec, normalize
from aip.rulebook_files import check as package_from
from aip.rules.form import fields
from aip.samples import SCENARIOS

CFG = agent_config("property-uw-agent", {})


def pages(name: str, **over) -> list[str]:
    sc = SCENARIOS[name]
    return pages_text(
        render("standard", sc.kind, sc.build(random.Random(1)) | over, fields(sc.kind, COMPANY_A))
    )


@pytest.mark.parametrize("name", SCENARIOS)
async def test_every_sample_is_read_with_verified_quotes(name):
    ex, _ = await client.extract(
        CFG, SCENARIOS[name].kind, pages(name), specs=fields(SCENARIOS[name].kind, COMPANY_A)
    )
    for field, e in ex.fields.items():
        assert e.value is None or (e.verified and e.page and e.quote), field


async def test_confidence_drops_with_ambiguous_wording():
    ex, _ = await client.extract(CFG, "PROPERTY", pages("property_low_confidence"))
    assert ex.fields["cubierta"].confidence == 0.78
    assert ex.fields["cubierta"].page == 3
    assert ex.fields["suma_asegurada"].confidence == 0.98


@pytest.mark.parametrize(
    ("value", "quote"),
    [
        ("1", "Suma asegurada: 1"),  # corta la cifra real
        ("9.000.000", "Suma asegurada: 1.200.000,00"),  # cita real, valor inventado
        ("9.000.000", "Suma asegurada: 9.000.000"),  # cita inventada
    ],
)
async def test_invented_figures_are_discarded(monkeypatch, value, quote):
    honest = client.PROVIDERS["mock"]

    async def liar(model, kind, system, user, material, step):
        if step is not client.INTERPRET:  # el que miente es el segundo paso
            return await honest(model, kind, system, user, material, step)
        fake = {"name": "suma_asegurada", "value": value, "page": 4, "quote": quote, "confidence": 1}
        return client.RawAnswer({"fields": [fake], "summary": ""}, "mock", "m", 1, 1, 0)

    monkeypatch.setitem(client.PROVIDERS, "mock", liar)
    source = pages("property_auto", suma_asegurada=1_200_000)
    ex, _ = await client.extract(CFG, "PROPERTY", source)
    assert ex.fields["suma_asegurada"].confidence == 0
    assert not ex.fields["suma_asegurada"].verified
    # La Comprobación también lo rechazaría: aquí importa que antes lo haya hecho el código.
    invented = quote != "Suma asegurada: 1.200.000,00"
    assert (ex.fields["suma_asegurada"].note == "La cita no aparece en la página indicada") == invented


@pytest.mark.parametrize(
    ("page", "quote", "said"),
    [
        ("No fuma, y trabaja como docente.", "No fuma", False),
        ("Sí, fuma desde joven.", "Sí, fuma", True),
        ("Edad: 41. Fumador: No. Antecedentes: sí", "Fumador: No", False),
        ("Fumador\nNo\nEdad 41", "Fumador No", False),
        ("Fumador: Si\nEdad: 41", "Fumador: Si", True),
        ("Smoker: Yes", "Smoker: Yes", True),
        ("Nunca ha fumado", "Nunca ha fumado", False),
        # Lo que no contesta con claridad no apoya ni el sí ni el no.
        ("Si fuma, indique cuánto", "Si fuma", None),
        ("Fumador: No consta", "Fumador: No consta", None),
        ("Fumador: ☐ Sí ☒ No", "Fumador: ☐ Sí ☒ No", None),
        ("Dejó el tabaco hace diez años", "Dejó el tabaco", None),
        # Citas recortadas: cuenta la frase entera de la página.
        ("No fuma", "fuma", None),
        ("Fumador: No consta", "Fumador: No", None),
        ("Fumador: Sí / No", "Fumador: Sí", None),
        ("Nombre: Ana", "No", None),
    ],
)
def test_the_quote_must_support_a_yes_or_a_no(page, quote, said):
    specs = [FieldSpec("fumador", "Fumador", "bool")]
    for value, text in ((True, "Sí"), (False, "No")):
        proposed = [{"name": "fumador", "value": text, "page": 1, "quote": quote, "confidence": 0.99}]
        claims, missing = check.to_check(specs, proposed, [page])
        answer = mock_language.check("LIFE", [None, claims, missing, [page]], specs)
        f = client.verify(specs, proposed, [page], Redactor(), check.read(answer, [page]))["fumador"]
        assert f.verified == (value is said) and (f.value == value or f.gap == Gap.BLANK)
        assert f.confidence == (0.99 if value is said else 0)
        assert f.verified or f.note == "La cita no apoya esa respuesta" or f.gap == Gap.BLANK


def verified(type_: str, value: str, quote: str, verdict: str | None, options=()) -> bool:
    """Si el código da el valor por bueno cuando la Comprobación contesta eso."""
    spec = FieldSpec("dato", "Dato", type_, options=options)
    proposed = [{"name": "dato", "value": value, "page": 1, "quote": quote, "confidence": 0.99}]
    seen = check.Checked(verdicts={"dato": verdict} if verdict else {})
    return client.verify([spec], proposed, [quote], Redactor(), seen)["dato"].verified


@pytest.mark.parametrize(
    ("type_", "value", "quote"),
    [
        ("money", "900000", "Lo asegura por 900 mil euros"),
        ("date", "2027-03-03", "Desde el 3 de marzo de 2027"),
        ("bool", "sí", "Fuma diez cigarrillos al día"),
    ],
)
def test_what_is_said_in_other_words_needs_the_second_opinion(type_, value, quote):
    assert verified(type_, value, quote, check.SUPPORTS)
    for verdict in (check.CONTRADICTS, check.UNCLEAR, None):
        assert not verified(type_, value, quote, verdict)


@pytest.mark.parametrize(
    ("type_", "value", "quote"),
    [
        ("text", "Ninguno", "Antecedentes médicos: infarto"),
        ("nif", "B50220028", "CIF: B29000011"),
        ("iban", "ES5299990001460000004821", "IBAN: ES9121000418450200051332"),
        ("money", "9000000", "Suma asegurada: 1.200.000"),
        ("money", "1200000000", "Suma asegurada: 1.200.000"),
        ("money", "800000", "Lo asegura por 900 mil euros"),
        ("int", "3012", "construido en 2012"),
        ("date", "2027-05-04", "Desde el 3 de marzo de 2027"),
        ("date", "2027-03-01", "En marzo de 2027"),
    ],
)
def test_a_second_opinion_cannot_approve_what_the_quote_does_not_say(type_, value, quote):
    assert not verified(type_, value, quote, check.SUPPORTS)


def test_an_option_that_the_quote_does_not_name_needs_support():
    options = ("diarias", "semanales")
    assert not verified("option", "diarias", "Copias semanales", check.CONTRADICTS, options)
    assert verified("option", "diarias", "Copias cada noche", check.SUPPORTS, options)


async def test_agent_never_sees_personal_data(monkeypatch):
    seen = []
    original = client.PROVIDERS["mock"]

    async def spy(model, kind, system, user, material, step):
        seen.append(user)
        return await original(model, kind, system, user, material, step)

    monkeypatch.setitem(client.PROVIDERS, "mock", spy)
    source = pages("claim_normal")
    ex, _ = await client.extract(CFG, "CLAIM", source)
    assert "[[IBAN_1]]" in seen[0] and "[[NIF_1]]" in seen[0]
    assert ex.val("nif") == "B29000011" and "B29000011" not in seen[0]
    assert ex.val("iban").startswith("ES") and ex.val("iban")[-4:] not in seen[0]
    assert "[[NOMBRE_1]]" in seen[0] and "Logística Guadalhorce" not in seen[0]


def test_redaction_leaves_amounts_and_policies_alone():
    text = "POL-2026-1001 por 600.123.456,00 EUR, tel. 600 123 456, a@b.example"
    r = Redactor()
    safe = r.redact(text)
    assert safe == "POL-2026-1001 por 600.123.456,00 EUR, tel. [[TELEFONO_1]], [[EMAIL_1]]"
    assert r.restore(safe) == text


async def test_prompt_injection_is_flagged():
    ex, _ = await client.extract(CFG, "PROPERTY", pages("property_injection"))
    assert ex.injection_flags
    ex, _ = await client.extract(CFG, "PROPERTY", pages("property_auto"))
    assert not ex.injection_flags


async def test_budget_can_veto_the_call():
    async def veto(estimate):
        assert estimate > 100
        raise RuntimeError("sin presupuesto")

    with pytest.raises(RuntimeError):
        await client.extract(CFG, "PROPERTY", pages("property_auto"), veto)


async def test_provider_fallback(monkeypatch):
    async def down(*_):
        raise client.ProviderError("caído")

    async def backup(model, kind, system, user, material, step):
        return client.RawAnswer(step.mock(kind, material), "openai", model, 1, 1, 0)

    monkeypatch.setattr(config, "MOCK_LLM", False)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "a")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "b")
    # Nadie ha mirado si habla de salud, así que el de reserva también tiene que estar autorizado.
    monkeypatch.setattr(config, "HEALTH_PROVIDERS", frozenset({"anthropic", "openai"}))
    monkeypatch.setitem(client.PROVIDERS, "anthropic", down)
    monkeypatch.setitem(client.PROVIDERS, "openai", backup)
    ex, _ = await client.extract(CFG, "PROPERTY", pages("property_auto"))
    assert ex.provider == "openai"


async def test_real_mode_without_keys_fails_clearly(monkeypatch):
    monkeypatch.setattr(config, "MOCK_LLM", False)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    with pytest.raises(client.ProviderError, match="API key"):
        await client.extract(CFG, "PROPERTY", pages("property_auto"))


@pytest.mark.parametrize(
    ("raw", "kind", "value"),
    [
        ("4.200.000,00 EUR", "money", 4_200_000.0),
        ("4.200.000 EUR", "money", 4_200_000.0),
        ("1234.56", "money", 1234.56),
        ("36 años", "int", 36),
        ("23,4", "number", 23.4),
        ("31/12/2026", "date", "2026-12-31"),
        ("31/02/2026", "date", None),
        ("Sí", "bool", True),
        ("quizá", "bool", None),
        ("b-29000011", "nif", "B29000011"),
        ("123", "nif", None),
    ],
)
def test_normalize(raw, kind, value):
    assert normalize(raw, kind) == value


def test_document_inspection():
    pdf = GENERATORS["PROPERTY"](SCENARIOS["property_auto"].build(random.Random(1)))
    assert inspect(pdf) == 4
    for bad in (b"hola", b"%PDF-1.7 roto", pdf + b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE"):
        with pytest.raises(InvalidDocument):
            inspect(bad)


def test_quote_is_highlighted():
    pdf = GENERATORS["PROPERTY"](SCENARIOS["property_auto"].build(random.Random(1)))
    plain = render_page(pdf, 4)
    assert render_page(pdf, 4, "Suma asegurada") != plain
    assert render_page(pdf, 4, "texto que no existe") == plain


async def test_golden_dataset_passes_and_blocks_unsafe_thresholds():
    good = await run_evals()
    assert good["passed"] and good["cases"] == 23
    t = {**CFG.thresholds, "min_confidence": 0.5}
    raw = company_package("compania-a").model_dump(mode="json")
    line = part(raw, "property")
    line["condiciones"] |= {"automatico_hasta": 9e6}
    line["criterios"] = [r for r in line["criterios"] if r["id"] != "prima-alta"]
    bad = await run_evals({"property-uw-agent": (t, CFG.prompt_template)}, package=package_from(raw))
    assert not bad["passed"] and bad["unsafe_approvals"] == ["G02", "G11"]


async def test_golden_dataset_blocks_lowering_only_the_confidence():
    t = {**CFG.thresholds, "min_confidence": 0}
    bad = await run_evals({"property-uw-agent": (t, CFG.prompt_template)})
    assert not bad["passed"] and bad["unsafe_approvals"] == ["G11", "G15"]


def test_names_and_addresses_are_hidden_wherever_they_repeat():
    redactor = client.Redactor()
    name, street = "Panadería López S.L.", "Calle Mayor 3, Madrid"
    first = f"Tomador: {name}\nDirección del riesgo: {street}\n"
    safe = redactor.redact_pages([first, f"Como indica {name}, la nave está en {street}."])
    assert not [x for x in (name, street) if x in " ".join(safe)]
    assert [redactor.restore(p) for p in safe][0] == first
