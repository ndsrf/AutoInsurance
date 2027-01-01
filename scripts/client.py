"""Cliente de las APIs públicas de la plataforma, compartido por la demo y el CLI."""

import os
import time
import uuid
from collections.abc import Callable, Sequence
from typing import Any

import httpx

GATEWAY = os.environ.get("GATEWAY_URL", "http://localhost:8000")
AUTH = os.environ.get("AUTH_URL", "http://localhost:8001")
CODEC = os.environ.get("CODEC_URL", "http://localhost:8002")
PAS = os.environ.get("PAS_URL", "http://localhost:8003")
TIMEOUT = 60
# El superusuario ve todos los Expedientes y maneja el simulador, pero no decide nada.
READER = "super.lectura"

http = httpx.Client(timeout=30, follow_redirects=True)
tokens: dict[str, str] = {}


class ApiError(RuntimeError):
    def __init__(self, status: int, detail: Any) -> None:
        super().__init__(f"{status}: {detail}")
        self.status, self.detail = status, detail


def api(user: str, method: str, path: str, **kw: Any) -> httpx.Response:
    if user not in tokens:
        r = http.post(f"{AUTH}/login", json={"username": user})
        ok(r)
        tokens[user] = r.json()["access_token"]
        http.cookies.clear()
    headers = {"Authorization": f"Bearer {tokens[user]}"} | kw.pop("headers", {})
    return http.request(method, GATEWAY + path, headers=headers, **kw)


def ok(r: httpx.Response) -> Any:
    if r.is_error:
        try:
            detail = r.json()["detail"]
        except (ValueError, KeyError, TypeError):
            detail = r.text[:300]
        raise ApiError(r.status_code, detail)
    return r.json()


def launch(scenario: str, channel: str = "EMAIL", **kw: Any) -> str:
    known = {c["id"] for c in ok(api(READER, "GET", "/cases?limit=500"))}
    body = {"scenario": scenario, "channel": channel, **kw}
    result = ok(api(READER, "POST", "/sim/launch", json=body))
    if result["case_id"]:
        return result["case_id"]

    # Por SFTP el expediente aparece cuando el vigilante recoge el fichero.
    def collected() -> str | None:
        for c in ok(api(READER, "GET", "/cases?limit=500")):
            if c["id"] not in known and (c["document"] or {}).get("filename") == result["filename"]:
                return c["id"]
        return None

    return poll(collected, f"recogida SFTP de {result['filename']}")


def send_email(
    sender: str,
    message_id: str,
    files: Sequence[tuple[str, bytes]] = (),
    dmarc: str = "pass",
    subject: str = "",
    body: str = "",
) -> httpx.Response:
    form = {"sender": sender, "message_id": message_id, "spf": "pass", "dkim": "pass", "dmarc": dmarc}
    form |= {"subject": subject, "body": body}
    attached = [("file", file) for file in files] or None
    return api(READER, "POST", "/ingest/email", data=form, files=attached)


def opened(sent: dict[str, Any]) -> str:
    """El Expediente de un correo. Si ha quedado sin asignar, por parecerse a otro abierto, abre uno nuevo."""
    if sent["case_id"]:
        return sent["case_id"]
    who = "laura.claims" if sent["kind"] in ("CLAIM", "PREMIUM") else "ana.underwriter"
    return ok(api(who, "POST", f"/mails/{sent['mail_id']}/open", json={"kind": sent["kind"]}))["case_id"]


def broker_request(case_id: str) -> dict[str, Any]:
    """La petición o la oferta sin contestar de un expediente, con el correo del bróker que debe responder."""
    found = ok(api(READER, "GET", "/sim/mailbox"))["requests"]
    if mine := next((r for r in found if r["case_id"] == case_id), None):
        return mine
    raise ApiError(404, "Ese expediente no espera al bróker")


def complete_application(case_id: str) -> bytes:
    r = api(READER, "GET", f"/sim/complete/{case_id}.pdf")
    if r.is_error:
        ok(r)
    return r.content


def reply(
    case_id: str, text: str = "", files: Sequence[tuple[str, bytes]] = (), sender: str = ""
) -> httpx.Response:
    """Contesta como lo haría el bróker: un correo con la referencia en el asunto."""
    return send_email(
        sender or broker_request(case_id)["sender"],
        uuid.uuid4().hex,
        files,
        subject=f"RE: {case_id}",
        body=text,
    )


def poll(fn: Callable[[], Any], what: str, timeout: float = TIMEOUT) -> Any:
    limit = time.monotonic() + timeout
    while time.monotonic() < limit:
        if value := fn():
            return value
        time.sleep(0.4)
    raise TimeoutError(f"Tiempo agotado: {what}")


def case(case_id: str) -> dict[str, Any]:
    return ok(api(READER, "GET", f"/cases/{case_id}"))


def wait(case_id: str, *statuses: str, timeout: float = TIMEOUT) -> dict[str, Any]:
    last: dict[str, Any] = {}

    def reached() -> dict[str, Any] | None:
        nonlocal last
        r = api(READER, "GET", f"/cases/{case_id}")
        if r.status_code == 404:
            return None
        last = ok(r)
        return last if last["status"] in statuses else None

    try:
        return poll(reached, f"{case_id} en {'/'.join(statuses)}", timeout)
    except TimeoutError as e:
        raise TimeoutError(f"{e}; quedó en {last.get('status')}") from None


def issued(case_id: str) -> dict[str, Any]:
    """Espera la oferta, la acepta por correo como el bróker y espera la póliza."""
    wait(case_id, "OFFER_SENT")
    ok(reply(case_id, "Aceptamos la oferta."))
    return wait(case_id, "PENDING_SIGNATURE")


def assignee(case_id: str, after: str | None = None) -> str:
    """Quién tiene que decidir. `after` es quien acaba de firmar: se espera a que pase a otra persona."""

    def found() -> str | None:
        who = case(case_id)["assigned_to"]
        return who if who != after else None

    return poll(found, f"responsable de {case_id}", 30)


def decide(user: str, case_id: str, action: str = "APPROVE", **kw: Any) -> httpx.Response:
    """Tras una corrección, los datos nuevos se ven un instante antes de que el Expediente admita la decisión: espera."""
    limit = time.monotonic() + 15
    while True:
        r = api(user, "POST", f"/cases/{case_id}/decision", json={"action": action, **kw})
        if r.status_code != 409 or "inténtalo de nuevo" not in r.text or time.monotonic() > limit:
            return r
        time.sleep(0.3)
