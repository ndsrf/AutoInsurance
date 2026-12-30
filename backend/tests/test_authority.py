"""Autorizaciones por área, reparto y responsables (ADR 007)."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from conftest import ANA, CARLOS, COMPANY_A, DAVID, ELENA, LAURA, MARTA, case_input, policy
from sqlalchemy import select
from temporalio.client import WorkflowUpdateFailedError
from test_model_review import Case as RunningCase
from test_model_support import Database, with_rules
from test_product import correct_and_approve, last
from test_workflows import (
    APPROVE,
    payout,
    premium,
    rejected,
    result,
    reviewing,
    scenario,
    start_payout,
    status,
)

from aip import staffing
from aip.contracts import Action, Approval, AssignRequest, Authority, Identity, ReassignRequest, ReviewRequest
from aip.db import AuditEvent, AuthorityLimit, Case, KillSwitch, User
from aip.reference import AUTHORITY_LIMITS, USERS
from aip.rules import authority
from aip.rules.authority import Candidate
from aip.security.identity import authenticated
from aip.services.common import db
from aip.services.gateway import cases
from aip.services.gateway.app import app

live = pytest.mark.asyncio(loop_scope="session")
ALEX = Identity(sub="admin.arch", name="Alex", roles=["ai_governance"])
SUPERUSER = Identity(sub="super.lectura", name="Superusuario", roles=["superuser"])
LUCIA = Identity(sub="lucia.vida", name="Lucía", roles=["underwriter", "senior_underwriter"])

HUGO = Identity(sub="hugo.claims", name="Hugo", roles=["claims_handler"])
SERGIO = Identity(sub="sergio.finance3", name="Sergio", roles=["finance"])


# --- Reglas -----------------------------------------------------------------------
def who(sub: str, limit: float, load: int = 0, available: bool = True) -> Candidate:
    return Candidate(Authority(sub=sub, name=sub, limit=limit, available=available), load)


@pytest.mark.parametrize(
    ("people", "amount", "expected"),
    [
        ([who("a", 100, 5), who("b", 100, 2)], 50, "b"),  # menos carga
        ([who("a", 100, 0), who("b", 200, 9)], 150, "b"),  # solo quien llega al importe
        ([who("a", 100), who("b", 100)], 100, "a"),  # el límite es inclusivo
        ([who("a", 900), who("b", 100)], 50, "b"),  # a igual carga, el límite más bajo
        ([who("a", 100, available=False), who("b", 100, 9)], 50, "b"),
        ([who("a", 0)], 0, None),  # un límite 0 nunca recibe nada
        ([who("a", 100)], 101, None),
    ],
)
def test_the_least_loaded_expert_who_can_gets_it(people, amount, expected):
    found = authority.choose(people, amount)
    assert (found.sub if found else None) == expected


def test_who_has_it_keeps_it_only_while_able():
    people = [who("a", 100, 9), who("b", 500, 0)]
    assert authority.choose(people, 100, keep="a").sub == "a"
    assert authority.choose(people, 101, keep="a").sub == "b"
    assert authority.choose(people, 100, exclude=["a"], keep="a").sub == "b"


def test_a_hard_or_urgent_case_weighs_more():
    easy = authority.effort(1, 1, 4 * 3600)
    assert authority.effort(3, 1, 4 * 3600) > easy
    assert authority.effort(1, 2, 4 * 3600) > easy
    assert authority.effort(1, 1, 0) > authority.effort(1, 1, 1800) > easy == authority.effort(1, 1, None)


def test_a_signature_must_cover_the_sum():
    signed = [Approval(sub="a", name="a", action=Action.APPROVE, at="", limit=100)]
    authority.assert_limits(signed, 100)
    with pytest.raises(authority.AuthorityExceeded):
        authority.assert_limits(signed, 100.01)
    with pytest.raises(authority.AuthorityExceeded):
        authority.assert_limits([signed[0].model_copy(update={"limit": None})], 1)


# --- Base de datos ----------------------------------------------------------------
def new_case(case_id: str, **kw) -> Case:
    common = {"kind": "PROPERTY", "namespace": "n", "channel": "EMAIL", "broker_id": "B", "data": {}}
    return Case(id=case_id, **(common | {"status": "PENDING_REVIEW", "queue": "UNDERWRITING"} | kw))


@pytest.fixture
def store():
    """Las personas y los límites que siembra el arranque."""
    base = Database()
    base.seed(*(User(username=u, name=n, title=t, roles=r) for u, n, t, r in USERS))
    base.seed(
        *(
            AuthorityLimit(username=u, area=area, amount=amount, changed_by="bootstrap")
            for u, limits in AUTHORITY_LIMITS.items()
            for area, amount in limits.items()
        )
    )
    with_rules(base, COMPANY_A)
    return base


async def assign(store: Database, case_id: str, area: str, amount: float, **kw) -> str | None:
    async with store.session() as s:
        found = await staffing.assign(s, AssignRequest(case_id=case_id, area=area, amount=amount, **kw))
    return found.sub if found else None


async def test_cases_are_spread_by_load(store):
    store.seed(*(new_case(f"SOL-{n}") for n in range(6)))
    given = [await assign(store, f"SOL-{n}", "PROPERTY", 1_000_000) for n in range(6)]
    assert sorted(given) == sorted(["ana.underwriter", "carlos.qa", "marta.senior"] * 2)
    saved = store.rows(select(Case).order_by(Case.id))
    assert [c.assigned_to for c in saved] == given


async def test_the_seeded_limits_are_respected(store):
    store.seed(new_case("SOL-1"))
    assert await assign(store, "SOL-1", "PROPERTY", 12_500_000) in ("carlos.qa", "marta.senior")
    both = ["carlos.qa", "marta.senior"]
    assert await assign(store, "SOL-1", "PROPERTY", 12_500_000, exclude=both) is None
    # Carlos es sénior, pero en Life tiene 0; Lucía, al revés.
    assert await assign(store, "SOL-1", "LIFE", 100, to="carlos.qa", manual=True) is None
    assert await assign(store, "SOL-1", "PROPERTY", 100, to="lucia.vida", manual=True) is None
    assert await assign(store, "SOL-1", "LIFE", 2_000_000) in ("lucia.vida", "marta.senior")


async def test_a_failed_reassignment_changes_nothing(store):
    store.seed(new_case("SOL-1", assigned_to="ana.underwriter"))
    assert await assign(store, "SOL-1", "PROPERTY", 100, to="laura.claims", manual=True) is None
    assert store.rows(select(Case))[0].assigned_to == "ana.underwriter"


async def test_only_an_underwriter_has_authority(store):
    store.seed(AuthorityLimit(username="laura.claims", area="LIFE", amount=9e6, changed_by="x"))
    async with store.session() as s:
        assert (await staffing.authority_of(s, "laura.claims", "LIFE")).limit == 0
        assert (await staffing.authority_of(s, "nadie", "LIFE")).limit == 0


# --- Workflow ---------------------------------------------------------------------
async def start(h, name: str, over: dict | None = None):
    kind = {"p": "PROPERTY", "l": "LIFE", "e": "ENDORSEMENT", "c": "CLAIM"}[name[0]]
    workflow = {"c": "ClaimsProcessingWorkflow", "e": "EndorsementWorkflow"}
    inp = case_input(kind, "SOL", scenario(name) | (over or {}))
    return await h.start(workflow.get(name[0], "LineUnderwritingWorkflow"), inp, inp.case_id)


async def refused(h, handle, person, name: str, arg) -> str:
    with pytest.raises(WorkflowUpdateFailedError) as e:
        await h.update(handle, person, name, arg)
    return str(e.value.cause)


def assignee(h) -> str | None:
    found = last(h, "review")["assignee"]
    return found and found["sub"]


@live
async def test_only_the_assigned_person_acts(harness):
    case = await start(harness, "property_low_confidence")
    await reviewing(harness, case)
    assert assignee(harness) == ANA.sub
    assert "asignado a Ana" in await rejected(harness, case, CARLOS, APPROVE)
    no = ReviewRequest(action=Action.REJECT, justification="No")
    assert "asignado a Ana" in await rejected(harness, case, CARLOS, no)
    assert "asignado a Ana" in await refused(harness, case, CARLOS, "correct_fields", {"superficie": "10"})
    await harness.update(case, ANA, "submit_decision", APPROVE)
    assert (await result(case)).status == "PENDING_SIGNATURE"
    assert harness.world.actors["pas_create_policy"] == ANA.sub


@live
async def test_the_limit_is_read_again_when_deciding(harness):
    case = await start(harness, "property_low_confidence")
    await reviewing(harness, case)
    limits = harness.world.limits[ANA.sub]
    limits["PROPERTY"] = 1_000_000
    assert "puede aprobar hasta 1.000.000 EUR" in await rejected(harness, case, ANA, APPROVE)
    limits["PROPERTY"] = 0
    no = ReviewRequest(action=Action.REJECT, justification="No")
    assert "no tiene autorización en Property" in await rejected(harness, case, ANA, no)
    assert "no tiene autorización" in await refused(harness, case, ANA, "correct_fields", {"superficie": "1"})
    assert not harness.world.pas
    limits["PROPERTY"] = 1_000_000
    await harness.update(case, ANA, "submit_decision", no)
    assert (await result(case)).status == "REJECTED"


@live
async def test_each_signature_needs_its_own_limit(harness):
    harness.world.limits[ANA.sub] = {"PROPERTY": 5_000_000}
    harness.world.limits[MARTA.sub] = {"PROPERTY": 25_000_000}
    case = await start(harness, "property_high_sum")
    await reviewing(harness, case)
    assert assignee(harness) == MARTA.sub  # el límite más bajo de los que llegan
    await harness.update(case, MARTA, "submit_decision", APPROVE)
    assert assignee(harness) == CARLOS.sub
    assert "asignado a Carlos" in await rejected(harness, case, ANA, APPROVE)
    await harness.update(case, CARLOS, "submit_decision", APPROVE)
    assert (await result(case)).status == "PENDING_SIGNATURE"


@live
async def test_a_correction_beyond_the_limit_changes_hands(harness):
    harness.world.limits[ANA.sub] = {"PROPERTY": 5_000_000}
    case = await start(harness, "property_low_confidence")
    await reviewing(harness, case)
    await harness.update(case, ANA, "correct_fields", {"suma_asegurada": "9000000"})
    while assignee(harness) != CARLOS.sub:
        await asyncio.sleep(0.05)
    while "recalculando" in (why := await rejected(harness, case, ANA, APPROVE)):
        await asyncio.sleep(0.05)
    assert "asignado a Carlos" in why
    await case.terminate()


@live
async def test_a_senior_reassigns_within_their_products(harness):
    harness.world.limits |= {MARTA.sub: {"PROPERTY": 6e7}, LUCIA.sub: {"LIFE": 5e6}}
    harness.world.names[LUCIA.sub] = "Lucía"
    case = await start(harness, "property_low_confidence")
    await reviewing(harness, case)

    def to(sub: str | None, reason: str = "Vacaciones") -> ReassignRequest:
        return ReassignRequest(to=sub, reason=reason)

    assert "sénior" in await refused(harness, case, ANA, "reassign", to(CARLOS.sub))
    assert "por qué" in await refused(harness, case, CARLOS, "reassign", to(CARLOS.sub, " "))
    assert "no tiene autorización en Property" in await refused(
        harness, case, LUCIA, "reassign", to(CARLOS.sub)
    )
    for nobody in (LUCIA.sub, LAURA.sub, ANA.sub):
        assert "no puede llevarlo" in await refused(harness, case, CARLOS, "reassign", to(nobody))
    harness.world.away.add(MARTA.sub)
    assert "no puede llevarlo" in await refused(harness, case, CARLOS, "reassign", to(MARTA.sub))
    assert await harness.update(case, CARLOS, "reassign", to(None)) == CARLOS.sub
    moved = next(p for p in harness.world.patches if p.event == "CASE_REASSIGNED")
    assert moved.details == {"from": "Ana", "assigned_to": "Carlos", "reason": "Vacaciones"}
    await harness.update(case, CARLOS, "submit_decision", APPROVE)
    await result(case)
    assert harness.world.actors["pas_create_policy"] == CARLOS.sub


@live
async def test_without_anyone_able_it_waits_unassigned(harness):
    harness.world.limits = {ANA.sub: {"LIFE": 5e6}, CARLOS.sub: {"PROPERTY": 1}}
    case = await start(harness, "property_low_confidence")
    await reviewing(harness, case)
    assert assignee(harness) is None
    assert "sin asignar" in await rejected(harness, case, CARLOS, APPROVE)
    harness.world.limits[ANA.sub]["PROPERTY"] = 5e6
    move = ReassignRequest(to=ANA.sub, reason="Límite nuevo")
    await harness.update(case, CARLOS, "reassign", move)
    await harness.update(case, ANA, "submit_decision", APPROVE)
    assert (await result(case)).status == "PENDING_SIGNATURE"


@live
async def test_an_endorsement_uses_the_authority_of_its_policy(harness):
    harness.world.limits = {ANA.sub: {"PROPERTY": 5e7, "LIFE": 0}, CARLOS.sub: {"LIFE": 160_000}}
    harness.world.policies["POL-2026-1005"] = policy("POL-2026-1005")
    case = await start(harness, "endorsement_review", {"poliza": "POL-2026-1005", "suma_asegurada": 200_000})
    await reviewing(harness, case)
    review = last(harness, "review")
    assert (review["area"], review["amount"], review["assignee"]) == ("LIFE", 200_000, None)
    harness.world.limits[CARLOS.sub]["LIFE"] = 200_000
    move = ReassignRequest(reason="Límite nuevo")
    assert await harness.update(case, CARLOS, "reassign", move) == CARLOS.sub
    await case.terminate()


@live
async def test_two_signatures_at_once_from_the_same_person_count_once(harness):
    case = await start(harness, "property_high_sum")
    await reviewing(harness, case)
    both = [harness.update(case, ANA, "submit_decision", APPROVE) for _ in range(2)]
    done = await asyncio.gather(*both, return_exceptions=True)
    assert sum(isinstance(r, WorkflowUpdateFailedError) for r in done) == 1
    assert not harness.world.pas
    await case.terminate()


def test_a_decision_does_not_cover_data_that_changed_meanwhile():
    """La firma se queda leyendo la autorización y, mientras, entra una corrección."""
    case = RunningCase("property_low_confidence")
    case.ungated = ()
    try:
        fixed = case.update(ANA, "correct_fields", {"suma_asegurada": "9000000"})
        signed = case.update(ANA, "submit_decision", APPROVE)
        # El rechazo del Update es el resultado esperado: no es un fallo del simulador.
        case.temporal.tasks.remove(signed)
        case.drain()
        assert fixed.done() and "recalculando" in str(signed.exception())
        assert case.wf.approvals == [] and "policy" not in case.world.pas
    finally:
        case.close()


# --- Siniestros, pagos y primas --------------------------------------------------------
@live
async def test_a_claim_needs_a_limit_for_what_is_paid(harness):
    harness.world.limits |= {LAURA.sub: {"CLAIM": 5_000}, HUGO.sub: {"CLAIM": 9_000}}
    case = await start(harness, "claim_normal", {"importe": 9_150})  # 150 de franquicia
    await reviewing(harness, case)
    review = last(harness, "review")
    assert (review["area"], review["amount"]) == ("CLAIM", 9_000)
    assert "assignee" not in review  # la cola es de todos
    why = await rejected(harness, case, LAURA, APPROVE)
    assert "hasta 5.000 EUR en siniestros y este Expediente es de 9.000 EUR" in why
    assert not harness.world.payouts
    await harness.update(case, HUGO, "submit_decision", APPROVE)
    await result(case)
    assert harness.world.payouts[0].claim_approved_by == HUGO.sub


@live
async def test_below_the_limit_a_claim_can_still_be_rejected(harness):
    harness.world.limits[LAURA.sub] = {"CLAIM": 1}
    case = await start(harness, "claim_normal", {"importe": 9_150})
    await reviewing(harness, case)
    no = ReviewRequest(action=Action.REJECT, justification="Daño excluido")
    await harness.update(case, LAURA, "submit_decision", no)
    assert (await result(case)).status == "REJECTED"


@live
async def test_with_a_limit_of_zero_nothing_can_be_done(harness):
    harness.world.limits[LAURA.sub] = {"CLAIM": 0, "PROPERTY": 9e9}
    case = await start(harness, "claim_normal", {"importe": 9_150})
    await reviewing(harness, case)
    no = ReviewRequest(action=Action.REJECT, justification="Daño excluido")
    assert "no tiene autorización en siniestros" in await rejected(harness, case, LAURA, no)
    assert "no tiene autorización" in await refused(
        harness, case, LAURA, "correct_fields", {"importe": "400"}
    )
    await case.terminate()


@live
async def test_each_signature_covers_the_whole_payment(harness):
    harness.world.limits |= {DAVID.sub: {"PAYOUT": 2_300}, ELENA.sub: {"PAYOUT": 2_299.99}}
    case = await start_payout(harness, payout(2_300))
    await reviewing(harness, case)
    await harness.update(case, DAVID, "submit_decision", APPROVE)
    why = await rejected(harness, case, ELENA, APPROVE)
    assert "hasta 2.299,99 EUR en pagos y este Expediente es de 2.300 EUR" in why
    assert not harness.world.transfers
    harness.world.limits[ELENA.sub]["PAYOUT"] = 2_300
    await harness.update(case, ELENA, "submit_decision", APPROVE)
    assert (await result(case)).status == "PAID"


@live
@pytest.mark.parametrize(("received", "needed"), [(100, 3_200), (4_000, 4_000)])
async def test_a_premium_mismatch_counts_the_larger_amount(harness, received, needed):
    """Aceptar 100 euros de una prima de 3.200 también decide sobre los 3.100 que faltan."""
    harness.world.incoming = [{"status": "CONFIRMED", "amount": float(received)}]
    harness.world.limits[DAVID.sub] = {"PREMIUM": needed - 1, "PAYOUT": 9e9}
    inp = premium()
    case = await harness.start("PremiumReconciliationWorkflow", inp, inp.case_id)
    await reviewing(harness, case)
    assert (last(harness, "review")["area"], last(harness, "review")["amount"]) == ("PREMIUM", needed)
    assert "en cobro de primas" in await rejected(harness, case, DAVID, APPROVE)
    harness.world.limits[DAVID.sub]["PREMIUM"] = needed
    await harness.update(case, DAVID, "submit_decision", APPROVE)
    assert (await result(case)).status == "PREMIUM_PAID"


# --- Life y responsables ------------------------------------------------------------
@live
@pytest.mark.parametrize("over", [{"edad": 71}, {"profesion": "Especialista de riesgo"}])
async def test_life_is_never_rejected_without_a_person(harness, over):
    case = await start(harness, "life_auto", over)
    await reviewing(harness, case)
    assert harness.world.reasons()[0].startswith("Propuesta de rechazo")
    no = ReviewRequest(action=Action.REJECT, justification="Fuera de apetito")
    await harness.update(case, ANA, "submit_decision", no)
    assert (await result(case)).status == "REJECTED"
    closed = harness.world.patches[-1]
    assert closed.route is None and closed.details["automatic"] is False


@live
async def test_an_endorsement_of_life_is_never_rejected_without_a_person(harness):
    harness.world.policies["POL-2026-1005"] = policy("POL-2026-1005") | {"in_force": False}
    case = await start(harness, "endorsement_auto", {"poliza": "POL-2026-1005"})
    await status(case, "PENDING_REVIEW")
    assert harness.world.reasons() == ["Propuesta de rechazo. La póliza no está firmada y vigente"]
    assert "no está firmada" in await rejected(harness, case, ANA, APPROVE)
    await case.terminate()


@live
async def test_an_automatic_decision_names_its_rules_and_who_answers_for_them(harness):
    case = await start(harness, "property_auto")
    await result(case)
    final = harness.world.patches[-1]
    rules = final.data["automatic"]["rules"]
    assert [(r["rules"], r["version"]) for r in rules] == [
        ("property-uw-agent", "v1"),
        ("matching-agent", "v1"),
        ("reglas de Compañía A", "v1"),
        ("offer-agent", "v1"),  # quien entendió que el bróker acepta
    ]
    assert rules[0]["responsible"] == {"sub": "admin.arch", "name": "Alex"}
    assert final.details["decided_by_rules"] == rules


@live
async def test_the_system_does_not_act_in_the_name_of_the_sender(harness):
    """Quien envía el documento, o quien corrigió antes, no figura en lo que hace el sistema."""
    from aip.security.identity import current_identity

    current_identity.set(CARLOS)
    inp = case_input("PROPERTY", "SOL", scenario("property_auto"))
    case = await harness.client.start_workflow(
        "LineUnderwritingWorkflow", inp, id=inp.case_id, task_queue="tq-workflows"
    )
    await result(case)
    assert harness.world.actors["pas_create_policy"] == "system"
    assert harness.world.patches[0].details["submitted_by"] == CARLOS.sub


@live
async def test_a_corrected_case_is_issued_in_the_name_of_who_approves(harness):
    case = await start(harness, "property_low_confidence")
    await reviewing(harness, case)
    await correct_and_approve(harness, case, {"cubierta": "Hormigón"})
    await result(case)
    assert harness.world.actors["pas_create_policy"] == ANA.sub
    assert "automatic" not in harness.world.patches[-1].data


# --- API --------------------------------------------------------------------------
@pytest.fixture
async def api(store, monkeypatch):
    sent = []

    async def update(case, name, arg, result_type=None, id=None):
        sent.append(name)
        return {"status": "x", "approvals": 1, "required": 1} if name == "submit_decision" else "x"

    async def session():
        async with store.session() as s:
            yield s

    monkeypatch.setattr(cases, "workflow_update", update)
    app.dependency_overrides[db] = session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:

        async def call(person: Identity, method: str, path: str, body: dict | None = None):
            app.dependency_overrides[authenticated] = lambda: person
            return await c.request(method, path, json=body)

        yield SimpleNamespace(call=call, sent=sent, store=store)
    app.dependency_overrides.clear()


async def test_the_api_refuses_before_reaching_the_workflow(api):
    review = {"review": {"area": "PROPERTY", "amount": 6_000_000}}
    api.store.seed(new_case("SOL-1", data=review), new_case("SOL-2", kind="LIFE", amount=100))
    approve, no = {"action": "APPROVE"}, {"action": "REJECT", "justification": "x"}
    for person, case_id, body in ((ANA, "SOL-1", approve), (CARLOS, "SOL-2", no), (LUCIA, "SOL-1", no)):
        r = await api.call(person, "POST", f"/cases/{case_id}/decision", body)
        assert r.status_code == 403, r.text
    r = await api.call(CARLOS, "POST", "/cases/SOL-2/corrections", {"fields": {"edad": "3"}})
    assert r.status_code == 403
    r = await api.call(CARLOS, "POST", "/cases/SOL-2/assignee", {"reason": "x"})
    assert r.status_code == 403
    assert api.sent == []
    assert (await api.call(CARLOS, "POST", "/cases/SOL-1/decision", approve)).status_code == 200
    assert (await api.call(ANA, "POST", "/cases/SOL-1/decision", no)).status_code == 200


async def test_only_governance_sets_limits_and_never_its_own(api):
    path, body = "/team/ana.underwriter/limits/LIFE", {"limit": 0, "reason": "Cambio de equipo"}
    for person in (ANA, CARLOS):
        assert (await api.call(person, "PUT", path, body)).status_code == 403
    assert (await api.call(ALEX, "PUT", path, {"limit": -1, "reason": "x"})).status_code == 422
    assert (await api.call(ALEX, "PUT", path, {"limit": 1, "reason": "  "})).status_code == 422
    assert (await api.call(ALEX, "PUT", "/team/laura.claims/limits/LIFE", body)).status_code == 404
    both = ALEX.model_copy(update={"sub": ANA.sub})
    assert (await api.call(both, "PUT", path, body)).status_code == 403
    assert (await api.call(ALEX, "PUT", path, body)).status_code == 200
    team = (await api.call(ANA, "GET", "/team")).json()["members"]
    assert next(m for m in team if m["username"] == ANA.sub)["limits"] == {
        "PROPERTY": 5_000_000,
        "LIFE": 0,
        "CIBER": 0,
    }
    event = api.store.rows(select(AuditEvent))[-1]
    assert (event.actor, event.event, event.details["before"], event.details["after"]) == (
        ALEX.sub, "LIMIT_CHANGED", 500_000, 0,
    )  # fmt: skip


async def test_someone_away_gets_no_new_cases(api):
    api.store.seed(new_case("SOL-1", assigned_to=ANA.sub), new_case("SOL-2"))
    path = "/team/{}/availability"
    assert (await api.call(ANA, "PUT", path.format(CARLOS.sub), {"available": False})).status_code == 403
    assert (await api.call(ANA, "PUT", path.format(ANA.sub), {"available": False})).status_code == 200
    assert (await api.call(CARLOS, "PUT", path.format(MARTA.sub), {"available": False})).status_code == 200
    assert await assign(api.store, "SOL-2", "PROPERTY", 100) == CARLOS.sub
    # Lo que ya tenía sigue siendo suyo.
    assert api.store.rows(select(Case).where(Case.id == "SOL-1"))[0].assigned_to == ANA.sub


async def test_the_api_applies_the_limit_of_every_area(api):
    api.store.seed(
        new_case("CLM-1", kind="CLAIM", queue="CLAIMS", data={"review": {"area": "CLAIM", "amount": 6_000}}),
        new_case("payout-1", kind="PAYOUT", queue="FINANCE", amount=20_000),  # abierto antes de la versión 7
        new_case("PRI-1", kind="PREMIUM", queue="FINANCE", amount=100),
    )
    approve, no = {"action": "APPROVE"}, {"action": "REJECT", "justification": "x"}

    async def code(person: Identity, case_id: str, body: dict) -> int:
        return (await api.call(person, "POST", f"/cases/{case_id}/decision", body)).status_code

    assert await code(LAURA, "CLM-1", approve) == 403
    assert await code(DAVID, "payout-1", approve) == 403
    assert await code(SERGIO, "PRI-1", no) == 403  # en primas tiene 0: tampoco rechaza
    assert await code(DAVID, "CLM-1", no) == 403  # ve los siniestros, pero no son de su área
    assert api.sent == []
    assert await code(LAURA, "CLM-1", no) == await code(HUGO, "CLM-1", approve) == 200
    assert await code(SERGIO, "payout-1", approve) == await code(DAVID, "PRI-1", approve) == 200


async def test_each_person_sees_the_limits_of_their_colleagues(api):
    async def seen(person: Identity) -> dict[str, dict]:
        members = (await api.call(person, "GET", "/team")).json()["members"]
        return {m["username"]: m["limits"] for m in members}

    assert await seen(LAURA) == {
        LAURA.sub: {"CLAIM": 5_000},
        HUGO.sub: {"CLAIM": 250_000},
        "rosa.claims": {"CLAIM": 250_000},
    }
    assert (await seen(DAVID))[SERGIO.sub] == {"PAYOUT": 250_000, "PREMIUM": 0}
    assert LAURA.sub not in await seen(ANA)
    assert set(await seen(ALEX)) == set(await seen(SUPERUSER)) == set(AUTHORITY_LIMITS)
    path, body = "/team/laura.claims/limits/{}", {"limit": 8_000, "reason": "Ascenso"}
    assert (await api.call(HUGO, "PUT", path.format("CLAIM"), body)).status_code == 403
    assert (await api.call(ALEX, "PUT", path.format("PAYOUT"), body)).status_code == 404
    assert (await api.call(ALEX, "PUT", path.format("CLAIM"), body)).status_code == 200
    assert (await seen(LAURA))[LAURA.sub] == {"CLAIM": 8_000}


async def test_pausing_an_agent_needs_authority_in_its_area(api):
    api.store.seed(KillSwitch(agent_id="premium-recon-agent", label="Primas", engaged=False))
    path = "/governance/kill-switches/premium-recon-agent"
    assert (await api.call(SERGIO, "PUT", path, {"engaged": True})).status_code == 403
    assert (await api.call(DAVID, "PUT", path, {"engaged": True})).status_code == 200
