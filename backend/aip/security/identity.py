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


async def _as_of_now(ident: Identity) -> Identity:
    """Nombre y roles actuales. La sesión dura 8 horas: con los suyos, a quien se borra o cambia de perfil le
    seguirían valiendo los de antes."""
    if ident.roles == [Role.BROKER]:
        return ident  # es una máquina, no un usuario
    # Aquí dentro: los workflows importan este módulo y no deben cargar la base de datos.
    from ..db import Session, User

    async with Session() as s:
        user = await s.get(User, ident.sub)
    if user is None or user.deleted_at:
        raise HTTPException(401, "Este usuario ya no tiene acceso")
    return Identity(sub=user.username, name=user.name, roles=user.roles)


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
    return await _as_of_now(
        Identity(sub=claims["sub"], name=claims.get("name", ""), roles=claims.get("roles", []))
    )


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
                raise HTTPException(
                    403, "El superusuario consulta y gestiona usuarios: no puede aprobar ni cambiar nada más"
                )
            raise HTTPException(403, f"Se requiere uno de estos roles: {', '.join(sorted(roles))}")
        return ident

    return dep
