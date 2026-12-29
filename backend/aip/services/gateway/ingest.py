"""Ingestion Gateway: cuatro canales, un único punto de control."""

import asyncio
import hashlib
import hmac
import re
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model
from sqlalchemy import select

from ... import config
from ...contracts import (
    BrokerReply,
    CaseInput,
    Channel,
    DocumentRef,
    Identity,
    Kind,
    PremiumInput,
    Role,
)
from ...db import AuditEvent, Broker, Case, CaseSequence, IngestKey, Policy, Session, idempotent
from ...documents.classify import classify
from ...documents.formats import MAIL_TITLE
from ...documents.generator import letter
from ...documents.reader import InvalidDocument, inspect, read_pages
from ...llm.schemas import SPECS
from ...llm.traces import mentioned
from ...rules.matching import Candidate, Place, Verdict, place
from ...rules.requests import critical
from ...security.access import CASEWORK
from ...security.identity import require
from ...storage import store_document
from ...temporal import connect
from .deps import workflow_update
from .placement import Attachment, broker_reference, candidates, keep, nifs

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

# Un envío con clave retiene una conexión y necesita otra para abrir el expediente. Sin este
# límite, muchos envíos a la vez agotan el pool y se esperan unos a otros.
KEYED = asyncio.Semaphore(max(1, config.DB_POOL_SIZE // 2))

CLASSIFY_OCR_PAGES = 2

# Identificador de un Expediente que admite respuestas del bróker.
REFERENCE = re.compile(r"(?<![\w-])(?:SOL|SUP|CLM|PRI)-\d{4}-\d+(?![\w-])", re.IGNORECASE)
# Donde empieza el correo anterior, que el bróker arrastra al contestar.
QUOTED = re.compile(
    r"^\s*(?:>|-+\s*(?:mensaje original|original message)|_{5,}|(?:El|On)\s.{4,120}(?:escribió|wrote):\s*$"
    r"|(?:De|From):\s.*@)",
    re.IGNORECASE | re.MULTILINE,
)
MAX_TEXT = 20_000

# Quien maneja el simulador hace de bróker: por eso también puede el superusuario.
simulating = require(*CASEWORK, Role.SUPERUSER)
broker_or_staff = require(Role.BROKER, *CASEWORK, Role.SUPERUSER)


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
    own_reference: str | None = None,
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
                broker_reference=own_reference or broker_reference(text),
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


def written(text: str) -> str:
    """Lo que ha escrito el bróker, sin el correo anterior."""
    m = QUOTED.search(text)
    return (text[: m.start()] if m else text).strip()


def said(text: str) -> str:
    """Lo que dice el correo. Lo arrastrado cuenta si es de un tercero, pero no si es nuestra petición."""
    m = QUOTED.search(text)
    return written(text) if m and REFERENCE.search(text[m.start() :]) else text.strip()


async def _open_case(reference: str, broker_id: str) -> Case | None:
    async with Session() as s:
        case = await s.get(Case, reference.upper())
    return case if case and case.broker_id == broker_id and not case.seeded else None


async def _join(case: Case, files: list[tuple[str, bytes, int]], key: str | None) -> dict[str, Any]:
    """Une una respuesta a su Expediente. El workflow decide si la admite."""
    if case.closed_at:
        raise HTTPException(409, f"El Expediente {case.id} ya está cerrado")
    reply = BrokerReply(
        broker_id=case.broker_id, documents=[await store_document(case.id, *file) for file in files]
    )
    update_id = f"reply-{hashlib.sha256(key.encode()).hexdigest()}" if key else None
    await workflow_update(case, "broker_reply", reply, id=update_id)
    return {"case_id": case.id, "kind": case.kind, "namespace": case.namespace, "status": "REPLY_JOINED"}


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
    reference: str | None = None,
    message: str = "",
    own_reference: str | None = None,
) -> dict[str, Any]:
    """Abre un Expediente o, con `reference`, une el envío al que ya está abierto."""
    await _broker(broker_id)
    case = None
    if reference:
        case = await _open_case(reference, broker_id)
        if case is None:
            raise HTTPException(404, f"No tienes ningún Expediente {reference.upper()}")
    document, text = None, str(structured or "")
    if data is not None:
        count, pages = await _skim(data)
        found, text = classify(pages), " ".join(pages)
        if case and found and found != case.kind:
            raise HTTPException(
                422, f"El adjunto no corresponde al Expediente {case.id}: parece otro trámite"
            )
        kind = Kind(case.kind) if case else kind or found
        if kind not in SPECS:
            raise HTTPException(422, "No se reconoce el tipo de documento. Indícalo al enviarlo por la API")
        document = (filename, data, count)
    files = [document] if document else []
    if case:
        kind = Kind(case.kind)
        if message:
            files.insert(0, _letter(f"{MAIL_TITLE} sobre {case.id}", message))
            text = f"{message}\n{text}"
        if not files:
            raise HTTPException(422, "La respuesta está vacía: escribe los datos o adjunta un PDF")
    assert kind

    async def execute() -> dict[str, Any]:
        if case:
            return await _join(case, files, key)
        return await _start(
            kind=kind,
            channel=channel,
            broker_id=broker_id,
            text=text,
            document=document,
            structured=structured,
            force_qa=force_qa,
            sla_seconds=sla_seconds,
            own_reference=own_reference,
        )

    if not key:
        return await execute()
    body = {"broker": broker_id, "kind": kind, "text": text}
    if case:
        body["case"] = case.id
    return await _once(broker_id, key, body, execute)


async def _once(
    broker_id: str, key: str, body: dict[str, Any], execute: Callable[[], Awaitable[dict[str, Any]]]
) -> dict[str, Any]:
    async with KEYED, Session() as s:
        result, replay = await idempotent(s, IngestKey, f"{broker_id}:{key}", body, execute)
    return result | {"replayed": replay}


async def _skim(data: bytes) -> tuple[int, list[str]]:
    """Cuántas páginas tiene y qué dicen. Basta con las primeras escaneadas: el worker lo lee entero."""
    try:
        count = inspect(data)
    except InvalidDocument as e:
        raise HTTPException(422, str(e)) from e
    return count, [p.text for p in await asyncio.to_thread(read_pages, data, CLASSIFY_OCR_PAGES)]


def _letter(title: str, text: str) -> Attachment:
    pdf = letter(title, text)
    return "correo.pdf", pdf, inspect(pdf)


async def join_mail(
    case: Case, text: str, files: list[Attachment], *, key: str, event: str, actor: str, reason: str
) -> dict[str, Any]:
    """Une un correo sin referencia y deja anotado por qué."""
    first = [_letter(f"{MAIL_TITLE} sobre {case.id}", text)] if text else []
    result = await _join(case, first + files, key)
    async with Session() as s:
        s.add(AuditEvent(case_id=case.id, actor=actor, event=event, details={"reason": reason}))
        await s.commit()
    return result


async def open_mail(
    kind: Kind, broker_id: str, text: str, files: list[Attachment], force_qa: bool = False
) -> dict[str, Any]:
    """Abre un Expediente con un correo. Si trae un PDF, se lee el PDF y no el texto."""
    document = files[0] if files else _letter(MAIL_TITLE, text)
    pages = (await _skim(document[1]))[1] if files else []
    return await _start(
        kind=kind,
        channel=Channel.EMAIL,
        broker_id=broker_id,
        text=" ".join(pages) or text,
        document=document,
        structured=None,
        force_qa=force_qa,
        sla_seconds=None,
        own_reference=broker_reference(text),
    )


async def _unreferenced(
    *,
    broker_id: str,
    text: str,
    data: bytes | None,
    filename: str,
    force_qa: bool,
    key: str,
    new: bool,
) -> dict[str, Any]:
    """Un correo sin nuestra referencia: se une a su Expediente, abre otro o espera a una persona."""
    await _broker(broker_id)
    files: list[Attachment] = []
    pages: list[str] = []
    if data is not None:
        count, pages = await _skim(data)
        files = [(filename, data, count)]
    recognised = classify(pages) if pages else None
    kind = recognised or classify([text])
    needed = critical(kind) if kind else []
    complete = bool(recognised) or len(mentioned(kind, needed, [text])) > len(needed) / 2 if kind else False
    unknown = REFERENCE.search(text) if data is None else None
    everything = [text, *pages]

    async def decide() -> tuple[Verdict, list[Candidate]]:
        if new and kind:
            return Verdict(Place.NEW, "Solicitud nueva"), []
        found = await candidates(broker_id, everything)
        if unknown:
            # Parece una respuesta: abrir otro Expediente con ella lo duplicaría.
            why = f"Nombra {unknown.group().upper()}, que no es un Expediente abierto de ese bróker"
            return Verdict(Place.INBOX, why), found
        verdict = place(
            found,
            kind=kind,
            complete=complete,
            pdf=bool(recognised),
            identified=bool(nifs("\n".join(everything)) or broker_reference("\n".join(everything))),
        )
        if verdict.place == Place.NEW and files and not recognised:
            return Verdict(Place.INBOX, "No se reconoce qué es el PDF adjunto"), found
        return verdict, found

    async def execute() -> dict[str, Any]:
        verdict, found = await decide()
        if verdict.place == Place.NEW:
            assert kind
            return await open_mail(kind, broker_id, text, files, force_qa)
        reason = verdict.reason
        if verdict.case_id and (case := await _open_case(verdict.case_id, broker_id)):
            try:
                return await join_mail(
                    case, text, files, key=key, event="MAIL_MATCHED", actor="system", reason=reason
                )
            except HTTPException as e:
                if e.status_code != 409:
                    raise
                # Ha cambiado mientras tanto: el correo no se pierde.
                reason = f"No se ha podido unir a su Expediente: {e.detail}"
        return await keep(
            broker_id=broker_id,
            kind=kind,
            reason=reason,
            found=found,
            text=text,
            files=files,
            pages=everything,
        )

    # Lo que decide `execute` depende del momento: no entra en la huella del envío.
    body = {
        "broker": broker_id,
        "kind": kind,
        "text": " ".join(pages) if recognised else " ".join(everything),
    }
    return await _once(broker_id, key, body, execute)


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
BrokerReference = Annotated[str | None, Form(max_length=40)]


def clean_reference(text: str | None) -> str | None:
    return (text or "").strip().upper() or None


@router.post("/documents", status_code=202)
async def documents(
    file: Annotated[UploadFile, File()],
    broker_id: Annotated[str | None, Form()] = None,
    kind: Annotated[Kind | None, Form()] = None,
    force_qa: Annotated[bool, Form()] = False,
    reference: Annotated[str | None, Form()] = None,
    broker_reference: BrokerReference = None,
    key: Key = None,
    ident: Identity = Depends(broker_or_staff),
) -> dict[str, Any]:
    """API de documentos no estructurados. `kind` solo hace falta si el tipo no se reconoce.

    Con `reference`, el documento es la respuesta a una petición sobre ese Expediente. `broker_reference` es
    cómo lo llama el bróker.
    """
    return await submit(
        kind=kind,
        channel=Channel.API_DOC,
        broker_id=_acting_broker(ident, broker_id),
        data=await file.read(),
        filename=file.filename or "documento.pdf",
        force_qa=force_qa,
        key=key,
        reference=reference,
        own_reference=clean_reference(broker_reference),
    )


async def receive_email(
    *,
    sender: str,
    message_id: str,
    checks: dict[str, str],
    data: bytes | None,
    filename: str,
    force_qa: bool = False,
    subject: str = "",
    body: str = "",
    new: bool = False,
) -> dict[str, Any]:
    """Primera barrera del canal de correo: autenticación del envío y remitente registrado.

    `new` es del simulador, que lanza casos sueltos: abre un Expediente sin buscar si ya hay otro.
    """
    failed = [name for name, result in checks.items() if result != "pass"]
    if failed:
        raise HTTPException(403, f"Correo rechazado: falla {', '.join(failed)}")
    domain = sender.rsplit("@", 1)[-1].lower()
    async with Session() as s:
        broker = await s.scalar(select(Broker.id).where(Broker.email_domain == domain))
    if broker is None:
        raise HTTPException(403, f"El remitente {sender} no es un bróker registrado")
    message = written(body[:MAX_TEXT])
    reference = m.group() if (m := REFERENCE.search(subject)) else None
    if not reference and (m := REFERENCE.search(message)):
        # En el texto puede ser una simple mención: solo cuenta si ese Expediente sigue abierto.
        case = await _open_case(m.group(), broker)
        reference = case.id if case and not case.closed_at else None
    if not reference:
        if data is None and not body.strip():
            raise HTTPException(
                422, "Escribe la solicitud en el correo, adjunta un PDF o pon en el asunto la referencia"
            )
        if data is None and len(body) > MAX_TEXT:
            raise HTTPException(422, "El correo es demasiado largo: envía la solicitud en un PDF")
        return await _unreferenced(
            broker_id=broker,
            text=f"{subject.strip()}\n{said(body[:MAX_TEXT])}".strip(),
            data=data,
            filename=filename,
            force_qa=force_qa,
            key=f"email:{message_id}",
            new=new,
        )
    return await submit(
        channel=Channel.EMAIL,
        broker_id=broker,
        data=data,
        filename=filename,
        force_qa=force_qa,
        key=f"email:{message_id}",
        reference=reference,
        message=message,
    )


@router.post("/email", status_code=202)
async def email(
    sender: Annotated[str, Form()],
    message_id: Annotated[str, Form()],
    file: Annotated[UploadFile | None, File()] = None,
    subject: Annotated[str, Form()] = "",
    body: Annotated[str, Form()] = "",
    spf: Annotated[Literal["pass", "fail"], Form()] = "fail",
    dkim: Annotated[Literal["pass", "fail"], Form()] = "fail",
    dmarc: Annotated[Literal["pass", "fail"], Form()] = "fail",
    _: Identity = Depends(simulating),
) -> dict[str, Any]:
    """Correo ya recibido por el MTA (simulado), con los resultados de autenticación.

    Con la referencia de un Expediente del bróker, es una respuesta y se une a él. Sin ella, se busca por DNI
    o NIF y por la referencia del bróker. Si no está claro, queda en «Correos sin asignar», sin `case_id`.
    """
    return await receive_email(
        sender=sender,
        message_id=message_id,
        checks={"SPF": spf, "DKIM": dkim, "DMARC": dmarc},
        data=await file.read() if file else None,
        filename=(file and file.filename) or "adjunto.pdf",
        subject=subject,
        body=body,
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
    reference = REFERENCE.search((file.filename or "").replace("_", " "))
    return await submit(
        channel=Channel.SFTP,
        broker_id=broker_id,
        data=await file.read(),
        filename=file.filename or "sftp.pdf",
        key=key,
        reference=reference.group() if reference else None,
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
    broker_reference: str | None = Field(None, max_length=40)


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
        own_reference=clean_reference(body.broker_reference),
    )
