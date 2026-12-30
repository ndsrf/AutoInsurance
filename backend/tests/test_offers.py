"""Ofertas al bróker (ADR 023): la póliza se emite solo si acepta la última que ha recibido."""

import asyncio
import re
from datetime import date, timedelta

import pytest
from conftest import ANA, CARLOS, COMPANY_A, LAURA, case_input
from temporalio.client import WorkflowUpdateFailedError
from test_workflows import APPROVE, letter, result, reviewing, scenario, status

from aip.contracts import (
    Action,
    AgentConfig,
    BrokerReply,
    DocType,
    DocumentRef,
    Offer,
    OfferEnd,
    OfferPoint,
    OfferReading,
    OfferRecord,
    Proposal,
    Quote,
    ReviewRequest,
)
from aip.llm import offers as agent
from aip.llm.client import from_structured
from aip.rulebook import DeductibleOption
from aip.rulebook_files import InvalidPackage, check, dump, parse
from aip.rules import offers as rules

live = pytest.mark.asyncio(loop_scope="session")


# --- Lo que lee el agente ---------------------------------------------------------
@live
async def test_the_reference_of_the_mail_does_not_hide_the_answer():
    """El detector de nombres tomaba «8870 / Aceptamos la oferta» por una empresa y el sí llegaba a una persona."""
    offer = Offer(
        number=1, premium=600, deductible=150, options=[], effective_from="2027-01-14", automatic=True,
        text="", sent_at="", valid_until="",
    )  # fmt: skip
    cfg = AgentConfig(
        agent_id="offer-agent",
        version="v1",
        provider="mock",
        model="perfecto",
        prompt_template="",
        prompt_version="1",
        thresholds={},
    )
    said = await agent.answer(
        cfg, "PROPERTY", offer, ["Correo del bróker sobre SOL-2026-8870\nAceptamos la oferta."]
    )
    assert said.intent == "ACCEPT"


# --- Precios y texto -------------------------------------------------------------
def test_other_deductibles_never_cost_more_nor_less_than_the_minimum():
    others = [DeductibleOption(importe=500, vale=0.93), DeductibleOption(importe=1000, vale=0.5)]
    assert [(q.deductible, q.premium) for q in rules.options(1000, others, 600)] == [(500, 930), (1000, 600)]
    # Si la prima ofrecida ya estaba por debajo de la mínima, porque la ajustó una persona, no sube.
    assert [q.premium for q in rules.options(550, others, 600)] == [550, 550]


@pytest.mark.parametrize(
    ("options", "why"),
    [
        ("{100: 0.9}", "mayores que la del ramo"),
        ("{1000: 0.9, 500: 0.95}", "de menor a mayor"),
        ("{500: 0.9, 1000: 0.95}", "la prima no puede subir"),
        ("{500: 1.1}", "la prima no puede subir"),
    ],
)
def test_deductibles_that_make_no_sense_are_rejected(options, why):
    files = dump(COMPANY_A)
    terms = files["ramos/property/condiciones.yaml"]
    changed = re.sub(
        r"(?s)otras_franquicias:.*?(?=^\w)", f"otras_franquicias: {options}\n", terms, flags=re.M
    )
    assert changed != terms
    with pytest.raises(InvalidPackage, match=why):
        check(parse(files | {"ramos/property/condiciones.yaml": changed}))


def proposal(**kw) -> Proposal:
    base = {
        "title": "Oferta para su solicitud", "premium": 1000, "deductible": 300, "coverages": ["incendio"],
        "options": [Quote(deductible=500, premium=930)], "lines": [("Suma asegurada", "800.000,00 EUR")],
        "effective_from": "2027-01-15",
    }  # fmt: skip
    return Proposal(**base | kw)


def test_the_message_says_everything_that_will_be_issued():
    text = rules.text("SOL-1", 2, proposal(), 500, "2027-01-31T10:00:00+00:00")
    for piece in ("oferta 2", "930,00 EUR", "Suma asegurada: 800.000,00 EUR", "Franquicia: 500,00 EUR",
                  "incendio", "15/01/2027", "31/01/2027 a las 11:00", "SOL-1", "300,00 EUR: 1.000,00 EUR"):  # fmt: skip
        assert piece in text
    assert "También puede elegir" not in rules.text("SOL-1", 1, proposal(options=[]), 300, "2027-01-31")


# --- Qué se hace con cada respuesta --------------------------------------------------
def an_offer(number: int = 1) -> Offer:
    return Offer(
        number=number, premium=1000, deductible=300, options=[Quote(deductible=500, premium=930)],
        effective_from="2027-01-15", automatic=True, text="", sent_at="", valid_until="",
    )  # fmt: skip


def judged(number: int = 1, heard: int | None = None, documents: int = 1, more: bool = False, **said):
    return rules.judge(
        OfferReading(**said), an_offer(number), heard=heard or number, documents=documents, more=more
    )


def test_only_a_clean_yes_to_the_last_offer_issues():
    assert judged(intent="ACCEPT").end == OfferEnd.ACCEPTED
    assert judged(intent="ACCEPT", deductible=300, number=1).end == OfferEnd.ACCEPTED
    assert judged(intent="DECLINE").end == OfferEnd.DECLINED


@pytest.mark.parametrize(
    "case",
    [
        {"unread": True},
        {"documents": 2},
        {"points": [OfferPoint(kind="CONDITION", quote="si baja")]},
        {"points": [OfferPoint(kind="QUESTION", quote="¿?")]},
        {"number": 2, "heard": 1},  # contesta a la anterior: la segunda salió después
        {"more": True},
        {"deductible": 750},
    ],
    ids=str,
)
@pytest.mark.parametrize("intent", ["ACCEPT", "DECLINE"])
def test_anything_else_goes_to_a_person(case, intent):
    assert judged(intent=intent, **case).end == OfferEnd.REVIEW


def test_naming_an_old_offer_is_not_accepting_the_last_one():
    said = OfferReading(intent="ACCEPT", number=1)
    assert rules.judge(said, an_offer(2), heard=2, documents=1, more=False).end == OfferEnd.REVIEW


@pytest.mark.parametrize("intent", ["OTHER", "CHANGE"])
def test_doubt_goes_to_a_person(intent):
    assert judged(intent=intent).end == OfferEnd.REVIEW


@pytest.mark.parametrize("intent", ["ACCEPT", "CHANGE"])
def test_another_offered_deductible_is_a_new_offer_and_never_a_policy(intent):
    move = judged(intent=intent, deductible=500)
    assert (move.end, move.deductible) == (None, 500)
    assert judged(number=rules.MAX_OFFERS, intent=intent, deductible=500).end == OfferEnd.REVIEW


# --- Lo que dice el agente, comprobado con el texto ----------------------------------------
def heard(pages: list[str], **said) -> OfferReading:
    empty = {
        "intent": "OTHER",
        "quote": "",
        "deductible": "",
        "deductible_quote": "",
        "offer": "",
        "points": [],
    }
    return agent.read(empty | said, pages)


def test_a_yes_that_is_not_in_the_mail_does_not_count():
    assert heard(["Lo estamos viendo."], intent="ACCEPT", quote="Acepto la oferta").intent == "OTHER"
    assert heard(["Acepto la oferta."], intent="ACCEPT", quote="Acepto la oferta").intent == "ACCEPT"
    assert heard(["Acepto la oferta."], intent="EMITIR YA", quote="Acepto la oferta").intent == "OTHER"


def test_an_amount_that_is_not_in_the_mail_cancels_the_answer():
    page = "Aceptamos con la franquicia de 500 €."
    good = {"intent": "ACCEPT", "quote": page, "deductible": "500", "deductible_quote": page}
    assert heard([page], **good).deductible == 500
    for bad in ({"deductible": "1000"}, {"deductible_quote": "franquicia de mil"}, {"deductible": "mucha"}):
        found = heard([page], **good | bad)
        assert (found.intent, found.deductible) == ("OTHER", None)


def test_a_pending_point_counts_even_if_it_is_badly_quoted():
    said = heard(
        ["Acepto."], intent="ACCEPT", quote="Acepto.", points=[{"kind": "RARO", "quote": "no está"}, 7]
    )
    assert [p.kind for p in said.points] == ["CONDITION", "CONDITION"]


# --- El recorrido completo --------------------------------------------------------------
async def offered(h, name: str = "property_auto", kind: str = "PROPERTY", **kw):
    inp = case_input(kind, "SOL", scenario(name), **kw)
    handle = await h.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await status(handle, "OFFER_SENT")
    await seen(h, "OFFER_SENT")
    return handle


async def seen(h, event: str, times: int = 1) -> None:
    for _ in range(200):
        if h.world.events().count(event) >= times:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"No llegó {event}: {h.world.events()}")


async def ended(handle) -> str:
    """El desenlace, sin que nadie conteste por el bróker."""
    return (await asyncio.wait_for(handle.result(), 20))["status"]


async def answers(h, handle, text: str, name: str | None = None) -> None:
    name = name or f"{len(h.world.said)}.pdf"
    h.world.said[name] = text
    await h.update(handle, ANA, "broker_reply", letter(name))


async def to_review(h, handle, times: int = 1) -> list[str]:
    await seen(h, "ESCALATED_TO_HUMAN", times)
    await status(handle, "PENDING_REVIEW")
    return h.world.reasons()


async def refused(h, handle, who, name, arg) -> str:
    with pytest.raises(WorkflowUpdateFailedError) as e:
        await h.update(handle, who, name, arg)
    return str(e.value.cause)


def last_offers(h) -> list[dict]:
    return [p.data["offers"] for p in h.world.patches if "offers" in p.data][-1]


def record(answer: str, offer: int = 1, justification: str = "Me lo dice por teléfono") -> OfferRecord:
    return OfferRecord(offer=offer, answer=answer, justification=justification)


@live
async def test_nothing_is_issued_until_the_broker_accepts(harness):
    handle = await offered(harness)
    assert not harness.world.pas and harness.world.calls["notify:offer-1"] == 1
    sent = next(p for p in harness.world.patches if p.event == "OFFER_SENT")
    assert sent.route == "AUTO_APPROVE" and not sent.closed
    await answers(harness, handle, "Aceptamos la oferta 1.")
    r = await ended(handle)
    offer = last_offers(harness)[-1]
    policy = harness.world.pas["policy"]
    assert r == "PENDING_SIGNATURE" and offer["status"] == "ACCEPTED"
    assert (policy["premium"], policy["deductible"]) == (offer["premium"], offer["deductible"])
    events = harness.world.events()
    order = [
        events.index(e) for e in ("OFFER_SENT", "OFFER_ANSWERED", "OFFER_ACCEPTED", "POLICY_SENT_TO_PAS")
    ]
    assert order == sorted(order)
    # Quien responde de haberlo entendido figura entre los que deciden sin una persona.
    assert "offer-agent" in [r["rules"] for r in harness.world.patches[-1].details["decided_by_rules"]]


@live
async def test_another_deductible_is_a_new_offer_with_its_price(harness):
    handle = await offered(harness)
    await answers(harness, handle, "Aceptamos con la franquicia de 500 €.")
    await seen(harness, "OFFER_SENT", 2)
    first, second = last_offers(harness)
    assert (first["status"], second["status"], second["deductible"]) == ("REPLACED", "SENT", 500)
    assert second["premium"] < first["premium"] and not harness.world.pas
    # Puede volver a la primera: los precios no cambian por pedirlos.
    back = {
        "deductible": first["deductible"],
        "premium": first["premium"],
        "total": first["billing"]["total"],
    }
    assert back in second["options"]
    await answers(harness, handle, "Aceptamos la oferta 2.")
    assert await ended(handle) == "PENDING_SIGNATURE"
    policy = harness.world.pas["policy"]
    assert (policy["deductible"], policy["premium"]) == (500, second["premium"])


@live
async def test_a_no_closes_the_case_without_a_policy(harness):
    handle = await offered(harness)
    await answers(harness, handle, "No aceptamos la oferta, gracias.")
    assert await ended(handle) == "OFFER_DECLINED"
    assert not harness.world.pas and harness.world.patches[-1].closed
    assert harness.world.calls["notify:offer-closed"] == 1


@live
async def test_silence_closes_it_when_the_offer_expires(harness):
    harness.world.thresholds["property-uw-agent"] = {"offer_valid_seconds": 1}
    inp = case_input("PROPERTY", "SOL", scenario("property_auto"))
    handle = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    ended = await asyncio.wait_for(handle.result(), 20)
    assert ended["status"] == "OFFER_EXPIRED" and not harness.world.pas
    assert last_offers(harness)[-1]["status"] == "EXPIRED"


@live
async def test_a_yes_with_a_change_goes_to_a_person_with_the_new_data(harness):
    handle = await offered(harness)
    before = scenario("property_auto")
    more = before["suma_asegurada"] + 100_000
    harness.world.read = from_structured("PROPERTY", before | {"suma_asegurada": more})
    await answers(harness, handle, f"Aceptamos la oferta.\nHay que subir la suma asegurada a {more} €.")
    reasons = await to_review(harness, handle)
    assert "pide otro cambio" in reasons[0] and not harness.world.pas
    # Hay dos sumas: no se puede aprobar hasta que una persona elija, y la Oferta anterior ya no vale.
    assert "suma" in (await refused(harness, handle, ANA, "submit_decision", APPROVE)).lower()
    assert "ya no vale" in await refused(harness, handle, ANA, "record_answer", record("ACCEPTED"))
    await harness.update(handle, ANA, "correct_fields", {"suma_asegurada": str(more)})
    await seen(harness, "FIELDS_CORRECTED")
    await asyncio.sleep(0.3)
    await harness.update(handle, ANA, "submit_decision", APPROVE)
    await seen(harness, "OFFER_SENT", 2)
    first, second = last_offers(harness)
    assert second["premium"] > first["premium"] and not second["automatic"]
    assert (await result(handle)).status == "PENDING_SIGNATURE"
    assert harness.world.pas["policy"]["terms"]["suma_asegurada"] == more
    assert harness.world.actors["pas_create_policy"] == ANA.sub


@live
async def test_a_question_waits_for_a_person_who_records_the_later_yes(harness):
    handle = await offered(harness)
    await answers(harness, handle, "¿Cubre también el trastero?")
    assert "hace una pregunta" in (await to_review(harness, handle))[0]
    assert "propia oferta" in await refused(
        harness, handle, ANA, "submit_decision", ReviewRequest(action=Action.ACCEPT_OFFER, justification="x")
    )
    # El sí llega por correo con la Oferta en revisión: no la emite solo, lo registra quien la lleva.
    await answers(harness, handle, "Aceptamos la oferta.")
    await seen(harness, "OFFER_ANSWERED", 2)
    await asyncio.sleep(0.3)
    assert "regístralo" in harness.world.reasons()[0] and not harness.world.pas
    assert "asignado" in await refused(harness, handle, CARLOS, "record_answer", record("ACCEPTED"))
    assert "revisando" in await refused(harness, handle, ANA, "record_answer", record("WITHDRAWN"))
    await harness.update(handle, ANA, "record_answer", record("ACCEPTED"))
    assert await ended(handle) == "PENDING_SIGNATURE"
    assert harness.world.actors["pas_create_policy"] == ANA.sub


@live
async def test_two_signatures_come_before_the_offer(harness):
    inp = case_input("PROPERTY", "SOL", scenario("property_high_sum"))
    handle = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await reviewing(harness, handle)
    await harness.update(handle, ANA, "submit_decision", APPROVE)
    await asyncio.sleep(0.2)
    assert "OFFER_SENT" not in harness.world.events()
    await harness.update(handle, CARLOS, "submit_decision", APPROVE)
    await seen(harness, "OFFER_SENT")
    assert not harness.world.pas
    assert (await result(handle)).status == "PENDING_SIGNATURE"


@live
async def test_a_person_records_what_the_broker_says_on_the_phone(harness):
    handle = await offered(harness)
    assert "rol" in await refused(harness, handle, LAURA, "record_answer", record("ACCEPTED"))
    assert "otra oferta" in await refused(harness, handle, ANA, "record_answer", record("ACCEPTED", offer=2))
    assert "cómo lo sabes" in await refused(
        harness, handle, ANA, "record_answer", record("ACCEPTED", justification=" ")
    )
    await harness.update(handle, ANA, "record_answer", record("DECLINED"))
    assert await ended(handle) == "OFFER_DECLINED" and not harness.world.pas


@live
async def test_a_withdrawn_offer_cannot_be_accepted(harness):
    handle = await offered(harness)
    await harness.update(
        handle, ANA, "record_answer", record("WITHDRAWN", justification="Error en la tarifa")
    )
    assert "retirado" in (await to_review(harness, handle))[0]
    assert last_offers(harness)[-1]["status"] == "WITHDRAWN"
    assert "ya no vale" in await refused(harness, handle, ANA, "record_answer", record("ACCEPTED"))
    reject = ReviewRequest(action=Action.REJECT, justification="Fuera de tarifa")
    await harness.update(handle, ANA, "submit_decision", reject)
    assert await ended(handle) == "REJECTED"


@live
async def test_what_a_person_records_wins_over_a_mail_still_being_read(harness):
    handle = await offered(harness)
    harness.world.reading_offer.clear()
    await answers(harness, handle, "Aceptamos la oferta.")
    while not harness.world.calls["read_offer_reply"]:
        await asyncio.sleep(0.05)
    await harness.update(handle, ANA, "record_answer", record("DECLINED"))
    harness.world.reading_offer.set()
    assert await ended(handle) == "OFFER_DECLINED" and not harness.world.pas


@live
@pytest.mark.parametrize("why", ["KillSwitchActive", "Otro"])
async def test_without_the_agent_a_person_reads_the_answer(harness, why):
    harness.world.offer_error = why
    handle = await offered(harness)
    await answers(harness, handle, "Aceptamos la oferta.")
    assert "falta entender" in (await to_review(harness, handle))[0] and not harness.world.pas
    await harness.update(handle, ANA, "record_answer", record("ACCEPTED"))
    assert await ended(handle) == "PENDING_SIGNATURE"


@live
async def test_a_paper_with_the_answer_is_looked_at_by_a_person(harness):
    handle = await offered(harness)
    docs = [
        DocumentRef(uri=f"s3://pruebas/{n}", sha256="0", filename=n, type=t)
        for n, t in (("carta.pdf", None), ("dni.pdf", DocType.REPORT))
    ]
    await harness.update(handle, ANA, "broker_reply", BrokerReply(broker_id="BRK-ATLAS", documents=docs))
    assert "documentos adjuntos" in (await to_review(harness, handle))[0]
    assert {"carta.pdf", "dni.pdf"} <= set(harness.world.opened)


@live
async def test_the_cover_never_starts_in_the_past(harness):
    past = (date.today() - timedelta(days=40)).isoformat()
    inp = case_input("PROPERTY", "SOL", scenario("property_auto") | {"efecto": past})
    handle = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await result(handle)
    assert harness.world.pas["policy"]["effective_from"] >= date.today().isoformat()


@live
async def test_another_broker_cannot_answer(harness):
    handle = await offered(harness)
    other = letter().model_copy(update={"broker_id": "BRK-OTRO"})
    assert "otro bróker" in await refused(harness, handle, ANA, "broker_reply", other)
    await handle.terminate()
