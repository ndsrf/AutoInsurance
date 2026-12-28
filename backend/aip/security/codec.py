"""PayloadCodec de Temporal: ningún dato de negocio llega en claro al Event History."""

from collections.abc import Sequence

from temporalio.api.common.v1 import Payload
from temporalio.converter import (
    ActivitySerializationContext,
    PayloadCodec,
    SerializationContext,
    WithSerializationContext,
    WorkflowSerializationContext,
)

from .crypto import KeyProvider, key_id_for, seal, unseal

ENCODING = b"binary/encrypted"


class EncryptionCodec(PayloadCodec, WithSerializationContext):
    def __init__(self, keys: KeyProvider, key_id: str | None = None) -> None:
        self.keys = keys
        self.key_id = key_id

    def with_context(self, context: SerializationContext) -> "EncryptionCodec":
        if isinstance(context, WorkflowSerializationContext | ActivitySerializationContext):
            if context.workflow_id:
                return EncryptionCodec(self.keys, key_id_for(context.workflow_id))
        return self

    async def encode(self, payloads: Sequence[Payload]) -> list[Payload]:
        if self.key_id is None:
            raise RuntimeError("Codec sin contexto de workflow: no hay clave con la que cifrar")
        key = await self.keys.get(self.key_id, create=True)
        return [
            Payload(
                metadata={
                    "encoding": ENCODING,
                    "encryption-cipher": b"AES-256-GCM",
                    "encryption-key-id": self.key_id.encode(),
                },
                data=seal(key, self.key_id, p.SerializeToString()),
            )
            for p in payloads
        ]

    async def decode(self, payloads: Sequence[Payload]) -> list[Payload]:
        return [await self._decode(p) for p in payloads]

    async def _decode(self, p: Payload) -> Payload:
        if p.metadata.get("encoding") != ENCODING:
            return p
        key_id = p.metadata["encryption-key-id"].decode()
        key = await self.keys.get(key_id, create=False)
        return Payload.FromString(unseal(key, key_id, p.data))
