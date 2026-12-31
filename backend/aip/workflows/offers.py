"""Ofertas al bróker: enviarla, esperar lo que conteste y decir en qué ha quedado (ADR 023).

No supone que el Expediente sea una solicitud nueva. Quien la usa hereda de `OfferWorkflow` en vez de `CaseWorkflow`,
llama a `offer` cuando la propuesta está aprobada y emite lo que diga `self.current`.
"""

from datetime import datetime, timedelta
from typing import Any

from temporalio import workflow
from temporalio.exceptions import ActivityError

from .base import HUMAN_REASONS, LLM_RETRY, CaseWorkflow, agent_responsible, failure_type, run

with workflow.unsafe.imports_passed_through():
    from .. import config
    from ..activities import core as core_acts
    from ..activities import llm as llm_acts
    from ..contracts import (
        Action,
        AgentConfig,
        BrokerReply,
        DocType,
        Offer,
        OfferEnd,
        OfferReading,
        OfferRecord,
        OfferStatus,
        Proposal,
        ReviewRequest,
        Route,
    )
    from ..llm.schemas import is_read
    from ..registry import OFFER
    from ..rules import offers as rules
    from ..rules import requests
    from ..security.identity import SYSTEM, current_identity

CLOSED = {OfferEnd.DECLINED: "OFFER_DECLINED", OfferEnd.EXPIRED: "OFFER_EXPIRED"}
RECORDED = {"ACCEPTED": Action.ACCEPT_OFFER, "DECLINED": Action.DECLINE_OFFER}


class OfferWorkflow(CaseWorkflow):
    def __init__(self) -> None:
        super().__init__()
        self.offers: list[Offer] = []
        self.negotiator: AgentConfig | None = None  # la versión del agente que lee las respuestas
        self._basis: Any = None  # los datos con los que salió la última
        self._listening = False  # la enviada todavía no tiene desenlace
        self._claimed = False  # una persona está registrando la respuesta: desde aquí manda ella
        self._recorded: OfferRecord | None = None

    # --- Lo que usan los demás workflows -----------------------------------------
    @property
    def current(self) -> Offer | None:
        return self.offers[-1] if self.offers else None

    def basis(self) -> Any:
        """De qué depende la Oferta. Si cambia, la enviada ya no se puede aceptar."""
        return (
            {n: f.value for n, f in self.ex.fields.items()},
            sorted(self.ex.conflicts),
            self.rules.version if self.rules else None,
        )

    def responsibles(self) -> list[dict[str, Any]]:
        negotiator = [agent_responsible(self.negotiator)] if self.negotiator else []
        return [*super().responsibles(), *negotiator]

    def stands(self) -> bool:
        """Si el bróker todavía puede aceptar la última Oferta tal como salió."""
        o = self.current
        return bool(
            o
            and o.status == OfferStatus.SENT
            and workflow.now() < datetime.fromisoformat(o.valid_until)
            and self._basis == self.basis()
        )

    async def offer(self, proposal: Proposal) -> OfferEnd:
        """Envía la Oferta y espera. Si el bróker elige otra de sus Franquicias, sale otra Oferta y se sigue esperando.

        Con `REVIEW`, el motivo ya está en `self.decision`: lo siguiente es `await_human`. Con `ACCEPTED` se vuelve a
        actuar en nombre de quien aprobó.
        """
        signer = current_identity.get()
        self._reviewing = False
        self._outcome, self._deciding = None, False
        self.approvals, self.adjusted_premium = [], None
        self._offering, deductible = True, proposal.deductible
        while True:
            await self._send(proposal, deductible)
            current_identity.set(SYSTEM)
            move = await self._answer()
            if move.end is not None:
                break
            if move.amended:
                proposal = self.reproposed(proposal)
            if move.deductible is not None:
                deductible = move.deductible
        self._offering = False
        if move.end == OfferEnd.ACCEPTED:
            current_identity.set(signer)
        return move.end

    async def close_offer(self, end: OfferEnd) -> str:
        """Cierra el Expediente sin póliza y se lo dice al bróker. Devuelve el estado en el que queda."""
        assert self.current
        status, number = CLOSED[end], self.current.number
        if end == OfferEnd.EXPIRED:
            self._mark(OfferStatus.EXPIRED)
            subject = f"{self.case_id}: la oferta ha caducado"
            body = (
                f"La oferta {number} ha caducado sin respuesta y no emitimos la póliza. "
                "Si el cliente sigue interesado, envíenos una solicitud nueva."
            )
        else:
            self._mark(OfferStatus.DECLINED)
            subject = f"{self.case_id}: oferta cerrada"
            body = f"Hemos anotado que no aceptan la oferta {number}. No emitimos la póliza."
        await self.notify("offer-closed", subject, body)
        await self.project(
            status,
            status=status,
            clear_queue=True,
            closed=True,
            data=self._offers(),
            details={"offer": number},
        )
        return status

    async def accepted(self) -> Offer:
        """Anota la aceptación. Lo que devuelve es lo que se emite."""
        self._mark(OfferStatus.ACCEPTED)
        assert self.current
        await self.project("OFFER_ACCEPTED", data=self._offers(), details={"offer": self.current.number})
        return self.current

    # --- Cambios que admiten las reglas (desde la versión 18) ------------------------
    def weigh(self, move: rules.Move) -> rules.Move:
        """Lo que pide está en la lista: qué sale con ello. No cambia nada todavía."""
        return rules.Move(OfferEnd.REVIEW, move.reason, data=True)

    def adopt(self, amended: rules.Amended) -> dict[str, Any]:
        """El Expediente pasa a llevar esos cambios. Devuelve lo que se proyecta."""
        self.ex, self.decision = amended.ex, amended.decision
        self._revision += 1
        return {"extraction": self.ex.model_dump(mode="json")}

    def reproposed(self, before: Proposal) -> Proposal:
        """La propuesta después de un cambio."""
        return before

    # --- Enviar --------------------------------------------------------------------
    async def _send(self, proposal: Proposal, deductible: float) -> None:
        self._claimed, self._recorded = False, None
        now, number = workflow.now(), len(self.offers) + 1
        seconds = self.t.get("offer_valid_seconds", proposal.valid_days * 86400)
        ends = now + timedelta(seconds=seconds)
        if proposal.valid_to:
            ends = min(ends, datetime.fromisoformat(proposal.valid_to))
        until = ends.isoformat()
        premium = proposal.priced()[deductible]
        self._mark(OfferStatus.REPLACED)
        o = Offer(
            number=number,
            premium=premium,
            deductible=deductible,
            options=rules.quotes(proposal, deductible),
            coverages=proposal.coverages,
            lines=proposal.lines,
            effective_from=proposal.effective_from,
            effective_to=proposal.effective_to,
            billing=rules.billing(proposal, premium),
            changeable=proposal.changeable,
            automatic=proposal.automatic,
            text=rules.text(self.case_id, number, proposal, deductible, until),
            sent_at=now.isoformat(),
            valid_until=until,
        )
        self.offers.append(o)
        self._basis, self._listening = self.basis(), True
        await self.notify(f"offer-{number}", f"{self.case_id}: oferta {number}", o.text)
        await self.project(
            "OFFER_SENT",
            status="OFFER_SENT",
            route=Route.AUTO_APPROVE if proposal.automatic else None,
            clear_queue=True,
            premium=o.premium,
            data={**self._offers(), "sla_breached": False},
            details={"offer": number, "premium": o.premium, "deductible": o.deductible},
        )

    def _mark(self, status: OfferStatus) -> None:
        if self.current and self.current.status == OfferStatus.SENT:
            self.offers[-1] = self.current.model_copy(update={"status": status})

    def _offers(self) -> dict[str, Any]:
        return {"offers": [o.model_dump(mode="json") for o in self.offers]}

    def _received(self, reply: BrokerReply) -> BrokerReply:
        return reply.model_copy(update={"offer": self.current.number if self.current else None})

    # --- Esperar -------------------------------------------------------------------
    async def _answer(self) -> rules.Move:
        """Hasta que haya un desenlace. Al volver, ya no se puede registrar nada sobre esta Oferta."""
        assert self.current
        left = max(datetime.fromisoformat(self.current.valid_until) - workflow.now(), timedelta(0))
        try:
            await workflow.wait_condition(lambda: bool(self._inbox) or self._claimed, timeout=left)
        except TimeoutError:
            if not self._inbox and not self._claimed:
                self._listening = False
                return rules.Move(OfferEnd.EXPIRED)
        if not self._claimed:
            reply = self._inbox.pop(0)
            said, problem = await self._hear(reply)
            if not self._claimed:
                self._listening = False
                return await self._settle(reply, said, problem)
            # Alguien ha hablado con el bróker mientras se leía su mensaje: manda lo que ha registrado, y el mensaje consta.
            self._keep(reply, said)
        await workflow.wait_condition(lambda: self._recorded is not None)
        self._listening = False
        return await self._told()

    async def _hear(self, reply: BrokerReply) -> tuple[OfferReading, str]:
        """Lo que entiende el agente, o por qué no ha podido leerlo."""
        assert self.cfg and self.current
        if self.negotiator is None:
            self.negotiator = await run(core_acts.load_agent_config, OFFER, queue=config.TQ_INGESTION)
        try:
            said = await run(
                llm_acts.read_offer_reply,
                self.kind,
                reply.documents,
                self.current,
                self.negotiator,
                self.cfg.agent_id,
                queue=config.TQ_LLM,
                retry=LLM_RETRY,
                seconds=400,
            )
        except ActivityError as e:
            return OfferReading(), HUMAN_REASONS.get(failure_type(e), "El agente de Ofertas no responde")
        return said, ""

    def _judge(self, reply: BrokerReply, said: OfferReading, problem: str) -> rules.Move:
        assert self.current
        if problem:
            why = f"{problem}: falta entender qué contesta el bróker a la oferta {self.current.number}"
            return rules.Move(OfferEnd.REVIEW, why, data=True)
        papers = sum(d.type != DocType.NO_DATA for d in reply.documents)
        move = rules.judge(said, self.current, heard=reply.offer, documents=papers, more=bool(self._inbox))
        return self.weigh(move) if move.changes else move

    def _keep(self, reply: BrokerReply, said: OfferReading, *, listed: bool = False) -> None:
        """La respuesta queda con los documentos del Expediente y, lo entendido, en la Oferta."""
        assert self.current
        self.offers[-1] = self.current.model_copy(update={"answer": said})
        if not listed:
            now = workflow.now().isoformat()
            self.replies += [{"document": d.model_dump(), "at": now} for d in reply.documents]

    async def _settle(self, reply: BrokerReply, said: OfferReading, problem: str) -> rules.Move:
        assert self.current
        move, number = self._judge(reply, said, problem), self.current.number
        data: dict[str, Any] = {}
        look = move.end == OfferEnd.REVIEW and move.data and is_read(self.kind)
        self._notices = []
        if move.amended:
            data |= self.adopt(move.amended)
        if look:
            self._revision += 1
            given = await self._read_documents(reply)
            if given:
                confirm = ", ".join(requests.labels(self.kind, given, self.specs))
                self._notices.append(f"Respuesta del bróker: confirma {confirm}")
            data["extraction"] = self.ex.model_dump(mode="json")
        self._keep(reply, said, listed=look)
        await self.project(
            "OFFER_ANSWERED",
            data={**self._offers(), "replies": self.replies, **data},
            details={"offer": number, "outcome": move.reason},
        )
        if move.end == OfferEnd.REVIEW:
            if look:
                await self.assess()
            self._notices.insert(0, move.reason)
            self._explain()
        return move

    async def _told(self) -> rules.Move:
        """Lo que ha registrado una persona."""
        assert self._recorded and self.current
        number = self.current.number
        if self._recorded.answer != "WITHDRAWN":
            return rules.Move(OfferEnd(self._recorded.answer))
        self._mark(OfferStatus.WITHDRAWN)
        await self.notify(
            f"offer-withdrawn-{number}",
            f"{self.case_id}: retiramos la oferta {number}",
            f"La oferta {number} deja de ser válida. Estamos revisando su solicitud y le escribiremos.",
        )
        await self.project("OFFER_WITHDRAWN", data=self._offers(), details={"offer": number})
        self._notices = [f"Se ha retirado la oferta {number}"]
        self._explain()
        return rules.Move(OfferEnd.REVIEW)

    # --- Mientras lo revisa una persona -------------------------------------------
    async def _read_reply(self, reply: BrokerReply) -> None:
        """Un sí o un no a una Oferta que sigue en pie no trae datos: lo registra quien la tiene delante."""
        if not self.stands():
            return await super()._read_reply(reply)
        assert self.current
        self._recomputing = True
        said, problem = await self._hear(reply)
        move, data = self._judge(reply, said, problem), {}
        if move.end not in (OfferEnd.ACCEPTED, OfferEnd.DECLINED) and not move.amended:
            self.offers[-1] = self.current.model_copy(update={"answer": said})
            return await super()._read_reply(reply)
        self._keep(reply, said)
        if move.amended:
            # Está en la lista del Ramo: ya va aplicado y quien lo revisa solo tiene que aprobar.
            data = self.adopt(move.amended)
            self._discard_signatures()
            self._notices = [move.reason]
        else:
            self._notices = [f"{move.reason}: regístralo en la oferta"]
        self._explain()
        await self._enqueue(
            "OFFER_ANSWERED",
            data={**self._offers(), "replies": self.replies, **data},
            details={"offer": self.current.number, "outcome": move.reason},
        )
        self._recomputing = False

    def _review_view(self) -> dict[str, Any]:
        view = super()._review_view()
        return {**view, "offer": self.offers[-1].number} if self.stands() else view

    # --- Lo que registra una persona -------------------------------------------------
    @workflow.update
    async def record_answer(self, req: OfferRecord) -> str:
        """Lo que el bróker ha contestado por otra vía, o que se retira la Oferta."""
        await self._authorize(lambda: self._check_record(req))
        who, waiting = current_identity.get(), self._listening
        if waiting:
            self._claimed = True
        else:
            self._deciding = True
        await self.project(
            "OFFER_ANSWER_RECORDED",
            details={"offer": req.offer, "answer": req.answer, "justification": req.justification},
        )
        if waiting:
            self._recorded = req
        else:
            self._actor = who
            self._outcome = ReviewRequest(action=RECORDED[req.answer], justification=req.justification)
        return req.answer

    @record_answer.validator
    def _check_record(self, req: OfferRecord) -> None:
        reviewing = self._reviewing and not self._deciding
        if not (self._listening and not self._claimed) and not reviewing:
            raise ValueError("No hay ninguna oferta esperando respuesta")
        if not set(self.review_roles) & set(current_identity.get().roles):
            raise ValueError("Tu rol no permite registrar lo que contesta el bróker")
        if not self.current or req.offer != self.current.number:
            raise ValueError("Ha salido otra oferta después: revisa la última")
        if not req.justification.strip():
            raise ValueError("Indica cómo lo sabes o por qué se retira")
        if self._listening:
            return
        self._check_turn(current_identity.get().sub)
        if req.answer not in RECORDED:
            raise ValueError("La oferta ya se está revisando: aprueba otra o rechaza la solicitud")
        if self._corrections or self._refresh or self._new_rules or self._recomputing or self._inbox:
            raise ValueError("Se están recalculando los datos; inténtalo de nuevo")
        if self._asking:
            raise ValueError("Se está enviando una petición al bróker; inténtalo de nuevo")
        if not self.stands():
            raise ValueError("Esa oferta ya no vale: ha caducado o han cambiado los datos. Aprueba una nueva")
