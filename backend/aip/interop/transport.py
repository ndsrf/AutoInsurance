"""Transporte de los ficheros EIAC. Todavía no hay conexión con CIMA: este los deja en una carpeta."""

import asyncio
import hashlib
import json
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import config
from .ports import DeliveryAck

MANIFEST = "manifest.json"


class LocalFileTransport:
    """Hace de CIMA: guarda cada lote en su carpeta, con un `manifest.json` que simula el acuse.

    Rechaza lo que llega con errores de calidad, como haría CIMA, y acepta lo demás. Entregar dos veces el mismo lote
    deja lo mismo."""

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or config.EIAC_DIR)

    def _folder(self, name: str) -> Path:
        folder = (self.root / name).resolve()
        if not folder.is_relative_to(self.root.resolve()):
            raise ValueError("El lote queda fuera de la carpeta de EIAC")
        return folder

    async def deliver(self, name: str, content: bytes, meta: Mapping[str, Any]) -> DeliveryAck:
        """`name`: la carpeta del lote. `meta` lleva el nombre del fichero y los errores de validación."""
        errors = list(meta.get("errors") or [])
        status = "REJECTED" if errors else "ACCEPTED"
        manifest = {
            **meta,
            "errors": errors,
            "status": status,
            "sha256": hashlib.sha256(content).hexdigest(),
            "acknowledged_at": datetime.now(UTC).isoformat(),
            "simulated": True,
        }
        await asyncio.to_thread(self._write, self._folder(name), str(meta["file"]), content, manifest)
        messages = [e["message"] if isinstance(e, dict) else str(e) for e in errors]
        return DeliveryAck(status=status, reference=name, errors=messages)

    @staticmethod
    def _write(folder: Path, file: str, content: bytes, manifest: dict[str, Any]) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.XML"):  # de un intento que no llegó a guardarse
            old.unlink()
        for name, data in (
            (file, content),
            # El acuse, al final: si está, el fichero está entero.
            (MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2).encode()),
        ):
            if data:
                part = folder / f".{name}.part"
                part.write_bytes(data)
                os.replace(part, folder / name)

    async def acknowledgement(self, name: str) -> DeliveryAck | None:
        path = self._folder(name) / MANIFEST
        if not await asyncio.to_thread(path.exists):
            return None
        found = json.loads(await asyncio.to_thread(path.read_text, "utf-8"))
        errors = [e["message"] if isinstance(e, dict) else str(e) for e in found["errors"]]
        return DeliveryAck(status=found["status"], reference=name, errors=errors)
