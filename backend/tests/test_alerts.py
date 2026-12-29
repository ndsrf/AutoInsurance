"""Alertas: cuándo se abren, cuándo se avisa y cuándo se callan."""

from datetime import UTC, datetime, timedelta
from unittest import mock

from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import select
from test_model_support import Database

from aip import alerting
from aip.db import Alert, AuditEvent, KillSwitch
from aip.rules.alerts import (
    ACKNOWLEDGED,
    CRITICAL,
    RESOLVED,
    Condition,
    Metrics,
    State,
    conditions,
    reconcile,
)

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)


def critical(count: int = 3) -> Condition:
    return Condition("proveedor:x", CRITICAL, "falla", count)


def test_override_rate_alerts_only_with_enough_reviews():
    assert not conditions(Metrics(reviews={"LIFE": (9, 9)}))
    assert not conditions(Metrics(reviews={"LIFE": (100, 12)}))
    assert [c.key for c in conditions(Metrics(reviews={"LIFE": (100, 13)}))] == ["desacuerdo:LIFE"]


def test_late_cases_are_one_alert_per_queue():
    (only,) = conditions(Metrics(overdue={"LIFE": 40}))
    assert (only.key, only.count) == ("sla:LIFE", 40)


@given(st.lists(st.tuples(st.integers(0, 50), st.integers(0, 90)), max_size=30))
def test_a_situation_that_does_not_worsen_is_not_notified_twice(steps):
    """Con la alerta ya vista, solo se vuelve a avisar si el recuento se duplica."""
    state, _ = reconcile(None, critical(), NOW)
    state = State(state.severity, ACKNOWLEDGED, state.count, state.notified_count, state.notified_at)
    now = NOW
    for count, minutes in steps:
        now += timedelta(minutes=minutes)
        told = state.notified_count
        state, notify = reconcile(state, critical(max(count % (2 * told), 1)), now)
        assert not notify


def test_reminder_escalation_and_flapping():
    state, notify = reconcile(None, critical(), NOW)
    assert notify
    assert not reconcile(state, critical(), NOW + 3 * HOUR)[1]
    assert reconcile(state, critical(), NOW + 4 * HOUR)[1]
    assert reconcile(state, critical(6), NOW + HOUR)[1]
    closed, notify = reconcile(state, None, NOW + HOUR)
    assert closed.status == RESOLVED and not notify
    assert reconcile(closed, critical(), NOW + HOUR + timedelta(minutes=5)) == (mock.ANY, False)
    assert reconcile(closed, critical(), NOW + 3 * HOUR)[1]


async def test_evaluate_opens_closes_and_audits():
    db = Database()
    db.seed(KillSwitch(agent_id="claims-agent", label="Siniestros", engaged=True))
    with mock.patch.object(alerting, "Session", db.session):
        assert await alerting.evaluate(NOW, check_chain=False) == ["kill-switch:claims-agent"]
        assert await alerting.evaluate(NOW + HOUR, check_chain=False) == []
        with db.session().s as s:
            s.get(KillSwitch, "claims-agent").engaged = False
            s.commit()
        assert await alerting.evaluate(NOW + 2 * HOUR, check_chain=False) == []
    (row,) = db.rows(select(Alert))
    assert (row.status, row.notifications) == (RESOLVED, 1)
    assert [e.event for e in db.rows(select(AuditEvent))] == ["ALERT"]
