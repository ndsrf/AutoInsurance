"""Arranque de workers: `python -m aip.worker <pool>`.

Cada pool es un contenedor con sus propias credenciales y su propia Task Queue.
"""

import asyncio
import logging
import signal
import sys

from temporalio.worker import Worker
from temporalio.worker.workflow_sandbox import SandboxedWorkflowRunner, SandboxRestrictions

from . import config, telemetry
from .activities import core, finance, internal, llm, pas
from .temporal import connect
from .workflows.claims import ClaimsProcessingWorkflow
from .workflows.finance import LowValuePayoutWorkflow, PremiumReconciliationWorkflow
from .workflows.renewal import RenewalWorkflow
from .workflows.underwriting import (
    EndorsementWorkflow,
    LifeUnderwritingWorkflow,
    LineUnderwritingWorkflow,
    PropertyUnderwritingWorkflow,
)

log = logging.getLogger("aip.worker")

# Los de Property y Life solo terminan los Expedientes que empezaron con ellos (ADR 016).
WORKFLOWS = {
    config.NS_PROPERTY: [
        LineUnderwritingWorkflow,
        PropertyUnderwritingWorkflow,
        EndorsementWorkflow,
        RenewalWorkflow,
    ],
    config.NS_LIFE: [
        LineUnderwritingWorkflow,
        LifeUnderwritingWorkflow,
        EndorsementWorkflow,
        RenewalWorkflow,
    ],
    config.NS_LINES: [LineUnderwritingWorkflow, EndorsementWorkflow, RenewalWorkflow],
    config.NS_CLAIMS: [ClaimsProcessingWorkflow],
    config.NS_FINANCE: [LowValuePayoutWorkflow, PremiumReconciliationWorkflow],
}
UNDERWRITING = [config.NS_PROPERTY, config.NS_LIFE, config.NS_LINES]

RUNNER = SandboxedWorkflowRunner(
    restrictions=SandboxRestrictions.default.with_passthrough_modules(
        "pydantic_core", "annotated_types", "httpx", "sqlalchemy"
    )
)


def plan(pool: str) -> list[tuple[str, str, list, list]]:
    """(namespace, task queue, workflows, activities) de cada pool."""
    ns = config.NAMESPACES
    return {
        "workflows": [(n, config.TQ_WORKFLOWS, WORKFLOWS[n], []) for n in ns],
        "core": [(n, config.TQ_INGESTION, [], core.ACTIVITIES) for n in ns if n != config.NS_CLAIMS]
        + [(config.NS_CLAIMS, config.TQ_INGESTION, [], [*core.ACTIVITIES, core.start_payout])],
        "llm": [(n, config.TQ_LLM, [], llm.ACTIVITIES) for n in ns],
        "internal": [(n, config.TQ_INTERNAL, [], internal.INTERNAL_ACTIVITIES) for n in UNDERWRITING]
        + [(config.NS_CLAIMS, config.TQ_FRAUD, [], internal.FRAUD_ACTIVITIES)],
        "pas": [(n, config.TQ_PAS, [], pas.ACTIVITIES) for n in ns],
        "finance": [(config.NS_FINANCE, config.TQ_FINANCE, [], finance.ACTIVITIES)],
    }[pool]


async def main(pool: str) -> None:
    telemetry.setup()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    async with asyncio.TaskGroup() as tg:
        tasks = []
        for namespace, queue, workflows, activities in plan(pool):
            worker = Worker(
                await connect(namespace),
                task_queue=queue,
                workflows=workflows,
                activities=activities,
                workflow_runner=RUNNER,
            )
            tasks.append(tg.create_task(worker.run()))
            log.info("Worker %s en %s/%s", pool, namespace, queue)
        await stop.wait()
        for t in tasks:
            t.cancel()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main(sys.argv[1]))
