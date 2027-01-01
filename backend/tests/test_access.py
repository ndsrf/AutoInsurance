"""Qué ve cada persona. Se prueba contra las rutas reales: una ruta nueva entra sola en la comprobación."""

import asyncio
import pkgutil
import re
import tempfile
from importlib import import_module
from pathlib import Path
from unittest import mock

import httpx
import pytest
from conftest import COMPANY_A
from fastapi import HTTPException, Request
from fastapi.routing import APIRoute
from test_model_support import Database, with_rules

from aip import config
from aip.contracts import Identity, Role
from aip.reference import USERS
from aip.security.access import SCREENS, STAFF, VIEW, kinds_for, screens_for
from aip.security.identity import authenticated

with mock.patch.object(config, "KEYS_DIR", tempfile.mkdtemp()):
    from aip.services import codec_server
from aip.services import gateway
from aip.services.gateway import simulator
from aip.services.gateway.app import app

ROLES = {u: roles for u, _, _, roles in USERS}
SUPERUSER = "super.lectura"
PORTAL = Path(__file__).parents[2] / "frontend"
# Lo que muestra a un cliente, una póliza o el dinero de alguien.
CUSTOMER_DATA = (
    "/cases", "/cases/X", "/cases/X/history", "/cases/X/document.pdf", "/cases/X/pages/1.png",
    "/pas/policies", "/policies/X/history", "/readings", "/readings/summary", "/qa/samples",
    "/finance/summary", "/finance/transfers", "/interop/eiac/batches", "/interop/eiac/batches/X",
    "/interop/cdr/cases/X", "/sim/scenarios", "/sim/mailbox", "/sim/pending",
)  # fmt: skip
# Esquemas públicos y el vigilante SFTP, que lleva su propio token.
WITHOUT_SESSION = {"/ingest/schemas/{kind}", "/ingest/sftp"}
# Hacen de bróker, firmante o banco, o prueban un PDF: no deciden nada en nombre de la persona.
SIMULATED = {
    "/ingest/documents", "/ingest/email", "/ingest/submissions", "/readings/preview", "/sim/launch",
    "/sim/sign/{reference}", "/sim/confirm-transfer/{reference}", "/sim/lose-next-bank-response",
    "/cases/{case_id}/questions",
}  # fmt: skip

USERS_ADMIN = {"/users", "/users/{username}", "/users/{username}/restore"}


def routes() -> list[APIRoute]:
    modules = [import_module(f"{gateway.__name__}.{m.name}") for m in pkgutil.iter_modules(gateway.__path__)]
    found = [
        r
        for m in modules
        if hasattr(m, "router")
        for r in m.router.routes
        if isinstance(r, APIRoute) and r.path not in WITHOUT_SESSION
    ]
    assert len(found) > 50
    return found


async def allowed(user: str, method: str, route: APIRoute) -> bool:
    """Pasa por las dependencias de permisos de la ruta, sin ejecutarla."""
    ident = Identity(sub=user, roles=ROLES[user])
    request = Request({"type": "http", "method": method, "headers": []})
    checks = [d.call for d in route.dependant.dependencies if d.call.__qualname__.startswith("require.")]
    assert checks, f"{method} {route.path} no exige ningún rol"
    for check in checks:
        try:
            await check(request, ident)
        except HTTPException as e:
            assert e.status_code == 403
            return False
    return True


async def status(user: str, method: str, path: str) -> int:
    app.dependency_overrides[authenticated] = lambda: Identity(sub=user, roles=ROLES[user])
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            return (await c.request(method, path)).status_code
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("path", CUSTOMER_DATA)
async def test_governance_cannot_read_customer_data(path):
    assert await status("admin.arch", "GET", path) == 403


def test_the_menu_only_offers_what_the_role_can_see():
    assert screens_for(ROLES["admin.arch"]) == [
        "/governance",
        "/integrations",
        "/team",
        "/qa",
        "/rules",
        "/learning",
        "/alerts",
    ]
    assert screens_for(ROLES["ana.underwriter"]) == [
        "/underwriting",
        "/renewals",
        "/mails",
        "/policies",
        "/readings",
        "/integrations",
        "/team",
        "/qa",
        "/alerts",
    ]
    assert screens_for(ROLES["laura.claims"]) == [
        "/operations",
        "/mails",
        "/policies",
        "/readings",
        "/integrations",
        "/team",
        "/alerts",
    ]
    for senior in ("carlos.qa", "rosa.claims", "pablo.finance"):
        assert "/rules" in screens_for(ROLES[senior])
    assert kinds_for(ROLES["admin.arch"]) == []


def test_every_screen_of_the_portal_is_in_the_table():
    """Una pantalla sin fila no tendría permisos, y una fila sin pantalla llevaría a un error."""
    pages = {f"/{p.parent.name}" for p in (PORTAL / "app").glob("*/page.tsx")}
    labels = set(re.findall(r'^  "(/\w+)": "', (PORTAL / "components/shell.tsx").read_text(), flags=re.M))
    assert pages == set(SCREENS) == labels


async def test_the_superuser_reads_everything():
    assert screens_for(ROLES[SUPERUSER]) == list(SCREENS)
    assert kinds_for(ROLES[SUPERUSER]) == list(VIEW)
    denied = [r.path for r in routes() if "GET" in r.methods and not await allowed(SUPERUSER, "GET", r)]
    assert denied == []


async def test_the_superuser_only_changes_users():
    """Lo demás que pasa simula a un tercero o solo pregunta. Si añades una operación, tiene que quedar fuera."""
    passed = {r.path for r in routes() for m in r.methods - {"GET", "HEAD"} if await allowed(SUPERUSER, m, r)}
    assert passed == SIMULATED | USERS_ADMIN


async def test_only_the_superuser_manages_users():
    others = [u for u in ROLES if u != SUPERUSER]
    managed = [r for r in routes() if r.path in USERS_ADMIN]
    assert {r.path for r in managed} == USERS_ADMIN
    assert not [(u, r.path) for u in others for r in managed for m in r.methods if await allowed(u, m, r)]
    assert not [u for u in others if "/users" in screens_for(ROLES[u])]


def test_the_superuser_has_no_other_role():
    """Con otro rol encima podría firmar y saltarse los 4 ojos."""
    assert ROLES[SUPERUSER] == [Role.SUPERUSER]
    assert Role.SUPERUSER not in STAFF


@pytest.mark.parametrize(
    ("user", "namespace", "sees"),
    [
        ("admin.arch", config.NS_PROPERTY, False),
        ("admin.arch", config.NS_FINANCE, False),
        ("ana.underwriter", config.NS_LIFE, True),
        ("ana.underwriter", config.NS_CLAIMS, False),
        (SUPERUSER, config.NS_CLAIMS, True),
        (SUPERUSER, "desconocido", False),
    ],
)
def test_temporal_is_decoded_with_the_same_permissions(user, namespace, sees):
    async def verified(_: str) -> Identity:
        return Identity(sub=user, roles=ROLES[user])

    headers = [(b"authorization", b"Bearer x"), (b"x-namespace", namespace.encode())]
    with mock.patch.object(codec_server, "verify_token", verified):
        call = codec_server._authorize(Request({"type": "http", "headers": headers}))
        if sees:
            assert asyncio.run(call).sub == user
        else:
            with pytest.raises(HTTPException) as e:
                asyncio.run(call)
            assert e.value.status_code == 403


async def test_the_simulator_only_offers_the_kinds_the_person_sees():
    base = Database()
    with_rules(base, COMPANY_A)

    async def kinds(user: str) -> set[str]:
        ident = Identity(sub=user, roles=ROLES[user])
        async with base.session() as s:
            return {x["kind"] for x in await simulator.scenarios(s, ident)}

    assert await kinds("ana.underwriter") == {"PROPERTY", "LIFE", "CIBER", "ENDORSEMENT"}
    assert await kinds("laura.claims") == {"CLAIM", "PREMIUM"}
    assert len(await kinds(SUPERUSER)) == 6
