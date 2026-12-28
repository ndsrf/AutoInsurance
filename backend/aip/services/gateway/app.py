"""API del portal e Ingestion Gateway."""

from ..common import make_app
from . import cases, governance, ingest, product, quality, readings, simulator, treasury

app = make_app("AIP Gateway", "API del portal corporativo e ingesta multicanal.")
for module in (ingest, cases, quality, readings, treasury, product, governance, simulator):
    app.include_router(module.router)
