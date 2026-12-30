"""Cuánto dura el contrato y qué recibos salen de él: fraccionamiento, impuestos y recargos (ADR 027).

La plataforma los calcula para ofrecerlos y el PAS los guarda tal como se aceptaron. Todo se cuenta en céntimos y el
redondeo se reparte, así que los recibos suman siempre lo mismo que el total.
"""

import calendar
import re
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ..contracts import Billing, BillingTerms, Charge, Receipt

FREQUENCIES = {"anual": 1, "semestral": 2, "trimestral": 4, "mensual": 12}
ONE_DAY = timedelta(days=1)
_RECEIPT = re.compile(r"(.+?)-R(\d{1,3})")


# --- Duración -------------------------------------------------------------------------------------
def add_months(day: date, months: int) -> date:
    """El mismo día de otro mes, o el último si ese mes no llega."""
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _whole(start: date, end: date) -> int:
    """Meses enteros entre dos fechas."""
    months = (end.year - start.year) * 12 + end.month - start.month
    return months - (add_months(start, months) > end)


def _until(start: date, end: date) -> date:
    """«Del 1 de enero al 31 de diciembre» es un año, igual que «del 1 de enero al 1 de enero»."""
    after = end + ONE_DAY
    return after if add_months(start, _whole(start, after)) == after else end


def length(start: date, end: date) -> tuple[int, int]:
    """Meses enteros y días que sobran."""
    until = _until(start, end)
    months = _whole(start, until)
    return months, (until - add_months(start, months)).days


def spoken(start: date, end: date) -> str:
    months, days = length(start, end)
    parts = [f"{months} {'mes' if months == 1 else 'meses'}"] if months else []
    parts += [f"{days} {'día' if days == 1 else 'días'}"] if days else []
    return " y ".join(parts)


def moved(start: date, end: date, new_start: date) -> date:
    """El vencimiento si el contrato empieza otro día: dura lo mismo."""
    if start == new_start:
        return end
    months, days = length(start, end)
    return add_months(new_start, months) + timedelta(days=days) - (_until(start, end) - end)


# --- Importes ---------------------------------------------------------------------------------------
def _dec(value: float) -> Decimal:
    return Decimal(str(value))


def _cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), ROUND_HALF_UP)


def _amounts(premium: float, sum_insured: float, terms: BillingTerms) -> dict[str, Decimal]:
    """Lo que cuesta un año entero, sin redondear."""
    net = _dec(premium)
    surcharge = net * _dec(terms.surcharge)
    base = {"prima": net + surcharge, "suma": _dec(sum_insured)}
    return {"net": net, "surcharge": surcharge} | {
        f"charge:{i}": base[c.base] * _dec(c.rate) for i, c in enumerate(terms.charges)
    }


def _taxes(amounts: dict[str, Decimal]) -> Decimal:
    return sum((v for k, v in amounts.items() if k.startswith("charge:")), Decimal(0))


def _shares(start: date, end: date, step: int) -> list[Decimal]:
    """Qué parte del año cubre cada recibo, acumulada: los meses enteros y los días que sobren. `step`: meses de uno."""
    until, (months, days) = _until(start, end), length(start, end)
    whole = Decimal(months) / 12 + min(Decimal(days) / 365, Decimal(1) / 12)
    out: list[Decimal] = []
    while add_months(start, len(out) * step) < until:
        out.append(min(whole, Decimal((len(out) + 1) * step) / 12))
    return out


def bill(premium: float, sum_insured: float, terms: BillingTerms, start: date, end: date) -> Billing:
    """Los recibos de un contrato. `premium`: la prima neta de un año."""
    step, year = 12 // FREQUENCIES[terms.frequency], _amounts(premium, sum_insured, terms)
    receipts, done = [], dict.fromkeys(year, Decimal(0))
    for i, share in enumerate(_shares(start, end, step)):
        so_far = {k: _cents(v * share) for k, v in year.items()}
        part = {k: so_far[k] - done[k] for k in year}
        taxes = _taxes(part)
        receipts.append(
            Receipt(
                number=i + 1,
                due=add_months(start, i * step).isoformat(),
                net=float(part["net"]),
                surcharge=float(part["surcharge"]),
                taxes=float(taxes),
                total=float(part["net"] + part["surcharge"] + taxes),
            )
        )
        done = so_far
    return Billing(
        **terms.model_dump(),
        net=float(done["net"]),
        fractioning=float(done["surcharge"]),
        taxes=[(c.name, float(done[f"charge:{i}"])) for i, c in enumerate(terms.charges)],
        total=float(sum(done.values(), Decimal(0))),
        receipts=receipts,
    )


def starting(billing: Billing, start: date) -> Billing:
    """Los mismos importes, con los recibos contados desde otro día."""
    step = 12 // FREQUENCIES[billing.frequency]
    dues = [add_months(start, i * step).isoformat() for i in range(len(billing.receipts))]
    receipts = [r.model_copy(update={"due": d}) for r, d in zip(billing.receipts, dues, strict=True)]
    return billing.model_copy(update={"receipts": receipts})


def supplement(delta: float, sum_delta: float, charges: Sequence[Charge]) -> tuple[float, float]:
    """Lo que se cobra por un Suplemento, con los impuestos de su póliza: total y, de él, impuestos."""
    terms = BillingTerms(charges=list(charges))
    amounts = {k: _cents(v) for k, v in _amounts(delta, sum_delta, terms).items()}
    taxes = _taxes(amounts)
    return float(amounts["net"] + taxes), float(taxes)


# --- Cobro de cada recibo -----------------------------------------------------------------------------
def split_reference(reference: str) -> tuple[str, int | None]:
    """`POL-2026-8801-R2` es el segundo recibo de POL-2026-8801. Sin número, el primero."""
    m = _RECEIPT.fullmatch(reference)
    return (m[1], int(m[2])) if m else (reference, None)


def receipt_reference(policy_id: str, number: int) -> str:
    return policy_id if number == 1 else f"{policy_id}-R{number}"


def overdue(receipts: Sequence[dict[str, Any]], today: date) -> bool:
    return any(not r.get("paid_at") and r["due"] <= today.isoformat() for r in receipts)
