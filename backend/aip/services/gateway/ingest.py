"""Ingestion Gateway: cuatro canales, un único punto de control."""

import asyncio
import hmac
import re
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, ValidationError, create_model
from sqlalchemy import select

from ... import config
from ...contracts import CaseInput, Channel, DocumentRef, Identity, Kind, PremiumInput, Role
from ...db import Broker, Case, CaseSequence, IngestKey, Policy, Session, idempotent
from ...documents.reader import InvalidDocument, inspect, pages_text
from ...llm.schemas import SPECS
from ...security.identity import STAFF, require
from ...storage import store_document
from ...temporal import connect

router = APIRouter(prefix="/ingest", tags=["Ingesta"])

PREFIX = {
    Kind.PROPERTY: "SOL",
    Kind.LIFE: "SOL",
    Kind.ENDORSEMENT: "SUP",
    Kind.CLAIM: "CLM",
    Kind.PREMIUM: "PRI",
}
WORKFLOW = {
    Kind.PROPERTY: ("PropertyUnderwritingWorkflow", config.NS_PROPERTY),
    Kind.LIFE: ("LifeUnderwritingWorkflow", config.NS_LIFE),
    Kind.ENDORSEMENT: ("EndorsementWorkflow", config.NS_PROPERTY),
    Kind.CLAIM: ("ClaimsProcessingWorkflow", config.NS_CLAIMS),
    Kind.PREMIUM: ("PremiumReconciliationWorkflow", config.NS_FINANCE),
}
# El orden importa: un suplemento o un justificante también mencionan la póliza.
KEYWORDS = [
    (Kind.PREMIUM, r"justificante de transferencia|bordereau"),
    (Kind.CLAIM, r"parte de siniestro|declaración de siniestro"),
    (Kind.ENDORSEMENT, r"suplemento"),
    (Kind.LIFE, r"seguro de vida"),
    (Kind.PROPERTY, r"multirriesgo|property"),
]

# Un envío con clave retiene una conexión y necesita otra para abrir el expediente. Sin este
# límite, muchos envíos a la vez agotan el pool y se esperan unos a otros.
KEYED = asyncio.Semaphore(max(1, config.DB_POOL_SIZE // 2))

broker_or_staff = require(Role.BROKER, *STAFF)


def classify(pages: list[str]) -> Kind:
    head = " ".join(pages[0].split()).lower()[:600]
    for kind, pattern in KEYWORDS:
        if re.search(pattern, head):
            return kind
    raise HTTPException(422, "No se reconoce el tipo de documento")


async def _broker(broker_id: str) -> Broker:
    async with Session() as s:
        b = await s.get(Broker, broker_id)
    if b is None or not b.authorized:
        raise HTTPException(403, f"Bróker no autorizado: {broker_id}")
    return b


async def _namespace(kind: Kind, text: str) -> str:
    """Un suplemento de Life se procesa en el namespace de Life."""
    if kind == Kind.ENDORSEMENT and (m := re.search(r"POL-\d{4}-\d+", text)):
        async with Session() as s:
            if await s.scalar(select(Policy.lob).where(Policy.id == m.group())) == "LIFE":
                return config.NS_LIFE
    return WORKFLOW[kind][1]


async def _start(
    *,
    kind: Kind,
    channel: Channel,
    broker_id: str,
    text: str,
    document: tuple[str, bytes, int] | None,
    structured: dict[str, Any] | None,
    force_qa: bool,
    sla_seconds: int | None,
) -> dict[str, Any]:
    namespace = await _namespace(kind, text)
    async with Session() as s:
        seq = CaseSequence()
        s.add(seq)
        await s.commit()
    case_id = f"{PREFIX[kind]}-{date.today().year}-{seq.id}"
    ref: DocumentRef | None = None
    if document:
        ref = await store_document(case_id, *document)
    async with Session() as s:
        s.add(
            Case(
                id=case_id,
                kind=kind,
                namespace=namespace,
                channel=channel,
                broker_id=broker_id,
                title=ref.filename if ref else "Entrada estructurada",
                document=ref.model_dump() if ref else None,
                data={},
            )
        )
        await s.commit()
    model = PremiumInput if kind == Kind.PREMIUM else CaseInput
    inp = model(
        case_id=case_id,
        kind=kind,
        channel=channel,
        broker_id=broker_id,
        document=ref,
        structured=structured,
        force_qa=force_qa,
        sla_seconds=sla_seconds,
    )
    client = await connect(namespace)
    await client.start_workflow(WORKFLOW[kind][0], inp, id=case_id, task_queue=config.TQ_WORKFLOWS)
    return {"case_id": case_id, "kind": kind, "namespace": namespace, "status": "RECEIVED"}


async def submit(
    *,
    channel: Channel,
    broker_id: str,
    data: bytes | None = None,
    filename: str = "documento.pdf",
    kind: Kind | None = None,
    structured: dict[str, Any] | None = None,
    force_qa: bool = False,
    sla_seconds: int | None = None,
    key: str | None = None,
) -> dict[str, Any]:
    await _broker(broker_id)
    document, text = None, str(structured or "")
    if data is not None:
        try:
            count = inspect(data)
        except InvalidDocument as e:
            raise HTTPException(422, str(e)) from e
        pages = pages_text(data)
        kind, text = classify(pages), " ".join(pages)
        document = (filename, data, count)
    assert kind

    async def execute() -> dict[str, Any]:
        return await _start(
            kind=kind,
            channel=channel,
            broker_id=broker_id,
            text=text,
            document=document,
            structured=structured,
            force_qa=force_qa,
            sla_seconds=sla_seconds,
        )

    if not key:
        return await execute()
    async with KEYED, Session() as s:
        body = {"broker": broker_id, "kind": kind, "text": text}
        result, replay = await idempotent(s, IngestKey, f"{broker_id}:{key}", body, execute)
    return result | {"replayed": replay}


def _acting_broker(ident: Identity, broker_id: str | None) -> str:
    """Un bróker solo puede enviar en su nombre; el personal elige bróker en la demo."""
    if Role.BROKER in ident.roles:
        if broker_id and broker_id != ident.sub:
            raise HTTPException(403, "No puedes enviar en nombre de otro bróker")
        return ident.sub
    if not broker_id:
        raise HTTPException(422, "Indica broker_id")
    return broker_id


Key = Annotated[str | None, Header(alias="Idempotency-Key", max_length=200)]


@router.post("/documents", status_code=202)
async def documents(
    file: Annotated[UploadFile, File()],
    broker_id: Annotated[str | None, Form()] = None,
    force_qa: Annotated[bool, Form()] = False,
    key: Key = None,
    ident: Identity = Depends(broker_or_staff),
) -> dict[str, Any]:
    """API de documentos no estructurados."""
    return await submit(
        channel=Channel.API_DOC,
        broker_id=_acting_broker(ident, broker_id),
        data=await file.read(),
        filename=file.filename or "documento.pdf",
        force_qa=force_qa,
        key=key,
    )


async def receive_email(
    *,
    sender: str,
    message_id: str,
    checks: dict[str, str],
    data: bytes,
    filename: str,
    force_qa: bool = False,
) -> dict[str, Any]:
    """Primera barrera del canal de correo: autenticación del envío y remitente registrado."""
    failed = [name for name, result in checks.items() if result != "pass"]
    if failed:
        raise HTTPException(403, f"Correo rechazado: falla {', '.join(failed)}")
    domain = sender.rsplit("@", 1)[-1].lower()
    async with Session() as s:
        broker = await s.scalar(select(Broker.id).where(Broker.email_domain == domain))
    if broker is None:
        raise HTTPException(403, f"El remitente {sender} no es un bróker registrado")
    return await submit(
        channel=Channel.EMAIL,
        broker_id=broker,
        data=data,
        filename=filename,
        force_qa=force_qa,
        key=f"email:{message_id}",
    )


@router.post("/email", status_code=202)
async def email(
    file: Annotated[UploadFile, File()],
    sender: Annotated[str, Form()],
    message_id: Annotated[str, Form()],
    spf: Annotated[Literal["pass", "fail"], Form()] = "fail",
    dkim: Annotated[Literal["pass", "fail"], Form()] = "fail",
    dmarc: Annotated[Literal["pass", "fail"], Form()] = "fail",
    _: Identity = Depends(require(*STAFF)),
) -> dict[str, Any]:
    """Correo ya recibido por el MTA (simulado), con los resultados de autenticación."""
    return await receive_email(
        sender=sender,
        message_id=message_id,
        checks={"SPF": spf, "DKIM": dkim, "DMARC": dmarc},
        data=await file.read(),
        filename=file.filename or "adjunto.pdf",
    )


@router.post("/sftp", status_code=202, include_in_schema=False)
async def sftp(
    file: Annotated[UploadFile, File()],
    broker_id: Annotated[str, Form()],
    x_ingest_token: Annotated[str, Header()] = "",
    key: Key = None,
) -> dict[str, Any]:
    """Uso interno del vigilante de la carpeta SFTP."""
    if not config.INGEST_TOKEN or not hmac.compare_digest(x_ingest_token, config.INGEST_TOKEN):
        raise HTTPException(401, "Token de ingesta no válido")
    return await submit(
        channel=Channel.SFTP,
        broker_id=broker_id,
        data=await file.read(),
        filename=file.filename or "sftp.pdf",
        key=key,
    )


# --- API propietaria estructurada ---------------------------------------------
PY = {
    "text": str, "nif": str, "iban": str, "date": date,
    "money": float, "number": float, "int": int, "bool": bool,
}  # fmt: skip


def _model(kind: str) -> type[BaseModel]:
    fields: dict[str, Any] = {
        s.name: (PY[s.type], ...) if s.critical else (PY[s.type] | None, None) for s in SPECS[kind]
    }
    return create_model(f"{kind.title()}Submission", __config__=ConfigDict(extra="forbid"), **fields)


MODELS = {k: _model(k) for k in SPECS}


class Submission(BaseModel):
    kind: Kind
    broker_id: str | None = None
    data: dict[str, Any]
    force_qa: bool = False
    sla_seconds: int | None = None


def validate_structured(kind: str, data: dict[str, Any]) -> dict[str, Any]:
    if kind not in MODELS:
        raise HTTPException(422, f"Tipo no admitido: {kind}")
    try:
        return MODELS[kind].model_validate(data).model_dump(mode="json")
    except ValidationError as e:
        errors = [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()]
        raise HTTPException(422, errors) from e


@router.get("/schemas/{kind}")
async def schema(kind: Kind) -> dict[str, Any]:
    """JSON Schema que valida cada tipo de envío estructurado."""
    if kind not in MODELS:
        raise HTTPException(404, "Tipo no admitido")
    return MODELS[kind].model_json_schema()


@router.post("/submissions", status_code=202)
async def submissions(
    body: Submission, key: Key = None, ident: Identity = Depends(broker_or_staff)
) -> dict[str, Any]:
    """JSON validado con esquema estricto: no pasa por el agente de IA."""
    return await submit(
        channel=Channel.API_JSON,
        broker_id=_acting_broker(ident, body.broker_id),
        kind=body.kind,
        structured=validate_structured(body.kind, body.data),
        force_qa=body.force_qa,
        sla_seconds=body.sla_seconds,
        key=key,
    )
