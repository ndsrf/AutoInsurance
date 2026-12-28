"""Identidad: verificación de JWT contra JWKS, RBAC y contexto propagado."""

import time
from collections.abc import Callable
from contextvars import ContextVar

import httpx
import jwt
from fastapi import Depends, HTTPException, Request

from .. import config
from ..contracts import Identity, Role

SYSTEM = Identity(sub="system", name="Sistema")
SESSION_COOKIE = "aip_session"

# El Context Propagator lee y escribe esta variable.
current_identity: ContextVar[Identity] = ContextVar("aip_identity", default=SYSTEM)

_jwks: dict[str, jwt.PyJWK] = {}
_jwks_at = 0.0


async def _signing_key(kid: str) -> jwt.PyJWK:
    global _jwks_at
    if kid not in _jwks and time.monotonic() - _jwks_at > 2:
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(f"{config.AUTH_URL}/.well-known/jwks.json")
            r.raise_for_status()
        _jwks.clear()
        _jwks.update({k["kid"]: jwt.PyJWK(k) for k in r.json()["keys"]})
        _jwks_at = time.monotonic()
    if kid not in _jwks:
        raise jwt.InvalidKeyError("kid desconocido")
    return _jwks[kid]


async def verify_token(token: str) -> Identity:
    try:
        key = await _signing_key(jwt.get_unverified_header(token).get("kid", ""))
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=config.JWT_AUDIENCE,
            issuer=config.JWT_ISSUER,
        )
    except jwt.PyJWTError as e:
        raise HTTPException(401, f"Token no válido: {e}") from e
    return Identity(sub=claims["sub"], name=claims.get("name", ""), roles=claims.get("roles", []))


async def authenticated(request: Request) -> Identity:
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else None
    if token is None and request.method in ("GET", "HEAD"):
        # La cookie solo vale para lecturas (visor de PDF); evita CSRF.
        token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(401, "Falta el token de sesión")
    ident = await verify_token(token)
    current_identity.set(ident)
    return ident


def require(*roles: Role) -> Callable:
    async def dep(ident: Identity = Depends(authenticated)) -> Identity:
        if not set(roles) & set(ident.roles):
            raise HTTPException(403, f"Se requiere uno de estos roles: {', '.join(roles)}")
        return ident

    return dep


STAFF = (
    Role.UNDERWRITER,
    Role.SENIOR_UNDERWRITER,
    Role.CLAIMS,
    Role.FINANCE,
    Role.GOVERNANCE,
)
