"""Reglas deterministas: rating, umbrales, cobertura y controles financieros."""

import random
from datetime import UTC, datetime

import pytest

from aip import registry
from aip.contracts import Action, Approval, Extraction, Role, Route
from aip.llm.client import from_structured
from aip.reference import BENEFICIARIES, SITES
from aip.rules import claims, finance, underwriting
from aip.samples import SCENARIOS
from aip.services import evaluation

T = {a["agent_id"]: a["thresholds"] for a in registry.AGENTS}
SIGNED = {
    "id": "POL-1",
    "status": "SIGNED",
    "signed_at": "2026-01-01",
    "effective_from": "2026-01-01",
    "effective_to": "2026-12-31",
    "deductible": 150,
    "premium": 1000.0,
    "in_force": True,
    "terms": {
        "actividad": "Oficinas",
        "direccion": SITES["castellana"].address,
        "anio_construccion": 2012,
        "cubierta": "Hormigón",
        "suma_asegurada": 1_000_000,
        "coberturas": ["Agua"],
    },
}


def assess(name: str = "property_auto", **over):
    kind = SCENARIOS[name].kind
    ex = from_structured(kind, SCENARIOS[name].build(random.Random(1)) | over)
    v = underwriting.risk_values(ex)
    if kind == "LIFE":
        en = {"actuarial": evaluation.mortality(v["edad"], v["fumador"])}
    else:
        en = {
            "geo": evaluation.geo(v["direccion"]),
            "building": evaluation.building(v["direccion"]),
            "losses": evaluation.losses(v["nif"]),
        }
    return ex, en, underwriting.rate(kind, v, en)


def route(name: str = "property_auto", agent: str = "property-uw-agent", mutate=None, **over) -> Route:
    ex, en, rating = assess(name, **over)
    if mutate:
        mutate(ex, en)
    return underwriting.decide(SCENARIOS[name].kind, ex, en, rating, T[agent]).route


def test_rating_is_deterministic_and_reflects_risk():
    base = assess()[2].premium
    assert base == assess()[2].premium
    assert assess(cubierta="Madera")[2].premium == pytest.approx(base * 1.4, rel=0.01)
    assert assess(proteccion="Sin rociadores")[2].premium > base


@pytest.mark.parametrize(
    ("over", "expected"),
    [
        ({}, Route.AUTO_APPROVE),
        ({"suma_asegurada": 3_000_001}, Route.HUMAN_REVIEW),
        ({"anio_construccion": 1990}, Route.HUMAN_REVIEW),
        ({"direccion": "Calle Inventada 1"}, Route.HUMAN_REVIEW),
        ({"direccion": SITES["ribera baixa"].address, "anio_construccion": 1998}, Route.HUMAN_REVIEW),
        ({"direccion": SITES["tajogaite"].address}, Route.AUTO_REJECT),
        ({"actividad": "Taller de pirotecnia"}, Route.AUTO_REJECT),
    ],
)
def test_property_routes(over, expected):
    assert route(**over) == expected


def test_confidence_threshold_is_inclusive():
    def set_conf(value):
        return lambda ex, en: setattr(ex.fields["cubierta"], "confidence", value)

    assert route(mutate=set_conf(0.90)) == Route.AUTO_APPROVE
    assert route(mutate=set_conf(0.89)) == Route.HUMAN_REVIEW


def test_doubtful_exclusion_is_not_auto_rejected():
    def doubt(ex, en):
        ex.fields["actividad"].confidence = 0.6

    assert route("property_reject", mutate=doubt) == Route.HUMAN_REVIEW


@pytest.mark.parametrize(
    ("over", "expected"),
    [
        ({}, Route.AUTO_APPROVE),
        ({"edad": 71}, Route.HUMAN_REVIEW),
        ({"profesion": "Especialista de riesgo"}, Route.HUMAN_REVIEW),
        ({"capital": 300_001}, Route.HUMAN_REVIEW),
        ({"antecedentes": "Asma"}, Route.HUMAN_REVIEW),
        ({"imc": 30}, Route.HUMAN_REVIEW),
    ],
)
def test_life_routes(over, expected):
    assert route("life_auto", "life-uw-agent", **over) == expected


def endorse(policy=SIGNED, **data):
    ex = from_structured("ENDORSEMENT", {"poliza": "POL-1", **data})
    changes = underwriting.endorsement_changes(ex, policy["terms"]) if policy else {}
    en = {"geo": evaluation.geo(SITES["castellana"].address)}
    return underwriting.decide_endorsement(ex, policy, changes, en, T["endorsement-agent"]).route


def test_endorsement_routes():
    assert endorse(suma_asegurada=1_250_000) == Route.AUTO_APPROVE
    assert endorse(suma_asegurada=1_250_001) == Route.HUMAN_REVIEW
    assert endorse(suma_asegurada=1_000_000) == Route.HUMAN_REVIEW  # sin cambios reales
    assert endorse(policy=None) == Route.AUTO_REJECT
    assert endorse(policy=SIGNED | {"in_force": False}, cobertura="Robo") == Route.AUTO_REJECT


def test_claim_requires_signed_policy_in_force():
    assert claims.verify_policy(None, "X", "2026-06-01").route == Route.AUTO_REJECT
    unsigned = SIGNED | {"signed_at": None, "status": "PENDING_SIGNATURE"}
    assert "sin firmar" in claims.verify_policy(unsigned, "POL-1", "2026-06-01").reasons[0]
    assert claims.verify_policy(SIGNED, "POL-1", "2025-12-31").route == Route.AUTO_REJECT
    for day in ("2026-01-01", "2026-12-31"):
        assert claims.verify_policy(SIGNED, "POL-1", day) is None


def test_claim_decision_and_deductible():
    ex: Extraction = from_structured("CLAIM", SCENARIOS["claim_normal"].build(random.Random(1)))
    values = claims.risk_values(ex)
    t = T["claims-agent"]
    green = {"level": "GREEN", "alerts": []}

    def go(fraud=green, **over):
        cover = claims.coverage(values | over, SIGNED)
        return claims.decide_claim(ex, cover, fraud, t).route

    assert claims.coverage(values | {"importe": 1000}, SIGNED)["payable"] == 850
    assert go() == Route.AUTO_APPROVE
    assert go(importe=3150) == Route.AUTO_APPROVE
    assert go(importe=3151) == Route.HUMAN_REVIEW
    assert go(importe=100) == Route.HUMAN_REVIEW  # por debajo de la franquicia
    assert go(tipo="Robo") == Route.HUMAN_REVIEW  # cobertura no contratada
    assert go({"level": "AMBER", "alerts": []}) == Route.HUMAN_REVIEW
    assert go({"level": "RED", "alerts": ["x"]}, tipo="Robo") == Route.SIU


def test_iban_check_digits():
    good = BENEFICIARIES[0][1]
    assert finance.valid_iban(good)
    assert finance.valid_iban("ES91 2100 0418 4502 0005 1332")
    assert not finance.valid_iban(good[:-1] + str((int(good[-1]) + 1) % 10))
    assert not finance.valid_iban("ES91")


def signature(who: str) -> Approval:
    return Approval(sub=who, name=who, action=Action.APPROVE, at="")


def test_four_eyes():
    first = [signature("david")]
    with pytest.raises(finance.FourEyesViolation):
        finance.check_second_pair_of_eyes(first, "david", ["finance"], [Role.FINANCE])
    with pytest.raises(finance.FourEyesViolation):
        finance.check_second_pair_of_eyes(first, "laura", ["claims_handler"], [Role.FINANCE])
    finance.check_second_pair_of_eyes(first, "elena", ["finance"], [Role.FINANCE])
    with pytest.raises(finance.FourEyesViolation):
        finance.assert_signatures([signature("david"), signature("david")], 2)
    finance.assert_signatures([signature("david"), signature("elena")], 2)


def test_payout_blockers():
    ok = {"claim_status": "PAYMENT_PENDING", "iban_valid": True, "sanctioned": False, "holder_match": True}
    assert finance.payout_blockers(ok) == ([], [])
    assert finance.payout_blockers(ok | {"sanctioned": True})[0]
    assert finance.payout_blockers(ok | {"holder_match": False})[0]
    assert finance.payout_blockers(ok | {"claim_status": "SIU"})[0]
    assert finance.payout_blockers(ok | {"holder_match": None}) == (
        [],
        ["El banco no confirma la titularidad de la cuenta"],
    )


def test_reconciliation_tolerance():
    assert finance.reconcile(3200, 3199, 1) == (True, -1)
    assert finance.reconcile(3200, 3050, 1) == (False, -150)


def test_business_day_uses_madrid_time():
    assert finance.business_day(datetime(2026, 6, 30, 22, 30, tzinfo=UTC)) == "2026-07-01"
