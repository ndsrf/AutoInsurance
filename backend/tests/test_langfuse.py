"""Copia opcional en Langfuse: qué se envía, qué no y que se puede borrar."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from temporalio.testing import ActivityEnvironment
from test_agent import CFG, pages
from test_model_support import Database

from aip import config, langfuse
from aip.activities import llm
from aip.contracts import Identity, Role
from aip.db import Case, Customer, LlmCall
from aip.langfuse_compare import parse_model
from aip.llm import client
from aip.services.gateway import governance

NOW = datetime(2027, 1, 1, tzinfo=UTC)
GOVERNOR = Identity(sub="admin.arch", name="Alex", roles=[Role.GOVERNANCE])


@pytest.fixture
def db(monkeypatch):
    base = Database()
    monkeypatch.setattr(llm, "Session", base.session)

    async def stored(key_id, record):
        return "s3://x", "0"

    monkeypatch.setattr(llm, "store_trace", stored)
    return base


@pytest.fixture
def sent(monkeypatch):
    """Langfuse encendido, con lo que se le envía a la vista."""
    spans = []
    monkeypatch.setattr(config, "LANGFUSE_URL", "http://langfuse")
    monkeypatch.setattr(langfuse, "queue", lambda: SimpleNamespace(on_end=spans.append))
    return spans


@pytest.fixture
def deleted(monkeypatch):
    """Las trazas que se le pide borrar. Con `down`, no contesta."""
    calls = SimpleNamespace(ids=[], down=False)

    def answer(request: httpx.Request) -> httpx.Response:
        if calls.down:
            raise httpx.ConnectError("caído")
        assert (request.method, request.url.path) == ("DELETE", "/api/public/traces")
        calls.ids += json.loads(request.content)["traceIds"]
        return httpx.Response(200, json={})

    def api() -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url="http://langfuse/api/public", transport=httpx.MockTransport(answer))

    monkeypatch.setattr(langfuse, "api", api)
    return calls


async def read(kind: str = "claim_normal", case_id: str = "CLM-1") -> None:
    trace = llm._tracer(case_id, "sha")
    await client.extract(CFG, "LIFE" if kind.startswith("life") else "CLAIM", pages(kind), trace=trace)


def call(case_id: str, at: datetime, copied: bool = True) -> LlmCall:
    return LlmCall(
        workflow_id=case_id, agent_id="a", config_version="v1", prompt_version="v1", provider="mock",
        model="perfecto", tokens_in=1, tokens_out=1, latency_ms=0, at=at, copied=copied,
    )  # fmt: skip


def case(case_id: str, customer: str) -> Case:
    return Case(
        id=case_id, kind="CLAIM", namespace="claims", channel="EMAIL", broker_id="B",
        customer_ref=customer, closed_at=NOW,
    )  # fmt: skip


def ids(*cases: str) -> set[str]:
    return {f"{langfuse.trace_id(c):032x}" for c in cases}


async def test_without_langfuse_nothing_is_sent(db, monkeypatch):
    monkeypatch.setattr(config, "LANGFUSE_URL", "")
    monkeypatch.setattr(langfuse, "queue", lambda: pytest.fail("no se debe enviar nada"))
    await read()
    assert not any(c.copied for c in db.rows(select(LlmCall)))


async def test_a_case_is_one_trace_with_redacted_text(db, sent):
    await read()
    calls = [s for s in sent if s.parent]
    roots = [s for s in sent if not s.parent]
    assert {f"{s.context.trace_id:032x}" for s in sent} == ids("CLM-1")
    # La raíz se repite: solo se queda en una si no cambian su identificador ni su principio.
    assert len({(s.context.span_id, s.start_time) for s in roots}) == 1
    assert {s.parent.span_id for s in calls} == {roots[0].context.span_id}
    # Privacidad ve el documento antes de ocultar nada: de ella no se copia el texto.
    privacy = [s for s in calls if s.name == "privacy-agent"]
    assert privacy and not any("langfuse.observation.input" in s.attributes for s in privacy)
    texts = [str(s.attributes.get("langfuse.observation.input")) for s in calls]
    assert any("[[NIF_1]]" in t for t in texts) and not any("B29000011" in t for t in texts)
    assert {s.attributes["langfuse.environment"] for s in sent} == {"ia-simulada"}


async def test_health_data_is_never_copied(db, sent):
    await read("life_auto", "SOL-1")
    calls = [s for s in sent if s.parent]
    assert calls
    for s in calls:
        assert not {"langfuse.observation.input", "langfuse.observation.output"} & set(s.attributes)
        assert "langfuse.observation.usage_details" in s.attributes


async def test_a_failed_call_is_copied_with_its_error(db, sent, monkeypatch):
    async def down(*_):
        raise client.ProviderError("caído")

    monkeypatch.setitem(client.PROVIDERS, "mock", down)
    with pytest.raises(client.ProviderError):
        await read()
    assert [s.status.description for s in sent if s.parent] == ["caído"]


async def test_erasing_a_customer_also_deletes_the_copies(db, sent, deleted, monkeypatch):
    db.seed(
        Customer(ref="c1", display_name="Uno"), case("CLM-1", "c1"), case("CLM-2", "c1"),
        call("CLM-1", NOW), call("CLM-2", NOW, copied=False), call("CLM-9", NOW),
    )  # fmt: skip
    destroyed = []

    async def kms(*_, **__):
        destroyed.append("c1")
        return {"destroyed": ["CLM-1"]}

    async def audit(*_):
        pass

    monkeypatch.setattr(governance, "http", kms)
    monkeypatch.setattr(governance, "_audit", audit)
    request = SimpleNamespace(headers={"authorization": "Bearer x"})

    # Sin Langfuse no se dan por borradas, y tampoco se destruye la clave: se puede repetir.
    deleted.down = True
    async with db.session() as s:
        with pytest.raises(HTTPException) as e:
            await governance.shred("c1", request, s, GOVERNOR)
    assert e.value.status_code == 503 and not destroyed
    deleted.down = False
    async with db.session() as s:
        await governance.shred("c1", request, s, GOVERNOR)
    assert set(deleted.ids) == ids("CLM-1") and destroyed


async def test_copies_that_exist_block_the_erasure_even_when_langfuse_is_off(db, deleted, monkeypatch):
    monkeypatch.setattr(config, "LANGFUSE_URL", "")
    db.seed(call("CLM-1", NOW))
    async with db.session() as s:
        with pytest.raises(langfuse.Unavailable):
            await langfuse.forget(s, ["CLM-1"])
        assert await langfuse.forget(s, ["CLM-2"]) == 0


async def test_copies_expire_and_erased_customers_are_checked_again(db, sent, deleted):
    old, recent = NOW - timedelta(days=31), NOW - timedelta(days=1)
    db.seed(
        Customer(ref="gone", display_name="", shredded_at=NOW - timedelta(minutes=10)),
        Customer(ref="just", display_name="", shredded_at=NOW - timedelta(minutes=1)),
        case("ERASED", "gone"), case("JUST", "just"),
        call("OLD", old), call("ACTIVE", old), call("ACTIVE", recent), call("ERASED", recent), call("JUST", recent),
    )  # fmt: skip
    async with db.session() as s:
        assert await langfuse.expire(s, NOW) == 2
        assert set(deleted.ids) == ids("OLD", "ERASED")
        assert await langfuse.expire(s, NOW) == 0
    left = {c.workflow_id for c in db.rows(select(LlmCall)) if c.copied}
    assert left == {"ACTIVE", "JUST"}


async def test_a_langfuse_that_is_down_does_not_stop_a_reading(db, monkeypatch):
    monkeypatch.setattr(config, "LANGFUSE_URL", "http://127.0.0.1:9")
    langfuse.queue.cache_clear()
    try:
        await ActivityEnvironment().run(read)
        assert len(db.rows(select(LlmCall))) == 4
    finally:
        langfuse.queue().shutdown()
        langfuse.queue.cache_clear()


def test_models_to_compare_are_named_like_in_the_cli():
    assert parse_model("inventor") == ("mock", "inventor")
    assert parse_model("ollama/qwen3.5:4b") == ("ollama", "qwen3.5:4b")
    with pytest.raises(Exception, match="no existe"):
        parse_model("otro")
