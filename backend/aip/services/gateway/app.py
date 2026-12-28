"""API del portal e Ingestion Gateway."""

from ..common import make_app
from . import cases, governance, history, ingest, quality, simulator, treasury

app = make_app("AIP Gateway", "API del portal corporativo e ingesta multicanal.")
for module in (ingest, cases, history, quality, treasury, governance, simulator):
    app.include_router(module.router)
