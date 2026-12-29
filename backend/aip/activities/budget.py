"""Lo que se comprueba antes de cada llamada al modelo, venga de un workflow o del portal."""

from sqlalchemy import func, select
from temporalio.exceptions import ApplicationError

from ..contracts import AgentConfig
from ..db import LlmCall, Session
from ..llm import client
from .core import kill_switch_engaged

# Con menos margen de salida la respuesta llegaría cortada.
MIN_OUTPUT_TOKENS = 500


def _refuse(message: str, kind: str) -> ApplicationError:
    return ApplicationError(message, type=kind, non_retryable=True)


async def check_kill_switch(agent_id: str) -> None:
    if await kill_switch_engaged(agent_id):
        raise _refuse("Kill Switch activado para este agente", "KillSwitchActive")


def reservation(cfg: AgentConfig, workflow_id: str | None):
    """`reserve` para `client.extract`: veta la llamada y limita los tokens de salida."""
    budget = int(cfg.thresholds.get("token_budget", 0))
    agents = [cfg.agent_id, *([cfg.ingestion.agent_id] if cfg.ingestion else [])]
    asked = 0  # sin Expediente no queda registro que sumar: cuenta lo previsto en los pasos anteriores

    async def reserve(estimate: int) -> None:
        nonlocal asked
        for agent in agents:
            await check_kill_switch(agent)
        used = asked
        if workflow_id:
            async with Session() as s:
                used = await s.scalar(
                    select(func.coalesce(func.sum(LlmCall.tokens_in + LlmCall.tokens_out), 0)).where(
                        # Cada presupuesto cuenta lo de sus agentes: investigar no deja sin leer al ramo.
                        LlmCall.workflow_id == workflow_id,
                        LlmCall.agent_id.in_(agents),
                    )
                )
        left = budget - used - estimate
        if left < MIN_OUTPUT_TOKENS:
            raise _refuse(
                f"Presupuesto de tokens agotado: {used} usados + {estimate} previstos, de {budget}",
                "TokenBudgetExceeded",
            )
        if not workflow_id:
            asked += estimate
        client.OUTPUT_LIMIT.set(min(left, client.MAX_OUTPUT_TOKENS))

    return reserve
