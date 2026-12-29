"""Varias copias de un proceso a la vez: archivado sin repetir y conexiones acotadas."""

import asyncio
import subprocess
import sys
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from aip import archiver, config, db
from aip.contracts import Channel, Kind
from aip.services.gateway import ingest


class Database:
    """Lo justo de PostgreSQL: un expediente y un bloqueo que dura lo que la sesión."""

    def __init__(self) -> None:
        self.case = SimpleNamespace(id="SOL-1", namespace=config.NS_PROPERTY, document=None, archived_at=None)
        self.owner: object | None = None

    def session(self) -> "FakeSession":
        return FakeSession(self)


class FakeSession:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def __aenter__(self) -> "FakeSession":
        return self

    async def __aexit__(self, *_: object) -> None:
        if self.database.owner is self:
            self.database.owner = None

    async def scalar(self, statement: object) -> bool:
        assert "pg_try_advisory_xact_lock" in str(statement)
        if self.database.owner:
            return False
        self.database.owner = self
        return True

    async def scalars(self, _: object) -> list:
        return []

    async def get(self, *_: object) -> SimpleNamespace:
        return self.database.case

    async def commit(self) -> None:
        self.database.owner = None


class Unseen(FakeSession):
    """Ninguna clave se ha usado antes."""

    def __init__(self) -> None:
        super().__init__(Database())

    async def get(self, *_: object) -> None:
        return None


@pytest.fixture
def written(monkeypatch) -> list[str]:
    """Nombres escritos en el bucket WORM, con un historial de mentira en Temporal."""
    names: list[str] = []

    async def archive(name: str, data: bytes) -> None:
        await asyncio.sleep(0.01)  # deja que la otra copia lo intente a la vez
        names.append(name)

    async def describe() -> SimpleNamespace:
        return SimpleNamespace(status=SimpleNamespace(name="COMPLETED"), run_id="run")

    async def fetch_history() -> SimpleNamespace:
        return SimpleNamespace(to_json=lambda: "{}")

    async def connect(_: str) -> SimpleNamespace:
        handle = SimpleNamespace(describe=describe, fetch_history=fetch_history)
        return SimpleNamespace(get_workflow_handle=lambda _: handle)

    monkeypatch.setattr(archiver, "connect", connect)
    monkeypatch.setattr(archiver, "archive", archive)
    return names


async def test_two_archivers_store_a_case_once(monkeypatch, written):
    monkeypatch.setattr(archiver, "Session", Database().session)
    results = await asyncio.gather(archiver.archive_case("SOL-1"), archiver.archive_case("SOL-1"))
    assert sorted(results) == [False, True]
    assert len(written) == 1


async def test_a_stale_list_does_not_archive_again(monkeypatch, written):
    database = Database()
    database.case.archived_at = datetime.now(UTC)
    monkeypatch.setattr(archiver, "Session", database.session)
    assert not await archiver.archive_case("SOL-1")
    assert not written


def test_each_process_has_a_fixed_number_of_connections():
    assert db.engine.pool.size() == config.DB_POOL_SIZE
    assert db.engine.pool._max_overflow == 0


async def test_many_submissions_leave_connections_free(monkeypatch):
    """Cada envío con clave usa dos conexiones: el doble de los simultáneos debe caber en el pool."""
    active = peak = 0

    async def idempotent(*_: object) -> tuple[dict, bool]:
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        return {"case_id": "SOL-1"}, False

    async def broker(_: str) -> None:
        return None

    monkeypatch.setattr(ingest, "Session", Unseen)
    monkeypatch.setattr(ingest, "idempotent", idempotent)
    monkeypatch.setattr(ingest, "_broker", broker)

    async def send(number: int) -> dict:
        return await ingest.submit(
            channel=Channel.API_JSON, broker_id="B", kind=Kind.LIFE, structured={}, key=f"clave-{number}"
        )

    sent = await asyncio.gather(*(send(n) for n in range(config.DB_POOL_SIZE * 3)))
    assert len(sent) == config.DB_POOL_SIZE * 3
    assert 1 < peak <= config.DB_POOL_SIZE // 2


def test_concurrent_pdf_reads_do_not_crash_the_process():
    """Va en un proceso aparte: sin el bloqueo, PDFium termina con una violación de segmento."""
    program = """
from concurrent.futures import ThreadPoolExecutor
from aip.documents.variants import sample_pdf
from aip.documents.reader import inspect, pages_text
from aip.samples import SAMPLE_FILES

files = [sample_pdf(name) for name in SAMPLE_FILES] * 60
with ThreadPoolExecutor(16) as pool:
    assert all(pool.map(pages_text, files))
    assert all(pool.map(inspect, files))
"""
    run = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True)
    assert run.returncode == 0, f"código {run.returncode}: {run.stderr[-500:]}"
