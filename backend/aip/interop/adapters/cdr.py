"""Dominio <-> CDR. Funciones puras: lo mismo entra, lo mismo sale.

`validate` es la frontera: nada que venga de fuera llega al dominio sin pasar por ella.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import ValidationError

from ...lines import section
from ...rulebook import Package
from ...rules.underwriting import sum_key
from ..canonical.catalogs import (
    ChargeType,
    ClaimStatus,
    IdentificationType,
    Movement,
    PaymentFrequency,
    PolicyStatus,
    ReceiptStatus,
)
from ..canonical.events import CloudEvent
from ..canonical.models import (
    ENTITIES,
    Broker,
    Cdr,
    Charge,
    Claim,
    ClaimPayment,
    Coverage,
    Deductible,
    Endorsement,
    Identification,
    LineOfBusiness,
    Mismatch,
    Organisation,
    Party,
    Policy,
    PolicyRef,
    Premium,
    Quote,
    QuoteOption,
    Receipt,
    Renewal,
    Submission,
)
from ..ports import TranslationError

FREQUENCY = {
    "anual": PaymentFrequency.ANNUAL,
    "semestral": PaymentFrequency.HALF_YEARLY,
    "trimestral": PaymentFrequency.QUARTERLY,
    "mensual": PaymentFrequency.MONTHLY,
}
SPOKEN = {v: k for k, v in FREQUENCY.items()}
INSTALMENT, TAXES = "Recargo por fraccionamiento", "Impuestos y recargos"
# Ya van en su sitio: lo demás de las condiciones es del riesgo.
_TERMS = (
    "coberturas",
    "sublimites",
    "capital",
    "suma_asegurada",
    "coberturas_quitadas",
    "coberturas_anadidas",
)
# Campos de una solicitud que el CDR llama a su manera.
_SUBMITTED = (
    "tomador", "nif", "efecto", "vencimiento", "forma_pago", "iban_tomador", "persona_asegurada",
    "nif_asegurado", "beneficiarios", "suma_asegurada", "capital",
)  # fmt: skip


@dataclass(frozen=True)
class Context:
    """Quién es la Compañía y cómo llama la DGSFP a lo suyo. Sale de sus reglas."""

    company: str
    company_name: str | None = None
    insurer_code: str | None = None
    brokers: Mapping[str, str] = field(default_factory=dict)
    without_eiac: frozenset[str] = frozenset()
    lines: Mapping[str, str] = field(default_factory=dict)
    line_names: Mapping[str, str] = field(default_factory=dict)
    # Los de personas: sus datos pueden ser de salud y no salen.
    on_people: frozenset[str] = frozenset()

    @classmethod
    def of(cls, p: Package) -> "Context":
        eiac = p.integraciones.eiac if p.integraciones else None
        return cls(
            company=p.compania,
            company_name=p.nombre,
            insurer_code=eiac.entidad if eiac else None,
            brokers=eiac.mediadores if eiac else {},
            without_eiac=frozenset(eiac.sin_eiac) if eiac else frozenset(),
            lines=eiac.ramos if eiac else {},
            line_names={x.id: x.nombre for x in p.ramos},
            on_people=frozenset(x.id for x in p.ramos if x.on_people),
        )

    def insurer(self) -> Organisation:
        return Organisation(id=self.company, name=self.company_name, dgsfp_code=self.insurer_code)

    def broker(self, broker_id: str, reference: str | None = None) -> Broker:
        return Broker(id=broker_id, dgsfp_code=self.brokers.get(broker_id), reference=reference)

    def line(self, lob: str) -> LineOfBusiness:
        name = section(lob)
        return LineOfBusiness(id=name, name=self.line_names.get(name), dgsfp_code=self.lines.get(name))


# --- La frontera -----------------------------------------------------------------------------------------------
_SPANISH = {
    "missing": "falta",
    "extra_forbidden": "no existe en el CDR",
    "string_type": "tiene que ser un texto",
    "string_pattern_mismatch": "tiene otro formato",
    "string_too_short": "está vacío o es demasiado corto",
    "string_too_long": "es demasiado largo",
    "enum": "no es ninguno de los valores admitidos",
    "literal_error": "no es ninguno de los valores admitidos",
    "model_type": "tiene que ser un objeto",
    "model_attributes_type": "tiene que ser un objeto",
    "dict_type": "tiene que ser un objeto",
    "list_type": "tiene que ser una lista",
    "int_type": "tiene que ser un número entero",
    "bool_type": "tiene que ser true o false",
    "greater_than_equal": "es demasiado pequeño",
    "greater_than": "es demasiado pequeño",
    "date_from_datetime_parsing": "no es una fecha AAAA-MM-DD",
    "date_parsing": "no es una fecha AAAA-MM-DD",
    "datetime_from_date_parsing": "no es una fecha y hora ISO 8601",
    "datetime_parsing": "no es una fecha y hora ISO 8601",
    "timezone_aware": "necesita la zona horaria, por ejemplo una Z al final",
}


def problems_of(e: ValidationError) -> list[str]:
    """Qué campo falla y por qué. Sin el valor: puede ser un dato personal."""
    found = ((".".join(map(str, x["loc"])) or "documento", x["type"], x["msg"]) for x in e.errors())
    return [
        f"{where}: {_SPANISH.get(kind) or said.removeprefix('Value error, ')}" for where, kind, said in found
    ][:50]


def validate(entity: str, data: Any) -> Cdr:
    if (model := ENTITIES.get(entity)) is None:
        raise TranslationError([f"«{entity}» no es una entidad del CDR: {', '.join(ENTITIES)}"])
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise TranslationError(problems_of(e)) from e


def validate_event(data: Any) -> CloudEvent:
    try:
        return CloudEvent.model_validate(data)
    except ValidationError as e:
        raise TranslationError(problems_of(e)) from e


# --- Piezas ------------------------------------------------------------------------------------------------------
def _d(value: Any) -> Decimal:
    """Un importe del dominio, con dos decimales: `numeric` de PostgreSQL y `float` del JSON dan lo mismo."""
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def _at(value: datetime | str) -> datetime:
    when = datetime.fromisoformat(value) if isinstance(value, str) else value
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _maybe_at(value: datetime | str | None) -> datetime | None:
    return _at(value) if value else None


def _day(value: date | str) -> date:
    return date.fromisoformat(value[:10]) if isinstance(value, str) else value


def identification(number: str | None) -> Identification | None:
    """El tipo sale de la letra con la que empieza. No dice si el número es correcto."""
    if not (clean := "".join(c for c in str(number or "").upper() if c.isalnum())):
        return None
    first = clean[0]
    if len(clean) != 9:
        kind = IdentificationType.OTHER
    elif first in "XYZ":
        kind = IdentificationType.NIE
    elif first.isdigit() or first in "KLM":
        kind = IdentificationType.NIF
    else:
        kind = IdentificationType.CIF
    return Identification(type=kind, number=clean)


def _party(name: str | None, number: str | None) -> Party | None:
    return Party(name=name, identification=identification(number)) if name else None


def _scalars(values: Mapping[str, Any]) -> dict[str, Any]:
    return {
        k: v
        for k, v in values.items()
        if isinstance(v, bool | int | float | str) and not (isinstance(v, str) and len(v) > 500)
    }


def _coverages(names: list[str], limits: Mapping[str, Any]) -> list[Coverage]:
    return [Coverage(name=c, limit=_d(limits[c]) if c in limits else None) for c in names]


def _charges(surcharge: Any, taxes: list[tuple[str, Any]]) -> list[Charge]:
    out = [Charge(type=ChargeType.INSTALMENT, name=INSTALMENT, amount=_d(surcharge))] if _d(surcharge) else []
    return out + [Charge(type=ChargeType.TAX, name=n, amount=_d(v)) for n, v in taxes if _d(v)]


def _premium(row: Mapping[str, Any], billing: Mapping[str, Any] | None) -> Premium:
    if not billing:  # anterior al ADR 027: se cobra de una vez y sin impuestos aparte
        return Premium(net=_d(row["premium"]), total=_d(row["premium"]))
    return Premium(
        net=_d(billing["net"]),
        charges=_charges(billing["fractioning"], billing["taxes"]),
        total=_d(billing["total"]),
    )


# --- Pólizas -----------------------------------------------------------------------------------------------------
def policy_ref(row: Mapping[str, Any], ctx: Context) -> PolicyRef:
    return PolicyRef(
        policy_id=row["id"],
        line=ctx.line(row["lob"]),
        insurer=ctx.insurer(),
        broker=ctx.broker(row["broker_id"]),
        inception_date=_first(row),
    )


def _first(row: Mapping[str, Any]) -> date:
    return _day(row.get("first_effective_from") or row["effective_from"])


def _status(row: Mapping[str, Any], today: date) -> PolicyStatus:
    if row["status"] == "REJECTED":
        return PolicyStatus.REJECTED
    if not row["signed_at"]:
        return PolicyStatus.PENDING_SIGNATURE
    if _day(row["effective_from"]) > today:
        return PolicyStatus.SCHEDULED
    return PolicyStatus.IN_FORCE if today <= _day(row["effective_to"]) else PolicyStatus.EXPIRED


def policy_to_cdr(row: Mapping[str, Any], ctx: Context, today: date) -> Policy:
    """`row`: una póliza del PAS, con los nombres de sus columnas."""
    terms, billing = row["terms"], row.get("billing")
    insured = _party(row.get("insured_name"), row.get("insured_nif"))
    own = {} if section(row["lob"]) in ctx.on_people else {k: v for k, v in terms.items() if k not in _TERMS}
    return Policy(
        **policy_ref(row, ctx).model_dump(),
        status=_status(row, today),
        holder=_party(row["holder_name"], row["holder_nif"]),
        insured=insured if insured and insured.name != row["holder_name"] else None,
        beneficiaries=row.get("beneficiaries"),
        issued_at=_at(row["created_at"]),
        signed_at=_maybe_at(row["signed_at"]),
        effective_from=_day(row["effective_from"]),
        effective_to=_day(row["effective_to"]),
        sum_insured=_d(terms[sum_key(terms)]) if terms.get(sum_key(terms)) is not None else None,
        coverages=_coverages(terms.get("coberturas") or [], terms.get("sublimites") or {}),
        deductible=Deductible(amount=_d(row["deductible"])),
        premium=_premium(row, billing),
        annual_net_premium=_d(row["premium"]),
        payment_frequency=FREQUENCY[billing["frequency"]] if billing else PaymentFrequency.ANNUAL,
        risk=_scalars(own),
        submission_id=row.get("source_case"),
    )


def policy_from_cdr(p: Policy, total: str = "suma_asegurada") -> dict[str, Any]:
    """Con los nombres del PAS. `total`: cómo llama el Ramo a su importe asegurado."""
    limits = {c.name: float(c.limit) for c in p.coverages if c.limit is not None}
    terms: dict[str, Any] = {**p.risk, "coberturas": [c.name for c in p.coverages]}
    if p.sum_insured is not None:
        terms[total] = float(p.sum_insured)
    if limits:
        terms["sublimites"] = limits
    number = p.holder.identification
    insured = p.insured or Party(name=p.holder.name, identification=None)
    return {
        "id": p.policy_id,
        "lob": p.line.id.upper(),
        "broker_id": p.broker.id,
        "holder_name": p.holder.name,
        "holder_nif": number.number if number else None,
        "insured_name": insured.name if p.insured else None,
        "insured_nif": insured.identification.number if insured.identification else None,
        "beneficiaries": p.beneficiaries,
        "terms": terms,
        "premium": float(p.annual_net_premium),
        "deductible": float(p.deductible.amount),
        "effective_from": p.effective_from.isoformat(),
        "effective_to": p.effective_to.isoformat(),
        "source_case": p.submission_id,
    }


def endorsement_to_cdr(
    row: Mapping[str, Any], policy: Mapping[str, Any], ctx: Context, today: date
) -> Endorsement:
    """`policy`: como queda con el Suplemento aplicado."""
    private = section(policy["lob"]) in ctx.on_people
    changes = {k: v for k, v in row["changes"].items() if not private or k in _TERMS}
    return Endorsement(
        endorsement_id=row["id"],
        policy=policy_to_cdr(policy, ctx, today),
        effective_from=_at(row["signed_at"]).date(),
        signed_at=_at(row["signed_at"]),
        changes=_scalars(changes),
        premium_delta=_d(row["premium_delta"]),
    )


PEOPLE = ("insured_name", "insured_nif", "beneficiaries")


def renewal_to_cdr(row: Mapping[str, Any], policy: Mapping[str, Any], ctx: Context, today: date) -> Renewal:
    period = {
        k: row[k]
        for k in (
            "status", "terms", "premium", "deductible", "effective_from", "effective_to", "signed_at",
            "billing", "created_at", "source_case",
        )
    }  # fmt: skip
    people = {k: row[k] for k in PEOPLE if row.get(k) is not None} | {"first_effective_from": _first(policy)}
    return Renewal(
        renewal_id=row["id"],
        policy=policy_to_cdr({**policy, **period, **people}, ctx, today),
        signed_at=_at(row["signed_at"]),
    )


# --- Recibos -----------------------------------------------------------------------------------------------------
def receipts_to_cdr(
    row: Mapping[str, Any], policy: Mapping[str, Any], movement: Movement, ctx: Context
) -> list[Receipt]:
    """Los de una póliza o una renovación. `row` y `policy` son la misma en una póliza nueva."""
    billing = row.get("billing")
    start, end = _day(row["effective_from"]), _day(row["effective_to"])
    bills = billing["receipts"] if billing else [
        {"number": 1, "due": start, "net": row["premium"], "surcharge": 0, "taxes": 0, "total": row["premium"],
         "paid_at": row["premium_paid_at"]}
    ]  # fmt: skip
    dues = [_day(b["due"]) for b in bills]
    out = []
    for i, b in enumerate(bills):
        # Con un solo recibo se sabe cuánto es cada impuesto; con varios, el PAS guarda la suma.
        taxes = billing["taxes"] if billing and len(bills) == 1 else [(TAXES, b["taxes"])]
        out.append(
            Receipt(
                receipt_id=f"{row['id']}-R{b['number']}",
                policy=policy_ref(policy, ctx),
                movement=movement,
                number=b["number"],
                status=ReceiptStatus.PAID if b["paid_at"] else ReceiptStatus.PENDING,
                issued_at=_at(row["signed_at"] or row["created_at"]),
                due_date=dues[i],
                period_to=dues[i + 1] - timedelta(1) if i + 1 < len(dues) else end,
                payment_frequency=FREQUENCY[billing["frequency"]] if billing else PaymentFrequency.ANNUAL,
                premium=Premium(
                    net=_d(b["net"]), charges=_charges(b["surcharge"], taxes), total=_d(b["total"])
                ),
                paid_at=_maybe_at(b["paid_at"]),
            )
        )
    return out


def endorsement_receipt(row: Mapping[str, Any], policy: Mapping[str, Any], ctx: Context) -> Receipt | None:
    """El de un Suplemento. Sin diferencia de prima no hay recibo."""
    charged = row.get("receipt") or {"total": row["premium_delta"], "taxes": 0}
    total, taxes = _d(charged["total"]), _d(charged["taxes"])
    if not total:
        return None
    signed = _at(row["signed_at"] or row["created_at"])
    return Receipt(
        receipt_id=f"{row['id']}-R1",
        policy=policy_ref(policy, ctx),
        movement=Movement.ENDORSEMENT if total > 0 else Movement.REFUND,
        number=1,
        status=ReceiptStatus.PAID if row["premium_paid_at"] else ReceiptStatus.PENDING,
        issued_at=signed,
        due_date=signed.date(),
        period_to=max(signed.date(), _day(policy["effective_to"])),
        payment_frequency=PaymentFrequency.SINGLE,
        premium=Premium(net=total - taxes, charges=_charges(0, [(TAXES, taxes)]), total=total),
        paid_at=_maybe_at(row["premium_paid_at"]),
    )


def pending(r: Receipt) -> Receipt:
    """Como estaba al emitirse."""
    return r.model_copy(update={"status": ReceiptStatus.PENDING, "paid_at": None})


def mismatched(r: Receipt, expected: Any, received: Any) -> Receipt:
    gap = Mismatch(expected=_d(expected), received=_d(received))
    return pending(r).model_copy(update={"status": ReceiptStatus.MISMATCHED, "mismatch": gap})


# --- Solicitudes y ofertas -----------------------------------------------------------------------------------------
def submission_to_cdr(
    values: Mapping[str, Any],
    ctx: Context,
    *,
    case_id: str,
    lob: str,
    broker_id: str,
    received_at: datetime,
    reference: str | None = None,
) -> Submission:
    """`values`: los campos leídos, con los nombres del formulario."""
    v = {k: x for k, x in values.items() if x is not None}
    private = section(lob) in ctx.on_people
    total = v.get(sum_key(v))
    return Submission(
        submission_id=case_id,
        received_at=_at(received_at),
        broker=ctx.broker(broker_id, reference),
        line=ctx.line(lob),
        holder=_party(v.get("tomador"), v.get("nif")),
        insured=_party(v.get("persona_asegurada"), v.get("nif_asegurado")),
        beneficiaries=v.get("beneficiarios"),
        payment_account=v.get("iban_tomador"),
        sum_insured=_d(total) if total is not None else None,
        effective_from=_day(v["efecto"]) if v.get("efecto") else None,
        effective_to=_day(v["vencimiento"]) if v.get("vencimiento") else None,
        payment_frequency=FREQUENCY.get(v.get("forma_pago", "")),
        data={} if private else _scalars({k: x for k, x in v.items() if k not in _SUBMITTED}),
    )


def submission_from_cdr(s: Submission, total: str = "suma_asegurada") -> dict[str, Any]:
    """Los campos del formulario. Quien los recibe comprueba además los que exige el Ramo."""

    def number(p: Party | None) -> str | None:
        return p.identification.number if p and p.identification else None

    if clash := sorted(set(s.data) & set(_SUBMITTED)):
        raise TranslationError([f"data.{k}: tiene su propio campo en el CDR" for k in clash])
    return {
        k: v
        for k, v in {
            "tomador": s.holder.name if s.holder else None,
            "nif": number(s.holder),
            "persona_asegurada": s.insured.name if s.insured else None,
            "nif_asegurado": number(s.insured),
            "beneficiarios": s.beneficiaries,
            "iban_tomador": s.payment_account,
            total: float(s.sum_insured) if s.sum_insured is not None else None,
            "efecto": s.effective_from.isoformat() if s.effective_from else None,
            "vencimiento": s.effective_to.isoformat() if s.effective_to else None,
            "forma_pago": SPOKEN.get(s.payment_frequency) if s.payment_frequency else None,
            **s.data,
        }.items()
        if v is not None
    }


def quote_to_cdr(
    offer: Mapping[str, Any],
    ctx: Context,
    *,
    case_id: str,
    lob: str,
    broker_id: str,
    holder: str | None,
    nif: str | None = None,
) -> Quote:
    start = _day(offer["effective_from"])
    return Quote(
        quote_id=f"{case_id}-O{offer['number']}",
        submission_id=case_id,
        line=ctx.line(lob),
        insurer=ctx.insurer(),
        broker=ctx.broker(broker_id),
        holder=_party(holder, nif),
        number=offer["number"],
        offered_at=_at(offer["sent_at"]),
        valid_until=_at(offer["valid_until"]),
        effective_from=start,
        effective_to=_day(offer["effective_to"]) if offer.get("effective_to") else start + timedelta(365),
        coverages=_coverages(offer.get("coverages") or [], {}),
        deductible=Deductible(amount=_d(offer["deductible"])),
        premium=_premium(offer, offer.get("billing")),
        annual_net_premium=_d(offer["premium"]),
        options=[
            QuoteOption(
                deductible=Deductible(amount=_d(o["deductible"])),
                annual_net_premium=_d(o["premium"]),
                total=_d(o["total"]) if o.get("total") is not None else None,
            )
            for o in offer.get("options") or []
        ],
    )


# --- Siniestros ----------------------------------------------------------------------------------------------------
def claim_to_cdr(
    case_id: str,
    data: Mapping[str, Any],
    policy: Mapping[str, Any],
    ctx: Context,
    *,
    status: ClaimStatus,
    reported_at: datetime,
    updated_at: datetime,
) -> Claim:
    """Sin la descripción de los hechos ni el Semáforo de fraude: no son del bróker ni de nadie de fuera."""
    read = {k: f.get("value") for k, f in ((data.get("extraction") or {}).get("fields") or {}).items()}
    cover = data.get("coverage") or {}
    claimed = cover.get("claimed") or read.get("importe")
    return Claim(
        claim_id=case_id,
        policy=policy_ref(policy, ctx),
        insured=_party(policy["holder_name"], policy["holder_nif"]),
        status=status,
        reported_at=_at(reported_at),
        occurred_on=_day(str(read["fecha"])) if read.get("fecha") else None,
        coverage=cover.get("coverage"),
        claimed_amount=_d(claimed) if claimed is not None else None,
        payable_amount=_d(cover["payable"]) if cover.get("payable") is not None else None,
        updated_at=_at(updated_at),
    )


def claim_from_cdr(c: Claim) -> dict[str, Any]:
    """Con los nombres del formulario de siniestros. La factura y la cuenta no están en el CDR."""
    out = {
        "poliza": c.policy.policy_id,
        "asegurado": c.insured.name,
        "nif": c.insured.identification.number if c.insured.identification else None,
        "fecha": c.occurred_on.isoformat() if c.occurred_on else None,
        "tipo": c.coverage,
        "importe": float(c.claimed_amount) if c.claimed_amount is not None else None,
    }
    return {k: v for k, v in out.items() if v is not None}


def payment_to_cdr(claim: Claim, payment_id: str, amount: Any, paid_at: datetime) -> ClaimPayment:
    return ClaimPayment(payment_id=payment_id, claim=claim, amount=_d(amount), paid_at=_at(paid_at))
