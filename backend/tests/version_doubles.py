"""Workflows que solo existen para `test_versions.py`."""

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from aip import config
    from aip.contracts import CaseInput, CaseResult
    from aip.temporal import SA_VERSION

from aip.workflows.underwriting import LifeUnderwritingWorkflow


@workflow.defn(name="LifeUnderwritingWorkflow")
class UnversionedChange(LifeUnderwritingWorkflow):
    """Lo que no se debe hacer: un comando nuevo para todos, sin mirar `self.version`."""

    @workflow.run
    async def run(self, inp: CaseInput) -> CaseResult:
        workflow.upsert_search_attributes([SA_VERSION.value_set(2)])
        return await self.underwrite(inp)


@workflow.defn
class ContinuesIntoPremium:
    """Deja una conciliación como la deja `continue_as_new`, con la entrada que se le dé."""

    @workflow.run
    async def run(self, inp: dict) -> None:
        workflow.continue_as_new(
            inp, workflow="PremiumReconciliationWorkflow", task_queue=config.TQ_WORKFLOWS
        )
