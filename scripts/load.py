"""Prueba de carga: envía muchos expedientes a la vez y mide qué se satura.

Uso: `make load`, o `docker compose run --rm load python /scripts/load.py --cases 200`.
Escribe un JSON con el ritmo, la cola máxima de cada Task Queue, las conexiones a PostgreSQL
y cuatro comprobaciones que deben cumplirse con cualquier número de copias. Sale con 1 si alguna falla.
"""

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import psycopg
from client import READER, ApiError, api, ok
from temporalio.api.enums.v1 import TaskQueueType
from temporalio.api.taskqueue.v1 import TaskQueue
from temporalio.api.workflowservice.v1 import DescribeTaskQueueRequest
from temporalio.client import Client

from aip import config
from aip.storage import client as minio

DAILY_CAP = 50_000
DSN = config.DATABASE_URL.replace("+psycopg", "")
SCENARIOS = ("property_auto", "claim_normal")
# Una solicitud termina cuando sale su oferta: lo siguiente depende del bróker. Un siniestro,  al pagarse o cuando su pago espera a Finanzas por el tope diario.
OPEN = """
SELECT count(*) FROM core.cases c LEFT JOIN core.cases p ON p.id = 'payout-' || c.id
WHERE c.id = ANY(%s) AND NOT (
  c.status IN ('OFFER_SENT', 'PENDING_SIGNATURE', 'PENDING_REVIEW', 'REJECTED', 'PAID', 'SIU')
  OR (c.status = 'PAYMENT_PENDING' AND p.status = 'PENDING_REVIEW'))
"""


def one(cur: psycopg.Cursor, sql: str, *args: Any) -> Any:
    return cur.execute(sql, args or None).fetchone()[0]


def submit(number: int) -> str:
    body = {"scenario": SCENARIOS[number % len(SCENARIOS)], "channel": "EMAIL"}
    return ok(api(READER, "POST", "/sim/launch", json=body))["case_id"]


def copies_in_worm(case_id: str, namespace: str) -> int:
    """El bucket guarda versiones: archivar dos veces deja dos."""
    prefix = f"{namespace}/{case_id}/"
    found = minio().list_objects(config.BUCKET_AUDIT, prefix=prefix, recursive=True, include_version=True)
    return sum(1 for _ in found)


async def archived_once(cur: psycopg.Cursor, ids: list[str], timeout: float = 60) -> bool:
    """Espera al archivador y comprueba que cada expediente cerrado se guardó una sola vez."""
    limit = time.monotonic() + timeout
    waiting = (
        "SELECT count(*) FROM core.cases WHERE id = ANY(%s) AND closed_at IS NOT NULL AND archived_at IS NULL"
    )
    while one(cur, waiting, ids):
        if time.monotonic() > limit:
            return False
        await asyncio.sleep(1)
    rows = cur.execute(
        "SELECT id, namespace FROM core.cases WHERE id = ANY(%s) AND archived_at IS NOT NULL", (ids,)
    ).fetchall()
    return bool(rows) and all(copies_in_worm(*row) == 1 for row in rows)


async def backlog(clients: dict[str, Client]) -> Counter[str]:
    """Tareas que esperan worker, por Task Queue y sumando los cuatro namespaces."""
    found: Counter[str] = Counter()
    queues = [
        (ns, queue, kind)
        for ns in clients
        for queue, kind in [
            (config.TQ_WORKFLOWS, TaskQueueType.TASK_QUEUE_TYPE_WORKFLOW),
            *(
                (q, TaskQueueType.TASK_QUEUE_TYPE_ACTIVITY)
                for q in (
                    config.TQ_INGESTION, config.TQ_LLM, config.TQ_INTERNAL,
                    config.TQ_FRAUD, config.TQ_PAS, config.TQ_FINANCE,
                )
            ),
        ]
    ]  # fmt: skip
    replies = await asyncio.gather(
        *(
            clients[ns].workflow_service.describe_task_queue(
                DescribeTaskQueueRequest(
                    namespace=ns, task_queue=TaskQueue(name=queue), task_queue_type=kind, report_stats=True
                )
            )
            for ns, queue, kind in queues
        )
    )
    for (_, queue, _), reply in zip(queues, replies, strict=True):
        found[queue] += reply.stats.approximate_backlog_count
    return found


async def measure(cases: int, senders: int, timeout: float) -> dict[str, Any]:
    clients = {ns: await Client.connect(config.TEMPORAL_ADDRESS, namespace=ns) for ns in config.NAMESPACES}
    ok(api(READER, "GET", "/cases?limit=1"))  # la sesión se abre antes de repartir el trabajo
    peak: Counter[str] = Counter()
    peak_connections: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    ids: list[str] = []

    def attempt(number: int) -> None:
        try:
            ids.append(submit(number))
        except (ApiError, httpx.HTTPError) as e:
            errors[f"{type(e).__name__}: {e}"[:120]] += 1

    with psycopg.connect(DSN, autocommit=True) as db, ThreadPoolExecutor(senders) as pool:
        cur = db.cursor()
        started = time.monotonic()
        jobs = [asyncio.get_running_loop().run_in_executor(pool, attempt, n) for n in range(cases)]
        sent_in = most_in = None
        while True:
            if sent_in is None and all(j.done() for j in jobs):
                sent_in = time.monotonic() - started
            for queue, waiting in (await backlog(clients)).items():
                peak[queue] = max(peak[queue], waiting)
            now = dict(
                cur.execute(
                    "SELECT datname, count(*) FROM pg_stat_activity WHERE datname IS NOT NULL GROUP BY 1"
                ).fetchall()
            )
            now["total"] = sum(now.values())
            for name, count in now.items():
                peak_connections[name] = max(peak_connections[name], count)
            pending = one(cur, OPEN, list(ids))
            # El ritmo se mide con el 95 %: un reintento suelto de Temporal puede tardar minutos.
            if most_in is None and sent_in is not None and pending <= len(ids) * 0.05:
                most_in = time.monotonic() - started
            if sent_in is not None and pending == 0:
                break
            if time.monotonic() - started > timeout:
                break
            await asyncio.sleep(0.5)
        elapsed = time.monotonic() - started
        paid = [f"payout-{i}" for i in ids]
        cap = one(
            cur,
            "SELECT coalesce(max(t), 0) FROM (SELECT sum(amount) t FROM core.daily_payouts GROUP BY day) x",
        )
        checks = {
            "todos_terminan": pending == 0 and not errors,
            "tope_diario_respetado": float(cap) <= DAILY_CAP,
            "un_pago_por_siniestro": one(
                cur,
                "SELECT count(*) = count(DISTINCT concept) FROM bank.transfers WHERE concept = ANY(%s)",
                [f"Siniestro {i}" for i in ids],
            ),
            "un_archivo_por_expediente": await archived_once(cur, [*ids, *paid]),
        }
        return {
            "expedientes": len(ids),
            "sin_terminar": pending,
            "errores": dict(errors),
            "segundos_envio": round(sent_in or elapsed, 1),
            "segundos_total": round(elapsed, 1),
            "segundos_95_por_ciento": round(most_in, 1) if most_in else None,
            "expedientes_por_minuto": round(len(ids) * 0.95 / most_in * 60) if most_in else None,
            "cola_maxima": {q: n for q, n in peak.most_common() if n},
            "conexiones_maximas": dict(peak_connections) | {"limite": int(one(cur, "SHOW max_connections"))},
            "comprobaciones": checks,
        }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cases", type=int, default=100)
    p.add_argument("--senders", type=int, default=8, help="envíos simultáneos")
    p.add_argument("--timeout", type=float, default=300)
    args = p.parse_args()
    result = asyncio.run(measure(args.cases, args.senders, args.timeout))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if all(result["comprobaciones"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
