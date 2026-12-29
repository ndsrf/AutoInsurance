"""Quién puede decidir qué, y a quién le toca. Funciones puras: ni cola ni base de datos (ADR 007)."""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass

from ..contracts import Action, Approval, Authority
from ..money import euros
from ..products import LABELS

# Ramos con autorización propia. Un Suplemento usa el de su póliza.
LOBS = tuple(LABELS)


class AuthorityExceeded(ValueError):
    pass


@dataclass(frozen=True)
class Candidate:
    authority: Authority
    load: int


def in_lob(limits: dict[str, float], lob: str | None) -> float:
    """Límite en el ramo. Sin ramo todavía (póliza sin localizar), el mayor que tenga la persona."""
    return limits.get(lob, 0) if lob else max(limits.values(), default=0)


def denial(who: Authority, lob: str | None, amount: float | None = None) -> str | None:
    """Por qué esta persona no puede actuar. Con `amount`, además tiene que caber en su límite."""
    where = LABELS[lob] if lob else "ningún ramo"
    if who.limit <= 0:
        return f"{who.name} no tiene autorización en {where}"
    if amount is not None and amount > who.limit:
        return (
            f"{who.name} puede aprobar hasta {euros(who.limit, 0)} en {where} "
            f"y este Expediente es de {euros(amount, 0)}"
        )
    return None


def assert_limits(approvals: Sequence[Approval], amount: float) -> None:
    """Última comprobación antes del efecto externo, como `assert_signatures`."""
    for a in approvals:
        if a.action == Action.APPROVE and (a.limit or 0) < amount:
            raise AuthorityExceeded(f"La firma de {a.sub} no cubre {euros(amount, 0)}")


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
