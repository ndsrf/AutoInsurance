"""Preguntar a un Expediente (ADR 025). Solo lee: lo único que deja es la constancia de que se ha preguntado."""

import asyncio
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from temporalio.exceptions import ApplicationError

from ... import dossier
from ...activities.budget import reservation
from ...activities.core import load_agent_config
from ...contracts import DocType, DocumentRef, Identity, Outcome, Role, Source
from ...db import AuditEvent, Case, User
from ...documents.reader import InvalidDocument, read_pages
from ...lines import is_line
from ...llm import questions
from ...llm.client import ProviderError, simulated
from ...registry import QUESTIONS
from ...security.access import CASEWORK
from ...security.crypto import KeyDestroyed, key_id_for
from ...security.identity import require
from ...storage import IntegrityError, load_document
from ..common import Db
from .deps import check_visible, counter, fields_of, rules_now
from .history import history_of

router = APIRouter(tags=["Preguntas"])
# Preguntar no cambia nada, aunque sea un POST.
asker = require(*CASEWORK, Role.SUPERUSER)
AT_ONCE = asyncio.Semaphore(4)
MAX_PAGES = 40  # de todos los documentos juntos: más no caben en el plazo ni en el presupuesto
NAMES = {
    DocType.MEDICAL: "Documento médico",
    DocType.REPORT: "Informe",
    DocType.INVOICE: "Factura",
}
TRAMITES = {
    "ENDORSEMENT": "Suplemento",
    "RENEWAL": "Renovación",
    "CLAIM": "Siniestro",
    "PAYOUT": "Pago",
    "PREMIUM": "Prima",
}
MESSAGES = {
    Outcome.ANSWERED: "",
    Outcome.NOT_FOUND: "El expediente no lo dice, o no he entendido la pregunta.",
    Outcome.DECISION: "Eso lo decides tú: la IA no recomienda ni cambia nada.",
    Outcome.UNSUPPORTED: "La IA ha contestado, pero sus citas no lo respaldan, así que no se enseña.",
}
REFUSALS = {
    "KillSwitchActive": "Las preguntas a la IA están en pausa: Gobierno IA ha parado este agente",
    "TokenBudgetExceeded": "Se ha agotado lo que se puede preguntar hoy sobre este expediente",
}


class Question(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


async def _documents(case: Case) -> tuple[list[Source], list[str]]:
    """Las páginas de sus documentos y, aparte, lo que no se ha podido mirar."""
    replies = (case.data or {}).get("replies", [])
    refs = [(0, "Solicitud", case.document)]
    refs += [
        (n, _name(r["document"], n, bool(r.get("attachment"))), r["document"])
        for n, r in enumerate(replies, 1)
    ]
    found: list[Source] = []
    skipped: list[str] = []
    for number, name, raw in refs:
        if not raw:
            continue
        ref = DocumentRef(**raw)
        if ref.type == DocType.NO_DATA:
            continue
        if len(found) + ref.pages > MAX_PAGES:
            skipped.append(ref.filename)
            continue
        try:
            pages = await asyncio.to_thread(read_pages, await load_document(ref))
        except (IntegrityError, InvalidDocument):
            skipped.append(ref.filename)
            continue
        if any(p.unread for p in pages):
            skipped.append(ref.filename)
        found += dossier.document(number, name, [p.text for p in pages])
    return found, skipped


def _name(document: dict[str, Any], number: int, attachment: bool) -> str:
    known = NAMES.get(document.get("type") or "")
    return known if attachment and known else f"Documento {number}" if attachment else "Respuesta del bróker"


@router.post("/cases/{case_id}/questions")
async def ask(case_id: str, body: Question, s: Db, ident: Identity = Depends(asker)) -> dict[str, Any]:
    case = check_visible(await s.get(Case, case_id), ident)
    if (case.data or {}).get("shredded"):
        raise HTTPException(410, "Los datos de este expediente se destruyeron: no queda nada que preguntar")
    specs = await fields_of(s, case)
    steps = (await history_of(s, case, ident))["steps"]
    names = {u.username: u.name for u in await s.scalars(select(User))}
    line = TRAMITES.get(case.kind, "")
    if is_line(case.kind):
        line = next((x.nombre for x in (await rules_now(s)).ramos if x.id == case.kind.lower()), "")
    # Se suelta la conexión: la respuesta puede tardar un minuto y hay pocas.
    await s.commit()

    cfg = await load_agent_config(QUESTIONS)
    try:
        documents, skipped = await _documents(case)
    except KeyDestroyed as e:
        raise HTTPException(410, "Documento ilegible: la clave del cliente se destruyó") from e
    sources = dossier.facts(case, specs, steps, line=line, names=names, asker=ident) + documents
    seen = {names[x["actor"]] for x in steps if x["actor"] in names}
    today = datetime.now(UTC).date().isoformat()
    calls = f"{case.id}/preguntas/{today}"
    try:
        async with AT_ONCE, asyncio.timeout(cfg.thresholds["max_seconds"]):
            found = await questions.answer(
                cfg,
                case.kind,
                body.text,
                sources,
                dossier.personal(case, seen),
                reservation(cfg, calls),
                counter(s, calls, (case.document or {}).get("sha256"), key_id_for(case.id)),
            )
    except (TimeoutError, ProviderError) as e:
        raise HTTPException(503, "La IA no ha respondido. Prueba otra vez en un momento") from e
    except ApplicationError as e:
        raise HTTPException(409, REFUSALS.get(e.type or "", "La IA no puede contestar ahora")) from e
    # Sin la pregunta ni la respuesta, que pueden llevar datos personales: están en la traza cifrada.
    s.add(
        AuditEvent(
            case_id=case.id,
            workflow_id=case.id,
            actor=ident.sub,
            event="QUESTION_ASKED",
            details={
                "agent": cfg.agent_id,
                "version": cfg.version,
                "outcome": found.outcome,
                "sources": sorted({q.source for x in found.statements for q in x.quotes}),
                "dropped": found.dropped,
            },
        )
    )
    await s.commit()
    return found.model_dump(mode="json") | {
        "question": body.text,
        "message": MESSAGES[found.outcome],
        "unread": skipped,
        "simulated": simulated(cfg),
    }
