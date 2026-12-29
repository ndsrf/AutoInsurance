"""Quién puede decidir qué, y a quién le toca. Funciones puras: ni cola ni base de datos (ADR 007)."""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass

from .. import lines
from ..contracts import Action, Approval, Authority, Role
from ..money import euros
from ..products import LABELS

# Un Suplemento usa el ramo de su póliza.
LOBS = tuple(LABELS)
# Áreas con autorización propia y el rol que hace falta en cada una.
AREAS = LABELS | {"CLAIM": "siniestros", "PAYOUT": "pagos", "PREMIUM": "cobro de primas"}
ROLE_OF = dict.fromkeys(LOBS, Role.UNDERWRITER) | {
    "CLAIM": Role.CLAIMS,
    "PAYOUT": Role.FINANCE,
    "PREMIUM": Role.FINANCE,
}


class AuthorityExceeded(ValueError):
    pass


@dataclass(frozen=True)
class Candidate:
    authority: Authority
    load: int


def role_for(area: str | None) -> Role:
    """Los Ramos configurables son de suscripción, como Property y Life."""
    return ROLE_OF.get(area or "", Role.UNDERWRITER)


def area_label(area: str) -> str:
    return AREAS.get(area) or lines.label(area)


def in_area(limits: dict[str, float], area: str | None) -> float:
    """Límite en el área. Sin ramo todavía (póliza sin localizar), el mayor que tenga en suscripción."""
    return (
        limits.get(area, 0)
        if area
        else max((v for a, v in limits.items() if role_for(a) == Role.UNDERWRITER), default=0)
    )


def _eur(amount: float) -> str:
    """Con céntimos solo si los hay: si no, un límite y una suma apenas mayor se leerían iguales."""
    return euros(amount, 0 if amount == int(amount) else 2)


def denial(who: Authority, area: str | None, amount: float | None = None) -> str | None:
    """Por qué esta persona no puede actuar. Con `amount`, además tiene que caber en su límite."""
    where = area_label(area) if area else "ningún ramo"
    if who.limit <= 0:
        return f"{who.name} no tiene autorización en {where}"
    if amount is not None and amount > who.limit:
        return (
            f"{who.name} puede aprobar hasta {_eur(who.limit)} en {where} "
            f"y este Expediente es de {_eur(amount)}"
        )
    return None


def assert_limits(approvals: Sequence[Approval], amount: float) -> None:
    """Última comprobación antes del efecto externo, como `assert_signatures`."""
    for a in approvals:
        if a.action == Action.APPROVE and (a.limit or 0) < amount:
            raise AuthorityExceeded(f"La firma de {a.sub} no cubre {_eur(amount)}")


def effort(reasons: int, required: int, seconds_left: float | None) -> int:
    """Lo que pesa un Expediente pendiente: su dificultad y lo cerca que está su plazo."""
    urgency = 0
    if seconds_left is not None and seconds_left < 3600:
        urgency = 3 if seconds_left <= 0 else 2
    return 1 + min(reasons, 3) + (2 if required > 1 else 0) + urgency


def eligible(c: Candidate, amount: float, exclude: Collection[str]) -> bool:
    who = c.authority
    return who.available and who.sub not in exclude and 0 < who.limit >= amount


def choose(
    candidates: Iterable[Candidate], amount: float, exclude: Collection[str] = (), keep: str | None = None
) -> Authority | None:
    """La persona con menos carga de las que pueden llevarlo. Quien ya lo tiene, lo conserva si puede.

    A igual carga, el límite más bajo: así quedan libres los altos para quien los necesita.
    """
    able = [c for c in candidates if eligible(c, amount, exclude)]
    if mine := next((c for c in able if c.authority.sub == keep), None):
        return mine.authority
    best = min(able, key=lambda c: (c.load, c.authority.limit, c.authority.sub), default=None)
    return best.authority if best else None
