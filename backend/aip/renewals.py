"""Vencimientos: abre un Expediente de renovación por cada póliza que se acerca al suyo (ADR 024).

`python -m aip.renewals` lo mira cada hora. Se puede repetir sin miedo: el identificador sale de la póliza y del
periodo que vence, así que cada vencimiento se revisa una sola vez.
"""

import asyncio
import logging
import signal
from datetime import date
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from temporalio.common import WorkflowIDConflictPolicy, WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError

from . import config, rulebook_store
from .activities.http import call
from .contracts import Channel, RenewalInput
from .db import Case, Session
from .rulebook import section_of
from .rules.renewals import is_due
from .security.identity import SYSTEM, current_identity
from .temporal import connect

log = logging.getLogger("aip.renewals")

NAMESPACE_OF = {"PROPERTY": config.NS_PROPERTY, "LIFE": config.NS_LIFE}


def case_id_of(policy: dict[str, Any]) -> str:
    """Uno por póliza y vencimiento: REN-2027-1001 es el de POL-2026-1001 que vence en 2027."""
    return f"REN-{policy['effective_to'][:4]}-{policy['id'].rsplit('-', 1)[-1]}"


async def due() -> list[dict[str, Any]]:
    """Las pólizas firmadas y en vigor que vencen dentro del plazo de la Compañía, sin nada que abrir todavía."""
    async with Session() as s:
        package = rulebook_store.package_of(await rulebook_store.active(s))
    today = date.today()
    return [
        p
        for p in await call("GET", f"{config.PAS_URL}/policies")
        if p["in_force"]
        and is_due(
            date.fromisoformat(p["effective_to"]), today, package, date.fromisoformat(p["effective_from"])
        )
        # Una póliza anterior a las reglas de un ramo que ya no existe no tiene con qué calcularse.
        and (section_of(p["lob"]) in package.sections() or p.get("rules_version"))
    ]


async def open_case(policy: dict[str, Any]) -> bool:
    """Falso si ese vencimiento ya se estaba revisando o ya se revisó."""
    case_id = case_id_of(policy)
    namespace = NAMESPACE_OF.get(policy["lob"], config.NS_LINES)
    async with Session() as s:
        await s.execute(
            insert(Case)
            .values(
                id=case_id,
                kind="RENEWAL",
                namespace=namespace,
                channel=Channel.INTERNAL,
                broker_id=policy["broker_id"],
                policy_id=policy["id"],
                title=policy["holder_name"],
                status="RECEIVED",
                data={"policy": {"id": policy["id"], "lob": policy["lob"]}},
                qa_sampled=False,
                seeded=False,
            )
            .on_conflict_do_nothing()
        )
        await s.commit()
        case = await s.get(Case, case_id)
        if case.config_version or case.closed_at:
            return False
    client = await connect(namespace)
    try:
        await client.start_workflow(
            "RenewalWorkflow",
            RenewalInput(
                case_id=case_id,
                kind=policy["lob"],
                channel=Channel.INTERNAL,
                broker_id=policy["broker_id"],
                policy_id=policy["id"],
            ),
            id=case_id,
            task_queue=config.TQ_WORKFLOWS,
            id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
            id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
        )
    except WorkflowAlreadyStartedError:
        return False
    return True


async def scan() -> list[str]:
    """Los Expedientes que ha abierto."""
    opened = [case_id_of(p) for p in await due() if await open_case(p)]
    if opened:
        log.info("Renovaciones abiertas: %s", ", ".join(opened))
    return opened


async def main() -> None:
    current_identity.set(SYSTEM)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    while not stop.is_set():
        try:
            await scan()
        except Exception:  # un servicio caído no puede parar la búsqueda
            log.exception("No se han podido buscar los vencimientos")
        try:
            await asyncio.wait_for(stop.wait(), config.RENEWALS_SECONDS)
        except TimeoutError:
            continue


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
