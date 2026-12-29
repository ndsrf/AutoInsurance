"""Alta, edición y baja de usuarios (ADR 012)."""

import tempfile
from types import SimpleNamespace
from unittest import mock

import httpx
import pytest
from conftest import ANA, CARLOS, LAURA
from fastapi import HTTPException, Request
from sqlalchemy import select
from test_authority import ALEX, SUPERUSER, api, assign, new_case, store  # noqa: F401

from aip import config, staffing
from aip import db as database
from aip.contracts import Identity, Role
from aip.db import AuditEvent, AuthorityLimit, User
from aip.reference import USERS
from aip.security import identity
from aip.security.access import PROFILES, profile_of
from aip.services.common import db

with mock.patch.object(config, "KEYS_DIR", tempfile.mkdtemp()):
    from aip.services import auth, codec_server

NEW = {"username": "irene.gil", "name": "Irene Gil", "title": "Suscriptora", "profile": "underwriter"}
IRENE = Identity(sub="irene.gil", name="Irene Gil", roles=["underwriter"])
MOVED = {"name": "Ana García", "title": "Tramitadora", "profile": "claims_handler"}


@pytest.fixture
async def logins(store, monkeypatch):  # noqa: F811
    """El Auth Server y la verificación de sesiones reales, sobre la misma base de datos."""

    async def key(_: str):
        return SimpleNamespace(key=auth.KEY.public_key())

    async def session():
        async with store.session() as s:
            yield s

    monkeypatch.setattr(database, "Session", store.session)
    monkeypatch.setattr(identity, "_signing_key", key)
    monkeypatch.setattr(identity.jwt, "decode", _decode(identity.jwt.decode))
    auth.app.dependency_overrides[db] = session
    transport = httpx.ASGITransport(app=auth.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:

        async def login(username: str) -> httpx.Response:
            return await c.post("/login", json={"username": username})

        yield login
    auth.app.dependency_overrides.clear()


def _decode(original):
    return lambda token, key, **kw: original(token, key.key, **kw)


def users_of(store) -> dict[str, User]:  # noqa: F811
    return {u.username: u for u in store.rows(select(User))}


def last_event(store) -> AuditEvent:  # noqa: F811
    return store.rows(select(AuditEvent).order_by(AuditEvent.id))[-1]


def test_every_seeded_user_has_a_profile():
    assert {profile_of(roles) for *_, roles in USERS} == set(PROFILES)


async def test_a_new_user_enters_but_cannot_decide_until_given_a_limit(api, logins):  # noqa: F811
    assert (await logins(IRENE.sub)).status_code == 404
    r = await api.call(SUPERUSER, "POST", "/users", NEW)
    assert r.status_code == 201, r.text
    event = last_event(api.store)
    assert (event.actor, event.event, event.details["user"]) == (SUPERUSER.sub, "USER_CREATED", IRENE.sub)
    assert (await logins(IRENE.sub)).json()["user"]["screens"][0] == "/underwriting"

    api.store.seed(new_case("SOL-1", amount=100))
    refused = await api.call(IRENE, "POST", "/cases/SOL-1/decision", {"action": "APPROVE"})
    assert refused.status_code == 403 and "no tiene autorización" in refused.text
    listed = {u["username"]: u for u in (await api.call(SUPERUSER, "GET", "/users")).json()}
    assert listed[IRENE.sub]["without_limits"] and not listed[ANA.sub]["without_limits"]
    limit = {"limit": 1000, "reason": "Alta"}
    assert (await api.call(ALEX, "PUT", f"/team/{IRENE.sub}/limits/PROPERTY", limit)).status_code == 200
    done = await api.call(IRENE, "POST", "/cases/SOL-1/decision", {"action": "APPROVE"})
    assert done.status_code == 200


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"username": "ana.underwriter"}, 409),
        ({"username": "system"}, 409),  # firma lo que decide el código
        ({"username": "Irene Gil"}, 422),
        ({"username": "BRK-ATLAS"}, 422),
        ({"username": "irene.gil\n"}, 422),
        ({"name": "   "}, 422),
        ({"profile": "broker"}, 422),
    ],
)
async def test_a_bad_user_is_not_created(api, change, code):  # noqa: F811
    r = await api.call(SUPERUSER, "POST", "/users", NEW | change)
    assert r.status_code == code, r.text
    assert len(users_of(api.store)) == len(USERS)
    assert not api.store.rows(select(AuditEvent))


async def test_an_open_session_follows_the_changes(api, logins):  # noqa: F811
    token = (await logins(ANA.sub)).json()["access_token"]
    assert (await identity.verify_token(token)).roles == [Role.UNDERWRITER]
    assert (await api.call(SUPERUSER, "PUT", f"/users/{ANA.sub}", MOVED)).status_code == 200
    assert (await identity.verify_token(token)).roles == [Role.CLAIMS]

    assert (await api.call(SUPERUSER, "DELETE", f"/users/{ANA.sub}")).status_code == 200
    headers = [(b"authorization", f"Bearer {token}".encode()), (b"x-namespace", config.NS_CLAIMS.encode())]
    request = Request({"type": "http", "method": "GET", "headers": headers})
    for check in (identity.authenticated, codec_server._authorize):  # el portal y Temporal UI
        with pytest.raises(HTTPException) as e:
            await check(request)
        assert e.value.status_code == 401
    assert (await logins(ANA.sub)).status_code == 404


async def test_a_broker_session_is_not_a_user(logins):
    token = auth.issue("BRK-ATLAS", "Atlas", ["broker"])
    assert (await identity.verify_token(token)).roles == ["broker"]


async def test_leaving_an_area_removes_its_limits(api):  # noqa: F811
    r = await api.call(SUPERUSER, "PUT", f"/users/{ANA.sub}", MOVED)
    assert r.json()["limits_removed"] == ["LIFE", "PROPERTY"]
    assert last_event(api.store).details["before"] == {
        "title": "Suscriptora Property / Life",
        "profile": "underwriter",
    }
    assert not api.store.rows(select(AuthorityLimit).where(AuthorityLimit.username == ANA.sub))
    promoted = {"name": "Carlos Ruiz", "title": "Suscriptor", "profile": "underwriter"}
    assert "limits_removed" not in (await api.call(SUPERUSER, "PUT", f"/users/{CARLOS.sub}", promoted)).json()
    assert api.store.rows(select(AuthorityLimit).where(AuthorityLimit.username == CARLOS.sub))


@pytest.mark.parametrize("status", ["PENDING_REVIEW", "WAITING_BROKER"])
async def test_nobody_leaves_with_pending_cases(api, status):  # noqa: F811
    api.store.seed(new_case("SOL-1", status=status, assigned_to=ANA.sub))
    for r in (
        await api.call(SUPERUSER, "DELETE", f"/users/{ANA.sub}"),
        await api.call(SUPERUSER, "PUT", f"/users/{ANA.sub}", MOVED),
    ):
        assert r.status_code == 409 and "1 expediente pendiente" in r.text
    assert users_of(api.store)[ANA.sub].deleted_at is None
    renamed = {"name": "Ana G.", "title": "Sénior", "profile": "senior_underwriter"}
    assert (await api.call(SUPERUSER, "PUT", f"/users/{ANA.sub}", renamed)).status_code == 200


async def test_a_deleted_user_gets_nothing_and_keeps_the_name(api, logins):  # noqa: F811
    api.store.seed(new_case("SOL-1"), new_case("SOL-2", status="PENDING_SIGNATURE", assigned_to=ANA.sub))
    assert (await api.call(SUPERUSER, "DELETE", f"/users/{ANA.sub}")).status_code == 200
    assert await assign(api.store, "SOL-1", "PROPERTY", 100) != ANA.sub
    async with api.store.session() as s:
        assert (await staffing.authority_of(s, ANA.sub, "PROPERTY")).limit == 0
        assert (await staffing.person(s, ANA.sub)).name == "Ana García"
    limit = {"limit": 1, "reason": "x"}
    assert (await api.call(ALEX, "PUT", f"/team/{ANA.sub}/limits/LIFE", limit)).status_code == 404
    again = await api.call(SUPERUSER, "POST", "/users", NEW | {"username": ANA.sub})
    assert again.status_code == 409 and "recupérala" in again.text

    assert (await api.call(SUPERUSER, "POST", f"/users/{ANA.sub}/restore")).status_code == 200
    async with api.store.session() as s:
        assert (await staffing.authority_of(s, ANA.sub, "PROPERTY")).limit == 5_000_000
    assert (await logins(ANA.sub)).status_code == 200


async def test_there_is_always_a_superuser(api):  # noqa: F811
    path = f"/users/{SUPERUSER.sub}"
    mine = {"name": "Super", "title": "x", "profile": "finance"}
    assert (await api.call(SUPERUSER, "DELETE", path)).status_code == 403
    assert (await api.call(SUPERUSER, "PUT", path, mine)).status_code == 403
    assert (await api.call(SUPERUSER, "PUT", path, mine | {"profile": "superuser"})).status_code == 200

    other = Identity(sub="otro.super", roles=["superuser"])
    body = NEW | {"username": other.sub, "profile": "superuser"}
    assert (await api.call(SUPERUSER, "POST", "/users", body)).status_code == 201
    assert (await api.call(other, "DELETE", path)).status_code == 200
    # Su petición ya había pasado el control del rol cuando lo borraron.
    late = await api.call(SUPERUSER, "DELETE", f"/users/{other.sub}")
    assert late.status_code == 403 and "Ya no eres superusuario" in late.text
    assert users_of(api.store)[other.sub].deleted_at is None


async def test_the_others_cannot_manage_users(api):  # noqa: F811
    for person in (ANA, CARLOS, LAURA, ALEX):
        assert (await api.call(person, "GET", "/users")).status_code == 403
        assert (await api.call(person, "POST", "/users", NEW)).status_code == 403
