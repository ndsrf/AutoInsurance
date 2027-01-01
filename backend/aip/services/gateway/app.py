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
    interop,
    learning,
    mails,
    quality,
    questions,
    readings,
    renewals,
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
    renewals,
    learning,
    questions,
    quality,
    golden,
    readings,
    treasury,
    rules,
    interop,
    team,
    users,
    governance,
    simulator,
):
    app.include_router(module.router)
app.webhooks.include_router(interop.webhooks)
