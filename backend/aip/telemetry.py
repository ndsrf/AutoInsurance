"""OpenTelemetry: trazas de extremo a extremo. Sin colector configurado no hace nada.

Los spans llevan identificadores, modelo y consumo. Nunca llevan el texto del documento ni datos personales.
"""

import logging
import sys
from functools import cache

from . import config

log = logging.getLogger("aip.telemetry")


def service_name(argv: list[str]) -> str:
    """El proceso es el servicio: un gateway que importa otra API no cambia de nombre."""
    target = next((a for a in argv if a.startswith("aip.services.")), None)
    if target:
        return target.removeprefix("aip.services.").split(":")[0].removesuffix(".app")
    if argv and argv[0].endswith("worker.py"):
        return f"worker-{argv[-1]}"
    return "aip"


@cache
def setup() -> bool:
    if not config.OTEL_ENDPOINT:
        return False
    service = service_name(sys.orig_argv[1:] if "uvicorn" in " ".join(sys.orig_argv) else sys.argv)
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    from opentelemetry.sdk.resources import SERVICE_NAME, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({SERVICE_NAME: service}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(f"{config.OTEL_ENDPOINT}/v1/traces")))
    trace.set_tracer_provider(provider)
    HTTPXClientInstrumentor().instrument()
    log.info("Trazas de %s hacia %s", service, config.OTEL_ENDPOINT)
    return True
