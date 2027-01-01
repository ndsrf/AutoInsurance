"""`python -m aip.interop.service`: envía lo pendiente a las Integraciones y, cada noche, saca el lote de EIAC.

Se puede parar y repetir sin miedo: lo que ya salió está anotado.
"""

import asyncio
import logging
import signal
from datetime import date, datetime, timedelta

from .. import config
from .adapters.eiac import ZONE
from .batch import NotConfigured, run_daily_eiac_batch
from .dispatch import fan_out, send_due

log = logging.getLogger("aip.interop")


def due_day(now: datetime, last: date | None) -> date | None:
    """El día que toca exportar: ayer, desde la hora fijada y una sola vez."""
    yesterday = now.date() - timedelta(1)
    return yesterday if now.hour >= config.EIAC_HOUR and last != yesterday else None


async def main() -> None:
    stop, last = asyncio.Event(), None
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    while not stop.is_set():
        try:
            await fan_out()
            await send_due()
            if day := due_day(datetime.now(ZONE), last):
                try:
                    await run_daily_eiac_batch(day)
                except NotConfigured as e:
                    log.warning("Sin lote de EIAC: %s", e)
                last = day
        except Exception:  # un servicio caído no puede parar los demás envíos
            log.exception("No se ha podido enviar lo pendiente")
        try:
            await asyncio.wait_for(stop.wait(), config.INTEROP_SECONDS)
        except TimeoutError:
            continue


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
