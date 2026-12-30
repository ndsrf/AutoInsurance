"""Apoyo de los tests basados en modelo: PostgreSQL en memoria y un Temporal mínimo. No contiene pruebas.

PostgreSQL se sustituye por SQLite, que ejecuta las mismas consultas de SQLAlchemy. Los bloqueos entre
transacciones (`FOR UPDATE`, advisory locks) quedan fuera: aquí las operaciones van de una en una.
"""

import asyncio
import contextlib
import uuid
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest import mock

import httpx
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session as SyncSession
from sqlalchemy.orm.attributes import set_committed_value
from sqlalchemy.pool import StaticPool
from temporalio import workflow
from temporalio.exceptions import ActivityError, ApplicationError

from aip import registry
from aip.activities import budget, core
from aip.db import SCHEMAS, AgentVersion, Base, KillSwitch, RuleVersion
from aip.evals.runner import company_package
from aip.reference import RULES_RESPONSIBLE
from aip.services.gateway import sorting


@compiles(JSONB, "sqlite")
def _jsonb(*_: Any, **__: Any) -> str:
    return "JSON"


class AsyncFacade:
    """La parte de `AsyncSession` que usa el código de producción, sobre una sesión síncrona."""

    def __init__(self, engine: Any) -> None:
        self.s = SyncSession(engine, expire_on_commit=False)

    async def __aenter__(self) -> "AsyncFacade":
        return self

    async def __aexit__(self, *_: Any) -> None:
        self.s.close()

    def add(self, row: Any) -> None:
        self.s.add(row)

    async def get(self, *a: Any, **kw: Any) -> Any:
        return self.s.get(*a, **kw)

    async def scalar(self, *a: Any) -> Any:
        return self.s.scalar(*a)

    async def scalars(self, *a: Any) -> Any:
        return self.s.scalars(*a)

    async def execute(self, *a: Any) -> Any:
        return self.s.execute(*a)

    async def merge(self, row: Any) -> Any:
        return self.s.merge(row)

    async def commit(self) -> None:
        self.s.commit()

    async def flush(self) -> None:
        self.s.flush()

    async def refresh(self, row: Any) -> None:
        self.s.refresh(row)


class Database:
    def __init__(self) -> None:
        engine = create_engine("sqlite://", poolclass=StaticPool)

        @event.listens_for(engine, "connect")
        def functions(conn: Any, _: Any) -> None:
            for schema in SCHEMAS:  # hay tablas homónimas en esquemas distintos
                conn.execute(f"ATTACH DATABASE ':memory:' AS {schema}")
            conn.create_function("now", 0, lambda: datetime.now(UTC).replace(tzinfo=None).isoformat(" "))
            conn.create_function("hashtext", 1, hash)
            conn.create_function("pg_advisory_xact_lock", 1, lambda _k: None)
            conn.create_function("pg_try_advisory_xact_lock", 1, lambda _k: 1)

        self.engine = engine
        Base.metadata.create_all(self.engine)

    def session(self) -> AsyncFacade:
        return AsyncFacade(self.engine)

    def seed(self, *rows: Any) -> None:
        with SyncSession(self.engine) as s:
            s.add_all(rows)
            s.commit()

    def rows(self, query: Any) -> list[Any]:
        with SyncSession(self.engine, expire_on_commit=False) as s:
            return list(s.scalars(query))


@event.listens_for(RuleVersion, "load")
@event.listens_for(RuleVersion, "refresh")
def _in_utc(row: RuleVersion, *_: Any) -> None:
    """SQLite pierde la zona horaria; PostgreSQL no."""
    for name in ("created_at", "approved_at", "effective_at"):
        value = row.__dict__.get(name)
        if value is not None and value.tzinfo is None:
            set_committed_value(row, name, value.replace(tzinfo=UTC))


@contextlib.contextmanager
def http_to(apps: dict[str, Any]) -> Iterator[None]:
    """Las llamadas HTTP a esas URL base llegan a las aplicaciones FastAPI reales, sin red."""
    original = httpx.AsyncClient
    transports = {httpx.URL(url).port: httpx.ASGITransport(app=app) for url, app in apps.items()}

    class Router(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            return await transports[request.url.port].handle_async_request(request)

    with mock.patch.object(httpx, "AsyncClient", lambda **kw: original(transport=Router(), **kw)):
        yield


def with_rules(db: Database, package: Any, version: str = "v1") -> None:
    """Las reglas de una Compañía, en vigor."""
    now = datetime.now(UTC)
    db.seed(
        RuleVersion(
            version=version, number=int(version[1:]), company=package.compania, digest=package.digest(),
            content=package.model_dump(mode="json"), notes="", origin={"type": "inicial"}, created_by="seed",
            approvals=[], responsibles={k: v for k, v in RULES_RESPONSIBLE.items() if k in package.sections()}, approved_at=now, effective_at=now, created_at=now,
        )
    )  # fmt: skip


def with_classifier(db: Database, monkeypatch: Any) -> None:
    """Los agentes que miran un envío, con sus llamadas anotadas en `db` y sus trazas en ninguna parte."""
    with_rules(db, company_package("compania-a"))
    provider, model = registry.MODEL
    at_the_door = {registry.CLASSIFICATION, registry.VERIFICATION, registry.PRIVACY, registry.MAIL}
    for base in (a for a in registry.AGENTS if a["agent_id"] in at_the_door):
        given = {k: base[k] for k in ("prompt_version", "prompt_template", "tool_allowlist", "thresholds")}
        db.seed(
            KillSwitch(agent_id=base["agent_id"], label=base["label"], engaged=False),
            AgentVersion(
                agent_id=base["agent_id"], version="v1", number=1, status="active", created_by="seed",
                provider=provider, model=model, **given,
            ),
        )  # fmt: skip

    async def store_trace(key_id: str, record: dict[str, Any]) -> tuple[str, str]:
        return f"{key_id}/traza", "0"

    monkeypatch.setattr(core, "Session", db.session)
    monkeypatch.setattr(budget, "Session", db.session)
    monkeypatch.setattr(sorting, "Session", db.session)
    monkeypatch.setattr(sorting, "store_trace", store_trace)


Activity = Callable[[str, list[Any]], Awaitable[Any]]


class FakeTemporal:
    """Sustituye las funciones de `temporalio.workflow` para ejecutar un workflow real paso a paso.

    No reproduce historiales ni determinismo; solo el entrelazado: cada `await` de una activity deja
    pasar a los Updates y a las señales.
    """

    def __init__(self, activity: Activity) -> None:
        self.activity = activity
        self.clock = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
        self.expired = False  # el próximo temporizador en espera vence
        self.tasks: list[asyncio.Task] = []
        self.loop = asyncio.new_event_loop()
        self._patch = mock.patch.multiple(
            workflow,
            execute_activity=self._execute,
            now=lambda: self.clock,
            uuid4=uuid.uuid4,
            info=lambda: SimpleNamespace(continued_run_id=None),
            patched=lambda _id: True,
            upsert_search_attributes=lambda _: None,
            wait_condition=self._wait,
            all_handlers_finished=lambda: True,
            random=lambda: SimpleNamespace(random=lambda: 0.99),
        )
        self._patch.start()

    def close(self) -> None:
        for t in self.tasks:
            t.cancel()
        if self.tasks:
            self.loop.run_until_complete(asyncio.wait(self.tasks))
        self.loop.close()
        self._patch.stop()

    def spawn(self, coro: Any, **kw: Any) -> asyncio.Task:
        task = self.loop.create_task(coro, **kw)
        self.tasks.append(task)
        return task

    def run(self, coro: Any) -> Any:
        return self.loop.run_until_complete(coro)

    def settle(self, spins: int = 100) -> None:
        """Deja correr las tareas. No hay E/S real: con unas vueltas, todas acaban o quedan esperando."""

        async def spin() -> None:
            for _ in range(spins):
                await asyncio.sleep(0)

        self.run(spin())
        for t in self.tasks:
            if t.done() and not t.cancelled() and t.exception():
                raise t.exception()

    async def _wait(self, predicate: Callable[[], bool], timeout: timedelta | None = None) -> None:
        while not predicate():
            if timeout is not None and self.expired:
                self.expired = False
                raise TimeoutError
            await asyncio.sleep(0)

    async def _execute(self, fn: Any, *, args: Any, retry_policy: Any, **_: Any) -> Any:
        attempt = 0
        while True:
            attempt += 1
            try:
                return await self.activity(fn.__name__, list(args))
            except Exception as e:
                final = isinstance(e, ApplicationError) and e.non_retryable
                if not final and attempt != retry_policy.maximum_attempts and attempt < 10:
                    continue
                cause = e if isinstance(e, ApplicationError) else ApplicationError(str(e))
                raise ActivityError(
                    "activity",
                    scheduled_event_id=0,
                    started_event_id=0,
                    identity="",
                    activity_type=fn.__name__,
                    activity_id="",
                    retry_state=None,
                ) from cause
