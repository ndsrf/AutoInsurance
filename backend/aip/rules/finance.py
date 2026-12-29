"""Controles financieros deterministas."""

import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .. import config
from ..contracts import Action, Approval, Role

RULES_ENGINE = "motor-de-reglas"  # quien aprueba un siniestro sin que lo vea nadie


class FourEyesViolation(ValueError):
    pass


def business_day(moment: datetime) -> str:
    """El tope diario se cuenta por días naturales en la zona horaria del negocio."""
    return moment.astimezone(ZoneInfo(config.TIMEZONE)).date().isoformat()


def valid_iban(iban: str) -> bool:
    s = re.sub(r"\s", "", iban).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", s) or (s[:2] == "ES" and len(s) != 24):
        return False
    digits = "".join(str(int(ch, 36)) for ch in s[4:] + s[:4])
    return int(digits) % 97 == 1


def mask_iban(iban: str) -> str:
    return f"{iban[:4]}...{iban[-4:]}"


def payout_key(claim_id: str, step: str = "v1") -> str:
    """Clave determinista: un reintento nunca genera un segundo pago."""
    return f"payout-{claim_id}-{step}"


def check_second_pair_of_eyes(
    previous: Sequence[Approval], sub: str, roles: Sequence[str], allowed: Sequence[Role]
) -> None:
    """Valida una firma nueva contra las ya registradas."""
    if not set(roles) & set(allowed):
        raise FourEyesViolation(f"El rol de {sub} no permite firmar esta operación")
    if any(a.sub == sub for a in previous):
        raise FourEyesViolation(f"{sub} ya firmó: la segunda firma debe ser de otra persona")


def assert_signatures(approvals: Sequence[Approval], required: int) -> None:
    """Última comprobación antes del efecto externo."""
    signers = {a.sub for a in approvals if a.action == Action.APPROVE}
    if len(signers) < required:
        raise FourEyesViolation(f"Hay {len(signers)} firmas distintas y hacen falta {required}")


def payout_blockers(check: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Separa lo que impide pagar de lo que solo obliga a pasar por 4 ojos."""
    hard, soft = [], []
    if check["claim_status"] not in ("APPROVED", "PAYMENT_PENDING"):
        hard.append(f"El siniestro no está aprobado ({check['claim_status']})")
    if not check["iban_valid"]:
        hard.append("IBAN no válido")
    if check["sanctioned"]:
        hard.append("El beneficiario figura en listas sancionadoras")
    if check["holder_match"] is False:
        hard.append("El titular de la cuenta no coincide con el beneficiario")
    elif check["holder_match"] is None:
        soft.append("El banco no confirma la titularidad de la cuenta")
    return hard, soft


def reconcile(expected: float, received: float, tolerance: float) -> tuple[bool, float]:
    diff = round(received - expected, 2)
    return abs(diff) <= tolerance, diff
