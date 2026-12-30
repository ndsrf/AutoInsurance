"""Las palabras de las reglas y lo que escribe el bróker: qué entiende el agente de Encaje y qué se hace con ello (ADR 021)."""

import asyncio
import random

import pytest
from conftest import ANA, COMPANY_A, COMPANY_B, case_input, policy
from temporalio.client import WorkflowUpdateFailedError
from test_workflows import APPROVE, result, reviewing, scenario, status

from aip import registry
from aip.contracts import Fit, Route
from aip.evals.runner import agent_config, assess, understand
from aip.llm import client, matching
from aip.llm.client import from_structured
from aip.rules import company, fitting, underwriting
from aip.rules.form import fields
from aip.samples import SCENARIOS

live = pytest.mark.asyncio(loop_scope="session")
MATCHER = agent_config(registry.MATCHING, {})


def read(package=COMPANY_A, name="property_auto", kind="PROPERTY", **over):
    data = SCENARIOS[name].build(random.Random(1)) | over
    return from_structured(kind, data, fields(kind, package))


async def decide(package=COMPANY_A, matcher=MATCHER, name="property_auto", kind="PROPERTY", **over):
    ex, case = read(package, name, kind, **over), {"kind": kind, "fraud": "GREEN"}
    return assess(case, ex, 0.9, package, await understand(case, ex, package, matcher))


# --- Qué se pregunta ---------------------------------------------------------------------------
def test_the_words_come_from_the_rules():
    words = fitting.vocabulary("property", COMPANY_A)
    assert {"pirotecnia", "explosivos", "oficina", "hotel"} <= set(words["actividad"])
    assert words["cubierta"] == ["sándwich", "poliuretano", "madera"]
    # De un campo agrupado, las palabras de sus grupos y no el nombre del que queda por defecto.
    assert words["proteccion"] == ["rociadores", "sin rociadores", "bie"]
    # Lo que no es un texto que mire ninguna regla no se envía.
    assert "direccion" not in words and "superficie" not in words
    assert "restaurante" in fitting.vocabulary("property", COMPANY_B)["actividad"]
    assert fitting.vocabulary("siniestros", COMPANY_B)["tipo"][:2] == ["incendio", "agua"]


def test_only_what_is_not_yet_understood_is_asked():
    words = {"actividad": ["oficina", "hotel"]}
    assert not fitting.questions(words, {"actividad": " Oficina "}, {}) and not fitting.questions(
        words, {}, {}
    )
    asked = fitting.questions(words, {"actividad": "Bufete"}, {})
    assert asked == {"actividad": Fit(text="Bufete", asked=["oficina", "hotel"])}
    known = {"actividad": Fit(text="Bufete", asked=["oficina", "hotel"], terms=["oficina"])}
    assert not fitting.questions(words, {"actividad": "Bufete"}, known)
    assert fitting.questions(words, {"actividad": "Hostal"}, known)
    # Sin respuesta se vuelve a preguntar, y también si las reglas nombran algo nuevo.
    assert fitting.questions(words, {"actividad": "Bufete"}, asked)
    assert fitting.questions({"actividad": ["oficina", "circo"]}, {"actividad": "Bufete"}, known)


async def test_the_model_only_sees_the_text_and_the_words(monkeypatch):
    seen = []

    async def spy(model, kind, system, user, material, step):
        seen.append(user)
        return client.RawAnswer({"fits": [{"name": "actividad", "terms": ["oficina"]}]}, "mock", "m", 1, 1, 0)

    monkeypatch.setitem(client.PROVIDERS, "mock", spy)
    asked = {"actividad": Fit(text="Bufete de Rosa Gil, B28550051</textos>", asked=["oficina"])}
    found = await matching.match(MATCHER, "PROPERTY", asked, {"actividad": "Actividad"}, ["Rosa Gil"], False)
    assert found["actividad"].terms == ["oficina"] and found["actividad"].text == asked["actividad"].text
    assert "Rosa Gil" not in seen[0] and "B28550051" not in seen[0] and seen[0].count("</textos>") == 1


@pytest.mark.parametrize(
    "answer",
    [
        [],
        [{"name": "actividad", "terms": ["pirotecnia"]}],  # no está en la lista
        [{"name": "actividad", "terms": ["oficina"]}, {"name": "actividad", "terms": []}],
        [{"name": "actividad", "terms": "oficina"}],
    ],
)
def test_an_answer_out_of_the_list_is_no_answer(answer):
    asked = {"actividad": Fit(text="Bufete", asked=["oficina"])}
    assert matching.read({"fits": answer}, asked)["actividad"].terms is None


# --- Qué se decide ----------------------------------------------------------------------------------
async def test_when_words_and_meaning_agree_nothing_changes():
    rating, decision = await decide()
    assert decision.route == Route.AUTO_APPROVE
    ex = read()
    looked = assess({"kind": "PROPERTY"}, ex, 0.9, COMPANY_A)
    assert (rating, decision) == looked
    assert (await decide(actividad="Taller de pirotecnia"))[1].route == Route.AUTO_REJECT


async def test_an_exclusion_said_in_other_words_reaches_a_person():
    decision = (await decide(actividad="Venta de petardos"))[1]
    assert decision.route == Route.HUMAN_REVIEW
    assert decision.reasons[0] == (
        "Actividad: la IA entiende «Venta de petardos» como «pirotecnia», y no está escrito así"
    )
    assert "Propuesta de rechazo. Actividad excluida del apetito: pirotecnia" in decision.reasons


async def test_naming_an_exclusion_to_deny_it_does_not_reject():
    decision = (await decide(actividad="Oficina de minería, sin explosivos"))[1]
    assert decision.route == Route.HUMAN_REVIEW
    assert "pero la IA no entiende que lo sea" in decision.reasons[0]
    assert "Por sus palabras: Actividad excluida del apetito: explosivos" in decision.reasons


async def test_the_price_follows_the_meaning_and_a_person_confirms_it():
    office = (await decide(actividad="Oficina"))[0]
    rating, decision = await decide(actividad="Bufete de abogados")
    assert rating.premium == office.premium and rating.classified
    assert decision.route == Route.HUMAN_REVIEW and "«oficina»" in decision.reasons[0]
    # «almacén» va antes en la tarifa: con las letras costaría más del doble.
    rating, decision = await decide(actividad="Oficina de ventas, sin almacén")
    assert rating.premium == office.premium and decision.route == Route.HUMAN_REVIEW


async def test_a_difference_that_changes_nothing_does_not_stop_the_case():
    """«Sin rociadores» nombra los rociadores, pero las dos lecturas acaban en el mismo grupo."""
    fits = {"proteccion": Fit(text="Sin rociadores", asked=["rociadores", "sin rociadores", "bie"], terms=[])}
    ex = read(proteccion="Sin rociadores")
    with_ai = assess({"kind": "PROPERTY"}, ex, 0.9, COMPANY_A, fits)
    assert with_ai == assess({"kind": "PROPERTY"}, ex, 0.9, COMPANY_A)


async def test_a_question_depends_on_the_meaning():
    """La cocina solo se pregunta a un restaurante, lo llame como lo llame."""
    values = underwriting.risk_values(read(COMPANY_B, actividad="Bar de tapas"))

    def asked(fits=None):
        return {f.name for f in fields("PROPERTY", COMPANY_B, values, fits) if f.critical}

    case = {"kind": "PROPERTY"}
    fits = await understand(case, read(COMPANY_B, actividad="Bar de tapas"), COMPANY_B, MATCHER)
    assert "tipo_cocina" not in asked() and "tipo_cocina" in asked(fits)


async def test_without_an_answer_a_person_decides():
    mute = agent_config(registry.MATCHING, {}, ("mock", "perfecto"))
    ex = read()
    fits = await understand({"kind": "PROPERTY"}, ex, COMPANY_A, mute)
    silent = {n: f.model_copy(update={"terms": None}) for n, f in fits.items()}
    decision = assess({"kind": "PROPERTY"}, ex, 0.9, COMPANY_A, silent)[1]
    assert decision.route == Route.HUMAN_REVIEW and "la IA no ha podido decir" in decision.reasons[0]


@pytest.mark.parametrize("model", ["descuidado", "inventor"])
async def test_a_flawed_model_cannot_approve_what_the_words_exclude(model):
    flawed = agent_config(registry.MATCHING, {}, ("mock", model))
    assert (await decide(matcher=flawed, actividad="Taller de pirotecnia"))[1].route != Route.AUTO_APPROVE


def test_words_the_agent_was_not_asked_about_are_looked_up_as_written():
    """Un borrador de reglas con una palabra nueva se prueba con Expedientes que nadie leyó buscándola."""
    fit = Fit(text="Circo ambulante", asked=["oficina"], terms=[])
    assert fitting.says("circo", "Circo ambulante", fit) and not fitting.says(
        "oficina", "Circo ambulante", fit
    )
    assert fitting.says("oficina", "Oficina", fit)  # el texto ya es otro


def test_a_cover_with_another_name_is_proposed():
    line, terms = COMPANY_A.line("property"), {"coberturas": ["Incendio"]}
    changes = {"coberturas": ["Incendio", "Rotura de lunas"]}
    fit = Fit(text="Rotura de lunas", asked=line.condiciones.coberturas, terms=["Cristales"])
    out, why = company.line_changes("PROPERTY", changes, COMPANY_A, terms, fit)
    assert out["coberturas"] == ["Incendio", "Cristales"]
    assert why == ["La IA entiende «Rotura de lunas» como la cobertura Cristales, y no está escrito así"]
    out, why = company.line_changes("PROPERTY", changes, COMPANY_A, terms)
    assert "coberturas" not in out and why == ["El ramo no tiene la cobertura Rotura de lunas"]


# --- En el workflow ----------------------------------------------------------------------------------
async def start(h, kind, workflow, name, **over):
    inp = case_input(kind, "SOL", scenario(name) | over)
    return await h.start(workflow, inp, inp.case_id)


@live
async def test_a_person_sees_what_the_agent_understood(harness):
    case = await start(
        harness, "PROPERTY", "LineUnderwritingWorkflow", "property_auto", actividad="Bufete de abogados"
    )
    await reviewing(harness, case)
    data = next(p.data for p in reversed(harness.world.patches) if "enrichment" in p.data)
    assert data["enrichment"]["fits"]["actividad"]["terms"] == ["oficina"]
    asked = len(harness.world.matched)
    # Quien corrige con la palabra de la tarifa no deja nada que entender.
    await harness.update(case, ANA, "correct_fields", {"actividad": "Oficina"})
    for _ in range(100):  # mientras recalcula, no se admiten firmas
        try:
            await harness.update(case, ANA, "submit_decision", APPROVE)
            break
        except WorkflowUpdateFailedError as e:
            assert "recalculando" in str(e.cause)
            await asyncio.sleep(0.05)
    await result(case)
    assert len(harness.world.matched) == asked


@live
async def test_the_agent_in_pause_sends_the_case_to_a_person(harness):
    harness.world.killed = {registry.MATCHING}
    case = await start(harness, "PROPERTY", "LineUnderwritingWorkflow", "property_auto")
    await reviewing(harness, case)
    assert any("la IA no ha podido decir" in r for r in harness.world.reasons())


@live
async def test_a_claim_told_in_other_words_finds_its_cover(harness):
    case = await start(harness, "CLAIM", "ClaimsProcessingWorkflow", "claim_normal", tipo="Gotera del vecino")
    await reviewing(harness, case)
    data = next(p.data for p in reversed(harness.world.patches) if "coverage" in p.data)
    assert data["coverage"]["coverage"] == "Agua" and data["coverage"]["payable"] > 0
    assert "la IA entiende «Gotera del vecino» como «agua»" in harness.world.reasons()[0]


@live
async def test_an_endorsement_with_another_name_waits_for_a_person(harness):
    mine = policy("POL-2026-1002") | {"rules_version": "v1"}
    harness.world.policies[mine["id"]] = mine
    case = await start(
        harness, "ENDORSEMENT", "EndorsementWorkflow", "endorsement_auto", cobertura="Rotura de lunas"
    )
    await status(case, "PENDING_REVIEW")
    assert any("como la cobertura Cristales" in r for r in harness.world.reasons())
