"""Cifrado AES-GCM con clave por expediente. El borrado de la clave es el borrado del dato."""

import base64
import hashlib
import os
import time
from typing import Protocol

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .. import config


class KeyDestroyed(Exception):
    """La clave se destruyó (crypto-shredding): el contenido es irrecuperable."""


class KeyProvider(Protocol):
    async def get(self, key_id: str, create: bool) -> bytes: ...


class LocalKeys:
    """Claves en memoria, para tests."""

    def __init__(self) -> None:
        self.keys: dict[str, bytes | None] = {}

    async def get(self, key_id: str, create: bool) -> bytes:
        if key_id not in self.keys and create:
            self.keys[key_id] = AESGCM.generate_key(256)
        key = self.keys.get(key_id)
        if key is None:
            raise KeyDestroyed(key_id)
        return key

    def shred(self, key_id: str) -> None:
        self.keys[key_id] = None


class KmsKeys:
    """Cliente del KMS con caché corta, para que un borrado se note enseguida."""

    def __init__(self, ttl: float = 30) -> None:
        self.ttl = ttl
        self.cache: dict[str, tuple[float, bytes]] = {}

    async def get(self, key_id: str, create: bool) -> bytes:
        hit = self.cache.get(key_id)
        if hit and time.monotonic() - hit[0] < self.ttl:
            return hit[1]
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.post(
                f"{config.CODEC_URL}/kms/keys/{key_id}/material",
                params={"create": create},
                headers={"x-kms-token": config.KMS_TOKEN},
            )
        if r.status_code in (404, 410):
            self.cache.pop(key_id, None)
            raise KeyDestroyed(key_id)
        r.raise_for_status()
        key = base64.b64decode(r.json()["material"])
        if len(self.cache) > 2000:
            self.cache.clear()
        self.cache[key_id] = (time.monotonic(), key)
        return key


def key_id_for(workflow_id: str) -> str:
    """El pago de un siniestro comparte clave con el siniestro."""
    return workflow_id.removeprefix("payout-")


def seal(key: bytes, key_id: str, data: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, key_id.encode())


def unseal(key: bytes, key_id: str, blob: bytes) -> bytes:
    try:
        return AESGCM(key).decrypt(blob[:12], blob[12:], key_id.encode())
    except InvalidTag as e:
        raise ValueError("Contenido cifrado alterado o clave incorrecta") from e


def customer_ref(nif: str) -> str:
    """Seudónimo estable del cliente a partir de su NIF."""
    clean = "".join(ch for ch in nif.upper() if ch.isalnum())
    return "CUS-" + hashlib.sha256(f"aip-customer:{clean}".encode()).hexdigest()[:10].upper()
