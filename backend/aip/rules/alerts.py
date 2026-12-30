"""Qué merece una alerta y cuándo se avisa. Funciones puras.

Contra la fatiga: hay una sola alerta por situación, se cierra sola cuando la situación pasa, y solo se
vuelve a avisar si empeora o si es crítica y nadie la ha visto.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

WARNING, CRITICAL = "AVISO", "CRITICA"
OPEN, ACKNOWLEDGED, RESOLVED = "OPEN", "ACKNOWLEDGED", "RESOLVED"

OVERRIDE_LIMIT = 0.12
MIN_REVIEWS = 10
MIN_FAILED_CALLS = 3
FAILED_SHARE = 0.2
REMIND_AFTER = timedelta(hours=4)
# Si una situación vuelve antes de este plazo, se reabre sin avisar otra vez.
FLAP_WINDOW = timedelta(hours=1)


@dataclass(frozen=True)
class Metrics:
    """Lo que se mide. Cada colección va por ramo, cola, agente o proveedor."""

    reviews: dict[str, tuple[int, int]] = field(default_factory=dict)  # (revisadas, discrepancias)
    overdue: dict[str, int] = field(default_factory=dict)
    paused: list[str] = field(default_factory=list)
    calls: dict[str, tuple[int, int]] = field(default_factory=dict)  # (llamadas, fallidas)
    worse_after_learning: dict[str, str] = field(default_factory=dict)  # fallo aprendido -> qué ha pasado
    audit_broken_at: int | None = None


@dataclass(frozen=True)
class Condition:
    key: str
    severity: str
    title: str
    count: int = 1


@dataclass(frozen=True)
class State:
    severity: str
    status: str
    count: int
    notified_count: int
    notified_at: datetime
    resolved_at: datetime | None = None


def conditions(m: Metrics) -> list[Condition]:
    out = []
    for kind, (reviewed, disagreed) in sorted(m.reviews.items()):
        if reviewed >= MIN_REVIEWS and disagreed / reviewed > OVERRIDE_LIMIT:
            title = f"Tasa de desacuerdo de {kind}: {disagreed} de {reviewed} revisiones"
            out.append(Condition(f"desacuerdo:{kind}", CRITICAL, title, disagreed))
    for queue, late in sorted(m.overdue.items()):
        if late:
            out.append(Condition(f"sla:{queue}", WARNING, f"Plazo vencido en la cola {queue}: {late}", late))
    for agent in sorted(m.paused):
        out.append(Condition(f"kill-switch:{agent}", WARNING, f"{agent} está en pausa"))
    for provider, (total, failed) in sorted(m.calls.items()):
        if failed >= MIN_FAILED_CALLS and failed / total > FAILED_SHARE:
            title = f"El proveedor {provider} falla: {failed} de {total} llamadas en la última hora"
            out.append(Condition(f"proveedor:{provider}", CRITICAL, title, failed))
    for group, title in sorted(m.worse_after_learning.items()):
        out.append(Condition(f"aprendizaje:{group}", WARNING, title))
    if m.audit_broken_at is not None:
        title = f"La cadena de auditoría está rota en la entrada {m.audit_broken_at}"
        out.append(Condition("auditoria", CRITICAL, title))
    return out


def reconcile(state: State | None, condition: Condition | None, now: datetime) -> tuple[State | None, bool]:
    """El estado nuevo de una alerta y si hay que avisar."""
    if condition is None:
        if state is None or state.status == RESOLVED:
            return state, False
        return State(state.severity, RESOLVED, 0, state.notified_count, state.notified_at, now), False

    def raised(notify: bool, status: str) -> tuple[State, bool]:
        assert condition
        told = condition.count if notify or state is None else state.notified_count
        at = now if notify or state is None else state.notified_at
        return State(condition.severity, status, condition.count, told, at), notify

    if state is None:
        return raised(True, OPEN)
    if state.status == RESOLVED:
        recent = state.resolved_at is not None and now - state.resolved_at < FLAP_WINDOW
        return raised(not recent, OPEN)
    worse = condition.count >= 2 * max(state.notified_count, 1)
    escalated = condition.severity == CRITICAL and state.severity == WARNING
    if worse or escalated:
        return raised(True, OPEN)
    unseen = state.status == OPEN and condition.severity == CRITICAL
    return raised(unseen and now - state.notified_at >= REMIND_AFTER, state.status)
