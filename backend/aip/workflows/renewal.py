"""Renovación de una póliza que vence: revisa sus siniestros, recalcula la prima y propone qué hacer (ADR 024)."""

import asyncio
from datetime import date
from typing import Any

from temporalio import workflow

from .base import rules_responsible, run
from .offers import OfferEnd, Proposal
from .underwriting import UnderwritingWorkflow

with workflow.unsafe.imports_passed_through():
    from .. import config
    from ..activities import core as core_acts
    from ..activities import pas
    from ..contracts import (
        Action,
        CaseResult,
        ClaimsRecord,
        Decision,
        RenewalInput,
        RenewalOutcome,
        RenewalProposal,
        ReviewRequest,
        Route,
        RulesConfig,
    )
    from ..money import euros
    from ..rulebook import section_of
    from ..rules import renewals
    from ..rules.underwriting import risk_values

TEXTS = {
    RenewalOutcome.RENEW: "La póliza se puede renovar en estas condiciones.",
    RenewalOutcome.CHANGE: "La póliza se puede renovar, con otras condiciones.",
    RenewalOutcome.LAPSE: "La póliza se puede renovar en estas condiciones.",
}


@workflow.defn
class RenewalWorkflow(UnderwritingWorkflow):
    """El `kind` es el Ramo de la póliza: comparte sus campos, sus Consultas, su tarifa y su agente."""

    def __init__(self) -> None:
        super().__init__()
        self.policy: dict[str, Any] = {}
        self.record = ClaimsRecord()
        self.added = 0
        self.proposal: RenewalProposal | None = None
        # Las que dicen si se renueva. Solo son otras que `self.rules` si la Compañía ya no ofrece el Ramo.
        self.renewal_rules: RulesConfig | None = None
        self.old_rules: RulesConfig | None = None

    # --- Puntos de extensión -------------------------------------------------
    def responsibles(self) -> list[dict[str, Any]]:
        assert self.renewal_rules
        return [*super().responsibles(), rules_responsible(self.renewal_rules, renewals.SECTION)]

    def refusal(self, req: ReviewRequest) -> str | None:
        assert self.proposal
        if req.action == Action.REJECT:
            return renewals.lapse_blocker(workflow.now().date(), self.proposal.notice_limit)
        against = self.proposal.outcome == RenewalOutcome.LAPSE
        if req.action == Action.APPROVE and against and not req.justification.strip():
            return "La propuesta es no renovar: justifica por qué se renueva"
        return None

    # --- Propuesta ---------------------------------------------------------------
    async def _pin_rules(self) -> None:
        """La tarifa es la que rige hoy. Si la Compañía ha retirado el Ramo, la de la póliza."""
        assert self.rules
        if self.rules is self.old_rules:
            return
        self.renewal_rules = self.rules
        if section_of(self.kind) not in self.rules.package.sections():
            self.old_rules = self.rules = await run(
                core_acts.load_rules, self.policy["rules_version"], queue=config.TQ_INGESTION
            )

    async def _load(self) -> None:
        """La póliza y sus siniestros pueden cambiar mientras alguien decide."""
        assert isinstance(self.inp, RenewalInput)
        number = self.inp.policy_id
        self.policy, changes, claims = await asyncio.gather(
            run(pas.pas_get_policy, number, queue=config.TQ_PAS),
            run(pas.pas_get_endorsements, number, queue=config.TQ_PAS),
            run(core_acts.policy_claims, number, queue=config.TQ_INGESTION),
        )
        start = self.policy["effective_from"]
        self.added = sum(
            bool(e["signed_at"]) and "coberturas" in e["changes"] and e["signed_at"][:10] >= start
            for e in changes
        )
        self.record = renewals.claims_record(claims, self.policy)
        await self._pin_rules()
        self.ex = renewals.up_to_date(self.ex, self.policy, self.specs)

    async def assess(self) -> None:
        await self._load()
        assert self.rules and self.renewal_rules
        policy, risk = self.policy, risk_values(self.ex)
        await self.bind(policy["holder_name"], policy["holder_nif"])
        self.enrichment = renewals.with_own_claims(await self.enrich(risk), self.record)
        self.rating, self.proposal, self.decision = renewals.propose(
            self.kind,
            self.ex,
            self.enrichment,
            policy,
            self.record,
            self.rules.package,
            self.renewal_rules.package,
            self.t["min_confidence"],
            self.added,
        )
        await self.project(
            "RENEWAL_ASSESSED",
            title=policy["holder_name"],
            policy_id=policy["id"],
            amount=self.sum_insured(),
            premium=self.proposal.premium,
            rules_version=self.rules.version,
            data={
                "extraction": self.ex.model_dump(mode="json"),
                "enrichment": self.enrichment,
                "rating": self.rating.model_dump(mode="json") if self.rating else None,
                "renewal": self.proposal.model_dump(mode="json"),
                "policy": policy,
                "decision": self.decision.model_dump(mode="json"),
                "rules": {"version": self.renewal_rules.version, "tariff": self.rules.version},
            },
            details={
                "route": self.decision.route,
                "proposal": self.proposal.outcome,
                "premium": self.proposal.premium,
            },
        )

    # --- Recorrido -----------------------------------------------------------------
    @workflow.run
    async def run(self, inp: RenewalInput) -> CaseResult:
        self.inp = inp
        await self.begin(inp.case_id, inp.kind, inp.broker_id, inp.channel)
        await self.assess()
        if self.decision.route != Route.HUMAN_REVIEW and await self.killed():
            self.to_human("Kill Switch activado: revisión manual obligatoria")
        automatic = self.decision.route != Route.HUMAN_REVIEW
        ask = await self.askable()
        while True:
            if self.decision.route == Route.HUMAN_REVIEW:
                automatic = False
                outcome = await self.await_human(required=self.signatures(), ask=ask)
                ask = []
                if outcome.action == Action.REJECT:
                    return await self._lapse(outcome.justification)
                if outcome.action == Action.DECLINE_OFFER:
                    return await self._declined()
                if outcome.action == Action.ACCEPT_OFFER:
                    return await self._renew(automatic=False)
            assert self.proposal and self.proposal.premium
            offered = self._contract()
            end = await self.offer(self._offer(automatic))
            if end == OfferEnd.DECLINED:
                return await self._declined()
            if end == OfferEnd.ACCEPTED:
                self.policy = await run(pas.pas_get_policy, inp.policy_id, queue=config.TQ_PAS)
                if self._contract() == offered:
                    return await self._renew(automatic)
                await self.assess()
                self.to_human(
                    "La póliza ha cambiado desde que se envió la oferta: hay que ofrecerla otra vez"
                )
            elif end == OfferEnd.EXPIRED:
                await self.assess()
                self.to_human("El bróker no ha contestado a la oferta de renovación")

    def _contract(self) -> tuple[Any, ...]:
        return tuple(self.policy[k] for k in ("terms", "premium", "deductible", "effective_to"))

    def _period(self) -> tuple[date, date]:
        return renewals.next_period(date.fromisoformat(self.policy["effective_to"]))

    def _offer(self, automatic: bool) -> Proposal:
        """Lo que se ofrece es lo que alguien ha visto: la prima ajustada manda sobre la calculada."""
        assert self.proposal
        return Proposal(
            premium=self.adjusted_premium or self.proposal.premium,
            deductible=self.proposal.deductible,
            coverages=self.policy["terms"]["coberturas"],
            effective_from=self._period()[0].isoformat(),
            automatic=automatic,
            subject=f"Renovación de la póliza {self.policy['id']}",
            intro=TEXTS[self.proposal.outcome],
        )

    async def _renew(self, automatic: bool) -> CaseResult:
        """Sale de la oferta aceptada, sin volver a calcular nada."""
        assert self.current and self.rules
        start, end = self._period()
        found = await run(
            pas.pas_create_renewal,
            self.policy["id"],
            {
                "terms": renewals.renewed_terms(self.policy, risk_values(self.ex)),
                "premium": self.current.premium,
                "deductible": self.current.deductible,
                "effective_from": start.isoformat(),
                "effective_to": end.isoformat(),
                "rules_version": self.rules.version,
                "source_case": self.case_id,
            },
            queue=config.TQ_PAS,
        )
        await self.notify(
            "approved",
            f"Póliza {self.policy['id']} renovada",
            f"Renovación {found['id']} desde el {start:%d/%m/%Y}, pendiente de firma. "
            f"Prima anual: {euros(self.current.premium)}.",
        )
        await self.project(
            "RENEWAL_SENT_TO_PAS",
            status="PENDING_SIGNATURE",
            route=Route.AUTO_APPROVE if automatic else None,
            premium=self.current.premium,
            data={"renewal_id": found["id"]},
            qa_sampled=self._sampled() if automatic else None,
            closed=True,
            details={"renewal_id": found["id"], "automatic": automatic},
        )
        return await self.finish("PENDING_SIGNATURE", found["id"])

    async def _lapse(self, why: str) -> CaseResult:
        self.decision = Decision(route=Route.AUTO_REJECT, reasons=[why])
        ends = date.fromisoformat(self.policy["effective_to"])
        await self.notify(
            "rejected",
            f"La póliza {self.policy['id']} no se renueva",
            f"Sigue en vigor hasta el {ends:%d/%m/%Y}. Motivo: {why}",
        )
        await self.project(
            "POLICY_NOT_RENEWED", status="NOT_RENEWED", closed=True, details={"reasons": [why]}
        )
        return await self.finish("NOT_RENEWED")
