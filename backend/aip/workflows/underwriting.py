"""Suscripción multirramo y suplementos."""

import asyncio
from typing import Any

from temporalio import workflow

from .base import CaseWorkflow, run

with workflow.unsafe.imports_passed_through():
    from .. import config
    from ..activities import internal, pas
    from ..contracts import Action, CaseInput, CaseResult, Decision, Rating, ReviewRequest, Route
    from ..money import euros
    from ..rules import underwriting as rules


class UnderwritingWorkflow(CaseWorkflow):
    """Pasos comunes. Cada ramo aporta su enriquecimiento."""

    allows_premium = True

    def __init__(self) -> None:
        super().__init__()
        self.enrichment: dict[str, Any] = {}
        self.rating = Rating(premium=0, risk_profile="sin calcular")

    async def enrich(self, risk: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def sum_insured(self) -> float:
        return float(self.ex.val("capital" if self.kind == "LIFE" else "suma_asegurada") or 0)

    async def assess(self) -> None:
        risk = rules.risk_values(self.ex)
        await self.bind(risk.get("tomador"), risk.get("nif"))
        self.enrichment = await self.enrich(risk)
        self.rating = rules.rate(self.kind, risk, self.enrichment)
        self.decision = rules.decide(self.kind, self.ex, self.enrichment, self.rating, self.t)
        assert self.cfg
        data: dict[str, Any] = {
            "enrichment": self.enrichment,
            "rating": self.rating.model_dump(mode="json"),
            "decision": self.decision.model_dump(mode="json"),
        }
        if self.cfg.shadow_thresholds:
            # Modo Shadow: se compara, nunca decide.
            other = rules.decide(self.kind, self.ex, self.enrichment, self.rating, self.cfg.shadow_thresholds)
            data["shadow"] = {
                "version": self.cfg.shadow_version,
                "route": other.route,
                "agrees": other.route == self.decision.route,
            }
        await self.project(
            "RISK_ASSESSED",
            title=str(risk.get("tomador") or "Tomador sin identificar"),
            amount=self.sum_insured(),
            premium=self.rating.premium,
            data=data,
            details={"route": self.decision.route, "premium": self.rating.premium},
        )

    async def underwrite(self, inp: CaseInput) -> CaseResult:
        self.inp = inp
        await self.begin(inp.case_id, inp.kind, inp.broker_id, inp.channel)
        problem = await self.extract()
        await self.assess()
        if problem:
            self.to_human(problem)
        if self.decision.route != Route.HUMAN_REVIEW and await self.killed():
            self.to_human("Kill Switch activado: revisión manual obligatoria")

        if self.decision.route == Route.HUMAN_REVIEW:
            four_eyes = self.sum_insured() > self.t["four_eyes_sum"]
            outcome = await self.await_human(required=2 if four_eyes else 1)
            if outcome.action == Action.APPROVE:
                return await self._issue(automatic=False)
            return await self._reject([outcome.justification], automatic=False)
        if self.decision.route == Route.AUTO_REJECT:
            return await self._reject(self.decision.reasons, automatic=True)
        return await self._issue(automatic=True)

    def _sampled(self) -> bool:
        """Muestreo QA. `workflow.random()` es determinista en los replays."""
        assert self.inp
        return workflow.random().random() < self.t["qa_sampling_rate"] or self.inp.force_qa

    async def _issue(self, automatic: bool) -> CaseResult:
        assert self.inp
        risk = rules.risk_values(self.ex)
        premium = self.adjusted_premium or self.rating.premium
        skip = {"tomador", "nif", "efecto"}
        terms = {k: v for k, v in risk.items() if k not in skip}
        terms["coberturas"] = (
            ["Fallecimiento"] if self.kind == "LIFE" else ["Incendio", "Agua", "Robo", "Cristales"]
        )
        policy = await run(
            pas.pas_create_policy,
            {
                "lob": self.kind,
                "broker_id": self.inp.broker_id,
                "holder_name": risk["tomador"],
                "holder_nif": risk["nif"],
                "terms": terms,
                "premium": premium,
                "deductible": 0 if self.kind == "LIFE" else 150,
                "effective_from": risk.get("efecto") or workflow.now().date().isoformat(),
                "source_case": self.case_id,
            },
            queue=config.TQ_PAS,
        )
        await self.notify(
            "approved",
            f"Solicitud {self.case_id} aprobada",
            f"Póliza {policy['id']} emitida, pendiente de firma. Prima anual: {euros(premium)}.",
        )
        await self.project(
            "POLICY_SENT_TO_PAS",
            status="PENDING_SIGNATURE",
            route=Route.AUTO_APPROVE if automatic else None,
            policy_id=policy["id"],
            premium=premium,
            qa_sampled=self._sampled() if automatic else None,
            closed=True,
            details={"policy_id": policy["id"], "automatic": automatic},
        )
        return await self.finish("PENDING_SIGNATURE", policy["id"])

    async def _reject(self, reasons: list[str], automatic: bool) -> CaseResult:
        self.decision = Decision(route=Route.AUTO_REJECT, reasons=reasons)
        await self.notify("rejected", f"Solicitud {self.case_id} rechazada", "; ".join(reasons))
        await self.project(
            "APPLICATION_REJECTED",
            status="REJECTED",
            route=Route.AUTO_REJECT if automatic else None,
            qa_sampled=self._sampled() if automatic else None,
            closed=True,
            details={"reasons": reasons, "automatic": automatic},
        )
        return await self.finish("REJECTED")


async def locate(address: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    if not address:
        return {"found": False}, {"found": False}
    geo, building = await asyncio.gather(
        run(internal.fetch_geo, str(address), queue=config.TQ_INTERNAL),
        run(internal.fetch_building, str(address), queue=config.TQ_INTERNAL),
    )
    return geo, building


@workflow.defn
class PropertyUnderwritingWorkflow(UnderwritingWorkflow):
    async def enrich(self, risk: dict[str, Any]) -> dict[str, Any]:
        async def losses() -> dict[str, Any]:
            if not risk.get("nif"):
                return {"count": 0, "years": 3}
            return await run(internal.fetch_losses, risk["nif"], queue=config.TQ_INTERNAL)

        (geo, building), history = await asyncio.gather(locate(risk.get("direccion")), losses())
        return {"geo": geo, "building": building, "losses": history}

    @workflow.run
    async def run(self, inp: CaseInput) -> CaseResult:
        return await self.underwrite(inp)


@workflow.defn
class LifeUnderwritingWorkflow(UnderwritingWorkflow):
    async def enrich(self, risk: dict[str, Any]) -> dict[str, Any]:
        if risk.get("edad") is None:
            return {"actuarial": {"found": False}}
        table = await run(
            internal.fetch_mortality,
            int(risk["edad"]),
            bool(risk.get("fumador")),
            queue=config.TQ_INTERNAL,
        )
        return {"actuarial": table}

    @workflow.run
    async def run(self, inp: CaseInput) -> CaseResult:
        return await self.underwrite(inp)


@workflow.defn
class EndorsementWorkflow(CaseWorkflow):
    def __init__(self) -> None:
        super().__init__()
        self.policy: dict[str, Any] | None = None
        self.changes: dict[str, Any] = {}
        self.delta = 0.0

    def approval_blocker(self) -> str | None:
        if self.policy is None:
            return "La póliza no existe en el PAS: corrige el número"
        if not self.policy["in_force"]:
            return "La póliza no está firmada y vigente"
        return None if self.changes else "No hay ningún cambio que aplicar"

    async def assess(self) -> None:
        number = self.ex.val("poliza")
        self.policy = await run(pas.pas_get_policy, str(number), queue=config.TQ_PAS) if number else None
        data: dict[str, Any] = {}
        enrichment: dict[str, Any] = {}
        self.changes, self.delta = {}, 0.0
        if self.policy:
            await self.bind(self.policy["holder_name"], self.policy["holder_nif"])
            terms, lob = self.policy["terms"], self.policy["lob"]
            self.changes = rules.endorsement_changes(self.ex, terms)
            if lob == "LIFE":
                age, smoker = int(terms.get("edad", 40)), bool(terms.get("fumador"))
                enrichment["actuarial"] = await run(
                    internal.fetch_mortality, age, smoker, queue=config.TQ_INTERNAL
                )
            else:
                geo, building = await locate(terms.get("direccion"))
                enrichment = {"geo": geo, "building": building}
                if "direccion" in self.changes:
                    new_geo, new_building = await locate(self.changes["direccion"])
                    enrichment = {"before": enrichment, "geo": new_geo, "building": new_building}
            rating, self.delta = rules.rate_endorsement(lob, self.policy, self.changes, enrichment)
            data = {
                "rating": rating.model_dump(mode="json"),
                "premium_before": self.policy["premium"],
                "premium_delta": self.delta,
                "diff": rules.endorsement_diff(self.changes, terms),
                "policy": {"id": self.policy["id"], "status": self.policy["status"], "terms": terms},
            }
        self.decision = rules.decide_endorsement(self.ex, self.policy, self.changes, enrichment, self.t)
        key = rules.sum_key(self.policy["terms"]) if self.policy else ""
        await self.project(
            "ENDORSEMENT_ASSESSED",
            title=self.policy["holder_name"] if self.policy else "Póliza sin localizar",
            policy_id=self.policy["id"] if self.policy else None,
            amount=self.changes.get(key),
            premium=self.delta,
            data={
                **data,
                "enrichment": enrichment,
                "decision": self.decision.model_dump(mode="json"),
            },
            details={"route": self.decision.route, "premium_delta": self.delta},
        )

    @workflow.run
    async def run(self, inp: CaseInput) -> CaseResult:
        self.inp = inp
        await self.begin(inp.case_id, inp.kind, inp.broker_id, inp.channel)
        problem = await self.extract()
        await self.assess()
        if problem:
            self.to_human(problem)
        if self.decision.route != Route.HUMAN_REVIEW and await self.killed():
            self.to_human("Kill Switch activado: revisión manual obligatoria")
        automatic = self.decision.route != Route.HUMAN_REVIEW
        if not automatic:
            outcome: ReviewRequest = await self.await_human()
            if outcome.action == Action.APPROVE:
                self.decision = Decision(route=Route.AUTO_APPROVE, reasons=["Aprobado por suscripción"])
            else:
                self.decision = Decision(route=Route.AUTO_REJECT, reasons=[outcome.justification])
        sampled = (
            workflow.random().random() < self.t["qa_sampling_rate"] or inp.force_qa if automatic else None
        )
        if self.decision.route == Route.AUTO_REJECT:
            await self.notify(
                "rejected", f"Suplemento {self.case_id} rechazado", "; ".join(self.decision.reasons)
            )
            await self.project(
                "ENDORSEMENT_REJECTED",
                status="REJECTED",
                route=Route.AUTO_REJECT if automatic else None,
                qa_sampled=sampled,
                closed=True,
                details={"reasons": self.decision.reasons},
            )
            return await self.finish("REJECTED")

        assert self.policy
        created = await run(
            pas.pas_create_endorsement,
            self.policy["id"],
            {
                "changes": self.changes,
                "premium_delta": self.delta,
                "source_case": self.case_id,
            },
            queue=config.TQ_PAS,
        )
        await self.notify(
            "approved",
            f"Suplemento {created['id']} aprobado",
            f"Pendiente de firma. Variación de prima: {euros(self.delta, signed=True)}.",
        )
        await self.project(
            "ENDORSEMENT_SENT_TO_PAS",
            status="PENDING_SIGNATURE",
            route=Route.AUTO_APPROVE if automatic else None,
            qa_sampled=sampled,
            data={"endorsement_id": created["id"]},
            closed=True,
            details={"endorsement_id": created["id"], "automatic": automatic},
        )
        return await self.finish("PENDING_SIGNATURE", created["id"])
