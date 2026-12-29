"""Suscripción multirramo y suplementos."""

import asyncio
from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

from .base import CaseWorkflow, agent_responsible, rules_responsible, run
from .research import investigate

with workflow.unsafe.imports_passed_through():
    from .. import config
    from ..activities import core as core_acts
    from ..activities import internal, pas
    from ..contracts import (
        Action,
        AgentConfig,
        CaseInput,
        CaseResult,
        Decision,
        ProductConfig,
        Rating,
        Research,
        ReviewRequest,
        Role,
        Route,
        RulesConfig,
    )
    from ..lines import is_line
    from ..llm.schemas import SPECS
    from ..lookups import LINE_LOOKUPS, LOOKUPS
    from ..money import euros
    from ..products import INITIAL, INITIAL_VERSION, LABELS
    from ..registry import RESEARCH
    from ..rulebook import CoverTerms, Package, section_of
    from ..rules import company
    from ..rules import research as research_rules
    from ..rules import underwriting as rules


LOOKUP_RETRY = RetryPolicy(initial_interval=timedelta(seconds=1), maximum_attempts=4)


def product_responsible(product: ProductConfig) -> dict[str, Any]:
    owner = product.responsible
    return {
        "rules": f"tarifa {LABELS[product.lob]}",
        "version": product.version,
        "responsible": owner.model_dump() if owner else None,
    }


class UnderwritingWorkflow(CaseWorkflow):
    """Pasos comunes. Cada ramo aporta su enriquecimiento."""

    allows_premium = True
    rules_roles = (Role.SENIOR_UNDERWRITER,)

    def __init__(self) -> None:
        super().__init__()
        self.enrichment: dict[str, Any] = {}
        self.rating: Rating | None = None

    async def enrich(self, risk: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def sum_insured(self) -> float:
        return float(self.ex.val("capital" if self.kind == "LIFE" else "suma_asegurada") or 0)

    def scope(self) -> tuple[str | None, float]:
        return self.kind, self.sum_insured()

    def responsibles(self) -> list[dict[str, Any]]:
        return (
            super().responsibles()
            if self.rules
            else [*super().responsibles(), product_responsible(self.product)]
        )

    def signatures(self) -> int:
        limit = self.terms.dos_firmas_por_encima_de if self.rules else self.t["four_eyes_sum"]
        return 2 if self.sum_insured() > limit else 1

    @property
    def terms(self) -> CoverTerms:
        assert self.rules
        return self.rules.package.section(section_of(self.kind)).condiciones

    def _decide(self, risk: dict[str, Any], t: dict[str, float]) -> tuple[Rating | None, Decision]:
        if self.rules:
            return company.underwrite(
                self.kind, self.ex, self.enrichment, self.rules.package, t["min_confidence"]
            )
        complete = self.version < 3 or not rules.missing_facts(self.kind, risk)
        rating = rules.rate(self.kind, risk, self.enrichment, self.product.terms) if complete else None
        before = {"life_rejects": self.version < 7, "unclassified_ok": self.version < 8}
        # Lo que falta es crítico: la decisión va a una persona aunque aquí la prima conste a 0.
        shown = rating or Rating(premium=0, risk_profile="sin calcular")
        return rating, rules.decide(self.kind, self.ex, self.enrichment, shown, t, **before)

    async def assess(self) -> None:
        risk = rules.risk_values(self.ex)
        await self.bind(risk.get("tomador"), risk.get("nif"))
        self.enrichment = await self.enrich(risk)
        self.rating, self.decision = self._decide(risk, self.t)
        premium = self.rating.premium if self.rating else None
        assert self.cfg
        data: dict[str, Any] = {
            "enrichment": self.enrichment,
            "rating": self.rating.model_dump(mode="json") if self.rating else None,
            "decision": self.decision.model_dump(mode="json"),
        }
        if self.cfg.shadow_thresholds:
            # Modo Shadow: se compara, nunca decide.
            other = self._decide(risk, self.cfg.shadow_thresholds)[1]
            data["shadow"] = {
                "version": self.cfg.shadow_version,
                "route": other.route,
                "agrees": other.route == self.decision.route,
            }
        details: dict[str, Any] = {"route": self.decision.route, "premium": premium}
        if self.rules:
            data["rules"] = {"version": self.rules.version}
            details["rules_version"] = self.rules.version
        elif self.version >= 3:
            data["product"] = {"lob": self.kind, "version": self.product.version}
            details["product_version"] = self.product.version
        await self.project(
            "RISK_ASSESSED",
            title=str(risk.get("tomador") or "Tomador sin identificar"),
            amount=self.sum_insured(),
            premium=premium,
            data=data,
            details=details,
        )

    async def underwrite(self, inp: CaseInput) -> CaseResult:
        self.inp = inp
        await self.begin(inp.case_id, inp.kind, inp.broker_id, inp.channel)
        if self.rules and section_of(self.kind) not in self.rules.package.sections():
            # La entrada ya lo comprueba: se ha retirado justo entonces.
            return await self._reject(["La Compañía ya no ofrece este ramo"], automatic=True)
        # Antes de la versión 3 los precios estaban en el código, con los valores de la inicial.
        if self.kind in INITIAL:
            self.product = INITIAL[self.kind]
        if 3 <= self.version < 10:
            self.product = await run(core_acts.load_product, self.kind, queue=config.TQ_INGESTION)
        problem = await self.extract()
        await self.assess()
        self.doubt(problem)
        if self.decision.route != Route.HUMAN_REVIEW and await self.killed():
            self.to_human("Kill Switch activado: revisión manual obligatoria")

        if self.decision.route == Route.HUMAN_REVIEW:
            outcome = await self.await_human(required=self.signatures(), ask=await self.askable())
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
        assert self.rating
        premium = self.adjusted_premium or self.rating.premium
        skip = {"tomador", "nif", "efecto"}
        terms = {k: v for k, v in risk.items() if k not in skip}
        if self.rules:
            coverages, deductible = self.terms.coberturas, self.terms.franquicia
            pinned = {"rules_version": self.rules.version}
        else:
            coverages, deductible = self.product.terms.coverages, self.product.terms.deductible
            pinned = {"product_version": self.product.version} if self.version >= 3 else {}
        terms["coberturas"] = coverages
        if self.rules and is_line(self.kind):
            # Van en el contrato: el siniestro paga con ellos aunque el ramo cambie después.
            limits = self.rules.package.section(section_of(self.kind)).condiciones.sublimites
            terms["sublimites"] = {x.cobertura: x.hasta for x in limits}
        policy = await run(
            pas.pas_create_policy,
            {
                "lob": self.kind,
                "broker_id": self.inp.broker_id,
                "holder_name": risk["tomador"],
                "holder_nif": risk["nif"],
                "terms": terms,
                "premium": premium,
                "deductible": deductible,
                "effective_from": risk.get("efecto") or workflow.now().date().isoformat(),
                "source_case": self.case_id,
                **pinned,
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
    def __init__(self) -> None:
        super().__init__()
        # Desde la versión 8: qué agente investiga, y lo que encontró para unos datos concretos.
        self.researcher: AgentConfig | None = None
        self.researched: tuple[dict[str, Any], Research] | None = None

    def responsibles(self) -> list[dict[str, Any]]:
        if self.researched is None or self.researcher is None:
            return super().responsibles()
        return [*super().responsibles(), agent_responsible(self.researcher)]

    async def _research(self, risk: dict[str, Any]) -> dict[str, Any]:
        """Lo que averigua el agente y lo que las reglas concluyen. No se repite si sus datos no cambian."""
        assert self.cfg
        about = {k: risk[k] for k in ("tomador", "nif", "actividad", "direccion") if k in risk}
        if self.researched is None or self.researched[0] != about:
            if self.researcher is None:
                self.researcher = await run(core_acts.load_agent_config, RESEARCH, queue=config.TQ_INGESTION)
            found = await investigate(self.researcher, self.cfg.agent_id, self.kind, about)
            self.researched = (about, found)
            await self.project(
                "ACTIVITY_RESEARCHED",
                details={
                    "agent": self.researcher.agent_id,
                    "version": self.researcher.version,
                    "lookups": [LOOKUPS[s.tool].label for s in found.steps if s.result is not None],
                    "end": found.end,
                },
            )
        research = self.researched[1]
        terms = company.tariff(self.rules.package) if self.rules else self.product.terms
        assert terms
        activity, reasons = research_rules.conclude(research, terms)
        return {
            "research": {**research.model_dump(mode="json"), "reasons": reasons},
            **({"activity": activity} if activity else {}),
        }

    async def enrich(self, risk: dict[str, Any]) -> dict[str, Any]:
        async def losses() -> dict[str, Any]:
            if not risk.get("nif"):
                return {"count": 0, "years": 3}
            return await run(internal.fetch_losses, risk["nif"], queue=config.TQ_INTERNAL)

        (geo, building), history = await asyncio.gather(locate(risk.get("direccion")), losses())
        found = {"geo": geo, "building": building, "losses": history}
        minimum = self.t["min_confidence"]
        if self.rules:
            unknown = company.needs_research(self.ex, found, self.rules.package, minimum)
        else:
            unknown = self.version >= 8 and research_rules.needed(self.ex, found, self.product.terms, minimum)
        if unknown:
            found |= await self._research(risk)
        return found

    @workflow.run
    async def run(self, inp: CaseInput) -> CaseResult:
        return await self.underwrite(inp)


@workflow.defn
class LifeUnderwritingWorkflow(UnderwritingWorkflow):
    async def enrich(self, risk: dict[str, Any]) -> dict[str, Any]:
        if risk.get("edad") is None:
            return {} if self.version >= 3 else {"actuarial": {"found": False}}
        if self.version >= 3 and risk.get("fumador") is None:
            return {}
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


async def _ask(tool: str, value: str) -> dict[str, Any]:
    """Una fuente que no responde no detiene el Expediente: el dato falta y decide una persona."""
    try:
        return await run(internal.run_lookup, tool, value, queue=config.TQ_INTERNAL, retry=LOOKUP_RETRY)
    except ActivityError:
        return {"found": False}


async def ask_lookups(package: Package, kind: str, values: dict[str, Any]) -> dict[str, Any]:
    """Las Consultas del Ramo que ya se pueden hacer. Se hacen todas, siempre las mismas y a la vez."""
    uses = [u for u in package.section(section_of(kind)).consultas if values.get(u.con) is not None]
    answers = await asyncio.gather(*(_ask(LINE_LOOKUPS[u.consulta].name, str(values[u.con])) for u in uses))
    return {"lookups": {u.consulta: answer for u, answer in zip(uses, answers, strict=True)}}


@workflow.defn
class LineUnderwritingWorkflow(UnderwritingWorkflow):
    """El de todos los Ramos configurables. Lo que cambia de uno a otro está en su definición (ADR 015)."""

    async def enrich(self, risk: dict[str, Any]) -> dict[str, Any]:
        assert self.rules
        return await ask_lookups(self.rules.package, self.kind, risk)

    @workflow.run
    async def run(self, inp: CaseInput) -> CaseResult:
        return await self.underwrite(inp)


@workflow.defn
class EndorsementWorkflow(CaseWorkflow):
    rules_roles = (Role.SENIOR_UNDERWRITER,)

    def __init__(self) -> None:
        super().__init__()
        self.tariff: RulesConfig | None = None  # las reglas con las que se calculó la prima de la póliza
        self.policy: dict[str, Any] | None = None
        self.changes: dict[str, Any] = {}
        self.delta: float | None = 0.0
        self.missing: list[str] = []
        self.product: ProductConfig | None = None

    def scope(self) -> tuple[str | None, float]:
        """Cuenta la mayor de las dos sumas: también se decide sobre lo que ya estaba asegurado."""
        if not self.policy:
            return None, 0
        terms = self.policy["terms"]
        key = rules.sum_key(terms)
        return self.policy["lob"], float(max(terms.get(key) or 0, self.changes.get(key) or 0))

    def responsibles(self) -> list[dict[str, Any]]:
        out = super().responsibles()
        if self.tariff and self.rules and self.tariff.version != self.rules.version:
            out.append(rules_responsible(self.tariff, self.rules_section()))
        return [*out, *([product_responsible(self.product)] if self.product else [])]

    def approval_blocker(self) -> str | None:
        if self.policy is None:
            return "La póliza no existe en el PAS: corrige el número"
        if not self.policy["in_force"]:
            return "La póliza no está firmada y vigente"
        if self.missing:
            return f"Completa antes estos datos, que la póliza no guarda: {', '.join(self.missing)}"
        return None if self.changes else "No hay ningún cambio que aplicar"

    def needed(self) -> list[str]:
        extra = [s.name for s in SPECS["ENDORSEMENT"] if s.label in self.missing]
        return [*super().needed(), *extra]

    async def assess(self) -> None:
        number = self.ex.val("poliza")
        self.policy = await run(pas.pas_get_policy, str(number), queue=config.TQ_PAS) if number else None
        data: dict[str, Any] = {}
        enrichment: dict[str, Any] = {}
        self.changes, self.delta, self.missing, self.product = {}, 0.0, [], None
        self.tariff = None
        unsupported: list[str] = []
        if self.policy:
            await self.bind(self.policy["holder_name"], self.policy["holder_nif"])
            terms, lob = self.policy["terms"], self.policy["lob"]
            self.changes = rules.endorsement_changes(self.ex, terms)
            product, facts = INITIAL.get(lob), terms
            # La tarifa es la del contrato, no la vigente.
            if self.rules and self.policy.get("rules_version"):
                self.tariff = await run(
                    core_acts.load_rules, self.policy["rules_version"], queue=config.TQ_INGESTION
                )
            elif self.version >= 3 and product:
                pinned = self.policy.get("product_version") or INITIAL_VERSION
                product = await run(core_acts.load_product, lob, pinned, queue=config.TQ_INGESTION)
                self.product = product
            if self.version >= 3:
                facts = rules.endorsement_facts(self.ex, lob, terms, self.t["min_confidence"])
                self.missing = rules.missing_policy_facts(lob, facts)
            if is_line(lob):
                if self.tariff:
                    package = self.tariff.package
                    self.changes, unsupported = company.line_changes(lob, self.changes, package)
                    enrichment = await ask_lookups(package, lob, facts)
                else:
                    self.missing = ["las reglas de su ramo"]
            elif lob == "LIFE":
                if not self.missing:
                    # Los 40 años solo quedan para las versiones 1 y 2.
                    age, smoker = int(facts.get("edad", 40)), bool(facts.get("fumador"))
                    enrichment["actuarial"] = await run(
                        internal.fetch_mortality, age, smoker, queue=config.TQ_INTERNAL
                    )
            else:
                geo, building = await locate(terms.get("direccion"))
                enrichment = {"geo": geo, "building": building}
                if "direccion" in self.changes:
                    new_geo, new_building = await locate(self.changes["direccion"])
                    enrichment = {"before": enrichment, "geo": new_geo, "building": new_building}
            rating = None
            self.delta = None
            if not self.missing:
                policy = {**self.policy, "terms": facts}
                if self.tariff:
                    rating, self.delta = company.rate_endorsement(
                        lob, policy, self.changes, enrichment, self.tariff.package
                    )
                else:
                    assert product
                    rating, self.delta = rules.rate_endorsement(
                        lob, policy, self.changes, enrichment, product.terms
                    )
            data = {
                "rating": rating.model_dump(mode="json") if rating else None,
                "premium_before": self.policy["premium"],
                "premium_delta": self.delta,
                "diff": rules.endorsement_diff(self.changes, terms),
                "policy": {"id": self.policy["id"], "status": self.policy["status"], "terms": terms},
            }
            if self.product:
                data["product"] = {"lob": lob, "version": self.product.version}
        if self.rules:
            data["rules"] = {
                "version": self.rules.version,
                "tariff": self.tariff.version if self.tariff else None,
            }
            self.decision = company.decide_endorsement(
                self.ex,
                self.policy,
                self.changes,
                self.delta,
                enrichment,
                self.rules.package,
                self.t["min_confidence"],
            )
        else:
            self.decision = rules.decide_endorsement(
                self.ex, self.policy, self.changes, enrichment, self.t, life_rejects=self.version < 7
            )
        if self.missing and self.decision.route != Route.AUTO_REJECT:
            self.to_human(f"Prima sin calcular: la póliza no guarda {', '.join(self.missing)}")
        if self.decision.route != Route.AUTO_REJECT:
            for reason in unsupported:
                self.to_human(reason)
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
        self.doubt(problem)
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

        assert self.policy and self.delta is not None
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
