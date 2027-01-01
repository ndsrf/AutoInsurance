"""Bandeja de salida: cada hecho se anota en la misma transacción en la que ocurre (ADR 030).

Lo escriben el PAS, cuando algo se firma o se cobra, y la proyección de los Expedientes. Ningún workflow sabe que existe,
así que sus historiales no cambian. Si un hecho no se puede traducir, queda rechazado con el motivo y el negocio sigue.
"""

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config, rulebook_store
from ..contracts import CasePatch
from ..db import Case, Endorsement, OutboxEvent, Policy, Renewal
from ..lines import is_line
from ..rules.billing import split_reference
from .adapters import cdr
from .canonical.catalogs import ClaimStatus, Movement
from .canonical.events import block_of, wrap
from .canonical.models import Cdr, Receipt

log = logging.getLogger("aip.interop")

PENDING, EXPORTED, REJECTED, NOT_APPLICABLE = "PENDING", "EXPORTED", "REJECTED", "NOT_APPLICABLE"
Row = Policy | Endorsement | Renewal


async def context(s: AsyncSession) -> cdr.Context:
    try:
        return cdr.Context.of(rulebook_store.package_of(await rulebook_store.active(s)))
    except RuntimeError:  # sin reglas en vigor: el hecho se anota igual, sin los códigos de la DGSFP
        return cdr.Context(company=config.COMPANY)


def columns(row: Any) -> dict[str, Any]:
    """Los valores de una fila, sin la cuenta: no sale en ningún evento."""
    return {c.key: getattr(row, c.key) for c in row.__table__.columns if c.key != "iban"}


async def emit(
    s: AsyncSession,
    ctx: cdr.Context,
    event_type: str,
    subject: str,
    build: Callable[[], Cdr],
    *,
    broker_id: str,
    at: datetime | None = None,
    policy_id: str | None = None,
    case_id: str | None = None,
) -> None:
    """Una fila por hecho. Repetirlo solo la pone al día, y si ya salió, ni eso.

    `build` puede fallar: no se lleva por delante la operación."""
    key, at = f"{event_type}:{subject}", at or datetime.now(UTC)
    at = at if at.tzinfo else at.replace(tzinfo=UTC)
    block = None if broker_id in ctx.without_eiac else block_of(event_type)
    status, errors, payload = PENDING if block else NOT_APPLICABLE, [], {}
    try:
        event = wrap(event_type, subject, build(), key=key, time=at, company=ctx.company, broker=broker_id)
        payload = event.model_dump(mode="json")
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        log.warning("%s no se puede traducir al CDR: %s", key, type(e).__name__)
        found = cdr.problems_of(e) if hasattr(e, "errors") else [type(e).__name__]
        status, errors = REJECTED, [f"No se puede traducir al CDR: {x}" for x in found]
    row = insert(OutboxEvent).values(
        idempotency_key=key,
        company_id=ctx.company,
        broker_id=broker_id,
        event_type=event_type,
        block=block,
        subject=subject,
        policy_id=policy_id,
        case_id=case_id,
        occurred_at=at,
        payload=payload,
        status=status,
        errors=errors,
        fanned_out=status == REJECTED,
    )
    await s.execute(
        row.on_conflict_do_update(
            index_elements=[OutboxEvent.idempotency_key],
            set_={"payload": row.excluded.payload, "status": status, "errors": row.excluded.errors},
            where=OutboxEvent.status.in_([PENDING, REJECTED]),
        )
    )


# --- PAS ---------------------------------------------------------------------------------------------------------
async def _emit_receipts(
    s: AsyncSession, ctx: cdr.Context, found: list[Receipt], policy: Policy, **kw: Any
) -> None:
    for r in found:
        about = {"broker_id": policy.broker_id, "policy_id": policy.id, **kw}
        await emit(s, ctx, "receipt.issued", r.receipt_id, lambda r=r: cdr.pending(r), **about)
        if r.paid_at:  # se cobró antes de firmar
            await emit(s, ctx, "receipt.paid", r.receipt_id, lambda r=r: r, at=r.paid_at, **about)


async def policy_row(s: AsyncSession, policy: Policy) -> dict[str, Any]:
    """Con su primer efecto: al renovar, la póliza pasa a tener las fechas del periodo nuevo."""
    past = select(Renewal.previous).where(Renewal.policy_id == policy.id, Renewal.applied_at.is_not(None))
    starts = [p["effective_from"] for p in await s.scalars(past) if p]
    return columns(policy) | {"first_effective_from": min([*starts, policy.effective_from.isoformat()])}


def receipts(row: Row, parent: dict[str, Any], ctx: cdr.Context) -> list[Receipt]:
    own = columns(row)
    if isinstance(row, Endorsement):
        found = cdr.endorsement_receipt(own, parent, ctx)
        return [found] if found else []
    movement = Movement.RENEWAL if isinstance(row, Renewal) else Movement.NEW
    return cdr.receipts_to_cdr(own, parent, movement, ctx)


async def signed(s: AsyncSession, row: Row, policy: Policy) -> None:
    """Una póliza, un Suplemento o una renovación que ya obliga. `policy`, con el Suplemento aplicado."""
    ctx, today = await context(s), date.today()
    about = {"broker_id": policy.broker_id, "policy_id": policy.id, "case_id": row.source_case}
    parent, own = await policy_row(s, policy), columns(row)
    if isinstance(row, Endorsement):
        kind, build = "endorsement.issued", lambda: cdr.endorsement_to_cdr(own, parent, ctx, today)
    elif isinstance(row, Renewal):
        kind, build = "policy.renewed", lambda: cdr.renewal_to_cdr(own, parent, ctx, today)
    else:
        kind, build = "policy.bound", lambda: cdr.policy_to_cdr(parent, ctx, today)
    await emit(s, ctx, kind, row.id, build, at=row.signed_at, **about)
    await _emit_receipts(s, ctx, receipts(row, parent, ctx), policy, case_id=row.source_case)


async def period_of(s: AsyncSession, row: Row) -> Row:
    """Con una renovación ya en vigor, el recibo de la póliza es el de la renovación: es el mismo cobro."""
    if not isinstance(row, Policy):
        return row
    same = select(Renewal).where(
        Renewal.policy_id == row.id,
        Renewal.applied_at.is_not(None),
        Renewal.effective_from == row.effective_from,
    )
    return await s.scalar(same) or row


async def paid(
    s: AsyncSession, row: Row, policy: Policy, number: int | None, at: datetime, case_id: str
) -> None:
    """Un cobro anotado. Si aún no está firmada, sale con la firma."""
    if not row.signed_at:
        return
    ctx = await context(s)
    of = await period_of(s, row)
    for r in receipts(of, await policy_row(s, policy), ctx):
        if r.number == (number or 1):
            about = {"broker_id": policy.broker_id, "policy_id": policy.id, "case_id": case_id}
            await emit(s, ctx, "receipt.paid", r.receipt_id, lambda r=r: r, at=at, **about)


async def erase(s: AsyncSession, case_ids: list[str]) -> None:
    """Crypto-shredding: vacía lo ya enviado de esos Expedientes. Lo que tiene que salir en EIAC sale: es el contrato, que
    el PAS conserva igual."""
    rows = select(OutboxEvent).where(OutboxEvent.case_id.in_(case_ids), OutboxEvent.status != PENDING)
    for row in await s.scalars(rows):
        row.payload, row.fanned_out = {}, True


# --- Expedientes ----------------------------------------------------------------------------------------------------
CLAIM_STATUS = {
    "CLAIM_APPROVED": ClaimStatus.APPROVED,
    "CLAIM_REJECTED": ClaimStatus.REJECTED,
    # Que un siniestro esté en SIU no se dice fuera: sigue abierto.
    "REFERRED_TO_SIU": ClaimStatus.OPEN,
}


def _values(case: Case) -> dict[str, Any]:
    fields = ((case.data or {}).get("extraction") or {}).get("fields") or {}
    return {k: f.get("value") for k, f in fields.items()}


async def projected(s: AsyncSession, case: Case, patch: CasePatch) -> None:
    """Lo que interesa fuera de un cambio en un Expediente. Se llama con el cambio ya aplicado."""
    now = datetime.now(UTC)
    if patch.event == "DATA_EXTRACTED" and is_line(case.kind):
        await _submission(s, case)
    elif patch.event == "OFFER_SENT" and is_line(case.kind):
        await _quote(s, case)
    elif patch.event in CLAIM_STATUS and case.kind == "CLAIM":
        await _claim(s, case, CLAIM_STATUS[patch.event], now)
    elif patch.event == "PAYOUT_COMPLETED" and case.kind == "PAYOUT":
        await _payment(s, case, str(patch.details.get("transfer_id") or case.id), now)
    elif patch.event == "ESCALATED_TO_HUMAN" and case.kind == "PREMIUM":
        await _mismatch(s, case, now)


def _submitted(case: Case, ctx: cdr.Context) -> Callable[[], Cdr]:
    """Sin la cuenta del tomador."""

    def build() -> Cdr:
        found = cdr.submission_to_cdr(
            _values(case),
            ctx,
            case_id=case.id,
            lob=case.kind,
            broker_id=case.broker_id,
            received_at=case.created_at,
            reference=case.broker_reference,
        )
        return found.model_copy(update={"payment_account": None})

    return build


async def _submission(s: AsyncSession, case: Case) -> None:
    ctx = await context(s)
    await emit(
        s,
        ctx,
        "submission.received",
        case.id,
        _submitted(case, ctx),
        broker_id=case.broker_id,
        at=case.created_at,
        case_id=case.id,
    )


def _quoted(case: Case, offer: dict[str, Any], ctx: cdr.Context) -> Callable[[], Cdr]:
    values = _values(case)

    def build() -> Cdr:
        return cdr.quote_to_cdr(
            offer,
            ctx,
            case_id=case.id,
            lob=case.kind,
            broker_id=case.broker_id,
            holder=values.get("tomador"),
            nif=values.get("nif"),
        )

    return build


async def of_submission(s: AsyncSession, case: Case) -> list[Cdr]:
    """La solicitud y sus ofertas, como están ahora."""
    ctx = await context(s)
    offers = (case.data or {}).get("offers") or []
    return [_submitted(case, ctx)(), *(_quoted(case, o, ctx)() for o in offers)]


async def _quote(s: AsyncSession, case: Case) -> None:
    ctx, offer = await context(s), (case.data.get("offers") or [{}])[-1]
    subject = f"{case.id}-O{offer.get('number')}"
    await emit(
        s, ctx, "quote.offered", subject, _quoted(case, offer, ctx), broker_id=case.broker_id, case_id=case.id
    )


async def claim_of(
    s: AsyncSession, case: Case, status: ClaimStatus, at: datetime, ctx: cdr.Context
) -> tuple[Policy, Callable[[], Any]] | None:
    """Sin póliza localizada no hay de quién decir nada."""
    policy = await s.get(Policy, case.policy_id) if case.policy_id else None
    if policy is None:
        return None
    row = await policy_row(s, policy)
    return policy, lambda: cdr.claim_to_cdr(
        case.id, case.data or {}, row, ctx, status=status, reported_at=case.created_at, updated_at=at
    )


async def _claim(s: AsyncSession, case: Case, status: ClaimStatus, at: datetime) -> None:
    ctx = await context(s)
    if found := await claim_of(s, case, status, at, ctx):
        policy, build = found
        await emit(
            s, ctx, "claim.opened", case.id, build,
            broker_id=policy.broker_id, at=at, policy_id=policy.id, case_id=case.id,
        )  # fmt: skip


async def _payment(s: AsyncSession, payout: Case, transfer: str, at: datetime) -> None:
    ctx = await context(s)
    claim = await s.get(Case, payout.id.removeprefix("payout-"))
    if claim and (found := await claim_of(s, claim, ClaimStatus.PAID, at, ctx)):
        policy, build = found
        await emit(
            s, ctx, "claim.paid", claim.id, lambda: cdr.payment_to_cdr(build(), transfer, payout.amount, at),
            broker_id=policy.broker_id, at=at, policy_id=policy.id, case_id=claim.id,
        )  # fmt: skip


async def _mismatch(s: AsyncSession, case: Case, at: datetime) -> None:
    """Solo si el dinero ha llegado y no es el que tocaba. Lo demás es un asunto interno."""
    seen = (case.data or {}).get("reconciliation") or {}
    reference = str(_values(case).get("referencia") or "")
    if seen.get("bank_status") != "CONFIRMED" or not seen.get("difference") or not seen.get("expected"):
        return
    base, number = split_reference(reference)
    model = {"END": Endorsement, "RNV": Renewal}.get(base[:3], Policy)
    row = await s.get(model, base)
    policy = row if isinstance(row, Policy) else await s.get(Policy, row.policy_id) if row else None
    if row is None or policy is None:
        return
    ctx = await context(s)
    for r in receipts(await period_of(s, row), await policy_row(s, policy), ctx):
        if r.number == (number or 1):
            await emit(
                s, ctx, "receipt.mismatched", f"{r.receipt_id}:{case.id}",
                lambda r=r: cdr.mismatched(r, seen["expected"], seen["received"]),
                broker_id=policy.broker_id, at=at, policy_id=policy.id, case_id=case.id,
            )  # fmt: skip
