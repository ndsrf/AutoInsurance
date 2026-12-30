"""Renovaciones: qué se detecta, qué se propone y cuándo entra en vigor el periodo nuevo."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest import mock

import httpx
import pytest
from conftest import ANA, COMPANY_A, COMPANY_B, LAURA, policy
from hypothesis import given
from hypothesis import strategies as st
from test_dashboard import ROSA
from test_model_support import Database, http_to, with_rules

from aip import config, renewals
from aip.activities import core
from aip.contracts import ClaimsRecord, Gap, RenewalOutcome, Route
from aip.db import Case, Endorsement, Policy
from aip.lookups import LINE_LOOKUPS
from aip.reference import SEED_POLICIES
from aip.rulebook import section_of
from aip.rules import renewals as rules
from aip.rules.form import fields
from aip.rules.requests import automatic_request
from aip.rules.underwriting import risk_values
from aip.security.identity import authenticated
from aip.services import evaluation, pas
from aip.services.common import db
from aip.services.gateway.app import app

TODAY = date.today()
FUNCTIONS = {"domain": evaluation.exposure, "actuarial/mortality": evaluation.mortality}


def on(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


def looked_up(package, kind, values):
    found = {}
    for use in package.section(section_of(kind)).consultas:
        if (value := use.argument(values)) is None:
            continue
        path = LINE_LOOKUPS[use.consulta].path
        ask = FUNCTIONS.get(path) or getattr(evaluation, path)
        found[use.consulta] = ask(*value) if isinstance(value, list | tuple) else ask(value)
    return {"lookups": found}


def proposed(p, claims=(), package=COMPANY_A, added=0):
    """La propuesta entera, como la calcula el workflow. `claims`: (estado, importe, hace cuántos días)."""
    record = rules.claims_record([{"status": s, "amount": a, "occurred": on(-d)} for s, a, d in claims], p)
    ex = rules.policy_extraction(p, fields(p["lob"], package))
    found = rules.with_own_claims(looked_up(package, p["lob"], risk_values(ex)), record)
    _, proposal, decision = rules.propose(p["lob"], ex, found, p, record, package, package, 0.85, added)
    return proposal, decision


@pytest.fixture
def seeded() -> dict:
    """La póliza de muestra que se renueva sin cambios."""
    return policy("POL-2026-1007") | {"premium_paid_at": on(-280)}


# --- Fechas -----------------------------------------------------------------------
@pytest.mark.parametrize(
    ("expires", "limit"),
    [
        (date(2027, 3, 25), date(2027, 1, 25)),
        (date(2027, 1, 15), date(2026, 11, 15)),
        (date(2027, 4, 30), date(2027, 2, 28)),  # febrero no tiene día 30
        (date(2028, 4, 30), date(2028, 2, 29)),
    ],
)
def test_notice_is_two_calendar_months(expires, limit):
    assert rules.notice_limit(expires) == limit


@given(st.dates(date(2020, 1, 1), date(2060, 1, 1)))
def test_the_notice_never_comes_before_the_search(expires):
    """El plazo mínimo que admiten las reglas deja siempre algún día para decidir."""
    assert timedelta(days=59) <= expires - rules.notice_limit(expires) <= timedelta(days=62)


@pytest.mark.parametrize(("days", "due"), [(-1, False), (0, True), (90, True), (91, False)])
def test_the_company_says_when_to_look(days, due):
    assert rules.is_due(TODAY + timedelta(days=days), TODAY, COMPANY_A) is due
    assert not rules.is_due(TODAY, TODAY, COMPANY_A.model_copy(update={"renovaciones": None}))


def test_the_next_period_follows_without_a_gap():
    assert rules.next_period(date(2027, 3, 25)) == (date(2027, 3, 26), date(2028, 3, 25))


# --- Siniestros ----------------------------------------------------------------------
def test_only_the_claims_of_the_period_count(seeded):
    found = rules.claims_record(
        [
            {"status": "PAID", "amount": 100, "occurred": on(-10)},
            {"status": "PENDING_REVIEW", "amount": 220, "occurred": on(-5)},
            {"status": "SIU", "amount": 9000, "occurred": on(-5)},
            {"status": "REJECTED", "amount": 500, "occurred": on(-5)},
            {"status": "PAID", "amount": 700, "occurred": on(-400)},
        ],
        seeded,
    )
    assert found == ClaimsRecord(count=2, amount=320, ratio=0.5, open=1, siu=1)


def test_our_claims_and_the_external_source_are_not_added():
    known = {"lookups": {"siniestralidad": {"count": 1, "years": 3}, "catastro": {"found": True}}}
    more = rules.with_own_claims(known, ClaimsRecord(count=2))
    assert more["lookups"]["siniestralidad"] == {"count": 2, "years": 3}
    assert rules.with_own_claims(known, ClaimsRecord(count=1)) == known
    assert rules.with_own_claims({}, ClaimsRecord(count=2)) == {}


# --- Propuesta --------------------------------------------------------------------------
def test_a_quiet_policy_is_renewed_without_a_person(seeded):
    found, decision = proposed(seeded)
    assert found.outcome == RenewalOutcome.RENEW and decision.route == Route.AUTO_APPROVE
    assert found.premium == 663 and found.loading == 0 and found.deductible == seeded["deductible"]


def test_a_big_change_of_premium_needs_a_person(seeded):
    found, decision = proposed(seeded | {"premium": 500})
    assert found.outcome == RenewalOutcome.RENEW and decision.route == Route.HUMAN_REVIEW
    assert any("La prima cambia" in r for r in decision.reasons)


def test_claims_bring_other_terms(seeded):
    """Un recargo y una Franquicia mayor, cada uno de su criterio. Los firma una persona."""
    found, decision = proposed(seeded, [("PAID", 300, 100), ("PAID", 250, 50)])
    assert found.outcome == RenewalOutcome.CHANGE and decision.route == Route.HUMAN_REVIEW
    base, _ = proposed(seeded | {"premium": 5000}, [("PAID", 1, 100), ("PAID", 1, 50)])
    assert found.loading == 0.2 and found.premium == round(base.premium * 1.2, 2)
    assert (found.deductible_before, found.deductible) == (300, 600)
    assert all("Propuesta de cambiar condiciones. " in r for r in decision.reasons[:2])


def test_a_higher_deductible_is_kept(seeded):
    found, _ = proposed(seeded | {"deductible": 1000}, [("PAID", 300, 100), ("PAID", 250, 50)])
    assert found.deductible == 1000


def test_too_many_claims_propose_not_to_renew(seeded):
    found, decision = proposed(seeded, [("PAID", 900, 100), ("PAID", 900, 60), ("PAID", 900, 50)])
    assert found.outcome == RenewalOutcome.LAPSE and decision.route == Route.HUMAN_REVIEW
    assert decision.reasons[0].startswith("Propuesta de no renovar. ")
    assert found.premium and found.loading == 0  # la que saldría si alguien decide renovar


def test_each_company_has_its_own_criteria(seeded):
    claims = [("PAID", 100, 100)]
    assert proposed(seeded, claims)[0].outcome == RenewalOutcome.RENEW
    other, _ = proposed(seeded, claims, COMPANY_B)
    assert other.outcome == RenewalOutcome.CHANGE and other.loading == 0.1 and other.deductible == 500


def test_what_would_be_rejected_today_is_not_renewed_without_a_person(seeded):
    terms = seeded["terms"] | {"actividad": "Pirotecnia"}
    found, decision = proposed(seeded | {"terms": terms})
    assert found.outcome == RenewalOutcome.LAPSE and decision.route == Route.HUMAN_REVIEW


def test_a_retired_line_is_not_renewed(seeded):
    ex = rules.policy_extraction(seeded, fields("PROPERTY", COMPANY_A))
    now = COMPANY_A.model_copy(update={"ramos": [x for x in COMPANY_A.ramos if x.id != "property"]})
    found = looked_up(COMPANY_A, "PROPERTY", risk_values(ex))
    _, proposal, decision = rules.propose("PROPERTY", ex, found, seeded, ClaimsRecord(), COMPANY_A, now, 0.85)
    assert proposal.outcome == RenewalOutcome.LAPSE
    assert decision.reasons[0] == "Propuesta de no renovar. La Compañía ya no ofrece este ramo"


def test_coverages_added_by_an_endorsement_keep_their_price(seeded):
    base, _ = proposed(seeded)
    more, _ = proposed(seeded, added=2)
    rate = COMPANY_A.section("property").prima.recargo_por_cobertura
    assert more.premium == round(base.premium * (1 + 2 * rate), 2)


def test_the_chosen_deductible_keeps_its_discount(seeded):
    """Quien eligió otra Franquicia al contratar no paga al renovar como si tuviera la del ramo."""
    base, _ = proposed(seeded | {"deductible": 150})
    chosen, _ = proposed(seeded | {"deductible": 500})
    assert (base.premium, chosen.premium) == (663, round(663 * 0.93, 2))


@pytest.mark.parametrize(
    ("deductible", "outcome", "offered"),
    [
        (150, "RENEW", {500: 93.0, 1000: 87.0}),
        (500, "RENEW", {150: 107.53, 1000: 93.55}),
        (500, "CHANGE", {1000: 93.55}),
        (300, "RENEW", {500: 93.0, 1000: 87.0}),  # el ramo no la tiene: solo mayores
    ],
)
def test_other_deductibles_never_undo_a_change(deductible, outcome, offered):
    raw = COMPANY_A.model_copy(deep=True)
    raw.section("property").prima.prima_minima = 1
    found = rules.options(100, deductible, RenewalOutcome(outcome), raw, "PROPERTY")
    assert {q.deductible: q.premium for q in found} == offered


def test_what_the_policy_does_not_keep_is_asked():
    p = policy("POL-2026-1010") | {"premium_paid_at": on(-280)}
    specs = fields("LIFE", COMPANY_A)
    ex = rules.policy_extraction(p, specs)
    assert ex.val("edad") == p["terms"]["edad"] + 1  # ha pasado un año
    assert ex.fields["fumador"].gap == Gap.ABSENT
    found, decision = proposed(p)
    assert found.premium is None and decision.route == Route.HUMAN_REVIEW
    assert automatic_request("LIFE", ex, decision.reasons, specs) == ["fumador"]


def test_a_correction_survives_a_change_in_the_policy(seeded):
    specs = fields("PROPERTY", COMPANY_A)
    ex = rules.policy_extraction(seeded, specs)
    ex.fields["proteccion"] = ex.fields["proteccion"].model_copy(
        update={"value": "BIEs", "note": "Corregido a mano"}
    )
    later = seeded | {"terms": seeded["terms"] | {"suma_asegurada": 700_000, "proteccion": "Extintores"}}
    fresh = rules.up_to_date(ex, later, specs)
    assert (fresh.val("suma_asegurada"), fresh.val("proteccion")) == (700_000, "BIEs")


def test_the_seeds_show_every_proposal():
    """Las pólizas de muestra enseñan cada propuesta y una petición al bróker."""
    outcomes = []
    for seed in SEED_POLICIES[-4:]:
        p = policy(seed["id"]) | {"premium_paid_at": on(-280)}
        claims = [("PAID", amount, -day) for day, amount in seed.get("claims", ())]
        outcomes.append(proposed(p, claims)[0].outcome)
    assert outcomes == ["RENEW", "CHANGE", "LAPSE", "RENEW"]


def test_too_late_not_to_renew():
    assert rules.lapse_blocker(date(2027, 1, 25), "2027-01-25", "2027-03-25") is None
    assert "25/01/2027" in rules.lapse_blocker(date(2027, 1, 26), "2027-01-25", "2027-03-25")
    assert rules.lapse_blocker(date(2027, 3, 26), "2027-01-25", "2027-03-25") is None


# --- PAS --------------------------------------------------------------------------------
def row(seed_id: str = "POL-2026-1007", **over) -> Policy:
    p = policy(seed_id)
    common = {k: p[k] for k in ("id", "lob", "broker_id", "holder_name", "holder_nif", "terms")}
    return Policy(
        **common
        | {
            "premium": Decimal(p["premium"]),
            "deductible": Decimal(p["deductible"]),
            "effective_from": date.fromisoformat(p["effective_from"]),
            "effective_to": date.fromisoformat(p["effective_to"]),
            "signed_at": datetime.now(UTC) - timedelta(days=280),
            "premium_paid_at": datetime.now(UTC) - timedelta(days=280),
            "status": "PREMIUM_PAID",
            "rules_version": "v1",
        }
        | over
    )


@pytest.fixture
def database() -> Database:
    return Database()


@pytest.fixture
async def pas_api(database):
    """El PAS de verdad, sobre SQLite y sin credencial."""

    async def session():
        async with database.session() as s:
            yield s

    pas.app.dependency_overrides |= {db: session, pas.write[0].dependency: lambda: None}
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=pas.app), base_url="http://pas") as c:
            yield c
    finally:
        pas.app.dependency_overrides.clear()


async def renew(c, start: date, key="clave-de-prueba", **over):
    body = {
        "terms": {"suma_asegurada": 650_000, "coberturas": ["Incendio"]},
        "premium": 700,
        "deductible": 600,
        "effective_from": start.isoformat(),
        "effective_to": (start + timedelta(365)).isoformat(),
        "rules_version": "v2",
        "source_case": "REN-1",
    }
    url = "/policies/POL-2026-1007/renewals"
    return await c.post(url, json=body | over, headers={"Idempotency-Key": key})


async def sign(c, reference: str) -> None:
    assert (await c.post(f"/demo/sign/{reference}", json={"action": "SIGN"})).status_code == 200


async def pay(c, reference: str, amount: float):
    headers = {"Idempotency-Key": f"cobro-{reference}"}
    return await c.post(
        f"/receivables/{reference}/payment", json={"amount": amount, "source_case": "PRI-1"}, headers=headers
    )


async def test_a_signed_renewal_waits_for_its_period(database, pas_api):
    database.seed(row())
    made = (await renew(pas_api, TODAY + timedelta(86))).json()
    assert made["status"] == "PENDING_SIGNATURE" and made["id"].startswith("RNV-")
    await sign(pas_api, made["id"])
    now = (await pas_api.get("/policies/POL-2026-1007")).json()
    assert now["premium"] == 640 and now["effective_to"] == on(85)


async def test_the_new_period_starts_by_itself(database, pas_api):
    """El último día sigue la de antes; al siguiente, las condiciones nuevas. Un siniestro de antes conserva las suyas."""
    ended = TODAY - timedelta(1)
    database.seed(row(effective_to=ended))
    made = (await renew(pas_api, TODAY)).json()
    unsigned = (await pas_api.get("/policies/POL-2026-1007")).json()
    assert not unsigned["in_force"] and unsigned["premium"] == 640
    await sign(pas_api, made["id"])
    p = (await pas_api.get("/policies/POL-2026-1007")).json()
    assert p["in_force"] and p["premium"] == 700 and p["deductible"] == 600 and p["rules_version"] == "v2"
    assert p["status"] == "SIGNED" and p["premium_paid_at"] is None and p["signed_at"]
    before = (await pas_api.get("/policies/POL-2026-1007", params={"on": ended.isoformat()})).json()
    assert before["deductible"] == 300 and before["effective_to"] == ended.isoformat()
    assert before["terms"]["suma_asegurada"] == 600_000


@pytest.mark.parametrize("reference", ["POL-2026-1007", None])
async def test_the_premium_is_collected_once(database, pas_api, reference):
    """Se pague con el número de la póliza o con el de la renovación."""
    database.seed(row(effective_to=TODAY - timedelta(1)))
    made = (await renew(pas_api, TODAY)).json()
    await sign(pas_api, made["id"])
    assert (await pay(pas_api, reference or made["id"], 700)).status_code == 200
    other = made["id"] if reference else "POL-2026-1007"
    assert (await pay(pas_api, other, 700)).status_code == 409
    assert (await pas_api.get("/policies/POL-2026-1007")).json()["status"] == "PREMIUM_PAID"


async def test_a_period_is_renewed_once(database, pas_api):
    database.seed(row())
    start = TODAY + timedelta(86)
    first = await renew(pas_api, start)
    again = await renew(pas_api, start)
    assert again.json()["id"] == first.json()["id"] and again.json()["replayed"]
    assert (await renew(pas_api, start, key="otra-clave")).status_code == 409
    assert (await renew(pas_api, start + timedelta(1), key="con-hueco")).status_code == 409


async def test_an_endorsement_reaches_the_coming_period(database, pas_api):
    """Firmado entre la oferta y el vencimiento: el periodo nuevo también lo lleva."""
    change = Endorsement(
        id="END-1", policy_id="POL-2026-1007", status="PENDING_SIGNATURE", premium_delta=Decimal(50),
        changes={"suma_asegurada": 800_000},
    )  # fmt: skip
    database.seed(row())
    database.seed(change)
    await renew(pas_api, TODAY + timedelta(86))
    await sign(pas_api, "END-1")
    (coming,) = (await pas_api.get("/renewals", params={"policy_id": "POL-2026-1007"})).json()
    assert coming["premium"] == 750 and coming["terms"]["suma_asegurada"] == 800_000


# --- Vencimientos -------------------------------------------------------------------------
@pytest.fixture
async def platform(database, pas_api, monkeypatch):
    """El PAS y el gateway de verdad. De Temporal solo se guarda qué se ha arrancado."""
    with_rules(database, COMPANY_A)
    for module in (renewals, core):
        monkeypatch.setattr(module, "Session", database.session)
    client = mock.Mock(start_workflow=mock.AsyncMock())
    monkeypatch.setattr(renewals, "connect", mock.AsyncMock(return_value=client))

    async def session():
        async with database.session() as s:
            yield s

    app.dependency_overrides[db] = session
    try:
        with http_to({config.PAS_URL: pas.app}):
            yield client.start_workflow
    finally:
        app.dependency_overrides.clear()


async def ask(ident, method: str, path: str) -> httpx.Response:
    app.dependency_overrides[authenticated] = lambda: ident
    transport = httpx.ASGITransport(app=app)
    c = REAL_CLIENT(transport=transport, base_url="http://gateway")
    async with c:
        return await c.request(method, path)


REAL_CLIENT = httpx.AsyncClient


async def test_each_expiry_is_opened_once(database, platform):
    database.seed(
        row(),
        row("POL-2026-1001"),  # le quedan más de 90 días
        row("POL-2025-0900", effective_to=TODAY - timedelta(5)),  # ya venció
        row("POL-2026-1008", signed_at=None, status="PENDING_SIGNATURE"),
    )
    year = on(85)[:4]
    assert await renewals.scan() == [f"REN-{year}-1007"]
    order = platform.await_args.args[1]
    assert (order.kind, order.policy_id) == ("PROPERTY", "POL-2026-1007")
    (case,) = database.rows(Case.__table__.select().with_only_columns(Case.id))
    assert case == f"REN-{year}-1007"
    with database.session().s as s:
        s.get(Case, case).config_version = "v1"  # su workflow ya ha empezado
        s.commit()
    assert await renewals.scan() == []
    assert platform.await_count == 1


async def test_a_failed_start_is_tried_again(database, platform):
    """Si Temporal no contesta, el Expediente queda apuntado y la siguiente búsqueda lo arranca."""
    database.seed(row())
    platform.side_effect = RuntimeError("Temporal no responde")
    with pytest.raises(RuntimeError):
        await renewals.scan()
    platform.side_effect = None
    assert len(await renewals.scan()) == 1


async def test_who_sees_the_renewals(database, platform):
    database.seed(row())
    found = (await ask(ANA, "GET", "/renewals")).json()
    assert found["search_days"] == 90
    assert [(r["policy_id"], r["case"]) for r in found["renewals"]] == [("POL-2026-1007", None)]
    assert len((await ask(ANA, "POST", "/renewals/scan")).json()["opened"]) == 1
    (after,) = (await ask(ANA, "GET", "/renewals")).json()["renewals"]
    assert after["case"]["kind"] == "RENEWAL" and after["days_left"] == 85
    for other in (LAURA, ROSA):
        assert (await ask(other, "GET", "/renewals")).status_code == 403
        assert (await ask(other, "POST", "/renewals/scan")).status_code == 403


async def test_claims_are_summed_from_their_cases(database, platform):
    """Un siniestro cuenta el día en que ocurrió, o el que llegó si no consta."""
    common = {"kind": "CLAIM", "namespace": "claims", "channel": "EMAIL", "broker_id": "B", "status": "PAID"}
    read = {"extraction": {"fields": {"fecha": {"value": on(-40)}, "importe": {"value": 900}}}}
    at = datetime.now(UTC) - timedelta(days=20)
    database.seed(
        Case(id="CLM-1", policy_id="POL-2026-1007", amount=Decimal(750), data=read, created_at=at, **common),
        Case(id="CLM-2", policy_id="POL-2026-1007", data=read, created_at=at, **common),
        Case(id="CLM-3", policy_id="POL-2026-1007", amount=Decimal(10), data={}, created_at=at, **common),
        Case(id="CLM-4", policy_id="POL-2026-1008", amount=Decimal(10), data={}, created_at=at, **common),
    )
    found = await core.policy_claims("POL-2026-1007")
    assert sorted((c["amount"], c["occurred"]) for c in found) == [
        (10, on(-20)),
        (750, on(-40)),
        (900, on(-40)),
    ]
