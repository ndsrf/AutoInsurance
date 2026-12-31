"""Workflows sobre un servidor de Temporal real, con cifrado y propagación de identidad."""

import asyncio
import contextlib
import random
import uuid

import pytest
from conftest import ANA, CARLOS, COMPANY_A, DAVID, ELENA, LAURA, case_input
from temporalio.client import WorkflowQueryFailedError, WorkflowUpdateFailedError
from temporalio.service import RPCError

from aip.contracts import (
    Action,
    BrokerReply,
    CaseResult,
    DocumentRef,
    PayoutInput,
    PremiumInput,
    ReadFormat,
    Reading,
    ReviewRequest,
)
from aip.llm.client import from_structured
from aip.reference import BENEFICIARIES
from aip.rules.form import fields
from aip.samples import SCENARIOS
from aip.security.crypto import KeyDestroyed

pytestmark = pytest.mark.asyncio(loop_scope="session")


def scenario(name: str) -> dict:
    return SCENARIOS[name].build(random.Random(1))


async def status(handle, expected: str) -> None:
    for _ in range(200):
        if await handle.query("get_status") == expected:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"Se esperaba {expected}; quedó en {await handle.query('get_status')}")


async def reviewing(h, handle) -> None:
    await status(handle, "PENDING_REVIEW")
    # El estado cambia justo antes de proyectarlo: se espera a que el portal lo vea.
    for _ in range(200):
        if "ESCALATED_TO_HUMAN" in h.world.events():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("El expediente no llegó a la cola")


async def rejected(h, handle, who, req: ReviewRequest) -> str:
    with pytest.raises(WorkflowUpdateFailedError) as e:
        await h.update(handle, who, "submit_decision", req)
    return str(e.value.cause)


def payout(amount: float, **kw) -> PayoutInput:
    name, iban = BENEFICIARIES[0]
    base = dict(
        claim_id=f"CLM-{uuid.uuid4().hex[:8]}",
        policy_id="POL-2026-1001",
        broker_id="BRK-ATLAS",
        amount=amount,
        beneficiary=name,
        iban=iban,
        fraud_level="GREEN",
        claim_approved_by="motor-de-reglas",
    )
    return PayoutInput(**{**base, **kw})


async def start_payout(h, order: PayoutInput):
    return await h.start("LowValuePayoutWorkflow", order, f"payout-{order.claim_id}")


def letter(name: str = "correo.pdf") -> BrokerReply:
    doc = DocumentRef(uri=f"s3://pruebas/{name}", sha256="0", filename=name)
    return BrokerReply(broker_id="BRK-ATLAS", documents=[doc])


async def result(handle) -> CaseResult:
    """El desenlace. Si por el camino sale una Oferta, el bróker la acepta."""
    ending = asyncio.ensure_future(asyncio.wait_for(handle.result(), 20))
    while not ending.done():
        with contextlib.suppress(RPCError, WorkflowQueryFailedError):
            if await handle.query("get_status") == "OFFER_SENT":
                await handle.execute_update("broker_reply", letter())
                break
        await asyncio.wait([ending], timeout=0.05)
    return CaseResult(**await ending)


APPROVE = ReviewRequest(action=Action.APPROVE)


# --- Suscripción --------------------------------------------------------------
async def test_property_auto_approval_goes_to_pas_pending_signature(harness):
    inp = case_input("PROPERTY", "SOL", scenario("property_auto"))
    r = await result(await harness.start("LineUnderwritingWorkflow", inp, inp.case_id))
    assert (r.status, r.reference) == ("PENDING_SIGNATURE", "POL-TEST-1")
    assert harness.world.pas["policy"]["source_case"] == inp.case_id
    assert harness.world.patches[-1].qa_sampled is False


async def test_auto_reject_notifies_and_never_reaches_pas(harness):
    inp = case_input("PROPERTY", "SOL", scenario("property_reject"))
    r = await result(await harness.start("LineUnderwritingWorkflow", inp, inp.case_id))
    assert r.status == "REJECTED"
    assert harness.world.calls["notify:rejected"] == 1
    assert not harness.world.pas


async def test_qa_sampling_marks_automatic_decisions(harness):
    harness.world.thresholds["life-uw-agent"] = {"qa_sampling_rate": 1}
    inp = case_input("LIFE", "SOL", scenario("life_auto"))
    await result(await harness.start("LineUnderwritingWorkflow", inp, inp.case_id))
    assert harness.world.patches[-1].qa_sampled is True


async def test_human_approval_acts_on_behalf_of_the_underwriter(harness):
    inp = case_input("LIFE", "SOL", scenario("life_review"))
    h = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await reviewing(harness, h)
    assert "rol" in await rejected(harness, h, LAURA, APPROVE)
    assert "justificación" in await rejected(harness, h, ANA, ReviewRequest(action=Action.REJECT))
    adjusted = ReviewRequest(action=Action.APPROVE, adjusted_premium=999, justification="Sobreprima")
    await harness.update(h, ANA, "submit_decision", adjusted)
    assert (await result(h)).status == "PENDING_SIGNATURE"
    assert harness.world.pas["policy"]["premium"] == 999
    assert harness.world.actors["pas_create_policy"] == "ana.underwriter"


async def test_high_sum_needs_two_different_underwriters(harness):
    inp = case_input("PROPERTY", "SOL", scenario("property_high_sum"))
    h = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await reviewing(harness, h)
    await harness.update(h, ANA, "submit_decision", APPROVE)
    assert "otra persona" in await rejected(harness, h, ANA, APPROVE)
    assert not harness.world.pas
    await harness.update(h, CARLOS, "submit_decision", APPROVE)
    assert (await result(h)).status == "PENDING_SIGNATURE"


async def test_kill_switch_sends_automatic_cases_to_people(harness):
    harness.world.killed.add("property-uw-agent")
    inp = case_input("PROPERTY", "SOL", scenario("property_auto"))
    h = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await reviewing(harness, h)
    assert "Kill Switch" in harness.world.reasons()[0]
    assert not harness.world.pas


@pytest.mark.parametrize(
    ("error", "reason"),
    [("KillSwitchActive", "Kill Switch"), ("TokenBudgetExceeded", "tokens"), ("Otro", "no responde")],
)
async def test_agent_failure_leaves_a_manual_case(harness, error, reason):
    harness.world.llm_error = error
    inp = case_input("PROPERTY", "SOL", {})
    inp.structured = None
    inp.document = DocumentRef(uri="s3://x/y", sha256="0", filename="a.pdf")
    h = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await reviewing(harness, h)
    assert reason in harness.world.reasons()[0]
    # Sin datos no se puede aprobar; una persona los introduce y se recalcula.
    assert "Completa" in await rejected(harness, h, ANA, APPROVE)
    manual = {k: str(v) for k, v in scenario("property_auto").items() if k != "superficie"}
    await harness.update(h, ANA, "correct_fields", manual)
    # Mientras recalcula, el workflow rechaza firmas: valdrían para datos anteriores.
    for _ in range(100):
        try:
            await harness.update(h, ANA, "submit_decision", APPROVE)
            break
        except WorkflowUpdateFailedError as e:
            assert "recalculando" in str(e.cause)
            await asyncio.sleep(0.05)
    assert "FIELDS_CORRECTED" in harness.world.events()
    assert (await result(h)).status == "PENDING_SIGNATURE"


async def test_sla_breach_is_recorded_and_the_case_stays_open(harness):
    inp = case_input("LIFE", "SOL", scenario("life_review"), sla_seconds=1)
    h = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await reviewing(harness, h)
    await asyncio.sleep(1.5)
    assert "SLA_BREACHED" in harness.world.events()
    await harness.update(h, ANA, "submit_decision", APPROVE)
    assert (await result(h)).status == "PENDING_SIGNATURE"


async def test_endorsement_sends_only_real_changes(harness):
    inp = case_input("ENDORSEMENT", "SUP", scenario("endorsement_auto"))
    r = await result(await harness.start("EndorsementWorkflow", inp, inp.case_id))
    assert (r.status, r.reference) == ("PENDING_SIGNATURE", "END-TEST-1")
    body = harness.world.pas["endorsement"]
    assert set(body["changes"]) == {"suma_asegurada", "coberturas"}
    assert body["premium_delta"] > 0


# --- Siniestros ---------------------------------------------------------------
async def test_claim_on_unsigned_policy_stops_before_fraud_and_payment(harness):
    inp = case_input("CLAIM", "CLM", scenario("claim_unsigned"))
    r = await result(await harness.start("ClaimsProcessingWorkflow", inp, inp.case_id))
    assert r.status == "REJECTED"
    assert "sin firmar" in r.reasons[0]
    assert harness.world.calls["score_fraud"] == 0
    assert harness.world.payouts == []


async def test_high_fraud_goes_to_siu_without_payment(harness):
    harness.world.fraud = {"score": 0.92, "level": "RED", "alerts": ["Factura duplicada"]}
    inp = case_input("CLAIM", "CLM", scenario("claim_normal"))
    r = await result(await harness.start("ClaimsProcessingWorkflow", inp, inp.case_id))
    assert r.status == "SIU"
    assert harness.world.payouts == []


async def test_clear_claim_triggers_payout_net_of_deductible(harness):
    data = scenario("claim_normal") | {"importe": 800.0}
    inp = case_input("CLAIM", "CLM", data)
    r = await result(await harness.start("ClaimsProcessingWorkflow", inp, inp.case_id))
    assert r.status == "PAYMENT_PENDING"
    assert harness.world.payouts[0].amount == 650.0


# --- Pagos --------------------------------------------------------------------
async def test_low_value_payout_is_automatic(harness):
    r = await result(await start_payout(harness, payout(480)))
    assert r.status == "PAID"
    assert harness.world.calls["execute_transfer"] == 1


async def test_lost_bank_response_does_not_pay_twice(harness):
    harness.world.lose_responses = 2
    order = payout(480)
    r = await result(await start_payout(harness, order))
    assert r.status == "PAID"
    assert harness.world.calls["execute_transfer"] == 3
    assert list(harness.world.transfers) == [f"payout-{order.claim_id}-v1"]


async def test_four_eyes_rejects_the_same_approver(harness):
    h = await start_payout(harness, payout(2450))
    await reviewing(harness, h)
    await harness.update(h, DAVID, "submit_decision", APPROVE)
    assert "otra persona" in await rejected(harness, h, DAVID, APPROVE)
    assert "rol" in await rejected(harness, h, LAURA, APPROVE)
    assert harness.world.transfers == {}
    await harness.update(h, ELENA, "submit_decision", APPROVE)
    assert (await result(h)).status == "PAID"


async def test_daily_cap_forces_four_eyes(harness):
    harness.world.cap_available = False
    h = await start_payout(harness, payout(100))
    await reviewing(harness, h)
    assert "Tope diario" in harness.world.reasons()[0]


async def test_kill_switch_at_the_last_moment_stops_the_transfer(harness):
    """Se activa después de las comprobaciones y justo antes de llamar al banco."""
    harness.world.kill_on_transfer = True
    h = await start_payout(harness, payout(100))
    await reviewing(harness, h)
    assert harness.world.transfers == {}
    assert harness.world.calls["release_daily_cap"] == 1


async def test_invalid_iban_blocks_the_payment(harness):
    r = await result(await start_payout(harness, payout(100, iban="ES0000000000000000000000")))
    assert r.status == "BLOCKED"
    assert harness.world.transfers == {}


# --- Primas -------------------------------------------------------------------
def premium(**kw) -> PremiumInput:
    inp = case_input("PREMIUM", "PRI", scenario("premium_confirmed"))
    return PremiumInput(**inp.model_dump(), **kw)


async def test_premium_waits_for_funds_and_updates_pas(harness):
    harness.world.incoming = [{"status": "IN_TRANSIT", "amount": 3200.0}] * 3 + [
        {"status": "CONFIRMED", "amount": 3200.0}
    ]
    inp = premium()
    r = await result(await harness.start("PremiumReconciliationWorkflow", inp, inp.case_id))
    assert r.status == "PREMIUM_PAID"
    assert "FUNDS_IN_TRANSIT" in harness.world.events()
    assert harness.world.calls["pas_register_premium"] == 1


async def test_bank_signal_wakes_the_workflow_before_the_timer(harness):
    harness.world.thresholds["premium-recon-agent"] = {"poll_seconds": 3600}
    harness.world.incoming = [
        {"status": "IN_TRANSIT", "amount": 3200.0},
        {"status": "CONFIRMED", "amount": 3200.0},
    ]
    inp = premium()
    h = await harness.start("PremiumReconciliationWorkflow", inp, inp.case_id)
    await status(h, "IN_TRANSIT")
    await h.signal("bank_movement")
    assert (await result(h)).status == "PREMIUM_PAID"


async def test_premium_mismatch_goes_to_finance_and_blocks_pas(harness):
    harness.world.incoming = [{"status": "CONFIRMED", "amount": 3050.0}]
    inp = premium()
    h = await harness.start("PremiumReconciliationWorkflow", inp, inp.case_id)
    await reviewing(harness, h)
    assert "-150,00" in harness.world.reasons()[0]
    assert harness.world.calls["pas_register_premium"] == 0
    await harness.update(h, DAVID, "submit_decision", ReviewRequest(action=Action.REJECT, justification="x"))
    assert (await result(h)).status == "REJECTED"


async def test_unpaid_premium_escalates_after_the_deadline(harness):
    harness.world.thresholds["premium-recon-agent"] = {"max_wait_seconds": 0.5}
    harness.world.incoming = [{"status": "IN_TRANSIT", "amount": 3200.0}]
    inp = premium()
    h = await harness.start("PremiumReconciliationWorkflow", inp, inp.case_id)
    await reviewing(harness, h)
    assert "Plazo" in harness.world.reasons()[0]
    assert "no confirma" in await rejected(harness, h, DAVID, APPROVE)


# --- Cifrado ------------------------------------------------------------------
async def test_history_is_encrypted_and_shredding_makes_it_unreadable(harness):
    data = scenario("life_auto")
    inp = case_input("LIFE", "SOL", data)
    h = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await result(h)
    raw = (await h.fetch_history()).to_json()
    assert data["nif"] not in raw
    assert data["tomador"] not in raw
    harness.world.keys.shred(inp.case_id)
    with pytest.raises(KeyDestroyed):
        await h.result(follow_runs=False)


def read_as(kind: str, data: dict, fmt: ReadFormat):
    ex = from_structured(kind, data, fields(kind, COMPANY_A))
    ex.reading = Reading(format=fmt)
    return ex


READ_CASES = [
    ("LineUnderwritingWorkflow", "PROPERTY", "SOL", "property_auto", ANA, "PENDING_SIGNATURE"),
    ("LineUnderwritingWorkflow", "LIFE", "SOL", "life_auto", ANA, "PENDING_SIGNATURE"),
    ("EndorsementWorkflow", "ENDORSEMENT", "SUP", "endorsement_auto", ANA, "PENDING_SIGNATURE"),
    ("ClaimsProcessingWorkflow", "CLAIM", "CLM", "claim_normal", LAURA, "PAYMENT_PENDING"),
    ("PremiumReconciliationWorkflow", "PREMIUM", "PRI", "premium_confirmed", DAVID, "PREMIUM_PAID"),
]


@pytest.mark.parametrize(("name", "kind", "prefix", "sample", "who", "final"), READ_CASES)
async def test_only_a_known_format_goes_on_without_a_person(harness, name, kind, prefix, sample, who, final):
    async def start(fmt: ReadFormat):
        harness.world.patches.clear()
        harness.world.read = read_as(kind, scenario(sample), fmt)
        inp = case_input(kind, prefix, {})
        inp.structured = None
        inp.document = DocumentRef(uri="s3://x/y", sha256="0", filename="a.pdf")
        if kind == "PREMIUM":
            inp = PremiumInput(**inp.model_dump())
        return await harness.start(name, inp, inp.case_id)

    assert (await result(await start(ReadFormat.STANDARD))).status == final
    assert "ESCALATED_TO_HUMAN" not in harness.world.events()
    for fmt, reason in [(ReadFormat.OTHER, "no estándar"), (ReadFormat.SCANNED, "escaneado")]:
        h = await start(fmt)
        await reviewing(harness, h)
        assert reason in harness.world.reasons()[0]
        await harness.update(h, who, "submit_decision", APPROVE)
        assert (await result(h)).status == final


async def test_a_doubtful_reading_never_rejects_by_itself(harness):
    harness.world.read = read_as("PROPERTY", scenario("property_reject"), ReadFormat.CHANGED)
    inp = case_input("PROPERTY", "SOL", {})
    inp.structured = None
    inp.document = DocumentRef(uri="s3://x/y", sha256="0", filename="a.pdf")
    h = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await reviewing(harness, h)
    assert "ha cambiado" in harness.world.reasons()[0]
