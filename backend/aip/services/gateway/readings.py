"""Revisión de lecturas: qué se entendió de cada PDF y cuánto se acierta con cada formato."""

import asyncio
import hashlib
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from temporalio.exceptions import ApplicationError

from ...activities.budget import reservation
from ...activities.core import load_agent_config
from ...contracts import Identity, Kind, Role
from ...db import AuditEvent, Case, LlmCall, ReadingReview, dump
from ...documents.reader import InvalidDocument, inspect, read_pages
from ...llm.client import Attempt, ProviderError
from ...llm.reading import interpret
from ...llm.schemas import SPECS
from ...registry import AGENT_BY_KIND
from ...rules.reading import confirmation_reason
from ...security.access import CASEWORK
from ...security.identity import require
from ..common import Db
from .deps import check_visible, require_case_authority, visible_kinds, workflow_update
from .sorting import Calls, sort

router = APIRouter(prefix="/readings", tags=["Lecturas"])
caseworker = require(*CASEWORK)
# Probar un PDF no cambia nada, aunque sea un POST.
tester = require(*CASEWORK, Role.SUPERUSER)
DAYS = 30
MANUAL = "Corregido a mano"
OPEN = ("PENDING_REVIEW", "WAITING_BROKER")  # admiten correcciones


def _view(case: Case, review: ReadingReview | None) -> dict[str, Any]:
    ex = case.data["extraction"]
    doubts = [
        spec.name
        for spec in SPECS[case.kind]
        if spec.critical and (ex["fields"].get(spec.name) or {}).get("confidence", 0) < 0.9
    ]
    return {
        "id": case.id,
        "kind": case.kind,
        "broker_id": case.broker_id,
        "title": case.title,
        "filename": (case.document or {}).get("filename"),
        "status": case.status,
        "created_at": case.created_at.isoformat(),
        "reading": ex["reading"],
        "doubts": doubts,
        "corrected": _corrected(ex),
        "review": dump(review) if review else None,
    }


def _corrected(extraction: dict[str, Any]) -> list[str]:
    """Campos que alguien ya corrigió en la cola: la lectura falló ahí."""
    return [k for k, f in extraction["fields"].items() if f.get("note") == MANUAL]


async def _recent(s: Db, ident: Identity) -> list[tuple[Case, ReadingReview | None]]:
    since = datetime.now(UTC) - timedelta(days=DAYS)
    rows = await s.execute(
        select(Case, ReadingReview)
        .outerjoin(ReadingReview, ReadingReview.case_id == Case.id)
        .where(
            Case.kind.in_(visible_kinds(ident)),
            Case.created_at >= since,
            Case.data["extraction"]["reading"]["format"].astext.is_not(None),
        )
        .order_by(Case.created_at.desc())
        .limit(1000)
    )
    return [(c, r) for c, r in rows]


@router.get("")
async def readings(s: Db, limit: int = 200, ident: Identity = Depends(caseworker)) -> list[dict[str, Any]]:
    """Primero lo pendiente de revisar que no llevaba un formato conocido."""
    rows = [_view(c, r) for c, r in await _recent(s, ident)]
    rows.sort(key=lambda v: (v["review"] is not None, v["reading"]["format"] == "STANDARD"))
    return rows[: min(limit, 500)]


@router.get("/summary")
async def summary(s: Db, ident: Identity = Depends(caseworker)) -> list[dict[str, Any]]:
    """Por bróker, tipo y formato: cuántos llegan, qué cambia y cuánto se acierta en lo revisado."""
    groups: dict[tuple[str, str, str], dict[str, Any]] = {}
    for case, review in await _recent(s, ident):
        reading = case.data["extraction"]["reading"]
        key = (case.broker_id, case.kind, reading["format"])
        g = groups.setdefault(
            key, {"total": 0, "reviewed": 0, "fields": 0, "wrong": Counter(), "differences": Counter()}
        )
        g["total"] += 1
        g["differences"].update(reading["differences"])
        if review:
            g["reviewed"] += 1
            g["fields"] += review.fields
            g["wrong"].update(review.wrong)
    out = []
    for (broker, kind, fmt), g in sorted(groups.items()):
        labels = {spec.name: spec.label for spec in SPECS[kind]}
        out.append(
            {
                "broker_id": broker,
                "kind": kind,
                "format": fmt,
                "total": g["total"],
                "reviewed": g["reviewed"],
                "accuracy": 1 - g["wrong"].total() / g["fields"] if g["fields"] else None,
                "worst": [labels.get(name, name) for name, _ in g["wrong"].most_common(3)],
                "differences": [text for text, _ in g["differences"].most_common(3)],
            }
        )
    return out


class Review(BaseModel):
    # Campo mal leído -> valor correcto, o vacío si solo se señala.
    wrong: dict[str, str] = {}


@router.post("/{case_id}/review", status_code=201)
async def review(case_id: str, body: Review, s: Db, ident: Identity = Depends(caseworker)) -> dict[str, Any]:
    """Confirma la lectura o señala qué está mal. Si el Expediente espera a una persona, también lo corrige."""
    case = check_visible(await s.get(Case, case_id, with_for_update=True), ident)
    await require_case_authority(s, ident, case)
    ex = (case.data or {}).get("extraction") or {}
    if not ex.get("reading"):
        raise HTTPException(404, "Este expediente no tiene una lectura de PDF que revisar")
    if await s.get(ReadingReview, case_id):
        raise HTTPException(409, "Esta lectura ya está revisada")
    names = {spec.name for spec in SPECS[case.kind]}
    if unknown := set(body.wrong) - names:
        raise HTTPException(422, f"Campos desconocidos: {', '.join(sorted(unknown))}")
    values = {k: v.strip() for k, v in body.wrong.items() if v.strip()}
    if values and case.status in OPEN:
        # El workflow valida el rol y los valores antes de que se anote nada.
        await workflow_update(case, "correct_fields", values)
    wrong = sorted(set(body.wrong) | set(_corrected(ex)))
    s.add(ReadingReview(case_id=case_id, wrong=wrong, fields=len(names), reviewer=ident.sub))
    s.add(
        AuditEvent(
            case_id=case_id,
            workflow_id=case_id,
            actor=ident.sub,
            event="READING_REVIEWED",
            details={"wrong": wrong, "corrected": bool(values) and case.status in OPEN},
        )
    )
    await s.commit()
    return {"case_id": case_id, "wrong": wrong, "fields": len(names)}


@router.post("/preview")
async def preview(
    s: Db,
    file: Annotated[UploadFile, File()],
    kind: Annotated[Kind | None, Form()] = None,
    ident: Identity = Depends(tester),
) -> dict[str, Any]:
    """Qué se entendería de un PDF, sin abrir ningún Expediente ni guardar el documento."""
    data = await file.read()
    try:
        inspect(data)
    except InvalidDocument as e:
        raise HTTPException(422, str(e)) from e
    pages = await asyncio.to_thread(read_pages, data)
    digest = hashlib.sha256(data).hexdigest()
    sorting = None
    if kind is None:
        _, kind, sorting = await sort(pages, digest, Calls(f"preview:{ident.sub}"))
    if kind not in SPECS:
        why = f" {sorting.doubt}." if sorting and sorting.doubt else ""
        raise HTTPException(422, f"No se reconoce el tipo de documento.{why} Indícalo")
    cfg = await load_agent_config(AGENT_BY_KIND[kind])

    async def count(a: Attempt) -> None:
        # Sin Expediente, pero el consumo cuenta igual.
        s.add(
            LlmCall(
                workflow_id=f"preview:{ident.sub}",
                agent_id=a.agent_id,
                config_version=a.config_version,
                prompt_version=a.prompt_version,
                provider=a.provider,
                model=a.model,
                document_sha256=digest,
                tokens_in=a.tokens_in,
                tokens_out=a.tokens_out,
                latency_ms=a.latency_ms,
                error=a.error,
            )
        )
        await s.commit()

    try:
        ex, _ = await interpret(cfg, kind, pages, reservation(cfg, None), count)
    except ProviderError as e:
        raise HTTPException(503, str(e)) from e
    except ApplicationError as e:
        raise HTTPException(409, e.message) from e
    reason = confirmation_reason(ex.reading)
    return {
        "kind": kind,
        "sorting": sorting.model_dump(mode="json") if sorting else None,
        "needs_person": reason,
        "extraction": ex.model_dump(mode="json"),
    }
