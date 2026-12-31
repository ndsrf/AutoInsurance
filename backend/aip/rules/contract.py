"""Duración, pago y personas del contrato: qué se ofrece y qué tiene que ver alguien antes (ADR 027).

Lo que no dice la solicitud no se supone en silencio: la Oferta lo escribe y el bróker lo acepta.
"""

from datetime import date
from typing import Any

from ..contracts import BillingTerms, Charge, Evidence, Extraction, Gap
from ..llm.schemas import contract_specs
from ..rulebook import Line
from .billing import add_months, length, moved, spoken
from .finance import mask_iban, valid_iban
from .form import has_contract, other_insured
from .underwriting import risk_values, sure, unverified

YEAR = 12
MAX_YEARS = 10  # artículo 22 de la Ley de Contrato de Seguro. No rige en los de vida
HOLDER, NO_ONE = "El tomador", "Sin designar"
CONSENT = (
    "La persona asegurada no es el tomador: comprueba que ha dado su consentimiento por escrito "
    "(artículo 83 de la Ley de Contrato de Seguro)"
)


def _day(value: Any) -> date | None:
    return date.fromisoformat(value) if value else None


def blocker(ex: Extraction, line: Line) -> str | None:
    """Lo que impide ofrecer nada, lo apruebe quien lo apruebe."""
    v = risk_values(ex) if has_contract(ex) else {}
    start, end = _day(v.get("efecto")), _day(v.get("vencimiento"))
    if end and not start:
        return "Falta la fecha de efecto: sin ella no se sabe cuánto dura la póliza"
    if start and end:
        if end <= start:
            return "El vencimiento tiene que ser posterior a la fecha de efecto"
        if not line.on_people and length(start, end) > (MAX_YEARS * YEAR, 0):
            return f"Una póliza no puede durar más de {MAX_YEARS} años"
    if (asked := v.get("forma_pago")) and asked not in line.condiciones.payments:
        return f"Este ramo no admite el pago {asked}: elige otra forma de pago"
    if (iban := v.get("iban_tomador")) and not valid_iban(str(iban)):
        return "El IBAN del tomador no es válido: corrígelo"
    return None


def reviews(ex: Extraction, line: Line, minimum: float) -> list[str]:
    """Por qué lo tiene que ver una persona."""
    if not has_contract(ex):
        return []
    v, out = risk_values(ex), []
    for spec in contract_specs(line.on_people):
        f = ex.fields.get(spec.name, Evidence())
        if spec.critical:
            continue  # ya lo miran las dudas de lo imprescindible
        if f.value is not None and not sure(ex, spec.name, minimum):
            out.append(unverified(spec, f))
        elif f.value is None and f.gap == Gap.UNCLEAR:
            out.append(unverified(spec, f))
    if why := blocker(ex, line):
        out.append(why)
    elif v.get("vencimiento"):
        start, end = date.fromisoformat(v["efecto"]), date.fromisoformat(v["vencimiento"])
        allowed = line.condiciones.duracion_meses
        lasts = length(start, end)
        if not (allowed.minimo, 0) <= lasts <= (allowed.maximo, 0):
            out.append(
                f"La póliza duraría {spoken(start, end)}, fuera de lo que este ramo admite sin revisión"
            )
    if line.on_people and other_insured(v):
        out.append(CONSENT)
    return out


def period(ex: Extraction, start: date) -> date:
    """El vencimiento si la póliza empieza ese día. Sin otra cosa pedida, un año."""
    asked, end = _day(ex.val("efecto")), _day(ex.val("vencimiento"))
    return moved(asked, end, start) if asked and end else add_months(start, YEAR)


def payment(ex: Extraction, line: Line) -> BillingTerms:
    terms, asked = line.condiciones, ex.val("forma_pago") or "anual"
    return BillingTerms(
        frequency=asked,
        surcharge=terms.payments[asked],
        charges=[Charge(name=c.nombre, base=c.sobre, rate=c.vale) for c in terms.impuestos],
    )


def described(ex: Extraction, line: Line, account: str | None = None) -> list[tuple[str, str]]:
    """Las personas y la cuenta, como las lee el bróker. `account`: la que ya tiene la póliza, enmascarada."""
    insured, iban = ex.val("persona_asegurada"), ex.val("iban_tomador")
    out = []
    if insured or line.on_people:
        out.append(("Persona asegurada", str(insured or HOLDER)))
    if line.on_people:
        out.append(("Beneficiarios", str(ex.val("beneficiarios") or NO_ONE)))
    if iban or account:
        out.append(("Domiciliación", mask_iban(str(iban)) if iban else str(account)))
    return out


def parties(ex: Extraction) -> dict[str, Any]:
    """Lo que recibe el PAS, con sus nombres."""
    return {
        "insured_name": ex.val("persona_asegurada"),
        "insured_nif": ex.val("nif_asegurado"),
        "beneficiaries": ex.val("beneficiarios"),
        "iban": ex.val("iban_tomador"),
    }
