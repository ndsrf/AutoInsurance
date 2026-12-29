"""APIs internas de evaluación (tq-internal-apis) y motor de fraude (tq-claims-fraud)."""

from typing import Any

from temporalio import activity
from temporalio.exceptions import ApplicationError

from .. import config
from ..lookups import CATALOGUE, LineLookup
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
async def run_lookup(tool: str, value: Any) -> dict[str, Any]:
    """Una Consulta del catálogo. Qué versión del agente puede pedir cuál lo comprueba el workflow."""
    lookup = CATALOGUE.get(tool)
    if lookup is None:
        raise ApplicationError(f"Consulta desconocida: {tool}", type="RequestRejected", non_retryable=True)
    params = lookup.params(value) if isinstance(lookup, LineLookup) else {lookup.param: value}
    return await call("GET", f"{config.EVALUATION_URL}/{lookup.path}", params=params)


@activity.defn
async def score_fraud(check: dict[str, Any]) -> dict[str, Any]:
    return await call("POST", f"{config.FRAUD_URL}/score", json=check)


INTERNAL_ACTIVITIES = [fetch_geo, fetch_building, fetch_losses, fetch_mortality, run_lookup]
FRAUD_ACTIVITIES = [score_fraud]
