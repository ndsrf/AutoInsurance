"""APIs internas de evaluación (tq-internal-apis) y motor de fraude (tq-claims-fraud)."""

from typing import Any

from temporalio import activity

from .. import config
from .http import call


@activity.defn
async def fetch_geo(address: str) -> dict[str, Any]:
    return await call("GET", f"{config.EVALUATION_URL}/geo", params={"address": address})


@activity.defn
async def fetch_building(address: str) -> dict[str, Any]:
    return await call("GET", f"{config.EVALUATION_URL}/building", params={"address": address})


@activity.defn
async def fetch_losses(nif: str) -> dict[str, Any]:
    return await call("GET", f"{config.EVALUATION_URL}/losses", params={"nif": nif})


@activity.defn
async def fetch_mortality(age: int, smoker: bool) -> dict[str, Any]:
    return await call(
        "GET",
        f"{config.EVALUATION_URL}/actuarial/mortality",
        params={"age": age, "smoker": smoker},
    )


@activity.defn
async def score_fraud(check: dict[str, Any]) -> dict[str, Any]:
    return await call("POST", f"{config.FRAUD_URL}/score", json=check)


INTERNAL_ACTIVITIES = [fetch_geo, fetch_building, fetch_losses, fetch_mortality]
FRAUD_ACTIVITIES = [score_fraud]
