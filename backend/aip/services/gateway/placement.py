"""Busca a qué Expediente puede pertenecer un correo y guarda el que no se sabe de quién es."""

import base64
import re
from collections.abc import Sequence
from typing import Any, NamedTuple

from sqlalchemy import or_, select

from ... import config
from ...contracts import Channel, DocType, Kind, Sorting
from ...db import AuditEvent, Case, Mail, Session
from ...llm.schemas import SPECS
from ...llm.traces import mentioned
from ...reference import is_nif
from ...rules.matching import Candidate, awaited
from ...security.crypto import customer_ref
from ...storage import store_record
from .deps import http


class Attachment(NamedTuple):
    filename: str
    data: bytes
    pages: int
    type: DocType | None = None
    kind: Kind | None = None  # el trámite al que parece pertenecer
    part: int | None = None  # número de solicitud propuesta, si el envío trae varias
    sorting: Sorting | None = None

    def record(self) -> dict[str, Any]:
        sorting = self.sorting.model_dump(mode="json") if self.sorting else None
        return self._asdict() | {"data": base64.b64encode(self.data).decode(), "sorting": sorting}

    @classmethod
    def restore(cls, record: dict[str, Any]) -> "Attachment":
        sorting = record.get("sorting")
        return cls(
            **record
            | {
                "data": base64.b64decode(record["data"]),
                "sorting": Sorting(**sorting) if sorting else None,
            }
        )


NIF = re.compile(
    r"(?<!\w)(?:\d{2}\.?\d{3}\.?\d{3}[\s-]?[A-Z]|[XYZ][\s-]?\d{7}[\s-]?[A-Z]"
    r"|[A-W][\s-]?\d{2}\.?\d{3}\.?\d{2}[0-9A-J])(?!\w)",
    re.IGNORECASE,
)
# «Nuestra referencia» la escribe el bróker, así que es la suya. Lleva siempre alguna cifra.
BROKER_REFERENCE = re.compile(
    r"(?:\b(?:nuestra|n/)\s*ref(?:erencia|\.)?|\bref(?:erencia|\.)?\s+(?:del\s+)?(?:br[óo]ker|corredur[íi]a))"
    r"\s*(?:es\b)?\s*:?\s*(?P<ref>(?=[\w/.-]*\d)\w[\w/.-]{1,38}\w)",
    re.IGNORECASE,
)
OURS = re.compile(r"(?:SOL|SUP|CLM|PRI|POL|END)-\d{4}-\d+", re.IGNORECASE)


def nifs(text: str) -> list[str]:
    compact = (re.sub(r"[\s.-]", "", m.group()).upper() for m in NIF.finditer(text))
    return list(dict.fromkeys(n for n in compact if is_nif(n)))


def broker_reference(text: str) -> str | None:
    """Cómo llama el bróker a su solicitud, si lo dice."""
    found = (m["ref"].upper() for m in BROKER_REFERENCE.finditer(text))
    return next((ref for ref in found if not OURS.fullmatch(ref)), None)


async def candidates(broker_id: str, pages: Sequence[str]) -> list[Candidate]:
    """Expedientes abiertos de ese bróker que coinciden en el cliente o en la referencia del bróker."""
    text = "\n".join(pages)
    customers, reference = {customer_ref(n) for n in nifs(text)}, broker_reference(text)
    same = [Case.customer_ref.in_(customers)]
    if reference:
        same.append(Case.broker_reference == reference)
    async with Session() as s:
        rows = await s.scalars(
            select(Case)
            .where(
                Case.broker_id == broker_id,
                Case.closed_at.is_(None),
                Case.seeded.is_(False),
                Case.kind.in_(list(SPECS)),
                or_(*same),
            )
            .order_by(Case.created_at)
        )
        found = [
            Candidate(
                id=c.id,
                kind=c.kind,
                answers=tuple(mentioned(c.kind, awaited(c.status, c.data or {}), list(pages))),
                by_customer=c.customer_ref in customers,
                by_reference=bool(reference) and c.broker_reference == reference,
                other_reference=bool(reference) and c.broker_reference not in (None, reference),
            )
            for c in rows
        ]
    # Las dos pistas a la vez señalan mejor que una sola.
    return [c for c in found if c.by_customer and c.by_reference] or found


async def keep(
    *,
    broker_id: str,
    kind: Kind | None,
    reason: str,
    found: list[Candidate],
    text: str,
    files: list[Attachment],
    pages: Sequence[str],
    channel: Channel = Channel.EMAIL,
    own_reference: str | None = None,
) -> dict[str, Any]:
    """Deja el correo en «Correos sin asignar». Su contenido se guarda cifrado, como un documento."""
    async with Session() as s:
        mail = Mail(
            broker_id=broker_id,
            kind=kind,
            status="UNASSIGNED",
            reason=reason,
            candidates=[c.id for c in found],
            attachments=len(files),
            channel=channel,
            broker_reference=own_reference or broker_reference(text),
            kinds=sorted({f.kind for f in files if f.kind and f.part is not None}),
            parts=[],
            note="",
        )
        s.add(mail)
        await s.flush()
        key = mail_key(mail.id)
        record = {
            "text": text,
            "files": [f.record() for f in files],
        }
        mail.content_uri, mail.content_sha256 = await store_record(key, "mail", record)
        if customers := nifs("\n".join(pages)):
            # Así el borrado de datos de ese cliente alcanza también a este correo. Con varios clientes manda
            # el primero: hasta que alguien lo reparta, los demás comparten su clave.
            await http(
                "POST",
                f"{config.CODEC_URL}/kms/keys/{key}/bind",
                json={"customer_ref": customer_ref(customers[0])},
                headers={"x-kms-token": config.KMS_TOKEN},
            )
        s.add(AuditEvent(actor="system", event="MAIL_UNASSIGNED", details={"mail": key, "reason": reason}))
        await s.commit()
    return {"case_id": None, "mail_id": key, "kind": kind, "status": "UNASSIGNED", "reason": reason}


def mail_key(mail_id: int) -> str:
    return f"MAIL-{mail_id}"
