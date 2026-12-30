"""El Expediente de renovación completo (ADR 024): propuesta, persona, oferta y periodo nuevo."""

import asyncio
import uuid
from datetime import date, timedelta

import pytest
from conftest import ANA, CARLOS, COMPANY_A, MARTA, case_input, policy
from test_offers import ended, last_offers, record, refused, seen
from test_workflows import APPROVE, letter, scenario, status

from aip.contracts import Action, ChangeRules, Channel, RenewalInput, ReviewRequest, Route
from aip.llm.client import from_structured

live = pytest.mark.asyncio(loop_scope="session")
SAY_NO = ReviewRequest(action=Action.REJECT, justification="Demasiados siniestros")


def on(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def paid(amount: float, days_ago: int) -> dict:
    return {"status": "PAID", "amount": amount, "occurred": on(-days_ago)}


async def renewing(h, number: str = "POL-2026-1007", claims=(), **over):
    p = policy(number) | {"rules_version": "v1", "premium_paid_at": on(-280)} | over
    h.world.policies[number] = p
    h.world.claims = list(claims)
    inp = RenewalInput(
        case_id=f"REN-{uuid.uuid4().hex[:8]}",
        kind=p["lob"],
        channel=Channel.INTERNAL,
        broker_id=p["broker_id"],
        policy_id=number,
    )
    return await h.start("RenewalWorkflow", inp, inp.case_id)


async def in_review(h, handle, times: int = 1) -> list[str]:
    await seen(h, "ESCALATED_TO_HUMAN", times)
    await status(handle, "PENDING_REVIEW")
    return h.world.reasons()


async def says(h, handle, text: str) -> None:
    """La respuesta tiene que venir del bróker de la póliza."""
    name = f"{len(h.world.said)}.pdf"
    h.world.said[name] = text
    broker = next(iter(h.world.policies.values()))["broker_id"]
    await h.update(handle, ANA, "broker_reply", letter(name).model_copy(update={"broker_id": broker}))


def assessed(h) -> dict:
    return [p.data["renewal"] for p in h.world.patches if p.event == "RENEWAL_ASSESSED"][-1]


@live
async def test_a_quiet_policy_is_offered_and_renewed_when_the_broker_accepts(harness):
    handle = await renewing(harness)
    await seen(harness, "OFFER_SENT")
    text = harness.world.mails["offer-1"]
    for piece in ("Renovación de la póliza POL-2026-1007", "663,00 EUR", "hasta ahora: 640,00 EUR"):
        assert piece in text
    assert "emitimos" not in text and not harness.world.pas
    await says(harness, handle, "Aceptamos la oferta 1.")
    assert await ended(handle) == "PENDING_SIGNATURE"
    made, p = harness.world.pas["renewal"], harness.world.policies["POL-2026-1007"]
    assert (made["premium"], made["deductible"], made["rules_version"]) == (663, 300, "v1")
    assert made["effective_from"] == on(86) and made["terms"] == p["terms"]
    last = harness.world.patches[-1]
    assert last.event == "RENEWAL_SENT_TO_PAS" and last.route == Route.AUTO_APPROVE and last.closed
    assert "policy" not in harness.world.pas


@live
async def test_the_offer_never_outlives_the_policy(harness):
    handle = await renewing(harness, effective_to=on(3))
    await seen(harness, "OFFER_SENT")
    assert last_offers(harness)[-1]["valid_until"][:10] == on(3)
    await handle.terminate()


@live
async def test_other_terms_are_signed_by_a_person(harness):
    handle = await renewing(harness, claims=[paid(310, 100), paid(260, 50)])
    reasons = await in_review(harness, handle)
    assert reasons[0].startswith("Propuesta de cambiar condiciones. ")
    assert "OFFER_SENT" not in harness.world.events()
    await harness.update(handle, ANA, "submit_decision", APPROVE)
    await seen(harness, "OFFER_SENT")
    offer = last_offers(harness)[-1]
    assert offer["deductible"] == 600 and offer["premium"] == assessed(harness)["premium"]
    assert not offer["automatic"]
    await says(harness, handle, "Aceptamos la oferta.")
    assert await ended(handle) == "PENDING_SIGNATURE"
    assert harness.world.pas["renewal"]["deductible"] == 600
    assert harness.world.actors["pas_create_renewal"] == ANA.sub


@live
async def test_the_premium_a_person_adjusts_is_the_one_offered(harness):
    handle = await renewing(harness, claims=[paid(310, 100), paid(260, 50)])
    await in_review(harness, handle)
    adjusted = ReviewRequest(action=Action.APPROVE, justification="Buen cliente", adjusted_premium=700)
    await harness.update(handle, ANA, "submit_decision", adjusted)
    await seen(harness, "OFFER_SENT")
    await says(harness, handle, "Aceptamos la oferta.")
    assert await ended(handle) == "PENDING_SIGNATURE" and harness.world.pas["renewal"]["premium"] == 700


THREE = [paid(3100, 230), paid(2400, 150), paid(1900, 90)]


@live
async def test_not_renewing_is_a_decision_of_a_person(harness):
    handle = await renewing(harness, claims=THREE)
    assert (await in_review(harness, handle))[0].startswith("Propuesta de no renovar. ")
    assert "justifica" in await refused(harness, handle, ANA, "submit_decision", APPROVE)
    await harness.update(handle, ANA, "submit_decision", SAY_NO)
    assert await ended(handle) == "NOT_RENEWED" and not harness.world.pas
    assert "Demasiados siniestros" in harness.world.mails["rejected"]


@live
async def test_with_less_than_two_months_it_is_too_late_not_to_renew(harness):
    handle = await renewing(harness, claims=THREE, effective_to=on(40))
    await in_review(harness, handle)
    assert "dos meses antes" in await refused(harness, handle, ANA, "submit_decision", SAY_NO)
    why = ReviewRequest(action=Action.APPROVE, justification="Ya no hay plazo para no renovar")
    await harness.update(handle, ANA, "submit_decision", why)
    await seen(harness, "OFFER_SENT")
    await handle.terminate()


@live
async def test_an_expired_policy_can_only_be_closed(harness):
    handle = await renewing(harness, claims=THREE, effective_to=on(-1))
    await in_review(harness, handle)
    why = ReviewRequest(action=Action.APPROVE, justification="Se nos ha pasado")
    assert "ya ha vencido" in await refused(harness, handle, ANA, "submit_decision", why)
    await harness.update(handle, ANA, "submit_decision", SAY_NO)
    assert await ended(handle) == "NOT_RENEWED"


@live
async def test_what_the_policy_does_not_keep_is_asked_to_the_broker(harness):
    handle = await renewing(harness, "POL-2026-1010")
    await status(handle, "WAITING_BROKER")
    await seen(harness, "INFO_REQUESTED_AUTOMATICALLY")
    asked = next(p.data["request"] for p in harness.world.patches if "request" in p.data)
    assert asked["fields"] == ["fumador"]
    harness.world.read = from_structured("LIFE", {"fumador": False})
    await says(harness, handle, "No fuma.")
    await seen(harness, "BROKER_REPLIED")
    await asyncio.sleep(0.3)
    assert assessed(harness)["premium"]
    await harness.update(handle, ANA, "submit_decision", APPROVE)
    await seen(harness, "OFFER_SENT")
    await says(harness, handle, "Aceptamos la oferta.")
    assert await ended(handle) == "PENDING_SIGNATURE"
    terms = harness.world.pas["renewal"]["terms"]
    assert terms["fumador"] is False and terms["edad"] == 46


@live
async def test_a_no_leaves_the_policy_as_it_is_until_it_expires(harness):
    handle = await renewing(harness)
    await seen(harness, "OFFER_SENT")
    await says(harness, handle, "No aceptamos la oferta, gracias.")
    assert await ended(handle) == "OFFER_DECLINED" and not harness.world.pas
    assert "sigue en vigor hasta" in harness.world.mails["offer-closed"]
    assert harness.world.patches[-1].closed


@live
async def test_silence_goes_to_a_person_and_never_ends_the_policy(harness):
    harness.world.thresholds["property-uw-agent"] = {"offer_valid_seconds": 1}
    handle = await renewing(harness)
    reasons = await in_review(harness, handle)
    assert reasons[0] == "El bróker no ha contestado a la oferta de renovación"
    assert last_offers(harness)[-1]["status"] == "EXPIRED"
    assert "ya no vale" in await refused(harness, handle, ANA, "record_answer", record("ACCEPTED"))
    await harness.update(handle, ANA, "submit_decision", SAY_NO)
    assert await ended(handle) == "NOT_RENEWED"


@live
async def test_a_policy_that_changes_after_the_offer_is_offered_again(harness):
    """Un Suplemento firmado entre la oferta y el sí."""
    handle = await renewing(harness)
    await seen(harness, "OFFER_SENT")
    p = harness.world.policies["POL-2026-1007"]
    more = p | {"terms": p["terms"] | {"suma_asegurada": 900_000}, "premium": 900}
    harness.world.policies["POL-2026-1007"] = more
    await says(harness, handle, "Aceptamos la oferta 1.")
    assert "ha cambiado desde" in (await in_review(harness, handle))[0]
    await asyncio.sleep(0.3)
    assert not harness.world.pas
    assert "ya no vale" in await refused(harness, handle, ANA, "record_answer", record("ACCEPTED"))
    await harness.update(handle, ANA, "submit_decision", APPROVE)
    await seen(harness, "OFFER_SENT", 2)
    await says(harness, handle, "Aceptamos la oferta 2.")
    assert await ended(handle) == "PENDING_SIGNATURE"
    made = harness.world.pas["renewal"]
    assert (
        made["terms"]["suma_asegurada"] == 900_000 and made["premium"] == last_offers(harness)[-1]["premium"]
    )


@live
async def test_the_broker_can_choose_another_deductible(harness):
    handle = await renewing(harness)
    await seen(harness, "OFFER_SENT")
    await says(harness, handle, "Aceptamos con la franquicia de 500 €.")
    await seen(harness, "OFFER_SENT", 2)
    await says(harness, handle, "Aceptamos la oferta 2.")
    assert await ended(handle) == "PENDING_SIGNATURE"
    made = harness.world.pas["renewal"]
    assert made["deductible"] == 500 and made["premium"] == round(663 * 0.93, 2)


@live
async def test_a_paused_agent_does_not_offer_by_itself(harness):
    harness.world.killed.add("property-uw-agent")
    handle = await renewing(harness)
    assert "Kill Switch" in (await in_review(harness, handle))[0]
    assert "OFFER_SENT" not in harness.world.events()
    await handle.terminate()


@live
async def test_a_retired_line_is_priced_with_the_rules_of_the_policy(harness):
    others = [x for x in COMPANY_A.ramos if x.id != "property"]
    harness.world.publish(COMPANY_A.model_copy(update={"ramos": others}))
    handle = await renewing(harness)
    assert (await in_review(harness, handle))[0].endswith("La Compañía ya no ofrece este ramo")
    assert assessed(harness)["premium"] == 663
    await harness.update(handle, ANA, "submit_decision", SAY_NO)
    assert await ended(handle) == "NOT_RENEWED"


@live
async def test_a_senior_can_move_it_to_the_rules_in_force(harness):
    handle = await renewing(harness, claims=[paid(310, 100), paid(260, 50)])
    await in_review(harness, handle)
    before = assessed(harness)["premium"]
    raw = COMPANY_A.model_dump(mode="json")
    raw["renovaciones"]["criterios"] = [
        r | {"cambios": {"recargo": 0.5}} if r["entonces"] == "cambiar" and r["cambios"].get("recargo") else r
        for r in raw["renovaciones"]["criterios"]
    ]
    harness.world.publish(COMPANY_A.model_validate(raw))
    harness.world.limits[MARTA.sub] = {"PROPERTY": 1}
    await harness.update(handle, MARTA, "change_rules", ChangeRules(reason="Criterios nuevos"))
    await seen(harness, "RULES_CHANGED")
    assert assessed(harness)["premium"] > before
    await handle.terminate()


@live
async def test_a_big_sum_needs_two_signatures(harness):
    p = policy("POL-2026-1007")
    handle = await renewing(harness, terms=p["terms"] | {"suma_asegurada": 11_000_000})
    await in_review(harness, handle)
    await harness.update(handle, ANA, "submit_decision", APPROVE)
    await asyncio.sleep(0.3)
    assert "OFFER_SENT" not in harness.world.events()
    await harness.update(handle, CARLOS, "submit_decision", APPROVE)
    await seen(harness, "OFFER_SENT")
    await handle.terminate()


@live
async def test_a_claim_is_checked_with_the_policy_of_that_day(harness):
    """Después de renovar, un siniestro de antes conserva sus condiciones."""
    data = scenario("claim_normal")
    inp = case_input("CLAIM", "CLM", data)
    handle = await harness.start("ClaimsProcessingWorkflow", inp, inp.case_id)
    await asyncio.wait_for(handle.result(), 20)
    assert set(harness.world.asked_on) == {data["fecha"]}
