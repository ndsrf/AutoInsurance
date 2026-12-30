"""Historial: qué fue automático, qué hizo una persona y qué hizo un tercero."""

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from aip import history
from aip.db import AuditEvent, Case, Notification

T0 = datetime(2026, 12, 1, 9, tzinfo=UTC)
UW = ["PROPERTY", "LIFE", "ENDORSEMENT"]
OPS = ["CLAIM", "PAYOUT", "PREMIUM"]


def at(minute: int) -> datetime:
    return T0 + timedelta(minutes=minute)


def case(id: str, kind: str, minute: int = 0, **kw) -> Case:
    defaults = {"channel": "EMAIL", "broker_id": "BRK-ATLAS", "data": {}, "seeded": False}
    return Case(id=id, kind=kind, created_at=at(minute), **(defaults | kw))


def audit(n: int, case_id: str, event: str, actor: str = "system", workflow: str | None = None, **details):
    return AuditEvent(
        id=n,
        case_id=case_id,
        workflow_id=workflow or case_id,
        actor=actor,
        event=event,
        details=details,
        at=at(n),
    )


def pas(id: str = "POL-1", **kw) -> dict:
    row = {"id": id, "status": "PENDING_SIGNATURE", "source_case": "SOL-1", "created_at": at(5).isoformat()}
    return row | {"signed_at": None, "premium_paid_at": None} | kw


def steps(result: dict) -> list[tuple]:
    return [(s["event"], s["mode"], s["actor"], s["after"]) for s in result["steps"]]


def test_every_workflow_event_is_classified():
    source = "".join(p.read_text() for p in (Path(history.__file__).parent / "workflows").glob("*.py"))
    states = {
        "PENDING_REVIEW", "PENDING_SIGNATURE", "PAYMENT_PENDING", "PAYMENT_BLOCKED", "IN_TRANSIT",
        "PREMIUM_PAID", "NOT_FOUND", "WAITING_BROKER", "NOT_RENEWED",
    }  # fmt: skip
    found = set(re.findall(r'"([A-Z]+(?:_[A-Z]+)+)"', source)) - states
    assert len(found) > 20
    assert found <= history.MANUAL | history.AUTOMATIC | history.EXTERNAL, (
        "Clasifica el evento nuevo en aip/history.py"
    )
    assert not history.MANUAL & history.AUTOMATIC
    assert not history.EXTERNAL & (history.MANUAL | history.AUTOMATIC)


def test_automatic_case_has_no_person():
    """La identidad de quien envió viaja con el workflow, pero no hizo los pasos."""
    result = history.timeline(
        [case("SOL-1", "PROPERTY")],
        [
            audit(
                1, "SOL-1", "CONFIG_PINNED", actor="ana.underwriter", agent="property-uw-agent", version="v1"
            ),
            audit(
                2, "SOL-1", "POLICY_SENT_TO_PAS", actor="ana.underwriter", policy_id="POL-1", automatic=True
            ),
        ],
        [],
        visible=UW,
    )
    assert steps(result) == [
        ("CASE_RECEIVED", "EXTERNAL", "BRK-ATLAS", None),
        ("CONFIG_PINNED", "AUTOMATIC", None, None),
        ("POLICY_SENT_TO_PAS", "AUTOMATIC", None, None),
    ]


def test_steps_after_a_decision_name_who_decided():
    result = history.timeline(
        [case("SOL-1", "PROPERTY")],
        [
            audit(1, "SOL-1", "ESCALATED_TO_HUMAN", reasons=["Confianza baja"]),
            audit(2, "SOL-1", "HUMAN_APPROVE", actor="ana.underwriter", justification="Visto", signatures=1),
            audit(3, "SOL-1", "SLA_BREACHED"),
            audit(4, "SOL-1", "HUMAN_APPROVE", actor="carlos.qa", justification="", signatures=2),
            audit(5, "SOL-1", "REVIEW_COMPLETED", actor="carlos.qa"),
            audit(6, "SOL-1", "POLICY_SENT_TO_PAS", actor="carlos.qa", policy_id="POL-1", automatic=False),
        ],
        [],
        visible=UW,
    )
    assert steps(result)[1:] == [
        ("ESCALATED_TO_HUMAN", "AUTOMATIC", None, None),
        ("HUMAN_APPROVE", "MANUAL", "ana.underwriter", None),
        ("SLA_BREACHED", "AUTOMATIC", None, None),
        ("HUMAN_APPROVE", "MANUAL", "carlos.qa", None),
        ("REVIEW_COMPLETED", "AUTOMATIC", None, "carlos.qa"),
        ("POLICY_SENT_TO_PAS", "AUTOMATIC", None, "carlos.qa"),
    ]
    assert [s["detail"] for s in result["steps"][1:3]] == ["Confianza baja", "Visto"]
    assert result["counts"] == {"AUTOMATIC": 4, "MANUAL": 2, "EXTERNAL": 1}


def test_claim_and_payout_share_one_history():
    """El final del pago se anota en los dos Expedientes y aquí aparece una vez."""
    pay = "payout-CLM-1"
    result = history.timeline(
        [case("CLM-1", "CLAIM"), case(pay, "PAYOUT", 3, channel="INTERNAL")],
        [
            audit(2, "CLM-1", "CLAIM_APPROVED", amount=350.0),
            audit(4, pay, "HUMAN_APPROVE", actor="david.finance1"),
            audit(5, pay, "PAYOUT_COMPLETED", transfer_id="TRX-1"),
            audit(6, "CLM-1", "PAYOUT_COMPLETED", workflow=pay, transfer_id="TRX-1"),
        ],
        [],
        visible=OPS,
    )
    assert [(s["event"], s["case_id"]) for s in result["steps"]] == [
        ("CASE_RECEIVED", "CLM-1"),
        ("CLAIM_APPROVED", "CLM-1"),
        ("PAYOUT_ORDERED", pay),
        ("HUMAN_APPROVE", pay),
        ("PAYOUT_COMPLETED", pay),
    ]


def test_policy_history_joins_cases_and_pas():
    result = history.timeline(
        [case("SOL-1", "PROPERTY"), case("PRI-1", "PREMIUM", 20)],
        [
            audit(4, "SOL-1", "POLICY_SENT_TO_PAS", policy_id="POL-1"),
            audit(21, "PRI-1", "PREMIUM_POSTED_TO_PAS", reference="POL-1", amount=3200.0),
        ],
        [],
        visible=UW + OPS,
        pas=[pas(status="PREMIUM_PAID", signed_at=at(10).isoformat(), premium_paid_at=at(21).isoformat())],
    )
    assert [s["event"] for s in result["steps"]] == [
        "CASE_RECEIVED",
        "POLICY_SENT_TO_PAS",
        "SIGNED",
        "CASE_RECEIVED",
        "PREMIUM_POSTED_TO_PAS",
    ]


def test_initial_portfolio_and_rejected_signature():
    row = pas(source_case=None, status="REJECTED", premium_paid_at=at(1).isoformat())
    result = history.timeline([], [], [], visible=UW, pas=[row])
    assert [(s["event"], s["mode"], s["at"] is None) for s in result["steps"]] == [
        ("PREMIUM_PAID", "EXTERNAL", False),
        ("POLICY_IMPORTED", "AUTOMATIC", False),
        ("SIGNATURE_REJECTED", "EXTERNAL", True),
    ]


def test_role_only_sees_its_cases():
    result = history.timeline(
        [case("SOL-1", "PROPERTY"), case("SUP-1", "ENDORSEMENT", 8), case("CLM-1", "CLAIM", 9)],
        [audit(10, "CLM-1", "HUMAN_REJECT", actor="laura.claims", justification="Daño excluido")],
        [],
        visible=OPS,
        pas=[
            pas(signed_at=at(6).isoformat()),
            pas("END-1", source_case="SUP-1", signed_at=at(9).isoformat()),
        ],
    )
    assert result["hidden_cases"] == 2
    assert [(s["event"], s["case_id"]) for s in result["steps"]] == [
        ("SIGNED", None),
        ("CASE_RECEIVED", "CLM-1"),
        ("HUMAN_REJECT", "CLM-1"),
    ]


def test_a_hidden_premium_case_is_not_shown_as_external():
    result = history.timeline(
        [case("PRI-1", "PREMIUM", 20)],
        [audit(21, "PRI-1", "PREMIUM_POSTED_TO_PAS", reference="POL-1", amount=1.0)],
        [],
        visible=UW,
        pas=[pas(source_case="SOL-1", premium_paid_at=at(21).isoformat())],
    )
    assert result["steps"] == [] and result["hidden_cases"] == 1


def test_shredded_case_keeps_steps_without_free_text():
    result = history.timeline(
        [case("SOL-1", "LIFE", data={"shredded": True})],
        [audit(1, "SOL-1", "HUMAN_REJECT", actor="ana.underwriter", justification="Diagnóstico de Pedro")],
        [],
        visible=UW,
    )
    assert result["steps"][1]["actor"] == "ana.underwriter"
    assert result["steps"][1]["detail"] == ""


def test_broker_notices_appear_once():
    def notice(key: str, subject: str) -> Notification:
        return Notification(idempotency_key=f"SOL-1:notify:{key}", case_id="SOL-1", subject=subject, at=at(3))

    result = history.timeline(
        [case("SOL-1", "PROPERTY")],
        [audit(2, "SOL-1", "INFO_REQUESTED", actor="ana.underwriter", text="Falta el catastro")],
        [
            notice("info-123", "SOL-1: necesitamos información"),
            notice("approved", "Solicitud SOL-1 aprobada"),
        ],
        visible=UW,
    )
    assert [(s["event"], s["detail"]) for s in result["steps"][1:]] == [
        ("INFO_REQUESTED", "Falta el catastro"),
        ("BROKER_NOTIFIED", "Solicitud SOL-1 aprobada"),
    ]


def test_reading_review_is_manual():
    result = history.timeline(
        [case("CLM-1", "CLAIM")],
        [
            audit(1, "CLM-1", "READING_REVIEWED", actor="laura.claims", wrong=["importe"], corrected=True),
            audit(2, "CLM-1", "READING_REVIEWED", actor="laura.claims", wrong=[], corrected=False),
        ],
        [],
        visible=OPS,
    )
    assert [(s["mode"], s["actor"], s["detail"]) for s in result["steps"][1:]] == [
        ("MANUAL", "laura.claims", "Mal leídos: importe"),
        ("MANUAL", "laura.claims", "Todo bien leído"),
    ]
