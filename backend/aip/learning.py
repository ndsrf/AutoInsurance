"""En qué punto está cada fallo repetido y si su cambio ha servido (ADR 026).

El estado no se guarda: sale de sus correcciones y de la versión en la que acabó el cambio.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import rulebook_store
from .contracts import Cause, Change, ChangePart, ReadFormat
from .corrections import DOCUMENT_TYPE, lesson, teaches
from .db import AgentVersion, Case, Correction, LearningGroup, RuleVersion
from .lines import is_line
from .rulebook import Package, section_of
from .rules import learning as rules
from .rules.learning import Rate

BEFORE = timedelta(days=30)
LEARNED = "Aprendido de las correcciones:"


def hintable(kind: str, field: str, package: Package) -> bool:
    """Si ese dato admite Indicaciones de lectura. Los demás solo se explican en el prompt."""
    if not is_line(kind) or section_of(kind) not in package.sections():
        return False
    return field in package.section(section_of(kind)).readable()


def with_change(package: Package, kind: str, field: str, change: Change) -> dict[str, Any]:
    """El contenido del paquete con el cambio, sin comprobar. Lo escrito antes por una persona se conserva."""
    raw = package.model_dump(mode="json")
    line = next(x for x in raw["ramos"] if x["id"] == section_of(kind))
    target = next((f for f in line["campos"] if f["id"] == field), line["suma"])
    part = str(change.part)
    if change.part == ChangePart.HOW:
        target[part] = " ".join(t for t in (target[part], change.texts[0]) if t)
    else:
        target[part] = list(dict.fromkeys([*target[part], *change.texts]))
    return raw


def without_change(package: Package, kind: str, field: str, change: Change) -> dict[str, Any]:
    raw = package.model_dump(mode="json")
    line = next(x for x in raw["ramos"] if x["id"] == section_of(kind))
    target = next((f for f in line["campos"] if f["id"] == field), line["suma"])
    part = str(change.part)
    if change.part == ChangePart.HOW:
        target[part] = " ".join(target[part].replace(change.texts[0], "").split())
    else:
        target[part] = [t for t in target[part] if t not in change.texts]
    return raw


def with_sentence(prompt: str, text: str) -> str:
    """El prompt con una frase más, en un apartado propio que se ve de un vistazo."""
    head = prompt.rstrip() if LEARNED in prompt else f"{prompt.rstrip()}\n\n{LEARNED}"
    return f"{head}\n- {text}"


def without_sentence(prompt: str, text: str) -> str:
    left = "\n".join(line for line in prompt.splitlines() if line != f"- {text}").rstrip()
    return left.removesuffix(LEARNED).rstrip()


def _applied(package: Package, group: LearningGroup, change: Change) -> bool:
    if not hintable(group.kind, group.field, package):
        return False
    now = getattr(package.section(section_of(group.kind)).readable()[group.field], str(change.part))
    return all(t in now for t in change.texts)


@dataclass(frozen=True)
class State:
    """`status`: COLLECTING, READY, PROPOSED, LIVE, REVERTED o DISMISSED."""

    status: str
    missing: str | None = None
    since: datetime | None = None
    before: Rate | None = None
    after: Rate | None = None
    effect: str | None = None


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


async def _live(s: AsyncSession, group: LearningGroup, change: Change) -> tuple[bool, datetime | None]:
    """Si el cambio está en lo que rige hoy, y desde cuándo rigió."""
    now = datetime.now(UTC)
    if change.part == ChangePart.PROMPT:
        row = await s.get(AgentVersion, (group.agent_id, group.draft))
        if row is None or row.status not in ("active", "retired") or not row.approved_at:
            return False, None
        active = await s.scalar(
            select(AgentVersion).where(
                AgentVersion.agent_id == group.agent_id, AgentVersion.status == "active"
            )
        )
        return bool(active and change.texts[0] in active.prompt_template), _aware(row.approved_at)
    row = await s.get(RuleVersion, group.draft)
    if row is None or not row.approved_at or not row.effective_at or _aware(row.effective_at) > now:
        return False, None
    package = rulebook_store.package_of(await rulebook_store.active(s))
    return _applied(package, group, change), _aware(row.effective_at)


async def _rate(s: AsyncSession, group: LearningGroup, since: datetime, until: datetime) -> Rate:
    """De lo que ha leído la IA en ese plazo, cuánto se ha corregido porque lo leyó mal."""
    window = (Case.kind == group.kind, Case.created_at >= since, Case.created_at < until)
    query = select(func.count()).select_from(Case).where(*window)
    if group.field != DOCUMENT_TYPE:
        # Un Formato conocido lo lee el código: contarlo taparía lo que falla la IA.
        fmt = Case.data["extraction"]["reading"]["format"].astext
        query = query.where(fmt.is_not(None), fmt != ReadFormat.STANDARD)
    corrected = (
        select(func.count(func.distinct(Correction.case_id)))
        .join(Case, Case.id == Correction.case_id)
        .where(
            *window,
            Correction.field == group.field,
            Correction.agent_id == group.agent_id,
            Correction.cause == Cause.MISREAD,
        )
    )
    return Rate(await s.scalar(query) or 0, await s.scalar(corrected) or 0)


async def state(s: AsyncSession, group: LearningGroup, mine: Sequence[Correction]) -> State:
    if group.dismissed_by:
        return State("DISMISSED")
    if group.draft and group.change:
        live, since = await _live(s, group, Change(**group.change))
        if since is None:
            return State("PROPOSED")
        before, after = (
            await _rate(s, group, since - BEFORE, since),
            await _rate(s, group, since, datetime.now(UTC)),
        )
        return State(
            "LIVE" if live else "REVERTED",
            since=since,
            before=before,
            after=after,
            effect=rules.effect(before, after),
        )
    missing = rules.missing([lesson(c) for c in mine if teaches(c)])
    return State("COLLECTING" if missing else "READY", missing)


async def worse(s: AsyncSession) -> dict[str, str]:
    """Los cambios que rigen y con los que se corrige más que antes: para avisar."""
    out = {}
    rows = await s.scalars(
        select(LearningGroup).where(LearningGroup.draft.is_not(None), LearningGroup.dismissed_by.is_(None))
    )
    for group in list(rows):
        found = await state(s, group, ())
        if found.status == "LIVE" and found.effect == "WORSE" and found.before and found.after:
            out[str(group.id)] = (
                f"Se corrige más «{group.label}» desde que rige la {group.draft}: {found.after.corrected} de "
                f"{found.after.read}, antes {found.before.corrected} de {found.before.read}"
            )
    return out


def where(group: LearningGroup) -> str | None:
    """Dónde está el borrador: en las reglas o en los agentes."""
    if not group.draft or not group.change:
        return None
    return "agents" if group.change["part"] == ChangePart.PROMPT else "rules"


async def of_draft(s: AsyncSession, version: str, agent_id: str | None = None) -> LearningGroup | None:
    """El fallo del que salió esa versión: la de un agente o, sin él, la de las reglas."""
    rows = await s.scalars(select(LearningGroup).where(LearningGroup.draft == version))
    place = "agents" if agent_id else "rules"
    return next((g for g in rows if where(g) == place and agent_id in (None, g.agent_id)), None)


async def lessons_of(s: AsyncSession, group: LearningGroup) -> list[Correction]:
    rows = await s.scalars(select(Correction).where(Correction.group_id == group.id).order_by(Correction.id))
    return [c for c in rows if teaches(c)]
