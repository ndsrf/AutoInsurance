"""Siniestros: póliza firmada, fraude externo y disparo del pago."""

from typing import Any

from temporalio import workflow

from .base import CaseWorkflow, rules_responsible, run

with workflow.unsafe.imports_passed_through():
    from .. import config
    from ..activities import core, internal, pas
    from ..contracts import (
        Action,
        CaseInput,
        CaseResult,
        Decision,
        PayoutInput,
        Queue,
        Role,
        Route,
        RulesConfig,
    )
    from ..money import euros
    from ..products import INITIAL
    from ..rulebook import section_of
    from ..rules import claims as rules
    from ..rules import company, fitting
    from ..rules.finance import RULES_ENGINE
    from ..security.identity import current_identity


@workflow.defn
class ClaimsProcessingWorkflow(CaseWorkflow):
    review_queue = Queue.CLAIMS
    review_roles = (Role.CLAIMS,)
    allows_siu = True
    rules_roles = (Role.SENIOR_CLAIMS,)

    def __init__(self) -> None:
        super().__init__()
        self.policy: dict[str, Any] | None = None
        self.gate: Decision | None = None
        self.claim_rules: RulesConfig | None = None  # las que deciden este siniestro
        self.cover: dict[str, Any] = {}
        self.fraud: dict[str, Any] = {"level": "UNKNOWN", "alerts": []}

    def scope(self) -> tuple[str | None, float]:
        return "CLAIM", float(self.cover.get("payable") or 0)

    def rules_section(self) -> str:
        chosen = self.claim_rules or self.rules
        if self.policy is None or chosen is None:
            return super().rules_section()
        return company.claims_section(chosen.package, self.policy["lob"])

    def responsibles(self) -> list[dict[str, Any]]:
        out = super().responsibles()
        if self.claim_rules and self.rules and self.claim_rules.version != self.rules.version:
            out.append(rules_responsible(self.claim_rules, self.rules_section()))
        return out

    async def _claim_rules(self, lob: str) -> RulesConfig | None:
        """Las que rigen o, si la Compañía ha retirado el ramo, las de la póliza: el contrato sigue en pie."""
        assert self.policy
        if (
            self.rules is None
            or self.rules.package.line(section_of(lob))
            or not self.policy.get("rules_version")
        ):
            return self.rules
        return await run(core.load_rules, self.policy["rules_version"], queue=config.TQ_INGESTION)

    def approval_blocker(self) -> str | None:
        if self.gate:
            return self.gate.reasons[0]
        if self.fraud["level"] == "RED":
            return "Fraude alto: solo puede derivarse a SIU"
        if self.cover.get("payable", 0) <= 0:
            return "El importe no supera la franquicia"
        return super().approval_blocker()

    async def assess(self) -> None:
        claim = rules.risk_values(self.ex)
        number = claim.get("poliza")
        # Una póliza renovada pudo tener otras condiciones: cuentan las del día en que ocurrió.
        when = [str(claim["fecha"])] if self.version >= 16 and claim.get("fecha") else []
        self.policy = (
            await run(pas.pas_get_policy, str(number), *when, queue=config.TQ_PAS) if number else None
        )
        self.gate = rules.verify_policy(self.policy, number, claim.get("fecha"))
        data: dict[str, Any] = {}
        if self.policy:
            await self.bind(self.policy["holder_name"], self.policy["holder_nif"])
            data["policy"] = {
                k: self.policy[k]
                for k in (
                    "id", "lob", "status", "signed_at", "holder_name", "effective_from",
                    "effective_to", "deductible", "terms",
                )
            }  # fmt: skip
        if self.gate:
            self.decision = self.gate
            doubtful = [
                f for f in ("poliza", "fecha") if self.ex.fields[f].confidence < self.t["min_confidence"]
            ]
            if doubtful:
                # Un número de póliza mal leído no debe rechazar a un cliente.
                self.decision = Decision(
                    route=Route.HUMAN_REVIEW,
                    reasons=[f"Lectura dudosa: {', '.join(doubtful)}", *self.gate.reasons],
                )
        else:
            assert self.policy
            lob = self.policy["lob"]
            self.claim_rules = await self._claim_rules(lob)
            package = self.claim_rules.package if self.claim_rules else None
            if package and self.version >= 14:
                line = package.line(section_of(lob))
                section = company.claims_section(package, lob)
                words, labels = fitting.vocabulary(section, package), fitting.labels(section, package)
                await self.fit(words, claim, labels, bool(line and line.on_people))
                data["fits"] = {n: f.model_dump(mode="json") for n, f in self.fits.items()}
            self.cover = rules.coverage(
                claim,
                self.policy,
                company.coverage_types(package, lob) if package else None,
                self.fits.get("tipo"),
            )
            self.fraud = await run(
                internal.score_fraud,
                {
                    "claim_id": self.case_id,
                    "policy_id": self.policy["id"],
                    "invoice": claim.get("factura"),
                    "amount": claim.get("importe") or 0,
                    "occurred": claim.get("fecha"),
                    "policy_start": self.policy["effective_from"],
                },
                queue=config.TQ_FRAUD,
            )
            if package:
                self.decision = company.decide_claim(
                    self.ex,
                    self.policy,
                    self.cover,
                    self.fraud,
                    package,
                    self.t["min_confidence"],
                    company.papers_of(self.replies),
                    self.fits,
                )
            else:
                self.decision = rules.decide_claim(self.ex, self.cover, self.fraud, self.t)
                if lob not in INITIAL:
                    self.to_human("Este Expediente es anterior al ramo de la póliza: decide una persona")
            data |= {"coverage": self.cover, "fraud": self.fraud}
        if self.rules:
            data["rules"] = {"version": self.rules.version}
        await self.project(
            "CLAIM_ASSESSED",
            title=self.policy["holder_name"] if self.policy else "Póliza sin localizar",
            policy_id=str(number) if number else None,
            amount=self.cover.get("payable", claim.get("importe")),
            data={**data, "decision": self.decision.model_dump(mode="json")},
            details={"route": self.decision.route, "fraud": self.fraud["level"]},
        )

    @workflow.run
    async def run(self, inp: CaseInput) -> CaseResult:
        self.inp = inp
        await self.begin(inp.case_id, inp.kind, inp.broker_id, inp.channel)
        problem = await self.extract()
        await self.assess()
        self.doubt(problem)
        # Un rechazo por póliza sin firmar o una derivación a SIU no dependen de la IA.
        if self.decision.route == Route.AUTO_APPROVE and await self.killed():
            self.to_human("Kill Switch activado: revisión manual obligatoria")

        automatic = self.decision.route != Route.HUMAN_REVIEW
        approver = RULES_ENGINE
        if not automatic:
            outcome = await self.await_human()
            approver = current_identity.get().sub
            self.decision = {
                Action.APPROVE: Decision(route=Route.AUTO_APPROVE, reasons=["Aprobado por tramitación"]),
                Action.REJECT: Decision(route=Route.AUTO_REJECT, reasons=[outcome.justification]),
                Action.SEND_TO_SIU: Decision(route=Route.SIU, reasons=[outcome.justification]),
            }[outcome.action]
        route = self.decision.route if automatic else None

        if self.decision.route == Route.SIU:
            await self.project(
                "REFERRED_TO_SIU",
                status="SIU",
                route=route,
                closed=True,
                data={"decision": self.decision.model_dump(mode="json")},
                details={"reasons": self.decision.reasons},
            )
            return await self.finish("SIU")
        if self.decision.route == Route.AUTO_REJECT:
            await self.notify(
                "rejected", f"Siniestro {self.case_id} rechazado", "; ".join(self.decision.reasons)
            )
            await self.project(
                "CLAIM_REJECTED",
                status="REJECTED",
                route=route,
                closed=True,
                details={"reasons": self.decision.reasons, "automatic": automatic},
            )
            return await self.finish("REJECTED")

        assert self.policy
        amount = self.cover["payable"]
        await self.notify(
            "approved", f"Siniestro {self.case_id} aprobado", f"Importe a pagar: {euros(amount)}."
        )
        # Se proyecta antes de lanzar el pago: Finanzas comprueba este estado.
        await self.project(
            "CLAIM_APPROVED",
            status="PAYMENT_PENDING",
            route=route,
            amount=amount,
            closed=True,
            details={"approved_by": approver, "amount": amount},
        )
        payout = await run(
            core.start_payout,
            PayoutInput(
                claim_id=self.case_id,
                policy_id=self.policy["id"],
                broker_id=inp.broker_id,
                amount=amount,
                beneficiary=self.ex.val("beneficiario"),
                iban=self.ex.val("iban"),
                fraud_level=self.fraud["level"],
                claim_approved_by=approver,
            ),
            queue=config.TQ_INGESTION,
        )
        return await self.finish("PAYMENT_PENDING", payout)
