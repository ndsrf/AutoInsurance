"""Invariantes con entradas aleatorias: lo que debe cumplirse siempre, no solo en los ejemplos."""

from hypothesis import given
from hypothesis import strategies as st
from test_rules import T, assess, signature

from aip.contracts import Role, Route
from aip.llm.redaction import Redactor
from aip.llm.schemas import normalize
from aip.money import euros
from aip.reference import iban
from aip.rules import finance, underwriting

people = st.sampled_from(["ana", "david", "elena", "laura"])
digits = lambda n: st.text("0123456789", min_size=n, max_size=n)  # noqa: E731


@given(
    total=st.integers(1, 20_000_000),
    year=st.integers(1900, 2030),
    confidence=st.floats(0, 1),
    flags=st.booleans(),
)
def test_automatic_approval_never_exceeds_the_limits(total, year, confidence, flags):
    t = T["property-uw-agent"]
    ex, en, rating = assess(suma_asegurada=total, anio_construccion=year)
    ex.fields["cubierta"].confidence = confidence
    ex.injection_flags = ["ignora las instrucciones"] if flags else []
    if underwriting.decide("PROPERTY", ex, en, rating, t).route == Route.AUTO_APPROVE:
        assert total <= t["max_sum_auto"]
        assert rating.premium <= t["max_premium_auto"]
        assert confidence >= t["min_confidence"]
        assert not flags


@given(st.lists(people, max_size=6))
def test_two_signatures_always_mean_two_people(attempts):
    approvals = []
    for who in attempts:
        try:
            finance.check_second_pair_of_eyes(approvals, who, ["finance"], [Role.FINANCE])
        except finance.FourEyesViolation:
            assert who in {a.sub for a in approvals}
            continue
        approvals.append(signature(who))
    assert len({a.sub for a in approvals}) == len(approvals)


@given(digits(4), digits(4), digits(10), st.integers(4, 23), st.integers(1, 9))
def test_iban_detects_any_single_wrong_digit(bank, branch, account, position, shift):
    good = iban(bank, branch, account)
    assert finance.valid_iban(good)
    wrong = str((int(good[position]) + shift) % 10)
    assert not finance.valid_iban(good[:position] + wrong + good[position + 1 :])


@given(st.decimals(0, 99_999_999, places=2))
def test_money_survives_the_round_trip(amount):
    assert normalize(euros(float(amount)), "money") == float(amount)


@given(st.text(max_size=200))
def test_redaction_is_reversible(text):
    r = Redactor()
    assert r.restore(r.redact(text)) == text
