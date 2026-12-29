"""Los workflows deciden con el paquete de la Compañía, fijado al empezar (ADR 013)."""

import asyncio

import pytest
from conftest import ANA, COMPANY_B, DAVID, LAURA, MARTA, case_input, policy
from temporalio.client import WorkflowUpdateFailedError
from test_workflows import (
    APPROVE,
    payout,
    premium,
    result,
    reviewing,
    scenario,
    start_payout,
    status,
)

from aip.contracts import ChangeRules, Identity
from aip.rulebook import Step

live = pytest.mark.asyncio(loop_scope="session")
ROSA = Identity(sub="rosa.claims", name="Rosa", roles=["claims_handler", "senior_claims"])
WHY = ChangeRules(reason="El cliente pide las condiciones nuevas")


async def start(h, kind, workflow, name, **over):
    inp = case_input(kind, "SOL", scenario(name) | over)
    return await h.start(workflow, inp, inp.case_id)


def last(h, key):
    return [p.data[key] for p in h.world.patches if key in p.data][-1]


async def refused(h, case, who, arg, name="change_rules") -> str:
    with pytest.raises(WorkflowUpdateFailedError) as e:
        await h.update(case, who, name, arg)
    return str(e.value.cause)


async def until(h, event):
    while event not in h.world.events():
        await asyncio.sleep(0.05)


@live
async def test_the_same_application_gets_another_answer_in_another_company(harness):
    case = await start(harness, "PROPERTY", "LineUnderwritingWorkflow", "property_auto")
    assert (await result(case)).status == "PENDING_SIGNATURE"
    in_a = harness.world.pas["policy"]
    harness.world.rules = {"v1": COMPANY_B}
    case = await start(harness, "PROPERTY", "LineUnderwritingWorkflow", "property_auto")
    await reviewing(harness, case)
    assert harness.world.reasons() == ["Suma asegurada por encima del límite automático (500.000 EUR)"]
    assert last(harness, "rating")["premium"] != in_a["premium"]
    await case.terminate()


@live
async def test_the_broker_is_asked_for_the_fields_of_the_company(harness):
    harness.world.rules = {"v1": COMPANY_B}
    data = {"actividad": "Restaurante", "suma_asegurada": 300_000}
    case = await start(harness, "PROPERTY", "LineUnderwritingWorkflow", "property_auto", **data)
    await status(case, "WAITING_BROKER")
    await until(harness, "INFO_REQUESTED_AUTOMATICALLY")
    asked = last(harness, "request")
    assert asked["fields"] == ["tipo_cocina"] and "¿La cocina es de gas o eléctrica?" in asked["text"]
    assert "tipo_cocina" in await refused(harness, case, ANA, {"tipo_cocina": "leña"}, "correct_fields")
    await harness.update(case, ANA, "correct_fields", {"tipo_cocina": "Gas"})
    await until(harness, "FIELDS_CORRECTED")
    await asyncio.sleep(0.3)
    await harness.update(case, ANA, "submit_decision", APPROVE)
    await result(case)
    sent = harness.world.pas["policy"]
    assert (sent["terms"]["tipo_cocina"], sent["rules_version"], sent["deductible"]) == ("gas", "v1", 300)


@live
async def test_a_senior_moves_an_open_case_to_the_rules_in_force(harness):
    case = await start(harness, "PROPERTY", "LineUnderwritingWorkflow", "property_high_sum")
    await reviewing(harness, case)
    before = last(harness, "rating")["premium"]
    assert "no tiene autorización" in await refused(harness, case, MARTA, WHY)
    harness.world.limits[MARTA.sub] = {"PROPERTY": 1}  # no firma nada: le basta con llevar el ramo
    assert "Ya usa las reglas en vigor" in await refused(harness, case, MARTA, WHY)
    await harness.update(case, ANA, "submit_decision", APPROVE)
    dearer = harness.world.rules["v1"].model_copy(deep=True)
    dearer.section("property").prima.pasos.append(Step(nombre="Recargo", fijo=2))
    harness.world.publish(dearer)
    # Publicar no mueve a nadie.
    assert last(harness, "rating")["premium"] == before
    assert "Tu rol no permite" in await refused(harness, case, ANA, WHY)
    assert "Indica por qué" in await refused(harness, case, MARTA, ChangeRules(reason=" "))
    assert await harness.update(case, MARTA, "change_rules", WHY) == "v2"
    await until(harness, "RULES_CHANGED")
    patch = next(p for p in harness.world.patches if p.event == "RULES_CHANGED")
    assert patch.rules_version == "v2"  # y es la que enseña el Expediente
    assert patch.details | {"from": "v1", "to": "v2", "reason": WHY.reason} == patch.details
    assert patch.data["review"]["approvals"] == []  # la firma de Ana era sobre otra prima
    assert last(harness, "rating")["premium"] == pytest.approx(before * 2, abs=0.01)
    assert last(harness, "rules") == {"version": "v2"}
    await case.terminate()


@live
async def test_an_endorsement_uses_the_prices_of_its_policy_and_the_limits_in_force(harness):
    harness.world.publish(COMPANY_B)
    harness.world.policies["POL-2026-1002"] = policy("POL-2026-1002") | {"rules_version": "v1"}
    case = await start(harness, "ENDORSEMENT", "EndorsementWorkflow", "endorsement_auto")
    await reviewing(harness, case)
    assert last(harness, "rules") == {"version": "v2", "tariff": "v1"}
    with_a = last(harness, "premium_delta")
    await case.terminate()
    harness.world.rules = {"v1": harness.world.rules["v1"]}
    case = await start(harness, "ENDORSEMENT", "EndorsementWorkflow", "endorsement_auto")
    await result(case)
    assert harness.world.pas["endorsement"]["premium_delta"] == with_a


@live
async def test_a_claim_follows_the_rules_of_the_company(harness):
    harness.world.use_rules("siniestros", automatico_hasta=100)
    case = await start(harness, "CLAIM", "ClaimsProcessingWorkflow", "claim_normal")
    await reviewing(harness, case)
    assert harness.world.reasons() == ["Importe por encima del límite automático (100 EUR)"]
    harness.world.use_rules("siniestros", automatico_hasta=5000)
    assert "Tu rol no permite" in await refused(harness, case, LAURA, WHY)
    assert "no tiene autorización" in await refused(harness, case, ROSA, WHY)
    harness.world.limits[ROSA.sub] = {"CLAIM": 1}
    assert await harness.update(case, ROSA, "change_rules", WHY) == "v3"
    await until(harness, "RULES_CHANGED")
    await asyncio.sleep(0.3)
    # Aunque ahora se aprobaría sola, sigue decidiendo una persona.
    await harness.update(case, LAURA, "submit_decision", APPROVE)
    await result(case)


@live
async def test_a_payout_follows_the_rules_and_never_changes_them(harness):
    harness.world.publish(COMPANY_B)
    order = payout(400).model_copy(update={"claim_approved_by": "motor-de-reglas"})
    case = await start_payout(harness, order)
    await reviewing(harness, case)
    assert harness.world.reasons() == ["Más de 300 EUR aprobados sin que nadie viera el siniestro"]
    assert last(harness, "review")["required"] == 2
    assert "no cambia de reglas" in await refused(harness, case, DAVID, WHY)
    await case.terminate()


@live
async def test_a_premium_follows_the_tolerance_of_the_company(harness):
    harness.world.incoming = [{"status": "CONFIRMED", "amount": 3199.0}]
    inp = premium()
    assert (await result(await harness.start("PremiumReconciliationWorkflow", inp, inp.case_id))).status
    harness.world.publish(COMPANY_B)
    inp = premium()
    case = await harness.start("PremiumReconciliationWorkflow", inp, inp.case_id)
    await reviewing(harness, case)
    assert harness.world.reasons() == ["Descuadre de -1,00 EUR respecto a la prima del PAS"]
    await case.terminate()


# --- Coberturas que se añaden con un Suplemento -----------------------------------------------------------
async def add_cover(h, pid: str, cover: str, pinned: bool, **terms):
    mine = policy(pid)
    mine["terms"] = mine["terms"] | terms
    if pinned:
        mine["rules_version"] = "v1"
    h.world.policies[pid] = mine
    data = scenario("endorsement_auto") | {
        "poliza": pid, "tomador": mine["holder_name"], "nif": mine["holder_nif"],
        "suma_asegurada": None, "cobertura": cover,
    }  # fmt: skip
    inp = case_input("ENDORSEMENT", "SUP", data)
    return await h.start("EndorsementWorkflow", inp, inp.case_id)


@live
@pytest.mark.parametrize("pinned", [True, False], ids=["con-reglas", "anterior-a-las-reglas"])
@pytest.mark.parametrize("pid", ["POL-2026-1002", "POL-2026-1005"], ids=["property", "life"])
async def test_a_coverage_that_the_line_does_not_offer_needs_a_person(harness, pid, pinned):
    handle = await add_cover(harness, pid, "Terremoto", pinned)
    await reviewing(harness, handle)
    assert "El ramo no tiene la cobertura Terremoto" in harness.world.reasons()
    assert "endorsement" not in harness.world.pas


@live
@pytest.mark.parametrize("pinned", [True, False], ids=["con-reglas", "anterior-a-las-reglas"])
async def test_a_coverage_of_the_line_is_added_however_it_is_written(harness, pinned):
    """Una póliza conserva las coberturas que ya tenía, aunque el ramo no las ofrezca."""
    held = ["Incendio", "Agua", "Terremoto"]
    handle = await add_cover(harness, "POL-2026-1002", "robo", pinned, coberturas=held)
    assert (await result(handle)).status == "PENDING_SIGNATURE"
    assert harness.world.pas["endorsement"]["changes"]["coberturas"] == [*held, "Robo"]
