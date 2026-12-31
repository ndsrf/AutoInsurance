"""Qué se propone cuando vence una póliza: renovar igual, cambiar condiciones o no renovar (ADR 024).

Tres pasos: qué siniestros ha tenido, qué prima sale con la tarifa de hoy y qué dicen los criterios de la Compañía.
Los controles que ningún paquete quita: cambiar condiciones o no renovar lo firma siempre una persona, y con menos
de dos meses por delante ya no se puede dejar de renovar.
"""

import calendar
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .. import config
from ..contracts import (
    ClaimsRecord,
    Decision,
    Evidence,
    Extraction,
    Gap,
    Quote,
    Rating,
    RenewalOutcome,
    RenewalProposal,
    Route,
)
from ..llm.schemas import CONTRACT, FieldSpec
from ..money import euros
from ..rulebook import Covers, LineTerms, Package, section_of
from . import company
from .billing import add_months, length
from .engine import Data, judge, with_steps

SECTION = "renovaciones"
# Cuentan lo aceptado y lo que sigue abierto, por lo que se ha reclamado. Lo rechazado no ha costado nada, y lo que
# investiga SIU va aparte: puede no pagarse nunca.
ACCEPTED = frozenset({"PAYMENT_PENDING", "PAYMENT_BLOCKED", "PAID"})
IGNORED = frozenset({"REJECTED"})
SIU = "SIU"
SAME = "Sin cambios que revisar: se propone renovar"


# --- Fechas ---------------------------------------------------------------------------------------------------------------
def notice_limit(expires: date) -> date:
    """Último día para comunicar que no se renueva: dos meses antes (artículo 22 de la Ley de Contrato de Seguro)."""
    year, month = (
        (expires.year, expires.month - 2) if expires.month > 2 else (expires.year - 1, expires.month + 10)
    )
    return date(year, month, min(expires.day, calendar.monthrange(year, month)[1]))


def is_due(expires: date, today: date, package: Package, starts: date | None = None) -> bool:
    """Una póliza temporal, de menos de un año, se acaba: no se renueva."""
    if package.renovaciones is None or (starts and length(starts, expires) < (12, 0)):
        return False
    return today <= expires <= today + timedelta(days=package.renovaciones.condiciones.buscar_con_dias)


def next_period(expires: date) -> tuple[date, date]:
    """El siguiente empieza al día siguiente y dura un año. Desde la versión 17 el final lo dice `contract.period`."""
    start = expires + timedelta(days=1)
    return start, start + timedelta(days=365)


def last_moment(expires: date) -> str:
    """El último minuto de la póliza, en la hora de la aseguradora."""
    return datetime.combine(expires, time(23, 59), ZoneInfo(config.TIMEZONE)).isoformat()


# --- Siniestros -------------------------------------------------------------------------------------------------------------
def claims_record(claims: Iterable[dict[str, Any]], policy: dict[str, Any]) -> ClaimsRecord:
    """Los del periodo que vence, según el día en que ocurrieron."""
    mine = [
        c
        for c in claims
        if policy["effective_from"] <= c["occurred"] <= policy["effective_to"] and c["status"] not in IGNORED
    ]
    counted = [c for c in mine if c["status"] != SIU]
    amount = round(sum(c["amount"] for c in counted), 2)
    return ClaimsRecord(
        count=len(counted),
        amount=amount,
        ratio=round(amount / (policy["premium"] * _years(policy)), 4),
        open=sum(c["status"] not in ACCEPTED for c in counted),
        siu=len(mine) - len(counted),
    )


def _years(policy: dict[str, Any]) -> int:
    """Años de prima que ha cubierto el periodo: una póliza puede durar varios."""
    start, end = (date.fromisoformat(policy[k]) for k in ("effective_from", "effective_to"))
    return max(1, round((end - start).days / 365.25))


def with_own_claims(enrichment: dict[str, Any], record: ClaimsRecord) -> dict[str, Any]:
    """La fuente externa puede no tener todavía lo que ya sabemos aquí. Cuenta el mayor, no la suma: es lo mismo dos veces."""
    lookups = enrichment.get("lookups") or {}
    found = lookups.get("siniestralidad")
    if not found or found.get("count", 0) >= record.count:
        return enrichment
    return {**enrichment, "lookups": {**lookups, "siniestralidad": {**found, "count": record.count}}}


# --- Datos de la póliza --------------------------------------------------------------------------------------------------------
AGE = "edad"  # el único dato que cambia solo con el tiempo
KNOWN, OLDER, MISSING = "Consta en la póliza", "Un año más que en la póliza", "la póliza no lo guarda"
AGED = "Los años que han pasado desde que empezó la póliza"
RENEWED, SAME_ACCOUNT = (
    "Un año desde que empieza el periodo nuevo",
    "Se mantiene la cuenta que ya tiene la póliza",
)
FROM_POLICY = (KNOWN, OLDER, AGED, MISSING, RENEWED, SAME_ACCOUNT)


def policy_extraction(policy: dict[str, Any], specs: Iterable[FieldSpec]) -> Extraction:
    """Los datos de la póliza como si los hubiera leído el Agente de extracción. Lo que no guarda se puede pedir."""
    known = {**policy["terms"], "tomador": policy["holder_name"], "nif": policy["holder_nif"]}
    start = next_period(date.fromisoformat(policy["effective_to"]))[0]
    known |= {
        "efecto": start.isoformat(),
        "vencimiento": add_months(start, 12).isoformat(),
        "forma_pago": (policy.get("billing") or {}).get("frequency"),
        "persona_asegurada": policy.get("insured_name"),
        "nif_asegurado": policy.get("insured_nif"),
        "beneficiarios": policy.get("beneficiaries"),
    }
    notes, years = {"vencimiento": RENEWED}, _years(policy)
    if policy.get("iban"):
        notes["iban_tomador"] = SAME_ACCOUNT  # el PAS la enseña enmascarada
    fields = {}
    for spec in specs:
        value, note = known.get(spec.name), notes.get(spec.name, KNOWN)
        if value is None:
            fields[spec.name] = Evidence(note=notes.get(spec.name, MISSING), gap=Gap.ABSENT)
            continue
        if spec.name == AGE:
            value, note = int(value) + years, OLDER if years == 1 else AGED
        fields[spec.name] = Evidence(value=value, confidence=1.0, verified=True, note=note)
    return Extraction(fields=fields)


def up_to_date(ex: Extraction, policy: dict[str, Any], specs: Iterable[FieldSpec]) -> Extraction:
    """La póliza puede cambiar mientras alguien decide. Lo que ha dicho el bróker o ha escrito una persona se queda."""
    fresh = policy_extraction(policy, specs).fields
    kept = {n: e for n, e in ex.fields.items() if e.note not in FROM_POLICY}
    return ex.model_copy(update={"fields": fresh | kept})


def renewed_terms(policy: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    """Lo que guardará la póliza: sus coberturas y sublímites de siempre, con los datos al día."""
    skip = {"tomador", "nif", "efecto", *CONTRACT}
    return {**policy["terms"], **{k: v for k, v in values.items() if k not in skip}}


# --- Propuesta ------------------------------------------------------------------------------------------------------------------
def _prices(terms: LineTerms) -> dict[float, float]:
    """Por cuánto se multiplica la prima con cada Franquicia que ofrece el Ramo."""
    return {terms.franquicia: 1.0} | {o.importe: o.vale for o in terms.otras_franquicias}


def chosen_covers(terms: dict[str, Any]) -> Covers:
    """Las que el bróker quitó o añadió en su Oferta, si un Suplemento no lo ha deshecho."""
    now = terms.get("coberturas", [])
    return Covers(
        removed=[c for c in terms.get("coberturas_quitadas", []) if c not in now],
        added=[c for c in terms.get("coberturas_anadidas", []) if c in now],
    )


def tariff(
    rating: Rating, added: int, package: Package, lob: str, deductible: float, covers: Covers | None = None
) -> Rating:
    """La tarifa es la de una póliza nueva, con sus coberturas y la Franquicia del Ramo. Una cobertura que añadió un
    Suplemento paga el mismo recargo que entonces, y otra Franquicia que eligió el bróker baja la prima igual que entonces.
    `covers`: las que cambió en su Oferta. Una añadida que el Ramo ya no ofrece paga el recargo de un Suplemento."""
    line = package.section(section_of(lob))
    covers = covers or Covers()
    steps = line.condiciones.cover_steps(covers)
    added += len(set(covers.added) - set(line.condiciones.every_cover))
    if added:
        factor = round(1 + line.prima.recargo_por_cobertura * added, 4)
        steps.append({"label": f"Coberturas añadidas en Suplementos ({added})", "factor": factor})
    if (factor := _prices(line.condiciones).get(deductible, 1.0)) != 1:
        steps.append({"label": f"Franquicia de {euros(deductible)}", "factor": factor})
    if not steps:
        return rating
    return with_steps(rating, steps, line.prima.prima_minima)


def options(
    premium: float, deductible: float, outcome: RenewalOutcome, package: Package, lob: str
) -> list[Quote]:
    """La prima con las demás Franquicias del Ramo. Una menor solo se ofrece si no deshace un cambio de condiciones y se
    sabe cuánto encarece: la de la póliza puede ser otra que el Ramo no tiene."""
    line = package.section(section_of(lob))
    prices = _prices(line.condiciones)
    now, less = prices.get(deductible, 1.0), deductible in prices and outcome == RenewalOutcome.RENEW
    return [
        Quote(deductible=d, premium=round(max(premium * x / now, line.prima.prima_minima), 2))
        for d, x in prices.items()
        if d > deductible or (d < deductible and less)
    ]


def propose(
    lob: str,
    ex: Extraction,
    enrichment: dict[str, Any],
    policy: dict[str, Any],
    record: ClaimsRecord,
    package: Package,
    renewal_rules: Package,
    minimum: float,
    added: int = 0,
) -> tuple[Rating | None, RenewalProposal, Decision]:
    """`package`: la tarifa y los criterios del Ramo. `renewal_rules`: los de renovación; solo son otras si la Compañía ha
    retirado el Ramo. `added`: coberturas que añadieron los Suplementos firmados."""
    rating, cover = company.underwrite(lob, ex, enrichment, package, minimum)
    if rating:
        rating = tariff(
            rating, added, package, lob, float(policy["deductible"]), chosen_covers(policy["terms"])
        )
    was = float(policy["premium"])
    moved = round(rating.premium / was - 1, 4) if rating else None
    verdict = judge(
        SECTION,
        renewal_rules,
        Data(
            {
                "ramo": section_of(lob),
                "siniestros": record.count,
                "importe_siniestros": record.amount,
                "siniestralidad": record.ratio,
                "siniestros_abiertos": record.open,
                "siniestros_en_siu": record.siu,
                # Con el pago fraccionado, que no quede ningún recibo vencido sin cobrar.
                "prima_cobrada": policy.get("up_to_date", policy.get("premium_paid_at") is not None),
                "prima_actual": was,
                "prima_tarifa": rating.premium if rating else None,
                "variacion_prima": moved,
            }
        ),
    )
    against = [f.reason for f in verdict.of("no_renovar")]
    if section_of(lob) not in renewal_rules.sections():
        against.insert(0, "La Compañía ya no ofrece este ramo")
    # Lo que hoy no se aceptaría como póliza nueva tampoco se renueva sin más.
    rejected = [
        r for r in cover.reasons if cover.route == Route.AUTO_REJECT or r.startswith(company.REJECTION)
    ]
    against += [r.removeprefix(company.REJECTION) for r in rejected]
    changes = verdict.of("cambiar")

    outcome = RenewalOutcome.LAPSE if against else RenewalOutcome.CHANGE if changes else RenewalOutcome.RENEW
    premium, deductible, loading = rating.premium if rating else None, float(policy["deductible"]), 0.0
    if outcome == RenewalOutcome.CHANGE:
        asked = [c for f in changes if (c := getattr(f.rule, "cambios", None))]
        loading = round(sum(c.recargo or 0 for c in asked), 4)
        deductible = max([deductible, *(c.franquicia for c in asked if c.franquicia is not None)])
        if premium is not None:
            premium = round(premium * (1 + loading), 2)
    proposal = RenewalProposal(
        outcome=outcome,
        premium_before=was,
        premium=premium,
        loading=loading,
        deductible_before=float(policy["deductible"]),
        deductible=deductible,
        claims=record,
        added=added,
        notice_limit=notice_limit(date.fromisoformat(policy["effective_to"])).isoformat(),
    )

    reasons = [f"Propuesta de no renovar. {r}" for r in against]
    if outcome == RenewalOutcome.CHANGE:
        reasons += [f"Propuesta de cambiar condiciones. {f.reason}" for f in changes]
    if cover.route == Route.HUMAN_REVIEW:
        reasons += [r for r in cover.reasons if r not in rejected]
    reasons += verdict.reviews()
    if reasons:
        return rating, proposal, Decision(route=Route.HUMAN_REVIEW, reasons=list(dict.fromkeys(reasons)))
    return rating, proposal, Decision(route=Route.AUTO_APPROVE, reasons=[SAME])


def lapse_blocker(today: date, limit: str, expires: str) -> str | None:
    """Por qué ya no se puede dejar de renovar. Una vez vencida, no queda nada que renovar."""
    day = date.fromisoformat(limit)
    if today <= day or today > date.fromisoformat(expires):
        return None
    return (
        f"El plazo para no renovar acabó el {day:%d/%m/%Y}, dos meses antes del vencimiento: "
        "ofrece la renovación"
    )
