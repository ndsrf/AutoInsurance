"""Traductores remotos: servicios HTTP de la Compañía o de un bróker que hablan CDR (ADR 030).

Las mismas reglas que las Herramientas: servidor autorizado, clave fuera de las reglas, sin redirecciones, con límite de
tamaño y de tiempo, y errores que no llevan ni lo enviado ni la clave.
"""

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError

from ... import config
from ...rulebook import Integration, IntegrationExample, Package
from ..canonical.catalogs import ClaimStatus, Movement, ReceiptStatus
from ..canonical.events import EVENTS, CloudEvent, wrap
from ..canonical.models import Cdr, Submission
from ..ports import DeliveryAck, TranslationError
from . import cdr

MAX_BYTES = 256_000
# Lo que arregla el tiempo, o quien administra la instalación, se vuelve a intentar. Un 4xx, no.
PASSING = (401, 403, 404, 408, 425, 429)


class IntegrationError(RuntimeError):
    """Por qué no se ha podido. `retry`: si merece la pena volver a intentarlo."""

    def __init__(self, why: str, retry: bool = False, status: int | None = None) -> None:
        super().__init__(why)
        self.retry, self.status = retry, status


def key_name(i: Integration) -> str:
    return f"INTEGRATION_KEY_{i.id.upper()}"


def _auth(i: Integration) -> dict[str, str]:
    if not i.clave:
        return {}
    if not (key := os.environ.get(key_name(i))):
        raise IntegrationError(f"falta su clave: defínela en {key_name(i)}", retry=True)
    return {"Authorization": f"Bearer {key}"}


async def _post(i: Integration, url: str, body: bytes, headers: dict[str, str]) -> tuple[int, bytes]:
    if len(body) > MAX_BYTES:
        raise IntegrationError(f"lo que hay que enviar pasa de {MAX_BYTES // 1000} KB")
    try:
        async with (
            asyncio.timeout(i.segundos),  # el de httpx es por lectura: contestar a gotas lo alargaría
            httpx.AsyncClient(timeout=i.segundos, follow_redirects=False) as c,
            c.stream("POST", url, content=body, headers=headers) as r,
        ):
            data = b""
            async for part in r.aiter_bytes():
                data += part
                if len(data) > MAX_BYTES:
                    raise IntegrationError(f"contesta con más de {MAX_BYTES // 1000} KB")
            return r.status_code, data
    except (TimeoutError, httpx.TimeoutException) as e:
        raise IntegrationError(f"no contesta en {i.segundos:g} segundos", retry=True) from e
    except httpx.HTTPError as e:
        raise IntegrationError("no se puede conectar con el servicio", retry=True) from e


def _json(status: int, data: bytes) -> Any:
    if status != 200:
        passing = status >= 500 or status in PASSING
        raise IntegrationError(f"contesta con el código {status}, no 200", retry=passing, status=status)
    try:
        return json.loads(data)
    except ValueError as e:
        raise IntegrationError("no contesta con JSON válido") from e


class RemoteHttpTranslator:
    """Un traductor remoto. Con `url` se prueba en otro sitio, sin mirar la lista de servidores."""

    def __init__(self, integration: Integration, url: str | None = None) -> None:
        self.integration, self.url = integration, url

    async def _call(
        self, direction: str, type_: str, body: Any, key: str, auth: bool = True, fail: bool = False
    ) -> Any:
        i = self.integration
        host = urlsplit(i.url).netloc.lower()
        if self.url is None and host not in config.INTEGRATION_HOSTS:
            why = f"{host} no está en INTEGRATION_HOSTS, los servidores autorizados"
            raise IntegrationError(why, retry=True)
        headers = {
            "Content-Type": type_,
            "X-Idempotency-Key": key,
            "X-Integration-Direction": direction,
            **({"X-Dry-Run": "true"} if key.startswith(PROBE) else {}),
            **({"X-Simulate-Failure": "true"} if fail else {}),
            **(_auth(i) if auth else {}),
        }
        raw = json.dumps(body, ensure_ascii=False).encode()
        return _json(*await _post(i, self.url or i.url, raw, headers))

    async def to_cdr(self, payload: Any, *, key: str) -> Submission:
        """Entrada. Lo que no sea una `Submission` válida no pasa de aquí."""
        raw = await self._call("entrada", "application/json", payload, key)
        found = cdr.validate("Submission", raw)
        assert isinstance(found, Submission)
        return found

    async def deliver(self, event: CloudEvent, *, auth: bool = True) -> DeliveryAck:
        """Salida. La clave de idempotencia es la del hecho: un reintento no se aplica dos veces."""
        body = event.model_dump(mode="json")
        raw = await self._call("salida", "application/cloudevents+json", body, event.id, auth)
        try:
            return DeliveryAck.model_validate(raw)
        except ValidationError as e:
            raise IntegrationError("el acuse tiene que llevar «status», ACCEPTED o REJECTED") from e


# --- Prueba ----------------------------------------------------------------------------------------------------
PROBE = "prueba:"
_DEMO = {
    "id": "POL-0000-0001", "lob": "PROPERTY", "broker_id": "BRK-FICTICIO", "status": "SIGNED",
    "holder_name": "Almacenes Ficticios SL", "holder_nif": "B12345674",
    "terms": {"actividad": "Oficinas", "suma_asegurada": 900_000, "coberturas": ["Incendio", "Agua"]},
    "premium": 720, "deductible": 300, "billing": None, "source_case": "SOL-0000-0001",
    "premium_paid_at": None,
}  # fmt: skip


def demo_event(event_type: str) -> CloudEvent:
    """Un evento inventado de cada tipo, para probar sin datos de nadie."""
    at = datetime(2027, 3, 1, 9, tzinfo=UTC)
    start, ctx = at.date(), cdr.Context(company="compania-ficticia")
    row = _DEMO | {
        "signed_at": at, "created_at": at, "effective_from": start, "effective_to": start + timedelta(364)
    }  # fmt: skip
    receipt = cdr.receipts_to_cdr(row, row, Movement.NEW, ctx)[0]
    claim = cdr.claim_to_cdr(
        "CLM-0000-0001",
        {
            "coverage": {"coverage": "Agua", "claimed": 900, "payable": 600},
            "extraction": {"fields": {"fecha": {"value": "2027-02-27"}}},
        },
        row,
        ctx,
        status=ClaimStatus.APPROVED,
        reported_at=at,
        updated_at=at,
    )
    signed = {"status": "SIGNED", "signed_at": at, "created_at": at, "premium_paid_at": None}
    offer = {
        "number": 1, "sent_at": at, "valid_until": at + timedelta(30), "effective_from": start,
        "effective_to": start + timedelta(364), "deductible": 300, "premium": 720, "coverages": ["Incendio"],
    }  # fmt: skip
    found: dict[str, Cdr] = {
        "submission.received": cdr.submission_to_cdr(
            {"tomador": row["holder_name"], "nif": row["holder_nif"], "suma_asegurada": 900_000},
            ctx, case_id="SOL-0000-0001", lob="PROPERTY", broker_id="BRK-FICTICIO", received_at=at,
        ),
        "quote.offered": cdr.quote_to_cdr(
            offer, ctx, case_id="SOL-0000-0001", lob="PROPERTY", broker_id="BRK-FICTICIO",
            holder=row["holder_name"],
        ),
        "policy.bound": cdr.policy_to_cdr(row, ctx, start),
        "endorsement.issued": cdr.endorsement_to_cdr(
            {"id": "END-0000-0001", "changes": {"suma_asegurada": 950_000}, "premium_delta": 40, **signed},
            row, ctx, start,
        ),
        "policy.renewed": cdr.renewal_to_cdr({**row, "id": "RNV-0000-0001"}, row, ctx, start),
        "receipt.issued": receipt,
        "receipt.paid": receipt.model_copy(update={"status": ReceiptStatus.PAID, "paid_at": at}),
        "receipt.mismatched": cdr.mismatched(receipt, 720, 700),
        "claim.opened": claim,
        "claim.paid": cdr.payment_to_cdr(claim, "TRF-0000-0001", 600, at),
    }  # fmt: skip
    assert set(found) == set(EVENTS)
    return wrap(
        event_type, "PRUEBA", found[event_type], key=f"{PROBE}{event_type}", time=at,
        company="compania-ficticia", broker="BRK-FICTICIO",
    )  # fmt: skip


def _differs(expected: Any, got: Any, path: str = "") -> list[str]:
    """Lo esperado tiene que estar; lo que sobra no importa."""
    if isinstance(expected, dict) and isinstance(got, dict):
        return [x for k, v in expected.items() for x in _differs(v, got.get(k), f"{path}.{k}" if path else k)]
    return [] if expected == got else [f"en «{path}» contesta {got!r} y no {expected!r}"]


async def _example(t: RemoteHttpTranslator, n: int, e: IntegrationExample) -> str | None:
    try:
        if e.evento:
            ack = await t.deliver(demo_event(e.evento))
            return "; ".join(_differs({"status": "ACCEPTED"} | e.responde, ack.model_dump())) or None
        found = await t.to_cdr(e.envia, key=f"{PROBE}{n}")
    except TranslationError as error:
        return f"no cumple el CDR: {error}"
    except IntegrationError as error:
        if not e.evento and not e.responde and error.status == 422:
            return None
        return str(error)
    if not e.responde:
        return "lo da por bueno: tiene que contestar 422"
    return "; ".join(_differs(e.responde, found.model_dump(mode="json"))) or None


async def _answers(t: RemoteHttpTranslator, expected: int, when: str, **how: bool) -> str | None:
    """Si contesta con ese código al primer ejemplo, enviado de otra manera."""
    first = t.integration.ejemplos[0]
    direction, body = "entrada", first.envia
    if first.evento:
        direction, body = "salida", demo_event(first.evento).model_dump(mode="json")
    try:
        await t._call(direction, "application/json", body, PROBE, **how)
    except IntegrationError as e:
        return None if e.status == expected else f"{when}, {e}: tiene que contestar {expected}"
    return f"{when} contesta 200: tiene que contestar {expected}"


async def probe(i: Integration, url: str | None = None) -> dict[str, Any]:
    """Prueba el servicio de verdad con los ejemplos del fichero. Dice qué hay que corregir."""
    t = RemoteHttpTranslator(i, url)
    found = [
        {"check": f"Ejemplo {n} ({e.evento or 'entrada'})", "problem": await _example(t, n, e)}
        for n, e in enumerate(i.ejemplos, 1)
    ]
    if any(f["problem"] is None for f in found):
        if i.clave:
            why = await _answers(t, 401, "sin la clave", auth=False)
            found.append({"check": "Rechaza a quien no trae la clave (401)", "problem": why})
        why = await _answers(t, 503, "con X-Simulate-Failure", fail=True)
        found.append({"check": "Avisa de un fallo pasajero (503)", "problem": why})
    return {"tool": i.id, "label": i.nombre, "checks": found, "ok": all(f["problem"] is None for f in found)}


def changed(draft: Package, active: Package) -> list[Integration]:
    """Las que un borrador añade o cambia: son las que hay que probar."""
    return [i for i in getattr(draft.integraciones, "lista", []) if active.integration(i.id) != i]
