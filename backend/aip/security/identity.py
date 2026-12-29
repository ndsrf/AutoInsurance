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
    """Exige uno de esos roles. El superusuario pasa en las consultas y, en lo demás, solo si se le nombra."""

    async def dep(request: Request, ident: Identity = Depends(authenticated)) -> Identity:
        superuser = Role.SUPERUSER in ident.roles
        if superuser and request.method in ("GET", "HEAD"):
            return ident
        if not set(roles) & set(ident.roles):
            if superuser:
                raise HTTPException(403, "El superusuario solo consulta: no puede aprobar ni cambiar nada")
            raise HTTPException(403, f"Se requiere uno de estos roles: {', '.join(sorted(roles))}")
        return ident

    return dep
