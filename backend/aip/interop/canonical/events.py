"""Hechos del negocio, en sobres CloudEvents 1.0."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from .catalogs import Block
from .models import (
    SCHEMA_VERSION,
    Cdr,
    Claim,
    ClaimPayment,
    Endorsement,
    Id,
    Moment,
    Policy,
    Quote,
    Receipt,
    Renewal,
    Submission,
)

EVENTS: dict[str, type[Cdr]] = {
    "submission.received": Submission,
    "quote.offered": Quote,
    "policy.bound": Policy,
    "endorsement.issued": Endorsement,
    "policy.renewed": Renewal,
    "receipt.issued": Receipt,
    "receipt.paid": Receipt,
    "receipt.mismatched": Receipt,
    "claim.opened": Claim,
    "claim.paid": ClaimPayment,
}
EventType = Literal[
    "submission.received",
    "quote.offered",
    "policy.bound",
    "endorsement.issued",
    "policy.renewed",
    "receipt.issued",
    "receipt.paid",
    "receipt.mismatched",
    "claim.opened",
    "claim.paid",
]
# Los dos primeros no son movimientos de cartera: EIAC no los lleva.
BLOCK_OF = {
    "policy": Block.POLICIES,
    "endorsement": Block.POLICIES,
    "receipt": Block.RECEIPTS,
    "claim": Block.CLAIMS,
}


def block_of(event_type: str) -> Block | None:
    return BLOCK_OF.get(event_type.split(".")[0])


class CloudEvent(Cdr):
    """`id` es la Clave de idempotencia: el mismo hecho lleva siempre la misma."""

    specversion: Literal["1.0"] = "1.0"
    id: Annotated[str, Field(min_length=1, max_length=200)]
    source: Annotated[str, Field(min_length=1, max_length=200)]
    type: EventType
    subject: Id
    time: Moment
    datacontenttype: Literal["application/json"] = "application/json"
    dataschema: str = Field(max_length=200)
    companyid: Id  # atributos de extensión: CloudEvents solo admite minúsculas y cifras
    brokerid: Id
    data: dict[str, Any]

    @model_validator(mode="after")
    def _entity(self) -> "CloudEvent":
        self.entity()
        return self

    def entity(self) -> Cdr:
        return EVENTS[self.type].model_validate(self.data)


def wrap(
    type_: str, subject: str, entity: Cdr, *, key: str, time: datetime, company: str, broker: str
) -> CloudEvent:
    return CloudEvent(
        id=key,
        source=f"/aip/{company}",
        type=type_,
        subject=subject,
        time=time,
        dataschema=f"/interop/cdr/schemas/{EVENTS[type_].__name__}?version={SCHEMA_VERSION}",
        companyid=company,
        brokerid=broker,
        data=entity.model_dump(mode="json", exclude_none=True),
    )
