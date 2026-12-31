"""Renovación de una póliza que vence: revisa sus siniestros, recalcula la prima y propone qué hacer (ADR 024)."""

import asyncio
from datetime import date
from typing import Any

from temporalio import workflow

from .base import rules_responsible, run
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
        Offer,
        OfferEnd,
        OfferStatus,
        Proposal,
        RenewalInput,
        RenewalOutcome,
        RenewalProposal,
        ReviewRequest,
        Route,
        RulesConfig,
    )
    from ..money import euros
    from ..rulebook import section_of
    from ..rules import billing, contract, renewals
    from ..rules.underwriting import risk_values
    from ..security.identity import SYSTEM, current_identity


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
        known, more = super().responsibles(), rules_responsible(self.renewal_rules, renewals.SECTION)
        return known if more in known else [*known, more]

    def basis(self) -> Any:
        """También la póliza: si un Suplemento la cambia, la Oferta enviada ya no la describe."""
        assert self.renewal_rules
        contract = {k: self.policy[k] for k in ("terms", "premium", "deductible", "effective_to")}
        return super().basis(), self.renewal_rules.version, contract

    def approval_blocker(self) -> str | None:
        if workflow.now().date() > self._expires():
            return "La póliza ya ha vencido: hace falta una solicitud nueva"
        return super().approval_blocker()

    def refusal(self, req: ReviewRequest) -> str | None:
        assert self.proposal
        if req.action == Action.REJECT:
            today = workflow.now().date()
            return renewals.lapse_blocker(today, self.proposal.notice_limit, self.policy["effective_to"])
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
        automatic, asked = True, False
        while True:
            end = None
            if self.decision.route == Route.HUMAN_REVIEW:
                ask = [] if asked else await self.askable()
                automatic, asked = False, True
                outcome = await self.await_human(required=self.signatures(), ask=ask)
                if outcome.action == Action.ACCEPT_OFFER:
                    end = OfferEnd.ACCEPTED
                elif outcome.action == Action.DECLINE_OFFER:
                    end = OfferEnd.DECLINED
                elif outcome.action != Action.APPROVE:
                    return await self._lapse(outcome.justification)
            end = end or await self.offer(self._proposal(automatic))
            if end == OfferEnd.DECLINED:
                return await self.finish(await self.close_offer(end))
            if end == OfferEnd.ACCEPTED:
                if await self._unchanged():
                    return await self._renew(await self.accepted(), automatic)
                await self._again(
                    "La póliza ha cambiado desde que se envió la oferta: hay que ofrecerla otra vez"
                )
            elif end == OfferEnd.EXPIRED:
                # El silencio no da de baja a nadie: alguien habla con el bróker.
                self._mark(OfferStatus.EXPIRED)
                await self.project("OFFER_EXPIRED", data=self._offers())
                await self._again("El bróker no ha contestado a la oferta de renovación")

    async def _unchanged(self) -> bool:
        """Entre la oferta y el sí puede haberse firmado un Suplemento."""
        self.policy = await run(pas.pas_get_policy, self.policy["id"], queue=config.TQ_PAS)
        return bool(self._basis == self.basis())

    async def _again(self, why: str) -> None:
        """Vuelve a una persona con los datos de hoy. La decisión que hubiera se tomó sobre otra cosa."""
        current_identity.set(SYSTEM)
        self._outcome, self._deciding = None, False
        self._discard_signatures()
        await self.assess()
        self.to_human(why)

    def _expires(self) -> date:
        return date.fromisoformat(self.policy["effective_to"])

    def _period(self) -> tuple[date, date]:
        start, end = renewals.next_period(self._expires())
        return start, contract.period(self.ex, start) if self.version >= 17 else end

    def _proposal(self, automatic: bool) -> Proposal:
        """Lo que se ofrece es lo que alguien ha visto: la prima ajustada manda sobre la calculada."""
        assert self.proposal and self.proposal.premium and self.rules
        p, terms = self.proposal, self.policy["terms"]
        premium = self.adjusted_premium or self.proposal.premium
        return Proposal(
            title=f"Renovación de la póliza {self.policy['id']}",
            premium=premium,
            deductible=p.deductible,
            options=renewals.options(premium, p.deductible, p.outcome, self.rules.package, self.kind),
            coverages=terms["coberturas"],
            lines=[
                (self.line.suma.etiqueta, euros(self.sum_insured())),
                *((f"Límite de {name}", euros(top)) for name, top in terms.get("sublimites", {}).items()),
                ("Prima anual hasta ahora", euros(p.premium_before)),
                ("Franquicia hasta ahora", euros(p.deductible_before)),
                *self._parties(self.policy.get("iban")),
            ],
            effective_from=self._period()[0].isoformat(),
            valid_days=self.terms.validez_oferta_dias,
            valid_to=renewals.last_moment(self._expires()),
            automatic=automatic,
            until_then="La póliza no se renueva hasta que acepte.",
            **self._contract(self._period()[0]),
        )

    async def close_offer(self, end: OfferEnd) -> str:
        """El bróker no renueva. La póliza sigue como está hasta que vence."""
        assert self.current
        self._mark(OfferStatus.DECLINED)
        await self.notify(
            "offer-closed",
            f"{self.case_id}: la póliza {self.policy['id']} no se renueva",
            f"Hemos anotado que no aceptan la oferta {self.current.number}. "
            f"La póliza sigue en vigor hasta el {self._expires():%d/%m/%Y}.",
        )
        await self.project(
            "OFFER_DECLINED",
            status="OFFER_DECLINED",
            clear_queue=True,
            closed=True,
            data=self._offers(),
            details={"offer": self.current.number},
        )
        return "OFFER_DECLINED"

    async def _renew(self, offer: Offer, automatic: bool) -> CaseResult:
        """Sale de la oferta aceptada, sin volver a calcular nada."""
        assert self.rules
        start, end = self._period()
        more: dict[str, Any] = {}
        if offer.billing and offer.effective_to:
            end = date.fromisoformat(offer.effective_to)
            bills = billing.starting(offer.billing, start).model_dump(mode="json")
            more = {"billing": bills, **contract.parties(self.ex)}
        found = await run(
            pas.pas_create_renewal,
            self.policy["id"],
            {
                "terms": renewals.renewed_terms(self.policy, risk_values(self.ex)),
                "premium": offer.premium,
                "deductible": offer.deductible,
                "effective_from": start.isoformat(),
                "effective_to": end.isoformat(),
                "rules_version": self.rules.version,
                "source_case": self.case_id,
                **more,
            },
            queue=config.TQ_PAS,
        )
        await self.notify(
            "approved",
            f"Póliza {self.policy['id']} renovada",
            f"Renovación {found['id']} desde el {start:%d/%m/%Y}, pendiente de firma. "
            f"Prima anual: {euros(offer.premium)}." + self._to_pay(),
        )
        await self.project(
            "RENEWAL_SENT_TO_PAS",
            status="PENDING_SIGNATURE",
            route=Route.AUTO_APPROVE if automatic else None,
            premium=offer.premium,
            data={"renewal_id": found["id"]},
            qa_sampled=self._sampled() if automatic else None,
            closed=True,
            details={"renewal_id": found["id"], "automatic": automatic},
        )
        return await self.finish("PENDING_SIGNATURE", found["id"])

    async def _lapse(self, why: str) -> CaseResult:
        self.decision = Decision(route=Route.AUTO_REJECT, reasons=[why])
        self._mark(OfferStatus.WITHDRAWN)
        await self.notify(
            "rejected",
            f"La póliza {self.policy['id']} no se renueva",
            f"Está en vigor hasta el {self._expires():%d/%m/%Y}. Motivo: {why}",
        )
        await self.project(
            "POLICY_NOT_RENEWED",
            status="NOT_RENEWED",
            closed=True,
            details={"reasons": [why]},
            **({"data": self._offers()} if self.offers else {}),
        )
        return await self.finish("NOT_RENEWED")
