"""Vigilante de la carpeta SFTP: cada PDF de data/sftp/<bróker>, o cada carpeta de dentro, es un envío."""

import asyncio
import hashlib
import logging
from pathlib import Path

import httpx

from . import config
from .reference import BROKERS

log = logging.getLogger("aip.watcher")
PERIOD_SECONDS = 2
# Vueltas sin cambios para dar por terminada la copia. En una carpeta puede faltar otro fichero.
STEADY, STEADY_FOLDER = 1, 5


State = tuple[tuple[str, int], ...]
DONE = ("procesados", "rechazados")
# Lo que el gateway sabe leer. Otro fichero en la carpeta rechaza el envío, con su nombre en el registro.
MEDIA = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


def contents(path: Path) -> list[Path]:
    """Los ficheros de un envío. Vacío si se están copiando todavía."""
    if not path.is_dir():
        return [path]
    files = sorted(p for p in path.rglob("*") if p.is_file())
    return [] if any(p.name.startswith(".") for p in files) else files


async def process(client: httpx.AsyncClient, path: Path) -> None:
    broker = path.parent.name
    files = [(p.name, p.read_bytes()) for p in contents(path)]
    # Nombre + contenido: reenviar lo mismo no abre otro expediente.
    key = hashlib.sha256(b"".join(name.encode() + data for name, data in files)).hexdigest()
    r = await client.post(
        f"{config.GATEWAY_URL}/ingest/sftp",
        data={"broker_id": broker, "folder": path.name if path.is_dir() else ""},
        files=[
            ("file", (name, data, MEDIA.get(Path(name).suffix.lower(), "application/octet-stream")))
            for name, data in files
        ],
        headers={"x-ingest-token": config.INGEST_TOKEN, "Idempotency-Key": key},
    )
    if r.status_code >= 500:
        log.warning("El gateway no responde (%s); se reintentará %s", r.status_code, path.name)
        return
    target = path.parent / (DONE[0] if r.is_success else DONE[1])
    target.mkdir(exist_ok=True)
    path.rename(_free(target / path.name))
    log.info("%s/%s -> %s %s", broker, path.name, r.status_code, r.text[:200])


def _free(path: Path) -> Path:
    """Un fichero se sustituye; una carpeta con ese nombre, no se puede."""
    n = 2
    free = path
    while free.is_dir():
        free = path.with_name(f"{path.name}-{n}")
        n += 1
    return free


def pending(root: Path) -> list[Path]:
    """PDF sueltos y carpetas con algo dentro."""
    folders = [
        p
        for p in root.glob("*/*")
        if p.is_dir() and p.name not in DONE and not p.name.startswith(".") and contents(p)
    ]
    return [p for p in root.glob("*/*.pdf") if p.is_file() and not p.name.startswith(".")] + folders


def state(path: Path) -> State:
    return tuple((p.name, p.stat().st_size) for p in contents(path))


async def main() -> None:
    root = Path(config.SFTP_DIR)
    for broker, *_ in BROKERS:
        folder = root / broker
        folder.mkdir(parents=True, exist_ok=True)
        folder.chmod(0o777)  # el usuario del host debe poder copiar ficheros aquí
    last: dict[Path, tuple[State, int]] = {}
    async with httpx.AsyncClient(timeout=120) as client:
        while True:
            seen: dict[Path, tuple[State, int]] = {}
            for path in pending(root):
                now = state(path)
                before, steady = last.get(path, (None, 0))
                steady = steady + 1 if now == before else 0
                seen[path] = (now, steady)
                if steady < (STEADY_FOLDER if path.is_dir() else STEADY):
                    continue
                try:
                    await process(client, path)
                except httpx.HTTPError as e:
                    log.warning("Gateway no disponible: %s", type(e).__name__)
            last = seen
            await asyncio.sleep(PERIOD_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
