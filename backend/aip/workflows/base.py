"""Columna vertebral común: configuración fijada, extracción, cola humana y proyección."""

from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError

with workflow.unsafe.imports_passed_through():
    from .. import config
    from ..activities import core as core_acts
    from ..activities import llm as llm_acts
    from ..contracts import (
        Action,
        AgentConfig,
        Approval,
        CaseInput,
        CasePatch,
        CaseResult,
        Decision,
        Evidence,
        Extraction,
        Queue,
        ReviewAck,
        ReviewRequest,
        Role,
        Route,
    )
    from ..llm.client import from_structured
    from ..llm.schemas import SPECS, normalize
    from ..registry import AGENT_BY_KIND
    from ..rules.finance import FourEyesViolation, assert_signatures, check_second_pair_of_eyes
    from ..rules.reading import confirmation_reason
    from ..security.identity import current_identity
    from ..temporal import (
        SA_AMOUNT,
        SA_BROKER,
        SA_CHANNEL,
        SA_LOB,
        SA_POLICY,
        SA_QA,
        SA_STATUS,
        SA_VERSION,
    )
    from ..workflow_versions import VERSIONS

# Infraestructura propia: reintentar hasta que vuelva.
DURABLE = RetryPolicy(initial_interval=timedelta(seconds=1), maximum_interval=timedelta(seconds=30))
LLM_RETRY = RetryPolicy(initial_interval=timedelta(seconds=2), maximum_attempts=3)

HUMAN_REASONS = {
    "KillSwitchActive": "Kill Switch activado: el agente está en pausa",
    "TokenBudgetExceeded": "Presupuesto de tokens agotado",
    "DocumentIntegrity": "El documento no supera la comprobación de integridad",
}


async def run(fn: Any, *args: Any, queue: str, retry: RetryPolicy = DURABLE, seconds: int = 20) -> Any:
    return await workflow.execute_activity(
        fn,
        args=args,
        task_queue=queue,
        start_to_close_timeout=timedelta(seconds=seconds),
        retry_policy=retry,
    )


def failure_type(e: ActivityError) -> str:
    return (e.cause.type or "") if isinstance(e.cause, ApplicationError) else ""


def pinned_version(carried: int | None) -> int:
    """Versión de este Expediente. Se evalúa una sola vez, antes del primer comando."""
    if carried is not None:
        return carried
    if workflow.info().continued_run_id:
        # Desde la versión 2 la entrada la lleva: sin ella, la cadena es anterior.
        return 1
    for version in reversed(VERSIONS[1:]):
        if workflow.patched(version.patch):
            return version.number
    return 1


class CaseWorkflow:
    """Las subclases definen `run`, `assess` y, si procede, `approval_blocker`."""

    review_queue: Queue = Queue.UNDERWRITING
    review_roles: tuple[Role, ...] = (Role.UNDERWRITER,)
    allows_siu = False
    allows_premium = False

    def __init__(self) -> None:
        self.inp: CaseInput | None = None
        self.case_id = ""
        self.kind = ""
        self.version = 1
        self.cfg: AgentConfig | None = None
        self.ex = Extraction()
        self.status = "RECEIVED"
        self.decision = Decision(route=Route.HUMAN_REVIEW)
        self.approvals: list[Approval] = []
        self.required = 1
        self.adjusted_premium: float | None = None
        self._reviewing = False
        self._deciding = False
        self._outcome: ReviewRequest | None = None
        self._corrections: dict[str, str] = {}
        self._refresh = False
        self._recomputing = False
        self._actor = current_identity.get()

    @property
    def t(self) -> dict[str, float]:
        assert self.cfg
        return self.cfg.thresholds

    # --- Puntos de extensión -------------------------------------------------
    async def assess(self) -> None:
        """Enriquece, calcula y rellena `self.decision` a partir de `self.ex`."""

    def approval_blocker(self) -> str | None:
        """Motivo por el que ni siquiera una persona puede aprobar todavía."""
        missing = [
            spec.label
            for spec in SPECS.get(self.kind, [])
            if spec.critical and self.ex.val(spec.name) is None
        ]
        return f"Completa antes estos datos: {', '.join(missing)}" if missing else None

    # --- Arranque ------------------------------------------------------------
    async def begin(
        self, case_id: str, kind: str, broker: str, channel: str, version: int | None = None
    ) -> None:
        self.version = pinned_version(version)
        self.case_id, self.kind = case_id, kind
        if self.version >= 2:
            workflow.upsert_search_attributes([SA_VERSION.value_set(self.version)])
        workflow.upsert_search_attributes(
            [
                SA_STATUS.value_set("PROCESSING"),
                SA_BROKER.value_set(broker),
                SA_LOB.value_set(kind),
                SA_CHANNEL.value_set(channel),
            ]
        )
        self.cfg = await run(core_acts.load_agent_config, AGENT_BY_KIND[kind], queue=config.TQ_INGESTION)
        await self.project(
            "CONFIG_PINNED",
            status="PROCESSING",
            config_version=self.cfg.version,
            workflow_version=self.version if self.version >= 2 else None,
            details={"agent": self.cfg.agent_id, "version": self.cfg.version},
        )

    async def extract(self) -> str | None:
        """Rellena `self.ex`. Devuelve un motivo si hay que pasar a una persona."""
        assert self.inp and self.cfg
        if self.inp.document is None:
            self.ex = from_structured(self.kind, self.inp.structured or {})
            problem = None
        else:
            try:
                self.ex = await run(
                    llm_acts.extract_document,
                    self.inp.kind,
                    self.inp.document,
                    self.cfg,
                    queue=config.TQ_LLM,
                    retry=LLM_RETRY,
                    seconds=200,
                )
                problem = confirmation_reason(self.ex.reading) if self.version >= 4 else None
            except ActivityError as e:
                self.ex = Extraction(
                    fields={s.name: Evidence(note="Pendiente de introducir a mano") for s in SPECS[self.kind]}
                )
                problem = HUMAN_REASONS.get(failure_type(e), "El agente de extracción no responde")
        await self.project("DATA_EXTRACTED", data={"extraction": self.ex.model_dump(mode="json")})
        return problem

    async def killed(self) -> bool:
        assert self.cfg
        return await run(core_acts.is_kill_switch_engaged, self.cfg.agent_id, queue=config.TQ_INGESTION)

    async def bind(self, name: Any, nif: Any) -> None:
        if name and nif:
            await run(core_acts.bind_customer, self.case_id, str(name), str(nif), queue=config.TQ_INGESTION)

    def to_human(self, reason: str) -> None:
        previous = self.decision.reasons if self.decision.route == Route.HUMAN_REVIEW else []
        self.decision = Decision(route=Route.HUMAN_REVIEW, reasons=[reason, *previous])

    # --- Proyección y avisos -------------------------------------------------
    async def project(self, event: str, *, case_id: str | None = None, **kw: Any) -> None:
        updates: list[Any] = []
        if case_id is None:
            if status := kw.get("status"):
                self.status = status
                updates.append(SA_STATUS.value_set(status))
            if kw.get("policy_id"):
                updates.append(SA_POLICY.value_set(kw["policy_id"]))
            if kw.get("amount") is not None:
                updates.append(SA_AMOUNT.value_set(float(kw["amount"])))
            if kw.get("qa_sampled") is not None:
                updates.append(SA_QA.value_set(kw["qa_sampled"]))
        if updates:
            workflow.upsert_search_attributes(updates)
        patch = CasePatch(case_id=case_id or self.case_id, event=event, **kw)
        await run(core_acts.project_case, patch, queue=config.TQ_INGESTION)

    async def notify(self, step: str, subject: str, body: str) -> None:
        await run(core_acts.notify_broker, self.case_id, step, subject, body, queue=config.TQ_INGESTION)

    async def finish(self, status: str, reference: str | None = None) -> CaseResult:
        await workflow.wait_condition(workflow.all_handlers_finished)
        return CaseResult(
            case_id=self.case_id,
            status=status,
            reference=reference,
            reasons=self.decision.reasons,
        )

    # --- Intervención humana -------------------------------------------------
    async def await_human(self, required: int = 1) -> ReviewRequest:
        """Suspende el expediente hasta que una persona decida. Avisa si vence el SLA."""
        self.required, self._reviewing = required, True
        seconds = (self.inp.sla_seconds if self.inp else None) or self.t["sla_seconds"]
        due = workflow.now() + timedelta(seconds=seconds)
        await self.project(
            "ESCALATED_TO_HUMAN",
            status="PENDING_REVIEW",
            queue=self.review_queue,
            route=Route.HUMAN_REVIEW,
            sla_due_at=due.isoformat(),
            data={
                "decision": self.decision.model_dump(mode="json"),
                "review": self._review_view(),
            },
            details={"reasons": self.decision.reasons},
        )
        breached = False
        while self._outcome is None:
            left = None if breached else max(due - workflow.now(), timedelta(0))
            try:
                await workflow.wait_condition(
                    lambda: self._outcome is not None or bool(self._corrections) or self._refresh,
                    timeout=left,
                )
            except TimeoutError:
                breached = True
                await self.project("SLA_BREACHED", data={"sla_breached": True})
                continue
            if self._outcome is None:
                await self._reassess()
        self._reviewing = False
        # Desde aquí, las activities actúan en nombre de quien decidió.
        current_identity.set(self._actor)
        outcome = self._outcome
        if outcome.action == Action.APPROVE:
            assert_signatures(self.approvals, required)
        await self.project("REVIEW_COMPLETED", clear_queue=True, status="PROCESSING")
        return outcome

    def _review_view(self) -> dict[str, Any]:
        return {
            "required": self.required,
            "approvals": [a.model_dump(mode="json") for a in self.approvals],
            "blocker": self.approval_blocker(),
        }

    async def _reassess(self) -> None:
        """Recalcula tras una corrección manual o un aviso externo."""
        pending, self._corrections, self._refresh = self._corrections, {}, False
        self._recomputing = True
        current_identity.set(self._actor)
        for spec in SPECS[self.kind]:
            if spec.name in pending:
                self.ex.fields[spec.name] = Evidence(
                    value=normalize(pending[spec.name], spec.type),
                    confidence=1.0,
                    verified=True,
                    note="Corregido a mano",
                )
        # Una firma previa se dio sobre otros datos: deja de valer.
        self.approvals = []
        await self.assess()
        await self.project(
            "FIELDS_CORRECTED" if pending else "CASE_REFRESHED",
            data={
                "extraction": self.ex.model_dump(mode="json"),
                "decision": self.decision.model_dump(mode="json"),
                "review": self._review_view(),
            },
            details={"fields": sorted(pending)},
        )
        self._recomputing = False

    @workflow.update
    async def submit_decision(self, req: ReviewRequest) -> ReviewAck:
        who = current_identity.get()
        if req.action == Action.REQUEST_INFO:
            await self.notify(
                f"info-{workflow.uuid4()}", f"{self.case_id}: necesitamos información", req.justification
            )
            await self.project(
                "INFO_REQUESTED",
                data={"info_requested": req.justification},
                details={"text": req.justification},
            )
            return self._ack()
        self.approvals.append(
            Approval(
                sub=who.sub,
                name=who.name,
                action=req.action,
                justification=req.justification,
                at=workflow.now().isoformat(),
            )
        )
        if req.adjusted_premium is not None:
            self.adjusted_premium = req.adjusted_premium
        signed = sum(a.action == Action.APPROVE for a in self.approvals)
        final = req.action != Action.APPROVE or signed >= self.required
        self._deciding = final
        await self.project(
            f"HUMAN_{req.action}",
            data={"review": self._review_view()},
            details={"justification": req.justification, "signatures": signed},
        )
        if final:
            self._actor = who
            self._outcome = req
        return self._ack()

    def _ack(self) -> ReviewAck:
        signed = sum(a.action == Action.APPROVE for a in self.approvals)
        return ReviewAck(status=self.status, approvals=signed, required=self.required)

    @submit_decision.validator
    def _check_decision(self, req: ReviewRequest) -> None:
        """La regla se aplica dentro del workflow: ninguna interfaz puede saltársela."""
        if not self._reviewing or self._deciding:
            raise ValueError("El expediente no está pendiente de decisión")
        if self._corrections or self._refresh or self._recomputing:
            raise ValueError("Se están recalculando los datos corregidos; inténtalo de nuevo")
        who = current_identity.get()
        previous = self.approvals if req.action == Action.APPROVE else []
        try:
            check_second_pair_of_eyes(previous, who.sub, who.roles, self.review_roles)
        except FourEyesViolation as e:
            raise ValueError(str(e)) from e
        if req.action == Action.SEND_TO_SIU and not self.allows_siu:
            raise ValueError("Esta operación no admite derivación a SIU")
        if req.action != Action.APPROVE and not req.justification.strip():
            raise ValueError("La justificación es obligatoria")
        if req.adjusted_premium is not None:
            if not self.allows_premium or req.action != Action.APPROVE:
                raise ValueError("Esta operación no admite ajuste de prima")
            if self.approvals:
                raise ValueError("La segunda firma no puede cambiar la prima ya firmada")
            if req.adjusted_premium <= 0:
                raise ValueError("La prima debe ser positiva")
            if not req.justification.strip():
                raise ValueError("Justifica el ajuste de prima")
        if req.action == Action.APPROVE and (blocker := self.approval_blocker()):
            raise ValueError(blocker)

    @workflow.update
    async def correct_fields(self, corrections: dict[str, str]) -> None:
        self._actor = current_identity.get()
        self._corrections = {**self._corrections, **corrections}

    @correct_fields.validator
    def _check_corrections(self, corrections: dict[str, str]) -> None:
        if not self._reviewing or self._deciding or self.kind not in SPECS:
            raise ValueError("El expediente no admite correcciones")
        if not set(self.review_roles) & set(current_identity.get().roles):
            raise ValueError("Tu rol no permite corregir este expediente")
        specs = {s.name: s for s in SPECS[self.kind]}
        for name, value in corrections.items():
            if name not in specs or normalize(value, specs[name].type) is None:
                raise ValueError(f"Valor no válido para {name}")

    @workflow.query
    def get_status(self) -> str:
        return self.status
