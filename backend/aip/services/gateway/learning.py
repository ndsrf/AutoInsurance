"""Aprender de las correcciones: juntarlas, proponer un cambio y seguir si ha servido (ADR 026).

Aquí no se aplica nada. Un cambio es un borrador de las reglas o de un agente, y sigue el camino de los demás: evaluación y 4 ojos.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from temporalio.exceptions import ApplicationError

from ... import learning, rulebook_store
from ...activities.budget import reservation
from ...activities.core import load_agent_config
from ...contracts import Cause, Change, ChangePart, Identity, Role
from ...corrections import lesson, teaches
from ...db import AgentVersion, AuditEvent, Case, Correction, LearningGroup
from ...llm import learning as agent
from ...llm.client import ProviderError, simulated
from ...registry import GOVERNED_BY_RULES, LEARNING
from ...rulebook_files import InvalidPackage
from ...rulebook_files import check as validate
from ...rules import learning as rules
from ...security.access import SCREENS, can_open
from ...security.identity import require
from ..common import Db
from . import governance
from . import rules as rules_api
from .deps import check_visible, counter, require_case_authority

router = APIRouter(prefix="/learning", tags=["Aprendizaje"])
viewer = require(*SCREENS["/learning"])
# Proponer solo crea un borrador, así que lo hacen los mismos que redactan reglas.
editor = require(*SCREENS["/learning"])
SHOWN = 500
PAUSED = {
    "KillSwitchActive": "El Aprendizaje está en pausa: Gobierno IA ha parado este agente",
    "TokenBudgetExceeded": "Son demasiadas correcciones para una sola vez",
}


def _sees(ident: Identity, kind: str) -> bool:
    """Gobierno IA ve los fallos de todas las áreas, pero no de qué Expediente salen."""
    return Role.GOVERNANCE in ident.roles or can_open(ident.roles, kind)


def _audit(s: AsyncSession, who: Identity, event: str, **details: Any) -> None:
    s.add(AuditEvent(actor=who.sub, event=event, details=details))


def _row(c: Correction, ident: Identity, studied: Sequence[int]) -> dict[str, Any]:
    out = {
        "id": c.id,
        "kind": c.kind,
        "field": c.field,
        "label": c.label,
        "broker_id": c.broker_id,
        "cause": c.cause,
        "obstacle": c.obstacle,
        "teaches": teaches(c),
        "studied": c.id in studied,
        "read_phrase": c.content.get("read_phrase", ""),
        "right_phrase": c.content.get("right_phrase", ""),
        "agent_id": c.agent_id,
        "config_version": c.config_version,
        "prompt_version": c.prompt_version,
        "model": c.model,
        "by": c.by,
        "at": c.at.isoformat(),
    }
    if can_open(ident.roles, c.kind):
        out |= {"case_id": c.case_id, "read": c.content.get("read"), "right": c.content.get("right")}
    return out


async def _draft(s: AsyncSession, group: LearningGroup) -> dict[str, Any] | None:
    """Cómo va el borrador, esté donde esté."""
    place = learning.where(group)
    if place is None or group.draft is None:
        return None
    if place == "rules":
        rows = await rulebook_store.every(s)
        row = next((r for r in rows if r.version == group.draft), None)
        if row is None:
            return None
        found = rules_api._full(rows, row)
        status, needs = found["status"], found.get("needs", [])
        evaluation, blocker, author = row.evaluation, found["blocker"], row.created_by
        stale = status == "draft" and group.base != rules_api._active(rows).version
    else:
        version = await s.get(AgentVersion, (group.agent_id, group.draft))
        if version is None:
            return None
        status, needs, evaluation, author = (
            version.status,
            [group.agent_id],
            version.evaluation,
            version.created_by,
        )
        active = await s.scalar(
            select(AgentVersion.version).where(
                AgentVersion.agent_id == group.agent_id, AgentVersion.status == "active"
            )
        )
        stale = status == "draft" and group.base != active
        passed = (evaluation or {}).get("passed")
        blocker = None if passed or status != "draft" else "Bloqueado: la versión no ha superado sus pruebas"
        if passed and not (evaluation or {}).get("prompt_tested"):
            blocker = "La IA simulada no lee el prompt: evalúa con un modelo real (MOCK_LLM=false)"
    return {
        "where": place,
        "version": group.draft,
        "base": group.base,
        "status": status,
        "author": author,
        "needs": needs,
        "stale": stale,
        "blocker": blocker,
        "passed": evaluation["passed"] if evaluation else None,
        "exam": (evaluation or {}).get("learning"),
    }


async def _view(
    s: AsyncSession, group: LearningGroup, mine: Sequence[Correction], ident: Identity
) -> dict[str, Any]:
    found = await learning.state(s, group, mine)
    package = rulebook_store.package_of(await rulebook_store.active(s))

    def rate(r: rules.Rate | None) -> dict[str, int] | None:
        return {"read": r.read, "corrected": r.corrected} if r else None

    return {
        "id": group.id,
        "kind": group.kind,
        "field": group.field,
        "label": group.label,
        "agent_id": group.agent_id,
        "title": group.title,
        "status": found.status,
        "missing": found.missing,
        # Quién puede pedir la propuesta: el prompt es de Gobierno IA.
        "in_rules": learning.hintable(group.kind, group.field, package),
        "change": group.change,
        "problem": group.problem,
        "proposed_by": group.proposed_by,
        "draft": await _draft(s, group),
        "since": found.since.isoformat() if found.since else None,
        "before": rate(found.before),
        "after": rate(found.after),
        "effect": found.effect,
        "dismissed_reason": group.dismissed_reason,
        "corrections": [_row(c, ident, group.studied) for c in mine],
    }


async def _groups(s: AsyncSession) -> dict[int, list[Correction]]:
    mine: dict[int, list[Correction]] = defaultdict(list)
    for c in await s.scalars(
        select(Correction).where(Correction.group_id.is_not(None)).order_by(Correction.id)
    ):
        mine[c.group_id].append(c)
    return mine


@router.get("")
async def overview(s: Db, ident: Identity = Depends(viewer)) -> dict[str, Any]:
    mine = await _groups(s)
    groups = [
        await _view(s, g, mine[g.id], ident)
        for g in list(await s.scalars(select(LearningGroup).order_by(LearningGroup.id.desc())))
        if _sees(ident, g.kind)
    ]
    loose = await s.scalars(
        select(Correction).where(Correction.group_id.is_(None)).order_by(Correction.id.desc()).limit(SHOWN)
    )
    cfg = await load_agent_config(LEARNING)
    return {
        "minimum": rules.MIN_LESSONS,
        "people": rules.MIN_PEOPLE,
        "enough_after": rules.MIN_READ_AFTER,
        "simulated": simulated(cfg),
        "groups": groups,
        "ungrouped": [_row(c, ident, ()) for c in loose if _sees(ident, c.kind)],
    }


class Said(BaseModel):
    cause: Cause


@router.post("/corrections/{number}/cause")
async def say_cause(
    number: int, body: Said, s: Db, ident: Identity = Depends(require(*SCREENS["/readings"]))
) -> dict[str, Any]:
    """Por qué se corrigió, si no se dijo entonces. Lo dice quien puede llevar ese Expediente."""
    row = await s.get(Correction, number, with_for_update=True)
    if row is None:
        raise HTTPException(404, "Corrección inexistente")
    case = check_visible(await s.get(Case, row.case_id), ident)
    await require_case_authority(s, ident, case)
    if row.group_id is not None:
        raise HTTPException(409, "Ya forma parte de un fallo repetido: descártalo si no lo es")
    row.cause = body.cause
    s.add(
        AuditEvent(
            case_id=row.case_id,
            workflow_id=row.case_id,
            actor=ident.sub,
            event="CORRECTION_CAUSE",
            details={"field": row.field, "cause": body.cause},
        )
    )
    await s.commit()
    return _row(row, ident, ())


async def _ask(call: Any) -> Any:
    try:
        return await call
    except ProviderError as e:
        raise HTTPException(503, "La IA no ha respondido. Prueba otra vez en un momento") from e
    except ApplicationError as e:
        raise HTTPException(409, PAUSED.get(e.type or "", e.message)) from e


async def _lock(s: AsyncSession) -> None:
    await s.execute(select(func.pg_advisory_xact_lock(func.hashtext("aip:aprendizaje"))))


@router.post("/groups")
async def find_groups(s: Db, ident: Identity = Depends(editor)) -> dict[str, Any]:
    """Junta las correcciones que enseñan algo. Rehace los grupos que todavía no tienen una propuesta."""
    cfg = await load_agent_config(LEARNING)
    open_groups = {
        g.id
        for g in await s.scalars(
            select(LearningGroup).where(LearningGroup.draft.is_(None), LearningGroup.dismissed_by.is_(None))
        )
        if _sees(ident, g.kind)
    }
    rows = await s.scalars(select(Correction).order_by(Correction.id.desc()).limit(SHOWN * 4))
    fields: dict[tuple[str, str, str], list[Correction]] = defaultdict(list)
    for c in rows:
        if teaches(c) and (c.group_id is None or c.group_id in open_groups) and _sees(ident, c.kind):
            fields[c.agent_id, c.kind, c.field].append(c)
    await s.commit()  # la IA puede tardar: no se retiene la conexión
    found = []
    trace = counter(s, f"learning:{ident.sub}", None)
    for (agent_id, kind, field), mine in fields.items():
        lessons = [lesson(c) for c in mine[: agent.MAX_AT_ONCE]]
        label = mine[0].label
        proposed = await _ask(agent.group(cfg, kind, label, lessons, reservation(cfg, None), trace))
        for title, ids in rules.clusters(proposed, [x.id for x in lessons]):
            found.append((agent_id, kind, field, label, title or label, ids))

    await _lock(s)
    # Alguien ha podido proponer un cambio mientras tanto: ese grupo ya no se toca.
    free = list(
        await s.scalars(
            select(LearningGroup.id).where(
                LearningGroup.id.in_(open_groups),
                LearningGroup.draft.is_(None),
                LearningGroup.dismissed_by.is_(None),
            )
        )
    )
    await s.execute(update(Correction).where(Correction.group_id.in_(free)).values(group_id=None))
    await s.execute(delete(LearningGroup).where(LearningGroup.id.in_(free)))
    made = 0
    for agent_id, kind, field, label, title, ids in found:
        group = LearningGroup(kind=kind, field=field, label=label, agent_id=agent_id, title=title, studied=[])
        s.add(group)
        await s.flush()
        taken = await s.execute(
            update(Correction)
            .where(Correction.id.in_(ids), Correction.group_id.is_(None))
            .values(group_id=group.id)
        )
        if taken.rowcount:
            made += 1
        else:
            await s.execute(delete(LearningGroup).where(LearningGroup.id == group.id))
    _audit(s, ident, "LEARNING_GROUPED", groups=made, version=cfg.version)
    await s.commit()
    return await overview(s, ident)


async def _pick(s: AsyncSession, number: int, ident: Identity) -> LearningGroup:
    group = await s.get(LearningGroup, number)
    if group is None or not _sees(ident, group.kind):
        raise HTTPException(404, "Ese fallo no existe")
    return group


async def _one(s: AsyncSession, group: LearningGroup, ident: Identity) -> dict[str, Any]:
    return await _view(s, group, (await _groups(s))[group.id], ident)


async def _save_rules(
    s: AsyncSession, ident: Identity, content: dict[str, Any], notes: str, origin: dict[str, Any], base: str
) -> str:
    rows = await rules_api._locked(s)
    if rules_api._active(rows).version != base:
        raise HTTPException(409, "Las reglas han cambiado mientras tanto: prueba otra vez")
    try:
        package = validate(content)
    except InvalidPackage as e:
        raise HTTPException(409, f"El cambio no cabe en las reglas: {'. '.join(e.problems)}") from e
    return (await rules_api._save(s, rows, ident, package, notes[:500], origin))["version"]


async def _save_agent(s: AsyncSession, ident: Identity, active: AgentVersion, prompt: str, notes: str) -> str:
    theirs = GOVERNED_BY_RULES.get(active.agent_id, set())
    body = governance.Draft(
        thresholds={k: v for k, v in active.thresholds.items() if k not in theirs},
        prompt_template=prompt,
        notes=notes,
    )
    return (await governance.create_draft(active.agent_id, body, s, ident))["version"]


async def _active_agent(s: AsyncSession, agent_id: str) -> AgentVersion:
    return await s.scalar(
        select(AgentVersion).where(AgentVersion.agent_id == agent_id, AgentVersion.status == "active")
    )


class Wanted(BaseModel):
    # Si la indicación no ha bastado, se puede pedir una frase para el prompt.
    place: Literal["rules", "agents"] | None = None


@router.post("/groups/{number}/propose")
async def propose(number: int, body: Wanted, s: Db, ident: Identity = Depends(editor)) -> dict[str, Any]:
    """Pide el cambio a la IA y lo guarda como borrador. Si solo se han movido las reglas, vuelve a aplicar el mismo."""
    group = await _pick(s, number, ident)
    mine = (await _groups(s))[group.id]
    now = await learning.state(s, group, mine)
    if now.status not in ("READY", "PROPOSED", "REVERTED"):
        raise HTTPException(409, now.missing or "Este fallo ya no admite otra propuesta")
    rules_row = await rulebook_store.active(s)
    package = rulebook_store.package_of(rules_row)
    in_rules = learning.hintable(group.kind, group.field, package) and body.place != "agents"
    if body.place == "rules" and not in_rules:
        raise HTTPException(422, "Este dato no admite indicaciones de lectura: el cambio va en el prompt")
    if not in_rules and Role.GOVERNANCE not in ident.roles:
        raise HTTPException(403, "Este cambio va en el prompt de un agente: lo propone Gobierno IA")
    agent_row = await _active_agent(s, group.agent_id)
    base = rules_row.version if in_rules else agent_row.version

    lessons = [lesson(c) for c in mine if teaches(c)]
    if why := rules.missing(lessons):
        raise HTTPException(409, why)
    same_place = learning.where(group) == ("rules" if in_rules else "agents")
    if now.status == "PROPOSED" and group.change and same_place and group.base != base:
        change = Change(**group.change)
    else:
        studied, _ = rules.split(lessons)
        cfg = await load_agent_config(LEARNING)
        await s.commit()
        trace = counter(s, f"learning:{ident.sub}", None)
        change, step = await _ask(
            agent.propose(cfg, group.kind, group.label, studied, in_rules, reservation(cfg, None), trace)
        )
        group = await s.get(LearningGroup, number, with_for_update=True)
        if group is None or group.dismissed_by:
            raise HTTPException(409, "El fallo ha cambiado mientras tanto")
        problem = rules.objection(change, studied, in_rules)
        group.problem, group.step = problem, step.model_dump(mode="json")
        if problem:
            _audit(s, ident, "LEARNING_REFUSED", group=group.id, version=cfg.version)
            await s.commit()
            return await _one(s, group, ident)
        group.studied = [x.id for x in studied]

    notes = f"Aprendido de {len(lessons)} correcciones de «{group.label}»"
    if in_rules:
        content = learning.with_change(package, group.kind, group.field, change)
        origin = {"type": "aprendizaje", "group": group.id, "base": base}
        version = await _save_rules(s, ident, content, notes, origin, base)
    else:
        prompt = learning.with_sentence(agent_row.prompt_template, change.texts[0])
        version = await _save_agent(s, ident, agent_row, prompt, notes)
    group.change = change.model_dump(mode="json")
    group.draft, group.base, group.proposed_by = version, base, ident.sub
    group.proposed_at = datetime.now(UTC)
    _audit(s, ident, "LEARNING_PROPOSED", group=group.id, draft=version, part=change.part)
    await s.commit()
    return await _one(s, group, ident)


@router.post("/groups/{number}/revert", status_code=201)
async def revert(number: int, s: Db, ident: Identity = Depends(editor)) -> dict[str, Any]:
    """Un borrador con lo que rige hoy menos este cambio. No toca lo que haya cambiado después."""
    group = await _pick(s, number, ident)
    if (await learning.state(s, group, ())).status != "LIVE":
        raise HTTPException(409, "Este cambio no está en vigor")
    change = Change(**(group.change or {}))
    notes = f"Quita lo aprendido sobre «{group.label}» en la {group.draft}"
    if change.part == ChangePart.PROMPT:
        if Role.GOVERNANCE not in ident.roles:
            raise HTTPException(403, "El prompt de un agente lo cambia Gobierno IA")
        active = await _active_agent(s, group.agent_id)
        prompt = learning.without_sentence(active.prompt_template, change.texts[0])
        version, place = await _save_agent(s, ident, active, prompt, notes), "agents"
    else:
        rules_row = await rulebook_store.active(s)
        content = learning.without_change(
            rulebook_store.package_of(rules_row), group.kind, group.field, change
        )
        origin = {"type": "vuelta", "of": group.base}
        version, place = await _save_rules(s, ident, content, notes, origin, rules_row.version), "rules"
    _audit(s, ident, "LEARNING_REVERTED", group=group.id, draft=version)
    await s.commit()
    return {"where": place, "version": version}


class Dismissal(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


@router.post("/groups/{number}/dismiss")
async def dismiss(number: int, body: Dismissal, s: Db, ident: Identity = Depends(editor)) -> dict[str, Any]:
    """No es un fallo de la IA, o no compensa. Sus correcciones no vuelven a agruparse."""
    group = await _pick(s, number, ident)
    if (await learning.state(s, group, ())).status == "LIVE":
        raise HTTPException(409, "El cambio está en vigor: quítalo antes")
    group.dismissed_by, group.dismissed_reason = ident.sub, body.reason
    _audit(s, ident, "LEARNING_DISMISSED", group=group.id)
    await s.commit()
    return await _one(s, group, ident)
