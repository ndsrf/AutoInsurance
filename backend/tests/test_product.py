"""Registro de producto: contenido, evaluación, permisos y uso en los workflows (ADR 006)."""

import asyncio
import math

import pytest
from conftest import ANA, case_input, policy
from temporalio.client import WorkflowUpdateFailedError
from test_rules import assess
from test_workflows import APPROVE, rejected, result, reviewing, scenario, status

from aip.contracts import Identity, ProductConfig
from aip.products import COVERAGES, INITIAL, problems
from aip.reference import SITES
from aip.rulebook import Step
from aip.rules.claims import COVERAGE_BY_TYPE

live = pytest.mark.asyncio(loop_scope="session")
PROPERTY = INITIAL["PROPERTY"]
ALEX = Identity(sub="admin.arch", name="Alex", roles=["ai_governance"])


def changed(lob: str = "PROPERTY", version: str = "v2", factors: dict | None = None, **over) -> ProductConfig:
    base = INITIAL[lob].terms
    return ProductConfig(
        lob=lob,
        version=version,
        terms=base.model_copy(update={"factors": {**base.factors, **(factors or {})}, **over}),
    )


# --- Contenido ------------------------------------------------------------------
@pytest.mark.parametrize(
    ("name", "over", "premium"),
    [  # calculadas con el código anterior al registro
        ("property_auto", {}, 724.91),
        ("property_low_confidence", {}, 10814.5),
        (
            "property_auto",
            {"cubierta": "Madera", "proteccion": "Nada", "anio_construccion": 1950, "actividad": "Circo",
             "direccion": "Calle Falsa 1", "nif": "B46770073"},
            11168.78,
        ),
        (
            "property_auto",
            {"actividad": "Hotel", "anio_construccion": 1985, "direccion": SITES["ribera baixa"].address},
            2255.29,
        ),
        ("property_auto", {"suma_asegurada": 1000}, 120),
        ("life_auto", {}, 218.7),
        ("life_review", {}, 3685.5),
        ("life_auto", {"capital": 100}, 60),
    ],
)  # fmt: skip
def test_v1_keeps_the_prices_it_replaces(name, over, premium):
    assert assess(name, **over)[2].premium == premium


def test_initial_products_are_valid():
    for lob, product in INITIAL.items():
        assert problems(lob, product.terms) == []
    assert {c for names in COVERAGES.values() for c in names} == set(COVERAGE_BY_TYPE.values())


@pytest.mark.parametrize(
    "bad",
    [
        {"factors": {"roof_wood": 0}},
        {"factors": {"min_premium": math.nan}},
        {"factors": {"per_loss": -0.1}},
        {"factors": {"inventado": 1}},
        {"activity_rates": [{"activity": "hotel", "rate": -1}]},
        {"activity_rates": [{"activity": "hotel", "rate": 1}, {"activity": " Hotel", "rate": 2}]},
        {"coverages": ["Terremoto"]},
        {"coverages": []},
        {"deductible": -1},
    ],
)
def test_invalid_products_are_rejected(bad):
    raw = PROPERTY.terms.model_dump()
    terms = type(PROPERTY.terms)(**{**raw, **bad, "factors": {**raw["factors"], **bad.get("factors", {})}})
    assert problems("PROPERTY", terms)
    del raw["factors"]["min_premium"]
    assert problems("PROPERTY", type(PROPERTY.terms)(**raw))


# --- Workflows ------------------------------------------------------------------
async def correct_and_approve(h, handle, fields: dict[str, str]) -> None:
    await h.update(handle, ANA, "correct_fields", fields)
    for _ in range(100):
        try:
            await h.update(handle, ANA, "submit_decision", APPROVE)
            return
        except WorkflowUpdateFailedError as e:
            assert "recalculando" in str(e.cause)
            await asyncio.sleep(0.05)
    raise AssertionError("El Expediente no terminó de recalcular")


def last(h, key: str):
    return [p.data[key] for p in h.world.patches if key in p.data][-1]


@live
async def test_policy_is_issued_with_the_active_rules(harness):
    harness.world.use_rules(
        "property", franquicia=300, coberturas=["Incendio", "Agua"], cambios_del_broker={}
    )
    inp = case_input("PROPERTY", "SOL", scenario("property_auto"))
    await result(await harness.start("LineUnderwritingWorkflow", inp, inp.case_id))
    sent = harness.world.pas["policy"]
    assert (sent["rules_version"], sent["deductible"]) == ("v2", 300)
    assert sent["terms"]["coberturas"] == ["Incendio", "Agua"]
    assert last(harness, "rules") == {"version": "v2"}


@live
async def test_an_open_case_keeps_its_rules_version(harness):
    async def start():
        inp = case_input("PROPERTY", "SOL", scenario("property_low_confidence"))
        return await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)

    case = await start()
    await reviewing(harness, case)
    before = last(harness, "rating")["premium"]
    dearer = harness.world.rules["v1"].model_copy(deep=True)
    dearer.section("property").condiciones.franquicia = 900
    dearer.section("property").prima.pasos.append(Step(nombre="Recargo", fijo=5))
    harness.world.publish(dearer)
    await correct_and_approve(harness, case, {"superficie": "6500"})
    await result(case)
    sent = harness.world.pas["policy"]
    assert (sent["rules_version"], sent["deductible"], sent["premium"]) == ("v1", 150, before)
    harness.world.patches.clear()
    following = await start()
    await reviewing(harness, following)
    assert last(harness, "rules")["version"] == "v2"
    assert last(harness, "rating")["premium"] > before
    await following.terminate()


@live
async def test_a_missing_smoker_answer_is_asked_for(harness):
    data = scenario("life_auto")
    del data["fumador"]
    inp = case_input("LIFE", "SOL", data)
    case = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await status(case, "WAITING_BROKER")  # ver test_requests.py
    while "INFO_REQUESTED_AUTOMATICALLY" not in harness.world.events():
        await asyncio.sleep(0.05)
    assert last(harness, "rating") is None
    assert "actuarial" not in last(harness, "enrichment")
    assert all(p.premium is None for p in harness.world.patches)
    assert "Fumador" in await rejected(harness, case, ANA, APPROVE)
    await correct_and_approve(harness, case, {"fumador": "sí"})
    await result(case)
    assert harness.world.pas["policy"]["premium"] == assess("life_auto", fumador=True)[2].premium


@live
async def test_an_endorsement_uses_the_tariff_of_its_policy(harness):
    surcharge = {"extra_coverage": 0.5}
    harness.world.activate(changed(factors=surcharge))

    async def delta(version: str | None) -> float:
        harness.world.policies["POL-2026-1002"] = policy("POL-2026-1002") | {"product_version": version}
        inp = case_input("ENDORSEMENT", "SUP", scenario("endorsement_auto"))
        await result(await harness.start("EndorsementWorkflow", inp, inp.case_id))
        return harness.world.pas["endorsement"]["premium_delta"]

    old, unversioned, new = await delta("v1"), await delta(None), await delta("v2")
    assert old == unversioned < new


@live
async def test_an_endorsement_asks_for_the_missing_age(harness):
    life = policy("POL-2026-1005")
    life["terms"] = {k: v for k, v in life["terms"].items() if k != "edad"}
    harness.world.policies[life["id"]] = life
    inp = case_input("ENDORSEMENT", "SUP", {"poliza": life["id"], "suma_asegurada": 180_000})
    case = await harness.start("EndorsementWorkflow", inp, inp.case_id)
    await reviewing(harness, case)
    assert "Edad" in harness.world.reasons()[0]
    assert last(harness, "premium_delta") is None
    assert "Edad" in await rejected(harness, case, ANA, APPROVE)
    await correct_and_approve(harness, case, {"edad": "38"})
    await result(case)
    sent = harness.world.pas["endorsement"]
    assert sent["premium_delta"] == pytest.approx(310 * 0.2, abs=0.01)
    assert sent["changes"] == {"capital": 180_000}
