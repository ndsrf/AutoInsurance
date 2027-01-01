"""Integraciones: el contrato HTTP con los traductores remotos, su comprobación y los envíos con reintento."""

import importlib.util
import json
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest
from conftest import ANA, CARLOS, COMPANY_A, COMPANY_B
from sqlalchemy import select
from test_interop_eiac import ask, desk, sign, unsigned  # noqa: F401
from test_renewals import database, pas_api  # noqa: F401
from test_rules_lifecycle import ALEX, NURIA, api  # noqa: F401
from test_tools import serving

from aip import config
from aip.contracts import Identity
from aip.db import Delivery
from aip.interop import dispatch
from aip.interop.adapters.remote_http import (
    MAX_BYTES,
    IntegrationError,
    RemoteHttpTranslator,
    probe,
)
from aip.interop.ports import TranslationError
from aip.rulebook import problems
from aip.rulebook_files import InvalidPackage, dump, parse, read_integration
from aip.services.gateway import ingest
from aip.services.gateway import interop as gateway

TEMPLATE = Path(__file__).parents[2] / "integraciones" / "ejemplo_broker"
FILE = (TEMPLATE / "integracion.yaml").read_text()
LINK = read_integration("integracion.yaml", FILE)
KEY = "clave-de-prueba"
ATLAS = Identity(sub="BRK-ATLAS", name="Atlas", roles=["broker"])
ORDER = LINK.ejemplos[0].envia


def variant(**over):
    return LINK.model_copy(update=over)


@pytest.fixture
def service(monkeypatch):
    """La plantilla que copia un cliente, arrancada."""
    spec = importlib.util.spec_from_file_location("servicio_broker", TEMPLATE / "servicio.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("CLAVE", KEY)
    monkeypatch.setenv("INTEGRATION_KEY_EJEMPLO_BROKER", KEY)
    server = serving(module.Servicio)
    host = f"localhost:{server.server_port}"
    monkeypatch.setattr(config, "INTEGRATION_HOSTS", frozenset({host}))
    yield variant(url=f"http://{host}/traducir")
    server.shutdown()


@pytest.fixture
def answering(monkeypatch):
    """Un servicio que contesta lo que se le diga, y lo que ha recibido."""
    servers = []
    monkeypatch.setenv("INTEGRATION_KEY_EJEMPLO_BROKER", KEY)

    def start(body: object, status: int = 200, headers: dict | None = None):
        seen, now = [], {"status": status, "body": body}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                seen.append((dict(self.headers), json.loads(raw)))
                self.send_response(now["status"])
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                b = now["body"]
                self.wfile.write(b if isinstance(b, bytes) else json.dumps(b).encode())

            def log_message(self, *_):
                pass

        servers.append(server := serving(Handler))
        host = f"localhost:{server.server_port}"
        monkeypatch.setattr(config, "INTEGRATION_HOSTS", frozenset({host}))
        return variant(url=f"http://{host}/x"), seen, now

    yield start
    for s in servers:
        s.shutdown()


# --- El fichero ------------------------------------------------------------------------------------------------------
def test_the_template_is_the_one_the_demo_company_uses():
    assert COMPANY_A.integration("ejemplo_broker") == LINK
    assert COMPANY_B.integration("ejemplo_broker") is None and COMPANY_B.integraciones.eiac
    assert parse(dump(COMPANY_A)) == COMPANY_A


@pytest.mark.parametrize(
    ("was", "now", "why"),
    [
        ("http://ejemplo-broker:8020/traducir", "http://api.example.com/x", "https"),
        ("http://ejemplo-broker:8020/traducir", "https://yo:secreto@api.example.com/x", "https"),
        ("direccion: ambas", "direccion: dentro", "direccion"),
        ("direccion: ambas", "direccion: entrada", "eventos"),
        ("policy.bound, receipt", "poliza.nueva, receipt", "poliza.nueva"),
        ("segundos: 5", "segundos: 60", "segundos"),
        ("clave: sí", "clave: sí\ncontrasena: hola", "contrasena"),
    ],
)
def test_a_wrong_file_says_what_to_correct(was, now, why):
    assert was in FILE
    with pytest.raises(InvalidPackage) as e:
        read_integration("integracion.yaml", FILE.replace(was, now))
    assert why in " ".join(e.value.problems)


def test_two_integrations_cannot_share_an_id():
    box = COMPANY_A.integraciones
    twice = COMPANY_A.model_copy(update={"integraciones": box.model_copy(update={"lista": [LINK, LINK]})})
    assert problems(twice)


# --- Entrada -----------------------------------------------------------------------------------------------------------
async def test_the_format_of_a_broker_becomes_cdr(service):
    found = await RemoteHttpTranslator(service).to_cdr(ORDER, key="k")
    assert (found.line.id, found.holder.name, found.sum_insured) == (
        "property",
        "Almacenes Ficticios SL",
        900_000,
    )


async def test_the_call_follows_the_contract(answering):
    link, seen, _ = answering({}, 503)
    with pytest.raises(IntegrationError):
        await RemoteHttpTranslator(link).to_cdr({"ref": "X"}, key="BRK-ATLAS:1")
    ((headers, body),) = seen
    assert headers["Authorization"] == f"Bearer {KEY}" and headers["X-Idempotency-Key"] == "BRK-ATLAS:1"
    assert headers["X-Integration-Direction"] == "entrada" and "X-Dry-Run" not in headers
    assert body == {"ref": "X"}


@pytest.mark.parametrize("answer", [{"poliza": "1"}, [], "hola", {"submission_id": "1", "sum_insured": "9"}])
async def test_what_is_not_cdr_stops_at_the_border(answering, answer):
    link, _, _ = answering(answer)
    with pytest.raises(TranslationError):
        await RemoteHttpTranslator(link).to_cdr(ORDER, key="k")


@pytest.mark.parametrize(
    ("body", "status", "headers", "why", "retry"),
    [
        ({}, 401, None, "401", True),
        ({}, 503, None, "503", True),
        ({}, 422, None, "422", False),
        ({}, 302, {"Location": "http://localhost:1/otro"}, "302", False),
        (b"<html>", 200, None, "JSON", False),
        (b"x" * (MAX_BYTES + 1), 200, None, "más de", False),
    ],
)
async def test_an_answer_that_breaks_the_contract_is_an_error(answering, body, status, headers, why, retry):
    link, seen, _ = answering(body, status, headers)
    with pytest.raises(IntegrationError, match=why) as e:
        await RemoteHttpTranslator(link).to_cdr(ORDER, key="k")
    assert e.value.retry is retry and len(seen) == 1, "no se sigue ninguna redirección"
    assert KEY not in str(e.value) and "Ficticios" not in str(e.value)


async def test_only_authorised_servers_are_called(service, monkeypatch):
    monkeypatch.setattr(config, "INTEGRATION_HOSTS", frozenset())
    with pytest.raises(IntegrationError, match="INTEGRATION_HOSTS"):
        await RemoteHttpTranslator(service).to_cdr(ORDER, key="k")


async def test_without_its_key_nothing_is_sent(service, monkeypatch):
    monkeypatch.delenv("INTEGRATION_KEY_EJEMPLO_BROKER")
    with pytest.raises(IntegrationError, match="INTEGRATION_KEY_EJEMPLO_BROKER"):
        await RemoteHttpTranslator(service).to_cdr(ORDER, key="k")


# --- La comprobación -----------------------------------------------------------------------------------------------------
async def test_the_template_passes_its_own_check(service):
    found = await probe(service)
    assert found["ok"], found
    assert [c["check"] for c in found["checks"]][-2:] == [
        "Rechaza a quien no trae la clave (401)", "Avisa de un fallo pasajero (503)",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "status", "why"),
    [({"poliza": "1"}, 200, "no cumple el CDR"), ({}, 401, "401"), ({}, 503, "503")],
)
async def test_the_check_says_what_is_wrong(answering, answer, status, why):
    link, _, _ = answering(answer, status)
    found = await probe(link)
    assert not found["ok"] and why in found["checks"][0]["problem"]


async def test_the_check_catches_a_service_that_lets_anyone_in(answering):
    link, _, _ = answering({"status": "ACCEPTED"})
    only = link.model_copy(update={"ejemplos": [LINK.ejemplos[-1]]})
    why = {c["check"]: c["problem"] for c in (await probe(only))["checks"]}
    assert "tiene que contestar 401" in why["Rechaza a quien no trae la clave (401)"]
    assert "tiene que contestar 503" in why["Avisa de un fallo pasajero (503)"]


# --- Salida ----------------------------------------------------------------------------------------------------------------
@pytest.fixture
async def sending(desk, pas_api, monkeypatch):  # noqa: F811
    """Una póliza de Atlas recién firmada y las Integraciones de la Compañía en otra dirección."""
    monkeypatch.setattr(dispatch, "Session", desk.session)
    desk.seed(unsigned("POL-2026-1001"))
    desk.seed(unsigned("POL-2026-1002"))
    for ref in ("POL-2026-1001", "POL-2026-1002"):
        await sign(pas_api, ref)

    def use(link):
        box = COMPANY_A.integraciones.model_copy(update={"lista": [link]})
        rules = COMPANY_A.model_copy(update={"integraciones": box})
        for module in (dispatch, gateway.outbox):
            monkeypatch.setattr(module.rulebook_store, "package_of", lambda _: rules)

    return desk, use


def deliveries(db) -> list[Delivery]:
    return db.rows(select(Delivery).order_by(Delivery.id))


async def again(db) -> None:
    """Como si ya hubiera pasado la espera."""
    async with db.session() as s:
        for d in await s.scalars(select(Delivery)):
            d.next_at = datetime.now(UTC) - timedelta(1)
        await s.commit()
    await dispatch.send_due()


async def test_each_event_reaches_only_who_asked_for_it(sending, answering):
    db, use = sending
    link, seen, _ = answering({"status": "ACCEPTED", "reference": "N-1"})
    use(link)
    assert await dispatch.fan_out() == 2 and await dispatch.fan_out() == 0
    await dispatch.send_due()
    assert [(b["type"], b["brokerid"]) for _, b in seen] == [
        ("policy.bound", "BRK-ATLAS"), ("receipt.issued", "BRK-ATLAS"),
    ]  # fmt: skip
    assert seen[0][0]["X-Idempotency-Key"] == "policy.bound:POL-2026-1001"
    assert seen[0][0]["Content-Type"] == "application/cloudevents+json"
    assert [(d.status, d.reference, d.attempts) for d in deliveries(db)] == [("ACCEPTED", "N-1", 1)] * 2
    assert await dispatch.send_due() == 0


async def test_a_passing_failure_is_tried_again_with_the_same_key(sending, answering):
    db, use = sending
    link, seen, now = answering({}, 503)
    use(variant(url=link.url, eventos=["policy.bound"]))
    await dispatch.fan_out()
    await dispatch.send_due()
    (d,) = deliveries(db)
    assert (d.status, d.attempts) == ("PENDING", 1) and "503" in d.detail
    assert await dispatch.send_due() == 0, "espera antes de insistir"
    now.update(status=200, body={"status": "ACCEPTED"})
    await again(db)
    (d,) = deliveries(db)
    assert (d.status, d.attempts) == ("ACCEPTED", 2)
    assert len({h["X-Idempotency-Key"] for h, _ in seen}) == 1


async def test_it_gives_up_after_some_attempts(sending, answering, monkeypatch):
    db, use = sending
    monkeypatch.setattr(dispatch, "MAX_ATTEMPTS", 2)
    link, _, _ = answering({}, 503)
    use(variant(url=link.url, eventos=["policy.bound"]))
    await dispatch.fan_out()
    await dispatch.send_due()
    await again(db)
    (d,) = deliveries(db)
    assert d.status == "REJECTED" and "2 intentos" in d.detail


@pytest.mark.parametrize(
    ("answer", "status", "detail"),
    [
        ({"status": "REJECTED", "errors": ["ramo desconocido"]}, 200, "ramo desconocido"),
        ({}, 400, "400"),
        ({"ok": 1}, 200, "acuse"),
    ],
)
async def test_a_refusal_is_final_until_a_person_says_so(sending, ask, answering, answer, status, detail):  # noqa: F811
    db, use = sending
    link, _, now = answering(answer, status)
    use(variant(url=link.url, eventos=["policy.bound"]))
    await dispatch.fan_out()
    await dispatch.send_due()
    (d,) = deliveries(db)
    assert d.status == "REJECTED" and detail in d.detail
    (shown,) = (await ask(NURIA, "GET", "/connectors"))["connectors"]
    assert shown["state"] == "FAILING" and shown["recent"][0]["detail"] == d.detail
    await ask(ANA, "POST", f"/deliveries/{d.id}/retry", 403)
    await ask(NURIA, "POST", f"/deliveries/{d.id}/retry")
    now.update(status=200, body={"status": "ACCEPTED"})
    await dispatch.send_due()
    assert deliveries(db)[0].status == "ACCEPTED"
    await ask(NURIA, "POST", f"/deliveries/{d.id}/retry", 409)


def test_the_wait_grows_up_to_a_limit():
    waits = [dispatch.wait_after(n) for n in range(1, dispatch.MAX_ATTEMPTS + 1)]
    assert waits == sorted(waits) and waits[0] == dispatch.FIRST_WAIT and waits[-1] == dispatch.LONGEST_WAIT


# --- Una solicitud que entra -------------------------------------------------------------------------------------------------
@pytest.fixture
def submitted(desk, monkeypatch):  # noqa: F811
    """Lo que llega al Ingestion Gateway, sin abrir nada."""
    got = []

    async def submit(**kw):
        got.append(kw)
        return {"case_id": "SOL-1"}

    monkeypatch.setattr(gateway, "submit", submit)
    monkeypatch.setattr(ingest, "Session", desk.session)
    return got


@pytest.mark.parametrize("who", [ATLAS, ANA])
async def test_a_translated_request_enters_like_any_other(sending, ask, service, submitted, who):  # noqa: F811
    sending[1](service)
    query = "" if who is ATLAS else "?broker_id=BRK-ATLAS"
    await ask(who, "POST", f"/inbound/ejemplo_broker{query}", 202, json=ORDER)
    (got,) = submitted
    assert (got["broker_id"], got["kind"], got["own_reference"]) == ("BRK-ATLAS", "PROPERTY", "AT-0001")
    assert got["structured"]["suma_asegurada"] == 900_000 and got["structured"]["nif"] == "B12345674"


async def test_nothing_enters_if_the_translation_is_wrong(sending, ask, answering, submitted):  # noqa: F811
    _, use = sending
    link, _, now = answering({"poliza": "1"})
    use(link)
    await ask(ATLAS, "POST", "/inbound/ejemplo_broker", 422, json=ORDER)
    now.update(status=503)
    await ask(ATLAS, "POST", "/inbound/ejemplo_broker", 503, json=ORDER)
    other = ATLAS.model_copy(update={"sub": "BRK-SUR"})
    await ask(other, "POST", "/inbound/ejemplo_broker", 404, json=ORDER)
    assert submitted == []


# --- Cómo se aprueba -------------------------------------------------------------------------------------------------------------
def with_link(**over) -> dict:
    content = COMPANY_A.model_dump(mode="json")
    content["integraciones"]["lista"] = [LINK.model_dump(mode="json") | over]
    return content


async def test_governance_approves_an_integration_that_answers(api, service):  # noqa: F811
    body = {"content": with_link(url=service.url), "notes": "Otro servidor"}
    v = (await api.call(CARLOS, "POST", "/drafts", 201, json=body))["version"]
    done = await api.call(CARLOS, "POST", f"/versions/{v}/evaluate")
    assert done["evaluation"]["tools"][0]["ok"] and done["evaluation"]["passed"]
    done = await api.approve(NURIA, v)
    assert (done["status"], done["responsibles"]["integraciones"]) == ("active", NURIA.sub)


async def test_an_integration_that_does_not_answer_cannot_be_approved(api):  # noqa: F811
    body = {"content": with_link(segundos=4), "notes": "x"}
    v = (await api.call(ALEX, "POST", "/drafts", 201, json=body))["version"]
    done = await api.call(ALEX, "POST", f"/versions/{v}/evaluate")
    assert not done["evaluation"]["passed"] and LINK.nombre in done["blocker"]
    await api.approve(NURIA, v, 409)


async def test_the_portal_reads_a_loose_file(api):  # noqa: F811
    good = await api.call(ALEX, "POST", "/integration", files={"file": ("integracion.yaml", FILE.encode())})
    assert good["id"] == "ejemplo_broker" and good["ejemplos"]
    bad = {"file": ("integracion.yaml", FILE.replace("direccion: ambas", "direccion: x").encode())}
    await api.call(ALEX, "POST", "/integration", 422, files=bad)
