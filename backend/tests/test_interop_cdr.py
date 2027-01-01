"""El CDR: ida y vuelta con el dominio, la frontera estricta y los CloudEvents."""

import random
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from conftest import COMPANY_A, policy
from hypothesis import given
from hypothesis import strategies as st

from aip.contracts import BillingTerms, Charge
from aip.interop.adapters import cdr
from aip.interop.adapters.remote_http import demo_event
from aip.interop.canonical.catalogs import Movement
from aip.interop.canonical.events import EVENTS, block_of
from aip.interop.canonical.models import ENTITIES, Policy, Premium
from aip.interop.ports import TranslationError
from aip.rules.billing import bill
from aip.samples import SCENARIOS

CTX = cdr.Context.of(COMPANY_A)
NOW = datetime(2027, 3, 1, 9, tzinfo=UTC)
TODAY = date.today()


def row(seed: str = "POL-2026-1002", **over) -> dict:
    """Una póliza como la guarda el PAS."""
    p = policy(seed)
    dates = {k: date.fromisoformat(p[k]) for k in ("effective_from", "effective_to")}
    return p | dates | {"signed_at": NOW, "created_at": NOW, "billing": None, "source_case": "SOL-1"} | over


def submitted(name: str, lob: str, ctx=CTX) -> tuple[dict, object]:
    data = SCENARIOS[name].build(random.Random(1))
    found = cdr.submission_to_cdr(
        data, ctx, case_id="SOL-1", lob=lob, broker_id="BRK-ATLAS", received_at=NOW, reference="REF-1"
    )
    return data, found


# --- Ida y vuelta ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("name", "lob", "total"),
    [("property_auto", "PROPERTY", "suma_asegurada"), ("life_auto", "LIFE", "capital")],
)
def test_a_submission_survives_the_round_trip(name, lob, total):
    data, found = submitted(name, lob)
    again = cdr.validate("Submission", found.model_dump(mode="json"))
    assert again == found
    back = cdr.submission_from_cdr(again, total)
    health = (
        {"fumador", "edad", "imc", "antecedentes", "profesion", "actividad_riesgo"}
        if lob == "LIFE"
        else set()
    )
    known = {k: v for k, v in data.items() if v is not None and k not in health}
    assert not health & set(back), "los datos de una persona no salen"
    assert {k: back.get(k) for k in known} == known


@pytest.mark.parametrize("seed", ["POL-2026-1001", "POL-2026-1002"])
def test_a_policy_survives_the_round_trip(seed):
    was = row(seed)
    found = cdr.policy_to_cdr(was, CTX, TODAY)
    back = cdr.policy_from_cdr(cdr.validate("Policy", found.model_dump(mode="json")))
    same = (
        "id",
        "lob",
        "broker_id",
        "holder_name",
        "holder_nif",
        "terms",
        "premium",
        "deductible",
        "source_case",
    )
    assert {k: back[k] for k in same} == {k: was[k] for k in same}
    assert cdr.policy_to_cdr(was | {"terms": back["terms"]}, CTX, TODAY) == found


def test_the_same_input_always_gives_the_same_document():
    assert cdr.policy_to_cdr(row(), CTX, TODAY) == cdr.policy_to_cdr(row(), CTX, TODAY)


def test_spanish_codes_travel_with_the_policy():
    found = cdr.policy_to_cdr(row(), CTX, TODAY)
    assert (found.insurer.dgsfp_code, found.broker.dgsfp_code, found.line.dgsfp_code) == (
        "Z0001",
        "ZJ0002",
        "2181",
    )


@pytest.mark.parametrize(
    ("number", "kind"), [("12345678Z", "NIF"), ("X1234567L", "NIE"), ("b-12345674", "CIF"), ("P123", "OTHER")]
)
def test_the_identification_type_comes_from_the_number(number, kind):
    assert cdr.identification(number).type == kind


@pytest.mark.parametrize("frequency", ["anual", "semestral", "trimestral", "mensual"])
def test_the_receipts_add_up_to_the_policy(frequency):
    """Con recargo por fraccionar e impuestos, cada recibo cuadra y la suma también."""
    start = date(2027, 3, 1)
    terms = BillingTerms(
        frequency=frequency,
        surcharge=0.03,
        charges=[
            Charge(name="IPS", rate=0.08, base="prima"),
            Charge(name="Consorcio", rate=0.00018, base="suma"),
        ],
    )
    billing = bill(1478, 2_100_000, terms, start, start + timedelta(364)).model_dump(mode="json")
    was = row(effective_from=start, effective_to=start + timedelta(364), billing=billing)
    whole = cdr.policy_to_cdr(was, CTX, start)
    bills = cdr.receipts_to_cdr(was, was, Movement.NEW, CTX)
    assert whole.premium.gap == 0 and [r.premium.gap for r in bills] == [0] * len(bills)
    assert sum(r.premium.total for r in bills) == whole.premium.total
    assert bills[-1].period_to == was["effective_to"]


# --- Lo que no sale ------------------------------------------------------------------------------------------------
def test_a_life_policy_does_not_tell_health_data():
    terms = {"capital": 200_000, "coberturas": ["Fallecimiento"], "fumador": True, "profesion": "Bombero"}
    text = cdr.policy_to_cdr(row(lob="LIFE", terms=terms), CTX, TODAY).model_dump_json()
    assert "fumador" not in text and "Bombero" not in text


def test_no_event_carries_a_bank_account():
    for name in EVENTS:
        assert "iban" not in demo_event(name).model_dump_json().lower()


# --- La frontera ---------------------------------------------------------------------------------------------------
def good() -> dict:
    return submitted("property_auto", "PROPERTY")[1].model_dump(mode="json")


@pytest.mark.parametrize(
    ("change", "where"),
    [
        ({"sum_insured": "900000"}, "sum_insured"),
        ({"sum_insured": -1}, "sum_insured"),
        ({"sum_insured": 1.234}, "sum_insured"),
        ({"effective_from": "01/03/2027"}, "effective_from"),
        ({"aprobar": True}, "aprobar"),
        ({"line": None}, "line"),
        ({"received_at": "2027-03-01T09:00:00"}, "received_at"),
    ],
)
def test_what_does_not_follow_the_schema_is_rejected(change, where):
    with pytest.raises(TranslationError) as e:
        cdr.validate("Submission", good() | change)
    assert where in str(e.value)


def test_the_errors_do_not_repeat_the_values():
    with pytest.raises(TranslationError) as e:
        cdr.validate("Submission", good() | {"holder": {"name": "Ana Secreta", "nif": "12345678Z"}})
    assert "Secreta" not in str(e.value) and "12345678Z" not in str(e.value)


def test_an_unknown_entity_is_named():
    with pytest.raises(TranslationError, match="Factura"):
        cdr.validate("Factura", {})


def objects(node):
    if isinstance(node, dict):
        if "properties" in node:
            yield node
        for child in node.values():
            yield from objects(child)
    elif isinstance(node, list):
        for child in node:
            yield from objects(child)


@pytest.mark.parametrize("name", ENTITIES)
def test_the_published_schema_is_as_strict_as_the_code(name):
    found = list(objects(ENTITIES[name].model_json_schema()))
    assert found and all(x["additionalProperties"] is False for x in found)


@pytest.mark.parametrize("name", EVENTS)
def test_what_is_sent_can_be_read_again(name):
    event = demo_event(name).model_dump(mode="json")
    assert event["specversion"] == "1.0" and event["type"] == name
    assert cdr.validate_event(event).model_dump(mode="json") == event


def test_an_event_cannot_carry_another_entity():
    wrong = demo_event("policy.bound").model_dump(mode="json") | {"type": "claim.paid"}
    with pytest.raises(TranslationError):
        cdr.validate_event(wrong)


def test_only_portfolio_events_go_to_eiac():
    assert {e for e in EVENTS if block_of(e) is None} == {"submission.received", "quote.offered"}


@given(st.decimals(0, 10**9, places=2), st.decimals(0, 10**7, places=2))
def test_money_does_not_lose_cents(net, total):
    p = Premium(net=net, total=total)
    assert Premium.model_validate_json(p.model_dump_json()) == p
    assert p.gap == total - net and isinstance(p.net, Decimal)


def test_a_policy_is_a_policy():
    assert isinstance(demo_event("policy.bound").entity(), Policy)
