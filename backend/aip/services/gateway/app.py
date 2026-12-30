"""API del portal e Ingestion Gateway."""

from ..common import make_app
from . import (
    alerts,
    cases,
    dashboard,
    golden,
    governance,
    history,
    ingest,
    mails,
    quality,
    questions,
    readings,
    rules,
    simulator,
    team,
    treasury,
    users,
)

app = make_app("AIP Gateway", "API del portal corporativo e ingesta multicanal.")
for module in (
    dashboard,
    alerts,
    ingest,
    mails,
    cases,
    history,
    questions,
    quality,
    golden,
    readings,
    treasury,
    rules,
    team,
    users,
    governance,
    simulator,
):
    app.include_router(module.router)
