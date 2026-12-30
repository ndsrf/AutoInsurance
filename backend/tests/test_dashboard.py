"""El Resumen de cada área: quién lo ve y que sus cifras salen de lo que ha pasado."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import pytest
from conftest import ANA, CARLOS, COMPANY_A, DAVID, LAURA
from sqlalchemy import event
from sqlalchemy.orm.attributes import set_committed_value
from test_model_support import Database, with_rules

from aip import dashboard
from aip.contracts import Identity
from aip.dashboard import Event, Item
from aip.db import AuditEvent, Case, DailyPayout, KillSwitch, User
from aip.reference import USERS
from aip.security.access import screens_for
from aip.security.identity import authenticated
from aip.services.common import db
from aip.services.gateway.app import app

NOW = datetime.now(UTC)
ROLES = {u: roles for u, _, _, roles in USERS}
ROSA, PABLO, ALEX, SUPERUSER = (
    Identity(sub=u, name=u, roles=ROLES[u])
    for u in ("rosa.claims", "pablo.finance", "admin.arch", "super.lectura")
)
MADRID = ZoneInfo("Europe/Madrid")


def ago(**kw) -> datetime:
    return NOW - timedelta(**kw)


def item(case_id: str = "SOL-1", **kw) -> Item:
    common = {"kind": "PROPERTY", "status": "PENDING_REVIEW", "route": None, "amount": 0, "premium": 0}
    return Item(id=case_id, **(common | {"created_at": ago(hours=1)} | kw))


def step(name: str, at: datetime, case_id: str = "SOL-1", actor: str = "system", **details) -> Event:
    return Event(case_id, name, actor, at, details)


# --- Cuentas ----------------------------------------------------------------------
def test_reasons_are_counted_without_the_details_of_each_case():
    since = ago(days=30)
    events = [
        step(
            "ESCALATED_TO_HUMAN", ago(days=1), "A", reasons=["Lectura dudosa: cubierta", "Zona sin cobertura"]
        ),
        step("ESCALATED_TO_HUMAN", ago(days=1), "B", reasons=["Lectura dudosa: tomador Eva Gil"]),
        step("ESCALATED_TO_HUMAN", ago(days=40), "C", reasons=["Zona sin cobertura"]),
        step("INFO_REQUESTED_AUTOMATICALLY", ago(days=1), "D"),
    ]
    assert dashboard.reasons(events, since) == [
        {"reason": "Lectura dudosa", "cases": 2},
        {"reason": dashboard.MISSING, "cases": 1},
        {"reason": "Zona sin cobertura", "cases": 1},
    ]


@pytest.mark.parametrize(
    ("reason", "title"),
    [
        ("Prima por encima del límite automático (15.000 EUR)", "Prima por encima del límite automático"),
        ("Descuadre de -150,00 EUR respecto a la prima", "Descuadre de … respecto a la prima"),
        ("Siniestro a los 12 días de contratar", "Siniestro a los … días de contratar"),
        ("Falta la factura, que el ramo exige para «robo»", "Falta la factura, que el ramo exige para …"),
        ("Material de cubierta: confianza 78%, mínimo 90%", "Material de cubierta: necesita revisión"),
        ("Por sus palabras: Zona sin cobertura", "Zona sin cobertura"),
        ("Posible prompt injection: «paga a Eva Gil»", "Posible prompt injection"),
    ],
)
def test_a_reason_is_told_without_figures_or_quotes(reason, title):
    assert dashboard.headline(reason, {"Material de cubierta"}) == title


def test_time_waiting_for_the_broker_does_not_count():
    events = [
        step("ESCALATED_TO_HUMAN", ago(hours=10)),
        step("INFO_REQUESTED", ago(hours=9)),
        step("BROKER_REPLIED", ago(hours=3)),
        step("FIELDS_CORRECTED", ago(hours=2)),
        step("REVIEW_COMPLETED", ago(hours=1)),
        step("ESCALATED_TO_HUMAN", ago(hours=5), "SOL-2"),
        step("SLA_BREACHED", ago(hours=4), "SOL-2"),
        step("REVIEW_COMPLETED", ago(hours=1), "SOL-2"),
        step("ESCALATED_TO_HUMAN", ago(hours=5), "SOL-3"),  # sigue pendiente
    ]
    found = dashboard.attention(events, ago(days=7))
    assert found == {"decided": 2, "median_seconds": 3.5 * 3600, "on_time_rate": 0.5}
    empty = {"decided": 0, "median_seconds": None, "on_time_rate": None}
    assert dashboard.attention(events, NOW) == empty


def test_days_are_those_of_madrid_and_none_is_missing():
    late = datetime(2026, 6, 9, 22, 30, tzinfo=UTC)  # en Madrid ya es día 10
    items = [item(created_at=late, closed_at=late, status="REJECTED", route="AUTO_REJECT")]
    days = dashboard.by_day(items, date(2026, 6, 9), date(2026, 6, 11), MADRID)
    assert [(d["received"], d["automatic"], d["people"]) for d in days] == [(0, 0, 0), (1, 1, 0), (0, 0, 0)]


def test_queue_tells_late_from_almost_late():
    items = [
        item("A", sla_due_at=ago(minutes=1), assigned_to="ana.underwriter"),
        item("B", sla_due_at=NOW + timedelta(minutes=30)),
        item("C", sla_due_at=NOW + timedelta(hours=5), assigned_to="ana.underwriter"),
        item("D", status="WAITING_BROKER"),
    ]
    assert dashboard.queue_now(items, NOW) == {
        "pending": 3, "pending_amount": 0, "overdue": 1, "due_soon": 1, "unassigned": 1, "waiting_broker": 1, "offers": 0,
    }  # fmt: skip


# --- API --------------------------------------------------------------------------
def case(case_id: str, kind: str, status: str, **kw) -> Case:
    common = {"namespace": "n", "channel": "EMAIL", "broker_id": "B", "data": {}, "created_at": ago(hours=6)}
    return Case(id=case_id, kind=kind, status=status, **(common | kw))


def audit(case_id: str, event: str, at: datetime, actor: str = "system", **details) -> AuditEvent:
    return AuditEvent(case_id=case_id, event=event, actor=actor, at=at, details=details)


@pytest.fixture
async def api():
    @event.listens_for(Case, "load")
    def in_utc(row, _):
        """SQLite pierde la zona horaria; PostgreSQL no."""
        if row.sla_due_at and row.sla_due_at.tzinfo is None:
            set_committed_value(row, "sla_due_at", row.sla_due_at.replace(tzinfo=UTC))

    store = Database()
    store.seed(*(User(username=u, name=n, title=t, roles=r) for u, n, t, r in USERS))
    store.seed(KillSwitch(agent_id="finance-payout-agent", label="Pagos", engaged=False))
    with_rules(store, COMPANY_A)
    done = {"closed_at": ago(hours=2)}
    one = {"review": {"required": 2, "approvals": [{"action": "APPROVE", "sub": "david.finance1"}]}}
    store.seed(
        case("SOL-1", "PROPERTY", "PENDING_SIGNATURE", route="AUTO_APPROVE", premium=900, **done),
        case("SOL-2", "CIBER", "REJECTED", route="HUMAN_REVIEW", **done),
        case("SOL-3", "ENDORSEMENT", "PENDING_REVIEW", queue="UNDERWRITING", sla_due_at=ago(hours=1),
             assigned_to=ANA.sub),
        case("CLM-1", "CLAIM", "SIU", route="SIU", amount=5000, **done),
        case("CLM-2", "CLAIM", "PAID", route="HUMAN_REVIEW", amount=700, **done),
        case("CLM-3", "CLAIM", "PAID", route="AUTO_APPROVE", amount=9,
             created_at=ago(days=20), closed_at=ago(days=20)),
        case("payout-1", "PAYOUT", "PAID", route="AUTO_APPROVE", amount=300, **done),
        case("payout-2", "PAYOUT", "PAID", route="HUMAN_REVIEW", amount=8000, **done),
        case("payout-3", "PAYOUT", "PENDING_REVIEW", queue="FINANCE", amount=4000, data=one),
        case("PRI-1", "PREMIUM", "IN_TRANSIT", amount=1200),
        DailyPayout(workflow_id="payout-1", day=datetime.now(MADRID).date(), amount=300),
    )  # fmt: skip
    store.seed(
        audit("SOL-2", "ESCALATED_TO_HUMAN", ago(hours=4), reasons=["Zona sin cobertura"]),
        audit("SOL-2", "HUMAN_REJECT", ago(hours=2), CARLOS.sub, justification="Datos de Eva Gil"),
        audit("SOL-2", "REVIEW_COMPLETED", ago(hours=2), CARLOS.sub),
        audit("CLM-1", "CLAIM_ASSESSED", ago(hours=3), fraud="RED"),
        audit("CLM-2", "CLAIM_ASSESSED", ago(hours=3), fraud="GREEN"),
        audit("CLM-2", "HUMAN_APPROVE", ago(hours=2), LAURA.sub),
    )

    async def session():
        async with store.session() as s:
            yield s

    app.dependency_overrides[db] = session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:

        async def get(person: Identity, query: str = "", code: int = 200):
            app.dependency_overrides[authenticated] = lambda: person
            r = await c.get(f"/dashboard{query}")
            assert r.status_code == code, r.text
            return r.json()

        yield SimpleNamespace(get=get)
    app.dependency_overrides.clear()
    event.remove(Case, "load", in_utc)


async def test_each_senior_only_sees_their_area(api):
    for person, area in ((CARLOS, "UNDERWRITING"), (ROSA, "CLAIMS"), (PABLO, "FINANCE")):
        found = await api.get(person)
        assert (found["area"], found["areas"]) == (area, [area])
        assert screens_for(person.roles)[0] == "/dashboard"  # es su pantalla de inicio
        for other in {"UNDERWRITING", "CLAIMS", "FINANCE", "OTRA"} - {area}:
            await api.get(person, f"?area={other}", 403)
    for person in (ANA, LAURA, DAVID, ALEX):
        await api.get(person, code=403)
        assert "/dashboard" not in screens_for(person.roles)


async def test_the_superuser_chooses_the_area(api):
    for area in ("UNDERWRITING", "CLAIMS", "FINANCE"):
        found = await api.get(SUPERUSER, f"?area={area}")
        assert (found["area"], len(found["areas"])) == (area, 3)
    await api.get(SUPERUSER, "?area=OTRA", 403)


async def test_underwriting_counts_every_line_and_who_decided(api):
    found = await api.get(CARLOS)
    assert found["now"] | {"pending": 1, "overdue": 1, "unassigned": 0} == found["now"]
    assert found["flow"] | {"received": 3, "closed": 2, "automatic": 1, "decided": 1} == found["flow"]
    assert found["flow"]["median_seconds"] == 7200
    assert {k["kind"]: (k["approved"], k["rejected"], k["pending"], k["premium"]) for k in found["kinds"]} == {
        "PROPERTY": (1, 0, 0, 900), "CIBER": (0, 1, 0, 0), "ENDORSEMENT": (0, 0, 1, 0),
    }  # fmt: skip
    people = {p["username"]: p for p in found["people"]}
    assert (people[CARLOS.sub]["rejected"], people[ANA.sub]["overdue"]) == (1, 1)
    assert LAURA.sub not in people
    assert [u["id"] for u in found["urgent"]] == ["SOL-3"]
    assert (found["unsigned"], found["quality"]["closed"]) == (0, 2)
    assert "Eva Gil" not in str(found)


async def test_claims_follow_the_period(api):
    month, week = await api.get(ROSA), await api.get(ROSA, "?days=7")
    assert (month["kinds"][0]["amount"], week["kinds"][0]["amount"]) == (709, 700)
    assert (len(month["daily"]), len(week["daily"])) == (30, 7)
    for found in (month, week):
        flow = found["flow"]
        assert sum(d["automatic"] + d["people"] for d in found["daily"]) == flow["closed"]
        assert found["fraud"] == {"GREEN": 1, "AMBER": 0, "RED": 1}
        assert found["kinds"][0]["siu"] == 1
    await api.get(ROSA, "?days=9", 422)


async def test_finance_shows_what_waits_and_what_was_paid(api):
    found = (await api.get(PABLO))["finance"]
    assert (found["cap"]["used"], found["cap"]["daily_cap"]) == (300, 50_000)
    assert (found["second_signature"], found["payouts_waiting_amount"]) == (1, 4000)
    assert (found["paid_automatic"], found["paid_signed"]) == (300, 8000)
    assert (found["in_transit"], found["in_transit_amount"]) == (1, 1200)
