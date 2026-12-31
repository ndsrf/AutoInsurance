"""Herramientas: Consultas de un servicio del cliente, contra el servicio de ejemplo de verdad (ADR 029)."""

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import CARLOS, COMPANY_A, COMPANY_B, MARTA, case_input
from test_rules_lifecycle import ALEX, NURIA, api  # noqa: F401
from test_workflows import result, reviewing, scenario

from aip import config, tools
from aip.llm.client import from_structured
from aip.rulebook import changed_sections
from aip.rulebook_files import InvalidPackage, check, dump, parse, read_tool
from aip.rules import company
from aip.rules.form import fields
from aip.services import evaluation

live = pytest.mark.asyncio(loop_scope="session")
TEMPLATE = Path(__file__).parents[2] / "herramientas/catastro"
FILE = (TEMPLATE / "herramienta.yaml").read_text(encoding="utf-8")
TOOL = read_tool("herramienta.yaml", FILE)
KEY = "clave-de-prueba"


def variant(**over):
    return TOOL.model_copy(update=over)


def serving(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def service(monkeypatch):
    """La plantilla que copia un developer, arrancada."""
    spec = importlib.util.spec_from_file_location("servicio", TEMPLATE / "servicio.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("CLAVE", KEY)
    monkeypatch.setenv("TOOL_KEY_CATASTRO", KEY)
    server = serving(module.Servicio)
    host = f"localhost:{server.server_port}"
    monkeypatch.setattr(config, "TOOL_HOSTS", frozenset({host}))
    yield variant(url=f"http://{host}/consulta")
    server.shutdown()


@pytest.fixture
def answering(monkeypatch):
    """Un servicio que contesta lo que se le diga."""
    servers = []
    monkeypatch.setenv("TOOL_KEY_CATASTRO", KEY)

    def start(body: bytes, status: int = 200, headers: dict | None = None):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(status)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        servers.append(server := serving(Handler))
        host = f"localhost:{server.server_port}"
        monkeypatch.setattr(config, "TOOL_HOSTS", frozenset({host}))
        return variant(url=f"http://{host}/x"), seen

    yield start
    for s in servers:
        s.shutdown()


# --- El fichero ------------------------------------------------------------------------------------------------
def test_the_template_is_the_one_the_demo_company_uses():
    assert COMPANY_A.tool("catastro") == TOOL
    assert COMPANY_B.tool("catastro") is None and COMPANY_B.lookup_facts("catastro")
    assert parse(dump(COMPANY_A)) == COMPANY_A


@pytest.mark.parametrize(
    ("was", "now", "why"),
    [
        ("http://catastro:8010/consulta", "http://api.example.com/x", "https"),
        ("http://catastro:8010/consulta", "https://yo:secreto@api.example.com/x", "https"),
        ("http://catastro:8010/consulta", "https://api.example.com/x?clave=1", "https"),
        ("tipo: numero}", "tipo: texto}", "valores admitidos"),
        ("campo: year", "campo: found", "ponle otro"),
        ("responde: {year: 2012}", "responde: {year: antiguo}", "no admite"),
        ('envia: {direccion: "Calle Inventada 1, Ningún Sitio"}', "envia: {calle: x}", "tiene que enviar"),
        ("    responde: {year: 2012}\n", "", "sin «responde»"),
        ("segundos: 5", "segundos: 60", "segundos"),
        ("clave: sí", "clave: sí\ncontrasena: hola", "no se conoce"),
    ],
)
def test_a_wrong_file_says_what_to_correct(was, now, why):
    assert was in FILE
    with pytest.raises(InvalidPackage, match=why):
        read_tool("herramienta.yaml", FILE.replace(was, now))


def test_a_tool_cannot_give_a_fact_that_the_line_already_has():
    raw = COMPANY_A.model_dump(mode="json")
    other = raw["herramientas"]["lista"][0] | {"id": "otro"}
    raw["herramientas"]["lista"].append(other)
    check(raw)  # sin usarla no estorba
    line = next(x for x in raw["ramos"] if x["id"] == "property")
    line["consultas"].append({"consulta": "otro", "con": "direccion"})
    with pytest.raises(InvalidPackage, match="mismo dato: anio_catastro"):
        check(raw)


# --- La llamada ------------------------------------------------------------------------------------------------
async def test_the_service_answers_like_the_product_did(service):
    for address in ("Gran Vía 45, Bilbao", "Camino de Tajogaite s/n", "Calle Inventada 1"):
        got, was = await tools.ask(service, [address]), evaluation.building(address)
        assert (got["found"], got.get("year")) == (was["found"], was.get("year"))
        assert got["labels"] == {"year": "Año según Catastro"}


async def test_the_probe_says_what_is_wrong(service, monkeypatch):
    assert (await tools.probe(service))["ok"]
    wrong = service.model_copy(deep=True)
    wrong.ejemplos[0].responde = {"year": 1900}
    found = await tools.probe(wrong)
    assert not found["ok"] and "1900" in found["checks"][0]["problem"]
    monkeypatch.setenv("TOOL_KEY_CATASTRO", "otra")
    assert "401" in (await tools.probe(service))["checks"][0]["problem"]
    monkeypatch.delenv("TOOL_KEY_CATASTRO")
    assert "TOOL_KEY_CATASTRO" in (await tools.probe(service))["checks"][0]["problem"]


async def test_the_probe_catches_a_service_that_ignores_the_key(answering):
    tool, _ = answering(b'{"found": true, "year": 2012}')
    checks = (await tools.probe(tool))["checks"]
    assert "tiene que contestar 401" in checks[-1]["problem"]


@pytest.mark.parametrize(
    ("body", "status", "why", "retry"),
    [
        (b"hola", 200, "JSON", False),
        (b'{"year": 2012}', 200, "found", False),
        (b'{"found": true, "year": "2012"}', 200, "tipo numero", False),
        (b'{"found": true, "year": NaN}', 200, "tipo numero", False),
        (b"x" * 70_000, 200, "64 KB", False),
        (b"secreto", 500, "500", True),
        (b"secreto", 400, "400", False),
        (b"", 302, "302", False),
    ],
)
async def test_an_answer_that_breaks_the_contract_is_no_answer(answering, body, status, why, retry):
    tool, _ = answering(body, status, {"Location": "http://127.0.0.1:1/"} if status == 302 else None)
    with pytest.raises(tools.ToolError, match=why) as e:
        await tools.ask(tool, ["Gran Vía 45"])
    assert e.value.retry is retry
    assert not any(x in str(e.value) for x in ("Gran Vía", KEY, "secreto"))


async def test_only_what_is_declared_goes_out_and_comes_in(answering):
    tool, seen = answering(b'{"found": true, "year": 2012, "titular": "Ana", "failed": true}')
    got = await tools.ask(tool, ["Gran Vía 45"])
    assert seen == [{"direccion": "Gran Vía 45"}]
    assert set(got) == {"found", "year", "label", "labels"}


async def test_only_authorised_servers_are_called(service, monkeypatch):
    monkeypatch.setattr(config, "TOOL_HOSTS", frozenset({"api.example.com"}))
    with pytest.raises(tools.ToolError, match="TOOL_HOSTS"):
        await tools.ask(service, ["Gran Vía 45"])


# --- La decisión -----------------------------------------------------------------------------------------------
def decide(answer: dict, package=COMPANY_A):
    data = scenario("property_auto")
    found = {
        "ubicacion": evaluation.geo(data["direccion"]),
        "siniestralidad": evaluation.losses(data["nif"]),
        "catastro": answer,
    }
    ex = from_structured("PROPERTY", data, fields("PROPERTY", package))
    return company.underwrite("PROPERTY", ex, {"lookups": found}, package, 0.9)[1]


def test_what_it_does_not_know_follows_the_file():
    assert decide({"found": False}).route == "AUTO_APPROVE"
    raw = COMPANY_A.model_dump(mode="json")
    raw["herramientas"]["lista"][0]["si_no_consta"] = "revisar"
    assert "diferencia_catastro" not in check(raw).silent("property")


def test_a_tool_that_failed_always_needs_a_person():
    """Aunque no constarle no sea una duda, no contestar sí lo es."""
    done = decide({"found": False, "failed": True, "label": "Catastro"})
    assert (done.route, done.reasons) == ("HUMAN_REVIEW", ["La herramienta Catastro no ha contestado bien"])


@live
async def test_a_tool_feeds_the_rules_of_its_line(harness):
    inp = case_input("PROPERTY", "SOL", scenario("property_auto"))
    done = await result(await harness.start("LineUnderwritingWorkflow", inp, inp.case_id))
    assert done.status == "PENDING_SIGNATURE"
    assert "catastro" in [name for name, _ in harness.world.lookups]


@live
async def test_a_broken_tool_does_not_stop_the_case(harness):
    harness.world.broken_tool = "catastro"
    inp = case_input("PROPERTY", "SOL", scenario("property_auto"))
    await reviewing(harness, await harness.start("LineUnderwritingWorkflow", inp, inp.case_id))
    assert "La herramienta Catastro no ha contestado bien" in harness.world.reasons()


# --- Aprobación ------------------------------------------------------------------------------------------------
def with_tool(**over) -> dict:
    raw = COMPANY_A.model_dump(mode="json")
    raw["herramientas"]["lista"][0] |= over
    return raw


def test_a_change_in_a_tool_also_touches_the_lines_that_use_it():
    assert changed_sections(COMPANY_A, check(with_tool(si_no_consta="revisar"))) == [
        "property",
        "herramientas",
    ]


async def test_a_tool_is_approved_by_governance_and_by_its_line(api, service):  # noqa: F811
    body = {"content": with_tool(url=service.url), "notes": "Otro servidor"}
    v = (await api.call(CARLOS, "POST", "/drafts", 201, json=body))["version"]
    done = await api.call(CARLOS, "POST", f"/versions/{v}/evaluate")
    assert done["evaluation"]["tools"][0]["ok"] and done["evaluation"]["passed"]
    assert (await api.approve(MARTA, v))["needs"] == ["herramientas"]
    done = await api.approve(NURIA, v)
    assert (done["status"], done["responsibles"]["herramientas"]) == ("active", NURIA.sub)


async def test_a_tool_that_does_not_answer_cannot_be_approved(api):  # noqa: F811
    body = {"content": with_tool(segundos=4), "notes": "x"}
    v = (await api.call(ALEX, "POST", "/drafts", 201, json=body))["version"]
    done = await api.call(ALEX, "POST", f"/versions/{v}/evaluate")
    assert not done["evaluation"]["passed"] and "Catastro" in done["blocker"]
    await api.approve(NURIA, v, 409)


async def test_the_portal_reads_a_loose_file(api):  # noqa: F811
    good = await api.call(ALEX, "POST", "/tool", files={"file": ("herramienta.yaml", FILE.encode())})
    assert good["id"] == "catastro" and good["ejemplos"]
    bad = {"file": ("herramienta.yaml", FILE.replace("clave: sí", "clave: quizá").encode())}
    await api.call(ALEX, "POST", "/tool", 422, files=bad)


async def test_the_datasets_do_not_need_an_answer_from_a_new_tool(api, service, monkeypatch):  # noqa: F811
    """Sus documentos no traen lo que contestaría: se deciden sin ella, y los casos propios la prueban."""
    monkeypatch.setenv("TOOL_KEY_REGISTRO", KEY)
    raw = with_tool()
    new = raw["herramientas"]["lista"][0] | {"id": "registro", "url": service.url}
    new["devuelve"] = [new["devuelve"][0] | {"id": "anio_registro"}]
    raw["herramientas"]["lista"].append(new)
    next(x for x in raw["ramos"] if x["id"] == "property")["consultas"].append(
        {"consulta": "registro", "con": "direccion"}
    )
    v = (await api.call(CARLOS, "POST", "/drafts", 201, json={"content": raw, "notes": "x"}))["version"]
    found = (await api.call(CARLOS, "POST", f"/versions/{v}/evaluate"))["evaluation"]
    assert found["passed"] and [t["tool"] for t in found["tools"]] == ["registro"]
