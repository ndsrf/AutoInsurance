"""Reglas de la Compañía: consultar, redactar, importar, probar, aprobar y volver atrás (ADR 014)."""

import asyncio
import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from temporalio.exceptions import ApplicationError

from ... import learning, rulebook, rulebook_store, staffing, tools
from ...activities.budget import reservation
from ...activities.core import active_agent_config, load_agent_config
from ...contracts import Identity, ReadFormat, Role
from ...db import AuditEvent, Case, LearningGroup, RuleVersion, dump
from ...documents.reader import InvalidDocument, inspect, read_pages
from ...interop.adapters import remote_http
from ...llm.client import ProviderError, simulated
from ...llm.manual import MAX_PROPOSALS, Proposal, apply, propose
from ...llm.reading import interpret
from ...lookups import LINE_LOOKUPS
from ...registry import AGENT_BY_KIND, LINE_AGENT, MATCHING, READERS, RULES_WRITER, agent_for
from ...rulebook import Package, hint_changes, is_claims, is_cover, kind_of, line_of, with_hints_of
from ...rulebook_files import MAX_BYTES, MAX_FILES, InvalidPackage, as_zip, parse
from ...rulebook_files import check as validate
from ...rulebook_files import dump as to_files
from ...rulebook_files import read_integration as parse_integration
from ...rulebook_files import read_tool as parse_tool
from ...rules import authority
from ...rules.engine import try_example
from ...rules.form import fields
from ...security.access import SCREENS
from ...security.identity import require
from ..common import Db
from ..hints_evaluation import readers, reads_mocked, untested
from ..learning_exam import Reader, examine
from ..rules_evaluation import blocker, evaluate
from .cases import document_of
from .deps import counter
from .golden import new_cases_blocker, saved_cases

router = APIRouter(prefix="/rules", tags=["Reglas"])
viewer = require(*SCREENS["/rules"])
# Redactar no cambia nada, así que lo hacen los sénior y Gobierno IA. Aprobar, solo el sénior del área que cambia y, las
# Herramientas, Gobierno IA.
editor = require(*SCREENS["/rules"])
APPROVER = {
    "suplementos": Role.SENIOR_UNDERWRITER,
    "renovaciones": Role.SENIOR_UNDERWRITER,
    "siniestros": Role.SENIOR_CLAIMS,
    "pagos": Role.SENIOR_FINANCE,
    "primas": Role.SENIOR_FINANCE,
    # A qué servicios se llama y qué datos se les envían. Quien la usa en su Ramo aprueba el Ramo.
    "herramientas": Role.GOVERNANCE,
    "integraciones": Role.GOVERNANCE,
}


def approver(section: str) -> Role:
    """Los Ramos, suscripción; sus siniestros, como los demás siniestros."""
    return APPROVER.get(section) or (Role.SENIOR_CLAIMS if is_claims(section) else Role.SENIOR_UNDERWRITER)


MANUAL_BYTES = 10 * 1024 * 1024
RECENT = 200  # Expedientes con los que se calcula el efecto de un borrador


def _now() -> datetime:
    return datetime.now(UTC)


def _audit(s: AsyncSession, who: Identity, event: str, row: RuleVersion, **details: Any) -> None:
    s.add(AuditEvent(actor=who.sub, event=event, details={"version": row.version, **details}))


async def _locked(s: AsyncSession) -> list[RuleVersion]:
    """Todas, de la más nueva a la más antigua. Dos cambios a la vez se ordenan."""
    await s.execute(select(func.pg_advisory_xact_lock(func.hashtext(rulebook_store.LOCK))))
    return await rulebook_store.every(s)


def _pick(rows: list[RuleVersion], version: str) -> RuleVersion:
    row = next((r for r in rows if r.version == version), None)
    if row is None:
        raise HTTPException(404, "Versión inexistente")
    return row


def _active(rows: list[RuleVersion]) -> RuleVersion:
    row = rulebook_store.current(rows, _now())
    if row is None:
        raise HTTPException(503, "No hay ninguna versión de reglas en vigor")
    return row


def _changes(rows: list[RuleVersion], row: RuleVersion) -> list[str]:
    """Secciones que cambian respecto a las que rigen."""
    return rulebook.changed_sections(rulebook_store.package_of(_active(rows)), rulebook_store.package_of(row))


def _needs(rows: list[RuleVersion], row: RuleVersion) -> list[str]:
    signed = {x for a in row.approvals for x in a["sections"]}
    return [x for x in _changes(rows, row) if x not in signed]


def _authors(row: RuleVersion) -> set[str]:
    """Quien cambia un borrador también es su autor."""
    return {row.created_by, *row.origin.get("editors", [])}


def _summary(rows: list[RuleVersion], row: RuleVersion) -> dict[str, Any]:
    out = dump(row, "content", "evaluation") | {"status": rulebook_store.status(row, rows, _now())}
    if out["status"] == "draft":
        out["changed"], out["needs"] = _changes(rows, row), _needs(rows, row)
    out["passed"] = row.evaluation["passed"] if row.evaluation else None
    return out


def _full(rows: list[RuleVersion], row: RuleVersion) -> dict[str, Any]:
    return _summary(rows, row) | {
        "content": rulebook_store.package_of(row).model_dump(mode="json"),
        "evaluation": row.evaluation,
        "blocker": _blocked(rows, row),
    }


def _blocked(rows: list[RuleVersion], row: RuleVersion) -> str | None:
    if rulebook_store.status(row, rows, _now()) != "draft":
        return None
    waiting = next((r for r in rows if rulebook_store.status(r, rows, _now()) == "scheduled"), None)
    if waiting:
        return f"La {waiting.version} ya está programada: cancélala antes de aprobar otra"
    return blocker(row.evaluation, rulebook_store.package_of(row).digest(), _active(rows).version)


def _checked(content: Any) -> Package:
    try:
        return validate(content)
    except InvalidPackage as e:
        raise HTTPException(422, e.problems) from e


# --- Consulta ------------------------------------------------------------------------------------
def _fact(f: rulebook.Fact, own: bool = False) -> dict[str, Any]:
    return {
        "name": f.name,
        "label": f.label,
        "type": f.type,
        "options": f.options,
        "operators": rulebook.OPERATORS_FOR[f.type],
        "may_miss": f.may_miss,
        "own": own,
    }


def _new_line() -> dict[str, Any]:
    """Con qué se describe un Ramo que todavía no existe: sus datos fijos y las Consultas que puede pedir."""
    return {
        "facts": [_fact(f) for f in rulebook.line_facts(rulebook.SumField())],
        "claim_facts": [_fact(f) for f in rulebook.FACTS["siniestros"].values()],
        "actions": rulebook.COVER_ACTIONS,
        "claim_actions": rulebook.ACTIONS["siniestros"],
        "lookups": [
            {
                "id": name,
                "label": use.label,
                "description": use.use,
                "types": use.types,
                "facts": [_fact(f) for f in rulebook.LOOKUP_FACTS[name].values()],
            }
            for name, use in LINE_LOOKUPS.items()
        ],
    }


def _section(name: str, package: Package) -> dict[str, Any]:
    return {
        "key": name,
        "label": package.sections()[name],
        "line": line_of(name),
        "approver": approver(name),
        "kind": kind_of(name),
        "actions": rulebook.actions_of(name),
        "base": package.base(name),
        "facts": [
            _fact(f, own=f.name not in package.known_facts(name)) for f in package.facts(name).values()
        ],
    }


@router.get("")
async def catalogue(s: Db, _: Identity = Depends(viewer)) -> dict[str, Any]:
    rows = await rulebook_store.every(s)
    active = _active(rows)
    package = rulebook_store.package_of(active)
    counts = await s.execute(
        select(Case.rules_version, func.count())
        .where(Case.closed_at.is_(None), Case.rules_version.is_not(None))
        .group_by(Case.rules_version)
    )
    open_cases = {version: total for version, total in counts}
    return {
        "company": {"id": package.compania, "name": package.nombre},
        "active": active.version,
        "sections": [_section(name, package) for name in package.sections()],
        "new_line": _new_line(),
        "versions": [_summary(rows, r) | {"open_cases": open_cases.get(r.version, 0)} for r in rows],
    }


@router.get("/versions/{version}")
async def one(version: str, s: Db, _: Identity = Depends(viewer)) -> dict[str, Any]:
    rows = await rulebook_store.every(s)
    return _full(rows, _pick(rows, version))


@router.get("/versions/{version}/files")
async def files(version: str, s: Db, _: Identity = Depends(viewer)) -> dict[str, str]:
    rows = await rulebook_store.every(s)
    return to_files(rulebook_store.package_of(_pick(rows, version)))


@router.get("/versions/{version}/export")
async def export(version: str, s: Db, _: Identity = Depends(viewer)) -> Response:
    """Las reglas son de la Compañía: se las puede llevar cuando quiera."""
    rows = await rulebook_store.every(s)
    package = rulebook_store.package_of(_pick(rows, version))
    name = f"{package.compania}-{version}.zip"
    return Response(
        as_zip(package, version),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/compare")
async def compare(a: str, b: str, s: Db, _: Identity = Depends(viewer)) -> dict[str, Any]:
    rows = await rulebook_store.every(s)
    old, new = (rulebook_store.package_of(_pick(rows, v)) for v in (a, b))
    return {"from": a, "to": b, "differences": rulebook.differences(old, new)}


# --- Redactar ----------------------------------------------------------------------------------------
class Draft(BaseModel):
    content: dict[str, Any]
    notes: str = Field(default="", max_length=500)


async def _save(
    s: AsyncSession,
    rows: list[RuleVersion],
    who: Identity,
    package: Package,
    notes: str,
    origin: dict[str, Any],
) -> dict[str, Any]:
    active = _active(rows)
    mine = rulebook_store.package_of(active)
    if package.compania != mine.compania:
        raise HTTPException(
            409, f"El paquete es de «{package.compania}» y esta instalación es de «{mine.compania}»"
        )
    if not rulebook.changed_sections(mine, package):
        raise HTTPException(409, f"No cambia nada respecto a la {active.version}, que es la que rige")
    row = await rulebook_store.add_draft(s, package, notes=notes, origin=origin, created_by=who.sub)
    _audit(s, who, "RULES_DRAFT", row, origin=origin["type"], sections=_changes([row, *rows], row))
    await s.commit()
    await s.refresh(row)
    return _full([row, *rows], row)


@router.post("/drafts", status_code=201)
async def create_draft(body: Draft, s: Db, ident: Identity = Depends(editor)) -> dict[str, Any]:
    package = _checked(body.content)
    return await _save(s, await _locked(s), ident, package, body.notes, {"type": "portal"})


@router.put("/versions/{version}")
async def edit_draft(version: str, body: Draft, s: Db, ident: Identity = Depends(editor)) -> dict[str, Any]:
    package = _checked(body.content)
    rows = await _locked(s)
    row = _pick(rows, version)
    if rulebook_store.status(row, rows, _now()) != "draft":
        raise HTTPException(409, f"La {version} ya está publicada y no se edita: crea otra a partir de ella")
    if package.compania != row.company:
        raise HTTPException(409, "Un borrador no cambia de Compañía")
    row.origin = row.origin | {"editors": sorted((_authors(row) | {ident.sub}) - {row.created_by})}
    row.content, row.digest, row.notes = package.model_dump(mode="json"), package.digest(), body.notes
    row.evaluation, row.approvals = None, []
    _audit(s, ident, "RULES_DRAFT", row, sections=_changes(rows, row))
    await s.commit()
    return _full(rows, row)


async def _uploaded(uploads: list[UploadFile]) -> Package:
    """Los YAML sueltos, con su ruta como nombre, o un zip con la carpeta de la Compañía."""
    texts: dict[str, str] = {}
    try:
        for f in uploads:
            data, name = await f.read(MAX_BYTES * 2), (f.filename or "").replace("\\", "/")
            if not name.lower().endswith(".zip"):
                texts[name] = data.decode()
                continue
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                inside = [
                    i for i in z.infolist() if not i.is_dir() and i.filename.endswith((".yaml", ".yml"))
                ]
                if len(inside) > MAX_FILES or sum(i.file_size for i in inside) > MAX_BYTES:
                    raise HTTPException(413, "El paquete es demasiado grande")
                texts |= {i.filename: z.read(i).decode() for i in inside}
    except (zipfile.BadZipFile, UnicodeDecodeError, RuntimeError, NotImplementedError) as e:
        raise HTTPException(422, ["No se puede leer: envía los YAML o un zip con ellos, en UTF-8"]) from e
    # La carpeta que los contiene, si la hay, no forma parte del paquete.
    header = next((n for n in texts if n.split("/")[-1] == "paquete.yaml"), None)
    root = header.removesuffix("paquete.yaml") if header else ""
    try:
        return parse({n.removeprefix(root): t for n, t in texts.items()})
    except InvalidPackage as e:
        raise HTTPException(422, e.problems) from e


Files = Annotated[list[UploadFile], File()]


@router.post("/import", status_code=201)
async def import_files(
    s: Db, file: Files, notes: Annotated[str, Form()] = "", ident: Identity = Depends(editor)
) -> dict[str, Any]:
    package = await _uploaded(file)
    names = [f.filename for f in file][:MAX_FILES]
    return await _save(s, await _locked(s), ident, package, notes[:500], {"type": "ficheros", "files": names})


@router.post("/check")
async def check_files(file: Files, _: Identity = Depends(editor)) -> dict[str, Any]:
    """Comprueba los ficheros de cualquier Compañía sin guardar nada."""
    package = await _uploaded(file)
    own = [
        try_example(name, package, c)
        for name in package.sections()
        for c in package.section(name).pruebas.casos
    ]
    return {
        "company": package.compania,
        "digest": package.digest(),
        "own": own,
        "ok": all(c["ok"] for c in own),
    }


@router.post("/tool")
async def read_tool(file: Annotated[UploadFile, File()], _: Identity = Depends(editor)) -> dict[str, Any]:
    """El fichero de una Herramienta, comprobado. No guarda nada ni llama al servicio."""
    try:
        text = (await file.read(tools.MAX_BYTES)).decode()
        return parse_tool(file.filename or "herramienta.yaml", text).model_dump(mode="json")
    except UnicodeDecodeError as e:
        raise HTTPException(422, ["No se puede leer: envía un YAML en UTF-8"]) from e
    except InvalidPackage as e:
        raise HTTPException(422, e.problems) from e


@router.post("/integration")
async def read_integration(
    file: Annotated[UploadFile, File()], _: Identity = Depends(editor)
) -> dict[str, Any]:
    """El fichero de una Integración, comprobado. No guarda nada ni llama al servicio."""
    try:
        text = (await file.read(tools.MAX_BYTES)).decode()
        return parse_integration(file.filename or "integracion.yaml", text).model_dump(mode="json")
    except UnicodeDecodeError as e:
        raise HTTPException(422, ["No se puede leer: envía un YAML en UTF-8"]) from e
    except InvalidPackage as e:
        raise HTTPException(422, e.problems) from e


class Trial(BaseModel):
    content: dict[str, Any]


@router.post("/try")
async def try_content(body: Trial, _: Identity = Depends(editor)) -> dict[str, Any]:
    """Lo que decide un paquete a medio escribir en sus propios casos. No guarda nada."""
    package = _checked(body.content)
    return {
        "sections": [_section(name, package) for name in package.sections()],
        "own": [
            try_example(name, package, c)
            for name in package.sections()
            for c in package.section(name).pruebas.casos
        ],
    }


@router.post("/read")
async def try_reading(
    s: Db,
    file: Annotated[UploadFile, File()],
    content: Annotated[str, Form()],
    section: Annotated[str, Form()],
    ident: Identity = Depends(editor),
) -> dict[str, Any]:
    """Qué se lee de un PDF con un paquete a medio escribir y qué se leía con las indicaciones que rigen.

    No guarda ni el documento ni las reglas."""
    try:
        package = _checked(json.loads(content))
    except ValueError as e:
        raise HTTPException(422, ["Las reglas no son un JSON válido"]) from e
    if section not in package.sections() or not is_cover(section):
        raise HTTPException(422, ["Elige un ramo de estas reglas"])
    data = await file.read(MANUAL_BYTES + 1)
    if len(data) > MANUAL_BYTES:
        raise HTTPException(413, "El documento es demasiado grande")
    try:
        inspect(data)
    except InvalidDocument as e:
        raise HTTPException(422, str(e)) from e
    active, kind = rulebook_store.package_of(await rulebook_store.active(s)), kind_of(section)
    changed = hint_changes(active, package).get(section, {})
    pages = await asyncio.to_thread(read_pages, data)
    cfg = await load_agent_config(agent_for(kind))
    mocked = reads_mocked(cfg)
    count = counter(s, f"rules:{ident.sub}", hashlib.sha256(data).hexdigest())

    async def read(p: Package) -> Any:
        return (await interpret(cfg, kind, pages, reservation(cfg, None), count, specs=fields(kind, p)))[0]

    try:
        now = await read(package)
        with_ai = now.reading.format != ReadFormat.STANDARD
        before = await read(with_hints_of(package, active)) if changed and with_ai else None
    except ProviderError as e:
        raise HTTPException(503, str(e)) from e
    except ApplicationError as e:
        raise HTTPException(409, e.message) from e
    return {
        "file": file.filename,
        "format": now.reading.format,
        "with_ai": with_ai,
        "simulated": mocked,
        "compared": before is not None,
        "fields": [
            now.fields[f.name].model_dump(mode="json")
            | {
                "name": f.name,
                "label": f.label,
                "type": f.type,
                "critical": f.critical,
                "before": before.fields[f.name].model_dump(mode="json") if before else None,
                "untested": untested(package, section, f.name, changed.get(f.name, []), mocked),
            }
            for f in fields(kind, package)
        ],
    }


class Restore(BaseModel):
    notes: str = Field(min_length=1, max_length=500)


@router.post("/versions/{version}/restore", status_code=201)
async def restore(version: str, body: Restore, s: Db, ident: Identity = Depends(editor)) -> dict[str, Any]:
    """Volver atrás es ir hacia delante: un borrador nuevo con el contenido de aquella versión."""
    rows = await _locked(s)
    package = rulebook_store.package_of(_pick(rows, version))
    return await _save(s, rows, ident, package, body.notes, {"type": "vuelta", "of": version})


# --- Borrador con IA a partir de un manual ----------------------------------------------------------------
async def _manual_pages(file: UploadFile) -> list[str]:
    data = await file.read(MANUAL_BYTES + 1)
    if len(data) > MANUAL_BYTES:
        raise HTTPException(413, "El manual es demasiado grande")
    if (file.filename or "").lower().endswith((".txt", ".md")):
        try:
            pages = data.decode("utf-8-sig").split("\f")
        except UnicodeDecodeError as e:
            raise HTTPException(422, "El manual tiene que estar en UTF-8") from e
    else:
        try:
            inspect(data)
        except InvalidDocument as e:
            raise HTTPException(422, str(e)) from e
        read = await asyncio.to_thread(read_pages, data)
        if unread := [str(i) for i, p in enumerate(read, 1) if p.unread]:
            raise HTTPException(
                422, f"No se han podido leer las páginas {', '.join(unread)}: envíalo por partes"
            )
        pages = [p.text for p in read]
    if not any(p.strip() for p in pages):
        raise HTTPException(422, "El manual no tiene texto")
    return pages


@router.post("/proposals")
async def propose_from_manual(
    s: Db, file: Annotated[UploadFile, File()], ident: Identity = Depends(editor)
) -> dict[str, Any]:
    """Qué reglas propone la IA a partir de un manual, con su página y su cita. No guarda nada."""
    pages = await _manual_pages(file)
    active = await rulebook_store.active(s)
    cfg = await load_agent_config(RULES_WRITER)
    count = counter(s, f"rules:{ident.sub}", hashlib.sha256("\f".join(pages).encode()).hexdigest())
    try:
        found = await propose(cfg, pages, rulebook_store.package_of(active), reservation(cfg, None), count)
    except ProviderError as e:
        raise HTTPException(503, str(e)) from e
    except ApplicationError as e:
        raise HTTPException(409, e.message) from e
    return found.model_dump() | {
        "file": file.filename,
        "pages": len(pages),
        "base": active.version,
        "agent_version": cfg.version,
        "simulated": simulated(cfg),
    }


class Chosen(BaseModel):
    proposals: list[Proposal] = Field(min_length=1, max_length=MAX_PROPOSALS)
    file: str = Field(max_length=200)
    base: str
    notes: str = Field(default="", max_length=500)


@router.post("/proposals/draft", status_code=201)
async def draft_from_manual(body: Chosen, s: Db, ident: Identity = Depends(editor)) -> dict[str, Any]:
    """Un borrador con las propuestas que una persona ha elegido. Sigue el mismo camino que cualquier otro."""
    rows = await _locked(s)
    active = _active(rows)
    if body.base != active.version:
        raise HTTPException(
            409, f"Desde que se leyó el manual ha entrado en vigor la {active.version}: léelo otra vez"
        )
    try:
        package = apply(rulebook_store.package_of(active), body.proposals)
    except InvalidPackage as e:
        raise HTTPException(422, e.problems) from e
    sources = [
        {"section": p.section, "part": p.part, "page": p.page, "quote": p.quote[:500]} for p in body.proposals
    ]
    origin = {"type": "manual", "file": body.file, "sources": sources}
    return await _save(s, rows, ident, package, body.notes or f"A partir de {body.file}", origin)


# --- Probar y aprobar ------------------------------------------------------------------------------------
async def _learned_from(s: AsyncSession, row: RuleVersion, active: RuleVersion) -> LearningGroup | None:
    """El fallo del que salió un borrador del Aprendizaje. Se escribió sobre unas reglas: con otras, desharía lo nuevo."""
    if row.origin.get("type") != "aprendizaje":
        return None
    group = await learning.of_draft(s, row.version)
    if group is None:
        raise HTTPException(409, "En «Aprendizaje» hay una propuesta más nueva para este fallo")
    if row.origin["base"] != active.version:
        raise HTTPException(
            409, f"Desde que se propuso rige la {active.version}: pide la propuesta otra vez en «Aprendizaje»"
        )
    return group


@router.post("/versions/{version}/evaluate")
async def run_evaluation(version: str, s: Db, ident: Identity = Depends(editor)) -> dict[str, Any]:
    rows = await _locked(s)
    row, active = _pick(rows, version), _active(rows)
    if rulebook_store.status(row, rows, _now()) != "draft":
        raise HTTPException(409, "Solo se evalúan los borradores")
    group = await _learned_from(s, row, active)
    agents = {a: await active_agent_config(a) for a in [*AGENT_BY_KIND.values(), LINE_AGENT, MATCHING]}
    saved = [c for a in READERS for c in await saved_cases(s, a)]
    recent = await s.scalars(
        select(Case)
        .where(Case.seeded.is_(False), Case.kind != "ENDORSEMENT")
        .order_by(Case.created_at.desc())
        .limit(RECENT)
    )
    mine, draft = rulebook_store.package_of(active), rulebook_store.package_of(row)
    asked = await asyncio.gather(
        *(tools.probe(t) for t in tools.changed(draft, mine)),
        *(remote_http.probe(i) for i in remote_http.changed(draft, mine)),
    )
    try:
        row.evaluation = await evaluate(active, mine, draft, agents, saved, recent, asked)
    except ProviderError as e:
        raise HTTPException(503, f"No se ha podido evaluar: {e}") from e
    if group:
        cfg = agents[group.agent_id]
        before, after = (Reader(cfg, rulebook_store.package_of(r)) for r in (active, row))
        try:
            exam = await examine(s, group, before, after, document_of)
        except ProviderError as e:
            raise HTTPException(503, f"No se ha podido evaluar: {e}") from e
        # Un diccionario nuevo: el examen consulta la base de datos, y SQLAlchemy no ve lo que cambia por dentro del que ya guardó.
        row.evaluation = {
            **row.evaluation,
            "learning": exam,
            "passed": row.evaluation["passed"] and exam["passed"],
        }
    row.approvals = []
    _audit(s, ident, "RULES_EVALUATED", row, passed=row.evaluation["passed"])
    await s.commit()
    return _full(rows, row)


class Approval(BaseModel):
    # Cuándo entra en vigor. Sin fecha, en cuanto esté aprobada.
    effective_at: AwareDatetime | None = None


async def _mine(s: AsyncSession, ident: Identity, sections: list[str], active: Package) -> list[str]:
    """Las secciones que esta persona puede aprobar: con el rol y con Autorización en el área."""
    out = []
    for section in sections:
        # Los Suplementos y las renovaciones no son de un solo ramo: basta con tener Autorización en alguno. En un Ramo que todavía
        # no existe no la puede tener nadie.
        new = section not in active.sections() and not is_claims(section)
        area = None if section in ("suplementos", "renovaciones") or new else kind_of(section)
        if approver(section) not in ident.roles:
            continue
        if section in ("herramientas", "integraciones"):  # no son un área: no llevan límite
            out.append(section)
            continue
        if authority.denial(await staffing.authority_of(s, ident.sub, area), area):
            continue
        out.append(section)
    return out


@router.post("/versions/{version}/approve")
async def approve(version: str, body: Approval, s: Db, ident: Identity = Depends(editor)) -> dict[str, Any]:
    """Cada sección que cambia la aprueba quien tiene autorización en ella. Con todas, entra en vigor."""
    rows = await _locked(s)
    row, active, now = _pick(rows, version), _active(rows), _now()
    if rulebook_store.status(row, rows, now) != "draft":
        raise HTTPException(409, f"La {version} ya está publicada")
    if ident.sub in _authors(row):
        raise HTTPException(409, "4 ojos: aprueba una persona distinta de quien escribió el borrador")
    if why := _blocked(rows, row):
        raise HTTPException(409, why)
    for agent in READERS:
        if why := await new_cases_blocker(s, agent, row.evaluation):
            raise HTTPException(409, why)
    if hints := (row.evaluation or {}).get("reading"):
        # Las indicaciones y el prompt van juntos al modelo: con otro prompt, nadie las ha probado.
        kinds = [kind_of(f["section"]) for f in hints["fields"]]
        if (
            readers({a: await active_agent_config(a) for a in map(agent_for, kinds)}, kinds)
            != hints["readers"]
        ):
            raise HTTPException(
                409, "Ha cambiado la versión de quien lee después de evaluar: evalúalo de nuevo"
            )
    needs = _needs(rows, row)
    mine = await _mine(s, ident, needs, rulebook_store.package_of(active))
    if not mine:
        labels = {
            **rulebook_store.package_of(active).sections(),
            **rulebook_store.package_of(row).sections(),
        }
        raise HTTPException(
            403, f"No tienes autorización para aprobar: {', '.join(labels.get(x, x) for x in needs)}"
        )
    when = body.effective_at
    if when and when <= now:
        raise HTTPException(422, "La fecha tiene que ser futura. Sin fecha, entra en vigor al aprobarla")
    if row.approvals:
        agreed = row.approvals[0]["effective_at"]
        if when and when.isoformat() != agreed:
            raise HTTPException(409, f"Ya se aprobó para {agreed or 'el momento de la última firma'}")
        when = datetime.fromisoformat(agreed) if agreed else None
    signed = {
        "sub": ident.sub,
        "name": ident.name or ident.sub,
        "at": now.isoformat(),
        "sections": mine,
        "effective_at": when.isoformat() if when else None,
    }
    row.approvals = [*row.approvals, signed]
    if left := [x for x in needs if x not in mine]:
        _audit(s, ident, "RULES_APPROVED", row, sections=mine, missing=left)
    else:
        # Lo que no cambia sigue siendo cosa de quien lo aprobó en su día.
        row.responsibles = active.responsibles | {x: a["sub"] for a in row.approvals for x in a["sections"]}
        row.approved_at, row.effective_at = now, max(when, now) if when else now
        _audit(
            s,
            ident,
            "RULES_SCHEDULED" if row.effective_at > now else "RULES_ACTIVE",
            row,
            replaces=active.version,
            effective_at=row.effective_at.isoformat(),
        )
    await s.commit()
    return _full(rows, row)


class Reason(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.post("/versions/{version}/cancel")
async def cancel(version: str, body: Reason, s: Db, ident: Identity = Depends(editor)) -> dict[str, Any]:
    """Una versión programada vuelve a ser un borrador. Lo hace quien podría haberla aprobado."""
    rows = await _locked(s)
    row = _pick(rows, version)
    if rulebook_store.status(row, rows, _now()) != "scheduled":
        raise HTTPException(409, "Solo se cancela una versión programada")
    if not await _mine(s, ident, _changes(rows, row), rulebook_store.package_of(_active(rows))):
        raise HTTPException(403, "No cambia nada que puedas aprobar")
    row.approved_at, row.effective_at, row.approvals, row.responsibles = None, None, [], {}
    _audit(s, ident, "RULES_CANCELLED", row, reason=body.reason)
    await s.commit()
    return _full(rows, row)
