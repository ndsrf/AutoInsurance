"""Trazas del modelo: repetir una llamada y caducar las que no acaban en un Expediente."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from test_agent import CFG, pages
from test_model_support import Database

from aip import archiver
from aip.db import DataKey
from aip.llm import client


async def recorded(monkeypatch, provider: str) -> client.Attempt:
    attempts: list[client.Attempt] = []

    async def record(a: client.Attempt) -> None:
        attempts.append(a)

    await client.extract(CFG, "CLAIM", pages("claim_normal"), trace=record)
    return attempts[-1]


async def test_a_trace_says_how_to_repeat_the_call(monkeypatch):
    a = await recorded(monkeypatch, "mock")
    assert a.params["schema"]["type"] == "object" and a.params["max_tokens"] > 0
    assert len(a.params["code"]) == 12


async def test_repeating_a_call_sends_the_same_text_to_the_same_model(monkeypatch):
    a = await recorded(monkeypatch, "mock")
    seen = []

    async def other(model, kind, system, user, material, step):
        seen.append((model, system, user, step.schema))
        return client.RawAnswer({"fields": []}, "otro", model, 1, 1, 0)

    monkeypatch.setitem(client.PROVIDERS, "otro", other)
    saved = {"provider": "otro", "model": "m-1", "system": a.system, "user": a.user, "params": a.params}
    assert (await client.repeat(saved)).payload == {"fields": []}
    assert seen == [("m-1", a.system, a.user, a.params["schema"])]
    with pytest.raises(client.ProviderError):
        await client.repeat(saved | {"provider": "mock"})


async def test_traces_without_a_case_expire(monkeypatch):
    db = Database()
    now = datetime(2027, 1, 1, tzinfo=UTC)
    old, recent = now - timedelta(days=31), now - timedelta(days=1)
    db.seed(
        DataKey(key_id="sin-expediente-2026-12-01", wrapped="k", created_at=old),
        DataKey(key_id="sin-expediente-2026-12-31", wrapped="k", created_at=recent),
        DataKey(key_id="SOL-1", wrapped="k", created_at=old),
    )
    monkeypatch.setattr(archiver, "Session", db.session)
    assert await archiver.expire_unfiled_traces(now) == 1
    alive = {k.key_id for k in db.rows(select(DataKey)) if k.wrapped}
    assert alive == {"sin-expediente-2026-12-31", "SOL-1"}
