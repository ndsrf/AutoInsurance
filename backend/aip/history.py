"""Historial: qué le pasó a una póliza o a un Expediente, y quién hizo cada paso.

Funciones puras sobre lo que ya guardan la auditoría, los avisos y el PAS. El actor de la
auditoría no basta para saber si un paso fue manual: la identidad viaja con el workflow, así
que un paso automático lleva el nombre de quien envió el documento o de quien decidió antes.
Lo que cuenta es el tipo de evento.
"""

import re
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from .db import AuditEvent, Case, Notification
from .money import euros


class Mode(StrEnum):
    AUTOMATIC = "AUTOMATIC"
    MANUAL = "MANUAL"
    EXTERNAL = "EXTERNAL"  # bróker, firmante o banco


MANUAL = frozenset(
    {
        "HUMAN_APPROVE", "HUMAN_REJECT", "HUMAN_SEND_TO_SIU", "INFO_REQUESTED", "FIELDS_CORRECTED",
        "QA_AGREE", "QA_DISAGREE", "MAIL_ASSIGNED", "READING_REVIEWED", "GOLDEN_CASE_SAVED",
        "CASE_REASSIGNED", "RULES_CHANGED", "OFFER_ANSWER_RECORDED", "QUESTION_ASKED",
    }
)  # fmt: skip
EXTERNAL = frozenset({"BROKER_REPLIED", "OFFER_ANSWERED"})
AUTOMATIC = frozenset(
    {
        "CONFIG_PINNED", "DATA_EXTRACTED", "RISK_ASSESSED", "ENDORSEMENT_ASSESSED", "CLAIM_ASSESSED",
        "ESCALATED_TO_HUMAN", "SLA_BREACHED", "CASE_REFRESHED", "REVIEW_COMPLETED", "POLICY_SENT_TO_PAS",
        "ENDORSEMENT_SENT_TO_PAS", "APPLICATION_REJECTED", "ENDORSEMENT_REJECTED", "CLAIM_APPROVED",
        "CLAIM_REJECTED", "REFERRED_TO_SIU", "PAYOUT_VALIDATED", "PAYOUT_BLOCKED", "PAYOUT_REJECTED",
        "TRANSFER_SETTLED", "PAYOUT_COMPLETED", "PREMIUM_LOCATED", "FUNDS_IN_TRANSIT", "BANK_CHECKED",
        "PREMIUM_POSTED_TO_PAS", "RECONCILIATION_REJECTED", "INFO_REQUESTED_AUTOMATICALLY",
        "BROKER_DEADLINE_PASSED", "MAIL_MATCHED", "ACTIVITY_RESEARCHED",
        "OFFER_SENT", "OFFER_ACCEPTED", "OFFER_DECLINED", "OFFER_EXPIRED", "OFFER_WITHDRAWN",
        "RENEWAL_ASSESSED", "RENEWAL_SENT_TO_PAS", "POLICY_NOT_RENEWED",
    }
)  # fmt: skip

# Cómo se llama cada paso en español, igual que en el portal (`frontend/lib/format.ts`).
LABELS = {
    "CASE_RECEIVED": "Documento recibido del bróker",
    "PAYOUT_ORDERED": "Orden de pago creada desde el siniestro",
    "BROKER_NOTIFIED": "Aviso enviado al bróker",
    "RENEWAL_OPENED": "Vencimiento detectado",
    "RENEWAL_ASSESSED": "Renovación evaluada",
    "RENEWAL_SENT_TO_PAS": "Renovación volcada al PAS",
    "RENEWAL_IN_FORCE": "Renovación en vigor",
    "POLICY_NOT_RENEWED": "La póliza no se renueva",
    "CONFIG_PINNED": "Versión de configuración fijada",
    "DATA_EXTRACTED": "Datos extraídos",
    "ACTIVITY_RESEARCHED": "Actividad investigada por el agente",
    "RISK_ASSESSED": "Riesgo evaluado",
    "ENDORSEMENT_ASSESSED": "Suplemento evaluado",
    "CLAIM_ASSESSED": "Siniestro evaluado",
    "ESCALATED_TO_HUMAN": "Escalado a una persona",
    "SLA_BREACHED": "SLA vencido",
    "HUMAN_APPROVE": "Firma registrada",
    "HUMAN_REJECT": "Rechazo registrado",
    "HUMAN_SEND_TO_SIU": "Derivación a SIU",
    "INFO_REQUESTED": "Información solicitada al bróker",
    "INFO_REQUESTED_AUTOMATICALLY": "Datos que faltan, pedidos al bróker",
    "BROKER_REPLIED": "Respuesta del bróker",
    "MAIL_MATCHED": "Correo sin referencia, unido por sus datos",
    "MAIL_ASSIGNED": "Correo asignado por una persona",
    "BROKER_DEADLINE_PASSED": "El bróker no ha contestado en plazo",
    "FIELDS_CORRECTED": "Datos corregidos y recalculados",
    "CASE_REFRESHED": "Datos actualizados",
    "CASE_REASSIGNED": "Reasignado a otra persona",
    "REVIEW_COMPLETED": "Revisión terminada",
    "POLICY_SENT_TO_PAS": "Póliza volcada al PAS",
    "ENDORSEMENT_SENT_TO_PAS": "Suplemento volcado al PAS",
    "APPLICATION_REJECTED": "Solicitud rechazada",
    "ENDORSEMENT_REJECTED": "Suplemento rechazado",
    "CLAIM_APPROVED": "Siniestro aprobado",
    "CLAIM_REJECTED": "Siniestro rechazado",
    "REFERRED_TO_SIU": "Derivado a SIU",
    "PAYOUT_VALIDATED": "Controles de pago pasados",
    "PAYOUT_BLOCKED": "Pago bloqueado",
    "PAYOUT_REJECTED": "Pago rechazado",
    "TRANSFER_SETTLED": "Transferencia liquidada",
    "PAYOUT_COMPLETED": "Pago completado",
    "PREMIUM_LOCATED": "Prima localizada en el PAS",
    "FUNDS_IN_TRANSIT": "Esperando los fondos",
    "BANK_CHECKED": "Banco consultado",
    "PREMIUM_POSTED_TO_PAS": "Cobro registrado en el PAS",
    "RECONCILIATION_REJECTED": "Conciliación rechazada",
    "READING_REVIEWED": "Lectura revisada",
    "QA_AGREE": "QA: conforme",
    "QA_DISAGREE": "QA: discrepancia",
    "RULES_CHANGED": "Expediente pasado a otra versión de reglas",
    "QUESTION_ASKED": "Pregunta a la IA",
}
ROUTES = {
    "AUTO_APPROVE": "aprobar sin intervención",
    "AUTO_REJECT": "rechazar sin intervención",
    "HUMAN_REVIEW": "revisión humana",
    "SIU": "derivar a SIU",
}
RENEWAL = {"RENEW": "renovar", "CHANGE": "renovar con otras condiciones", "LAPSE": "no renovar"}
FRAUD = {"GREEN": "verde", "AMBER": "ámbar", "RED": "rojo"}
BANK = {"CONFIRMED": "cobro confirmado", "IN_TRANSIT": "en tránsito", "NOT_FOUND": "sin localizar"}


ANSWERS = {
    "ACCEPTED": "El bróker acepta",
    "DECLINED": "El bróker rechaza",
    "WITHDRAWN": "La aseguradora la retira",
}


def describe(details: dict[str, Any]) -> str:
    """Los detalles de la auditoría en una frase. Lo que no se reconoce se omite."""
    d = details
    parts = [*d.get("reasons", []), *d.get("blockers", []), *d.get("warnings", [])]
    parts += [d[k] for k in ("reason", "justification", "text", "comment") if d.get(k)]
    if d.get("offer"):
        parts.insert(0, f"Oferta {d['offer']}")
    if d.get("answer") in ANSWERS:
        parts.append(ANSWERS[d["answer"]])
    if d.get("outcome"):
        parts.append(d["outcome"])
    if d.get("from") and d.get("to"):
        parts.append(f"De la versión {d['from']} a la {d['to']}")
    if "assigned_to" in d:
        parts.append(
            f"Asignado a {d['assigned_to']}" if d["assigned_to"] else "Sin asignar: nadie disponible"
        )
    for r in d.get("decided_by_rules", []):
        owner = (r["responsible"] or {}).get("name", "sin responsable")
        parts.append(f"Lo deciden las reglas {r['rules']} {r['version']}, responsable: {owner}")
    if d.get("agent"):
        rules = f", reglas {d['rules_version']}" if d.get("rules_version") else ""
        parts.append(f"{d['agent']} {d['version']}{rules}")
    if "lookups" in d:
        parts.append(f"Consultas: {', '.join(d['lookups']) or 'ninguna'}")
    if d.get("proposal") in RENEWAL:
        parts.append(f"Propuesta: {RENEWAL[d['proposal']]}")
    if d.get("route"):
        parts.append(f"Resultado: {ROUTES.get(d['route'], d['route'])}")
    if d.get("correct_route"):
        parts.append(f"Decisión correcta: {ROUTES.get(d['correct_route'], d['correct_route'])}")
    if d.get("premium") is not None:
        parts.append(f"Prima: {euros(d['premium'])}")
    if d.get("deductible") is not None:
        parts.append(f"Franquicia: {euros(d['deductible'])}")
    if d.get("premium_delta") is not None:
        parts.append(f"Variación de prima: {euros(d['premium_delta'], signed=True)}")
    if d.get("amount") is not None:
        parts.append(f"Importe: {euros(d['amount'])}")
    if d.get("fraud") in FRAUD:
        parts.append(f"Semáforo de fraude: {FRAUD[d['fraud']]}")
    if d.get("bank") in BANK:
        parts.append(f"Banco: {BANK[d['bank']]}")
    if d.get("fields"):
        parts.append(f"Campos: {', '.join(d['fields'])}")
    if "wrong" in d:
        parts.append(f"Mal leídos: {', '.join(d['wrong'])}" if d["wrong"] else "Todo bien leído")
    parts += [
        d[k] for k in ("policy_id", "endorsement_id", "renewal_id", "reference", "transfer_id") if d.get(k)
    ]
    if d.get("replayed"):
        parts.append("El banco reconoció el reintento y no volvió a pagar")
    return ". ".join(str(p).rstrip(".") for p in parts)


def _step(
    at: datetime | None,
    event: str,
    mode: Mode,
    *,
    case: Case | None = None,
    actor: str | None = None,
    detail: str = "",
    reference: str | None = None,
) -> dict[str, Any]:
    return {
        "at": at,
        "event": event,
        "mode": mode,
        "actor": actor,
        "after": None,
        "detail": detail,
        "case_id": case.id if case else None,
        "kind": case.kind if case else None,
        "reference": reference,
    }


def _mode(event: str) -> Mode:
    if event in EXTERNAL:
        return Mode.EXTERNAL
    return Mode.MANUAL if event in MANUAL else Mode.AUTOMATIC


def _case_steps(case: Case, events: list[AuditEvent], notices: list[Notification]) -> list[dict[str, Any]]:
    data = case.data or {}
    # Tras un Crypto-shredding no se muestran textos libres, que pueden llevar datos personales.
    readable = not data.get("shredded")
    if case.kind == "PAYOUT":
        first = _step(case.created_at, "PAYOUT_ORDERED", Mode.AUTOMATIC, case=case)
    elif case.kind == "RENEWAL":
        first = _step(case.created_at, "RENEWAL_OPENED", Mode.AUTOMATIC, case=case)
    else:
        first = _step(
            case.created_at,
            "CASE_RECEIVED",
            Mode.EXTERNAL,
            case=case,
            actor=case.broker_id,
            detail=case.channel,
        )
    later = [
        _step(
            e.at,
            e.event,
            _mode(e.event),
            case=case,
            actor=case.broker_id if e.event in EXTERNAL else e.actor if e.event in MANUAL else None,
            detail=describe(e.details or {}) if readable else "",
        )
        for e in sorted(events, key=lambda e: e.id)
        # El pago anota su final también en el siniestro: es el mismo hecho.
        if e.workflow_id in (None, case.id)
    ]
    later += [
        _step(n.at, "BROKER_NOTIFIED", Mode.AUTOMATIC, case=case, detail=n.subject)
        for n in notices
        # La petición de información y la Oferta ya figuran como un paso propio.
        if not re.search(r":notify:(info|offer)-", n.idempotency_key)
    ]
    later.sort(key=lambda s: s["at"])
    decider = after = None
    for step in later:
        if step["event"].startswith("HUMAN_"):
            decider = step["actor"]
        elif step["event"] == "REVIEW_COMPLETED":
            after = decider
        if step["mode"] == Mode.AUTOMATIC:
            step["after"] = after
    return [first, *later]


def _pas_steps(row: dict[str, Any], posted: bool, case: Case | None) -> list[dict[str, Any]]:
    """Lo que solo sabe el PAS: alta de la cartera inicial, firma externa y cobros sin Expediente."""

    def step(at: str | None, event: str, mode: Mode = Mode.EXTERNAL) -> dict[str, Any]:
        when = datetime.fromisoformat(at) if at else None
        return _step(when, event, mode, case=case, reference=row["id"])

    out = []
    if not row["source_case"]:
        out.append(step(row["created_at"], "POLICY_IMPORTED", Mode.AUTOMATIC))
    if row["signed_at"]:
        out.append(step(row["signed_at"], "SIGNED"))
    if row["status"] == "REJECTED":
        out.append(step(None, "SIGNATURE_REJECTED"))  # el PAS no guarda cuándo
    if row.get("applied_at"):
        out.append(step(row["applied_at"], "RENEWAL_IN_FORCE", Mode.AUTOMATIC))
    if row["premium_paid_at"] and not posted:
        out.append(step(row["premium_paid_at"], "PREMIUM_PAID"))
    return out


def timeline(
    cases: Iterable[Case],
    events: Iterable[AuditEvent],
    notices: Iterable[Notification],
    *,
    visible: Iterable[str],
    pas: Iterable[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Pasos en orden, de los Expedientes cuyo tipo puede ver el rol. Cuenta los que oculta."""
    kinds = set(visible)
    by_id = {c.id: c for c in cases if not c.seeded}
    events, notices = list(events), list(notices)
    posted = {(e.details or {}).get("reference") for e in events if e.event == "PREMIUM_POSTED_TO_PAS"}
    steps: list[dict[str, Any]] = []
    for case in by_id.values():
        if case.kind in kinds:
            steps += _case_steps(
                case,
                [e for e in events if e.case_id == case.id],
                [n for n in notices if n.case_id == case.id],
            )
    for row in pas:
        source = by_id.get(row["source_case"] or "")
        if row["id"].startswith(("END-", "RNV-")) and source and source.kind not in kinds:
            continue
        steps += _pas_steps(row, row["id"] in posted, source if source and source.kind in kinds else None)
    # Sin fecha, al final: solo ocurre con una firma rechazada, que cierra la póliza.
    last = datetime.max.replace(tzinfo=UTC)
    steps.sort(key=lambda s: s["at"] or last)
    counts = Counter(s["mode"] for s in steps)
    return {
        "steps": [s | {"at": s["at"].isoformat() if s["at"] else None} for s in steps],
        "counts": {m.value: counts[m] for m in Mode},
        "hidden_cases": sum(c.kind not in kinds for c in by_id.values()),
    }
