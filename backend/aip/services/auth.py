"""Mock Auth Server: JWT RS256 reales, JWKS y client credentials para brókeres."""

import json
import os
import time
import uuid
from pathlib import Path
from typing import Annotated, Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Form, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select

from .. import config
from ..db import Broker, User, dump
from ..security.access import kinds_for, screens_for
from ..security.identity import SESSION_COOKIE
from .common import Db, make_app

app = make_app("Mock Auth Server", "SSO simulado. Emite JWT firmados con una clave RSA autogenerada.")
TTL = 8 * 3600


def _load_key() -> rsa.RSAPrivateKey:
    path = Path(config.KEYS_DIR) / "jwt-rsa.pem"
    if path.exists():
        return serialization.load_pem_private_key(path.read_bytes(), None)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
    return key


KEY = _load_key()
JWK = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
KID = uuid.uuid5(uuid.NAMESPACE_URL, JWK["n"]).hex[:16]
JWK |= {"kid": KID, "use": "sig", "alg": "RS256"}


def issue(sub: str, name: str, roles: list[str]) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "iss": config.JWT_ISSUER,
            "aud": config.JWT_AUDIENCE,
            "sub": sub,
            "name": name,
            "roles": roles,
            "iat": now,
            "exp": now + TTL,
            "jti": uuid.uuid4().hex,
        },
        KEY,
        algorithm="RS256",
        headers={"kid": KID},
    )


class LoginRequest(BaseModel):
    username: str


@app.get("/.well-known/jwks.json", tags=["OIDC"])
async def jwks() -> dict[str, Any]:
    return {"keys": [JWK]}


@app.get("/.well-known/openid-configuration", tags=["OIDC"])
async def discovery() -> dict[str, Any]:
    return {
        "issuer": config.JWT_ISSUER,
        "jwks_uri": f"{config.AUTH_URL}/.well-known/jwks.json",
        "token_endpoint": f"{config.AUTH_URL}/oauth/token",
        "id_token_signing_alg_values_supported": ["RS256"],
    }


def _profile(user: User) -> dict[str, Any]:
    """La persona y lo que puede ver: el portal arma su menú con esto."""
    return dump(user) | {"screens": screens_for(user.roles), "kinds": kinds_for(user.roles)}


@app.get("/users", tags=["Demo"])
async def users(s: Db) -> list[dict[str, Any]]:
    """También los borrados, con su fecha: el portal necesita su nombre para enseñar lo que hicieron."""
    return [_profile(u) for u in await s.scalars(select(User).order_by(User.username))]


@app.post("/login", tags=["Demo"])
async def login(body: LoginRequest, response: Response, s: Db) -> dict[str, Any]:
    """Cambio rápido de usuario, sin contraseña. Solo para la demo."""
    user = await s.get(User, body.username)
    if user is None or user.deleted_at:
        raise HTTPException(404, "Usuario desconocido")
    token = issue(user.username, user.name, user.roles)
    # Las cookies de localhost se comparten entre puertos: así el Codec Server reconoce
    # la sesión cuando Temporal Web UI le pide descifrar.
    response.set_cookie(SESSION_COOKIE, token, max_age=TTL, httponly=True, samesite="lax")
    return {"access_token": token, "token_type": "Bearer", "expires_in": TTL, "user": _profile(user)}


@app.post("/oauth/token", tags=["OIDC"])
async def client_credentials(
    s: Db,
    grant_type: Annotated[str, Form()],
    client_id: Annotated[str, Form()],
    client_secret: Annotated[str, Form()],
) -> dict[str, Any]:
    """Token de máquina para brókeres. El secreto de demo es `<client_id>-secret`."""
    if grant_type != "client_credentials":
        raise HTTPException(400, "unsupported_grant_type")
    broker = await s.get(Broker, client_id)
    if broker is None or not broker.authorized or client_secret != f"{client_id}-secret":
        raise HTTPException(401, "invalid_client")
    token = issue(broker.id, broker.name, ["broker"])
    return {"access_token": token, "token_type": "Bearer", "expires_in": TTL}
