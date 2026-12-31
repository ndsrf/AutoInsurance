"""Pagos de bajo importe y conciliación de primas (namespace finance-prod)."""

from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.exceptions import ActivityError

from .base import HUMAN_REASONS, CaseWorkflow, failure_type, run

with workflow.unsafe.imports_passed_through():
    from .. import config
    from ..activities import finance, pas
    from ..contracts import (
        Action,
        CaseResult,
        Decision,
        PayoutInput,
        PremiumInput,
        Queue,
        Role,
        Route,
    )
    from ..money import euros
    from ..rules import company
    from ..rules import finance as rules
    from ..rules.billing import split_reference
    from ..rules.underwriting import critical_doubts


@workflow.defn
class LowValuePayoutWorkflow(CaseWorkflow):
    review_queue = Queue.FINANCE
    review_roles = (Role.FINANCE,)
    order: PayoutInput

    def scope(self) -> tuple[str | None, float]:
        return "PAYOUT", self.order.amount

    async def _close(self, status: str, event: str, claim_status: str, **details: Any) -> CaseResult:
        await self.project(event, status=status, closed=True, details=details)
        await self.project(event, case_id=self.order.claim_id, status=claim_status, details=details)
        return await self.finish(status, details.get("transfer_id"))

    @workflow.run
    async def run(self, order: PayoutInput) -> CaseResult:
        self.order = order
        await self.begin(f"payout-{order.claim_id}", "PAYOUT", order.broker_id, "INTERNAL")
        assert self.cfg
        agent = self.cfg.agent_id
        check = await run(finance.validate_payout, order, queue=config.TQ_FINANCE)
        hard, soft = rules.payout_blockers(check)
        await self.project(
            "PAYOUT_VALIDATED",
            amount=order.amount,
            policy_id=order.policy_id,
            data={
                "payout": {
                    "claim_id": order.claim_id,
                    "beneficiary": order.beneficiary,
                    "iban": rules.mask_iban(order.iban),
                    "fraud_level": order.fraud_level,
                    "claim_approved_by": order.claim_approved_by,
                    "idempotency_key": rules.payout_key(order.claim_id),
                    "checks": check,
                },
                **({"rules": {"version": self.rules.version}} if self.rules else {}),
            },
            details={"blockers": hard, "warnings": soft},
        )
        if hard:
            self.decision = Decision(route=Route.AUTO_REJECT, reasons=hard)
            return await self._close("BLOCKED", "PAYOUT_BLOCKED", "PAYMENT_BLOCKED", reasons=hard)

        reasons = list(soft)
        if self.rules:
            package = self.rules.package
            by_rules = order.claim_approved_by == rules.RULES_ENGINE
            reasons += company.payout_reviews(order.amount, order.fraud_level, by_rules, package)
            daily_cap = package.pagos.condiciones.tope_diario
        else:
            daily_cap = self.t["daily_cap"]
        if not self.rules and order.amount > self.t["max_auto_payout"]:
            reasons.append(f"Importe superior al umbral automático ({euros(self.t['max_auto_payout'], 0)})")
        if await self.killed():
            reasons.append("Kill Switch de pagos activado")
        if not reasons:
            day = rules.business_day(workflow.now())
            if not await run(
                finance.reserve_daily_cap, day, order.amount, daily_cap, queue=config.TQ_FINANCE
            ):
                reasons.append("Tope diario de pagos desatendidos alcanzado")

        transfer = None
        if not reasons:
            try:
                transfer = await self._transfer(automatic=True, agent=agent)
            except ActivityError as e:
                if failure_type(e) != "KillSwitchActive":
                    raise
                await run(finance.release_daily_cap, queue=config.TQ_FINANCE)
                reasons.append(HUMAN_REASONS["KillSwitchActive"])
        automatic = transfer is not None
        if transfer is None:
            self.decision = Decision(route=Route.HUMAN_REVIEW, reasons=reasons)
            outcome = await self.await_human(required=2)
            if outcome.action != Action.APPROVE:
                return await self._close(
                    "REJECTED", "PAYOUT_REJECTED", "PAYMENT_BLOCKED", reasons=[outcome.justification]
                )
            transfer = await self._transfer(automatic=False, agent=agent)

        await run(
            finance.post_erp_entry, "600-SINIESTROS", order.claim_id, -order.amount, queue=config.TQ_FINANCE
        )
        await self.project(
            "TRANSFER_SETTLED",
            route=Route.AUTO_APPROVE if automatic else None,
            data={"transfer": {k: transfer[k] for k in ("id", "status", "at", "replayed")}},
            details={"transfer_id": transfer["id"], "replayed": transfer["replayed"]},
        )
        self.decision = Decision(route=Route.AUTO_APPROVE, reasons=[])
        return await self._close(
            "PAID", "PAYOUT_COMPLETED", "PAID", transfer_id=transfer["id"], automatic=automatic
        )

    async def _transfer(self, automatic: bool, agent: str) -> dict[str, Any]:
        return await run(finance.execute_transfer, self.order, automatic, agent, queue=config.TQ_FINANCE)


@workflow.defn
class PremiumReconciliationWorkflow(CaseWorkflow):
    review_queue = Queue.FINANCE
    review_roles = (Role.FINANCE,)
    MAX_POLLS_PER_RUN = 100

    def __init__(self) -> None:
        super().__init__()
        self.receivable: dict[str, Any] | None = None
        self.bank: dict[str, Any] = {"status": "NOT_FOUND", "amount": None}
        self._wake = False

    @workflow.signal
    def bank_movement(self) -> None:
        """El banco avisa de un movimiento: no hace falta esperar al temporizador."""
        self._wake = True
        self._refresh = self._reviewing

    def scope(self) -> tuple[str | None, float]:
        """La mayor de las dos: aceptar un cobro menor también es decidir sobre la prima que falta."""
        expected = self.receivable["expected"] if self.receivable else 0
        return "PREMIUM", float(max(self.bank["amount"] or 0, expected))

    def approval_blocker(self) -> str | None:
        if self.receivable is None:
            return "La referencia no existe en el PAS: corrígela"
        if self.receivable["paid"]:
            return "La prima ya consta cobrada en el PAS"
        if self.bank["status"] != "CONFIRMED":
            return "Finanzas todavía no confirma la recepción de los fondos"
        return None

    async def _query_bank(self) -> None:
        self.bank = await run(
            finance.get_incoming_transfer, str(self.ex.val("referencia")), queue=config.TQ_FINANCE
        )

    async def assess(self) -> None:
        reference = self.ex.val("referencia")
        self.receivable = (
            await run(pas.pas_get_receivable, str(reference), queue=config.TQ_PAS) if reference else None
        )
        if reference:
            await self._query_bank()
        reasons = [f"Posible prompt injection: «{f}»" for f in self.ex.injection_flags]
        reasons += critical_doubts("PREMIUM", self.ex, self.t["min_confidence"])
        if self.receivable is None:
            reasons.append("La referencia no existe en el PAS")
        elif self.receivable["paid"]:
            reasons.append("La prima ya consta cobrada en el PAS")
        else:
            await self.bind(self.receivable["holder_name"], self.receivable["holder_nif"])
        self.decision = Decision(route=Route.HUMAN_REVIEW if reasons else Route.AUTO_APPROVE, reasons=reasons)
        await self.project(
            "PREMIUM_LOCATED",
            title=self.receivable["holder_name"] if self.receivable else "Referencia sin localizar",
            policy_id=split_reference(str(reference))[0] if reference else None,
            amount=self.ex.val("importe"),
            data={"reconciliation": self._view(), "decision": self.decision.model_dump(mode="json")},
            details={"bank": self.bank["status"]},
        )

    def _view(self) -> dict[str, Any]:
        expected = self.receivable["expected"] if self.receivable else None
        received = self.bank["amount"] if self.bank["status"] == "CONFIRMED" else None
        diff = round(received - expected, 2) if received is not None and expected is not None else None
        return {
            "declared": self.ex.val("importe"),
            "expected": expected,
            "received": received,
            "difference": diff,
            "bank_status": self.bank["status"],
        }

    async def _wait_for_funds(self, inp: PremiumInput) -> bool:
        """Espera duradera con intervalos crecientes. False si vence el plazo."""
        polls, waited = inp.polls, inp.waited_seconds
        if self.bank["status"] != "CONFIRMED":
            await self.project("FUNDS_IN_TRANSIT", status="IN_TRANSIT", data={"reconciliation": self._view()})
        while self.bank["status"] != "CONFIRMED":
            if waited >= self.t["max_wait_seconds"]:
                return False
            pause = min(self.t["poll_seconds"] * 1.5 ** min(polls, 20), 4 * 3600)
            started = workflow.now()
            try:
                await workflow.wait_condition(lambda: self._wake, timeout=timedelta(seconds=pause))
            except TimeoutError:
                pass
            self._wake = False
            waited += (workflow.now() - started).total_seconds()
            polls += 1
            await self._query_bank()
            suggested = workflow.info().is_continue_as_new_suggested()
            if self.bank["status"] != "CONFIRMED" and (
                suggested or polls - inp.polls >= self.MAX_POLLS_PER_RUN
            ):
                await workflow.wait_condition(workflow.all_handlers_finished)
                workflow.continue_as_new(
                    inp.model_copy(
                        update={
                            "document": None,
                            "attachments": [],
                            "structured": {k: f.value for k, f in self.ex.fields.items()},
                            "version": self.version,
                            "rules_version": self.rules.version if self.rules else None,
                            "polls": polls,
                            "waited_seconds": waited,
                        }
                    )
                )
        return True

    @workflow.run
    async def run(self, inp: PremiumInput) -> CaseResult:
        self.inp = inp
        await self.begin(inp.case_id, inp.kind, inp.broker_id, inp.channel, inp.version, inp.rules_version)
        problem = await self.extract()
        await self.assess()
        self.doubt(problem)
        if self.decision.route != Route.HUMAN_REVIEW:
            if not await self._wait_for_funds(inp):
                self.to_human("Plazo de espera agotado sin confirmar los fondos")
            else:
                assert self.receivable
                expected, received = self.receivable["expected"], self.bank["amount"]
                if self.rules:
                    found = company.premium_reviews(expected, received, self.rules.package)
                else:
                    ok, diff = rules.reconcile(expected, received, self.t["tolerance"])
                    text = f"Descuadre de {euros(diff, signed=True)} respecto a la prima del PAS"
                    found = [] if ok else [text]
                if found:
                    self.decision = Decision(route=Route.HUMAN_REVIEW, reasons=found)
                elif await self.killed():
                    self.to_human("Kill Switch activado: revisión manual obligatoria")
        await self.project("BANK_CHECKED", data={"reconciliation": self._view()})

        automatic = self.decision.route != Route.HUMAN_REVIEW
        if not automatic:
            outcome = await self.await_human()
            if outcome.action != Action.APPROVE:
                self.decision = Decision(route=Route.AUTO_REJECT, reasons=[outcome.justification])
                await self.project(
                    "RECONCILIATION_REJECTED",
                    status="REJECTED",
                    closed=True,
                    details={"reason": outcome.justification},
                )
                return await self.finish("REJECTED")

        reference = str(self.ex.val("referencia"))
        amount = self.bank["amount"]
        updated = await run(
            pas.pas_register_premium,
            reference,
            {
                "amount": amount,
                "bank_reference": self.ex.val("ref_banco"),
                "source_case": self.case_id,
            },
            queue=config.TQ_PAS,
        )
        # Los impuestos y recargos se cobran por cuenta de otros: no son prima.
        taxes = (self.receivable or {}).get("taxes") or 0
        net = round(amount - taxes, 2)
        await run(finance.post_erp_entry, "700-PRIMAS", reference, net, queue=config.TQ_FINANCE)
        if taxes:
            await run(
                finance.post_erp_entry,
                "475-IMPUESTOS",
                reference,
                taxes,
                "erp-taxes",
                queue=config.TQ_FINANCE,
            )
        await self.notify("paid", f"Prima de {reference} cobrada", f"Importe conciliado: {euros(amount)}.")
        await self.project(
            "PREMIUM_POSTED_TO_PAS",
            status="PREMIUM_PAID",
            route=Route.AUTO_APPROVE if automatic else None,
            closed=True,
            data={"pas_status": updated["status"], "reconciliation": self._view()},
            details={"reference": reference, "amount": amount, "automatic": automatic},
        )
        return await self.finish("PREMIUM_PAID", reference)
