"""Cambiar un workflow no puede romper las ejecuciones que ya existen (ADR 005)."""

import asyncio
import json
from pathlib import Path

import pytest
from conftest import COMPANY_B, case_input
from record_histories import FixedKeys
from temporalio import workflow
from temporalio.api.enums.v1 import IndexedValueType
from temporalio.api.operatorservice.v1 import ListSearchAttributesRequest
from temporalio.client import WorkflowHistory
from temporalio.worker import Replayer, Worker
from test_workflows import payout, premium, result, scenario, start_payout, status
from version_doubles import ContinuesIntoPremium, UnversionedChange

from aip import bootstrap, config, workflow_versions
from aip.temporal import SA_VERSION, SEARCH_ATTRIBUTES, IdentityPropagator, data_converter
from aip.worker import RUNNER, WORKFLOWS

HISTORIES = Path(__file__).parent / "histories"
RECORDED = sorted(HISTORIES.glob("v*/*.json"))
ALL_WORKFLOWS = list({w for ws in WORKFLOWS.values() for w in ws})

live = pytest.mark.asyncio(loop_scope="session")


def recorded(path: Path) -> WorkflowHistory:
    body = json.loads(path.read_text(encoding="utf-8"))
    return WorkflowHistory.from_json(body["workflowId"], body["history"])


async def replay(path: Path, workflows: list[type]) -> None:
    replayer = Replayer(
        workflows=workflows,
        workflow_runner=RUNNER,
        data_converter=data_converter(FixedKeys()),
        interceptors=[IdentityPropagator()],
    )
    await replayer.replay_workflow(recorded(path))


@pytest.mark.parametrize("path", RECORDED, ids=lambda p: f"{p.parent.name}/{p.stem}")
async def test_recorded_histories_replay(path):
    await replay(path, ALL_WORKFLOWS)


def test_histories_cover_every_workflow():
    # El de los Ramos nace en la versión 11 y, desde la 12, también es el de Property y Life. El de renovación, en la 16.
    names = {w.__name__ for w in ALL_WORKFLOWS} - {"LineUnderwritingWorkflow", "RenewalWorkflow"}
    assert len(names) == 6
    for version in workflow_versions.VERSIONS:
        assert list(HISTORIES.glob(f"v{version.number}/*.json")), f"Graba la versión {version.number}"
    found, still_open = set(), set()
    for path in HISTORIES.glob("v1/*.json"):
        events = recorded(path).events
        name = events[0].workflow_execution_started_event_attributes.workflow_type.name
        found.add(name)
        last = events[-1]
        if not (
            last.HasField("workflow_execution_completed_event_attributes")
            or last.HasField("workflow_execution_continued_as_new_event_attributes")
        ):
            still_open.add(name)
    assert found == still_open == names
    now = {
        recorded(p).events[0].workflow_execution_started_event_attributes.workflow_type.name
        for p in HISTORIES.glob("v12/*.json")
        if p.stem.startswith(("property", "life"))
    }
    assert now == {"LineUnderwritingWorkflow"}
    assert {"ciber_auto", "ciber_waiting_open", "ciber_claim_open", "ciber_endorsement_open"} <= {
        p.stem for p in HISTORIES.glob("v11/*.json")
    }


async def test_a_change_without_a_version_breaks_replay():
    with pytest.raises(workflow.NondeterminismError):
        await replay(HISTORIES / "v1/life_auto.json", [UnversionedChange])


async def version_of(handle) -> int | None:
    return (await handle.describe()).typed_search_attributes.get(SA_VERSION)


def pinned(harness) -> list[int | None]:
    return [p.workflow_version for p in harness.world.patches if p.event == "CONFIG_PINNED"]


@live
async def test_new_case_gets_the_current_version(harness):
    assert workflow_versions.CURRENT == 18
    inp = case_input("PROPERTY", "SOL", scenario("property_auto"))
    case = await harness.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await result(case)
    order = await start_payout(harness, payout(480))
    await result(order)
    assert [await version_of(case), await version_of(order)] == [18, 18]
    assert pinned(harness) == [18, 18]


@live
async def test_version_survives_continue_as_new(harness):
    harness.world.thresholds["premium-recon-agent"] = {"poll_seconds": 3600}
    harness.world.incoming = [{"status": "IN_TRANSIT", "amount": 3200.0}]
    inp = premium()
    case = await harness.start("PremiumReconciliationWorkflow", inp, inp.case_id)
    await status(case, "IN_TRANSIT")
    latest = harness.client.get_workflow_handle(inp.case_id)
    # Cada señal es una consulta al banco; tras 100 la ejecución continúa como nueva.
    for _ in range(150):
        before = harness.world.calls["get_incoming_transfer"]
        await case.signal("bank_movement")
        while harness.world.calls["get_incoming_transfer"] == before:
            await asyncio.sleep(0.01)
        if len(pinned(harness)) > 1:
            break
        harness.world.rules.setdefault(
            "v2", COMPANY_B
        )  # activar otras reglas no cambia las del cobro abierto
    await status(latest, "IN_TRANSIT")
    assert (await latest.describe()).run_id != case.first_execution_run_id
    assert await version_of(latest) == 18
    assert pinned(harness) == [18, 18]
    assert [p.rules_version for p in harness.world.patches if p.rules_version] == ["v1", "v1"]
    await latest.terminate()


@live
@pytest.mark.parametrize("carried", [{}, {"version": 1}], ids=["sin-versión", "versión-1"])
async def test_a_continued_run_keeps_version_1(harness, carried):
    inp = premium().model_dump(mode="json", exclude={"version"}) | carried
    async with Worker(
        harness.client, task_queue="tq-doubles", workflows=[ContinuesIntoPremium], workflow_runner=RUNNER
    ):
        case = await harness.client.start_workflow(
            ContinuesIntoPremium.run, inp, id=inp["case_id"], task_queue="tq-doubles"
        )
        latest = harness.client.get_workflow_handle(case.id)
        assert (await asyncio.wait_for(latest.result(), 20))["status"] == "PREMIUM_PAID"
    assert await version_of(latest) is None
    assert pinned(harness) == [None]


def test_open_cases_by_version():
    rows = [(None, "v1", False), (None, "v3", False), (2, "v1", False), (None, "v1", True)]
    versions = [workflow_versions.of_case(*row) for row in rows]
    report = workflow_versions.summary({n: versions.count(n) for n in (1, 2)})
    assert [(v["version"], v["open_cases"], v["current"]) for v in report] == [
        (1, 2, False),
        (2, 1, False),
        (3, 0, False),
        (4, 0, False),
        (5, 0, False),
        (6, 0, False),
        (7, 0, False),
        (8, 0, False),
        (9, 0, False),
        (10, 0, False),
        (11, 0, False),
        (12, 0, False),
        (13, 0, False),
        (14, 0, False),
        (15, 0, False),
        (16, 0, False),
        (17, 0, False),
        (18, 0, True),
    ]


def test_cases_without_workflow_have_no_version():
    assert workflow_versions.of_case(None, "v1", seeded=True) is None
    assert workflow_versions.of_case(None, None, seeded=False) is None


@live
async def test_bootstrap_registers_the_version_attribute(temporal, monkeypatch):
    monkeypatch.setattr(config, "TEMPORAL_ADDRESS", temporal.client.service_client.config.target_host)
    # Primero un clúster como lo dejó la versión anterior; después, la actualización.
    monkeypatch.setattr(bootstrap, "SEARCH_ATTRIBUTES", [a for a in SEARCH_ATTRIBUTES if a != SA_VERSION])
    await bootstrap.setup_temporal()

    async def registered(namespace: str) -> dict:
        request = ListSearchAttributesRequest(namespace=namespace)
        return dict(
            (await temporal.client.operator_service.list_search_attributes(request)).custom_attributes
        )

    assert "WorkflowVersion" not in await registered(config.NS_CLAIMS)
    monkeypatch.setattr(bootstrap, "SEARCH_ATTRIBUTES", SEARCH_ATTRIBUTES)
    await bootstrap.setup_temporal()
    for namespace in config.NAMESPACES:
        found = (await registered(namespace))["WorkflowVersion"]
        assert found == IndexedValueType.INDEXED_VALUE_TYPE_INT
