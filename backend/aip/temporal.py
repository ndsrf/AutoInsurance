"""Cliente de Temporal con cifrado de payloads y propagación de identidad."""

import dataclasses
from collections.abc import Mapping
from typing import Any

import temporalio.activity
import temporalio.api.common.v1
import temporalio.client
import temporalio.converter
import temporalio.worker
import temporalio.workflow
from temporalio.common import SearchAttributeKey
from temporalio.contrib.opentelemetry import TracingInterceptor
from temporalio.contrib.pydantic import pydantic_data_converter

from . import config
from .contracts import Identity
from .security.codec import EncryptionCodec
from .security.crypto import KeyProvider, KmsKeys
from .security.identity import current_identity

HEADER = "aip-identity"

SA_STATUS = SearchAttributeKey.for_keyword("CaseStatus")
SA_BROKER = SearchAttributeKey.for_keyword("BrokerId")
SA_LOB = SearchAttributeKey.for_keyword("LineOfBusiness")
SA_CHANNEL = SearchAttributeKey.for_keyword("IngestChannel")
SA_POLICY = SearchAttributeKey.for_keyword("PolicyId")
SA_AMOUNT = SearchAttributeKey.for_float("CaseAmount")
SA_QA = SearchAttributeKey.for_bool("QaSampled")
SA_VERSION = SearchAttributeKey.for_int("WorkflowVersion")
SEARCH_ATTRIBUTES = [SA_STATUS, SA_BROKER, SA_LOB, SA_CHANNEL, SA_POLICY, SA_AMOUNT, SA_QA, SA_VERSION]

_conv = temporalio.converter.default().payload_converter


def _inject(input: Any) -> None:
    ident = current_identity.get()
    input.headers = {
        **input.headers,
        HEADER: _conv.to_payload({"sub": ident.sub, "name": ident.name, "roles": ident.roles}),
    }


def _extract(headers: Mapping[str, temporalio.api.common.v1.Payload]) -> None:
    if p := headers.get(HEADER):
        current_identity.set(Identity(**_conv.from_payload(p, dict)))


class IdentityPropagator(temporalio.client.Interceptor, temporalio.worker.Interceptor):
    """Context Propagator: gateway -> workflow -> activity."""

    def intercept_client(self, next):
        return _ClientOutbound(next)

    def intercept_activity(self, next):
        return _ActivityInbound(next)

    def workflow_interceptor_class(self, input):
        return _WorkflowInbound


class _ClientOutbound(temporalio.client.OutboundInterceptor):
    async def start_workflow(self, input):
        _inject(input)
        return await super().start_workflow(input)

    async def signal_workflow(self, input):
        _inject(input)
        return await super().signal_workflow(input)

    async def start_workflow_update(self, input):
        _inject(input)
        return await super().start_workflow_update(input)


class _ActivityInbound(temporalio.worker.ActivityInboundInterceptor):
    async def execute_activity(self, input):
        _extract(input.headers)
        return await super().execute_activity(input)


class _WorkflowInbound(temporalio.worker.WorkflowInboundInterceptor):
    def init(self, outbound):
        super().init(_WorkflowOutbound(outbound))

    async def execute_workflow(self, input):
        _extract(input.headers)
        return await super().execute_workflow(input)

    async def handle_signal(self, input):
        _extract(input.headers)
        return await super().handle_signal(input)

    def handle_update_validator(self, input):
        _extract(input.headers)
        super().handle_update_validator(input)

    async def handle_update_handler(self, input):
        _extract(input.headers)
        return await super().handle_update_handler(input)


class _WorkflowOutbound(temporalio.worker.WorkflowOutboundInterceptor):
    def start_activity(self, input):
        _inject(input)
        return super().start_activity(input)

    def continue_as_new(self, input):
        _inject(input)
        super().continue_as_new(input)


def data_converter(keys: KeyProvider | None = None) -> temporalio.converter.DataConverter:
    return dataclasses.replace(
        pydantic_data_converter,
        payload_codec=EncryptionCodec(keys or KmsKeys()),
        failure_converter_class=(temporalio.converter.DefaultFailureConverterWithEncodedAttributes),
    )


_clients: dict[str, temporalio.client.Client] = {}


async def connect(namespace: str) -> temporalio.client.Client:
    if namespace not in _clients:
        _clients[namespace] = await temporalio.client.Client.connect(
            config.TEMPORAL_ADDRESS,
            namespace=namespace,
            data_converter=data_converter(),
            interceptors=[IdentityPropagator(), *([TracingInterceptor()] if config.OTEL_ENDPOINT else [])],
        )
    return _clients[namespace]
