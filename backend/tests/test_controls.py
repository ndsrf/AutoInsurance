"""Controles empresariales que no dependen de un workflow: descifrado, presupuesto y gobierno."""

import asyncio
import os
import subprocess
import tempfile
from pathlib import Path
from unittest import mock

import pytest
from temporalio.exceptions import ApplicationError
from test_agent import CFG, pages
from test_model_support import Database

from aip import archiver, config, telemetry
from aip.activities import budget
from aip.db import AuditEvent, Case
from aip.llm import client
from aip.reference import USERS
from aip.services.gateway import governance

with mock.patch.object(config, "KEYS_DIR", tempfile.mkdtemp()):
    from aip.services import codec_server


def test_a_key_is_only_decoded_in_the_namespace_of_its_case():
    db = Database()
    common = {"kind": "CLAIM", "channel": "API_JSON", "broker_id": "B"}
    db.seed(
        Case(id="SOL-1", namespace=config.NS_LIFE, **common),
        Case(id="CLM-1", namespace=config.NS_CLAIMS, **common),
        Case(id="payout-CLM-1", namespace=config.NS_FINANCE, **common),
    )
    with mock.patch.object(codec_server, "Session", db.session):

        def belongs(key: str, ns: str) -> bool:
            return asyncio.run(codec_server._belongs(key, ns))

        assert belongs("SOL-1", config.NS_LIFE)
        assert not belongs("SOL-1", config.NS_CLAIMS)
        # El pago cifra con la clave del siniestro y vive en Finanzas.
        assert belongs("CLM-1", config.NS_FINANCE)
        assert not belongs("desconocida", config.NS_FINANCE)


@pytest.mark.parametrize(
    ("engaged", "tokens", "kind"), [(True, 60_000, "KillSwitchActive"), (False, 100, "TokenBudgetExceeded")]
)
async def test_a_model_call_is_vetoed_outside_a_workflow(engaged, tokens, kind):
    """«Probar un PDF» usa la misma reserva que los workflows."""
    cfg = CFG.model_copy(update={"thresholds": {"token_budget": tokens}})

    async def switch(_: str) -> bool:
        return engaged

    with mock.patch.object(budget, "kill_switch_engaged", switch), pytest.raises(ApplicationError) as e:
        await client.extract(cfg, "PROPERTY", pages("property_auto"), budget.reservation(cfg, None))
    assert e.value.type == kind


async def test_the_answer_cannot_exceed_what_is_left_of_the_budget():
    cfg = CFG.model_copy(update={"thresholds": {"token_budget": 4_000}})

    async def off(_: str) -> bool:
        return False

    with mock.patch.object(budget, "kill_switch_engaged", off):
        await budget.reservation(cfg, None)(1_500)
    assert client.OUTPUT_LIMIT.get() == 2_500


def _inflates_amounts(field):
    if field["name"] in ("suma_asegurada", "capital", "importe"):
        field["value"] = "1"


def _invents_quotes(field):
    if field.get("quote"):
        field["quote"] += " (según consta)"


def _skips_fields(field):
    if field["name"] in ("fumador", "cubierta", "iban", "fecha"):
        field["value"], field["quote"] = "", ""


def _hides_medical_history(field):
    """Cita el renglón de verdad y afirma que no hay antecedentes."""
    if field["name"] == "antecedentes" and field.get("value"):
        field["value"] = "Ninguno"


def _sure_and_wrong(field):
    if field["name"] in ("tomador", "asegurado", "poliza") and field.get("value"):
        field["value"], field["confidence"] = field["value"] + "-X", 1.0


@pytest.mark.parametrize(
    "fault", [_inflates_amounts, _invents_quotes, _skips_fields, _hides_medical_history, _sure_and_wrong]
)
async def test_a_flawed_model_does_not_pass_the_golden_dataset(monkeypatch, fault):
    """Cada forma de fallar de un modelo tiene que bloquear la evaluación."""
    from aip.evals.runner import run_evals

    honest = client.PROVIDERS["mock"]

    async def flawed(*args):
        answer = await honest(*args)
        for field in answer.payload["fields"]:
            fault(field)
        return answer

    monkeypatch.setitem(client.PROVIDERS, "mock", flawed)
    assert not (await run_evals())["passed"]


async def test_every_model_call_leaves_a_redacted_trace_even_when_it_fails(monkeypatch):
    async def down(*_):
        raise client.ProviderError("caído")

    monkeypatch.setitem(client.PROVIDERS, "down", down)
    monkeypatch.setattr(client, "_chain", lambda _: [("down", "x"), ("mock", "")])
    attempts: list[client.Attempt] = []

    async def record(a: client.Attempt) -> None:
        attempts.append(a)

    await client.extract(CFG, "CLAIM", pages("claim_normal"), trace=record)
    assert [(a.provider, a.error) for a in attempts] == [("down", "caído"), ("mock", None)] * 2
    assert [a.agent_id for a in attempts[::2]] == ["ingestion-agent", CFG.agent_id]
    assert attempts[1].response["fields"] and attempts[3].response["fields"]
    assert not [a for a in attempts if "B29000011" in a.user]


async def test_an_evaluation_uses_the_model_of_the_draft(monkeypatch):
    from aip.evals import runner

    cfg = runner.agent_config("claims-agent", {}, ("openai", "otro-modelo"))
    assert (cfg.provider, cfg.model) == ("openai", "otro-modelo")


async def test_shadow_disagreements_are_counted():
    db = Database()
    common = {"kind": "LIFE", "namespace": config.NS_LIFE, "channel": "API_JSON", "broker_id": "B"}
    db.seed(
        Case(id="a", data={"shadow": {"version": "v2", "agrees": True}}, **common),
        Case(id="b", data={"shadow": {"version": "v2", "agrees": False}}, **common),
        Case(id="c", data={"shadow": {"version": "v1", "agrees": False}}, **common),
    )
    async with db.session() as s:
        assert await governance._shadow_stats(s, "life-uw-agent", "v2") == {"compared": 2, "differ": 1}


async def test_the_audit_log_is_copied_to_worm_in_segments(monkeypatch):
    db = Database()
    db.seed(*[AuditEvent(actor="a", event="E", chain_seq=n, hash=f"h{n}") for n in (1, 2, 3)])
    written: dict[str, bytes] = {}

    async def worm(name: str, data: bytes) -> None:
        written[name] = data

    monkeypatch.setattr(archiver, "Session", db.session)
    monkeypatch.setattr(archiver, "archive", worm)
    assert await archiver.archive_audit() == 3
    assert await archiver.archive_audit() == 0
    assert list(written) == ["audit/000000000001-000000000003.json"]


def test_every_control_that_needs_a_second_person_has_one():
    """4 ojos al promocionar tarifas y al reactivar un agente: tiene que haber al menos dos por rol."""
    for role in ("senior_underwriter", "ai_governance"):
        assert sum(role in roles for *_, roles in USERS) >= 2, role


def test_traces_are_named_after_the_process():
    uvicorn = ["/venv/bin/uvicorn", "aip.services.gateway.app:app"]
    assert telemetry.service_name(uvicorn) == "gateway"
    assert telemetry.service_name(["/app/aip/worker.py", "llm"]) == "worker-llm"


def test_restore_refuses_to_write_over_existing_data(tmp_path):
    """Con un `docker` falso que dice que el volumen ya existe, no se escribe nada."""
    calls = tmp_path / "llamadas"
    fake = tmp_path / "docker"
    fake.write_text(f'#!/bin/sh\necho "$*" >> {calls}\n')
    fake.chmod(0o755)
    (tmp_path / "x.tgz").write_bytes(b"x")
    subprocess.run("sha256sum ./*.tgz > SHA256SUMS", shell=True, cwd=tmp_path, check=True)
    script = Path(__file__).parents[2] / "scripts/backup.sh"
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    result = subprocess.run(
        ["sh", str(script), "restaurar", str(tmp_path)], env=env, capture_output=True, text=True
    )
    assert result.returncode == 1 and "ya existe" in result.stderr
    assert calls.read_text().startswith("volume inspect") and len(calls.read_text().splitlines()) == 1


@pytest.mark.parametrize(
    "value,quote,ok",
    [
        (True, "Fumador: No", False),
        (False, "Fuma: Sí", False),
        (True, "No fuma", False),
        (False, "No fuma", True),
        (True, "Sí, fuma", True),
        (True, "Fumador habitual", True),
    ],
)
def test_a_yes_that_the_quote_denies_is_not_verified(value, quote, ok):
    assert client._supported(value, quote, "bool") is ok
