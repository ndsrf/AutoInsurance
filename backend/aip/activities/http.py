"""Llamadas HTTP desde activities con semántica de reintento explícita."""

from typing import Any

import httpx
from temporalio.exceptions import ApplicationError


async def call(method: str, url: str, *, missing_ok: bool = False, timeout: float = 10, **kw: Any) -> Any:
    """5xx y errores de red se reintentan; un 4xx es definitivo."""
    async with httpx.AsyncClient(timeout=timeout) as c:
        r = await c.request(method, url, **kw)
    if r.status_code == 404 and missing_ok:
        return None
    if 400 <= r.status_code < 500 and r.status_code not in (408, 429):
        raise ApplicationError(f"{r.status_code} {r.text[:200]}", type="RequestRejected", non_retryable=True)
    r.raise_for_status()
    return r.json()
