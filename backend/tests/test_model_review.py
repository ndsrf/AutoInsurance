"""Test basado en modelo de la revisión humana: firmar, rechazar, corregir, pedir información, 4 ojos y aceptar la Oferta.

Ejecuta los workflows de suscripción reales (validadores, Updates y bucle de espera de `base.py`).
El modelo son las firmas vigentes y lo que hay en vuelo: una corrección recalculando o una decisión final.
"""

import asyncio
import contextvars
import random
from typing import Any

from conftest import ANA, CARLOS, DAVID, LAURA, World, case_input
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule
from test_model_support import FakeTemporal
from test_workflows import letter

from aip.contracts import Action, PremiumInput, ReviewRequest
from aip.samples import SCENARIOS
from aip.security.identity import current_identity
from aip.workflows.finance import PremiumReconciliationWorkflow
from aip.workflows.underwriting import LineUnderwritingWorkflow

WORKFLOWS = {
    "PROPERTY": LineUnderwritingWorkflow,
    "LIFE": LineUnderwritingWorkflow,
    "PREMIUM": PremiumReconciliationWorkflow,
}
CASES = ["property_low_confidence", "property_high_sum", "life_review"]
SUM = {"PROPERTY": "suma_asegurada", "LIFE": "capital"}
ADJUSTED = 999.0

people = st.sampled_from([ANA, CARLOS, LAURA])
justifications = st.sampled_from(["", "  ", "Revisado"])


class Case:
    """Un Expediente en marcha. Las activities se quedan paradas hasta que se deja avanzar (`drain`)."""

    # El entrelazado del reparto y los límites se prueba en test_authority.py.
    ungated = ("load_authority", "assign_case")

    def __init__(self, scenario: str, drop: str | None = None) -> None:
        self.kind = SCENARIOS[scenario].kind
        data = SCENARIOS[scenario].build(random.Random(1))
        data.pop(drop, None)
        self.data = data
        self.world = World()
        if self.kind == "PREMIUM":
            self.world.incoming = [{"status": "CONFIRMED", "amount": data["importe"]}]
        self.gated = False
        self.gates: list[asyncio.Future] = []
        activities = {a.__name__: a for a in self.world.activities()}

        async def activity(name: str, args: list[Any]) -> Any:
            if self.gated and name not in self.ungated:
                gate = self.temporal.loop.create_future()
                self.gates.append(gate)
                await gate
            return await activities[name](*args)

        self.temporal = FakeTemporal(activity)
        self.wf = WORKFLOWS[self.kind]()
        inp = case_input(self.kind, "SOL", data)
        if self.kind == "PREMIUM":
            inp = PremiumInput(**inp.model_dump())
        self.main = self.temporal.spawn(self.wf.run(inp))
        self.settle()
        self.gated = True

    def settle(self) -> None:
        self.temporal.settle()

    def drain(self) -> None:
        while self.gates:
            gates, self.gates = self.gates, []
            for gate in gates:
                gate.set_result(None)
            self.settle()

    def update(self, who: Any, name: str, arg: Any) -> asyncio.Task | None:
        """Como Temporal: primero el validador; si no rechaza, arranca el Update."""
        context = contextvars.copy_context()
        context.run(current_identity.set, who)
        validator = {
            "submit_decision": "_check_decision",
            "correct_fields": "_check_corrections",
            "broker_reply": "_check_reply",
        }[name]
        try:
            context.run(getattr(self.wf, validator), arg)
        except ValueError:
            return None
        task = self.temporal.spawn(getattr(self.wf, name)(arg), context=context)
        self.settle()
        return task

    def close(self) -> None:
        self.temporal.close()


class ReviewMachine(RuleBasedStateMachine):
    case: Case | None = None

    @initialize(scenario=st.sampled_from(CASES), drop=st.sampled_from([None, None, "proteccion"]))
    def arrive(self, scenario: str, drop: str | None) -> None:
        self.case = Case(scenario, drop)
        kind = self.case.kind
        self.missing = {drop} if drop and kind == "PROPERTY" else set()
        self.sum = float(self.case.data[SUM[kind]])
        self.required = 2 if self.sum > self.case.wf.t["four_eyes_sum"] else 1
        self.signers: list[str] = []
        self.turn = ANA.sub
        self.adjusted: float | None = None
        self.correcting = False
        self.asking = False
        self.outcome: Action | None = None
        self.accepted = False
        assert self.case.wf.status == "PENDING_REVIEW"

    def teardown(self) -> None:
        if self.case:
            self.case.close()

    def open(self) -> bool:
        return self.case is not None and self.outcome is None

    def rejection_reason(self, who: Any, action: Action, justification: str, premium: Any) -> str | None:
        if self.outcome is not None:
            return "ya decidido"
        if self.correcting:
            return "recalculando"
        if self.asking:
            return "pidiendo al bróker"
        if "underwriter" not in who.roles:
            return "rol"
        if action == Action.APPROVE and who.sub in self.signers:
            return "misma persona"
        if who.sub != self.turn:
            return "asignado a otra persona"
        if action == Action.SEND_TO_SIU:
            return "sin SIU"
        if action != Action.APPROVE and not justification.strip():
            return "sin justificación"
        if premium is not None:
            if action != Action.APPROVE or self.signers or not justification.strip():
                return "ajuste no admitido"
        if action == Action.APPROVE and self.missing:
            return "faltan datos"
        return None

    @rule(
        who=people,
        action=st.sampled_from([Action.APPROVE] * 4 + [Action.REJECT, Action.SEND_TO_SIU]),
        justification=justifications,
        premium=st.sampled_from([None, None, ADJUSTED]),
    )
    def decide(self, who: Any, action: Action, justification: str, premium: float | None) -> None:
        why = self.rejection_reason(who, action, justification, premium)
        request = ReviewRequest(action=action, justification=justification, adjusted_premium=premium)
        accepted = self.case.update(who, "submit_decision", request) is not None
        assert accepted == (why is None), why
        if not accepted:
            return
        if premium is not None:
            self.adjusted = premium
        if action == Action.APPROVE:
            self.signers.append(who.sub)
            if len(self.signers) < self.required:
                self.turn = CARLOS.sub if who.sub == ANA.sub else ANA.sub
        if action != Action.APPROVE or len(self.signers) >= self.required:
            self.outcome = action

    @rule(who=people, justification=justifications)
    def request_info(self, who: Any, justification: str) -> None:
        why = self.rejection_reason(who, Action.REQUEST_INFO, justification, None)
        request = ReviewRequest(action=Action.REQUEST_INFO, justification=justification)
        accepted = self.case.update(who, "submit_decision", request) is not None
        assert accepted == (why is None), why
        self.asking |= accepted

    @rule(who=people, value=st.sampled_from([800_000, 2_000_000, 12_000_000]), name=st.integers(0, 1))
    def correct(self, who: Any, value: int, name: int) -> None:
        kind = self.case.kind
        field, text = (SUM[kind], str(value)) if name == 0 else ("proteccion", "Rociadores")
        allowed = (
            self.outcome is None and who.sub == self.turn and not (field == "proteccion" and kind == "LIFE")
        )
        accepted = self.case.update(who, "correct_fields", {field: text}) is not None
        assert accepted == allowed
        if accepted:
            self.signers, self.correcting = [], True
            self.missing.discard(field)
            self.adjusted = None
            if field == SUM[kind]:
                self.sum = float(value)
                self.required = 2 if value > self.case.wf.t["four_eyes_sum"] else 1

    @precondition(lambda self: self.case is not None)
    @rule()
    def advance(self) -> None:
        self.case.drain()
        self.correcting = self.asking = False

    @precondition(lambda self: self.case is not None and not self.accepted)
    @rule()
    def broker_accepts(self) -> None:
        """Antes de que haya una Oferta es una respuesta más y no vale como aceptación: aquí no se envía."""
        if not self.case.wf._offering:
            return
        assert self.outcome == Action.APPROVE
        assert self.case.update(ANA, "broker_reply", letter()) is not None
        self.accepted = True

    @precondition(lambda self: self.case is not None)
    @rule()
    def deadline_expires(self) -> None:
        """El de la cola o, si ya ha salido, el de la Oferta."""
        self.case.temporal.expired = True
        self.case.settle()

    @invariant()
    def signatures(self) -> None:
        # Las firmas previas se borran cuando el bucle llega a recalcular, no al recibir la corrección.
        if not self.case or self.correcting:
            return
        signed = [a.sub for a in self.case.wf.approvals if a.action == Action.APPROVE]
        # Al salir la Oferta, las firmas ya han hecho su trabajo.
        assert signed == self.signers or (self.outcome == Action.APPROVE and signed == [])
        assert len(set(signed)) == len(signed)

    @invariant()
    def effects(self) -> None:
        """Nada sale del sistema sin una decisión final con las firmas que tocan y sin que acepte el bróker."""
        if not self.case:
            return
        policy = self.case.world.pas.get("policy")
        if self.outcome != Action.APPROVE or not self.accepted:
            assert policy is None
        if not self.case.main.done():
            return
        approved = "PENDING_SIGNATURE" if self.accepted else "OFFER_EXPIRED"
        assert self.case.main.result().status == (approved if self.outcome == Action.APPROVE else "REJECTED")
        if self.accepted:
            assert len(set(self.signers)) >= (2 if self.sum > self.case.wf.t["four_eyes_sum"] else 1)
            assert policy["premium"] == (self.adjusted or self.case.wf.rating.premium)
            assert policy["terms"][SUM[self.case.kind]] == self.sum


TestReview = ReviewMachine.TestCase
TestReview.settings = settings(max_examples=300, stateful_step_count=20, deadline=None, database=None)


def approve(case: Case, who: Any, **kw: Any) -> None:
    assert case.update(who, "submit_decision", ReviewRequest(action=Action.APPROVE, **kw))
    case.drain()


def test_correction_that_raises_the_sum_demands_four_eyes() -> None:
    """Las firmas exigidas se recalculan con los datos corregidos."""
    case = Case("property_low_confidence")
    try:
        assert case.update(ANA, "correct_fields", {"suma_asegurada": "12500000"})
        case.drain()
        approve(case, ANA)
        assert "policy" not in case.world.pas, "Póliza de 12,5 M emitida con una sola firma"
    finally:
        case.close()


def test_correction_discards_the_signed_premium_adjustment() -> None:
    """La corrección borra las firmas y la prima que ajustó una de ellas."""
    case = Case("property_high_sum")
    try:
        approve(case, ANA, adjusted_premium=ADJUSTED, justification="Descuento")
        assert case.update(CARLOS, "correct_fields", {"suma_asegurada": "20000000"})
        case.drain()
        approve(case, CARLOS)
        approve(case, ANA)
        assert case.update(ANA, "broker_reply", letter())
        case.drain()
        assert case.world.pas["policy"]["premium"] != ADJUSTED, "Se emite con la prima de datos anteriores"
    finally:
        case.close()


def test_bank_notice_while_signing_does_not_break_the_workflow() -> None:
    """Un aviso del banco durante la última firma no la borra."""
    case = Case("premium_mismatch")
    try:
        assert case.update(DAVID, "submit_decision", ReviewRequest(action=Action.APPROVE))
        case.wf.bank_movement()
        case.settle()
        case.drain()
    finally:
        case.close()
