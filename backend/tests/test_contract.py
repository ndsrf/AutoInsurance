"""Vencimiento, forma de pago, impuestos y personas del contrato (ADR 027)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from conftest import ANA, CARLOS, COMPANY_A, COMPANY_B, case_input, policy
from hypothesis import given
from hypothesis import strategies as st
from test_offers import answers, ended, last_offers, proposal, seen, to_review
from test_renewal_flow import renewing, says
from test_renewals import database, on, pas_api, pay, renew, row, sign  # noqa: F401
from test_workflows import APPROVE, rejected, result, scenario

from aip.contracts import BillingTerms, Charge
from aip.llm.client import from_structured
from aip.llm.schemas import specs_of
from aip.reference import HOLDER_ACCOUNT
from aip.rulebook_files import InvalidPackage, check, dump, parse
from aip.rules import billing, contract, offers, renewals
from aip.rules.form import fields
from aip.services.gateway.simulator import completed

live = pytest.mark.asyncio(loop_scope="session")
TODAY = date.today()
START = date(2027, 1, 15)
IPS, CONSORCIO = (
    Charge(name="IPS", base="prima", rate=0.08),
    Charge(name="Consorcio", base="suma", rate=0.00018),
)
QUARTERLY = BillingTerms(frequency="trimestral", surcharge=0.03, charges=[IPS, CONSORCIO])


# --- Cuánto dura ------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("start", "end", "lasts", "said"),
    [
        (date(2027, 1, 1), date(2027, 12, 31), (12, 0), "12 meses"),
        (date(2027, 1, 1), date(2028, 1, 1), (12, 0), "12 meses"),
        (date(2027, 1, 31), date(2027, 2, 28), (1, 0), "1 mes"),
        (date(2027, 6, 1), date(2027, 6, 10), (0, 9), "9 días"),
        (date(2027, 6, 1), date(2027, 8, 11), (2, 10), "2 meses y 10 días"),
    ],
)
def test_the_length_reads_as_people_say_it(start, end, lasts, said):
    assert billing.length(start, end) == lasts and billing.spoken(start, end) == said


@given(st.dates(date(2024, 1, 1), date(2035, 1, 1)), st.integers(1, 120), st.integers(0, 400))
def test_a_contract_that_starts_later_lasts_the_same(start, months, late):
    end, new = billing.add_months(start, months), start + timedelta(late)
    if start.day <= 28 and new.day <= 28:
        assert billing.length(new, billing.moved(start, end, new)) == (months, 0)
    assert billing.moved(start, end, start) == end


# --- Recibos ------------------------------------------------------------------------------
@given(
    st.integers(5_000, 5_000_000),
    st.integers(0, 50_000_000),
    st.sampled_from(sorted(billing.FREQUENCIES)),
    st.integers(1, 3700),
    st.floats(0, 0.2),
)
def test_receipts_always_add_up_to_the_total(cents, total, frequency, days, surcharge):
    terms = BillingTerms(frequency=frequency, surcharge=surcharge, charges=[IPS, CONSORCIO])
    b = billing.bill(cents / 100, total, terms, START, START + timedelta(days))
    parts = [Decimal(str(r.total)) for r in b.receipts]
    assert sum(parts) == Decimal(str(b.total)) and min(parts) >= 0
    whole = [b.net, b.fractioning, *(amount for _, amount in b.taxes)]
    assert sum(Decimal(str(x)) for x in whole) == Decimal(str(b.total))
    assert [r.number for r in b.receipts] == list(range(1, len(parts) + 1))
    assert all(START <= date.fromisoformat(r.due) < START + timedelta(days + 1) for r in b.receipts)


def test_a_year_paid_quarterly_with_its_taxes():
    b = billing.bill(1000, 500_000, QUARTERLY, START, date(2028, 1, 15))
    # 30 de recargo; el IPS también lo grava: 8 % de 1.030. El Consorcio, 0,18 por mil de 500.000.
    assert (b.net, b.fractioning, b.taxes) == (1000, 30, [("IPS", 82.4), ("Consorcio", 90)])
    assert b.total == 1202.4 and [r.total for r in b.receipts] == [300.6] * 4
    assert [r.due for r in b.receipts] == ["2027-01-15", "2027-04-15", "2027-07-15", "2027-10-15"]


@pytest.mark.parametrize(
    ("frequency", "end", "net", "receipts"),
    [
        ("anual", date(2027, 7, 15), 600, 1),  # seis meses, media prima
        ("anual", date(2030, 1, 15), 3600, 3),  # tres años, una prima cada año
        ("trimestral", date(2027, 3, 15), 200, 1),  # dos meses, menos de un trimestre
        ("mensual", date(2027, 3, 15), 200, 2),
    ],
)
def test_the_premium_is_charged_for_the_time_covered(frequency, end, net, receipts):
    b = billing.bill(1200, 0, BillingTerms(frequency=frequency), START, end)
    assert (b.net, len(b.receipts)) == (net, receipts)


def test_a_receipt_has_its_own_reference():
    assert billing.split_reference("POL-2026-8801-R2") == ("POL-2026-8801", 2)
    assert billing.split_reference("POL-2026-8801") == ("POL-2026-8801", None)
    assert billing.receipt_reference("POL-1", 1) == "POL-1"
    assert billing.receipt_reference("POL-1", 3) == "POL-1-R3"


# --- Qué frena y qué ve una persona ---------------------------------------------------------
def read(kind: str = "PROPERTY", package=COMPANY_A, **over):
    data = scenario("life_auto" if kind == "LIFE" else "property_auto") | {"efecto": "2027-01-15"} | over
    return from_structured(kind, data, fields(kind, package))


@pytest.mark.parametrize(
    ("over", "why"),
    [
        ({"efecto": None, "vencimiento": "2027-07-15"}, "Falta la fecha de efecto"),
        ({"vencimiento": "2027-01-15"}, "posterior a la fecha de efecto"),
        ({"vencimiento": "2037-02-15"}, "más de 10 años"),
        ({"iban_tomador": "ES9121000418450200051333"}, "no es válido"),
    ],
)
def test_what_nobody_can_approve(over, why):
    line = COMPANY_A.section("property")
    assert why in contract.blocker(read(**over), line)
    assert any(why in r for r in contract.reviews(read(**over), line, 0.85))


def test_a_payment_the_company_does_not_offer():
    line = COMPANY_B.section("property")
    assert "no admite el pago mensual" in contract.blocker(
        read(package=COMPANY_B, forma_pago="mensual"), line
    )
    assert contract.blocker(read(package=COMPANY_B, forma_pago="semestral"), line) is None


def test_ten_years_do_not_limit_a_life_policy():
    ex = read("LIFE", vencimiento="2047-01-15")
    line = COMPANY_A.section("life")
    assert contract.blocker(ex, line) is None
    assert "240 meses" in contract.reviews(ex, line, 0.85)[0]


@pytest.mark.parametrize(
    ("end", "reviewed"), [("2027-04-15", False), ("2027-03-15", True), ("2028-02-15", True)]
)
def test_the_company_says_how_long_a_policy_may_last(end, reviewed):
    assert bool(contract.reviews(read(vencimiento=end), COMPANY_A.section("property"), 0.85)) is reviewed


def test_another_insured_person_needs_consent_and_a_nif():
    line, other = COMPANY_A.section("life"), {"persona_asegurada": "Nuria Campos Rey"}
    assert contract.reviews(read("LIFE", **other), line, 0.85) == [contract.CONSENT]
    assert contract.reviews(read("LIFE"), line, 0.85) == []
    needed = {s.name for s in fields("LIFE", COMPANY_A, scenario("life_auto") | other) if s.critical}
    assert "nif_asegurado" in needed
    assert "nif_asegurado" not in {
        s.name for s in fields("LIFE", COMPANY_A, scenario("life_auto")) if s.critical
    }


def test_the_same_nif_is_the_same_person_however_it_is_written():
    data = scenario("life_auto")
    ex = read("LIFE", persona_asegurada="A. García", nif_asegurado=data["nif"])
    assert contract.reviews(ex, COMPANY_A.section("life"), 0.85) == []


def test_a_case_from_before_is_never_asked_for_the_contract():
    ex = from_structured("LIFE", scenario("life_auto"))
    assert contract.reviews(ex, COMPANY_A.section("life"), 0.85) == []
    old = fields("LIFE", COMPANY_A, contract=False)
    assert not {s.name for s in old} & {"persona_asegurada", "vencimiento"}


@pytest.mark.parametrize("kind", ["PROPERTY", "LIFE", "CIBER"])
def test_the_completed_example_does_not_invent_a_contract(kind):
    own = [f for f in fields(kind, COMPANY_A) if f.name not in {x.name for x in specs_of(kind)}]
    data = completed(kind, "SOL-1", {"tomador": "Eva Ruiz"}, own)
    assert data.get("persona_asegurada") == ("Eva Ruiz" if kind == "LIFE" else None)
    assert not {"vencimiento", "forma_pago", "iban_tomador"} & set(data)


# --- Reglas de la Compañía ---------------------------------------------------------------------
@pytest.mark.parametrize(
    ("change", "why"),
    [
        ("duracion_meses: {minimo: 12, maximo: 6}", "duracion_meses"),
        ("formas_de_pago: {anual: 0.02}", "no lleva recargo"),
        ("formas_de_pago: {quincenal: 0.02}", "formas_de_pago"),
        ("impuestos: [{nombre: IPS, sobre: sueldo, vale: 0.08}]", "impuestos"),
        ("impuestos: [{nombre: IPS, sobre: prima, vale: 8}]", "es una proporción"),
    ],
)
def test_conditions_that_make_no_sense_are_rejected(change, why):
    files = dump(COMPANY_A)
    path = next(p for p in files if p.endswith("ramos/property/condiciones.yaml"))
    key = change.split(":")[0]
    kept, skipping = [], False
    for text in files[path].splitlines():
        skipping = text.startswith(f"{key}:") or (skipping and text[:1] in (" ", "-"))
        if not skipping:
            kept.append(text)
    files[path] = "\n".join([*kept, change, ""])
    with pytest.raises(InvalidPackage, match=why):
        check(parse(files))


def test_a_package_without_the_new_conditions_keeps_its_digest():
    raw = COMPANY_A.model_dump(mode="json")
    for line in raw["ramos"]:
        for name in ("duracion_meses", "formas_de_pago", "impuestos"):
            line["condiciones"].pop(name)
    old = type(COMPANY_A).model_validate(raw)
    assert old.section("property").condiciones.payments == {"anual": 0}
    again = type(COMPANY_A).model_validate(old.model_dump(mode="json"))
    assert again.digest() == old.digest() != COMPANY_A.digest()


# --- La Oferta -------------------------------------------------------------------------------------
def test_the_message_says_what_is_paid_and_when():
    p = proposal(
        effective_from="2027-01-15", effective_to="2028-01-15", sum_insured=500_000, payment=QUARTERLY
    )
    said = offers.text("SOL-1", 1, p, p.deductible, "2027-02-01T12:00:00+00:00")
    b = offers.billing(p, p.premium)
    for piece in (
        "Vencimiento: 15/01/2028",
        "Recargo por pago trimestral",
        "IPS: ",
        "Total a pagar",
        "en 4 recibos",
    ):
        assert piece in said, piece
    assert offers.quotes(p, p.deductible)[0].total != b.total
    assert "en total con impuestos y recargos" in said


# --- El recorrido completo ----------------------------------------------------------------------------
async def begun(h, name: str = "property_auto", kind: str = "PROPERTY", **over):
    inp = case_input(kind, "SOL", scenario(name) | over)
    return await h.start("LineUnderwritingWorkflow", inp, inp.case_id)


@live
async def test_the_policy_carries_what_the_broker_accepted(harness):
    handle = await begun(harness, "property_quarterly")
    await seen(harness, "OFFER_SENT")
    offer = last_offers(harness)[-1]
    text = harness.world.mails["offer-1"]
    assert "en 4 recibos" in text and "Impuesto sobre las Primas de Seguros" in text
    assert HOLDER_ACCOUNT not in text and HOLDER_ACCOUNT[-4:] in text
    await answers(harness, handle, "Aceptamos la oferta 1.")
    assert await ended(handle) == "PENDING_SIGNATURE"
    made = harness.world.pas["policy"]
    assert made["effective_to"] == offer["effective_to"]
    assert made["billing"] == offer["billing"] and len(made["billing"]["receipts"]) == 4
    assert made["premium"] == offer["premium"] and made["iban"] == HOLDER_ACCOUNT
    assert not {"forma_pago", "iban_tomador", "vencimiento"} & set(made["terms"])


@live
async def test_accepting_late_moves_the_dates_and_not_the_price(harness):
    """El efecto pedido ya ha pasado: la póliza dura lo mismo desde hoy."""
    handle = await begun(
        harness, efecto=on(-40), vencimiento=billing.add_months(TODAY - timedelta(40), 6).isoformat()
    )
    await seen(harness, "OFFER_SENT")
    offer = last_offers(harness)[-1]
    await answers(harness, handle, "Aceptamos la oferta 1.")
    await ended(handle)
    made = harness.world.pas["policy"]
    start, end = (date.fromisoformat(made[k]) for k in ("effective_from", "effective_to"))
    assert start >= TODAY and 180 <= (end - start).days <= 185
    assert made["billing"]["total"] == offer["billing"]["total"]
    assert made["billing"]["receipts"][0]["due"] == made["effective_from"]


@live
async def test_a_short_policy_is_seen_by_a_person_and_costs_its_part(harness):
    handle = await begun(harness, "property_temporary")
    assert "2 meses" in " ".join(await to_review(harness, handle))
    await harness.update(handle, ANA, "submit_decision", APPROVE)
    await seen(harness, "OFFER_SENT")
    offer = last_offers(harness)[-1]
    assert offer["billing"]["net"] == pytest.approx(offer["premium"] / 6, abs=0.01)
    assert len(offer["billing"]["receipts"]) == 1
    await handle.terminate()


@live
async def test_a_wrong_account_is_corrected_before_offering(harness):
    handle = await begun(harness, iban_tomador="ES9121000418450200051333")
    assert "no es válido" in " ".join(await to_review(harness, handle))
    assert "IBAN" in await rejected(harness, handle, ANA, APPROVE)
    await harness.update(handle, ANA, "correct_fields", {"iban_tomador": HOLDER_ACCOUNT})
    await seen(harness, "FIELDS_CORRECTED")
    await handle.terminate()


@live
async def test_another_insured_person_reaches_the_policy(harness):
    handle = await begun(harness, "life_other_insured", "LIFE")
    assert contract.CONSENT in await to_review(harness, handle)
    await harness.update(handle, ANA, "submit_decision", APPROVE)
    if await handle.query("get_status") == "PENDING_REVIEW":
        await harness.update(handle, CARLOS, "submit_decision", APPROVE)
    assert (await result(handle)).status == "PENDING_SIGNATURE"
    made = harness.world.pas["policy"]
    assert (made["insured_name"], made["insured_nif"]) == ("Nuria Campos Rey", "45678901G")
    assert made["beneficiaries"].startswith("Cónyuge")
    assert "nif_asegurado" not in made["terms"]


@live
async def test_a_renewal_keeps_the_payment_the_people_and_the_account(harness):
    people = {"insured_name": "Eva Ruiz", "iban": "ES91 **** 1332", "billing": {"frequency": "semestral"}}
    handle = await renewing(harness, **people)
    await seen(harness, "OFFER_SENT")
    text = harness.world.mails["offer-1"]
    assert "Eva Ruiz" in text and "ES91 **** 1332" in text and "semestral" in text
    await says(harness, handle, "Aceptamos la oferta 1.")
    assert await ended(handle) == "PENDING_SIGNATURE"
    made = harness.world.pas["renewal"]
    assert made["billing"]["frequency"] == "semestral" and made.get("iban") is None
    start, end = (date.fromisoformat(made[k]) for k in ("effective_from", "effective_to"))
    assert billing.length(start, end) == (12, 0)


@live
async def test_taxes_are_not_booked_as_premium(harness):
    harness.world.receivable = {"expected": 3200.0, "taxes": 200.0}
    inp = case_input("PREMIUM", "PRI", scenario("premium_confirmed"))
    assert (
        await result(await harness.start("PremiumReconciliationWorkflow", inp, inp.case_id))
    ).status == "PREMIUM_PAID"
    assert harness.world.ledger == {"700-PRIMAS": 3000.0, "475-IMPUESTOS": 200.0}


# --- PAS -------------------------------------------------------------------------------------------------
def bill(premium: float = 1000, start: date = TODAY, **kw) -> dict:
    return (
        billing.bill(premium, 0, QUARTERLY, start, billing.add_months(start, 12)).model_dump(mode="json") | kw
    )


async def issue(c, start: date = TODAY, **over) -> dict:
    body = {
        "lob": "PROPERTY", "broker_id": "BRK-ATLAS", "holder_name": "Imprenta Triana SL", "holder_nif": "B41220019",
        "terms": {"suma_asegurada": 500_000}, "premium": 1000, "effective_from": start.isoformat(),
        "effective_to": billing.add_months(start, 12).isoformat(), "source_case": f"SOL-{uuid.uuid4().hex[:6]}",
        "iban": HOLDER_ACCOUNT, "billing": bill(start=start),
    } | over  # fmt: skip
    made = await c.post("/policies", json=body, headers={"Idempotency-Key": uuid.uuid4().hex})
    assert made.status_code == 201, made.text
    return made.json()


async def test_the_account_never_leaves_the_pas_whole(database, pas_api):  # noqa: F811
    made = await issue(pas_api)
    listed = await pas_api.get("/policies")
    assert HOLDER_ACCOUNT not in listed.text and made["iban"].endswith(HOLDER_ACCOUNT[-4:])
    assert made["effective_to"] == billing.add_months(TODAY, 12).isoformat()


async def test_each_receipt_is_collected_once(database, pas_api):  # noqa: F811
    p = await issue(pas_api)
    await sign(pas_api, p["id"])
    first, second = (r["total"] for r in p["billing"]["receipts"][:2])
    assert (await pay(pas_api, p["id"], first)).json()["premium_paid"] is False
    assert (await pay(pas_api, f"{p['id']}-R1", first)).status_code == 409  # el mismo, dicho de otra manera
    due = (await pas_api.get(f"/receivables/{p['id']}-R2")).json()
    assert (due["expected"], due["receipt"], due["receipts"], due["paid"]) == (second, 2, 4, False)
    for n in (2, 3, 4):
        assert (await pay(pas_api, f"{p['id']}-R{n}", second)).status_code == 200
    now = (await pas_api.get(f"/policies/{p['id']}")).json()
    assert now["status"] == "PREMIUM_PAID" and all(r["paid_at"] for r in now["billing"]["receipts"])
    assert (await pas_api.get(f"/receivables/{p['id']}-R5")).status_code == 404


async def test_up_to_date_is_not_having_overdue_receipts(database, pas_api):  # noqa: F811
    p = await issue(pas_api)
    assert not p.get("up_to_date")
    await pay(pas_api, p["id"], p["billing"]["receipts"][0]["total"])
    assert (await pas_api.get(f"/policies/{p['id']}")).json()["up_to_date"]
    late = await issue(pas_api, TODAY - timedelta(120))
    await pay(pas_api, late["id"], late["billing"]["receipts"][0]["total"])
    assert not (await pas_api.get(f"/policies/{late['id']}")).json()["up_to_date"]


@pytest.mark.parametrize(
    "over", [{"billing": bill(total=1)}, {"billing": bill(receipts=[])}, {"effective_to": TODAY.isoformat()}]
)
async def test_the_pas_refuses_what_does_not_add_up(database, pas_api, over):  # noqa: F811
    with pytest.raises(AssertionError, match="detail"):
        await issue(pas_api, **over)


async def test_an_endorsement_pays_the_taxes_of_its_policy(database, pas_api):  # noqa: F811
    p = await issue(pas_api)
    await sign(pas_api, p["id"])
    change = {"changes": {"suma_asegurada": 600_000}, "premium_delta": 100, "source_case": "SUP-1"}
    made = await pas_api.post(
        f"/policies/{p['id']}/endorsements", json=change, headers={"Idempotency-Key": "suplemento"}
    )
    due = (await pas_api.get(f"/receivables/{made.json()['id']}")).json()
    assert (due["expected"], due["taxes"]) == (126, 26)  # 8 % de 100 y 0,18 por mil de 100.000


async def test_the_new_period_brings_its_receipts_and_keeps_the_account(database, pas_api):  # noqa: F811
    people = {
        "iban": {"iban": HOLDER_ACCOUNT},
        "insured_name": "Eva Ruiz",
        "billing": bill(start=TODAY - timedelta(365)),
    }
    database.seed(row(effective_to=TODAY - timedelta(1), **people))
    made = (await renew(pas_api, TODAY, billing=bill(700), insured_name="Eva Ruiz Gil")).json()
    await sign(pas_api, made["id"])
    p = (await pas_api.get("/policies/POL-2026-1007")).json()
    assert p["billing"]["net"] == 700 and p["insured_name"] == "Eva Ruiz Gil"
    assert p["iban"].endswith(HOLDER_ACCOUNT[-4:])


async def test_an_endorsement_recalculates_the_receipts_of_the_coming_period(database, pas_api):  # noqa: F811
    p = await issue(pas_api, TODAY - timedelta(300))
    start = date.fromisoformat(p["effective_to"]) + timedelta(1)
    body = {
        "terms": p["terms"], "premium": 700, "deductible": 0, "rules_version": "v1", "source_case": "REN-1",
        "effective_from": start.isoformat(), "effective_to": billing.add_months(start, 12).isoformat(),
        "billing": bill(700, start),
    }  # fmt: skip
    await sign(pas_api, p["id"])
    url = f"/policies/{p['id']}"
    r = await pas_api.post(f"{url}/renewals", json=body, headers={"Idempotency-Key": "renovacion"})
    assert r.status_code == 201, r.text
    change = {"changes": {"suma_asegurada": 600_000}, "premium_delta": 100, "source_case": "SUP-1"}
    e = await pas_api.post(f"{url}/endorsements", json=change, headers={"Idempotency-Key": "suplemento"})
    await sign(pas_api, e.json()["id"])
    (coming,) = (await pas_api.get("/renewals", params={"policy_id": p["id"]})).json()
    assert coming["billing"]["net"] == 800 and dict(coming["billing"]["taxes"])["Consorcio"] == 108


# --- Renovaciones ---------------------------------------------------------------------------------------------
def test_a_temporary_policy_simply_ends():
    soon = TODAY + timedelta(30)
    assert not renewals.is_due(soon, TODAY, COMPANY_A, billing.add_months(soon, -6))
    # Del 1 de enero al 31 de diciembre son 364 días y es un año.
    assert renewals.is_due(soon, TODAY, COMPANY_A, billing.add_months(soon + timedelta(1), -12))


def test_several_years_count_in_the_claims_ratio_and_in_the_age():
    p = policy("POL-2026-1010") | {"effective_from": on(-1000), "effective_to": on(95), "premium": 500}
    claims = [{"status": "PAID", "amount": 1500, "occurred": on(-10)}]
    assert renewals.claims_record(claims, p).ratio == 1
    ex = renewals.policy_extraction(p, fields("LIFE", COMPANY_A))
    assert ex.val("edad") == p["terms"]["edad"] + 3 and ex.fields["edad"].note == renewals.AGED
