"""Los datos de un Expediente, incluidos los de salud, se guardan cifrados en PostgreSQL.

Protege copias de la base de datos y consultas directas. No sustituye al Crypto-shredding: la clave es una
para toda la columna, y el borrado de un cliente vacía esos datos.
"""

import base64
import hashlib
import json
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator

from .. import config

MARK = "cifrado"


def _cipher() -> AESGCM:
    return AESGCM(hashlib.sha256(config.DATA_KEY.encode()).digest())


class EncryptedJson(TypeDecorator):
    impl = JSONB
    cache_ok = True

    def process_bind_param(self, value: Any, _dialect: Any) -> Any:
        if not value or not config.DATA_KEY:
            return value
        nonce = os.urandom(12)
        data = json.dumps(value, ensure_ascii=False).encode()
        sealed: dict[str, Any] = {
            MARK: base64.b64encode(nonce + _cipher().encrypt(nonce, data, None)).decode()
        }
        # La pantalla «Lecturas» filtra en SQL por el formato del documento, que no es personal.
        reading = (value.get("extraction") or {}).get("reading") or {}
        if reading.get("format"):
            sealed["extraction"] = {"reading": {"format": reading["format"]}}
        return sealed

    def process_result_value(self, value: Any, _dialect: Any) -> Any:
        if not isinstance(value, dict) or MARK not in value:
            return value  # filas anteriores al cifrado
        if not config.DATA_KEY:
            raise RuntimeError("Hay datos cifrados y falta DATA_KEY")
        blob = base64.b64decode(value[MARK])
        return json.loads(_cipher().decrypt(blob[:12], blob[12:], None))

    def coerce_compared_value(self, op: Any, value: Any) -> Any:
        return self.impl_instance.coerce_compared_value(op, value)
