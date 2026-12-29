"""Test basado en modelo de los pagos: Tope diario, Clave de idempotencia, Kill Switch, 4 ojos y límites.

Corre el `LowValuePayoutWorkflow` real con las activities financieras reales; el banco es la aplicación
FastAPI real (con `db.idempotent`) sobre PostgreSQL en memoria. El modelo es la contabilidad del dinero.
"""

import dataclasses
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from typing import Any
from unittest import mock

from conftest import ANA, CARLOS, DAVID, ELENA, World
from fastapi import HTTPException
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule
from sqlalchemy import select
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment
from test_model_support import Database, FakeTemporal, http_to

from aip import config
from aip.activities import core, finance
from aip.contracts import Action, PayoutInput, ReviewRequest
from aip.db import (
    AuthorityLimit,
    BankAccount,
    BankChaos,
    Case,
    DailyPayout,
    KillSwitch,
    Transfer,
    User,
)
from aip.reference import BENEFICIARIES
from aip.rules.finance import business_day
from aip.security.identity import current_identity
from aip.services import bank, common
from aip.services.gateway import governance
from aip.workflows.finance import LowValuePayoutWorkflow

AGENT = "finance-payout-agent"
START_LIMIT = 5000
LIMITS = {"automatico_hasta": 1000, "tope_diario": 2500}
NAME, IBAN = BENEFICIARIES[0]
UNVERIFIED = "ES9121000418450200051332"  # IBAN correcto que el banco no conoce
BANK_KEY = "clave-de-banco-de-pruebas"


class Ledger:
    """La plataforma de pagos en pie: banco, base de datos y Kill Switch."""

    def __init__(self) -> None:
        self.db = Database()
        self.db.seed(
            *[BankAccount(iban=i, holder=n) for n, i in BENEFICIARIES],
            BankChaos(id=1, lose_next_responses=0),
            KillSwitch(agent_id=AGENT, label="Pagos", engaged=False),
            *[User(username=w.sub, name=w.name, title="", roles=w.roles) for w in (DAVID, ELENA, CARLOS)],
        )
        # Carlos tiene límite escrito, pero no el rol: no le sirve de nada.
        self.db.seed(
            *[
                AuthorityLimit(username=w.sub, area="PAYOUT", amount=START_LIMIT, changed_by="seed")
                for w in (DAVID, ELENA, CARLOS)
            ]
        )
        self.world = World()
        self.world.use_rules("pagos", **LIMITS)
        self.world_activities = {a.__name__: a for a in self.world.activities()}
        self.on_retry: Any = None
        self.temporal = FakeTemporal(self._activity)
        check = bank.secured[0].dependency
        bank.app.dependency_overrides[check] = common.api_key(BANK_KEY)
        self.patches = [
            mock.patch.object(config, "BANK_API_KEY", BANK_KEY),
            mock.patch.object(finance, "Session", self.db.session),
            mock.patch.object(core, "Session", self.db.session),
            mock.patch.object(common, "Session", self.db.session),
            http_to({config.BANK_URL: bank.app}),
        ]
        for p in self.patches:
            p.__enter__()

    def close(self) -> None:
        self.temporal.close()
        for p in reversed(self.patches):
            p.__exit__(None, None, None)
        bank.app.dependency_overrides.clear()

    async def real(self, fn: Any, workflow_id: str, *args: Any) -> Any:
        env = ActivityEnvironment()
        env.info = dataclasses.replace(env.info, workflow_id=workflow_id)
        return await env.run(fn, *args)

    async def _activity(self, name: str, args: list[Any]) -> Any:
        if name in ("load_agent_config", "load_rules", "project_case"):
            return await self.world_activities[name](*args)
        fn = getattr(core if name in ("is_kill_switch_engaged", "load_authority") else finance, name)
        order = args[0] if args and isinstance(args[0], PayoutInput) else None
        wid = f"payout-{order.claim_id}" if order else self.current
        try:
            return await self.real(fn, wid, *args)
        except ApplicationError:
            raise
        except Exception:
            if self.on_retry:
                hook, self.on_retry = self.on_retry, None
                await hook()
            raise

    def start(self, order: PayoutInput, claim_status: str = "PAYMENT_PENDING") -> Any:
        self.db.seed(
            Case(
                id=order.claim_id,
                kind="CLAIM",
                namespace=config.NS_CLAIMS,
                channel="INTERNAL",
                broker_id=order.broker_id,
                status=claim_status,
            )
        )
        wf = LowValuePayoutWorkflow()
        self.current = f"payout-{order.claim_id}"
        task = self.temporal.spawn(wf.run(order))
        self.temporal.settle()
        return wf, task

    def decide(self, wf: Any, who: Any, action: Action) -> bool:
        current_identity.set(who)
        request = ReviewRequest(action=action, justification="Revisado")
        try:
            wf._check_decision(request)
        except ValueError:
            return False
        self.current = f"payout-{wf.order.claim_id}"
        done = self.temporal.spawn(wf.submit_decision(request))
        try:
            self.temporal.settle()
        except ApplicationError as e:
            # Rechazo del Update: es una respuesta, no un fallo del simulador.
            assert done.done() and e is done.exception() and e.type == "NotAuthorized"
            self.temporal.tasks.remove(done)
            return False
        return True

    def limit(self, who: Any, amount: float) -> None:
        async def change() -> None:
            async with self.db.session() as s:
                (await s.get(AuthorityLimit, (who.sub, "PAYOUT"))).amount = Decimal(str(amount))
                await s.commit()

        self.temporal.run(change())

    async def _switch(self, who: Any, engaged: bool) -> None:
        async with self.db.session() as s:
            await governance.set_switch(AGENT, governance.SwitchState(engaged=engaged), s, who)

    def switch(self, who: Any, engaged: bool) -> None:
        self.temporal.run(self._switch(who, engaged))

    def lose_responses(self, n: int) -> None:
        async def arm() -> None:
            async with self.db.session() as s:
                (await s.get(BankChaos, 1)).lose_next_responses = n
                await s.commit()

        self.temporal.run(arm())

    def transfers(self) -> dict[str, list[Decimal]]:
        out: dict[str, list[Decimal]] = defaultdict(list)
        for t in self.db.rows(select(Transfer)):
            out[t.idempotency_key].append(t.amount)
        return out


GOVERNOR = ANA.model_copy(update={"sub": "gov", "roles": ["ai_governance"]})


def order(n: int, amount: float, iban: str = IBAN, name: str = NAME) -> PayoutInput:
    return PayoutInput(
        claim_id=f"CLM-{n:04d}",
        policy_id="POL-2026-1001",
        broker_id="BRK-ATLAS",
        amount=amount,
        beneficiary=name,
        iban=iban,
        fraud_level="GREEN",
        claim_approved_by="motor-de-reglas",
    )


amounts = st.sampled_from([0.01, 400.0, 999.99, 1000.0, 1000.0, 1000.0, 1000.01, 5000.0])


class PayoutMachine(RuleBasedStateMachine):
    ledger: Ledger | None = None

    @initialize()
    def open_bank(self) -> None:
        self.ledger = Ledger()
        self.n = 0
        self.killed, self.stopped_by = False, None
        self.paid: dict[str, Decimal] = {}  # Clave de idempotencia → importe que salió
        self.reserved: dict[str, Decimal] = defaultdict(Decimal)  # día → pagos desatendidos
        self.pending: dict[str, tuple[Any, list[str], float]] = {}
        self.orders: list[PayoutInput] = []
        self.limits = dict.fromkeys((DAVID.sub, ELENA.sub), START_LIMIT)

    def teardown(self) -> None:
        if self.ledger:
            self.ledger.close()

    def today(self) -> str:
        return business_day(self.ledger.temporal.clock)

    @rule(
        amount=amounts,
        account=st.sampled_from(["known", "known", "known", "unverified", "wrong_holder", "bad_iban"]),
        lost=st.sampled_from([0, 0, 1, 2]),
    )
    def pay(self, amount: float, account: str, lost: int) -> None:
        self.n += 1
        iban = {"unverified": UNVERIFIED, "bad_iban": "ES00"}.get(account, IBAN)
        new = order(self.n, amount, iban, "Otra Persona" if account == "wrong_holder" else NAME)
        key, value, day = f"payout-{new.claim_id}-v1", Decimal(str(amount)), self.today()
        automatic = (
            account == "known"
            and amount <= LIMITS["automatico_hasta"]
            and not self.killed
            and self.reserved[day] + value <= LIMITS["tope_diario"]
        )
        blocked = account in ("wrong_holder", "bad_iban")
        self.ledger.lose_responses(lost)
        wf, task = self.ledger.start(new)
        self.ledger.lose_responses(0)
        self.orders.append(new)
        if blocked:
            assert task.result().status == "BLOCKED"
        elif automatic:
            assert task.result().status == "PAID"
            self.paid[key] = value
            self.reserved[day] += value
        else:
            assert not task.done() and wf.status == "PENDING_REVIEW"
            self.pending[new.claim_id] = (wf, [], amount)

    @precondition(lambda self: self.ledger is not None and self.pending)
    @rule(
        data=st.data(),
        who=st.sampled_from([DAVID, ELENA, CARLOS]),
        action=st.sampled_from([Action.APPROVE] * 4 + [Action.REJECT]),
    )
    def sign(self, data: Any, who: Any, action: Action) -> None:
        claim = data.draw(st.sampled_from(sorted(self.pending)))
        wf, signers, amount = self.pending[claim]
        limit = self.limits.get(who.sub, 0)
        allowed = limit > 0 and not (action == Action.APPROVE and (who.sub in signers or amount > limit))
        assert self.ledger.decide(wf, who, action) == allowed
        if not allowed:
            return
        if action == Action.APPROVE:
            signers.append(who.sub)
        if action == Action.REJECT:
            del self.pending[claim]
        elif len(signers) == 2:
            self.paid[f"payout-{claim}-v1"] = Decimal(str(amount))
            del self.pending[claim]

    @precondition(lambda self: self.ledger is not None)
    @rule(who=st.sampled_from([DAVID, ELENA]), limit=st.sampled_from([0, 1000, 4999.99, 5000, 5000]))
    def limit_changes(self, who: Any, limit: float) -> None:
        """Vale desde la siguiente acción. Lo ya firmado con el límite anterior sigue firmado."""
        self.ledger.limit(who, limit)
        self.limits[who.sub] = limit

    @precondition(lambda self: self.ledger is not None)
    @rule(who=st.sampled_from([DAVID, GOVERNOR, CARLOS]), engaged=st.booleans())
    def kill_switch(self, who: Any, engaged: bool) -> None:
        allowed = "ai_governance" in who.roles or (self.limits.get(who.sub, 0) > 0 and engaged)
        # 4 ojos: no lo reactiva quien lo pausó.
        same = self.killed and not engaged and who.sub == self.stopped_by
        try:
            self.ledger.switch(who, engaged)
        except HTTPException as e:
            assert (e.status_code == 409 and same) or (e.status_code == 403 and not allowed)
        else:
            assert allowed and not same
            self.killed, self.stopped_by = engaged, who.sub

    @precondition(lambda self: self.ledger is not None and self.orders)
    @rule(data=st.data(), automatic=st.booleans(), extra=st.sampled_from([0, 0, 1]))
    def repeat_transfer(self, data: Any, automatic: bool, extra: int) -> None:
        """Reintento tardío de la activity: misma clave, a veces con otro importe."""
        old = data.draw(st.sampled_from(self.orders))
        key = f"payout-{old.claim_id}-v1"
        if key not in self.paid:
            return
        again = old.model_copy(update={"amount": old.amount + extra})
        try:
            done = self.ledger.temporal.run(
                self.ledger.real(finance.execute_transfer, key[:-3], again, automatic, AGENT)
            )
        except ApplicationError as e:
            assert extra and "409" in str(e)
        else:
            # Con el Kill Switch activado se devuelve lo ya ordenado, sin ordenar nada nuevo.
            assert done["replayed"] and (not extra or (automatic and self.killed))

    @precondition(lambda self: self.ledger is not None)
    @rule(hours=st.sampled_from([1, 14, 24]))
    def time_passes(self, hours: int) -> None:
        self.ledger.temporal.clock += timedelta(hours=hours)

    @invariant()
    def money(self) -> None:
        if not self.ledger:
            return
        sent = self.ledger.transfers()
        assert sent == {k: [v] for k, v in self.paid.items()}
        booked: dict[str, Decimal] = defaultdict(Decimal)
        for row in self.ledger.db.rows(select(DailyPayout)):
            booked[row.day.isoformat()] += row.amount
        assert booked == {d: v for d, v in self.reserved.items() if v}
        assert all(v <= LIMITS["tope_diario"] for v in booked.values())


TestPayouts = PayoutMachine.TestCase
TestPayouts.settings = settings(max_examples=40, stateful_step_count=20, deadline=None, database=None)


def test_kill_switch_between_retries_does_not_lose_track_of_money_already_sent() -> None:
    """El banco ejecuta, la respuesta se pierde y se activa el Kill Switch: el dinero cuenta como enviado."""
    ledger = Ledger()
    try:
        ledger.lose_responses(1)
        ledger.on_retry = lambda: ledger._switch(GOVERNOR, True)
        wf, task = ledger.start(order(1, 900))
        assert ledger.transfers(), "El dinero salió"
        if not task.done():
            assert ledger.decide(wf, DAVID, Action.REJECT)
        assert task.result().status == "PAID", f"Dinero enviado y expediente {task.result().status}"
        assert ledger.db.rows(select(DailyPayout)), "El pago enviado ya no cuenta para el Tope diario"
    finally:
        ledger.close()
