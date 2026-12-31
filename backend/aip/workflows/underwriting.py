"""Suscripción multirramo y suplementos."""

import asyncio
from collections.abc import Collection
from dataclasses import replace
from datetime import date, timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

from .base import DURABLE, CaseWorkflow, agent_responsible, rules_responsible, run
from .offers import OfferWorkflow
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
        Changeable,
        Decision,
        OfferEnd,
        OfferStatus,
        ProductConfig,
        Proposal,
        Rating,
        Research,
        ReviewRequest,
        Role,
        Route,
        RulesConfig,
    )
    from ..llm.schemas import CONTRACT, SPECS
    from ..lookups import LINE_LOOKUPS, LOOKUPS, LineLookup
    from ..money import euros
    from ..products import INITIAL, INITIAL_VERSION, LABELS
    from ..registry import RESEARCH
    from ..rulebook import Covers, Line, LineTerms, Package, Tool, section_of
    from ..rules import billing, changes, company, contract, fitting
    from ..rules import offers as offer_rules
    from ..rules import research as research_rules
    from ..rules import underwriting as rules


LOOKUP_RETRY = RetryPolicy(initial_interval=timedelta(seconds=1), maximum_attempts=4)


async def _ask(lookup: LineLookup, value: Any) -> dict[str, Any]:
    """Una fuente externa que no responde no detiene el Expediente: el dato falta y decide una persona."""
    retry = LOOKUP_RETRY if lookup.external else DURABLE
    try:
        return await run(internal.run_lookup, lookup.name, value, queue=config.TQ_INTERNAL, retry=retry)
    except ActivityError:
        return {"found": False}


async def _use(tool: Tool, values: list[Any]) -> dict[str, Any]:
    """Una Herramienta es de otro: si falla, el Expediente sigue y lo ve una persona."""
    try:
        return await run(internal.run_tool, tool, values, queue=config.TQ_INTERNAL, retry=LOOKUP_RETRY)
    except ActivityError:
        return {"found": False, "failed": True, "label": tool.nombre}


async def ask_lookups(
    package: Package, kind: str, values: dict[str, Any], skip: Collection[str] = ()
) -> dict[str, Any]:
    """Las Consultas del Ramo que ya se pueden hacer. Se hacen todas, siempre las mismas y a la vez."""
    asked = {}
    for u in package.section(section_of(kind)).consultas:
        if u.consulta in skip or u.given(values) is None:
            continue
        if tool := package.tool(u.consulta):
            asked[u.consulta] = _use(tool, u.given(values) or [])
        else:
            asked[u.consulta] = _ask(LINE_LOOKUPS[u.consulta], u.argument(values))
    found = await asyncio.gather(*asked.values())
    return {"lookups": dict(zip(asked, found, strict=True))}


def product_responsible(product: ProductConfig) -> dict[str, Any]:
    owner = product.responsible
    return {
        "rules": f"tarifa {LABELS[product.lob]}",
        "version": product.version,
        "responsible": owner.model_dump() if owner else None,
    }


class UnderwritingWorkflow(OfferWorkflow):
    """Suscripción de cualquier Ramo: lo que cambia de uno a otro está en su definición."""

    allows_premium = True
    rules_roles = (Role.SENIOR_UNDERWRITER,)

    def __init__(self) -> None:
        super().__init__()
        self.enrichment: dict[str, Any] = {}
        self.rating: Rating | None = None
        # Desde la versión 8: qué agente investiga, y lo que encontró para unos datos concretos.
        self.researcher: AgentConfig | None = None
        self.researched: tuple[dict[str, Any], Research] | None = None
        # Desde la versión 18: las coberturas que ha cambiado el bróker, y la fecha de efecto que se aprobó.
        self.covers = Covers()
        self._approved: str | None = None

    async def enrich(self, risk: dict[str, Any]) -> dict[str, Any]:
        """Las Consultas que pide la definición del Ramo y, si hace falta, la Investigación de su actividad."""
        assert self.rules
        found = await ask_lookups(self.rules.package, self.kind, risk)
        if self.version >= 14:
            section, package = section_of(self.kind), self.rules.package
            words, labels = fitting.vocabulary(section, package), fitting.labels(section, package)
            await self.fit(words, risk, labels, self.line.on_people)
            found["fits"] = {n: f.model_dump(mode="json") for n, f in self.fits.items()}
        if company.needs_research(self.kind, self.ex, found, self.rules.package, self.t["min_confidence"]):
            found |= await self._research(risk)
        return found

    def sum_insured(self) -> float:
        if self.rules:
            return float(self.ex.val(self.line.suma.campo) or 0)
        return float(self.ex.val("capital" if self.kind == "LIFE" else "suma_asegurada") or 0)

    def scope(self) -> tuple[str | None, float]:
        return self.kind, self.sum_insured()

    def responsibles(self) -> list[dict[str, Any]]:
        out = super().responsibles()
        if not self.rules:
            out.append(product_responsible(self.product))
        if self.researched and self.researcher:
            out.append(agent_responsible(self.researcher))
        return out

    def approval_blocker(self) -> str | None:
        no_price = None if self.rating else "No hay prima: falta un dato que solo da una Consulta"
        return super().approval_blocker() or self.contract_blocker() or no_price

    def contract_blocker(self) -> str | None:
        return contract.blocker(self.ex, self.line) if self.version >= 17 else None

    def signatures(self) -> int:
        limit = self.terms.dos_firmas_por_encima_de if self.rules else self.t["four_eyes_sum"]
        return 2 if self.sum_insured() > limit else 1

    @property
    def line(self) -> Line:
        assert self.rules
        return self.rules.package.section(section_of(self.kind))

    @property
    def terms(self) -> LineTerms:
        return self.line.condiciones

    def _decide(self, risk: dict[str, Any], t: dict[str, float]) -> tuple[Rating | None, Decision]:
        if self.rules:
            return company.underwrite(
                self.kind, self.ex, self.enrichment, self.rules.package, t["min_confidence"], self.covers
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
        if self.version >= 15:
            return await self._negotiate()

        if self.decision.route == Route.HUMAN_REVIEW:
            outcome = await self.await_human(required=self.signatures(), ask=await self.askable())
            if outcome.action == Action.APPROVE:
                return await self._issue(automatic=False)
            return await self._reject([outcome.justification], automatic=False)
        if self.decision.route == Route.AUTO_REJECT:
            return await self._reject(self.decision.reasons, automatic=True)
        return await self._issue(automatic=True)

    async def _negotiate(self) -> CaseResult:
        """De la decisión a la póliza: lo aprobado sale como Oferta y solo se emite la que acepta el bróker."""
        if self.decision.route == Route.AUTO_REJECT:
            return await self._reject(self.decision.reasons, automatic=True)
        automatic, asked = True, False
        while True:
            end = None
            if self.decision.route == Route.HUMAN_REVIEW:
                # Los datos que faltan solo se le piden solos la primera vez.
                ask = [] if asked else await self.askable()
                automatic, asked = False, True
                outcome = await self.await_human(required=self.signatures(), ask=ask)
                if outcome.action == Action.ACCEPT_OFFER:
                    end = OfferEnd.ACCEPTED
                elif outcome.action == Action.DECLINE_OFFER:
                    end = OfferEnd.DECLINED
                elif outcome.action != Action.APPROVE:
                    return await self._reject([outcome.justification], automatic=False)
            if end is None:
                self._approved = None
                proposal = self._proposal(automatic)
                self._approved = proposal.effective_from
                end = await self.offer(proposal)
            if end == OfferEnd.ACCEPTED:
                await self.accepted()
                return await self._issue(automatic)
            if end != OfferEnd.REVIEW:
                return await self.finish(await self.close_offer(end))

    def _effective(self, day: Any) -> str:
        """No se cubre hacia atrás: antes de la fecha pedida, ni antes de hoy."""
        return max(str(day or ""), workflow.now().date().isoformat())

    def _proposal(self, automatic: bool) -> Proposal:
        assert self.rating and self.rules
        premium, t = self.adjusted_premium or self.rating.premium, self.terms
        start = self._effective(self.ex.val("efecto"))
        covered = t.covered(self.covers)
        return Proposal(
            title="Oferta para su solicitud",
            premium=premium,
            deductible=t.franquicia,
            options=offer_rules.options(premium, t.otras_franquicias, self.line.prima.prima_minima),
            coverages=covered,
            lines=[
                (self.line.suma.etiqueta, euros(self.sum_insured())),
                *(
                    (f"Límite de {x.cobertura}", euros(x.hasta))
                    for x in t.sublimites
                    if x.cobertura in covered
                ),
                *self._parties(),
            ],
            effective_from=start,
            valid_days=t.validez_oferta_dias,
            automatic=automatic,
            changeable=self._changeable(start),
            **self._contract(date.fromisoformat(start)),
        )

    def _changeable(self, start: str) -> Changeable | None:
        if self.version < 18:
            return None
        payment = contract.payment(self.ex, self.line).frequency
        approved, today = date.fromisoformat(self._approved or start), workflow.now().date()
        return changes.changeable(self.terms, self.covers, approved, today, payment)

    def weigh(self, move: offer_rules.Move) -> offer_rules.Move:
        """Lo que pide el bróker, con las reglas de siempre. Aunque lo tenga que ver una persona, ya va aplicado."""
        assert self.rules and self.current
        offer, asked = self.current, move.changes
        if any(c.kind == "DATE" and c.value < workflow.now().date().isoformat() for c in asked):
            return offer_rules.Move(OfferEnd.REVIEW, f"{move.reason}, y ese día ya ha pasado", data=True)
        ex = changes.with_data(self.ex, asked, offer, len(self.replies) + 1)
        covers = changes.with_covers(self.covers, asked)
        rating, decision = company.underwrite(
            self.kind, ex, self.enrichment, self.rules.package, self.t["min_confidence"], covers
        )
        amended = changes.Amended(ex, covers, rating, decision)
        if not offer.automatic:
            why = f"{move.reason}. La oferta {offer.number} la aprobó una persona: el cambio también"
        elif decision.route != Route.AUTO_APPROVE:
            why = f"{move.reason}, y con ese cambio ya no se aprueba sin una persona"
        else:
            return replace(move, amended=amended)
        return offer_rules.Move(OfferEnd.REVIEW, why, amended=amended)

    def adopt(self, amended: changes.Amended) -> dict[str, Any]:
        self.covers, self.rating = amended.covers, amended.rating
        return {
            **super().adopt(amended),
            "rating": self.rating.model_dump(mode="json") if self.rating else None,
            "decision": self.decision.model_dump(mode="json"),
        }

    def reproposed(self, before: Proposal) -> Proposal:
        return self._proposal(before.automatic)

    def _parties(self, account: str | None = None) -> list[tuple[str, str]]:
        return contract.described(self.ex, self.line, account) if self.version >= 17 else []

    def _contract(self, start: date) -> dict[str, Any]:
        """Hasta cuándo dura y cómo se paga."""
        if self.version < 17:
            return {}
        return {
            "effective_to": contract.period(self.ex, start).isoformat(),
            "sum_insured": self.sum_insured(),
            "payment": contract.payment(self.ex, self.line),
        }

    def _review_view(self) -> dict[str, Any]:
        """Quien aprueba firma también los precios de las demás Franquicias: los ve antes."""
        view = super()._review_view()
        if self.version >= 15 and self.rating and not self.contract_blocker():
            p = self._proposal(automatic=False)
            shown = {"deductible", "options", "valid_days", "effective_from", "effective_to"}
            if self.version >= 18:
                shown.add("coverages")
            view["proposal"] = p.model_dump(mode="json", include=shown)
            if bills := offer_rules.billing(p, p.premium):
                view["proposal"]["billing"] = bills.model_dump(mode="json")
        return view

    async def _research(self, risk: dict[str, Any]) -> dict[str, Any]:
        """Lo que averigua el agente y lo que las reglas concluyen. No se repite si sus datos no cambian."""
        assert self.cfg
        about = (
            company.research_about(self.kind, risk, self.rules.package)
            if self.rules
            else {k: risk[k] for k in ("tomador", "nif", "actividad", "direccion") if k in risk}
        )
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
        terms = company.tariff(self.kind, self.rules.package) if self.rules else self.product.terms
        assert terms
        activity, reasons = research_rules.conclude(research, terms)
        return {
            "research": {**research.model_dump(mode="json"), "reasons": reasons},
            **({"activity": activity} if activity else {}),
        }

    def _sampled(self) -> bool:
        """Muestreo QA. `workflow.random()` es determinista en los replays."""
        assert self.inp
        return workflow.random().random() < self.t["qa_sampling_rate"] or self.inp.force_qa

    async def _issue(self, automatic: bool) -> CaseResult:
        assert self.inp
        risk = rules.risk_values(self.ex)
        assert self.rating
        premium = self.adjusted_premium or self.rating.premium
        skip = {"tomador", "nif", "efecto", *(CONTRACT if self.version >= 17 else ())}
        terms = {k: v for k, v in risk.items() if k not in skip}
        if self.rules:
            coverages, deductible = self.terms.coberturas, self.terms.franquicia
            pinned = {"rules_version": self.rules.version}
        else:
            coverages, deductible = self.product.terms.coverages, self.product.terms.deductible
            pinned = {"product_version": self.product.version} if self.version >= 3 else {}
        effective = risk.get("efecto") or workflow.now().date().isoformat()
        if self.current:
            # Lo que aceptó el bróker, no un cálculo nuevo.
            offer = self.current
            premium, coverages, deductible = offer.premium, offer.coverages, offer.deductible
            effective = self._effective(offer.effective_from)
            if offer.billing and offer.effective_to:
                # Los mismos importes y la misma duración, desde el día en que empieza de verdad.
                was, start = date.fromisoformat(offer.effective_from), date.fromisoformat(effective)
                ends = billing.moved(was, date.fromisoformat(offer.effective_to), start)
                pinned |= {
                    "effective_to": ends.isoformat(),
                    "billing": billing.starting(offer.billing, start).model_dump(mode="json"),
                    **contract.parties(self.ex),
                }
        terms["coberturas"] = coverages
        if self.rules and self.terms.sublimites:
            # Van en el contrato: el siniestro paga con ellos aunque el ramo cambie después.
            limits = {x.cobertura: x.hasta for x in self.terms.sublimites}
            if self.version >= 18:
                limits = {c: top for c, top in limits.items() if c in coverages}
            if limits:
                terms["sublimites"] = limits
        if self.version >= 18:
            # La renovación necesita saber cuáles cambió el bróker, y no la Compañía.
            usual = self.terms.coberturas
            terms |= {
                k: v
                for k, v in (
                    ("coberturas_quitadas", [c for c in usual if c not in coverages]),
                    ("coberturas_anadidas", [c for c in coverages if c not in usual]),
                )
                if v
            }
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
                "effective_from": effective,
                "source_case": self.case_id,
                **pinned,
            },
            queue=config.TQ_PAS,
        )
        await self.notify(
            "approved",
            f"Solicitud {self.case_id}: póliza emitida"
            if self.current
            else f"Solicitud {self.case_id} aprobada",
            f"Póliza {policy['id']} emitida, pendiente de firma. Prima anual: {euros(premium)}."
            + self._to_pay(),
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

    def _to_pay(self) -> str:
        if not (self.current and (bills := self.current.billing)):
            return ""
        return f" Primer recibo: {euros(bills.receipts[0].total)}, con impuestos y recargos."

    async def _reject(self, reasons: list[str], automatic: bool) -> CaseResult:
        self.decision = Decision(route=Route.AUTO_REJECT, reasons=reasons)
        self._mark(OfferStatus.WITHDRAWN)
        await self.notify("rejected", f"Solicitud {self.case_id} rechazada", "; ".join(reasons))
        await self.project(
            "APPLICATION_REJECTED",
            status="REJECTED",
            route=Route.AUTO_REJECT if automatic else None,
            qa_sampled=self._sampled() if automatic else None,
            closed=True,
            details={"reasons": reasons, "automatic": automatic},
            **({"data": self._offers()} if self.offers else {}),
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
    """El de Property hasta la versión 11. Se conserva para los Expedientes que empezaron con él."""

    async def enrich(self, risk: dict[str, Any]) -> dict[str, Any]:
        if self.version >= 12:
            return await super().enrich(risk)

        async def losses() -> dict[str, Any]:
            if not risk.get("nif"):
                return {"count": 0, "years": 3}
            return await run(internal.fetch_losses, risk["nif"], queue=config.TQ_INTERNAL)

        (geo, building), history = await asyncio.gather(locate(risk.get("direccion")), losses())
        found = {"geo": geo, "building": building, "losses": history}
        minimum = self.t["min_confidence"]
        if self.rules:
            unknown = company.needs_research(self.kind, self.ex, found, self.rules.package, minimum)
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
    """El de Life hasta la versión 11. Se conserva para los Expedientes que empezaron con él."""

    async def enrich(self, risk: dict[str, Any]) -> dict[str, Any]:
        if self.version >= 12:
            return await super().enrich(risk)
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


@workflow.defn
class LineUnderwritingWorkflow(UnderwritingWorkflow):
    """El de todos los Ramos, también Property y Life desde la versión 12 (ADR 015 y 016)."""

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

    async def _fit_cover(self, line: Line | None, terms: dict[str, Any]) -> None:
        """Con cuál de las coberturas del Ramo o de la póliza encaja la que se pide."""
        assert line
        offered = list(dict.fromkeys([*line.condiciones.coberturas, *terms.get("coberturas", [])]))
        asked = {"cobertura": self.changes["coberturas"][-1]} if "coberturas" in self.changes else {}
        await self.fit({"cobertura": offered}, asked, {"cobertura": "Cobertura adicional"}, line.on_people)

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
            # Property y Life pasaron a ser Ramos en la versión 12; una póliza sin reglas fijadas usa las de siempre.
            as_line = self.tariff is not None and (self.version >= 12 or lob not in INITIAL)
            if self.version >= 3:
                needed = (
                    company.policy_facts(lob, self.tariff.package)
                    if self.tariff and as_line
                    else rules.POLICY_FACTS.get(lob, ())
                )
                facts = rules.endorsement_facts(self.ex, needed, terms, self.t["min_confidence"])
                self.missing = rules.missing_policy_facts(needed, facts)
            if self.tariff and as_line:
                package = self.tariff.package
                if self.version >= 14:
                    await self._fit_cover(package.line(section_of(lob)), terms)
                self.changes, unsupported = company.line_changes(
                    lob,
                    self.changes,
                    package,
                    terms if self.version >= 13 else None,
                    self.fits.get("cobertura"),
                )
                skip = company.unmoved(package, lob) if self.version >= 12 else ()
                enrichment = await ask_lookups(package, lob, facts, skip)
                if "direccion" in self.changes:
                    moved = await ask_lookups(package, lob, {**facts, **self.changes}, skip)
                    enrichment = {"before": enrichment, **moved}
            elif lob not in INITIAL:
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
            if self.version >= 13 and not self.tariff and product:
                self.changes, unsupported = rules.offered_coverages(
                    self.changes, terms, product.terms.coverages
                )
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
            if self.version >= 14:
                data["fits"] = {n: f.model_dump(mode="json") for n, f in self.fits.items()}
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
        # Con la póliza sin vigencia no hay nada que añadir: basta con ese motivo.
        idle = self.version >= 13 and self.policy is not None and not self.policy["in_force"]
        if self.decision.route != Route.AUTO_REJECT and not idle:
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
