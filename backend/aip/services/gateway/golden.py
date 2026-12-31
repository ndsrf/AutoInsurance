"""Casos que suscripción sénior guarda en el Golden Dataset desde un Expediente, anonimizados."""

import asyncio
import hashlib
import json
from collections.abc import Sequence
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ... import config, rulebook_store, tools
from ...activities.core import active_agent_config
from ...contracts import Identity, Role, Sorting
from ...corrections import note_type
from ...db import AuditEvent, Broker, Case, GoldenCase, dump
from ...documents.anonymize import anonymize, printed
from ...documents.reader import read_pages
from ...evals import classification
from ...evals.runner import run_case
from ...llm.classify import MAX_PAGE_TEXT, MAX_PAGES, label_of, labels
from ...llm.client import ProviderError
from ...llm.schemas import FieldSpec, read_value
from ...lookups import LINE_LOOKUPS
from ...registry import AGENT_BY_KIND, CLASSIFICATION, INGESTION
from ...rulebook import section_of
from ...security.access import SCREENS
from ...security.identity import require
from ..common import Db
from .cases import document_of
from .deps import (
    accepts,
    check_visible,
    fields_of,
    http,
    require_authority,
    require_case_authority,
    rules_now,
)

router = APIRouter(prefix="/qa", tags=["Golden Dataset"])
viewer = require(*SCREENS["/qa"])
senior = require(Role.SENIOR_UNDERWRITER)
KINDS = ("PROPERTY", "LIFE")


def _runnable(row: GoldenCase) -> dict[str, Any]:
    """El caso como lo espera la evaluación. En uno antiguo de Life las Consultas salen de los propios datos."""
    case = {
        "id": f"S{row.id}",
        "agent": row.agent,
        "kind": row.kind,
        "title": row.title,
        "pages": row.pages,
        "expected": row.expected,
    }
    return case if row.enrichment is None else case | {"enrichment": row.enrichment}


async def saved_cases(s: AsyncSession, agent_id: str) -> list[dict[str, Any]]:
    """Solo los del agente que se evalúa: un caso de Property no frena a siniestros. A la Ingesta, todos los que se leen."""
    wanted = GoldenCase.agent != CLASSIFICATION if agent_id == INGESTION else GoldenCase.agent == agent_id
    query = select(GoldenCase).where(wanted).order_by(GoldenCase.id)
    return [_runnable(r) for r in await s.scalars(query)]


async def new_cases_blocker(s: AsyncSession, agent_id: str, report: dict[str, Any] | None) -> str | None:
    """Una evaluación anterior a un caso guardado no lo ha probado."""
    seen = set((report or {}).get("saved", []))
    if new := [c["id"] for c in await saved_cases(s, agent_id) if c["id"] not in seen]:
        return f"Hay casos guardados después de evaluar ({', '.join(new)}): evalúala de nuevo"
    return None


class Proposal(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    route: Literal["AUTO_APPROVE", "HUMAN_REVIEW", "AUTO_REJECT"]
    # Dato crítico -> valor correcto, como está en el documento. Vacío: no se comprueba.
    fields: dict[str, str]
    hide: list[str] = []


class Confirmed(Proposal):
    seen: str  # huella de la vista previa que la persona ha revisado


class RightType(BaseModel):
    """Qué es de verdad un documento del Expediente, para que la Clasificación lo aprenda."""

    title: str = Field(min_length=1, max_length=120)
    source: int = Field(0, ge=0)  # 0, la solicitud; n, el documento n de los que se le han unido
    label: str
    hide: list[str] = []


class ConfirmedType(RightType):
    seen: str


def _correct(fields: Sequence[FieldSpec], given: dict[str, str]) -> dict[str, Any]:
    specs = {s.name: s for s in fields if s.critical}
    if unknown := set(given) - set(specs):
        raise HTTPException(422, f"Campos desconocidos: {', '.join(sorted(unknown))}")
    out = {}
    for name, raw in given.items():
        if not raw.strip():
            continue
        if (value := read_value(specs[name], raw)) is None:
            raise HTTPException(422, f"«{specs[name].label}» no es un valor válido")
        out[name] = value
    return out


async def _enrichment(s: AsyncSession, kind: str, risk: dict[str, Any]) -> dict[str, Any]:
    """Lo que dicen las Consultas del Ramo sobre los datos verdaderos, sin ellos."""
    package, out = await rules_now(s), {}
    for use in package.section(section_of(kind)).consultas:
        if (value := use.argument(risk)) is None:
            continue
        keep = {"found", *package.lookup_facts(use.consulta)}
        if tool := package.tool(use.consulta):
            try:
                told = await tools.ask(tool, use.given(risk) or [])
            except tools.ToolError as e:
                raise HTTPException(503, f"La herramienta {tool.nombre} {e}") from e
            out[use.consulta] = {k: v for k, v in told.items() if k in keep}
            continue
        lookup = LINE_LOOKUPS[use.consulta]
        found = await http("GET", f"{config.EVALUATION_URL}/{lookup.path}", params=lookup.params(value))
        # Lista cerrada: la geolocalización, por ejemplo, devuelve también la dirección.
        out[use.consulta] = {k: v for k, v in found.items() if k in keep}
    return {"lookups": out}


def _researched(case: Case) -> dict[str, Any]:
    """Lo que concluyeron las reglas de la Investigación. No lleva datos del cliente."""
    was = (case.data or {}).get("enrichment") or {}
    kept = {"activity": was["activity"]} if "activity" in was else {}
    if "research" in was:
        kept["research"] = {"reasons": was["research"]["reasons"]}
    return kept


async def _owned(case_id: str, s: Db, ident: Identity) -> Case:
    case = check_visible(await s.get(Case, case_id), ident)
    if case.kind not in KINDS:
        raise HTTPException(422, "Solo se guardan casos de Property y Life")
    if not await accepts(s, case.kind):
        raise HTTPException(409, "La Compañía ya no tiene ese ramo: no hay reglas con las que probar el caso")
    await require_case_authority(s, ident, case)
    return case


async def _broker_names(s: Db, case: Case) -> list[str]:
    broker = await s.get(Broker, case.broker_id)
    return [broker.name, broker.email_domain] if broker else []


async def _build(case_id: str, body: Proposal, s: Db, ident: Identity) -> dict[str, Any]:
    """Caso anonimizado y lo que la persona necesita para juzgarlo. No guarda nada."""
    case = await _owned(case_id, s, ident)
    read_as = await asyncio.to_thread(read_pages, await document_of(case))
    pages = [p.text for p in read_as]
    if not any(p.strip() for p in pages):
        raise HTTPException(422, "No se ha podido leer ninguna página del documento")
    fields = ((case.data or {}).get("extraction") or {}).get("fields", {})
    read = {k: f["value"] for k, f in fields.items() if f["value"] is not None}
    specs = await fields_of(s, case)
    correct = _correct(specs, body.fields)
    anon = anonymize(
        case.kind,
        pages,
        body.title,
        read,
        correct,
        known=await _broker_names(s, case),
        hide=body.hide,
        specs=specs,
    )
    labels = {spec.name: spec for spec in specs}
    expected = {k: printed(anon.pages, v, labels[k].type) for k, v in anon.values.items()}
    if absent := [labels[k].label for k, v in expected.items() if v is None]:
        raise HTTPException(
            422,
            f"No está en el documento anonimizado: {', '.join(absent)}. Escríbelo como aparece o déjalo vacío",
        )
    agent = AGENT_BY_KIND[case.kind]
    built = {
        "agent": agent,
        "kind": case.kind,
        "title": anon.title,
        "pages": anon.pages,
        "expected": {"route": body.route, "fields": expected},
    }
    built["enrichment"] = await _enrichment(s, case.kind, read | correct) | _researched(case)
    warnings = []
    if unread := [str(i) for i, p in enumerate(read_as, 1) if p.unread]:
        warnings.append(f"Páginas sin leer, que el caso no lleva: {', '.join(unread)}")
    if (case.data or {}).get("replies"):
        warnings.append(
            "El caso lleva solo la solicitud, sin lo que contestó el bróker: decide con lo que dice ese texto"
        )
    if not (read | correct).get("tomador"):
        warnings.append("No consta el tomador: comprueba que su nombre no sigue en el texto")
    if not (read | correct).get("nif"):
        warnings.append("No consta el NIF: comprueba que no sigue en el texto")
    return {"case": built, "doubts": anon.doubts, "warnings": warnings, "seen": _hash(built)}


def _hash(content: Any) -> str:
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@router.post("/cases/{case_id}/golden/preview")
async def preview(case_id: str, body: Proposal, s: Db, ident: Identity = Depends(senior)) -> dict[str, Any]:
    """El texto que se guardaría y si la versión activa del agente ya acierta con él."""
    out = await _build(case_id, body, s, ident)
    try:
        cfg = await active_agent_config(out["case"]["agent"])
        package = rulebook_store.package_of(await rulebook_store.active(s))
        result = await run_case(out["case"] | {"id": "nuevo"}, cfg, package)
    except ProviderError as e:
        raise HTTPException(503, str(e)) from e
    return out | {"today": result}


@router.post("/cases/{case_id}/golden", status_code=201)
async def save(case_id: str, body: Confirmed, s: Db, ident: Identity = Depends(senior)) -> dict[str, Any]:
    return await _keep(case_id, await _build(case_id, body, s, ident), body.seen, s, ident)


async def _build_type(case_id: str, body: RightType, s: Db, ident: Identity) -> dict[str, Any]:
    """El principio del documento, anonimizado, con su tipo correcto. No guarda nada."""
    known_types = labels((await rules_now(s)).ramos)
    if body.label not in known_types:
        raise HTTPException(422, f"Tipo desconocido. Los admitidos son: {', '.join(known_types)}")
    case = await _owned(case_id, s, ident)
    read_as = await asyncio.to_thread(read_pages, await document_of(case, body.source), MAX_PAGES)
    pages = [p.text[:MAX_PAGE_TEXT] for p in read_as[:MAX_PAGES]]
    if not any(p.strip() for p in pages):
        raise HTTPException(422, "No se ha podido leer ninguna página del documento")
    fields = ((case.data or {}).get("extraction") or {}).get("fields", {})
    read = {k: f["value"] for k, f in fields.items() if f["value"] is not None}
    known = await _broker_names(s, case)
    anon = anonymize(case.kind, pages, body.title, read, {}, known=known, hide=body.hide)
    built = {
        "agent": CLASSIFICATION,
        "kind": case.kind,
        "title": anon.title,
        "pages": anon.pages,
        "expected": {"label": body.label},
    }
    warnings = []
    if not read.get("tomador"):
        warnings.append("No consta el tomador: comprueba que su nombre no sigue en el texto")
    if not read.get("nif"):
        warnings.append("No consta el NIF: comprueba que no sigue en el texto")
    return {"case": built, "doubts": anon.doubts, "warnings": warnings, "seen": _hash(built)}


@router.post("/cases/{case_id}/golden-type/preview")
async def preview_type(
    case_id: str, body: RightType, s: Db, ident: Identity = Depends(senior)
) -> dict[str, Any]:
    """El texto que se guardaría y qué dice hoy la Clasificación."""
    out = await _build_type(case_id, body, s, ident)
    try:
        cfg = await active_agent_config(CLASSIFICATION)
        result = await classification.run_case(out["case"] | {"id": "nuevo"}, cfg, await rules_now(s))
    except ProviderError as e:
        raise HTTPException(503, str(e)) from e
    return out | {"today": result}


@router.post("/cases/{case_id}/golden-type", status_code=201)
async def save_type(
    case_id: str, body: ConfirmedType, s: Db, ident: Identity = Depends(senior)
) -> dict[str, Any]:
    """Guarda la corrección como caso de evaluación. El Expediente no cambia."""
    built = await _build_type(case_id, body, s, ident)
    case = await _owned(case_id, s, ident)
    replies = [r["document"] for r in (case.data or {}).get("replies", [])]
    document = [case.document, *replies][body.source] or {}
    said = Sorting(**(document.get("sorting") or {"by": "CODE"}))
    read = label_of(said.proposed, said.proposed_kind)
    if built["seen"] == body.seen:
        await note_type(s, case, body.source, document, read, body.label, built["case"]["pages"], ident.sub)
    return await _keep(case_id, built, body.seen, s, ident)


async def _keep(case_id: str, out: dict[str, Any], seen: str, s: Db, ident: Identity) -> dict[str, Any]:
    if out["seen"] != seen:
        raise HTTPException(
            409, "El texto ha cambiado desde que lo revisaste: vuelve a verlo antes de guardar"
        )
    built = out["case"]
    # El mismo texto puede servir para dos exámenes distintos, pero no dos veces para el mismo.
    same = [built["agent"]] if built["agent"] == CLASSIFICATION else []
    row = GoldenCase(
        **{k: built[k] for k in ("agent", "kind", "title", "pages", "expected")},
        enrichment=built.get("enrichment"),
        fingerprint=_hash([*same, built["kind"], built["pages"]]),
        saved_by=ident.sub,
    )
    s.add(row)
    # La auditoría dice que se guardó un caso, no cuál: el caso no debe llevar de vuelta al cliente.
    s.add(
        AuditEvent(
            case_id=case_id, workflow_id=case_id, actor=ident.sub, event="GOLDEN_CASE_SAVED", details={}
        )
    )
    try:
        await s.commit()
    except IntegrityError as e:
        raise HTTPException(409, "Ya hay un caso guardado con ese mismo texto") from e
    await s.refresh(row)
    return _view(row)


def _view(row: GoldenCase) -> dict[str, Any]:
    return dump(row, "fingerprint", "enrichment") | {"id": f"S{row.id}"}


@router.get("/golden-cases")
async def golden_cases(s: Db, _: Identity = Depends(viewer)) -> list[dict[str, Any]]:
    return [_view(r) for r in await s.scalars(select(GoldenCase).order_by(GoldenCase.id.desc()))]


class Withdrawal(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.post("/golden-cases/{ref}/withdraw")
async def withdraw(ref: str, body: Withdrawal, s: Db, ident: Identity = Depends(senior)) -> dict[str, str]:
    """Borra el caso, texto incluido. Quien promociona versiones no puede quitar el caso que se lo impide."""
    number = ref.removeprefix("S")
    row = await s.get(GoldenCase, int(number), with_for_update=True) if number.isdecimal() else None
    if row is None:
        raise HTTPException(404, "Caso inexistente")
    await require_authority(s, ident, row.kind)
    await s.delete(row)
    s.add(
        AuditEvent(
            actor=ident.sub,
            event="GOLDEN_CASE_WITHDRAWN",
            details={"golden_case": f"S{row.id}", "agent": row.agent, "reason": body.reason},
        )
    )
    await s.commit()
    return {"id": f"S{row.id}", "status": "WITHDRAWN"}
