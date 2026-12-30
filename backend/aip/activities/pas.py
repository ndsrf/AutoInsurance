"""Sincronización con el PAS (tq-pas-sync). Único pool con credencial de escritura."""

from typing import Any

from temporalio import activity

from .. import config
from .http import call


def _headers(step: str) -> dict[str, str]:
    return {
        "X-Api-Key": config.PAS_API_KEY,
        "Idempotency-Key": f"{activity.info().workflow_id}:{step}",
    }


@activity.defn
async def pas_get_policy(policy_id: str, on: str | None = None) -> dict[str, Any] | None:
    """Con `on`, las condiciones que tenía ese día: puede haberse renovado después."""
    params = {"params": {"on": on}} if on else {}
    return await call("GET", f"{config.PAS_URL}/policies/{policy_id}", missing_ok=True, **params)


@activity.defn
async def pas_get_endorsements(policy_id: str) -> list[dict[str, Any]]:
    return await call("GET", f"{config.PAS_URL}/endorsements", params={"policy_id": policy_id})


@activity.defn
async def pas_get_receivable(reference: str) -> dict[str, Any] | None:
    return await call("GET", f"{config.PAS_URL}/receivables/{reference}", missing_ok=True)


@activity.defn
async def pas_create_policy(policy: dict[str, Any]) -> dict[str, Any]:
    return await call("POST", f"{config.PAS_URL}/policies", json=policy, headers=_headers("create-policy"))


@activity.defn
async def pas_create_endorsement(policy_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return await call(
        "POST",
        f"{config.PAS_URL}/policies/{policy_id}/endorsements",
        json=body,
        headers=_headers("create-endorsement"),
    )


@activity.defn
async def pas_create_renewal(policy_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return await call(
        "POST",
        f"{config.PAS_URL}/policies/{policy_id}/renewals",
        json=body,
        headers=_headers("create-renewal"),
    )


@activity.defn
async def pas_register_premium(reference: str, body: dict[str, Any]) -> dict[str, Any]:
    return await call(
        "POST",
        f"{config.PAS_URL}/receivables/{reference}/payment",
        json=body,
        headers=_headers("premium-paid"),
    )


ACTIVITIES = [
    pas_get_policy,
    pas_get_receivable,
    pas_create_policy,
    pas_create_endorsement,
    pas_get_endorsements,
    pas_create_renewal,
    pas_register_premium,
]
