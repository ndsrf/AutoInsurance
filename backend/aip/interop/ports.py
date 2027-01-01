"""Puertos: lo que tiene que saber hacer quien traduce o transporta. El dominio solo conoce esto."""

from collections.abc import Mapping, Sequence
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from .canonical.events import CloudEvent
from .canonical.models import Cdr


class DeliveryAck(BaseModel):
    """Lo que contesta quien recibe. `REJECTED` es definitivo: lo pasajero es una excepción."""

    status: Literal["ACCEPTED", "REJECTED"]
    reference: str | None = None
    errors: list[str] = []


class TranslationError(ValueError):
    """No se puede traducir. `problems` dice por qué, sin repetir el contenido."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class InboundTranslator(Protocol):
    async def to_cdr(self, payload: Any, *, key: str) -> Cdr: ...


class OutboundTranslator(Protocol):
    """Eventos canónicos -> el documento de un estándar."""

    def translate(self, events: Sequence[CloudEvent]) -> str: ...


class TransportConnector(Protocol):
    async def deliver(self, name: str, content: bytes, meta: Mapping[str, Any]) -> DeliveryAck: ...

    async def acknowledgement(self, name: str) -> DeliveryAck | None: ...
