"""Las cuentas del Resumen de cada área. Funciones puras sobre los Expedientes y la auditoría."""

import re
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from .contracts import Route

# Un Expediente entra en la Cola humana con cualquiera de estos. Los tres últimos solo la reabren si estaba fuera.
ENTERS = frozenset(
    {
        "ESCALATED_TO_HUMAN", "BROKER_REPLIED", "BROKER_DEADLINE_PASSED",
        "FIELDS_CORRECTED", "CASE_REFRESHED", "RULES_CHANGED",
    }
)  # fmt: skip
ASKED = frozenset({"INFO_REQUESTED", "INFO_REQUESTED_AUTOMATICALLY"})
DECIDED = "REVIEW_COMPLETED"
LATE = "SLA_BREACHED"
ACTIONS = {"HUMAN_APPROVE": "approved", "HUMAN_REJECT": "rejected", "HUMAN_SEND_TO_SIU": "siu"}
TIMELINE = ENTERS | ASKED | {DECIDED, LATE}

APPROVED = frozenset(
    {"PENDING_SIGNATURE", "SIGNED", "PAYMENT_PENDING", "PAYMENT_BLOCKED", "PAID", "PREMIUM_PAID"}
)
REJECTED = frozenset({"REJECTED", "BLOCKED", "NOT_RENEWED"})
NOT_TAKEN = frozenset({"OFFER_DECLINED", "OFFER_EXPIRED"})  # el bróker no ha querido la póliza
SOON = timedelta(hours=1)
BY_WORDS = "Por sus palabras: "  # ver `rules/fitting.py`
MISSING = "Faltan datos: pedidos al bróker"


@dataclass(frozen=True)
class Item:
    """Lo que cuenta de un Expediente. Sin sus datos, que van cifrados."""

    id: str
    kind: str
    status: str
    route: str | None
    amount: float
    premium: float
    created_at: datetime
    closed_at: datetime | None = None
    queue: str | None = None
    sla_due_at: datetime | None = None
    assigned_to: str | None = None


@dataclass(frozen=True)
class Event:
    case_id: str
    name: str
    actor: str
    at: datetime
    details: dict[str, Any]


def automatic(item: Item) -> bool:
    return item.closed_at is not None and item.route != Route.HUMAN_REVIEW


def headline(reason: str, labels: Collection[str] = ()) -> str:
    """El motivo sin lo propio de cada Expediente: así se cuentan juntos y no sale ningún texto del documento.

    `labels` son los nombres de los campos. Lo que se dice de uno en concreto, sea poca confianza o que
    falta, se cuenta como que ese campo necesita revisión.
    """
    title, _, _ = reason.removeprefix(BY_WORDS).partition(":")
    if title in labels:
        return f"{title}: necesita revisión"
    text = re.sub(r"\([^)]*\)", "", title)
    text = re.sub(r"«[^»]*»|[+-]?\d[\d.,]*\s*(EUR|%)?", "… ", text)
    return " ".join(text.split()).rstrip(" .")


def queue_now(items: Iterable[Item], now: datetime) -> dict[str, float]:
    waiting = [i for i in items if i.status == "PENDING_REVIEW"]
    left = [i.sla_due_at - now for i in waiting if i.sla_due_at]
    return {
        "pending": len(waiting),
        "pending_amount": sum(i.amount for i in waiting),
        "overdue": sum(x <= timedelta(0) for x in left),
        "due_soon": sum(timedelta(0) < x <= SOON for x in left),
        "unassigned": sum(i.assigned_to is None for i in waiting),
        "waiting_broker": sum(i.status == "WAITING_BROKER" for i in items),
        "offers": sum(i.status == "OFFER_SENT" for i in items),
    }


def flow(items: Iterable[Item], since: datetime) -> dict[str, Any]:
    closed = [i for i in items if i.closed_at and i.closed_at >= since]
    alone = sum(automatic(i) for i in closed)
    return {
        "received": sum(i.created_at >= since for i in items),
        "closed": len(closed),
        "automatic": alone,
        "automatic_rate": alone / len(closed) if closed else None,
    }


def by_day(items: Iterable[Item], first: date, last: date, zone: ZoneInfo) -> list[dict[str, Any]]:
    """Un día por fila, también los que no tuvieron nada."""
    count: dict[date, Counter[str]] = defaultdict(Counter)
    for i in items:
        count[i.created_at.astimezone(zone).date()]["received"] += 1
        if i.closed_at:
            count[i.closed_at.astimezone(zone).date()]["automatic" if automatic(i) else "people"] += 1
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    return [
        {"day": d.isoformat(), **{k: count[d][k] for k in ("received", "automatic", "people")}} for d in days
    ]


def by_kind(items: Iterable[Item], since: datetime) -> list[dict[str, Any]]:
    rows: dict[str, Counter[str]] = defaultdict(Counter)
    money: dict[str, dict[str, float]] = defaultdict(lambda: {"amount": 0, "premium": 0})
    for i in items:
        row = rows[i.kind]
        row["pending"] += i.status == "PENDING_REVIEW"
        row["received"] += i.created_at >= since
        if not i.closed_at or i.closed_at < since:
            continue
        row["closed"] += 1
        row["automatic"] += automatic(i)
        row["approved"] += i.status in APPROVED
        row["rejected"] += i.status in REJECTED
        row["not_taken"] += i.status in NOT_TAKEN
        row["siu"] += i.status == "SIU"
        if i.status in APPROVED:
            money[i.kind]["amount"] += i.amount
            money[i.kind]["premium"] += i.premium
    keys = ("pending", "received", "closed", "automatic", "approved", "rejected", "not_taken", "siu")
    out = [{"kind": k, **{x: row[x] for x in keys}, **money[k]} for k, row in sorted(rows.items())]
    return [r for r in out if any(r[x] for x in keys)]


def reasons(events: Iterable[Event], since: datetime, labels: Collection[str] = ()) -> list[dict[str, Any]]:
    """Por qué llegan a una persona. Cada motivo cuenta una vez por Expediente, y uno puede tener varios."""
    found: dict[str, set[str]] = defaultdict(set)
    for e in events:
        if e.at < since:
            continue
        if e.name == "ESCALATED_TO_HUMAN":
            for reason in e.details.get("reasons", []):
                if title := headline(reason, labels):
                    found[title].add(e.case_id)
        elif e.name == "INFO_REQUESTED_AUTOMATICALLY":
            found[MISSING].add(e.case_id)
    order = sorted(found.items(), key=lambda x: (-len(x[1]), x[0]))
    return [{"reason": title, "cases": len(ids)} for title, ids in order]


def attention(events: Iterable[Event], since: datetime) -> dict[str, Any]:
    """Cuánto pasa un Expediente en la Cola humana hasta decidirse. Lo que se espera al bróker no cuenta."""
    history: dict[str, list[Event]] = defaultdict(list)
    for e in events:
        if e.name in TIMELINE:
            history[e.case_id].append(e)
    waits, late = [], 0
    for steps in history.values():
        entered, total, breached = None, timedelta(0), False
        for e in sorted(steps, key=lambda e: e.at):
            if e.name in ENTERS:
                entered = entered or e.at
            elif e.name == LATE:
                breached = True
            elif entered:  # sale: se ha decidido o se ha preguntado al bróker
                total, entered = total + (e.at - entered), None
            if e.name == DECIDED and e.at >= since:
                waits.append(total.total_seconds())
                late += breached
    return {
        "decided": len(waits),
        "median_seconds": median(waits) if waits else None,
        "on_time_rate": 1 - late / len(waits) if waits else None,
    }


def decisions(events: Iterable[Event], since: datetime) -> dict[str, Counter[str]]:
    """Lo que ha firmado cada persona."""
    out: dict[str, Counter[str]] = defaultdict(Counter)
    for e in events:
        if e.at >= since and e.name in ACTIONS:
            out[e.actor][ACTIONS[e.name]] += 1
    return out


def unsigned(items: Iterable[Item], events: Iterable[Event], since: datetime) -> int:
    """Expedientes que cerró una persona sin que conste quién: los del histórico de muestra."""
    known: Collection[str] = {e.case_id for e in events if e.name in ACTIONS}
    return sum(
        1 for i in items if i.closed_at and i.closed_at >= since and not automatic(i) and i.id not in known
    )


def fraud(events: Iterable[Event], since: datetime) -> dict[str, int]:
    """Semáforo de cada siniestro, según su última evaluación."""
    last: dict[str, str] = {}
    for e in sorted(events, key=lambda e: e.at):
        if e.name == "CLAIM_ASSESSED" and e.at >= since and e.details.get("fraud"):
            last[e.case_id] = e.details["fraud"]
    count = Counter(last.values())
    return {level: count[level] for level in ("GREEN", "AMBER", "RED")}
