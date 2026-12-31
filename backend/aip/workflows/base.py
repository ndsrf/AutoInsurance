"""Columna vertebral común: configuración fijada, extracción, cola humana y proyección."""

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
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
        AssignRequest,
        Authority,
        BrokerReply,
        BrokerRequest,
        CaseInput,
        CasePatch,
        CaseResult,
        ChangeRules,
        Decision,
        DocType,
        DocumentRef,
        Enclosure,
        Evidence,
        Extraction,
        Fit,
        Queue,
        ReassignRequest,
        ReviewAck,
        ReviewRequest,
        Role,
        Route,
        RulesConfig,
    )
    from ..llm.client import from_structured
    from ..llm.schemas import CONTRACT_PERSONAL, FieldSpec, is_read, read_value
    from ..registry import MATCHING, agent_for
    from ..rulebook import section_of
    from ..rules import authority, envelope, fitting, requests
    from ..rules.finance import FourEyesViolation, assert_signatures, check_second_pair_of_eyes
    from ..rules.form import fields as fields_of
    from ..rules.reading import confirmation_reason
    from ..rules.underwriting import risk_values
    from ..security.identity import SYSTEM, current_identity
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

# Lo que el agente de Encaje no necesita ver.
PERSONAL = ("tomador", "nif", "direccion", "asegurado", "beneficiario", "iban", *CONTRACT_PERSONAL)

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


def agent_responsible(cfg: AgentConfig) -> dict[str, Any]:
    owner = cfg.responsible
    return {
        "rules": cfg.agent_id,
        "version": cfg.version,
        "responsible": owner.model_dump() if owner else None,
    }


def rules_responsible(rules: RulesConfig, section: str) -> dict[str, Any]:
    owner = rules.responsibles.get(section)
    return {
        "rules": f"reglas de {rules.package.nombre}",
        "version": rules.version,
        "responsible": owner.model_dump() if owner else None,
    }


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
    # Quién puede pasar un Expediente abierto a las reglas en vigor. Vacío: nadie.
    rules_roles: tuple[Role, ...] = ()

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
        # Desde la versión 5: petición al bróker, su plazo y lo que contesta.
        self.request: BrokerRequest | None = None
        self.replies: list[dict[str, Any]] = []
        self._waiting = False
        self._asking = False
        self._inbox: list[BrokerReply] = []
        self._notices: list[str] = []
        self._deadline: datetime | None = None
        self._actor = current_identity.get()
        # Desde la versión 7, en suscripción: a quién le toca.
        self.assignee: Authority | None = None
        self._assigning = asyncio.Lock()
        self._revision = 0  # cambia con los datos
        # Desde la versión 10: las reglas de la Compañía, fijadas al empezar.
        self.rules: RulesConfig | None = None
        self._new_rules: tuple[RulesConfig, str] | None = None
        # Desde la versión 14: con qué palabras de las reglas encaja cada texto, y qué agente lo dice.
        self.matcher: AgentConfig | None = None
        self.fits: dict[str, Fit] = {}
        # Desde la versión 15: hay una Oferta enviada y se espera lo que conteste el bróker (`offers.py`).
        self._offering = False

    @property
    def t(self) -> dict[str, float]:
        assert self.cfg
        return self.cfg.thresholds

    @property
    def specs(self) -> tuple[FieldSpec, ...]:
        """Los campos de este Expediente. Cuáles son imprescindibles depende de las reglas y del riesgo."""
        package = self.rules.package if self.rules else None
        return fields_of(self.kind, package, risk_values(self.ex), self.fits, contract=self.version >= 17)

    # --- Puntos de extensión -------------------------------------------------
    async def assess(self) -> None:
        """Enriquece, calcula y rellena `self.decision` a partir de `self.ex`."""

    def approval_blocker(self) -> str | None:
        """Motivo por el que ni siquiera una persona puede aprobar todavía."""
        missing = [spec.label for spec in self.specs if spec.critical and self.ex.val(spec.name) is None]
        return f"Completa antes estos datos: {', '.join(missing)}" if missing else None

    def refusal(self, req: ReviewRequest) -> str | None:
        """Motivo propio de este trámite para no admitir esa decisión."""
        return None

    def needed(self) -> list[str]:
        """Datos sin los que el Expediente no puede seguir."""
        return requests.critical(self.kind, self.specs)

    def signatures(self) -> int:
        """Firmas que hacen falta con los datos actuales."""
        return self.required

    def scope(self) -> tuple[str | None, float]:
        """Área e importe que debe cubrir la autorización de quien decide."""
        raise NotImplementedError

    def rules_section(self) -> str:
        """Sección del paquete que decide este Expediente."""
        return section_of(self.kind)

    def responsibles(self) -> list[dict[str, Any]]:
        """Versiones que deciden sin intervención, con la persona que responde de cada una."""
        assert self.cfg
        rules = [rules_responsible(self.rules, self.rules_section())] if self.rules else []
        matcher = [agent_responsible(self.matcher)] if self.matcher else []
        return [agent_responsible(self.cfg), *matcher, *rules]

    def blocker(self) -> str | None:
        return requests.conflict_blocker(self.kind, self.ex, self.specs) or self.approval_blocker()

    # --- Arranque ------------------------------------------------------------
    async def begin(
        self,
        case_id: str,
        kind: str,
        broker: str,
        channel: str,
        version: int | None = None,
        rules_version: str | None = None,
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
        self.cfg = await run(core_acts.load_agent_config, agent_for(kind), queue=config.TQ_INGESTION)
        if self.version >= 10:
            wanted = [rules_version] if rules_version else []
            self.rules = await run(core_acts.load_rules, *wanted, queue=config.TQ_INGESTION)
        await self.project(
            "CONFIG_PINNED",
            status="PROCESSING",
            config_version=self.cfg.version,
            workflow_version=self.version if self.version >= 2 else None,
            **({"rules_version": self.rules.version} if self.rules else {}),
            details={
                "agent": self.cfg.agent_id,
                "version": self.cfg.version,
                **({"rules_version": self.rules.version} if self.rules else {}),
                **({"submitted_by": current_identity.get().sub} if self.version >= 7 else {}),
            },
        )
        if self.version >= 7:
            # Lo que nadie decide lo hace el sistema, no quien envió el documento.
            current_identity.set(SYSTEM)

    async def extract(self) -> str | None:
        """Rellena `self.ex`. Devuelve un motivo si hay que pasar a una persona."""
        assert self.inp and self.cfg
        if self.inp.document is None:
            self.ex = from_structured(self.kind, self.inp.structured or {}, self.specs)
            problem = None
        else:
            try:
                self.ex = await run(
                    llm_acts.extract_document,
                    self.inp.kind,
                    self.inp.document,
                    self.cfg,
                    *self._form(),
                    queue=config.TQ_LLM,
                    retry=LLM_RETRY,
                    seconds=400,
                )
                problem = confirmation_reason(self.ex.reading) if self.version >= 4 else None
            except ActivityError as e:
                self.ex = Extraction(
                    fields={s.name: Evidence(note="Pendiente de introducir a mano") for s in self.specs}
                )
                problem = HUMAN_REASONS.get(failure_type(e), "El agente de extracción no responde")
        data: dict[str, Any] = {}
        if self.version >= 9 and self.inp.attachments:
            await self._read_attachments(self.inp.attachments)
            data["replies"] = self.replies
        await self.project("DATA_EXTRACTED", data={"extraction": self.ex.model_dump(mode="json"), **data})
        return problem

    def _form(self) -> list[Any]:
        """Versión de las reglas que dice qué campos hay que buscar y, desde la 17, si también los del contrato."""
        return [self.rules.version, *([True] if self.version >= 17 else [])] if self.rules else []

    async def _read_document(self, doc: DocumentRef) -> tuple[Extraction | None, str]:
        """Lo leído o por qué no se ha podido leer."""
        assert self.cfg
        try:
            read = await run(
                llm_acts.extract_document,
                self.kind,
                doc,
                self.cfg,
                *self._form(),
                queue=config.TQ_LLM,
                retry=LLM_RETRY,
                seconds=400,
            )
        except ActivityError as e:
            return None, HUMAN_REASONS.get(failure_type(e), "El agente de extracción no responde")
        return envelope.contribution(doc.type, read) if self.version >= 9 else read, ""

    async def _read_attachments(self, docs: list[DocumentRef]) -> None:
        """Junta con la solicitud los demás documentos del envío. Se leen a la vez y se unen en orden."""

        async def read(doc: DocumentRef) -> tuple[Extraction | None, str]:
            return (None, "") if doc.type == DocType.NO_DATA else await self._read_document(doc)

        for doc, (found, why) in zip(docs, await asyncio.gather(*map(read, docs)), strict=True):
            entry = Enclosure(document=doc, at=workflow.now().isoformat(), problem=why or None)
            name = envelope.named(doc.filename)
            if why:
                self._notices.append(f"{why}: {name} está sin leer, complétalo a mano")
            elif found:
                entry.fields = self._merge(found, len(self.replies) + 1)
                if entry.fields:
                    given = ", ".join(requests.labels(self.kind, entry.fields, self.specs))
                    self._notices.append(f"Confirma {given}: sale de {name}")
                if found.reading and found.reading.unread_pages:
                    self._notices.append(f"{name} tiene páginas sin leer")
                if doubt := envelope.unchecked_invoice(doc.type, self.kind, found, doc.filename):
                    self._notices.append(doubt)
            if look := envelope.look_reason(doc.type, doc.filename):
                self._notices.append(look)
            self.replies.append(entry.model_dump(mode="json"))

    def _merge(self, read: Extraction, source: int) -> list[str]:
        self.ex, given = requests.merge_reply(
            self.kind, self.ex, read, source, self.t.get("min_confidence", 1), self.specs
        )
        return given

    def doubt(self, problem: str | None) -> None:
        """Lo que la lectura deja por confirmar pasa a una persona, diga lo que diga el Motor de reglas."""
        if problem:
            self.to_human(problem)
        if self.version >= 9:
            self._explain()

    async def fit(
        self, words: dict[str, list[str]], values: dict[str, Any], labels: dict[str, str], health: bool
    ) -> None:
        """Pregunta por los textos que no se han entendido todavía. Si nadie contesta, consta y decide una persona."""
        asked = fitting.questions(words, values, self.fits)
        self.fits = {n: f for n, f in self.fits.items() if n in words and f.text == str(values.get(n))}
        if not asked:
            return
        if self.matcher is None:
            self.matcher = await run(core_acts.load_agent_config, MATCHING, queue=config.TQ_INGESTION)
        risk = risk_values(self.ex)
        hide = [str(risk[n]) for n in PERSONAL if risk.get(n)]
        try:
            asked = await run(
                llm_acts.match_terms,
                self.kind,
                asked,
                labels,
                hide,
                health,
                self.matcher,
                queue=config.TQ_LLM,
                retry=LLM_RETRY,
                seconds=200,
            )
        except ActivityError:
            pass  # se quedan sin respuesta
        self.fits |= asked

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
        if event == "RULES_CHANGED" and self.rules:
            kw["rules_version"] = self.rules.version
        if case_id is None:
            if status := kw.get("status"):
                self.status = status
                updates.append(SA_STATUS.value_set(status))
            if kw.get("policy_id"):
                updates.append(SA_POLICY.value_set(kw["policy_id"]))
            if kw.get("amount") is not None:
                updates.append(SA_AMOUNT.value_set(float(kw["amount"])))
            if self.version >= 7 and kw.get("route") not in (None, Route.HUMAN_REVIEW):
                automatic = {"rules": self.responsibles(), "workflow_version": self.version}
                kw["data"] = {**kw.get("data", {}), "automatic": automatic}
                kw["details"] = {**kw.get("details", {}), "decided_by_rules": automatic["rules"]}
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
    async def await_human(self, required: int = 1, ask: list[str] | None = None) -> ReviewRequest:
        """Suspende el expediente hasta que una persona decida. Avisa si vence el SLA.

        Con `ask`, antes de pasar por la cola se piden esos datos al bróker.
        """
        self.required, self._reviewing = required, True
        if ask:
            await self._request(ask, automatic=True)
        else:
            await self._enqueue("ESCALATED_TO_HUMAN", details={"reasons": self.decision.reasons})
        while self._outcome is None:
            deadline = self._deadline
            left = None if deadline is None else max(deadline - workflow.now(), timedelta(0))
            try:
                await workflow.wait_condition(
                    lambda until=deadline: (
                        self._outcome is not None
                        or bool(self._corrections)
                        or self._refresh
                        or self._new_rules is not None
                        or bool(self._inbox)
                        or self._deadline != until
                    ),
                    timeout=left,
                )
            except TimeoutError:
                if self._deadline != deadline:
                    continue  # justo ahora ha empezado otra espera
                if self._waiting:
                    await self._broker_silent()
                else:
                    self._deadline = None
                    await self.project("SLA_BREACHED", data={"sla_breached": True})
                continue
            if self._asking:
                await workflow.wait_condition(lambda: not self._asking)
            if self.version >= 6 and self._deciding:
                # La decisión ya está firmada: un aviso que llegue ahora no la reabre.
                await workflow.wait_condition(lambda: self._outcome is not None)
            if self._outcome is not None:
                break
            if self._inbox:
                await self._read_reply(self._inbox.pop(0))
            elif self._corrections or self._refresh or self._new_rules:
                await self._reassess()
        self._reviewing = False
        # Desde aquí, las activities actúan en nombre de quien decidió.
        current_identity.set(self._actor)
        outcome = self._outcome
        if outcome.action == Action.APPROVE:
            assert_signatures(self.approvals, self.required)
            if self.version >= 7:
                authority.assert_limits(self.approvals, self.scope()[1])
        await self.project("REVIEW_COMPLETED", clear_queue=True, status="PROCESSING")
        return outcome

    async def _enqueue(
        self, event: str, *, data: dict[str, Any] | None = None, details: dict[str, Any] | None = None
    ) -> None:
        """Deja el Expediente en la Cola humana, con el plazo completo por delante."""
        await self._assign()
        seconds = (self.inp.sla_seconds if self.inp else None) or self.t["sla_seconds"]
        self._deadline, self._waiting = workflow.now() + timedelta(seconds=seconds), False
        await self.project(
            event,
            status="PENDING_REVIEW",
            queue=self.review_queue,
            route=Route.HUMAN_REVIEW,
            sla_due_at=self._deadline.isoformat(),
            data={
                **(data or {}),
                "decision": self.decision.model_dump(mode="json"),
                "review": self._review_view(),
            },
            details={**(details or {}), **self._assigned()},
        )

    def _review_view(self) -> dict[str, Any]:
        view = {
            "required": self.required,
            "approvals": [a.model_dump(mode="json") for a in self.approvals],
            "blocker": self.blocker(),
        }
        if self.version >= 5 and is_read(self.kind):
            view["queue"] = self.review_queue
            view["gaps"] = requests.gaps(self.ex, self.needed())
        if self.version >= 7:
            view["area"], view["amount"] = self.scope()
        if self._spread():
            view["assignee"] = self.assignee.model_dump(include={"sub", "name"}) if self.assignee else None
        return view

    # --- Reparto y autorizaciones (desde la versión 7) --------------------------
    def _spread(self) -> bool:
        """Siniestros y Finanzas atienden su cola entre todos: tienen límite, pero no Responsable."""
        return self.version >= 7 and self.review_queue == Queue.UNDERWRITING

    def _signers(self) -> list[str]:
        return [a.sub for a in self.approvals if a.action == Action.APPROVE]

    def _assigned(self) -> dict[str, Any]:
        if not self._spread():
            return {}
        return {"assigned_to": self.assignee.name if self.assignee else None}

    async def _assign(self) -> None:
        """Le busca Responsable. Quien ya lo tiene lo conserva si todavía puede llevarlo."""
        if not self._spread():
            return
        async with self._assigning:
            area, amount = self.scope()
            self.assignee = await run(
                core_acts.assign_case,
                AssignRequest(
                    case_id=self.case_id,
                    area=area,
                    amount=amount,
                    exclude=self._signers(),
                    keep=self.assignee.sub if self.assignee else None,
                ),
                queue=config.TQ_INGESTION,
            )

    def _check_turn(self, sub: str) -> None:
        if not self._spread():
            return
        if self.assignee is None:
            raise ValueError("El Expediente está sin asignar: tiene que asignarlo un sénior")
        if self.assignee.sub != sub:
            raise ValueError(f"El Expediente está asignado a {self.assignee.name}")

    async def _authorize(self, recheck: Callable[[], None], approving: bool = False) -> Authority | None:
        """Lee la autorización de quien actúa y repite las comprobaciones: la lectura deja pasar a otros."""
        if self.version < 7:
            return None
        revision, (area, _) = self._revision, self.scope()
        who = await run(core_acts.load_authority, current_identity.get().sub, area, queue=config.TQ_INGESTION)
        try:
            if revision != self._revision:
                raise ValueError("Los datos acaban de cambiar: revísalos antes de decidir")
            recheck()
            if why := authority.denial(who, area, self.scope()[1] if approving else None):
                raise ValueError(why)
        except ValueError as e:
            raise ApplicationError(str(e), type="NotAuthorized", non_retryable=True) from e
        return who

    @workflow.update
    async def reassign(self, req: ReassignRequest) -> str:
        await self._authorize(lambda: self._check_reassign(req))
        async with self._assigning:
            before = self.assignee
            exclude = self._signers() + ([before.sub] if before else [])
            area, amount = self.scope()
            found = await run(
                core_acts.assign_case,
                AssignRequest(
                    case_id=self.case_id, area=area, amount=amount, exclude=exclude, to=req.to, manual=True
                ),
                queue=config.TQ_INGESTION,
            )
            if found is None:
                raise ApplicationError(
                    f"{req.to or 'Ninguna otra persona'} no puede llevarlo: hace falta estar disponible, "
                    "tener límite suficiente en el ramo y no haberlo firmado ni tenerlo ya",
                    type="NotAuthorized",
                    non_retryable=True,
                )
            self.assignee = found
        await self.project(
            "CASE_REASSIGNED",
            data={"review": self._review_view()},
            details={"from": before.name if before else None, "reason": req.reason, **self._assigned()},
        )
        return found.sub

    @reassign.validator
    def _check_reassign(self, req: ReassignRequest) -> None:
        if not self._spread():
            raise ValueError("Este Expediente no se reparte entre suscriptores")
        if not self._reviewing or self._deciding:
            raise ValueError("El expediente no está pendiente de decisión")
        if Role.SENIOR_UNDERWRITER not in current_identity.get().roles:
            raise ValueError("Solo un suscriptor sénior reasigna Expedientes")
        if not req.reason.strip():
            raise ValueError("Indica por qué lo reasignas")

    # --- Petición al bróker y respuesta (desde la versión 5) -------------------
    async def askable(self) -> list[str]:
        """Datos que se pueden pedir sin que lo mire nadie."""
        if self.version < 5:
            return []
        ask = requests.automatic_request(self.kind, self.ex, self.decision.reasons, self.specs)
        return [] if ask and await self.killed() else ask

    async def _request(self, fields: list[str], message: str = "", *, automatic: bool) -> None:
        await self._assign()  # quien llame al bróker o decida mientras se espera
        now = workflow.now()
        due = now + timedelta(seconds=self.t.get("broker_wait_seconds", requests.WAIT_SECONDS))
        text = requests.request_text(self.case_id, self.kind, fields, message, self.specs)
        self.request = BrokerRequest(
            fields=fields, text=text, automatic=automatic, at=now.isoformat(), due_at=due.isoformat()
        )
        self._deadline, self._waiting, self._notices = due, True, []
        await self.notify(f"info-{workflow.uuid4()}", f"{self.case_id}: necesitamos información", text)
        await self.project(
            "INFO_REQUESTED_AUTOMATICALLY" if automatic else "INFO_REQUESTED",
            status="WAITING_BROKER",
            route=Route.HUMAN_REVIEW,
            clear_queue=True,
            data={
                "request": self.request.model_dump(mode="json"),
                "decision": self.decision.model_dump(mode="json"),
                "review": self._review_view(),
                "sla_breached": False,
            },
            details={
                "text": message,
                "fields": requests.labels(self.kind, fields, self.specs),
                **self._assigned(),
            },
        )

    async def _broker_silent(self) -> None:
        self._notices = ["El bróker no ha contestado en plazo"]
        self._explain()
        await self._enqueue("BROKER_DEADLINE_PASSED")

    async def _read_reply(self, reply: BrokerReply) -> None:
        """Une los documentos de una respuesta. Después siempre decide una persona."""
        assert self.cfg
        self._recomputing = True
        self._revision += 1
        self._notices = []
        given = await self._read_documents(reply)
        if given:
            confirm = ", ".join(requests.labels(self.kind, given, self.specs))
            self._notices.insert(0, f"Respuesta del bróker: confirma {confirm}")
        elif not self._notices and not self.ex.conflicts:
            self._notices.append("La respuesta del bróker no trae ningún dato nuevo que se haya entendido")
        self._discard_signatures()
        await self.assess()
        self._explain()
        self.required = self.signatures()
        await self._enqueue(
            "BROKER_REPLIED",
            data={"extraction": self.ex.model_dump(mode="json"), "replies": self.replies},
            details={"fields": requests.labels(self.kind, given, self.specs)},
        )
        self._recomputing = False

    async def _read_documents(self, reply: BrokerReply) -> list[str]:
        """Une a los datos lo que traen esos documentos. Devuelve los que han aportado o aclarado algo."""
        given: list[str] = []
        for doc in reply.documents:
            number = len(self.replies) + 1
            entry: dict[str, Any] = {"document": doc.model_dump(), "at": workflow.now().isoformat()}
            if self.version >= 9 and doc.type == DocType.NO_DATA:
                self.replies.append(entry)
                continue
            read, why = await self._read_document(doc)
            if read is None:
                self._notices.append(f"Respuesta del bróker sin leer, complétala a mano. {why}")
            else:
                found = self._merge(read, number)
                entry["fields"] = found
                given += [name for name in found if name not in given]
                if read.reading and read.reading.unread_pages:
                    self._notices.append("La respuesta del bróker tiene páginas sin leer")
            self.replies.append(entry)
        return given

    def _discard_signatures(self) -> None:
        """Una firma previa, y la prima que ajustó, se dieron sobre otros datos: dejan de valer."""
        self.approvals = []
        if self.version >= 6:
            self.adjusted_premium = None

    def _enclosed(self) -> int:
        return len(self.inp.attachments) if self.inp and self.version >= 9 else 0

    def _explain(self) -> None:
        """Añade a la decisión lo que las reglas no saben: qué ha pasado con el bróker."""
        found = [*self._notices, *requests.conflict_reasons(self.kind, self.ex, self._enclosed(), self.specs)]
        if found:
            kept = [] if self.decision.route == Route.AUTO_APPROVE else self.decision.reasons
            reasons = list(dict.fromkeys([*found, *kept]))
            self.decision = Decision(route=Route.HUMAN_REVIEW, reasons=reasons)

    async def _reassess(self) -> None:
        """Recalcula tras una corrección manual o un aviso externo."""
        pending, self._corrections, self._refresh = self._corrections, {}, False
        self._recomputing = True
        self._revision += 1
        current_identity.set(self._actor)
        for spec in self.specs:
            if spec.name in pending:
                self.ex.fields[spec.name] = Evidence(
                    value=read_value(spec, pending[spec.name]),
                    confidence=1.0,
                    verified=True,
                    note="Corregido a mano",
                )
                self.ex.conflicts.pop(spec.name, None)
        event = "FIELDS_CORRECTED" if pending else "CASE_REFRESHED"
        details: dict[str, Any] = {"fields": sorted(pending)}
        if self._new_rules:
            before, (self.rules, reason), self._new_rules = self.rules, self._new_rules, None
            assert before
            event = "RULES_CHANGED"
            details |= {"from": before.version, "to": self.rules.version, "reason": reason}
        self._discard_signatures()
        await self.assess()
        extraction = {"extraction": self.ex.model_dump(mode="json")}
        if self.version >= 5:
            self._notices = [] if pending else self._notices
            self._explain()
            self.required = self.signatures()
        if self._waiting and self.request and all(self.ex.val(f) is not None for f in self.request.fields):
            # Ya no hay nada que esperar.
            await self._enqueue(event, data=extraction, details=details)
        else:
            await self._assign()  # la suma puede haber dejado de caber en su límite
            await self.project(
                event,
                data={
                    **extraction,
                    "decision": self.decision.model_dump(mode="json"),
                    "review": self._review_view(),
                },
                details={**details, **self._assigned()},
            )
        if self.version >= 7:
            current_identity.set(SYSTEM)
        self._recomputing = False

    @workflow.update
    async def broker_reply(self, reply: BrokerReply) -> None:
        self._inbox.append(self._received(reply))

    def _received(self, reply: BrokerReply) -> BrokerReply:
        """Lo que hay que anotar en el momento en que llega."""
        return reply

    @broker_reply.validator
    def _check_reply(self, reply: BrokerReply) -> None:
        if self.version < 5 or not (is_read(self.kind) or self._offering):
            raise ValueError("Este Expediente no admite respuestas por correo: corrige los datos a mano")
        if not (self._reviewing or self._offering) or self._deciding:
            raise ValueError("El Expediente no espera ninguna respuesta")
        if not self.inp or reply.broker_id != self.inp.broker_id:
            raise ValueError("El Expediente es de otro bróker")

    @workflow.update
    async def submit_decision(self, req: ReviewRequest) -> ReviewAck:
        who = current_identity.get()
        held = await self._authorize(lambda: self._check_decision(req), req.action == Action.APPROVE)
        if req.action == Action.REQUEST_INFO and self.version >= 5 and is_read(self.kind):
            self._asking = True
            await self._request(req.fields, req.justification, automatic=False)
            self._asking = False
            return self._ack()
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
                limit=held.limit if held else None,
            )
        )
        if req.adjusted_premium is not None:
            self.adjusted_premium = req.adjusted_premium
        signed = sum(a.action == Action.APPROVE for a in self.approvals)
        final = req.action != Action.APPROVE or signed >= self.required
        self._deciding = final
        if not final:
            await self._assign()  # la segunda firma es de otra persona
        await self.project(
            f"HUMAN_{req.action}",
            data={"review": self._review_view()},
            details={
                "justification": req.justification,
                "signatures": signed,
                **({} if final else self._assigned()),
            },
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
        if self._corrections or self._refresh or self._new_rules or self._recomputing or self._inbox:
            raise ValueError("Se están recalculando los datos corregidos; inténtalo de nuevo")
        if self._asking:
            raise ValueError("Se está enviando una petición al bróker; inténtalo de nuevo")
        if req.action in (Action.ACCEPT_OFFER, Action.DECLINE_OFFER):
            raise ValueError("Lo que contesta el bróker a una oferta se registra en la propia oferta")
        who = current_identity.get()
        previous = self.approvals if req.action == Action.APPROVE else []
        try:
            check_second_pair_of_eyes(previous, who.sub, who.roles, self.review_roles)
        except FourEyesViolation as e:
            raise ValueError(str(e)) from e
        self._check_turn(who.sub)
        if req.action == Action.SEND_TO_SIU and not self.allows_siu:
            raise ValueError("Esta operación no admite derivación a SIU")
        asked = req.fields if self.version >= 5 and req.action == Action.REQUEST_INFO else []
        if unknown := set(asked) - {s.name for s in self.specs}:
            raise ValueError(f"Datos desconocidos: {', '.join(sorted(unknown))}")
        if req.action != Action.APPROVE and not asked and not req.justification.strip():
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
        if req.action == Action.APPROVE and (blocker := self.blocker()):
            raise ValueError(blocker)
        if why := self.refusal(req):
            raise ValueError(why)

    @workflow.update
    async def correct_fields(self, corrections: dict[str, str]) -> None:
        await self._authorize(lambda: self._check_corrections(corrections))
        self._actor = current_identity.get()
        self._corrections = {**self._corrections, **corrections}

    @correct_fields.validator
    def _check_corrections(self, corrections: dict[str, str]) -> None:
        if not self._reviewing or self._deciding or not is_read(self.kind):
            raise ValueError("El expediente no admite correcciones")
        if not set(self.review_roles) & set(current_identity.get().roles):
            raise ValueError("Tu rol no permite corregir este expediente")
        self._check_turn(current_identity.get().sub)
        specs = {s.name: s for s in self.specs}
        for name, value in corrections.items():
            if name not in specs or read_value(specs[name], value) is None:
                raise ValueError(f"Valor no válido para {name}")

    # --- Cambio de reglas con el Expediente abierto (desde la versión 10) ------------------------
    @workflow.update
    async def change_rules(self, req: ChangeRules) -> str:
        """Recalcula con las reglas en vigor. Las firmas que hubiera se dieron sobre otras: dejan de valer."""
        await self._authorize(lambda: self._check_rules_change(req))
        who = current_identity.get()
        found = await run(core_acts.load_rules, queue=config.TQ_INGESTION)
        try:
            self._check_rules_change(req)
            assert self.rules
            if found.version == self.rules.version:
                raise ValueError(f"Ya usa las reglas en vigor, la {found.version}")
        except ValueError as e:
            raise ApplicationError(str(e), type="NotAuthorized", non_retryable=True) from e
        self._actor = who
        self._new_rules = (found, req.reason.strip())
        return found.version

    @change_rules.validator
    def _check_rules_change(self, req: ChangeRules) -> None:
        if self.rules is None or not self.rules_roles:
            raise ValueError("Este Expediente no cambia de reglas: sigue con las que empezó")
        if not self._reviewing or self._deciding or self._recomputing or self._new_rules:
            raise ValueError("El Expediente no está pendiente de decisión")
        if not set(self.rules_roles) & set(current_identity.get().roles):
            raise ValueError("Tu rol no permite cambiar las reglas de este Expediente")
        if not req.reason.strip():
            raise ValueError("Indica por qué cambias sus reglas")

    @workflow.query
    def get_status(self) -> str:
        return self.status
