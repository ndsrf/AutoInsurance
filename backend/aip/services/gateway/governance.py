"""Gobierno IA: versiones, evaluación, promoción, Kill Switch y borrado RGPD."""

import base64
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from temporalio.client import Client

from ... import config, corrections, langfuse, learning, registry, rulebook_store
from ...activities.core import active_agent_config, config_of
from ...alerting import CHAIN_CHECK
from ...contracts import AgentConfig, Identity, Role
from ...db import AgentVersion, AuditEvent, Case, Customer, KillSwitch, LlmCall, dump
from ...evals import language, reading
from ...evals.classification import run_classification
from ...evals.language import run_language
from ...evals.research import run_research
from ...evals.runner import cases_for, run_evals
from ...interop import outbox
from ...llm import mock_models
from ...llm.client import ProviderError, is_cloud, ollama_models, simulated
from ...rulebook import Package
from ...security.access import STAFF
from ...security.codec import EncryptionCodec
from ...security.crypto import KeyDestroyed, KmsKeys
from ...security.identity import require
from ...storage import client as minio_client
from ..common import Db
from ..learning_exam import Reader, examine
from .cases import document_of
from .deps import http, require_authority
from .golden import new_cases_blocker, saved_cases

PLAYGROUND_OFF = (
    "El modo de pruebas está apagado. Es solo para la demo: se enciende con MODEL_PLAYGROUND=true y no "
    "existe con MOCK_LLM=false"
)

router = APIRouter(prefix="/governance", tags=["Gobierno IA"])
admin = require(Role.GOVERNANCE)
# Quien opera un ramo puede pararlo; volver a activarlo es cosa de Gobierno.
STOPPERS = {
    "property-uw-agent": Role.SENIOR_UNDERWRITER,
    registry.RESEARCH: Role.SENIOR_UNDERWRITER,
    registry.RULES_WRITER: Role.SENIOR_UNDERWRITER,
    "life-uw-agent": Role.SENIOR_UNDERWRITER,
    registry.LINE_AGENT: Role.SENIOR_UNDERWRITER,
    "endorsement-agent": Role.SENIOR_UNDERWRITER,
    "claims-agent": Role.CLAIMS,
    "finance-payout-agent": Role.FINANCE,
    "premium-recon-agent": Role.FINANCE,
}
# Los de apoyo trabajan para todas las áreas: solo Gobierno IA los para o los reactiva.


async def _audit(s: AsyncSession, who: Identity, event: str, details: dict[str, Any]) -> None:
    s.add(AuditEvent(actor=who.sub, event=event, details=details))


@router.get("/kill-switches")
async def switches(s: Db, _: Identity = Depends(require(*STAFF))) -> list[dict[str, Any]]:
    return [dump(k) for k in await s.scalars(select(KillSwitch).order_by(KillSwitch.agent_id))]


class SwitchState(BaseModel):
    engaged: bool


@router.put("/kill-switches/{agent_id}")
async def set_switch(
    agent_id: str, body: SwitchState, s: Db, ident: Identity = Depends(require(*STAFF))
) -> dict[str, Any]:
    """Efecto inmediato: las activities lo consultan antes de cada acción automática."""
    row = await s.get(KillSwitch, agent_id, with_for_update=True)
    if row is None:
        raise HTTPException(404, "Agente desconocido")
    if row.engaged and not body.engaged and row.changed_by == ident.sub:
        raise HTTPException(409, "4 ojos: reactiva el agente una persona distinta de quien lo pausó")
    can_stop = STOPPERS.get(agent_id) in ident.roles and body.engaged
    if Role.GOVERNANCE not in ident.roles and not can_stop:
        raise HTTPException(403, "Tu rol no permite cambiar este Kill Switch")
    if Role.GOVERNANCE not in ident.roles:
        # Los Suplementos y el agente de los demás Ramos no son de un solo ramo: basta con tener autorización en uno.
        area = next(
            (k for k, a in registry.AGENT_BY_KIND.items() if a == agent_id and k != "ENDORSEMENT"), None
        )
        await require_authority(s, ident, area)
    row.engaged, row.changed_by, row.changed_at = body.engaged, ident.sub, datetime.now(UTC)
    await _audit(s, ident, "KILL_SWITCH", {"agent": agent_id, "engaged": body.engaged})
    await s.commit()
    return dump(row)


STEPS = {
    registry.CLASSIFICATION: "classification",
    registry.INGESTION: "ingestion",
    registry.RESEARCH: "research",
    registry.VERIFICATION: "verification",
    registry.PRIVACY: "privacy",
    registry.MAIL: "mail",
    registry.MATCHING: "matching",
    registry.OFFER: "offer",
    registry.QUESTIONS: "questions",
    registry.LEARNING: "learning",
}


def step_of(agent_id: str) -> str | None:
    """Qué hace con la IA. None si no lee nada de un Expediente."""
    return STEPS.get(agent_id) or ("interpretation" if agent_id in registry.READERS else None)


async def _shadow_stats(s: AsyncSession, agent_id: str, version: str) -> dict[str, int]:
    """En cuántos Expedientes recientes la versión en Shadow habría decidido otra cosa."""
    kinds = [kind for kind, agent in registry.AGENT_BY_KIND.items() if agent == agent_id]
    mine = (
        Case.kind.not_in(registry.AGENT_BY_KIND) if agent_id == registry.LINE_AGENT else Case.kind.in_(kinds)
    )
    rows = await s.scalars(select(Case.data).where(mine).order_by(Case.created_at.desc()).limit(500))
    seen = [d["shadow"] for d in rows if d and (d.get("shadow") or {}).get("version") == version]
    return {"compared": len(seen), "differ": sum(not x["agrees"] for x in seen)}


@router.get("/agents")
async def agents(s: Db, _: Identity = Depends(admin)) -> list[dict[str, Any]]:
    versions = list(
        await s.scalars(select(AgentVersion).order_by(AgentVersion.agent_id, AgentVersion.number.desc()))
    )
    stats = {
        r.agent_id: r
        for r in await s.execute(
            select(
                LlmCall.agent_id,
                func.count().label("calls"),
                func.sum(LlmCall.tokens_in).label("tin"),
                func.sum(LlmCall.tokens_out).label("tout"),
                func.avg(LlmCall.latency_ms).label("latency"),
            ).group_by(LlmCall.agent_id)
        )
    }
    out = []
    for sw in await s.scalars(select(KillSwitch).order_by(KillSwitch.agent_id)):
        mine = [v for v in versions if v.agent_id == sw.agent_id]
        st = stats.get(sw.agent_id)
        active = next(v for v in mine if v.status == "active")
        pin, pout = registry.PRICES.get(active.model, (0, 0))
        tin, tout = (int(st.tin), int(st.tout)) if st else (0, 0)
        shadow = next((v for v in mine if v.status == "shadow"), None)
        out.append(
            {
                "shadow": await _shadow_stats(s, sw.agent_id, shadow.version) if shadow else None,
                "agent_id": sw.agent_id,
                "step": step_of(sw.agent_id),
                "label": sw.label,
                "kill_switch": dump(sw),
                "versions": [_version_view(v) for v in mine],
                "usage": {
                    "calls": st.calls if st else 0,
                    "tokens": tin + tout,
                    "latency_ms": round(float(st.latency)) if st else 0,
                    "cost_usd": round((tin * pin + tout * pout) / 1e6, 4),
                },
            }
        )
    return out


@router.get("/runtime")
async def runtime(_: Identity = Depends(admin)) -> dict[str, Any]:
    """Con qué se puede trabajar en esta instalación. `available` dice si ese proveedor contestaría ahora."""
    local = await ollama_models()
    return {
        "mock_llm": config.MOCK_LLM,
        "playground": config.MODEL_PLAYGROUND,
        # Quién puede recibir un documento antes de que Privacidad oculte los datos personales, además de un modelo local.
        "privacy_providers": sorted(config.PII_PROVIDERS & config.HEALTH_PROVIDERS),
        "providers": {
            "anthropic": {"available": bool(config.ANTHROPIC_API_KEY) and not config.MOCK_LLM},
            "openai": {"available": bool(config.OPENAI_API_KEY) and not config.MOCK_LLM},
            "ollama": {"available": local is not None, "models": dict.fromkeys(local or [], "")},
            "mock": {"available": config.MODEL_PLAYGROUND, "models": mock_models.MODELS},
        },
    }


def _version_view(row: AgentVersion) -> dict[str, Any]:
    """Sin los umbrales que fijan las reglas de la Compañía: cambiarlos aquí no tendría efecto."""
    out, theirs = dump(row), registry.GOVERNED_BY_RULES.get(row.agent_id, set())
    out["thresholds"] = {k: v for k, v in row.thresholds.items() if k not in theirs}
    return out


Provider = Literal["anthropic", "openai", "ollama", "mock"]


def _check_model(provider: str, model: str) -> None:
    if provider == "mock":
        if not config.MODEL_PLAYGROUND:
            raise HTTPException(409, PLAYGROUND_OFF)
        if model not in mock_models.MODELS:
            raise HTTPException(422, f"Los modelos simulados son: {', '.join(mock_models.MODELS)}")
    if provider == "ollama" and is_cloud(model):
        raise HTTPException(422, "Es un modelo de la nube de Ollama: elige uno descargado en tu máquina")


class Draft(BaseModel):
    thresholds: dict[str, float]
    prompt_template: str
    notes: str = ""
    # Sin indicarlos, el borrador usa el mismo modelo que la versión activa.
    provider: Provider | None = None
    model: str | None = None


async def _versions_of(s: AsyncSession, agent_id: str) -> tuple[list[AgentVersion], AgentVersion]:
    """Todas, de la más nueva a la más antigua y bloqueadas, y la activa."""
    rows = list(
        await s.scalars(
            select(AgentVersion)
            .where(AgentVersion.agent_id == agent_id)
            .order_by(AgentVersion.number.desc())
            .with_for_update()
        )
    )
    active = next((r for r in rows if r.status == "active"), None)
    if active is None:
        raise HTTPException(404, "Agente desconocido")
    return rows, active


async def _version(s: AsyncSession, agent_id: str, version: str) -> AgentVersion:
    row = await s.get(AgentVersion, (agent_id, version), with_for_update=True)
    if row is None:
        raise HTTPException(404, "Versión inexistente")
    return row


@router.post("/agents/{agent_id}/drafts", status_code=201)
async def create_draft(agent_id: str, body: Draft, s: Db, ident: Identity = Depends(admin)) -> dict[str, Any]:
    rows, active = await _versions_of(s, agent_id)
    theirs = registry.GOVERNED_BY_RULES.get(agent_id, set())
    if set(body.thresholds) != set(active.thresholds) - theirs:
        raise HTTPException(
            422, "Los umbrales deben ser los de la versión activa. Los límites de la Compañía van en «Reglas»"
        )
    if any(v < 0 for v in body.thresholds.values()) or not body.prompt_template.strip():
        raise HTTPException(422, "Umbral negativo o prompt vacío")
    n = rows[0].number + 1
    changed = body.prompt_template != active.prompt_template
    provider, model = body.provider or active.provider, (body.model or "").strip() or active.model
    if provider != active.provider and model == active.model:
        raise HTTPException(422, "Al cambiar de proveedor hay que indicar el modelo")
    _check_model(provider, model)
    draft = AgentVersion(
        agent_id=agent_id,
        version=f"v{n}",
        number=n,
        status="draft",
        provider=provider,
        model=model,
        fallback_provider=active.fallback_provider,
        fallback_model=active.fallback_model,
        prompt_version=f"borrador-{n}" if changed else active.prompt_version,
        prompt_template=body.prompt_template,
        tool_allowlist=active.tool_allowlist,
        thresholds=body.thresholds | {k: v for k, v in active.thresholds.items() if k in theirs},
        notes=body.notes,
        created_by=ident.sub,
    )
    s.add(draft)
    await _audit(s, ident, "CONFIG_DRAFT", {"agent": agent_id, "version": draft.version})
    await s.commit()
    await s.refresh(draft)
    return _version_view(draft)


def _reads(agent_id: str) -> bool:
    return agent_id in (*registry.READING_HELPERS, *registry.READERS, registry.MATCHING)


async def _active_users(agent_id: str) -> dict[str, AgentConfig]:
    """Configuración activa de quienes trabajan con esta versión: su ramo o, si los ayuda a todos, todos."""
    if agent_id in registry.READERS or agent_id in registry.READING_HELPERS or agent_id == registry.MATCHING:
        # Lo que decide un ramo depende también de cómo se encajan sus textos.
        readers = [agent_id] if agent_id in registry.READERS else registry.READERS
        agents = [*readers, registry.MATCHING]
    else:
        agents = [agent_id]
    return {a: await active_agent_config(a) for a in agents}


def _versions(active: dict[str, AgentConfig]) -> dict[str, str]:
    return {x.agent_id: x.version for c in active.values() for x in (c, *c.helpers)}


def _with_draft(active: AgentConfig, draft: AgentConfig) -> AgentConfig:
    """Cada agente se prueba con los demás tal como están en marcha."""
    if draft.agent_id == active.agent_id:
        return draft.model_copy(update={name: getattr(active, name) for name in registry.HELPERS})
    if draft.agent_id == registry.MATCHING or active.agent_id == registry.MATCHING:
        return active  # ninguno de los dos trabaja dentro del otro
    name = registry.helper_name(draft.agent_id)
    return active.model_copy(update={name: draft})


def _beside(
    own: dict[str, Any], report: dict[str, Any], more: Sequence[dict[str, Any]] = ()
) -> dict[str, Any]:
    """Su examen y, detrás, lo que falla en el trabajo de los demás."""
    failed = [r for r in (*report["results"], *more) if not r["ok"]]
    return (report | own) | {
        "saved": report["saved"],
        "unsafe_approvals": report["unsafe_approvals"],
        "results": [*own["results"], *failed],
        "passed": own["passed"] and report["passed"],
    }


async def _evaluate(draft: AgentConfig, saved: list[dict[str, Any]], package: Package) -> dict[str, Any]:
    """Primero, si decide bien; después, si lee al menos tan bien como la versión activa."""
    if draft.agent_id == registry.RESEARCH:
        return await run_research(draft)
    active = await _active_users(draft.agent_id)
    if draft.agent_id == registry.CLASSIFICATION:
        current = active[draft.agent_id]
        report = await run_classification(_with_draft(current, draft), current, saved, package)
        return report | {"evaluated_with": _versions(active)}
    own: dict[str, Any] = {}
    if draft.agent_id in language.EXAMS:
        current = await active_agent_config(draft.agent_id)
        own = await run_language(_with_draft(current, draft), current)
        if draft.agent_id not in (*registry.READING_HELPERS, registry.MATCHING):
            return own | {"evaluated_with": _versions(active)}
    candidate = {a: _with_draft(c, draft) for a, c in active.items()}
    report = await run_evals(
        {a: (c.thresholds, c.prompt_template) for a, c in candidate.items()},
        saved,
        {a: (c.provider, c.model) for a, c in candidate.items()},
        next({n: getattr(c, n) for n in registry.HELPERS if getattr(c, n)} for c in candidate.values()),
        package,
    )
    if draft.agent_id != registry.MATCHING and set(active) & set(registry.READERS):
        cases = reading.dataset(draft.agent_id)
        read = await reading.run_reading(candidate, cases, package)
        report["reading"] = reading.compare(read, await reading.run_reading(active, cases, package))
        report["passed"] = report["passed"] and report["reading"]["passed"]
    if own and draft.agent_id == registry.MATCHING:
        report = _beside(own, report)
    elif own:
        # Lo suyo va delante: es lo que dice qué hace mal. No aprueba si estropea el trabajo de los demás.
        sorter = await active_agent_config(registry.CLASSIFICATION)
        types = await run_classification(_with_draft(sorter, draft), sorter, (), package)
        report = _beside(own, report, types["results"]) | {
            "sorting": {k: types[k] for k in ("field_accuracy", "worse", "medical_missed", "passed")},
            "passed": own["passed"] and report["passed"] and types["passed"],
        }
    if not cases_for(draft.agent_id):
        # Aprobar sin un solo caso propio sería dar por probado lo que nadie ha probado.
        report |= {"passed": False, "note": "El Golden Dataset no tiene casos de este agente"}
    return report | {"evaluated_with": _versions(active)}


@router.post("/agents/{agent_id}/versions/{version}/evaluate")
async def evaluate(agent_id: str, version: str, s: Db, ident: Identity = Depends(admin)) -> dict[str, Any]:
    """Puerta de calidad: los dos Golden Datasets con los umbrales, el prompt y el modelo del borrador."""
    row = await _version(s, agent_id, version)
    mock_models.DELAY.set(0)
    try:
        rules = await rulebook_store.active(s)
        package = rulebook_store.package_of(rules)
        report = await _evaluate(config_of(row), await saved_cases(s, agent_id), package)
        if _reads(agent_id):
            report["evaluated_with"]["las reglas"] = rules.version
        # Un modelo local lee el prompt de verdad, aunque los demás agentes sean simulados.
        report["prompt_tested"] = not simulated(config_of(row))
        if group := await learning.of_draft(s, version, agent_id):
            active = await active_agent_config(agent_id)
            exam = await examine(
                s,
                group,
                Reader(active, package),
                Reader(_with_draft(active, config_of(row)), package),
                document_of,
            )
            report |= {"learning": exam, "passed": report["passed"] and exam["passed"]}
    except ProviderError as e:
        raise HTTPException(503, f"No se ha podido evaluar: {e}") from e
    row.evaluation = report
    await _audit(
        s, ident, "CONFIG_EVALUATED", {"agent": agent_id, "version": version, "passed": report["passed"]}
    )
    await s.commit()
    return _version_view(row)


async def _stale_blocker(s: AsyncSession, agent_id: str, report: dict[str, Any]) -> str | None:
    """La evaluación solo vale para las versiones con las que se hizo: los otros agentes pudieron cambiar."""
    now = _versions(await _active_users(agent_id)) if "evaluated_with" in report else {}
    if _reads(agent_id):
        now["las reglas"] = (await rulebook_store.active(s)).version
    then = report.get("evaluated_with") or {}
    if changed := sorted(a for a, v in now.items() if then.get(a) != v):
        return f"Ha cambiado la versión activa de {', '.join(changed)} después de evaluar: evalúala de nuevo"
    return None


async def _activate(agent_id: str, version: str, status: str, s: AsyncSession, who: Identity) -> dict:
    # De una en una: dos pasos promocionados a la vez darían una pareja que nadie ha evaluado.
    await s.execute(select(func.pg_advisory_xact_lock(func.hashtext("agent-versions"))))
    row = await _version(s, agent_id, version)
    if row.status not in ("draft", "shadow"):
        raise HTTPException(409, f"La versión está en estado {row.status}")
    if row.provider == "mock":
        raise HTTPException(409, "Un modelo simulado no se promociona ni pasa a Shadow: úsalo en pruebas")
    if not row.evaluation or not row.evaluation["passed"]:
        raise HTTPException(409, "Bloqueado: la versión no ha superado el Golden Dataset")
    if blocker := await new_cases_blocker(s, agent_id, row.evaluation):
        raise HTTPException(409, blocker)
    if blocker := await _stale_blocker(s, agent_id, row.evaluation):
        raise HTTPException(409, blocker)
    if status == "active":
        if row.created_by == who.sub:
            raise HTTPException(409, "4 ojos: promociona una persona distinta de quien creó la versión")
        current = await s.scalar(
            select(AgentVersion).where(AgentVersion.agent_id == agent_id, AgentVersion.status == "active")
        )
        changed = (row.prompt_template, row.provider, row.model) != (
            current.prompt_template,
            current.provider,
            current.model,
        )
        if changed and not row.evaluation.get("prompt_tested"):
            raise HTTPException(
                409,
                "El prompt cambia y el lector simulado no lo lee: evalúa con un modelo real, local o de un proveedor (MOCK_LLM=false)",
            )
    demoted = "retired" if status == "active" else "draft"
    await s.execute(
        update(AgentVersion)
        .where(AgentVersion.agent_id == agent_id, AgentVersion.status == status)
        .values(status=demoted)
    )
    row.status, row.approved_by, row.approved_at = status, who.sub, datetime.now(UTC)
    if status == "active":
        row.responsible = who.sub
    await _audit(s, who, f"CONFIG_{status.upper()}", {"agent": agent_id, "version": version})
    await s.commit()
    return _version_view(row)


@router.post("/agents/{agent_id}/versions/{version}/shadow")
async def shadow(agent_id: str, version: str, s: Db, ident: Identity = Depends(admin)) -> dict[str, Any]:
    """La versión calcula su decisión en paralelo, sin afectar a la real (Property y Life)."""
    return await _activate(agent_id, version, "shadow", s, ident)


@router.post("/agents/{agent_id}/versions/{version}/promote")
async def promote(agent_id: str, version: str, s: Db, ident: Identity = Depends(admin)) -> dict[str, Any]:
    return await _activate(agent_id, version, "active", s, ident)


# --- Modo de pruebas (ADR 019) ---------------------------------------------------
class Trial(BaseModel):
    """Una versión que ya existe o, sin ella, el modelo con el prompt de la activa."""

    version: str | None = None
    provider: Literal["ollama", "mock"] | None = None
    model: str = ""


@router.post("/agents/{agent_id}/trial")
async def start_trial(agent_id: str, body: Trial, s: Db, ident: Identity = Depends(admin)) -> dict[str, Any]:
    """Los Expedientes nuevos usan ese modelo sin pasar por el Golden Dataset. La versión activa no cambia."""
    if not config.MODEL_PLAYGROUND:
        raise HTTPException(409, PLAYGROUND_OFF)
    rows, active = await _versions_of(s, agent_id)
    if body.version:
        row = next((r for r in rows if r.version == body.version), None)
        if row is None:
            raise HTTPException(404, "Versión inexistente")
        if row.status not in ("draft", "trial"):
            raise HTTPException(409, f"La versión está en estado {row.status}")
        if row.provider not in ("ollama", "mock"):
            raise HTTPException(422, "Solo se prueban así los modelos simulados y los locales")
    else:
        if not body.provider or not body.model.strip():
            raise HTTPException(422, "Indica una versión, o un proveedor y un modelo")
        _check_model(body.provider, body.model.strip())
        same = (body.provider, body.model.strip(), active.prompt_template)
        row = next(
            (
                r
                for r in rows
                if r.status in ("draft", "trial") and (r.provider, r.model, r.prompt_template) == same
            ),
            None,
        )
        if row is None:
            n = rows[0].number + 1
            row = AgentVersion(
                agent_id=agent_id,
                version=f"v{n}",
                number=n,
                status="draft",
                provider=body.provider,
                model=same[1],
                fallback_provider=active.fallback_provider,
                fallback_model=active.fallback_model,
                prompt_version=active.prompt_version,
                prompt_template=active.prompt_template,
                tool_allowlist=active.tool_allowlist,
                thresholds=active.thresholds,
                notes="Creada para el modo de pruebas",
                created_by=ident.sub,
            )
            s.add(row)
    for other in rows:
        if other.status == "trial":
            other.status = "draft"
    row.status, row.responsible = "trial", ident.sub
    details = {"agent": agent_id, "version": row.version, "provider": row.provider, "model": row.model}
    await _audit(s, ident, "CONFIG_TRIAL", details)
    await s.commit()
    await s.refresh(row)
    return _version_view(row)


@router.delete("/agents/{agent_id}/trial")
async def stop_trial(agent_id: str, s: Db, ident: Identity = Depends(admin)) -> dict[str, Any]:
    """Los Expedientes nuevos vuelven a la versión activa. Los que ya empezaron acaban con la que tenían."""
    rows, active = await _versions_of(s, agent_id)
    row = next((r for r in rows if r.status == "trial"), None)
    if row is None:
        raise HTTPException(409, "Este agente no tiene ningún modelo en pruebas")
    row.status = "draft"
    await _audit(s, ident, "CONFIG_TRIAL_STOPPED", {"agent": agent_id, "version": row.version})
    await s.commit()
    return _version_view(active)


@router.get("/trials")
async def trials(s: Db, _: Identity = Depends(require(*STAFF))) -> list[dict[str, Any]]:
    """Qué agentes trabajan ahora con un modelo en pruebas. El portal lo avisa en todas las pantallas."""
    if not config.MODEL_PLAYGROUND:
        return []
    found = await s.execute(
        select(AgentVersion, KillSwitch.label)
        .join(KillSwitch, KillSwitch.agent_id == AgentVersion.agent_id)
        .where(AgentVersion.status == "trial")
        .order_by(AgentVersion.agent_id)
    )
    return [
        {
            "agent_id": row.agent_id,
            "label": label,
            "version": row.version,
            "provider": row.provider,
            "model": row.model,
        }
        for row, label in found
    ]


@router.get("/audit")
async def audit(s: Db, _: Identity = Depends(admin)) -> list[dict[str, Any]]:
    rows = await s.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(100))
    return [dump(r, "dedupe_key") for r in rows]


@router.get("/audit/verify")
async def verify_audit(s: Db, _: Identity = Depends(admin)) -> dict[str, Any]:
    """Recalcula la cadena de huellas en la base de datos. Las filas anteriores a ella no cuentan."""
    row = (await s.execute(text(CHAIN_CHECK))).one()
    return {"rows": row.total, "broken_at": row.broken_at, "intact": row.broken_at is None}


@router.get("/worm")
async def worm(_: Identity = Depends(admin)) -> list[dict[str, Any]]:
    """Últimos expedientes archivados en el bucket inmutable."""
    c = minio_client()
    objects = sorted(
        c.list_objects(config.BUCKET_AUDIT, recursive=True),
        key=lambda o: o.last_modified,
        reverse=True,
    )[:20]
    out = []
    for o in objects:
        lock = c.get_object_retention(config.BUCKET_AUDIT, o.object_name)
        out.append(
            {
                "name": o.object_name,
                "size": o.size,
                "at": o.last_modified.isoformat(),
                "mode": lock.mode if lock else None,
                "retain_until": lock.retain_until_date.isoformat() if lock else None,
            }
        )
    return out


# --- Crypto-shredding ---------------------------------------------------------
@router.get("/customers")
async def customers(s: Db, _: Identity = Depends(admin)) -> list[dict[str, Any]]:
    out = []
    for c in await s.scalars(select(Customer).order_by(Customer.created_at.desc())):
        cases = await s.scalars(select(Case).where(Case.customer_ref == c.ref).order_by(Case.created_at))
        out.append(
            dump(c)
            | {"cases": [{"id": k.id, "namespace": k.namespace, "open": k.closed_at is None} for k in cases]}
        )
    return out


@router.get("/encryption/{case_id}")
async def encryption_proof(case_id: str, s: Db, ident: Identity = Depends(admin)) -> dict[str, Any]:
    """Compara lo que guarda Temporal con lo que se puede leer teniendo la clave.

    Gobierno IA ve si se puede leer, no el contenido: son datos del cliente.
    """
    case = await s.get(Case, case_id)
    if case is None or case.seeded:
        raise HTTPException(404, "Expediente sin historial en Temporal")
    raw = await Client.connect(config.TEMPORAL_ADDRESS, namespace=case.namespace)
    async for event in raw.get_workflow_handle(case_id).fetch_history_events():
        payload = event.workflow_execution_started_event_attributes.input.payloads[0]
        break
    try:
        plain = (await EncryptionCodec(KmsKeys(ttl=0)).decode([payload]))[0].data.decode()
    except KeyDestroyed:
        plain = None
    return {
        "case_id": case_id,
        "key_id": payload.metadata["encryption-key-id"].decode(),
        "cipher": payload.metadata["encryption-cipher"].decode(),
        "ciphertext": base64.b64encode(payload.data).decode()[:400],
        "plaintext": plain[:400] if plain and Role.SUPERUSER in ident.roles else None,
        "readable": plain is not None,
    }


@router.post("/customers/{ref}/shred")
async def shred(ref: str, request: Request, s: Db, ident: Identity = Depends(admin)) -> dict[str, Any]:
    """Derecho de supresión. Destruye las claves y limpia las vistas del portal. Irreversible."""
    customer = await s.get(Customer, ref, with_for_update=True)
    if customer is None:
        raise HTTPException(404, "Cliente desconocido")
    if customer.shredded_at:
        raise HTTPException(409, "El cliente ya está borrado")
    cases = list(await s.scalars(select(Case).where(Case.customer_ref == ref).with_for_update()))
    if pending := [c.id for c in cases if c.closed_at is None]:
        raise HTTPException(409, f"Cierra antes los expedientes abiertos: {', '.join(pending)}")
    try:
        # Antes que las claves: si aquí falla, no se ha destruido nada y se puede repetir.
        copies = await langfuse.forget(s, [c.id for c in cases])
    except langfuse.Unavailable as e:
        detail = f"{e}. Tiene copias de llamadas a la IA de este cliente: arráncalo con «make langfuse» y repite el borrado"
        raise HTTPException(503, detail) from e
    result = await http(
        "POST",
        f"{config.CODEC_URL}/kms/customers/{ref}/shred",
        headers={"authorization": request.headers["authorization"]},
    )
    for c in cases:
        c.title = "[Cliente borrado]"
        c.data = {"shredded": True}
        if c.document:
            c.document = {k: v for k, v in c.document.items() if k != "sorting"}
    await corrections.erase(s, [c.id for c in cases])
    await outbox.erase(s, [c.id for c in cases])
    customer.display_name = "[Cliente borrado]"
    customer.shredded_at, customer.shredded_by = datetime.now(UTC), ident.sub
    await _audit(
        s, ident, "CRYPTO_SHREDDING", {"customer": ref, "keys": result["destroyed"], "copies": copies}
    )
    await s.commit()
    return {"customer_ref": ref, "destroyed_keys": result["destroyed"]}
