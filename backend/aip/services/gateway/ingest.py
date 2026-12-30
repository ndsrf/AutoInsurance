"""Ingestion Gateway: cuatro canales, un único punto de control."""

import asyncio
import hashlib
import hmac
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Literal, NamedTuple

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model
from sqlalchemy import select

from ... import config
from ...contracts import (
    BrokerReply,
    CaseInput,
    Channel,
    DocType,
    DocumentRef,
    Identity,
    Kind,
    KindCode,
    PremiumInput,
    Role,
    Sorting,
)
from ...db import AuditEvent, Broker, Case, CaseSequence, IngestKey, Policy, Session, idempotent
from ...documents.classify import POLICY, SUGGESTS
from ...documents.formats import MAIL_TITLE
from ...documents.generator import letter
from ...documents.reader import (
    MAX_DOCUMENTS,
    MAX_TOTAL_BYTES,
    MAX_TOTAL_PAGES,
    InvalidDocument,
    Page,
    as_pdf,
    inspect,
    read_pages,
)
from ...llm.mail import MailText
from ...llm.schemas import specs_of
from ...rules.envelope import Paper, Part, named, split
from ...rules.matching import Candidate, Place, Verdict, place
from ...rules.requests import critical
from ...rules.sorting import may_be_medical
from ...security.access import CASEWORK
from ...security.identity import require
from ...storage import store_document
from ...temporal import connect
from .deps import accepts, fields_now, form_of, workflow_update
from .placement import Attachment, candidates, keep, nifs
from .sorting import Calls, examine, mentioned, read_mail

router = APIRouter(prefix="/ingest", tags=["Ingesta"])

PREFIX: dict[str, str] = {
    Kind.ENDORSEMENT: "SUP",
    Kind.CLAIM: "CLM",
    Kind.PREMIUM: "PRI",
}
WORKFLOW: dict[str, tuple[str, str]] = {
    Kind.ENDORSEMENT: ("EndorsementWorkflow", config.NS_PROPERTY),
    Kind.CLAIM: ("ClaimsProcessingWorkflow", config.NS_CLAIMS),
    Kind.PREMIUM: ("PremiumReconciliationWorkflow", config.NS_FINANCE),
}
# El de cualquier Ramo. Property y Life conservan su namespace: ahí están sus Expedientes y sus permisos.
LINE_WORKFLOW = "LineUnderwritingWorkflow"
NAMESPACE_OF: dict[str, str] = {Kind.PROPERTY: config.NS_PROPERTY, Kind.LIFE: config.NS_LIFE}

# Un envío con clave retiene una conexión y necesita otra para abrir el expediente. Sin este
# límite, muchos envíos a la vez agotan el pool y se esperan unos a otros.
KEYED = asyncio.Semaphore(max(1, config.DB_POOL_SIZE // 2))

# Páginas escaneadas que se leen al recibir un envío: por documento y en total.
CLASSIFY_OCR_PAGES = 2
ENVELOPE_OCR_PAGES = 8

# Fichero tal como llega: nombre y contenido.
Upload = tuple[str, bytes]

# Identificador de un Expediente que admite respuestas del bróker.
REFERENCE = re.compile(r"(?<![\w-])(?:SOL|SUP|CLM|PRI|REN)-\d{4}-\d+(?![\w-])", re.IGNORECASE)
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


async def _namespace(kind: str, text: str) -> str:
    """Un suplemento se procesa en el namespace del ramo de su póliza."""
    if kind == Kind.ENDORSEMENT and (m := re.search(r"POL-\d{4}-\d+", text)):
        async with Session() as s:
            lob = await s.scalar(select(Policy.lob).where(Policy.id == m.group()))
        if lob:
            return NAMESPACE_OF.get(lob, config.NS_LINES)
    return WORKFLOW[kind][1] if kind in WORKFLOW else NAMESPACE_OF.get(kind, config.NS_LINES)


async def _start(
    *,
    kind: str,
    channel: Channel,
    broker_id: str,
    text: str,
    documents: list[Attachment],
    structured: dict[str, Any] | None,
    force_qa: bool,
    sla_seconds: int | None,
    own_reference: str | None = None,
    calls: Calls | None = None,
) -> dict[str, Any]:
    namespace = await _namespace(kind, text)
    async with Session() as s:
        seq = CaseSequence()
        s.add(seq)
        await s.commit()
    case_id = f"{PREFIX.get(kind, 'SOL')}-{date.today().year}-{seq.id}"
    refs = [await _store(case_id, d) for d in documents]
    ref = refs[0] if refs else None
    if calls:
        await calls.adopt(case_id)
    async with Session() as s:
        s.add(
            Case(
                id=case_id,
                kind=kind,
                namespace=namespace,
                channel=channel,
                broker_id=broker_id,
                broker_reference=own_reference or next((d.reference for d in documents if d.reference), None),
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
        attachments=refs[1:],
        structured=structured,
        force_qa=force_qa,
        sla_seconds=sla_seconds,
    )
    client = await connect(namespace)
    await client.start_workflow(
        WORKFLOW[kind][0] if kind in WORKFLOW else LINE_WORKFLOW,
        inp,
        id=case_id,
        task_queue=config.TQ_WORKFLOWS,
    )
    return {"case_id": case_id, "kind": kind, "namespace": namespace, "status": "RECEIVED"}


async def _accepted(kind: str | None) -> bool:
    async with Session() as s:
        return await accepts(s, kind)


def said(text: str, mail: MailText) -> str:
    """Lo que dice el correo. Lo arrastrado cuenta si es de un tercero, pero no si es nuestra petición."""
    return mail.written if REFERENCE.search(mail.previous) else text.strip()


async def _open_case(reference: str, broker_id: str) -> Case | None:
    async with Session() as s:
        case = await s.get(Case, reference.upper())
    return case if case and case.broker_id == broker_id and not case.seeded else None


async def _store(case_id: str, file: Attachment) -> DocumentRef:
    return await store_document(case_id, file.filename, file.data, file.pages, file.type, file.sorting)


async def _join(
    case: Case, files: list[Attachment], key: str | None, calls: Calls | None = None
) -> dict[str, Any]:
    """Une una respuesta a su Expediente. El workflow decide si la admite."""
    if case.closed_at:
        raise HTTPException(409, f"El Expediente {case.id} ya está cerrado")
    reply = BrokerReply(broker_id=case.broker_id, documents=[await _store(case.id, file) for file in files])
    update_id = f"reply-{hashlib.sha256(key.encode()).hexdigest()}" if key else None
    await workflow_update(case, "broker_reply", reply, id=update_id)
    if calls:
        await calls.adopt(case.id)
    return {"case_id": case.id, "kind": case.kind, "namespace": case.namespace, "status": "REPLY_JOINED"}


async def submit(
    *,
    channel: Channel,
    broker_id: str,
    files: Sequence[Upload] = (),
    kind: str | None = None,
    structured: dict[str, Any] | None = None,
    force_qa: bool = False,
    sla_seconds: int | None = None,
    key: str | None = None,
    reference: str | None = None,
    message: str = "",
    own_reference: str | None = None,
    sent: dict[str, Any] | None = None,
    calls: Calls | None = None,
) -> dict[str, Any]:
    """Abre un Expediente o, con `reference`, une el envío al que ya está abierto.

    Si trae solicitudes distintas no hace ninguna de las dos cosas: lo reparte una persona. `sent` es lo que se ha recibido, si
    lo demás ya ha pasado por la IA: así un envío repetido se reconoce aunque ella conteste otra cosa.
    """
    await _broker(broker_id)
    case = None
    if reference:
        case = await _open_case(reference, broker_id)
        if case is None:
            raise HTTPException(404, f"No tienes ningún Expediente {reference.upper()}")
    papers = await read_envelope(files)
    text = " ".join(p.text for p in papers) if files else str(structured or "")
    if case and message:
        text = f"{message}\n{text}"
    # Sin lo que diga la IA, que puede contestar otra cosa al repetir el envío.
    body = sent or {"broker": broker_id, "kind": kind, "text": text}
    if case and not sent:
        body["case"] = case.id
    if replay := await _replay(broker_id, key, body):
        return replay
    calls = calls or Calls()
    envelope = await sort_envelope(papers, calls)
    foreign = [k for k in envelope.kinds if case and k != form_of(case)]
    if case and foreign and len(files) == 1:
        raise HTTPException(422, f"El adjunto no corresponde al Expediente {case.id}: parece otro trámite")
    apart = len(envelope.parts) > 1 or bool(foreign)
    documents = envelope.files
    if case:
        kind = case.kind
        if message and not apart:
            documents = [_letter(f"{MAIL_TITLE} sobre {case.id}", message), *documents]
        if not documents:
            raise HTTPException(422, "La respuesta está vacía: escribe los datos o adjunta un PDF")
    elif files and not apart:
        kind = kind or envelope.kind
        if not await _accepted(kind):
            raise HTTPException(422, "No se reconoce el tipo de documento. Indícalo al enviarlo por la API")

    async def execute() -> dict[str, Any]:
        if apart:
            return await _to_split(
                envelope, broker_id=broker_id, channel=channel, text=message, case=case, own=own_reference
            )
        if case:
            return await _join(case, documents, key, calls)
        assert kind
        return await _start(
            kind=kind,
            channel=channel,
            broker_id=broker_id,
            text=text,
            documents=documents,
            structured=structured,
            force_qa=force_qa,
            sla_seconds=sla_seconds,
            own_reference=own_reference,
            calls=calls,
        )

    try:
        if not key:
            return await execute()
        return await _once(broker_id, key, body, execute)
    finally:
        await calls.keep()


async def _to_split(
    envelope: "Envelope", *, broker_id: str, channel: Channel, text: str, case: Case | None, own: str | None
) -> dict[str, Any]:
    """Trae solicitudes distintas: queda en la bandeja con el reparto propuesto."""
    if case:
        reason = f"Lleva la referencia {case.id}, pero también trae una solicitud distinta"
    else:
        reason = f"Trae {len(envelope.parts)} solicitudes distintas: confirma cómo se reparten"
    known = [Candidate(case.id, case.kind, by_reference=True)] if case else []
    return await keep(
        broker_id=broker_id,
        kind=None,
        reason=reason,
        found=known,
        text=text,
        files=envelope.files,
        pages=[envelope.text],
        channel=channel,
        own_reference=own,
    )


async def _once(
    broker_id: str, key: str, body: dict[str, Any], execute: Callable[[], Awaitable[dict[str, Any]]]
) -> dict[str, Any]:
    async with KEYED, Session() as s:
        result, replay = await idempotent(s, IngestKey, f"{broker_id}:{key}", body, execute)
    return result | {"replayed": replay}


async def _replay(broker_id: str, key: str | None, body: dict[str, Any]) -> dict[str, Any] | None:
    """La respuesta de un envío repetido, sin volver a llamar a la IA."""
    if not key:
        return None
    async with Session() as s:
        if await s.get(IngestKey, f"{broker_id}:{key}") is None:
            return None

    async def never() -> dict[str, Any]:
        raise HTTPException(409, "El envío se está procesando: vuelve a intentarlo")

    return await _once(broker_id, key, body, never)


class Received(NamedTuple):
    """Un documento ya inspeccionado y leído por encima, sin clasificar."""

    filename: str
    data: bytes
    count: int
    pages: list[Page]

    @property
    def text(self) -> str:
        return " ".join(p.text for p in self.pages)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


@dataclass(frozen=True)
class Envelope:
    """Los documentos de un envío, ya inspeccionados, con el reparto que propone el código."""

    files: list[Attachment]  # en el orden en que se leen: la solicitud, primero
    parts: list[Part]
    text: str

    @property
    def kinds(self) -> list[str]:
        return [p.kind for p in self.parts if p.kind]

    @property
    def kind(self) -> str | None:
        return self.parts[0].kind if self.parts else None


async def read_envelope(uploads: Sequence[Upload]) -> list[Received]:
    """Inspecciona los documentos y saca su texto. Uno solo que no valga rechaza todo el envío."""
    check_envelope([len(data) for _, data in uploads])
    several = len(uploads) > 1
    seen: set[str] = set()
    papers: list[Received] = []
    total, ocr_left = 0, ENVELOPE_OCR_PAGES
    for name, raw in uploads:
        try:
            data = await asyncio.to_thread(as_pdf, raw)
            count = await asyncio.to_thread(inspect, data)
        except InvalidDocument as e:
            raise HTTPException(422, f"{named(name)}: {e}" if several else str(e)) from e
        digest = hashlib.sha256(data).hexdigest()
        if digest in seen:
            continue  # el mismo documento adjuntado dos veces
        seen.add(digest)
        total += count
        if total > MAX_TOTAL_PAGES:
            raise HTTPException(422, f"El envío supera las {MAX_TOTAL_PAGES} páginas: repártelo en varios")
        # Basta con las primeras escaneadas: el worker lo lee entero.
        read = await asyncio.to_thread(read_pages, data, min(CLASSIFY_OCR_PAGES, ocr_left))
        ocr_left -= min(ocr_left, sum(p.ocr and not p.unread for p in read))
        papers.append(Received(name, data, count, read))
    return papers


async def sort_envelope(papers: list[Received], calls: Calls) -> Envelope:
    """Dice qué es cada documento y propone cómo se reparten. Lo primero puede usar la IA; lo segundo, no."""
    found: list[tuple[Attachment, Paper]] = []
    sorted_ = await asyncio.gather(*(examine(p.pages, p.sha256, calls) for p in papers))
    for p, x in zip(papers, sorted_, strict=True):
        subjects = frozenset([*nifs(p.text), *(m.upper() for m in POLICY.findall(p.text))])
        paper = Paper(x.type, x.kind or SUGGESTS.get(x.type), subjects, x.identity)
        # Si puede ser médico, no lo ve cualquiera.
        shown = SUGGESTS[DocType.MEDICAL] if may_be_medical(x.sorting) else paper.kind
        file = Attachment(
            p.filename, p.data, p.count, x.type, shown, sorting=x.sorting, reference=x.reference
        )
        found.append((file, paper))
    parts, loose = split([paper for _, paper in found])
    files = [
        found[n][0]._replace(part=number, kind=part.kind or found[n][0].kind)
        for number, part in enumerate(parts)
        for n in part.files
    ]
    files += [found[n][0] for n in loose]
    return Envelope(files, parts if found else [], " ".join(p.text for p in papers))


def check_envelope(sizes: Sequence[int]) -> None:
    if len(sizes) > MAX_DOCUMENTS:
        raise HTTPException(422, f"Un envío admite {MAX_DOCUMENTS} documentos como máximo")
    if sum(sizes) > MAX_TOTAL_BYTES:
        raise HTTPException(422, f"El envío supera {MAX_TOTAL_BYTES // 1024**2} MB: repártelo en varios")


async def uploads(files: Sequence[UploadFile], default: str) -> list[Upload]:
    """Lee lo recibido. Mira antes el tamaño, para no cargar en memoria lo que se va a rechazar."""
    check_envelope([f.size or 0 for f in files])
    return [(f.filename or default, await f.read()) for f in files]


def _letter(title: str, text: str) -> Attachment:
    pdf = letter(title, text)
    return Attachment("correo.pdf", pdf, inspect(pdf))


async def join_mail(
    case: Case,
    text: str,
    files: list[Attachment],
    *,
    key: str,
    event: str,
    actor: str,
    reason: str,
    calls: Calls | None = None,
) -> dict[str, Any]:
    """Une un correo sin referencia y deja anotado por qué."""
    first = [_letter(f"{MAIL_TITLE} sobre {case.id}", text)] if text else []
    result = await _join(case, [*first, *files], key, calls)
    async with Session() as s:
        s.add(AuditEvent(case_id=case.id, actor=actor, event=event, details={"reason": reason}))
        await s.commit()
    return result


async def open_mail(
    kind: str,
    broker_id: str,
    text: str,
    files: list[Attachment],
    force_qa: bool = False,
    channel: Channel = Channel.EMAIL,
    own_reference: str | None = None,
    about: str = "",
    sorting: Sorting | None = None,
    calls: Calls | None = None,
) -> dict[str, Any]:
    """Abre un Expediente con un correo. Si trae documentos, se leen ellos y no el texto.

    `about`: lo que dicen los documentos, si ya se ha leído. `sorting`: cómo se ha clasificado el texto.
    """
    if files and not about:
        pages = await asyncio.to_thread(read_pages, files[0].data, CLASSIFY_OCR_PAGES)
        about = " ".join(p.text for p in pages)
    return await _start(
        kind=kind,
        channel=channel,
        broker_id=broker_id,
        text=about or text,
        documents=files or [_letter(MAIL_TITLE, text)._replace(sorting=sorting)],
        structured=None,
        force_qa=force_qa,
        sla_seconds=None,
        own_reference=own_reference,
        calls=calls,
    )


async def _unreferenced(
    *,
    broker_id: str,
    text: str,
    files: Sequence[Upload],
    force_qa: bool,
    key: str,
    new: bool,
    sent: dict[str, Any],
    calls: Calls,
    reference: str | None = None,
) -> dict[str, Any]:
    """Un correo sin nuestra referencia: se une a su Expediente, abre otro o espera a una persona."""
    await _broker(broker_id)
    papers = await read_envelope(files)
    envelope = await sort_envelope(papers, calls)
    reference = reference or next((f.reference for f in envelope.files if f.reference), None)
    recognised, kind, sorting = envelope.kind, envelope.kind, None
    if not kind:
        digest = hashlib.sha256(text.encode()).hexdigest()
        x = await examine([Page(text)], digest, calls)
        kind, sorting, reference = x.kind, x.sorting, reference or x.reference
    complete = bool(recognised)
    if kind:
        async with Session() as s:
            specs = await fields_now(s, kind)
        needed = critical(kind, specs)
        complete = complete or len(await mentioned(kind, needed, [text], specs, calls)) > len(needed) / 2
    unknown = None if files else REFERENCE.search(text)
    everything = [text, envelope.text] if files else [text]

    async def decide() -> tuple[Verdict, list[Candidate]]:
        if new and kind:
            return Verdict(Place.NEW, "Solicitud nueva"), []
        found = await candidates(broker_id, everything, reference, calls)
        if unknown:
            # Parece una respuesta: abrir otro Expediente con ella lo duplicaría.
            why = f"Nombra {unknown.group().upper()}, que no es un Expediente abierto de ese bróker"
            return Verdict(Place.INBOX, why), found
        verdict = place(
            found,
            kind=kind,
            complete=complete,
            pdf=bool(recognised),
            identified=bool(nifs("\n".join(everything)) or reference),
        )
        if verdict.place == Place.NEW and files and not recognised:
            return Verdict(Place.INBOX, "No se reconoce ninguna solicitud en lo adjunto"), found
        return verdict, found

    async def execute() -> dict[str, Any]:
        if len(envelope.parts) > 1:
            return await _to_split(
                envelope, broker_id=broker_id, channel=Channel.EMAIL, text=text, case=None, own=reference
            )
        verdict, found = await decide()
        if verdict.place == Place.NEW:
            assert kind
            return await open_mail(
                kind,
                broker_id,
                text,
                envelope.files,
                force_qa,
                own_reference=reference,
                about=envelope.text,
                sorting=sorting,
                calls=calls,
            )
        reason = verdict.reason
        if verdict.case_id and (case := await _open_case(verdict.case_id, broker_id)):
            try:
                return await join_mail(
                    case,
                    text,
                    envelope.files,
                    key=key,
                    event="MAIL_MATCHED",
                    actor="system",
                    reason=reason,
                    calls=calls,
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
            files=envelope.files,
            pages=everything,
            own_reference=reference,
        )

    return await _once(broker_id, key, sent, execute)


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
    file: Annotated[list[UploadFile], File()],
    broker_id: Annotated[str | None, Form()] = None,
    kind: Annotated[KindCode | None, Form()] = None,
    force_qa: Annotated[bool, Form()] = False,
    reference: Annotated[str | None, Form()] = None,
    broker_reference: BrokerReference = None,
    key: Key = None,
    ident: Identity = Depends(broker_or_staff),
) -> dict[str, Any]:
    """API de documentos no estructurados. `kind` solo hace falta si el tipo no se reconoce.

    `file` se puede repetir: todos los documentos van al mismo Expediente. Si traen solicitudes distintas, el envío
    queda en «Correos sin asignar», sin `case_id`. Con `reference`, son la respuesta a una petición sobre ese
    Expediente. `broker_reference` es cómo lo llama el bróker.
    """
    return await submit(
        kind=kind,
        channel=Channel.API_DOC,
        broker_id=_acting_broker(ident, broker_id),
        files=await uploads(file, "documento.pdf"),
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
    files: Sequence[Upload] = (),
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
    # Lo recibido, sin lo que diga la IA, que puede contestar otra cosa al repetir el envío.
    sent = {
        "broker": broker,
        "subject": subject,
        "body": body,
        "files": [hashlib.sha256(data).hexdigest() for _, data in files],
    }
    key = f"email:{message_id}"
    if replay := await _replay(broker, key, sent):
        return replay
    calls, body_read = Calls(), body[:MAX_TEXT]
    mail = await read_mail(subject, body_read, calls) if body.strip() else MailText("")
    reference = m.group() if (m := REFERENCE.search(subject)) else None
    if not reference and (m := REFERENCE.search(mail.written)):
        # En el texto puede ser una simple mención: solo cuenta si ese Expediente sigue abierto.
        case = await _open_case(m.group(), broker)
        reference = case.id if case and not case.closed_at else None
    try:
        if reference:
            return await submit(
                channel=Channel.EMAIL,
                broker_id=broker,
                files=files,
                force_qa=force_qa,
                key=key,
                reference=reference,
                message=mail.written,
                sent=sent,
                calls=calls,
            )
        if not files and not body.strip():
            raise HTTPException(
                422, "Escribe la solicitud en el correo, adjunta un PDF o pon en el asunto la referencia"
            )
        if not files and len(body) > MAX_TEXT:
            raise HTTPException(422, "El correo es demasiado largo: envía la solicitud en un PDF")
        return await _unreferenced(
            broker_id=broker,
            text=f"{subject.strip()}\n{said(body_read, mail)}".strip(),
            files=files,
            force_qa=force_qa,
            key=key,
            new=new,
            sent=sent,
            calls=calls,
            reference=mail.reference,
        )
    finally:
        await calls.keep()


@router.post("/email", status_code=202)
async def email(
    sender: Annotated[str, Form()],
    message_id: Annotated[str, Form()],
    file: Annotated[list[UploadFile], File()] = [],  # noqa: B006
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
        files=await uploads(file, "adjunto.pdf"),
        subject=subject,
        body=body,
    )


@router.post("/sftp", status_code=202, include_in_schema=False)
async def sftp(
    file: Annotated[list[UploadFile], File()],
    broker_id: Annotated[str, Form()],
    folder: Annotated[str, Form()] = "",
    x_ingest_token: Annotated[str, Header()] = "",
    key: Key = None,
) -> dict[str, Any]:
    """Uso interno del vigilante de la carpeta SFTP. La referencia va en el nombre de la carpeta o de un fichero."""
    if not config.INGEST_TOKEN or not hmac.compare_digest(x_ingest_token, config.INGEST_TOKEN):
        raise HTTPException(401, "Token de ingesta no válido")
    names = " ".join([folder, *(f.filename or "" for f in file)])
    reference = REFERENCE.search(names.replace("_", " "))
    return await submit(
        channel=Channel.SFTP,
        broker_id=broker_id,
        files=await uploads(file, "sftp.pdf"),
        key=key,
        reference=reference.group() if reference else None,
    )


# --- API propietaria estructurada ---------------------------------------------
PY = {
    "text": str, "nif": str, "iban": str, "date": date,
    "money": float, "number": float, "int": int, "bool": bool,
}  # fmt: skip


async def _model(kind: str) -> type[BaseModel]:
    """Con los campos que pide hoy la Compañía. Los suyos son opcionales: si hacen falta, los pide el Expediente."""
    async with Session() as s:
        specs = await fields_now(s, kind)
    shared = {s.name for s in specs_of(kind)}
    types = {s.name: Literal[s.options] if s.options else PY[s.type] for s in specs}
    fields: dict[str, Any] = {
        s.name: (types[s.name], ...) if s.critical and s.name in shared else (types[s.name] | None, None)
        for s in specs
    }
    return create_model(f"{kind.title()}Submission", __config__=ConfigDict(extra="forbid"), **fields)


class Submission(BaseModel):
    kind: KindCode
    broker_id: str | None = None
    data: dict[str, Any]
    force_qa: bool = False
    sla_seconds: int | None = None
    broker_reference: str | None = Field(None, max_length=40)


async def validate_structured(kind: str, data: dict[str, Any]) -> dict[str, Any]:
    if not await _accepted(kind):
        raise HTTPException(422, f"Tipo no admitido: {kind}")
    try:
        return (await _model(kind)).model_validate(data).model_dump(mode="json")
    except ValidationError as e:
        errors = [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()]
        raise HTTPException(422, errors) from e


@router.get("/schemas/{kind}")
async def schema(kind: KindCode) -> dict[str, Any]:
    """JSON Schema que valida cada tipo de envío estructurado."""
    if not await _accepted(kind):
        raise HTTPException(404, "Tipo no admitido")
    return (await _model(kind)).model_json_schema()


@router.post("/submissions", status_code=202)
async def submissions(
    body: Submission, key: Key = None, ident: Identity = Depends(broker_or_staff)
) -> dict[str, Any]:
    """JSON validado con esquema estricto: no pasa por el agente de IA."""
    return await submit(
        channel=Channel.API_JSON,
        broker_id=_acting_broker(ident, body.broker_id),
        kind=body.kind,
        structured=await validate_structured(body.kind, body.data),
        force_qa=body.force_qa,
        sla_seconds=body.sla_seconds,
        key=key,
        own_reference=clean_reference(body.broker_reference),
    )
