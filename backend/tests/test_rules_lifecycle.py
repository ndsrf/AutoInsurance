"""Versiones de las reglas: redactar, importar, evaluar, aprobar, programar, volver atrás y borrador con IA (ADR 014)."""

import io
import zipfile
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import CARLOS, COMPANY_A, COMPANY_B, MARTA, part
from sqlalchemy import select
from test_model_support import Database, with_rules

from aip import registry
from aip.activities import budget, core
from aip.contracts import Identity
from aip.db import AgentVersion, AuditEvent, AuthorityLimit, Case, GoldenCase, KillSwitch, RuleVersion, User
from aip.evals.runner import agent_config
from aip.llm import manual
from aip.rulebook_files import dump, parse
from aip.security.identity import authenticated
from aip.services.common import db as db_session
from aip.services.gateway import deps
from aip.services.gateway.app import app
from aip.services.rules_evaluation import evaluate, impact

ALEX = Identity(sub="admin.arch", name="Alex", roles=["ai_governance"])
NURIA = Identity(sub="nuria.gov", name="Nuria", roles=["ai_governance"])
ROSA = Identity(sub="rosa.claims", name="Rosa", roles=["claims_handler", "senior_claims"])
PABLO = Identity(sub="pablo.finance", name="Pablo", roles=["finance", "senior_finance"])
LUCIA = Identity(sub="lucia.vida", name="Lucía", roles=["underwriter", "senior_underwriter"])
ANA = Identity(sub="ana.underwriter", name="Ana", roles=["underwriter"])
SUPER = Identity(sub="super.lectura", name="Super", roles=["superuser"])
AGENTS = {a["agent_id"]: agent_config(a["agent_id"], {}) for a in registry.AGENTS}


def content(**sections) -> dict:
    """El paquete A con otras condiciones: `property={"franquicia": 200}`."""
    raw = COMPANY_A.model_dump(mode="json")
    for name, terms in sections.items():
        part(raw, name)["condiciones"] |= terms
    return raw


class Api:
    def __init__(self, http: httpx.AsyncClient, db: Database) -> None:
        self.http, self.db = http, db

    async def call(self, who: Identity, method: str, path: str, code: int = 200, **kw):
        app.dependency_overrides[authenticated] = lambda: who
        r = await self.http.request(method, f"/rules{path}", **kw)
        assert r.status_code == code, r.text
        return r.json() if "json" in r.headers["content-type"] else r

    async def draft(self, who: Identity = CARLOS, **sections) -> str:
        return (await self.call(who, "POST", "/drafts", 201, json={"content": content(**sections)}))[
            "version"
        ]

    async def ready(self, who: Identity = CARLOS, **sections) -> str:
        version = await self.draft(who, **sections)
        found = await self.call(who, "POST", f"/versions/{version}/evaluate")
        assert found["evaluation"]["passed"], found["evaluation"]
        return version

    async def approve(self, who: Identity, version: str, code: int = 200, **body):
        return await self.call(who, "POST", f"/versions/{version}/approve", code, json=body)

    async def statuses(self) -> dict[str, str]:
        found = await self.call(ALEX, "GET", "")
        return {v["version"]: v["status"] for v in found["versions"]}

    def events(self) -> list[str]:
        return [e.event for e in self.db.rows(select(AuditEvent).order_by(AuditEvent.id))]


@pytest.fixture
async def api(monkeypatch):
    db = Database()
    with_rules(db, COMPANY_A)
    for a in registry.AGENTS:
        db.seed(
            KillSwitch(agent_id=a["agent_id"], label=a["label"], engaged=False),
            AgentVersion(
                agent_id=a["agent_id"], version="v1", number=1, status="active", provider=registry.MODEL[0],
                model=registry.MODEL[1], prompt_version=a["prompt_version"], created_by="seed",
                prompt_template=a["prompt_template"], tool_allowlist=a["tool_allowlist"], thresholds=a["thresholds"],
            ),
        )  # fmt: skip
    limits = {"carlos.qa": {"PROPERTY": 1e7}, "marta.senior": {"PROPERTY": 1e7}, "lucia.vida": {"LIFE": 1e6}}
    limits |= {"rosa.claims": {"CLAIM": 1e5}, "pablo.finance": {"PAYOUT": 1e5, "PREMIUM": 0}}
    for who in (CARLOS, MARTA, LUCIA, ROSA, PABLO, ALEX, NURIA):
        db.seed(User(username=who.sub, name=who.name, title="", roles=who.roles))
        for area, amount in limits.get(who.sub, {}).items():
            db.seed(AuthorityLimit(username=who.sub, area=area, amount=amount, changed_by="seed"))
    monkeypatch.setattr(core, "Session", db.session)
    monkeypatch.setattr(budget, "Session", db.session)

    async def store_trace(key_id, record):
        return f"{key_id}/traza", "0"

    monkeypatch.setattr(deps, "store_trace", store_trace)

    async def session():
        async with db.session() as s:
            yield s

    app.dependency_overrides[db_session] = session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield Api(c, db)
    app.dependency_overrides.clear()


# --- Consulta y permisos --------------------------------------------------------------------------
async def test_the_screen_says_what_each_section_can_use(api):
    found = await api.call(ALEX, "GET", "")
    assert (found["company"]["id"], found["active"]) == ("compania-a", "v1")
    sections = {s["key"]: s for s in found["sections"]}
    assert sections["property"]["approver"] == "senior_underwriter"
    assert sections["siniestros"]["approver"] == "senior_claims"
    assert sections["pagos"]["approver"] == sections["primas"]["approver"] == "senior_finance"
    assert "rechazar" not in sections["siniestros"]["actions"]
    assert {"actividad", "prima"} <= {f["name"] for f in sections["property"]["facts"]}
    assert (await api.call(SUPER, "GET", "/versions/v1"))["content"] == COMPANY_A.model_dump(mode="json")
    await api.call(ANA, "GET", "", 403)
    for who in (ANA, SUPER):
        await api.call(who, "POST", "/drafts", 403, json={"content": content()})


async def test_invalid_rules_are_explained_and_not_saved(api):
    bad = content(property={"franquicia": -1})
    assert "franquicia" in str(
        (await api.call(CARLOS, "POST", "/drafts", 422, json={"content": bad}))["detail"]
    )
    await api.call(CARLOS, "POST", "/try", 422, json={"content": bad})
    same = await api.call(CARLOS, "POST", "/drafts", 409, json={"content": content()})
    assert "No cambia nada" in same["detail"]
    assert await api.statuses() == {"v1": "active"}


async def test_a_draft_can_be_tried_before_saving_it(api):
    raw = content()
    part(raw, "property")["prima"]["prima_minima"] = 5000
    found = await api.call(CARLOS, "POST", "/try", json={"content": raw})
    failed = [c["id"] for c in found["own"] if not c["ok"]]
    assert "oficina-normal" in failed and await api.statuses() == {"v1": "active"}


# --- Aprobar ----------------------------------------------------------------------------------------
async def test_a_version_needs_its_evaluation_and_another_person(api):
    v = await api.draft(property={"franquicia": 200})
    assert "evalúa" in (await api.approve(MARTA, v, 409))["detail"]
    await api.call(CARLOS, "POST", f"/versions/{v}/evaluate")
    assert "4 ojos" in (await api.approve(CARLOS, v, 409))["detail"]
    done = await api.approve(MARTA, v)
    assert done["status"] == "active" and done["responsibles"]["property"] == MARTA.sub
    # Lo que no cambia sigue siendo de quien lo aprobó en su día.
    assert done["responsibles"]["life"] == "lucia.vida"
    assert await api.statuses() == {"v2": "active", "v1": "retired"}
    assert api.events() == ["RULES_DRAFT", "RULES_EVALUATED", "RULES_ACTIVE"]
    for path, body in (("approve", {}), ("evaluate", None)):
        await api.call(MARTA, "POST", f"/versions/{v}/{path}", 409, json=body)
    body = {"content": content(property={"franquicia": 300})}
    assert "no se edita" in (await api.call(CARLOS, "PUT", f"/versions/{v}", 409, json=body))["detail"]


async def test_only_whoever_answers_for_a_section_approves_it(api):
    v = await api.ready(property={"franquicia": 200})
    for who in (NURIA, LUCIA):  # Gobierno IA no pone precios, y Lucía no tiene límite en Property
        assert "Property" in (await api.approve(who, v, 403))["detail"]
    money = await api.ready(CARLOS, pagos={"tope_diario": 40_000})
    for who in (MARTA, ROSA, NURIA):
        assert "Pagos" in (await api.approve(who, money, 403))["detail"]
    assert (await api.approve(PABLO, money))["responsibles"]["pagos"] == PABLO.sub
    claims = await api.ready(PABLO, siniestros={"automatico_hasta": 2_990}, pagos={"tope_diario": 40_000})
    assert (await api.approve(ROSA, claims))["responsibles"]["siniestros"] == ROSA.sub
    premiums = await api.ready(
        CARLOS,
        primas={"tolerancia": 2},
        siniestros={"automatico_hasta": 2_990},
        pagos={"tope_diario": 40_000},
    )
    await api.approve(PABLO, premiums, 403)  # tiene el rol, pero límite 0 en primas


async def test_a_change_in_several_sections_needs_every_approval(api):
    v = await api.ready(
        ALEX, property={"franquicia": 200}, life={"franquicia": 10}, pagos={"tope_diario": 40_000}
    )
    first = await api.approve(MARTA, v)
    assert (first["status"], first["needs"]) == ("draft", ["life", "pagos"])
    await api.approve(LUCIA, v)
    await api.approve(ALEX, v, 409)
    done = await api.approve(PABLO, v)
    assert done["status"] == "active"
    assert [done["responsibles"][s] for s in ("property", "life", "pagos", "primas")] == [
        MARTA.sub, LUCIA.sub, PABLO.sub, "pablo.finance",
    ]  # fmt: skip


async def test_editing_a_draft_voids_what_was_done_and_makes_you_its_author(api):
    v = await api.ready(ALEX, property={"franquicia": 200}, pagos={"tope_diario": 40_000})
    await api.approve(MARTA, v)
    body = {"content": content(property={"franquicia": 250}, pagos={"tope_diario": 40_000})}
    edited = await api.call(PABLO, "PUT", f"/versions/{v}", json=body)
    assert (edited["evaluation"], edited["approvals"]) == (None, [])
    await api.call(ALEX, "POST", f"/versions/{v}/evaluate")
    await api.approve(MARTA, v)
    assert "4 ojos" in (await api.approve(PABLO, v, 409))["detail"]


async def test_an_evaluation_against_an_old_version_does_not_count(api):
    one, two = await api.ready(property={"franquicia": 200}), await api.ready(property={"franquicia": 300})
    await api.approve(MARTA, one)
    assert "evalúalo de nuevo" in (await api.approve(MARTA, two, 409))["detail"]


async def test_a_case_saved_after_evaluating_blocks_the_approval(api):
    v = await api.ready(property={"franquicia": 200})
    api.db.seed(
        GoldenCase(
            agent="property-uw-agent", kind="PROPERTY", title="x", pages=["x"], saved_by="x", fingerprint="1",
            expected={"route": "HUMAN_REVIEW", "fields": {}}, enrichment={},
        )
    )  # fmt: skip
    assert "casos guardados después" in (await api.approve(MARTA, v, 409))["detail"]


# --- Fecha y vuelta atrás -------------------------------------------------------------------------------
async def test_a_version_can_be_scheduled_and_cancelled(api):
    v, other = await api.ready(property={"franquicia": 200}), await api.ready(property={"franquicia": 300})
    past, soon = (datetime.now(UTC) + timedelta(days=d) for d in (-1, 1))
    await api.approve(MARTA, v, 422, effective_at=past.isoformat())
    done = await api.approve(MARTA, v, effective_at=soon.isoformat())
    assert done["status"] == "scheduled" and (await api.statuses())["v1"] == "active"
    assert "ya está programada" in (await api.approve(MARTA, other, 409))["detail"]
    reason = {"reason": "Se retrasa"}
    await api.call(LUCIA, "POST", f"/versions/{v}/cancel", 403, json=reason)
    back = await api.call(CARLOS, "POST", f"/versions/{v}/cancel", json=reason)
    assert (back["status"], back["approvals"]) == ("draft", [])
    await api.approve(MARTA, other)
    await api.call(CARLOS, "POST", f"/versions/{other}/cancel", 409, json=reason)


async def test_a_scheduled_version_comes_into_force_on_its_own(api, monkeypatch):
    from aip.services.gateway import rules

    v = await api.ready(property={"franquicia": 200})
    soon = datetime.now(UTC) + timedelta(hours=1)
    await api.approve(MARTA, v, effective_at=soon.isoformat())
    monkeypatch.setattr(rules, "_now", lambda: soon + timedelta(seconds=1))
    assert await api.statuses() == {"v2": "active", "v1": "retired"}


async def test_everyone_approves_the_same_date(api):
    v = await api.ready(ALEX, property={"franquicia": 200}, pagos={"tope_diario": 40_000})
    day, other = ((datetime.now(UTC) + timedelta(days=d)).isoformat() for d in (1, 2))
    await api.approve(MARTA, v, effective_at=day)
    assert "Ya se aprobó para" in (await api.approve(PABLO, v, 409, effective_at=other))["detail"]
    done = await api.approve(PABLO, v)
    assert done["status"] == "scheduled" and done["effective_at"][:16] == day[:16]


async def test_going_back_is_a_new_version_with_the_old_content(api):
    v = await api.ready(property={"franquicia": 200})
    await api.approve(MARTA, v)
    back = await api.call(
        CARLOS, "POST", "/versions/v1/restore", 201, json={"notes": "Error en la franquicia"}
    )
    assert (back["version"], back["origin"]) == ("v3", {"type": "vuelta", "of": "v1"})
    assert back["content"] == COMPANY_A.model_dump(mode="json")
    await api.call(CARLOS, "POST", "/versions/v3/evaluate")
    await api.approve(MARTA, "v3")
    assert await api.statuses() == {"v3": "active", "v2": "retired", "v1": "retired"}


async def test_two_versions_can_be_compared(api):
    v = await api.draft(property={"franquicia": 200})
    found = await api.call(ALEX, "GET", f"/compare?a=v1&b={v}")
    assert found["differences"] == [
        {"section": "property", "path": "condiciones › franquicia", "before": "150", "after": "200"}
    ]


# --- Ficheros ---------------------------------------------------------------------------------------------
async def test_the_company_can_take_its_rules_and_bring_them_back(api):
    r = await api.call(ALEX, "GET", "/versions/v1/export")
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        texts = {n.removeprefix("compania-a-v1/"): z.read(n).decode() for n in z.namelist()}
    assert parse(texts) == COMPANY_A
    texts["ramos/property/condiciones.yaml"] = texts["ramos/property/condiciones.yaml"].replace("150", "175")
    loose = [("file", (f"mis-reglas/{n}", t.encode())) for n, t in texts.items()]
    found = await api.call(CARLOS, "POST", "/import", 201, files=loose)
    assert found["changed"] == ["property"] and found["origin"]["type"] == "ficheros"
    assert part(found["content"], "property")["condiciones"]["franquicia"] == 175


async def test_the_files_of_another_company_are_not_mixed_up(api):
    theirs = [("file", (n, t.encode())) for n, t in dump(COMPANY_B).items()]
    assert (await api.call(CARLOS, "POST", "/check", files=theirs))["ok"]
    r = await api.call(CARLOS, "POST", "/import", 409, files=theirs)
    assert "«compania-b»" in r["detail"] and "«compania-a»" in r["detail"]
    broken = [("file", ("reglas.zip", b"PK nada"))]
    await api.call(CARLOS, "POST", "/import", 422, files=broken)


async def test_a_zip_that_grows_too_much_is_rejected_before_reading_it(api):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("a/paquete.yaml", "a" * 20_000_000)
    await api.call(CARLOS, "POST", "/import", 413, files=[("file", ("bomba.zip", out.getvalue()))])


# --- Evaluación ------------------------------------------------------------------------------------------
async def report(draft: dict, saved=(), recent=()) -> dict:
    from aip.rulebook_files import check

    return await evaluate(
        RuleVersion(version="v1"), COMPANY_A, check(draft), AGENTS, list(saved), list(recent)
    )


async def test_the_evaluation_shows_the_price_change():
    raw = content()
    rates = part(raw, "property")["prima"]["pasos"][0]["valores"]
    next(r for r in rates if r["es"] == "oficina")["vale"] = 0.99
    found = await report(raw)
    office = next(d for d in found["documents"] if d["id"] == "G01")
    assert office["premium_after"] == pytest.approx(office["premium_before"] * 1.1, abs=0.02)
    # Los casos de la Compañía dicen el precio exacto: hay que actualizarlos a la vez.
    assert not found["passed"] and "oficina-normal" in [c["id"] for c in found["own"] if not c["ok"]]


async def test_the_evaluation_blocks_rules_that_approve_too_much():
    raw = content(property={"automatico_hasta": 9_000_000})
    part(raw, "property")["criterios"] = []
    part(raw, "property")["pruebas"]["casos"] = part(raw, "property")["pruebas"]["casos"][:1]
    found = await report(raw)
    assert not found["passed"] and found["unsafe_approvals"]


async def test_rules_without_cases_are_not_approved():
    raw = content(primas={"tolerancia": 2})
    raw["primas"]["pruebas"]["casos"] = []
    found = await report(raw)
    assert not found["passed"] and found["untried"] == ["Primas"]


def paid(case_id: str, amount: float) -> Case:
    data = {"payout": {"fraud_level": "GREEN", "claim_approved_by": "motor-de-reglas"}}
    return Case(id=case_id, kind="PAYOUT", amount=amount, data=data, closed_at=None)


def test_the_impact_says_which_cases_would_change():
    from aip.rulebook_files import check

    draft = check(content(pagos={"automatico_hasta": 400}))
    broken = Case(id="CLM-9", kind="CLAIM", amount=1, data={})
    found = impact(COMPANY_A, draft, [paid("PAG-1", 500), paid("PAG-2", 300), broken], {})
    assert [(c["id"], c["before"], c["after"]) for c in found["changed"]] == [
        ("PAG-1", "AUTO_APPROVE", "HUMAN_REVIEW")
    ]
    assert (found["skipped"], found["kinds"][0]["seen"], found["kinds"][0]["changed"]) == (1, 2, 1)


# --- Borrador con IA ------------------------------------------------------------------------------------------
MANUAL = """1. Multirriesgo Property

No se aseguran actividades de casinos y discotecas. Los hoteles llevan una tasa del 1,75 por mil.
La franquicia general es de 180 euros.

2. Vida

Los mayores de 60 años pasan siempre por un suscriptor.
"""


async def proposals(api, text: str = MANUAL, code: int = 200) -> dict:
    return await api.call(CARLOS, "POST", "/proposals", code, files={"file": ("manual.md", text.encode())})


async def test_the_ai_proposes_rules_with_their_quote_and_saves_nothing(api):
    found = await proposals(api)
    assert [(p["section"], p["part"]) for p in found["proposals"]] == [
        ("property", "criterio"), ("property", "valor"), ("property", "condicion"), ("life", "criterio"),
    ]  # fmt: skip
    assert all(p["quote"] in " ".join(MANUAL.split()) and not p["invalid"] for p in found["proposals"])
    assert await api.statuses() == {"v1": "active"}


async def test_the_chosen_proposals_become_a_draft_like_any_other(api):
    found = await proposals(api)
    chosen = {"file": "manual.md", "base": found["base"], "proposals": found["proposals"][:3]}
    draft = await api.call(CARLOS, "POST", "/proposals/draft", 201, json=chosen)
    assert (draft["status"], draft["origin"]["type"], draft["changed"]) == ("draft", "manual", ["property"])
    now = part(draft["content"], "property")
    assert now["condiciones"]["franquicia"] == 180
    assert {"es": "hotel", "vale": 1.75} in now["prima"]["pasos"][0]["valores"]
    assert now["criterios"][-1]["si"][0]["valor"] == ["casinos", "discotecas"]
    assert "evalúa" in (await api.approve(MARTA, draft["version"], 409))["detail"]


async def test_the_ai_can_be_stopped(api):
    async with api.db.session() as s:
        (await s.get(KillSwitch, registry.RULES_WRITER)).engaged = True
        await s.commit()
    assert "Kill Switch" in (await proposals(api, code=409))["detail"]


async def test_a_proposal_without_support_is_discarded_or_flagged(monkeypatch):
    def item(
        content: str, quote: str, part: str = "condicion", page: int = 1, section: str = "property"
    ) -> dict:
        return {"section": section, "part": part, "content": content, "page": page, "quote": quote}

    page = "La franquicia es de 180 euros. Recargo del 15 % en madera. Más de tres siniestros, revisar."
    answers = [
        item("{franquicia: 180}", "La franquicia es de 180 euros"),
        item("{franquicia: 200}", "La franquicia es de 200 euros"),  # cita inventada
        item("{franquicia: 250}", "La franquicia es de 180 euros"),  # cifra que no está en la cita
        item("{paso: Cubierta, es: madera, vale: 1.15}", "Recargo del 15 % en madera", "valor"),
        item("{paso: Color, es: rojo, vale: 1.15}", "Recargo del 15 % en madera", "valor"),
        item("{max: 3}", "Más de tres siniestros", page=2),
        item("- [no, es, un, objeto]", "Más de tres siniestros"),
        item("{automatico_hasta: 180}", "La franquicia es de 180 euros", section="inventada"),
    ]
    fake = manual.Step(manual.RULES_SCHEMA, lambda kind, pages: {"proposals": answers})
    monkeypatch.setattr(manual, "WRITE", fake)
    found = await manual.propose(agent_config(registry.RULES_WRITER, {}), [page], COMPANY_A)
    assert found.discarded == 4
    assert [(p.doubts, bool(p.invalid)) for p in found.proposals] == [
        ([], False), (["250 no aparece en la cita"], False), ([], False), ([], True),
    ]  # fmt: skip
