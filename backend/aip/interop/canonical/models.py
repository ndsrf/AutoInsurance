"""Registro canónico: JSON propio con la semántica del Core Data Record de ACORD.

No es el esquema oficial de ACORD, que es para el mercado de Londres y exige licencia. Es estricto a propósito: por aquí
pasa todo lo que llega de un sistema ajeno, y lo que no se conoce se rechaza.
"""

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    WithJsonSchema,
    model_validator,
)

from .catalogs import (
    ChargeType,
    ClaimStatus,
    IdentificationType,
    Movement,
    PaymentFrequency,
    PolicyStatus,
    ReceiptStatus,
)

SCHEMA_VERSION = "1.0"


class Cdr(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


def _number(value: Any) -> Any:
    """Un importe es un número: «1.000» no se interpreta."""
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        raise ValueError("tiene que ser un número")
    return value


def _money(minimum: int | None) -> Any:
    schema: dict[str, Any] = {"type": "number", "multipleOf": 0.01}
    return Annotated[
        Decimal,
        BeforeValidator(_number),
        Field(max_digits=14, decimal_places=2, ge=minimum),
        PlainSerializer(float, when_used="json"),
        WithJsonSchema(schema | ({} if minimum is None else {"minimum": minimum})),
    ]


Money = _money(0)
SignedMoney = _money(None)


def _iso(value: Any) -> Any:
    """En JSON, una fecha es texto ISO. Un número se leería como segundos desde 1970."""
    if isinstance(value, bool | int | float):
        raise ValueError("tiene que ser una fecha ISO 8601")
    return value


Day = Annotated[date, BeforeValidator(_iso)]
Moment = Annotated[AwareDatetime, BeforeValidator(_iso)]
Id = Annotated[str, Field(min_length=1, max_length=60, pattern=r"^[\w.:/-]+$")]
Name = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^\x00-\x1f]*$")]
Text = Annotated[str, Field(max_length=500)]
Scalar = bool | float | str
Data = Annotated[dict[Annotated[str, Field(pattern=r"^[a-z_]\w{0,39}$")], Scalar], Field(max_length=60)]


class Identification(Cdr):
    type: IdentificationType
    number: str = Field(min_length=3, max_length=20, pattern=r"^[A-Z0-9-]+$")


class Party(Cdr):
    name: Name
    identification: Identification | None = None


class Organisation(Cdr):
    """Aseguradora o bróker. El código de la DGSFP falta mientras la Compañía no lo configure."""

    id: Id
    name: Name | None = None
    dgsfp_code: str | None = Field(default=None, pattern=r"^[A-Z0-9/ -]{4,22}$")


class Broker(Organisation):
    reference: str | None = Field(default=None, max_length=40)  # cómo llama él a la operación


class LineOfBusiness(Cdr):
    id: Id
    name: Name | None = None
    dgsfp_code: str | None = Field(default=None, pattern=r"^\d{3,4}$")


class Deductible(Cdr):
    amount: Money
    basis: Literal["PER_CLAIM"] = "PER_CLAIM"


class Coverage(Cdr):
    name: Name
    limit: Money | None = None


class Charge(Cdr):
    type: ChargeType
    name: Name
    amount: SignedMoney


class Premium(Cdr):
    """Lo que no cuadra se admite: quien lo exporta es quien lo rechaza, y dice por cuánto."""

    net: SignedMoney
    charges: list[Charge] = Field(default=[], max_length=20)
    total: SignedMoney

    @property
    def gap(self) -> Decimal:
        return self.total - self.net - sum((c.amount for c in self.charges), Decimal(0))


class _Period(Cdr):
    effective_from: Day
    effective_to: Day

    @model_validator(mode="after")
    def _ordered(self) -> "_Period":
        if self.effective_to < self.effective_from:
            raise ValueError("effective_to es anterior a effective_from")
        return self


class PolicyRef(Cdr):
    """Lo justo para saber de qué póliza se habla."""

    policy_id: Id
    line: LineOfBusiness
    insurer: Organisation
    broker: Broker
    inception_date: Day | None = None  # primer efecto: no cambia al renovar


class Policy(PolicyRef, _Period):
    status: PolicyStatus
    holder: Party
    insured: Party | None = None  # si no es el tomador
    beneficiaries: Text | None = None
    issued_at: Moment
    signed_at: Moment | None = None
    sum_insured: Money | None = None
    coverages: list[Coverage] = Field(default=[], max_length=60)
    deductible: Deductible
    premium: Premium  # la de todo el periodo
    annual_net_premium: Money
    payment_frequency: PaymentFrequency = PaymentFrequency.ANNUAL
    risk: Data = {}  # vacío en los seguros de personas: pueden ser datos de salud
    submission_id: Id | None = None


class Endorsement(Cdr):
    endorsement_id: Id
    policy: Policy  # como queda con el Suplemento
    effective_from: Day
    signed_at: Moment
    changes: Data
    premium_delta: SignedMoney


class Renewal(Cdr):
    renewal_id: Id
    policy: Policy  # el periodo nuevo
    signed_at: Moment


class Mismatch(Cdr):
    expected: Money
    received: Money


class Receipt(Cdr):
    receipt_id: Id
    policy: PolicyRef
    movement: Movement
    number: int = Field(ge=1, le=999)
    status: ReceiptStatus
    issued_at: Moment
    due_date: Day
    period_to: Day
    payment_frequency: PaymentFrequency
    premium: Premium
    paid_at: Moment | None = None
    mismatch: Mismatch | None = None


class Claim(Cdr):
    claim_id: Id
    policy: PolicyRef
    insured: Party
    status: ClaimStatus
    reported_at: Moment
    occurred_on: Day | None = None
    coverage: Name | None = None
    claimed_amount: Money | None = None
    payable_amount: Money | None = None
    updated_at: Moment


class ClaimPayment(Cdr):
    """Sin beneficiario ni cuenta: no hacen falta para saber que el siniestro está pagado."""

    payment_id: Id
    claim: Claim
    amount: Money
    paid_at: Moment


class Submission(Cdr):
    """Lo que pide un bróker. `data` lleva los campos propios del Ramo, con los nombres de `/ingest/schemas`."""

    submission_id: Id
    received_at: Moment
    broker: Broker
    line: LineOfBusiness
    holder: Party | None = None  # lo que falta se pide después: no se inventa
    insured: Party | None = None
    beneficiaries: Text | None = None
    payment_account: str | None = Field(default=None, pattern=r"^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$")
    sum_insured: Money | None = None
    effective_from: Day | None = None
    effective_to: Day | None = None
    payment_frequency: PaymentFrequency | None = None
    data: Data = {}


class QuoteOption(Cdr):
    deductible: Deductible
    annual_net_premium: Money
    total: Money | None = None


class Quote(_Period):
    quote_id: Id
    submission_id: Id
    line: LineOfBusiness
    insurer: Organisation
    broker: Broker
    holder: Party | None = None
    number: int = Field(ge=1)
    offered_at: Moment
    valid_until: Moment
    coverages: list[Coverage] = Field(default=[], max_length=60)
    deductible: Deductible
    premium: Premium
    annual_net_premium: Money
    options: list[QuoteOption] = Field(default=[], max_length=20)


def _known(name: str) -> str:
    if name not in ENTITIES:
        raise ValueError(f"no es una entidad del CDR: {', '.join(ENTITIES)}")
    return name


ENTITIES: dict[str, type[Cdr]] = {
    m.__name__: m for m in (Submission, Quote, Policy, Endorsement, Renewal, Receipt, Claim, ClaimPayment)
}
EntityName = Annotated[str, AfterValidator(_known), WithJsonSchema({"enum": list(ENTITIES)})]
