"""Mide la plataforma y mantiene las alertas. Lo que decide está en `rules/alerts.py`."""

import logging
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select, text

from . import config, learning
from .db import Alert, AuditEvent, Case, KillSwitch, LlmCall, QaReview, Session
from .rules import alerts

log = logging.getLogger("aip.alerts")

CHAIN_CHECK = """
    WITH chain AS (
        SELECT chain_seq, hash,
               core.audit_digest(coalesce(lag(hash) OVER (ORDER BY chain_seq), ''), a) AS expected
        FROM core.audit_log a WHERE chain_seq IS NOT NULL
    )
    SELECT count(*) AS total, min(chain_seq) FILTER (WHERE hash <> expected) AS broken_at FROM chain
"""
WINDOW = timedelta(days=30)


async def measure(s: Any, now: datetime) -> alerts.Metrics:
    reviews: dict[str, tuple[int, int]] = {}
    rows = await s.execute(
        select(Case.kind, QaReview.verdict, func.count())
        .join(Case, Case.id == QaReview.case_id)
        .where(Case.created_at >= now - WINDOW)
        .group_by(Case.kind, QaReview.verdict)
    )
    for kind, verdict, n in rows.all():
        total, bad = reviews.get(kind, (0, 0))
        reviews[kind] = (total + n, bad + (n if verdict == "DISAGREE" else 0))
    late = await s.execute(
        select(Case.queue, func.count())
        .where(Case.queue.is_not(None), Case.closed_at.is_(None), Case.sla_due_at < now)
        .group_by(Case.queue)
    )
    paused = await s.scalars(select(KillSwitch.agent_id).where(KillSwitch.engaged))
    calls = await s.execute(
        select(LlmCall.provider, func.count(), func.count(LlmCall.error))
        .where(LlmCall.at >= now - timedelta(hours=1))
        .group_by(LlmCall.provider)
    )
    return alerts.Metrics(
        reviews=reviews,
        overdue=dict(late.all()),
        paused=list(paused),
        calls={p: (total, failed) for p, total, failed in calls.all()},
        worse_after_learning=await learning.worse(s),
    )


async def chain_broken_at(s: Any) -> int | None:
    return (await s.execute(text(CHAIN_CHECK))).one().broken_at


async def evaluate(now: datetime | None = None, check_chain: bool = True) -> list[str]:
    """Actualiza las alertas y devuelve las claves de las que han avisado ahora."""
    now = now or datetime.now(UTC)
    notified: list[tuple[str, str, str]] = []
    async with Session() as s:
        if not await s.scalar(select(func.pg_try_advisory_xact_lock(func.hashtext("alerts")))):
            return []
        metrics = await measure(s, now)
        if check_chain:
            metrics = alerts.Metrics(**asdict(metrics) | {"audit_broken_at": await chain_broken_at(s)})
        current = {c.key: c for c in alerts.conditions(metrics)}
        rows = {a.key: a for a in await s.scalars(select(Alert))}
        for key in sorted(current.keys() | rows.keys()):
            row, condition = rows.get(key), current.get(key)
            before = row and alerts.State(
                row.severity, row.status, row.count, row.notified_count,
                _aware(row.notified_at), row.resolved_at and _aware(row.resolved_at),
            )  # fmt: skip
            after, notify = alerts.reconcile(before, condition, now)
            if after is None or after == before:
                continue
            if row is None:
                row = Alert(key=key, title=condition.title, opened_at=now, notifications=0)
                s.add(row)
            elif before.status == alerts.RESOLVED and after.status == alerts.OPEN:
                row.opened_at = now
            row.title = condition.title if condition else row.title
            row.severity, row.status, row.count = after.severity, after.status, after.count
            row.notified_count, row.notified_at = after.notified_count, after.notified_at
            row.resolved_at, row.updated_at = after.resolved_at, now
            if after.status != alerts.OPEN:
                row.acknowledged_by = row.acknowledged_by if condition else None
            if notify:
                row.acknowledged_by = None
                row.notifications += 1
                notified.append((key, row.severity, row.title))
                s.add(AuditEvent(actor="alertas", event="ALERT", details={"key": key, "title": row.title}))
        await s.commit()
    for key, severity, title in notified:
        await _send(key, severity, title)
    return [n[0] for n in notified]


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


async def _send(key: str, severity: str, title: str) -> None:
    log.warning("ALERTA %s %s: %s", severity, key, title)
    if not config.ALERT_WEBHOOK_URL:
        return
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            (
                await c.post(config.ALERT_WEBHOOK_URL, json={"text": f"[{severity}] {title}"})
            ).raise_for_status()
    except httpx.HTTPError as e:
        log.error("No se pudo avisar de %s: %s", key, e)
