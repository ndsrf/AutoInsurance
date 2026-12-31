"""Contratos compartidos por gateway, workflows y activities."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from . import lines
from .rulebook import Package


class Kind(StrEnum):
    """Los tipos fijos. Un Ramo abre Expedientes con el suyo: ver `lines.py`."""

    PROPERTY = "PROPERTY"
    LIFE = "LIFE"
    ENDORSEMENT = "ENDORSEMENT"
    CLAIM = "CLAIM"
    PAYOUT = "PAYOUT"
    PREMIUM = "PREMIUM"
    RENEWAL = "RENEWAL"


KindCode = Annotated[str, StringConstraints(pattern=lines.KIND)]


class Channel(StrEnum):
    EMAIL = "EMAIL"
    SFTP = "SFTP"
    API_DOC = "API_DOC"
    API_JSON = "API_JSON"
    INTERNAL = "INTERNAL"


class Route(StrEnum):
    AUTO_APPROVE = "AUTO_APPROVE"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    AUTO_REJECT = "AUTO_REJECT"
    SIU = "SIU"


class Queue(StrEnum):
    UNDERWRITING = "UNDERWRITING"
    CLAIMS = "CLAIMS"
    FINANCE = "FINANCE"


class Role(StrEnum):
    UNDERWRITER = "underwriter"
    SENIOR_UNDERWRITER = "senior_underwriter"
    CLAIMS = "claims_handler"
    SENIOR_CLAIMS = "senior_claims"
    FINANCE = "finance"
    SENIOR_FINANCE = "senior_finance"
    GOVERNANCE = "ai_governance"
    BROKER = "broker"
    SUPERUSER = "superuser"  # lo ve todo y gestiona usuarios; no decide


class Action(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    REQUEST_INFO = "REQUEST_INFO"
    SEND_TO_SIU = "SEND_TO_SIU"
    # Lo que contesta el bróker a una Oferta, cuando lo registra una persona. Van por `record_answer`.
    ACCEPT_OFFER = "ACCEPT_OFFER"
    DECLINE_OFFER = "DECLINE_OFFER"


class Identity(BaseModel):
    sub: str
    name: str = ""
    roles: list[str] = []


class Person(BaseModel):
    sub: str
    name: str


class Authority(Person):
    """Lo que una persona puede decidir en un ramo. Con límite 0, nada."""

    limit: float = 0
    available: bool = True


class DocType(StrEnum):
    """Qué es un documento de un envío."""

    APPLICATION = "APPLICATION"  # solicitud, parte, suplemento o justificante
    MEDICAL = "MEDICAL"
    REPORT = "REPORT"
    INVOICE = "INVOICE"
    NO_DATA = "NO_DATA"  # condiciones generales, logotipos: se guarda y no se lee
    OTHER = "OTHER"


class StepUse(BaseModel):
    """Versión de IA que hizo una clasificación o un paso de la lectura."""

    agent_id: str
    version: str
    provider: str
    model: str
    prompt_version: str


class TypeProposal(BaseModel):
    """Lo que dice la Clasificación. Sin `type`, no lo sabe."""

    type: DocType | None = None
    kind: KindCode | None = None  # el trámite, si es una solicitud
    confidence: float = 0.0
    cited: bool = False  # la cita está en la página que dice
    # Una segunda llamada confirma que no lleva datos: es lo único que se aparta sin leerlo.
    confirmed: bool = False
    orders: list[str] = []  # frases del documento que intentan mandar en la IA
    health: bool | None = None  # si lleva datos de salud. None: nadie lo ha mirado
    reference: str | None = None  # cómo llama el bróker a esta solicitud
    identity: dict[str, str] = {}  # lo que la distingue de otra del mismo cliente
    why: str = ""
    step: StepUse


class SortedBy(StrEnum):
    CODE = "CODE"  # un Formato conocido, o nada que leer
    AI = "AI"
    NOBODY = "NOBODY"  # la IA no ha respondido: lo dice una persona
    RESERVE = "RESERVE"  # las palabras del documento. Solo en Expedientes antiguos


class Sorting(BaseModel):
    """Quién dijo qué es un documento. No lleva la cita: podría nombrar a alguien."""

    by: SortedBy
    why: str = ""
    doubt: str | None = None  # por qué no se ha dado por bueno
    proposed: DocType | None = None  # lo que parecía, aunque se dude
    proposed_kind: KindCode | None = None
    confidence: float | None = None
    health: bool | None = None
    step: StepUse | None = None


class DocumentRef(BaseModel):
    """Claim Check: por Temporal solo viajan el URI y el hash."""

    uri: str
    sha256: str
    filename: str
    pages: int = 0
    type: DocType | None = None
    sorting: Sorting | None = None


class Enclosure(BaseModel):
    """Lo que ha dado de sí un documento que acompaña a la solicitud."""

    document: DocumentRef
    at: str
    attachment: bool = True
    fields: list[str] = []  # datos que ha aportado o aclarado
    problem: str | None = None  # por qué no se ha leído


class CaseInput(BaseModel):
    case_id: str
    kind: KindCode
    channel: Channel
    broker_id: str
    document: DocumentRef | None = None
    attachments: list[DocumentRef] = []  # los demás documentos del envío
    structured: dict[str, Any] | None = None
    force_qa: bool = False
    sla_seconds: int | None = None


class Gap(StrEnum):
    """Por qué un dato está vacío. Al bróker solo se le pide lo que no está."""

    ABSENT = "ABSENT"
    BLANK = "BLANK"  # el documento pregunta y no contesta
    UNCLEAR = "UNCLEAR"  # puede estar, pero no se ha entendido


class Evidence(BaseModel):
    value: Any = None
    confidence: float = 0.0
    page: int | None = None
    quote: str | None = None
    verified: bool = False
    note: str | None = None
    gap: Gap | None = None
    source: int = 0  # 0, la solicitud; n, el documento n de las respuestas del bróker


class ReadFormat(StrEnum):
    STANDARD = "STANDARD"  # el conocido: lo lee el código
    CHANGED = "CHANGED"  # lleva el título conocido, pero no encaja
    OTHER = "OTHER"
    SCANNED = "SCANNED"  # alguna página ha necesitado OCR
    EMAIL = "EMAIL"  # el texto de un correo


class Reading(BaseModel):
    """Cómo se ha entendido el PDF, antes de decidir nada con sus datos."""

    format: ReadFormat
    name: str | None = None  # formato conocido que se ha reconocido
    differences: list[str] = []  # en qué no encaja con él
    only_gaps: bool = False  # las diferencias son solo datos que no están
    ocr_pages: list[int] = []
    unread_pages: list[int] = []


class Extraction(BaseModel):
    fields: dict[str, Evidence] = {}
    reading: Reading | None = None
    # Lo que dice una respuesta del bróker y contradice un dato fiable. Elige una persona.
    conflicts: dict[str, Evidence] = {}
    summary: str = ""
    injection_flags: list[str] = []
    redacted: dict[str, int] = {}
    provider: str = "mock"
    model: str = ""
    prompt_version: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    steps: list[StepUse] = []
    located: list[str] = []  # campos para los que la Ingesta encontró un fragmento

    def val(self, name: str) -> Any:
        f = self.fields.get(name)
        return f.value if f else None


class AgentConfig(BaseModel):
    """Configuración inmutable que se fija al iniciar cada expediente."""

    agent_id: str
    version: str
    prompt_version: str
    provider: str
    model: str
    fallback_provider: str | None = None
    fallback_model: str | None = None
    prompt_template: str
    tool_allowlist: list[str] = []
    thresholds: dict[str, float] = {}
    shadow_version: str | None = None
    shadow_thresholds: dict[str, float] | None = None
    responsible: Person | None = None  # quien responde de lo que decide sin intervención
    # Versión de la Ingesta, fijada a la vez. Sin ella, un solo paso lee e interpreta: así siguen
    # los Expedientes que ya estaban abiertos cuando se separaron.
    ingestion: AgentConfig | None = None
    # Comprueba lo que propone este agente. Sin ella, lo que no se lee literalmente queda sin verificar.
    verification: AgentConfig | None = None
    # Oculta los datos personales antes de que este agente vea el texto.
    privacy: AgentConfig | None = None

    @property
    def helpers(self) -> list[AgentConfig]:
        return [c for c in (self.ingestion, self.verification, self.privacy) if c]


class ActivityRate(BaseModel):
    """Tasa por mil de las actividades que contienen este texto. Gana la primera que coincide."""

    activity: str
    rate: float

    @field_validator("activity")
    @classmethod
    def _plain(cls, v: str) -> str:
        return v.strip().lower()


class ProductTerms(BaseModel):
    activity_rates: list[ActivityRate] = []
    factors: dict[str, float]
    coverages: list[str]
    deductible: float


class ProductConfig(BaseModel):
    """Versión de producto que se fija al iniciar cada expediente de suscripción."""

    lob: str
    version: str
    terms: ProductTerms
    responsible: Person | None = None


class RulesConfig(BaseModel):
    """Versión del paquete de reglas que se fija al iniciar cada expediente."""

    version: str
    package: Package
    responsibles: dict[str, Person] = {}  # por sección del paquete


class ChangeRules(BaseModel):
    """Pasar un Expediente abierto a la versión de reglas en vigor."""

    reason: str


class Cause(StrEnum):
    """Por qué se ha corregido un dato. Solo lo que la IA leyó mal enseña algo."""

    MISREAD = "MISREAD"
    CHANGED = "CHANGED"  # el documento decía otra cosa y ya no vale
    WRONG_DOCUMENT = "WRONG_DOCUMENT"


class Lesson(BaseModel):
    """Una corrección, tal como la ve el agente de Aprendizaje: anonimizada y sin decir de qué Expediente es."""

    id: int
    read: str = ""  # de dónde sacó la IA el valor
    right: str = ""  # dónde estaba el bueno
    # Solo para el código: no se envían al modelo.
    document: str = ""
    by: str = ""


class ChangePart(StrEnum):
    """El cambio más pequeño que arregla un fallo repetido. Los tres primeros son Indicaciones de lectura."""

    ALSO = "tambien_aparece_como"
    UNLIKE = "no_confundir_con"
    HOW = "como_leerlo"
    PROMPT = "prompt"
    NONE = "nada"


class Change(BaseModel):
    part: ChangePart
    texts: list[str] = []
    why: str = ""


class Decision(BaseModel):
    route: Route
    reasons: list[str] = []


class Rating(BaseModel):
    premium: float
    classified: bool = True  # False: la tarifa no tiene tasa para la actividad
    risk_profile: str
    breakdown: list[dict[str, Any]] = []


class LookupChoice(BaseModel):
    """Lo que propone el agente de Investigación en cada vuelta."""

    action: Literal["LOOKUP", "FINISH"]
    tool: str = ""
    argument: str = ""
    why: str = ""


class LookupStep(BaseModel):
    tool: str
    argument: str = ""
    why: str = ""
    refused: str | None = None  # por qué no se hizo
    result: dict[str, Any] | None = None


class ResearchEnd(StrEnum):
    DONE = "DONE"
    MAX_LOOKUPS = "MAX_LOOKUPS"
    MAX_TOKENS = "MAX_TOKENS"
    MAX_TIME = "MAX_TIME"
    PAUSED = "PAUSED"
    FAILED = "FAILED"


class Research(BaseModel):
    version: str  # del agente que eligió las Consultas
    steps: list[LookupStep] = []
    end: ResearchEnd = ResearchEnd.FAILED


class Fit(BaseModel):
    """Con qué palabras de las reglas de la Compañía encaja un texto, según el agente de Encaje."""

    text: str
    asked: list[str]  # las palabras por las que se preguntó
    terms: list[str] | None = None  # None: nadie ha contestado


class ClaimsRecord(BaseModel):
    """Los siniestros de una póliza en el periodo que vence. Solo cifras: quien suscribe no ve los siniestros."""

    count: int = 0
    amount: float = 0  # lo pagado y lo que sigue abierto
    ratio: float = 0  # importe entre la prima del periodo
    open: int = 0
    siu: int = 0  # derivados a SIU: no cuentan en lo anterior


class RenewalOutcome(StrEnum):
    RENEW = "RENEW"
    CHANGE = "CHANGE"  # con recargo o con otra Franquicia
    LAPSE = "LAPSE"  # no renovar


class RenewalProposal(BaseModel):
    """Lo que proponen las reglas. Con `LAPSE`, la prima es la que saldría si una persona decide renovar."""

    outcome: RenewalOutcome
    premium_before: float
    premium: float | None = None  # None: falta un dato para calcularla
    loading: float = 0  # recargo ya incluido, en proporción
    deductible_before: float
    deductible: float
    claims: ClaimsRecord
    added: int = 0  # coberturas que añadieron los Suplementos: pagan su recargo
    notice_limit: str  # después de ese día ya no se puede dejar de renovar


class Place(BaseModel):
    """Dónde enseñar una cita en el visor del portal."""

    source: int = 0  # como en `Evidence`
    page: int
    quote: str | None = None


class Source(BaseModel):
    """Algo que consta en el Expediente y en lo que se puede apoyar una respuesta (ADR 025)."""

    id: str  # H1, H2… lo que ha anotado la plataforma; D0.1 la página 1 del documento 0
    title: str
    text: str
    place: Place | None = None

    @property
    def is_document(self) -> bool:
        return self.id.startswith("D")


class Outcome(StrEnum):
    ANSWERED = "ANSWERED"
    NOT_FOUND = "NOT_FOUND"  # el Expediente no lo dice
    DECISION = "DECISION"  # se pide decidir, recomendar o hacer algo: eso es de una persona
    UNSUPPORTED = "UNSUPPORTED"  # ha contestado, pero nada de lo que dice se sostiene


class Quoted(BaseModel):
    source: str
    title: str
    quote: str
    place: Place | None = None


class Statement(BaseModel):
    text: str
    quotes: list[Quoted]


class Answer(BaseModel):
    outcome: Outcome
    statements: list[Statement] = []
    dropped: int = 0  # frases que no se enseñan porque su cita no las respalda
    step: StepUse


class ReviewRequest(BaseModel):
    action: Action
    justification: str = ""
    adjusted_premium: float | None = None
    fields: list[str] = []  # datos que se piden al bróker con REQUEST_INFO


class BrokerRequest(BaseModel):
    """Última petición enviada al bróker."""

    fields: list[str]
    text: str
    automatic: bool
    at: str
    due_at: str


class BrokerReply(BaseModel):
    broker_id: str
    documents: list[DocumentRef]
    offer: int | None = None  # la última Oferta que había salido al llegar. Lo anota el workflow


class Charge(BaseModel):
    """Un impuesto o recargo que se cobra con la prima. `rate`, en proporción a su base y por año."""

    name: str
    base: Literal["prima", "suma"]
    rate: float


class BillingTerms(BaseModel):
    """Cómo se paga: de aquí salen los recibos (`rules/billing.py`)."""

    frequency: Literal["anual", "semestral", "trimestral", "mensual"] = "anual"
    surcharge: float = 0  # recargo por fraccionar, en proporción a la prima neta
    charges: list[Charge] = []


class Receipt(BaseModel):
    number: int
    due: str
    net: float
    surcharge: float
    taxes: float
    total: float
    paid_at: str | None = None  # lo anota el PAS


class Billing(BillingTerms):
    """Los recibos de todo el contrato y lo que suman."""

    net: float
    fractioning: float
    taxes: list[tuple[str, float]]
    total: float
    receipts: list[Receipt]


class Quote(BaseModel):
    """Lo que cuesta la póliza con una Franquicia."""

    deductible: float
    premium: float
    total: float | None = None  # con recargos e impuestos, durante todo el contrato. Desde la versión 17


class Changeable(BaseModel):
    """Lo que el bróker puede cambiar en una Oferta sin que lo vea nadie. Sale de las reglas del Ramo."""

    dates: tuple[str, str] | None = None  # entre qué días puede empezar
    payments: list[str] = []
    remove: list[str] = []
    add: list[str] = []


class Proposal(BaseModel):
    """Lo que se quiere ofrecer. No supone que sea una solicitud nueva."""

    title: str  # «Oferta para su solicitud»
    premium: float
    deductible: float
    options: list[Quote] = []  # las demás Franquicias que puede elegir sin volver a preguntar a nadie
    coverages: list[str] = []
    lines: list[tuple[str, str]] = []  # el resto de las condiciones, ya escritas
    effective_from: str
    effective_to: str | None = None  # desde la versión 17, con lo que hace falta para calcular los recibos
    sum_insured: float = 0
    payment: BillingTerms | None = None
    valid_days: int = 30
    valid_to: str | None = None  # nunca más allá de este momento, en ISO y con zona horaria
    automatic: bool = False  # la aprueban las reglas, sin una persona
    until_then: str = "No emitimos la póliza hasta que acepte."
    changeable: Changeable | None = None  # desde la versión 18, en una solicitud

    def priced(self) -> dict[float, float]:
        return {self.deductible: self.premium} | {q.deductible: q.premium for q in self.options}


class OfferStatus(StrEnum):
    SENT = "SENT"
    REPLACED = "REPLACED"  # ha salido otra después
    ACCEPTED = "ACCEPTED"
    DECLINED = "DECLINED"
    EXPIRED = "EXPIRED"
    WITHDRAWN = "WITHDRAWN"


class OfferPoint(BaseModel):
    """Algo que el bróker añade a su respuesta y que hay que atender antes de emitir."""

    kind: Literal["CHANGE", "CONDITION", "QUESTION"]
    quote: str


class OfferChange(BaseModel):
    """Un cambio de los que las reglas pueden admitir, con el valor que pide. Si se admite lo dice `rules/changes.py`."""

    kind: Literal["DATE", "PAYMENT", "ADD", "REMOVE"]
    value: str  # el día en ISO, la forma de pago o el nombre de la cobertura
    quote: str


class OfferReading(BaseModel):
    """Lo que el agente de Ofertas entiende de una respuesta. No decide: lo hace `rules/offers.py`."""

    intent: Literal["ACCEPT", "DECLINE", "CHANGE", "OTHER"] = "OTHER"
    quote: str = ""  # la frase que lo dice. Vacía si la que dio el agente no está en el texto
    deductible: float | None = None  # la Franquicia que pide, con su cifra en el texto
    number: int | None = None  # la Oferta a la que dice que contesta
    points: list[OfferPoint] = []
    changes: list[OfferChange] = []
    unread: bool = False  # hay páginas que no se han podido leer
    step: StepUse | None = None


class Offer(BaseModel):
    """Una Oferta enviada. Lo que se emite es exactamente lo que dice, no un cálculo nuevo."""

    number: int
    premium: float
    deductible: float
    options: list[Quote] = []
    coverages: list[str] = []
    lines: list[tuple[str, str]] = []
    effective_from: str
    effective_to: str | None = None
    billing: Billing | None = None
    changeable: Changeable | None = None
    automatic: bool
    text: str
    sent_at: str
    valid_until: str
    status: OfferStatus = OfferStatus.SENT
    answer: OfferReading | None = None  # la última respuesta


class OfferEnd(StrEnum):
    ACCEPTED = "ACCEPTED"
    DECLINED = "DECLINED"
    EXPIRED = "EXPIRED"
    REVIEW = "REVIEW"  # lo que contesta lo tiene que ver una persona; el motivo va en la decisión


class OfferRecord(BaseModel):
    """Lo que una persona registra de una Oferta: lo que el bróker ha dicho por teléfono, o que se retira."""

    offer: int  # la que tenía delante
    answer: Literal["ACCEPTED", "DECLINED", "WITHDRAWN"]
    justification: str


class Approval(BaseModel):
    sub: str
    name: str
    action: Action
    justification: str = ""
    at: str
    limit: float | None = None  # el que tenía al firmar, desde la versión 7


class AssignRequest(BaseModel):
    """A quién le toca un Expediente. `manual`: si nadie puede, se deja como estaba."""

    case_id: str
    area: str | None  # None: la póliza no se ha localizado
    amount: float
    exclude: list[str] = []
    keep: str | None = None
    to: str | None = None
    manual: bool = False


class ReassignRequest(BaseModel):
    """Sin `to`, va a quien tenga menos carga."""

    to: str | None = None
    reason: str


class ReviewAck(BaseModel):
    status: str
    approvals: int
    required: int


class CasePatch(BaseModel):
    """Proyección del estado del workflow sobre las tablas que lee el portal."""

    case_id: str
    event: str
    status: str | None = None
    queue: Queue | None = None
    clear_queue: bool = False
    data: dict[str, Any] = Field(default_factory=dict)
    details: dict[str, Any] = Field(default_factory=dict)
    sla_due_at: str | None = None
    config_version: str | None = None
    workflow_version: int | None = None
    rules_version: str | None = None
    route: str | None = None
    qa_sampled: bool | None = None
    policy_id: str | None = None
    amount: float | None = None
    premium: float | None = None
    title: str | None = None
    closed: bool = False


class CaseResult(BaseModel):
    case_id: str
    status: str
    reference: str | None = None
    reasons: list[str] = []


class RenewalInput(CaseInput):
    """`kind` es el Ramo de la póliza: de él salen los campos, las Consultas y la tarifa."""

    policy_id: str


class PayoutInput(BaseModel):
    claim_id: str
    policy_id: str
    broker_id: str
    amount: float
    beneficiary: str
    iban: str
    fraud_level: str
    claim_approved_by: str
    sla_seconds: int | None = None


class PremiumInput(CaseInput):
    """`version`, `rules_version`, `polls` y `waited_seconds` solo se rellenan en Continue-As-New."""

    version: int | None = None
    rules_version: str | None = None
    polls: int = 0
    waited_seconds: float = 0
