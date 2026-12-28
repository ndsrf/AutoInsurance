"""Piezas comunes de los servicios FastAPI."""

import hmac
from collections.abc import AsyncIterator, Callable
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from .. import telemetry
from ..db import IdempotencyConflict, Session


def make_app(title: str, description: str) -> FastAPI:
    app = FastAPI(title=title, description=description, version="1.0")
    if telemetry.setup(title):
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app, excluded_urls="health")

    @app.get("/health", tags=["Sistema"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.exception_handler(IdempotencyConflict)
    async def conflict(_: Request, exc: IdempotencyConflict) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"detail": f"Idempotency-Key reutilizada con otro contenido: {exc}"},
        )

    return app


async def db() -> AsyncIterator[AsyncSession]:
    async with Session() as s:
        yield s


Db = Annotated[AsyncSession, Depends(db)]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=200)]


def api_key(expected: str) -> Callable:
    """Exige la credencial de servicio en `X-Api-Key`."""

    async def check(x_api_key: Annotated[str, Header()] = "") -> None:
        if not expected or not hmac.compare_digest(x_api_key, expected):
            raise HTTPException(401, "X-Api-Key no válida")

    return check
