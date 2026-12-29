"""API del portal e Ingestion Gateway."""

from ..common import make_app
from . import (
    alerts,
    cases,
    golden,
    governance,
    history,
    ingest,
    product,
    quality,
    readings,
    simulator,
    team,
    treasury,
)

app = make_app("AIP Gateway", "API del portal corporativo e ingesta multicanal.")
for module in (
    alerts,
    ingest,
    cases,
    history,
    quality,
    golden,
    readings,
    treasury,
    product,
    team,
    governance,
    simulator,
):
    app.include_router(module.router)
