"""OpenTelemetry: trazas de extremo a extremo. Sin colector configurado no hace nada.

Los spans llevan identificadores, modelo y consumo. Nunca llevan el texto del documento ni datos personales.
"""

import logging
from functools import cache

from . import config

log = logging.getLogger("aip.telemetry")


@cache
def setup(service: str) -> bool:
    if not config.OTEL_ENDPOINT:
        return False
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
