"""Vigilante de la carpeta SFTP: data/sftp/<bróker>/*.pdf."""

import asyncio
import hashlib
import logging
from pathlib import Path

import httpx

from . import config
from .reference import BROKERS

log = logging.getLogger("aip.watcher")
PERIOD_SECONDS = 2


async def process(client: httpx.AsyncClient, path: Path) -> None:
    data = path.read_bytes()
    broker = path.parent.name
    # Nombre + contenido: reenviar el mismo fichero no abre otro expediente.
    key = hashlib.sha256(path.name.encode() + data).hexdigest()
    r = await client.post(
        f"{config.GATEWAY_URL}/ingest/sftp",
        data={"broker_id": broker},
        files={"file": (path.name, data, "application/pdf")},
        headers={"x-ingest-token": config.INGEST_TOKEN, "Idempotency-Key": key},
    )
    if r.status_code >= 500:
        log.warning("El gateway no responde (%s); se reintentará %s", r.status_code, path.name)
        return
    target = path.parent / ("procesados" if r.is_success else "rechazados")
    target.mkdir(exist_ok=True)
    path.rename(target / path.name)
    log.info("%s/%s -> %s %s", broker, path.name, r.status_code, r.text[:200])


async def main() -> None:
    root = Path(config.SFTP_DIR)
    for broker, *_ in BROKERS:
        folder = root / broker
        folder.mkdir(parents=True, exist_ok=True)
        folder.chmod(0o777)  # el usuario del host debe poder copiar ficheros aquí
    sizes: dict[Path, int] = {}
    async with httpx.AsyncClient(timeout=30) as client:
        while True:
            seen: dict[Path, int] = {}
            for path in root.glob("*/*.pdf"):
                if path.name.startswith("."):
                    continue
                seen[path] = path.stat().st_size
                # Dos lecturas con el mismo tamaño: la copia ha terminado.
                if sizes.get(path) != seen[path]:
                    continue
                try:
                    await process(client, path)
                except httpx.HTTPError as e:
                    log.warning("Gateway no disponible: %s", type(e).__name__)
            sizes = seen
            await asyncio.sleep(PERIOD_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
