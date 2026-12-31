"""Cambios que el bróker consigue sin una persona, porque están en las reglas del Ramo (ADR 028)."""

import re
from datetime import date, timedelta

import pytest
from conftest import ANA, COMPANY_A, case_input
from test_offers import answers, ended, last_offers, offered, seen, to_review
from test_workflows import APPROVE, reviewing, scenario, status

from aip.contracts import (
    Billing,
    Changeable,
    Evidence,
    Extraction,
    Offer,
    OfferChange,
    OfferEnd,
    OfferPoint,
    OfferReading,
    Quote,
    Rating,
)
from aip.llm import offers as agent
from aip.rulebook import Covers
from aip.rulebook_files import InvalidPackage, check, dump, parse
from aip.rules import changes, renewals
from aip.rules import offers as rules

live = pytest.mark.asyncio(loop_scope="session")
TERMS = COMPANY_A.section("property").condiciones
START = date(2027, 1, 15)


# --- Las reglas -------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("changed", "why"),
    [
        ("{quitar_coberturas: {Terremoto: 0.9}}", "son del ramo"),
        ("{quitar_coberturas: {Incendio: 0.9, Agua: 0.9, Robo: 0.9, Cristales: 0.9}}", "alguna fija"),
        ("{quitar_coberturas: {Robo: 1.1}}", "no puede subir"),
        ("{quitar_coberturas: {Robo: 0}}", "no puede valer 0"),
        ("{anadir_coberturas: {robo: 1.1}}", "otras que las del ramo"),
        ("{anadir_coberturas: {Daños eléctricos: 0.9}}", "no puede bajar"),
        ("{anadir_coberturas: {Terremoto: 1.1}}", "ningún tipo de siniestro corresponde a Terremoto"),
        ("{efecto_dias: 400}", "efecto_dias"),
    ],
)
def test_changes_that_make_no_sense_are_rejected(changed, why):
    files, name = dump(COMPANY_A), "ramos/property/condiciones.yaml"
    terms = re.sub(r"(?s)cambios_del_broker:.*\Z", f"cambios_del_broker: {changed}\n", files[name])
    assert terms != files[name]
    with pytest.raises(InvalidPackage, match=why):
        check(parse(files | {name: terms}))


def test_a_package_without_the_list_keeps_its_digest():
    raw = COMPANY_A.model_dump(mode="json")
    for line in raw["ramos"]:
        line["condiciones"].pop("cambios_del_broker")
    old = type(COMPANY_A).model_validate(raw)
    assert "cambios_del_broker" not in raw["ramos"][0]["condiciones"]
    assert old.digest() != COMPANY_A.digest()
    assert old.digest() == type(COMPANY_A).model_validate(old.model_dump(mode="json")).digest()
    none = old.section("property").condiciones
    assert changes.changeable(none, Covers(), START, START, "anual") is None


def test_the_margin_counts_from_the_date_that_was_approved():
    can = changes.changeable(TERMS, Covers(), START, START - timedelta(days=10), "anual")
    assert can.dates == ("2027-01-05", "2027-02-14")  # nunca antes de hoy
    assert can.payments == ["semestral", "trimestral", "mensual"]
    assert (can.remove, can.add) == (["Robo", "Cristales"], ["Daños eléctricos"])


def test_a_cover_can_go_and_come_back():
    gone = changes.with_covers(Covers(), [ask("REMOVE", "Robo"), ask("ADD", "Daños eléctricos")])
    assert TERMS.covered(gone) == ["Incendio", "Agua", "Cristales", "Daños eléctricos"]
    assert [s["factor"] for s in TERMS.cover_steps(gone)] == [0.94, 1.05]
    can = changes.changeable(TERMS, gone, START, START, "anual")
    assert (can.remove, can.add) == (["Cristales", "Daños eléctricos"], ["Robo"])
    assert changes.with_covers(gone, [ask("ADD", "Robo"), ask("REMOVE", "Daños eléctricos")]) == Covers()


def test_moving_the_start_keeps_the_length():
    fields = {"efecto": Evidence(value="2027-01-15"), "vencimiento": Evidence(value="2027-07-14")}
    ex = Extraction(fields=fields, conflicts={"efecto": Evidence(value="2027-05-01")})
    moved = changes.with_data(ex, [ask("DATE", "2027-02-01")], an_offer(), 3)
    assert (moved.val("efecto"), moved.val("vencimiento")) == ("2027-02-01", "2027-07-31")
    assert moved.fields["efecto"].source == 3 and not moved.conflicts
    assert ex.val("efecto") == "2027-01-15"  # solo se prueba: nada ha cambiado todavía


def test_a_renewal_keeps_the_price_of_the_covers_it_has():
    rating = Rating(premium=1000, risk_profile="bajo")
    terms = {"coberturas": ["Incendio", "Agua", "Cristales"], "coberturas_quitadas": ["Robo"]}
    covers = renewals.chosen_covers(terms)
    assert renewals.tariff(rating, 0, COMPANY_A, "PROPERTY", 150, covers).premium == 940
    # Una póliza a la que solo le falta una cobertura, sin que nadie la quitara, paga lo de siempre.
    assert renewals.chosen_covers({"coberturas": ["Incendio"]}) == Covers()
    back = terms | {"coberturas": ["Incendio", "Agua", "Cristales", "Robo"]}
    assert renewals.chosen_covers(back) == Covers()  # la devolvió un Suplemento


# --- Qué se hace con lo que pide ------------------------------------------------------------
def ask(kind: str, value: str) -> OfferChange:
    return OfferChange(kind=kind, value=value, quote="lo que dice")


def an_offer(**kw) -> Offer:
    can = Changeable(
        dates=("2027-01-10", "2027-02-14"), payments=["semestral"], remove=["Robo"], add=["Daños eléctricos"]
    )
    bills = Billing(net=1000, fractioning=0, taxes=[], total=1000, receipts=[])
    base = {
        "number": 1, "premium": 1000, "deductible": 300, "options": [Quote(deductible=500, premium=930)],
        "coverages": ["Incendio", "Robo"], "effective_from": "2027-01-15", "automatic": True, "text": "",
        "sent_at": "", "valid_until": "", "changeable": can, "billing": bills,
    }  # fmt: skip
    return Offer(**base | kw)


def judged(asked: list[OfferChange], offer: Offer | None = None, **said) -> rules.Move:
    offer = offer or an_offer()
    reading = OfferReading(**{"intent": "ACCEPT", "changes": asked} | said)
    return rules.judge(reading, offer, heard=offer.number, documents=1, more=False)


LISTED = [
    ask("DATE", "2027-02-01"),
    ask("PAYMENT", "semestral"),
    ask("REMOVE", "Robo"),
    ask("ADD", "Daños eléctricos"),
]


@pytest.mark.parametrize("intent", ["ACCEPT", "CHANGE"])
def test_what_is_on_the_list_is_a_new_offer_and_never_a_policy(intent):
    for asked in (*([c] for c in LISTED), LISTED):
        move = judged(asked, intent=intent)
        assert (move.end, move.changes, move.deductible) == (None, tuple(asked), None)
    assert judged(LISTED, deductible=500).deductible == 500


@pytest.mark.parametrize(
    "other",
    [
        {"asked": [ask("DATE", "2027-02-15")]},
        {"asked": [ask("DATE", "2027-01-09")]},
        {"asked": [ask("PAYMENT", "mensual")]},
        {"asked": [ask("REMOVE", "Incendio")]},
        {"asked": [ask("ADD", "Terremoto")]},
        {"asked": [ask("DATE", "2027-01-20"), ask("DATE", "2027-01-21")]},
        {"asked": [ask("PAYMENT", "anual")]},  # ya la tiene: algo no se ha entendido
        {"asked": [], "points": [OfferPoint(kind="CONDITION", quote="si baja")]},
        {"asked": [], "deductible": 750},
    ],
    ids=str,
)
def test_one_thing_off_the_list_takes_everything_to_a_person(other):
    asked = [*other.pop("asked"), ask("REMOVE", "Robo")]
    assert judged(asked, **other).end == OfferEnd.REVIEW


def test_the_list_does_not_loosen_the_other_controls():
    good = LISTED[:1]
    assert judged(good, intent="DECLINE").end == OfferEnd.REVIEW
    assert judged(good, intent="OTHER").end == OfferEnd.REVIEW
    assert judged(good, an_offer(number=rules.MAX_OFFERS)).end == OfferEnd.REVIEW
    assert judged(good, an_offer(changeable=None)).end == OfferEnd.REVIEW
    assert judged(good, number=2).end == OfferEnd.REVIEW


# --- Lo que dice el agente, comprobado con el texto ----------------------------------------
def heard(page: str, *asked: dict, can: Changeable | None = None) -> OfferReading:
    payload = {
        "intent": "ACCEPT", "quote": page, "deductible": "", "deductible_quote": "", "offer": "", "points": [],
        "changes": [{"quote": page} | c for c in asked],
    }  # fmt: skip
    return agent.read(payload, [page], can or an_offer().changeable)


@pytest.mark.parametrize(
    ("page", "change"),
    [
        ("Aceptamos si empieza el 1 de febrero.", {"kind": "DATE", "value": "2027-02-01"}),
        ("Aceptamos con efecto 01/02/2027.", {"kind": "DATE", "value": "2027-02-01"}),
        ("Aceptamos con pago semestral.", {"kind": "PAYMENT", "value": "semestral"}),
        ("Aceptamos sin robo.", {"kind": "REMOVE", "value": "Robo"}),
    ],
)
def test_a_change_with_its_words_counts(page, change):
    said = heard(page, change)
    assert [(c.kind, c.value) for c in said.changes] == [
        (change["kind"], change["value"])
    ] and not said.points


@pytest.mark.parametrize(
    ("page", "change"),
    [
        ("Aceptamos si empieza el 1 de febrero.", {"kind": "DATE", "value": "2027-02-10"}),
        ("Aceptamos con efecto 01/02/2027.", {"kind": "DATE", "value": "2027-01-02"}),
        ("Aceptamos con efecto 1 de febrero de 2028.", {"kind": "DATE", "value": "2027-02-01"}),
        ("Aceptamos si empieza un poco después.", {"kind": "DATE", "value": "2027-02-01"}),
        ("Aceptamos con pago semestral.", {"kind": "PAYMENT", "value": "bienal"}),
        ("Aceptamos sin hurto.", {"kind": "REMOVE", "value": "Robo"}),
        ("Aceptamos sin incendio.", {"kind": "REMOVE", "value": "Incendio"}),
        ("Aceptamos sin robo.", {"kind": "REMOVE", "value": "Robo", "quote": "quitad el robo"}),
        ("Aceptamos sin robo.", {"kind": "BORRAR", "value": "Robo"}),
    ],
)
def test_a_change_that_the_words_do_not_back_is_left_to_a_person(page, change):
    said = heard(page, change)
    assert not said.changes and [p.kind for p in said.points] == ["CHANGE"]


def test_an_offer_without_a_list_reads_changes_as_before():
    page = "Aceptamos sin robo."
    payload = {
        "intent": "ACCEPT", "quote": page, "deductible": "", "deductible_quote": "", "offer": "", "points": [],
        "changes": [{"kind": "REMOVE", "value": "Robo", "quote": page}],
    }  # fmt: skip
    said = agent.read(payload, [page])
    assert not said.changes and [p.kind for p in said.points] == ["CHANGE"]


# --- El recorrido completo --------------------------------------------------------------
def spoken(day: str) -> str:
    return date.fromisoformat(day).strftime("%d/%m/%Y")


def later(offer: dict, days: int) -> str:
    return (date.fromisoformat(offer["effective_from"]) + timedelta(days=days)).isoformat()


@live
async def test_several_small_changes_end_in_a_policy_without_a_person(harness):
    handle = await offered(harness)
    [first] = last_offers(harness)
    for piece in (
        "Empezar entre el",
        "Pago semestral",
        "Quitar la cobertura Robo",
        "Añadir la cobertura Daños",
    ):
        assert piece in first["text"]
    day = later(first, 10)
    await answers(
        harness, handle,
        f"Aceptamos la oferta 1 si empieza el {spoken(day)}.\nPreferimos pago semestral.\n"
        "Hay que quitar la cobertura de robo.\nPreferimos la franquicia de 500 euros.",
    )  # fmt: skip
    await seen(harness, "OFFER_SENT", 2)
    second = last_offers(harness)[-1]
    assert not harness.world.pas and "ESCALATED_TO_HUMAN" not in harness.world.events()
    assert (second["effective_from"], second["deductible"], second["automatic"]) == (day, 500, True)
    assert second["coverages"] == ["Incendio", "Agua", "Cristales"]
    assert second["billing"]["frequency"] == "semestral" and len(second["billing"]["receipts"]) == 2
    assert second["premium"] == pytest.approx(first["premium"] * 0.94 * 0.93, abs=0.02)
    # El margen sigue contando desde la fecha que se aprobó.
    assert second["changeable"]["dates"][1] == first["changeable"]["dates"][1]
    await answers(harness, handle, "Aceptamos la oferta 2.")
    assert await ended(handle) == "PENDING_SIGNATURE"
    policy = harness.world.pas["policy"]
    assert (policy["premium"], policy["effective_from"]) == (second["premium"], day)
    assert policy["terms"]["coberturas"] == second["coverages"]
    assert policy["terms"]["coberturas_quitadas"] == ["Robo"]
    assert policy["billing"]["total"] == second["billing"]["total"]


@live
async def test_a_change_off_the_list_waits_for_a_person(harness):
    handle = await offered(harness)
    day = later(last_offers(harness)[0], 45)
    await answers(harness, handle, f"Aceptamos la oferta si empieza el {spoken(day)}.")
    assert "no dejan cambiar" in (await to_review(harness, handle))[0]
    assert len(last_offers(harness)) == 1 and not harness.world.pas


@live
async def test_a_result_the_rules_would_not_approve_goes_to_a_person(harness):
    """Con la cobertura nueva, la prima pasa del límite de la Compañía."""
    earlier = await offered(harness)
    before = last_offers(harness)[-1]["premium"]
    await earlier.terminate()
    raw = COMPANY_A.model_dump(mode="json")
    line = next(x for x in raw["ramos"] if x["id"] == "property")
    rule = next(x for x in line["criterios"] if x["id"] == "prima-alta")
    rule["si"][0]["valor"] = round(before * 1.02, 2)
    harness.world.rules = {"v1": check(raw)}
    harness.world.patches.clear()
    handle = await offered(harness)
    assert last_offers(harness)[-1]["premium"] == before
    await answers(harness, handle, "Aceptamos, pero hay que añadir la cobertura de daños eléctricos.")
    reasons = await to_review(harness, handle)
    assert "ya no se aprueba sin una persona" in reasons[0] and "límite automático" in reasons[1]
    # El cambio ya va aplicado: a la persona solo le queda aprobar.
    assert harness.world.patches[-1].data["review"]["proposal"]["coverages"][-1] == "Daños eléctricos"
    await harness.update(handle, ANA, "submit_decision", APPROVE)
    await seen(harness, "OFFER_SENT", 2)
    second = last_offers(harness)[-1]
    assert second["coverages"][-1] == "Daños eléctricos" and not second["automatic"]
    assert second["premium"] == pytest.approx(before * 1.05, abs=0.02)


@live
async def test_a_person_sees_the_changes_to_what_a_person_approved(harness):
    inp = case_input("PROPERTY", "SOL", scenario("property_low_confidence"))
    handle = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await reviewing(harness, handle)
    await harness.update(handle, ANA, "submit_decision", APPROVE)
    await status(handle, "OFFER_SENT")
    await answers(harness, handle, "Aceptamos la oferta con pago trimestral.")
    reasons = await to_review(harness, handle, 2)
    assert "la aprobó una persona" in reasons[0]
    await harness.update(handle, ANA, "submit_decision", APPROVE)
    await seen(harness, "OFFER_SENT", 2)
    assert last_offers(harness)[-1]["billing"]["frequency"] == "trimestral"


@live
async def test_a_change_asked_during_the_review_is_ready_to_approve(harness):
    handle = await offered(harness)
    await answers(harness, handle, "¿Cubre también el trastero?")
    await to_review(harness, handle)
    await answers(harness, handle, "Aceptamos, pero hay que quitar la cobertura de cristales.")
    await seen(harness, "OFFER_ANSWERED", 2)
    await status(handle, "PENDING_REVIEW")
    assert "quitar la cobertura Cristales" in harness.world.reasons()[0]
    await harness.update(handle, ANA, "submit_decision", APPROVE)
    await seen(harness, "OFFER_SENT", 2)
    assert "Cristales" not in last_offers(harness)[-1]["coverages"]
