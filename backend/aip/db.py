"""Modelo relacional. Un esquema PostgreSQL por sistema."""

import hashlib
import json
from collections.abc import Awaitable, Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    DateTime,
    FetchedValue,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from . import config
from .security.at_rest import EncryptedJson

SCHEMAS = ["core", "pas", "bank", "fraud", "kms", "interop"]

engine = create_async_engine(
    config.DATABASE_URL, pool_size=config.DB_POOL_SIZE, max_overflow=0, pool_pre_ping=True
)
Session = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    type_annotation_map = {
        dict[str, Any]: JSONB,
        list[str]: JSONB,
        list[dict[str, Any]]: JSONB,
        datetime: DateTime(timezone=True),
        Decimal: Numeric(14, 2),
    }


def created() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


# --- core -------------------------------------------------------------------
class Broker(Base):
    __tablename__ = "brokers"
    __table_args__ = {"schema": "core"}
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    email_domain: Mapped[str] = mapped_column(unique=True)
    authorized: Mapped[bool] = mapped_column(default=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = {"schema": "core"}
    username: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    title: Mapped[str]
    roles: Mapped[list[str]]
    available: Mapped[bool] = mapped_column(default=True)  # entra en el reparto
    deleted_at: Mapped[datetime | None]  # la fila se queda: la auditoría y los Expedientes la nombran


class AuthorityLimit(Base):
    """Autorización de una persona en un área: un ramo, siniestros, pagos o primas. Sin fila, o con 0, no puede hacer nada en él."""

    __tablename__ = "authority_limits"
    __table_args__ = {"schema": "core"}
    username: Mapped[str] = mapped_column(ForeignKey("core.users.username"), primary_key=True)
    area: Mapped[str] = mapped_column(primary_key=True)
    amount: Mapped[Decimal]
    changed_by: Mapped[str]
    changed_at: Mapped[datetime] = created()


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = {"schema": "core"}
    ref: Mapped[str] = mapped_column(primary_key=True)
    display_name: Mapped[str]
    created_at: Mapped[datetime] = created()
    shredded_at: Mapped[datetime | None]
    shredded_by: Mapped[str | None]


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = {"schema": "core"}
    id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(index=True)
    namespace: Mapped[str]
    channel: Mapped[str]
    broker_id: Mapped[str]
    broker_reference: Mapped[str | None]  # cómo lo llama el bróker, si lo dice
    customer_ref: Mapped[str | None] = mapped_column(index=True)
    title: Mapped[str] = mapped_column(default="")
    status: Mapped[str] = mapped_column(default="RECEIVED", index=True)
    queue: Mapped[str | None] = mapped_column(index=True)
    assigned_to: Mapped[str | None] = mapped_column(index=True)  # Responsable, en suscripción
    route: Mapped[str | None]
    policy_id: Mapped[str | None] = mapped_column(index=True)
    amount: Mapped[Decimal | None]
    premium: Mapped[Decimal | None]
    config_version: Mapped[str | None]
    workflow_version: Mapped[int | None]  # ver `workflow_versions.of_case`
    rules_version: Mapped[str | None]  # la que tiene fijada; nula en los anteriores a los paquetes
    qa_sampled: Mapped[bool] = mapped_column(default=False)
    document: Mapped[dict[str, Any] | None]
    data: Mapped[dict[str, Any]] = mapped_column(EncryptedJson, default=dict)
    sla_due_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
    closed_at: Mapped[datetime | None]
    archived_at: Mapped[datetime | None]
    seeded: Mapped[bool] = mapped_column(default=False)


class CaseSequence(Base):
    """Numeración de expedientes."""

    __tablename__ = "case_sequence"
    __table_args__ = {"schema": "core"}
    id: Mapped[int] = mapped_column(Identity(start=8800), primary_key=True)
    created_at: Mapped[datetime] = created()


class AuditEvent(Base):
    __tablename__ = "audit_log"
    __table_args__ = {"schema": "core"}
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[str | None] = mapped_column(index=True)
    workflow_id: Mapped[str | None]
    actor: Mapped[str]
    event: Mapped[str]
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)
    dedupe_key: Mapped[str | None] = mapped_column(unique=True)
    at: Mapped[datetime] = created()
    # Los rellena PostgreSQL al insertar (migración 0006): orden y hash encadenado.
    chain_seq: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    hash: Mapped[str | None]


class ArchiveMark(Base):
    """Hasta dónde ha llegado el archivo WORM."""

    __tablename__ = "archive_marks"
    __table_args__ = {"schema": "core"}
    name: Mapped[str] = mapped_column(primary_key=True)
    position: Mapped[int]


class AgentVersion(Base):
    __tablename__ = "agent_versions"
    __table_args__ = {"schema": "core"}
    agent_id: Mapped[str] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(primary_key=True)
    number: Mapped[int]
    status: Mapped[str]  # draft | shadow | active | retired
    provider: Mapped[str]
    model: Mapped[str]
    fallback_provider: Mapped[str | None]
    fallback_model: Mapped[str | None]
    prompt_version: Mapped[str]
    prompt_template: Mapped[str] = mapped_column(Text)
    tool_allowlist: Mapped[list[str]]
    thresholds: Mapped[dict[str, Any]]
    notes: Mapped[str] = mapped_column(default="")
    created_by: Mapped[str]
    created_at: Mapped[datetime] = created()
    evaluation: Mapped[dict[str, Any] | None]
    approved_by: Mapped[str | None]
    approved_at: Mapped[datetime | None]
    responsible: Mapped[str | None]  # responde de lo que esta versión decide sin intervención


class ProductVersion(Base):
    __tablename__ = "product_versions"
    __table_args__ = {"schema": "core"}
    lob: Mapped[str] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(primary_key=True)
    number: Mapped[int]
    status: Mapped[str]  # draft | active | retired
    terms: Mapped[dict[str, Any]]
    notes: Mapped[str] = mapped_column(default="")
    created_by: Mapped[str]
    created_at: Mapped[datetime] = created()
    evaluation: Mapped[dict[str, Any] | None]
    approved_by: Mapped[str | None]
    approved_at: Mapped[datetime | None]
    responsible: Mapped[str | None]  # responde de lo que esta versión decide sin intervención


class RuleVersion(Base):
    """Versión del paquete de reglas de la Compañía. El estado sale de las fechas: ver `rulebook_store`."""

    __tablename__ = "rule_versions"
    __table_args__ = {"schema": "core"}
    version: Mapped[str] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(unique=True)
    company: Mapped[str]
    content: Mapped[dict[str, Any]]
    digest: Mapped[str]
    notes: Mapped[str] = mapped_column(default="")
    origin: Mapped[dict[str, Any]]  # de dónde sale: portal, ficheros, manual o vuelta a otra versión
    created_by: Mapped[str]
    created_at: Mapped[datetime] = created()
    evaluation: Mapped[dict[str, Any] | None]
    approvals: Mapped[list[dict[str, Any]]] = mapped_column(default=list)  # quién aprueba qué secciones
    approved_at: Mapped[datetime | None]  # con todas las aprobaciones
    effective_at: Mapped[datetime | None]
    # Sección -> quien responde de lo que sus reglas deciden sin intervención: su último aprobador.
    responsibles: Mapped[dict[str, Any]] = mapped_column(default=dict)


class KillSwitch(Base):
    __tablename__ = "kill_switches"
    __table_args__ = {"schema": "core"}
    agent_id: Mapped[str] = mapped_column(primary_key=True)
    label: Mapped[str]
    engaged: Mapped[bool] = mapped_column(default=False)
    changed_by: Mapped[str | None]
    changed_at: Mapped[datetime] = created()


class LlmCall(Base):
    __tablename__ = "llm_calls"
    __table_args__ = {"schema": "core"}
    id: Mapped[int] = mapped_column(primary_key=True)
    workflow_id: Mapped[str] = mapped_column(index=True)
    agent_id: Mapped[str]
    config_version: Mapped[str]
    prompt_version: Mapped[str]
    provider: Mapped[str]
    model: Mapped[str]
    document_sha256: Mapped[str | None]
    tokens_in: Mapped[int]
    tokens_out: Mapped[int]
    latency_ms: Mapped[int]
    error: Mapped[str | None]
    trace_uri: Mapped[str | None]
    trace_sha256: Mapped[str | None]
    copied: Mapped[bool] = mapped_column(default=False)  # tiene copia en Langfuse
    at: Mapped[datetime] = created()


def calls_about(case_id: str) -> ColumnElement[bool]:
    """Las de su workflow y las de las preguntas sobre él, que llevan `/preguntas/` y el día detrás."""
    return or_(LlmCall.workflow_id == case_id, LlmCall.workflow_id.startswith(f"{case_id}/", autoescape=True))


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = {"schema": "core"}
    key: Mapped[str] = mapped_column(primary_key=True)
    severity: Mapped[str]
    title: Mapped[str]
    status: Mapped[str]
    count: Mapped[int]
    notified_count: Mapped[int]
    notifications: Mapped[int]
    acknowledged_by: Mapped[str | None]
    opened_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    notified_at: Mapped[datetime]
    resolved_at: Mapped[datetime | None]


class QaReview(Base):
    __tablename__ = "qa_reviews"
    __table_args__ = {"schema": "core"}
    case_id: Mapped[str] = mapped_column(ForeignKey("core.cases.id"), primary_key=True)
    verdict: Mapped[str]  # AGREE | DISAGREE
    category: Mapped[str | None]
    correct_route: Mapped[str | None]
    comment: Mapped[str] = mapped_column(default="")
    reviewer: Mapped[str]
    at: Mapped[datetime] = created()


class ReadingReview(Base):
    """Lo que una persona dice de la lectura de un PDF. Guarda qué campos fallan, no sus valores."""

    __tablename__ = "reading_reviews"
    __table_args__ = {"schema": "core"}
    case_id: Mapped[str] = mapped_column(ForeignKey("core.cases.id"), primary_key=True)
    wrong: Mapped[list[str]]
    fields: Mapped[int]  # campos revisados
    reviewer: Mapped[str]
    at: Mapped[datetime] = created()


class GoldenCandidate(Base):
    """Discrepancias de QA pendientes de incorporar al Golden Dataset."""

    __tablename__ = "golden_candidates"
    __table_args__ = {"schema": "core"}
    case_id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    automatic_route: Mapped[str]
    correct_route: Mapped[str]
    category: Mapped[str]
    comment: Mapped[str]
    added_by: Mapped[str]
    at: Mapped[datetime] = created()


class GoldenCase(Base):
    """Caso guardado desde un Expediente, anonimizado. No apunta al Expediente ni al cliente."""

    __tablename__ = "golden_cases"
    __table_args__ = {"schema": "core"}
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    agent: Mapped[str] = mapped_column(index=True)
    kind: Mapped[str]
    title: Mapped[str]
    pages: Mapped[list[str]]
    fingerprint: Mapped[str] = mapped_column(unique=True)  # el mismo texto no se guarda dos veces
    enrichment: Mapped[dict[str, Any] | None]  # comprobaciones de la dirección y el NIF verdaderos
    expected: Mapped[dict[str, Any]]
    saved_by: Mapped[str]
    saved_on: Mapped[date] = mapped_column(server_default=func.current_date())


class Correction(Base):
    """Un dato que leyó la IA y ha cambiado una persona. Lo que decía el documento va cifrado y anonimizado."""

    __tablename__ = "corrections"
    __table_args__ = (UniqueConstraint("case_id", "field", "source"), {"schema": "core"})
    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), Identity(), primary_key=True
    )
    case_id: Mapped[str] = mapped_column(index=True)
    source: Mapped[int] = mapped_column(default=0)  # 0, la solicitud; n, el documento n que se le unió
    kind: Mapped[str]
    broker_id: Mapped[str]
    field: Mapped[str]
    label: Mapped[str]
    # Con qué se leyó.
    agent_id: Mapped[str]
    config_version: Mapped[str]
    prompt_version: Mapped[str]
    provider: Mapped[str]
    model: Mapped[str]
    rules_version: Mapped[str | None]
    document_sha256: Mapped[str]
    cause: Mapped[str | None]  # ver `Cause`; nulo mientras nadie lo dice
    obstacle: Mapped[str | None]  # por qué no enseña nada, aunque la IA leyera mal
    group_id: Mapped[int | None] = mapped_column(index=True)
    # Valor leído, valor correcto y las dos frases. Se vacía al borrar al cliente.
    content: Mapped[dict[str, Any]] = mapped_column(EncryptedJson, default=dict)
    by: Mapped[str]
    at: Mapped[datetime] = created()


class LearningGroup(Base):
    """Correcciones del mismo fallo y el cambio que propone la IA para que no se repita (ADR 026)."""

    __tablename__ = "learning_groups"
    __table_args__ = {"schema": "core"}
    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), Identity(), primary_key=True
    )
    kind: Mapped[str]
    field: Mapped[str]
    label: Mapped[str]
    agent_id: Mapped[str]  # quien leyó mal
    title: Mapped[str]
    studied: Mapped[list[int]] = mapped_column(
        JSONB, default=list
    )  # las que vio la IA; las demás la examinan
    change: Mapped[dict[str, Any] | None]
    step: Mapped[dict[str, Any] | None]  # con qué versión se propuso
    problem: Mapped[str | None]  # por qué no ha salido un cambio que se pueda usar
    # El borrador: una Versión de reglas o la de un agente, y sobre cuál se escribió.
    draft: Mapped[str | None]
    base: Mapped[str | None]
    proposed_by: Mapped[str | None]
    proposed_at: Mapped[datetime | None]
    dismissed_by: Mapped[str | None]
    dismissed_reason: Mapped[str | None]
    created_at: Mapped[datetime] = created()


class Notification(Base):
    """Buzón de salida hacia los brókeres."""

    __tablename__ = "notifications"
    __table_args__ = {"schema": "core"}
    idempotency_key: Mapped[str] = mapped_column(primary_key=True)
    case_id: Mapped[str] = mapped_column(index=True)
    broker_id: Mapped[str]
    channel: Mapped[str]
    subject: Mapped[str]
    body: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = created()


class Mail(Base):
    """Correo que no se sabe a qué Expediente pertenece. El contenido va aparte, cifrado."""

    __tablename__ = "mails"
    __table_args__ = {"schema": "core"}
    id: Mapped[int] = mapped_column(Identity(start=100), primary_key=True)
    broker_id: Mapped[str]
    kind: Mapped[str | None]  # lo que parece pedir
    status: Mapped[str] = mapped_column(default="UNASSIGNED", index=True)  # ver gateway/mails.py
    reason: Mapped[str]
    candidates: Mapped[list[str]]
    attachments: Mapped[int]
    channel: Mapped[str] = mapped_column(default="EMAIL")
    broker_reference: Mapped[str | None]
    kinds: Mapped[list[str]] = mapped_column(default=list)  # trámites que propone el reparto
    # Lo ya repartido: Expediente y documentos.
    parts: Mapped[list[dict[str, Any]]] = mapped_column(default=list)
    content_uri: Mapped[str | None]  # nulo cuando el contenido ya está en un Expediente
    content_sha256: Mapped[str | None]
    received_at: Mapped[datetime] = created()
    case_id: Mapped[str | None]
    resolved_by: Mapped[str | None]
    resolved_at: Mapped[datetime | None]
    note: Mapped[str] = mapped_column(default="")


class DailyPayout(Base):
    """Reservas contra el tope diario de pagos desatendidos."""

    __tablename__ = "daily_payouts"
    __table_args__ = {"schema": "core"}
    workflow_id: Mapped[str] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(index=True)
    amount: Mapped[Decimal]
    at: Mapped[datetime] = created()


class IngestKey(Base):
    __tablename__ = "ingest_keys"
    __table_args__ = {"schema": "core"}
    key: Mapped[str] = mapped_column(primary_key=True)
    request_hash: Mapped[str]
    response: Mapped[dict[str, Any] | None]
    at: Mapped[datetime] = created()


# --- pas --------------------------------------------------------------------
class Policy(Base):
    __tablename__ = "policies"
    __table_args__ = {"schema": "pas"}
    id: Mapped[str] = mapped_column(primary_key=True)  # referencia externa: la ven cliente y bróker
    # Referencia interna del PAS, solo para el personal. La numera PostgreSQL.
    internal_ref: Mapped[str | None] = mapped_column(unique=True, server_default=FetchedValue())
    lob: Mapped[str]
    broker_id: Mapped[str]
    holder_name: Mapped[str]
    holder_nif: Mapped[str]
    status: Mapped[str]
    terms: Mapped[dict[str, Any]]
    premium: Mapped[Decimal]
    deductible: Mapped[Decimal] = mapped_column(default=Decimal(0))
    effective_from: Mapped[date]
    effective_to: Mapped[date]
    signed_at: Mapped[datetime | None]
    premium_paid_at: Mapped[datetime | None]
    source_case: Mapped[str | None]
    product_version: Mapped[str | None]  # solo en las del Registro de producto, anterior a los paquetes
    rules_version: Mapped[str | None]  # con la que se calculó su prima
    # Desde el ADR 027. En las anteriores no constan: la prima se cobra de una vez y sin impuestos aparte.
    insured_name: Mapped[str | None]
    insured_nif: Mapped[str | None]
    beneficiaries: Mapped[str | None]
    iban: Mapped[dict[str, Any] | None] = mapped_column(EncryptedJson(none_as_null=True))  # del tomador
    billing: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime] = created()


class PolicySequence(Base):
    __tablename__ = "policy_sequence"
    __table_args__ = {"schema": "pas"}
    id: Mapped[int] = mapped_column(Identity(start=8800), primary_key=True)
    created_at: Mapped[datetime] = created()


class Endorsement(Base):
    __tablename__ = "endorsements"
    __table_args__ = {"schema": "pas"}
    id: Mapped[str] = mapped_column(primary_key=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("pas.policies.id"), index=True)
    status: Mapped[str]
    changes: Mapped[dict[str, Any]]
    premium_delta: Mapped[Decimal]
    receipt: Mapped[dict[str, Any] | None]  # lo que se cobra, con los impuestos de su póliza
    signed_at: Mapped[datetime | None]
    premium_paid_at: Mapped[datetime | None]
    source_case: Mapped[str | None]
    created_at: Mapped[datetime] = created()


class Renewal(Base):
    """El periodo siguiente de una póliza. Se firma antes y entra en vigor cuando acaba el anterior."""

    __tablename__ = "renewals"
    __table_args__ = {"schema": "pas"}
    id: Mapped[str] = mapped_column(primary_key=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("pas.policies.id"), index=True)
    status: Mapped[str]
    terms: Mapped[dict[str, Any]]
    premium: Mapped[Decimal]
    deductible: Mapped[Decimal]
    effective_from: Mapped[date]
    effective_to: Mapped[date]
    rules_version: Mapped[str | None]
    signed_at: Mapped[datetime | None]
    premium_paid_at: Mapped[datetime | None]
    source_case: Mapped[str | None]
    created_at: Mapped[datetime] = created()
    applied_at: Mapped[datetime | None]
    # El periodo al que sustituyó: un siniestro de entonces se paga con aquellas condiciones.
    previous: Mapped[dict[str, Any] | None]
    insured_name: Mapped[str | None]
    insured_nif: Mapped[str | None]
    beneficiaries: Mapped[str | None]
    iban: Mapped[dict[str, Any] | None] = mapped_column(EncryptedJson(none_as_null=True))  # del tomador
    billing: Mapped[dict[str, Any] | None]


class PasIdempotency(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = {"schema": "pas"}
    key: Mapped[str] = mapped_column(primary_key=True)
    request_hash: Mapped[str]
    response: Mapped[dict[str, Any] | None]
    at: Mapped[datetime] = created()


# --- bank / erp -------------------------------------------------------------
class BankAccount(Base):
    __tablename__ = "accounts"
    __table_args__ = {"schema": "bank"}
    iban: Mapped[str] = mapped_column(primary_key=True)
    holder: Mapped[str]


class Transfer(Base):
    __tablename__ = "transfers"
    __table_args__ = {"schema": "bank"}
    id: Mapped[str] = mapped_column(primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(unique=True)
    beneficiary: Mapped[str]
    iban: Mapped[str]
    amount: Mapped[Decimal]
    concept: Mapped[str]
    status: Mapped[str]
    at: Mapped[datetime] = created()


class BankIdempotency(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = {"schema": "bank"}
    key: Mapped[str] = mapped_column(primary_key=True)
    request_hash: Mapped[str]
    response: Mapped[dict[str, Any] | None]
    replays: Mapped[int] = mapped_column(default=0)
    at: Mapped[datetime] = created()


class IncomingTransfer(Base):
    __tablename__ = "incoming"
    __table_args__ = {"schema": "bank"}
    reference: Mapped[str] = mapped_column(primary_key=True)
    amount: Mapped[Decimal]
    status: Mapped[str]  # IN_TRANSIT | CONFIRMED
    at: Mapped[datetime] = created()


class ErpEntry(Base):
    __tablename__ = "erp_entries"
    __table_args__ = {"schema": "bank"}
    id: Mapped[int] = mapped_column(primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(unique=True)
    account: Mapped[str]
    reference: Mapped[str]
    amount: Mapped[Decimal]
    at: Mapped[datetime] = created()


class BankChaos(Base):
    """Fallos de red programados: el banco ejecuta, pero la respuesta se pierde."""

    __tablename__ = "chaos"
    __table_args__ = {"schema": "bank"}
    id: Mapped[int] = mapped_column(primary_key=True)
    lose_next_responses: Mapped[int] = mapped_column(default=0)


# --- fraud ------------------------------------------------------------------
class FraudCheck(Base):
    __tablename__ = "checks"
    __table_args__ = {"schema": "fraud"}
    claim_id: Mapped[str] = mapped_column(primary_key=True)
    invoice: Mapped[str | None] = mapped_column(index=True)
    policy_id: Mapped[str | None]
    amount: Mapped[Decimal]
    result: Mapped[dict[str, Any]]
    at: Mapped[datetime] = created()


# --- interop ----------------------------------------------------------------
def _serial() -> Mapped[int]:
    return mapped_column(BigInteger().with_variant(Integer, "sqlite"), Identity(), primary_key=True)


class OutboxEvent(Base):
    """Un hecho del negocio que interesa fuera. Se escribe en la misma transacción que el hecho (ADR 030)."""

    __tablename__ = "outbox"
    __table_args__ = {"schema": "interop"}
    id: Mapped[int] = _serial()
    idempotency_key: Mapped[str] = mapped_column(unique=True)
    company_id: Mapped[str]
    broker_id: Mapped[str]
    event_type: Mapped[str]
    block: Mapped[str | None]  # el fichero de EIAC al que va; nulo si no es un movimiento de cartera
    subject: Mapped[str]
    policy_id: Mapped[str | None] = mapped_column(index=True)
    case_id: Mapped[str | None] = mapped_column(index=True)
    occurred_at: Mapped[datetime]
    payload: Mapped[dict[str, Any]] = mapped_column(EncryptedJson, default=dict)  # el CloudEvent
    status: Mapped[str] = mapped_column(index=True)  # PENDING | EXPORTED | REJECTED | NOT_APPLICABLE
    errors: Mapped[list[str]] = mapped_column(default=list)
    batch_id: Mapped[str | None] = mapped_column(index=True)
    fanned_out: Mapped[bool] = mapped_column(default=False)  # ya se sabe a qué Integraciones va
    created_at: Mapped[datetime] = created()


class EiacBatch(Base):
    """Un fichero EIAC y su acuse: de una aseguradora, un bróker, un bloque y un día."""

    __tablename__ = "eiac_batches"
    __table_args__ = {"schema": "interop"}
    id: Mapped[str] = mapped_column(primary_key=True)
    company_id: Mapped[str]
    broker_id: Mapped[str] = mapped_column(index=True)
    block: Mapped[str]
    day: Mapped[date] = mapped_column(index=True)
    sequence: Mapped[int]
    status: Mapped[str]  # ACCEPTED | REJECTED
    movements: Mapped[int]
    errors: Mapped[list[dict[str, Any]]] = mapped_column(default=list)
    content: Mapped[dict[str, Any]] = mapped_column(EncryptedJson, default=dict)  # {"xml": …}
    sha256: Mapped[str]
    path: Mapped[str]
    run_by: Mapped[str]
    created_at: Mapped[datetime] = created()


class Delivery(Base):
    """Un evento que hay que enviar a una Integración de salida."""

    __tablename__ = "deliveries"
    __table_args__ = (UniqueConstraint("connector_id", "outbox_id"), {"schema": "interop"})
    id: Mapped[int] = _serial()
    connector_id: Mapped[str]
    outbox_id: Mapped[int] = mapped_column(ForeignKey("interop.outbox.id"), index=True)
    status: Mapped[str] = mapped_column(index=True)  # PENDING | ACCEPTED | REJECTED
    attempts: Mapped[int] = mapped_column(default=0)
    detail: Mapped[str | None]
    reference: Mapped[str | None]
    next_at: Mapped[datetime]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


# --- kms --------------------------------------------------------------------
class DataKey(Base):
    __tablename__ = "data_keys"
    __table_args__ = {"schema": "kms"}
    key_id: Mapped[str] = mapped_column(primary_key=True)
    wrapped: Mapped[str | None] = mapped_column(String)
    customer_ref: Mapped[str | None] = mapped_column(index=True)
    created_at: Mapped[datetime] = created()
    destroyed_at: Mapped[datetime | None]


class IdempotencyConflict(Exception):
    """La misma clave llegó con un cuerpo distinto."""


async def idempotent(
    s: AsyncSession,
    table: type,
    key: str,
    body: dict[str, Any],
    execute: Callable[[], Awaitable[dict[str, Any]]],
) -> tuple[dict[str, Any], bool]:
    """Ejecuta una vez por clave. Devuelve (respuesta, es_repetición).

    El INSERT bloquea a los concurrentes hasta el commit, de modo que la clave
    y el efecto se confirman en la misma transacción.
    """
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
    claimed = await s.scalar(
        insert(table).values(key=key, request_hash=digest).on_conflict_do_nothing().returning(table.key)
    )
    if claimed is None:
        row = await s.scalar(select(table).where(table.key == key))
        if row.request_hash != digest:
            raise IdempotencyConflict(key)
        if hasattr(row, "replays"):
            row.replays += 1
            await s.commit()
        return row.response, True
    response = await execute()
    row = await s.get(table, key)
    row.response = response
    await s.commit()
    return response, False


def dump(row: Base, *exclude: str) -> dict[str, Any]:
    out = {}
    for col in row.__table__.columns:
        if col.key in exclude:
            continue
        v = getattr(row, col.key)
        if isinstance(v, Decimal):
            v = float(v)
        elif isinstance(v, date | datetime):
            v = v.isoformat()
        out[col.key] = v
    return out
