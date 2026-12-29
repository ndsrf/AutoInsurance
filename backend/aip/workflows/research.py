"""Bucle de Investigación: el modelo elige una Consulta, el workflow la comprueba y la ejecuta (ADR 011)."""

from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, RetryState

from .base import DURABLE, LLM_RETRY, failure_type

with workflow.unsafe.imports_passed_through():
    from .. import config
    from ..activities import internal
    from ..activities import llm as llm_acts
    from ..contracts import AgentConfig, LookupChoice, LookupStep, Research, ResearchEnd
    from ..rules import research as rules

STOPPED = {"KillSwitchActive": ResearchEnd.PAUSED, "TokenBudgetExceeded": ResearchEnd.MAX_TOKENS}


async def investigate(cfg: AgentConfig, on_behalf: str, kind: str, about: dict[str, Any]) -> Research:
    """Nunca falla ni se queda esperando: si no termina, lo dice en `end`."""
    deadline = workflow.now() + timedelta(seconds=cfg.thresholds["max_seconds"])
    out = Research(version=cfg.version)

    async def step(fn: Any, *args: Any, queue: str, retry: RetryPolicy) -> Any:
        left = deadline - workflow.now()
        if left <= timedelta(0):
            raise TimeoutError
        return await workflow.execute_activity(
            fn,
            args=args,
            task_queue=queue,
            # Cubre también la espera en la cola y los reintentos.
            schedule_to_close_timeout=left,
            start_to_close_timeout=min(left, timedelta(seconds=200)),
            retry_policy=retry,
        )

    async def choose(steps: list[LookupStep]) -> LookupChoice:
        return await step(
            llm_acts.choose_lookup, kind, about, steps, cfg, on_behalf, queue=config.TQ_LLM, retry=LLM_RETRY
        )

    async def look_up(tool: str, value: str) -> dict[str, Any]:
        return await step(internal.run_lookup, tool, value, queue=config.TQ_INTERNAL, retry=DURABLE)

    try:
        await rules.explore(out, cfg, about, choose, look_up)
    except TimeoutError:
        out.end = ResearchEnd.MAX_TIME
    except ActivityError as e:
        # Temporal no espera al plazo si el siguiente reintento ya no cabe en él.
        late = e.retry_state == RetryState.TIMEOUT or workflow.now() >= deadline
        out.end = ResearchEnd.MAX_TIME if late else STOPPED.get(failure_type(e), ResearchEnd.FAILED)
    return out
