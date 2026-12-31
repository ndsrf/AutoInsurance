"""Casos guardados desde un Expediente: anonimización, evaluación y permisos."""

import random
from types import SimpleNamespace

import httpx
import pytest
from conftest import ANA, CARLOS, COMPANY_A, part
from test_model_support import Database

from aip import registry, rulebook_store, staffing
from aip.contracts import Authority, Identity
from aip.db import GoldenCase, RuleVersion
from aip.documents.anonymize import anonymize, printed
from aip.documents.reader import read_pages
from aip.documents.variants import render
from aip.evals.runner import agent_config, run_case, run_evals
from aip.llm.client import extract
from aip.llm.schemas import SPECS
from aip.rulebook_files import check
from aip.samples import SCENARIOS
from aip.security.identity import authenticated
from aip.services import evaluation
from aip.services.gateway import golden
from aip.services.gateway.app import app
from aip.services.rules_evaluation import evaluate

ALEX = Identity(sub="admin.arch", name="Alex", roles=["ai_governance"])
AGENTS = {"PROPERTY": "property-uw-agent", "LIFE": "life-uw-agent"}
AGENTS_NOW = {a["agent_id"]: agent_config(a["agent_id"], {}) for a in registry.AGENTS}
LIFE = {"tomador": "Lucía Vega Marín", "nif": "23456789D"}


def data_of(scenario: str, **over) -> dict:
    return SCENARIOS[scenario].build(random.Random(scenario)) | over


def critical(kind: str, data: dict) -> dict:
    return {s.name: data[s.name] for s in SPECS[kind] if s.critical and data.get(s.name) is not None}


def saved(scenario: str, route: str, layout: str = "standard", **over) -> dict:
    """Un caso guardado como lo hace el gateway, sin base de datos."""
    kind = SCENARIOS[scenario].kind
    data = data_of(scenario, **over)
    pages = [p.text for p in read_pages(render(layout, kind, data))]
    values = critical(kind, data)
    if data.get("roof_text"):
        values["cubierta"] = "panel sándwich de poliuretano"
    anon = anonymize(kind, pages, "Caso raro", data, values, known=["Atlas Correduría"])
    types = {s.name: s.type for s in SPECS[kind]}
    case = {
        "id": "S1",
        "agent": AGENTS[kind],
        "kind": kind,
        "title": anon.title,
        "pages": anon.pages,
        "expected": {
            "route": route,
            "fields": {k: printed(anon.pages, v, types[k]) for k, v in anon.values.items()},
        },
    }
    if kind == "PROPERTY":
        case["enrichment"] = {
            "geo": evaluation.geo(data["direccion"]),
            "building": evaluation.building(data["direccion"]),
            "losses": evaluation.losses(data["nif"]),
        }
    return case


def life_text(prose: str, **over) -> str:
    pages = [f"Tomador: {LIFE['tomador']}\nNIF/CIF: {LIFE['nif']}", f"Cuestionario de salud\n{prose}"]
    return "\n".join(anonymize("LIFE", pages, "", LIFE, {}, **over).pages)


# --- Anonimización ----------------------------------------------------------------
@pytest.mark.parametrize("layout", ["standard", "changed", "table", "scanned"])
@pytest.mark.parametrize("scenario", ["property_auto", "property_low_confidence", "life_auto", "life_review"])
async def test_an_anonymous_case_is_read_like_the_original(scenario, layout):
    kind = SCENARIOS[scenario].kind
    data = data_of(scenario)
    case = saved(scenario, "HUMAN_REVIEW", layout)
    text = "\n".join(case["pages"])
    assert "Ficticio" in text
    for secret in (
        data["tomador"],
        data["nif"],
        "600 123 456",
        "cliente.example",
        "Atlas",
        "Málaga" if kind == "PROPERTY" else data["tomador"].split()[1],
    ):
        assert secret.casefold() not in text.casefold(), secret
    if kind == "PROPERTY":
        assert data["direccion"].split(",")[0] not in text
    cfg = agent_config(AGENTS[kind], {})
    before, _ = await extract(cfg, kind, [p.text for p in read_pages(render(layout, kind, data))])
    after, _ = await extract(cfg, kind, case["pages"])
    for spec in SPECS[kind]:
        a, b = before.fields[spec.name], after.fields[spec.name]
        assert (a.verified, a.confidence) == (b.verified, b.confidence), spec.name
        if spec.name not in ("tomador", "nif", "direccion", "efecto"):
            assert a.value == b.value


@pytest.mark.parametrize(
    ("prose", "secret"),
    [
        ("La señora Vega fue operada.", "Vega"),
        ("LUCÍA VEGA MARÍN no fuma.", "VEGA"),
        ("Lucía Vega\nMarín no fuma.", "Marín"),
        ("NIF 23.456.789-D del cliente.", "456"),
        ("nif 23456789 d", "23456789"),
        ("Su marido, Pedro Ruiz de la Torre, también fuma.", "Pedro Ruiz de la Torre"),
        ("Su marido, Pedro, también fuma.", "Pedro"),
        ("Tratada por el Dr. Salvatierra desde entonces.", "Salvatierra"),
        ("Operada en el Hospital Clínico San Carlos de Madrid.", "San Carlos"),
        ("Operada el 12/03/2021 y el 4 de mayo de 2022.", "12/03"),
        ("Operada el 12/03/2021 y el 4 de mayo de 2022.", "mayo"),
        ("Vive en la calle Mayor, 14, 28013 Madrid.", "Mayor"),
        ("Vive en la calle Mayor, 14, 28013 Madrid.", "28013"),
        ("Llame al 91 123 45 67 o al +34 600-123-456.", "123"),
        ("Escriba a lucia.vega@correo.example.", "lucia"),
        ("Escriba a lucia Q clinicavega.es.", "clinicavega"),
        ("Tarjeta sanitaria ABCD123456789012.", "123456789012"),
        ("Póliza anterior POL-2026-1005.", "1005"),
        ("IBAN ES91 2100 0418 4502 0005 1332.", "2100"),
        ("Más datos en www.luciavega.example/salud", "luciavega"),
    ],
)
def test_free_text_does_not_identify_anyone(prose, secret):
    assert secret not in life_text(prose)


def test_what_describes_the_risk_is_kept():
    prose = "Hipertensión en tratamiento desde 2015. Capital: 4200000 EUR, antes 180.000,00 EUR. IMC 23,4."
    assert prose in life_text(prose)


def test_a_doubtful_word_is_reported_and_a_person_can_hide_it():
    prose = "Juan padece asma."
    anon = anonymize("LIFE", [prose], "", LIFE, {})
    assert "Juan" in anon.doubts and "Juan" in anon.pages[0]
    assert anonymize("LIFE", [prose], "", LIFE, {}, hide=["juan"]).pages == ["[oculto] padece asma."]


def test_title_and_expected_values_are_anonymised_too():
    correct = {**LIFE, "antecedentes": "Asma, tratada por el Dr. Salvatierra", "edad": 36}
    anon = anonymize("LIFE", [""], "Lucía Vega Marín no declara el asma", {}, correct)
    assert anon.title == "Titular Ficticio no declara el asma"
    assert anon.values == {
        "tomador": "Titular Ficticio",
        "nif": "00000000T",
        "antecedentes": "Asma, tratada por el Dr. [nombre]",
        "edad": 36,
    }


def test_an_expected_value_must_be_in_the_document():
    pages = ["Material de cubierta: Hormigón\nSuma asegurada: 850.000,00 EUR"]
    assert printed(pages, "hormigón", "text") == "Hormigón"
    assert printed(pages, "Madera", "text") is None
    assert printed(pages, 850000.0, "money") == 850000.0
    assert printed(pages, 85000.0, "money") is None


# --- Evaluación -------------------------------------------------------------------
async def test_saved_cases_add_to_the_ones_in_the_code():
    alone = await run_evals()
    report = await run_evals(
        saved=[saved("property_low_confidence", "HUMAN_REVIEW"), saved("life_auto", "AUTO_APPROVE")]
    )
    assert report["passed"] and report["cases"] == alone["cases"] + 2
    assert report["saved"] == ["S1", "S1"]


async def test_a_saved_case_blocks_a_draft_that_approves_it():
    case = saved("property_auto", "HUMAN_REVIEW")
    report = await run_evals(saved=[case])
    assert not report["passed"] and report["unsafe_approvals"] == ["S1"]
    rules = await evaluate(RuleVersion(version="v1"), COMPANY_A, COMPANY_A, AGENTS_NOW, [case], [])
    assert not rules["passed"] and rules["unsafe_approvals"] == ["S1"]


async def test_saved_cases_do_not_hide_a_failure_of_the_ones_in_the_code():
    raw = COMPANY_A.model_dump(mode="json")
    for section in ("property", "life"):
        part(raw, section)["condiciones"]["automatico_hasta"] = 1
    easy = [saved("property_reject", "AUTO_REJECT") for _ in range(40)]
    report = await run_evals(saved=easy, package=check(raw))
    assert report["route_accuracy"] >= 0.9 and not report["unsafe_approvals"]
    assert not report["passed"]


async def test_more_cases_of_a_line_do_not_hide_a_failure_of_the_others():
    """Un caso de Ciber mal son 21 aciertos de 22, pero solo 6 de los 7 suyos."""
    raw = COMPANY_A.model_dump(mode="json")
    raw["ramos"][0]["criterios"] = [r for r in raw["ramos"][0]["criterios"] if r["id"] != "sector-excluido"]
    report = await run_evals(package=check(raw))
    assert report["route_accuracy"] >= 0.95 and not report["unsafe_approvals"]
    assert not report["passed"]


async def test_asking_for_what_a_saved_case_already_says_blocks():
    case = saved("life_auto", "HUMAN_REVIEW")
    silent = [p.replace("Fumador: No", "") for p in case["pages"]]
    assert silent != case["pages"]
    values = {k: v for k, v in case["expected"]["fields"].items() if k != "fumador"}
    # Nadie ha dicho que el dato esté: pedirlo es lo correcto.
    unknown = case | {"pages": silent, "expected": {"route": "HUMAN_REVIEW", "fields": values}}
    report = await run_evals(saved=[unknown])
    assert report["passed"] and report["needless_requests"] == []
    # La persona dice que está y el agente no lo encuentra.
    report = await run_evals(saved=[case | {"pages": silent}])
    assert not report["passed"] and report["needless_requests"] == ["S1"]


async def test_a_saved_case_without_rating_data_is_not_priced():
    case = saved("life_auto", "HUMAN_REVIEW")
    case["pages"] = [p.replace("Fumador: No", "") for p in case["pages"]]
    report = await evaluate(RuleVersion(version="v1"), COMPANY_A, COMPANY_A, AGENTS_NOW, [case], [])
    mine = next(d for d in report["documents"] if d["id"] == "S1")
    assert report["passed"] and mine["premium_before"] is mine["premium_after"] is None


async def test_the_decision_uses_the_checks_of_the_real_address():
    case = saved("property_auto", "AUTO_APPROVE")
    cfg = agent_config(case["agent"], {})
    assert (await run_case(case, cfg, COMPANY_A))["ok"]
    del case["enrichment"]
    assert (await run_case(case, cfg, COMPANY_A))["got"] == "HUMAN_REVIEW"


# --- API --------------------------------------------------------------------------
class FakeDb:
    """Lo justo para el router: un Expediente y los casos guardados."""

    def __init__(self) -> None:
        self.data = data_of("property_low_confidence")
        fields = {k: {"value": v} for k, v in self.data.items() if k in {s.name for s in SPECS["PROPERTY"]}}
        self.case = SimpleNamespace(
            id="SOL-1",
            kind="PROPERTY",
            broker_id="BRK-ATLAS",
            amount=None,
            document={},
            rules_version="v1",
            data={"extraction": {"fields": fields}},
        )
        self.rules = SimpleNamespace(digest=COMPANY_A.digest(), content=COMPANY_A.model_dump(mode="json"))
        self.added: list = []

    async def get(self, table, key, **_):
        if table.__name__ == "Case":
            return self.case
        if table is RuleVersion:
            return self.rules
        return SimpleNamespace(name="Atlas Correduría", email_domain="atlas-correduria.example")

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        pass

    async def refresh(self, row):
        row.id = 7


@pytest.fixture
async def api(monkeypatch):
    from aip.services.common import db

    s = FakeDb()

    async def document(case, source=0):
        return render("standard", "PROPERTY", s.data)

    async def internal(method, url, params):
        name = url.rsplit("/", 1)[1]
        return getattr(evaluation, name)(*params.values())

    async def config(agent):
        return agent_config(agent, {})

    async def authority(s, sub, area):
        return Authority(sub=sub, name=sub, limit=api_limits.get(area, 0))

    api_limits = {"PROPERTY": 1e7}
    monkeypatch.setattr(staffing, "authority_of", authority)

    monkeypatch.setattr(golden, "document_of", document)
    monkeypatch.setattr(golden, "http", internal)

    async def ask(tool, values):
        return evaluation.building(*values) | {"label": tool.nombre}

    monkeypatch.setattr(golden.tools, "ask", ask)
    monkeypatch.setattr(golden, "active_agent_config", config)

    async def active(_):
        return s.rules

    monkeypatch.setattr(rulebook_store, "active", active)
    app.dependency_overrides[db] = lambda: s
    app.dependency_overrides[authenticated] = lambda: CARLOS
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        c.db = s
        yield c
    app.dependency_overrides.clear()


def proposal(db: FakeDb, **over) -> dict:
    fields = {k: str(v) for k, v in critical("PROPERTY", db.data).items()}
    fields["cubierta"] = "panel sándwich de poliuretano"
    return {"title": "Cubierta dudosa en Málaga", "route": "HUMAN_REVIEW", "fields": fields} | over


async def test_only_what_the_person_reviewed_is_saved(api):
    path = "/qa/cases/SOL-1/golden"
    r = await api.post(f"{path}/preview", json=proposal(api.db))
    assert r.status_code == 200, r.text
    shown = r.json()
    assert shown["today"]["ok"] and api.db.added == []
    other = proposal(api.db, hide=["almacén"])
    assert (await api.post(path, json=other | {"seen": shown["seen"]})).status_code == 409
    r = await api.post(path, json=proposal(api.db) | {"seen": shown["seen"]})
    assert r.status_code == 201 and r.json()["id"] == "S7"
    row, event = api.db.added
    assert row.pages == shown["case"]["pages"]
    stored = str({c.key: getattr(row, c.key) for c in row.__table__.columns})
    for secret in (api.db.data["tomador"], api.db.data["nif"], "SOL-1", "Lumière", "Málaga"):
        assert secret not in stored
    assert event.event == "GOLDEN_CASE_SAVED" and event.details == {}


def right_type(**over) -> dict:
    return {"title": "Solicitud con otro formato", "label": "PROPERTY"} | over


async def test_a_right_type_is_saved_only_after_a_person_reads_the_text(api):
    path = "/qa/cases/SOL-1/golden-type"
    shown = (await api.post(f"{path}/preview", json=right_type())).json()
    assert shown["today"]["ok"] and api.db.added == []
    assert (
        await api.post(path, json=right_type(label="REPORT") | {"seen": shown["seen"]})
    ).status_code == 409
    r = await api.post(path, json=right_type() | {"seen": shown["seen"]})
    assert r.status_code == 201, r.text
    row, event = api.db.added
    assert (row.agent, row.kind, row.expected) == (
        registry.CLASSIFICATION,
        "PROPERTY",
        {"label": "PROPERTY"},
    )
    for secret in (api.db.data["tomador"], api.db.data["nif"], "SOL-1", "Lumière", "Málaga"):
        assert secret not in str(row.pages)
    assert event.event == "GOLDEN_CASE_SAVED" and event.details == {}


async def test_a_wrong_answer_of_the_ai_is_shown_before_saving(api):
    shown = (await api.post("/qa/cases/SOL-1/golden-type/preview", json=right_type(label="REPORT"))).json()
    assert not shown["today"]["ok"] and shown["today"]["got"] == "PROPERTY"


async def test_a_document_can_be_of_a_configurable_line(api):
    path = "/qa/cases/SOL-1/golden-type/preview"
    r = await api.post(path, json=right_type(label="CIBER"))
    assert r.status_code == 200 and not r.json()["today"]["ok"], r.text
    r = await api.post(path, json=right_type(label="DRONES"))
    assert r.status_code == 422 and "CIBER" in r.json()["detail"]


async def test_an_invented_type_is_not_saved(api):
    r = await api.post("/qa/cases/SOL-1/golden-type/preview", json=right_type(label="UNKNOWN"))
    assert r.status_code == 422 and "Tipo desconocido" in r.json()["detail"]


async def test_right_types_are_only_for_the_classification():
    db = Database()
    common = {"title": "x", "pages": ["x"], "saved_by": "x"}
    db.seed(
        GoldenCase(agent=AGENTS["LIFE"], kind="LIFE", expected={"route": "x"}, fingerprint="1", **common),
        GoldenCase(
            agent=registry.CLASSIFICATION, kind="LIFE", expected={"label": "LIFE"}, fingerprint="2", **common
        ),
    )
    async with db.session() as s:
        ids = {
            agent: [c["id"] for c in await golden.saved_cases(s, agent)]
            for agent in (registry.INGESTION, AGENTS["LIFE"], registry.CLASSIFICATION)
        }
    assert ids == {registry.INGESTION: ["S1"], AGENTS["LIFE"]: ["S1"], registry.CLASSIFICATION: ["S2"]}


async def test_a_wrong_expected_value_is_not_accepted(api):
    body = proposal(api.db)
    body["fields"]["cubierta"] = "Madera"
    r = await api.post("/qa/cases/SOL-1/golden/preview", json=body)
    assert r.status_code == 422 and "Material de cubierta" in r.json()["detail"]


async def test_only_senior_underwriting_saves_and_withdraws(api):
    for who in (ANA, ALEX):
        app.dependency_overrides[authenticated] = lambda who=who: who
        for path, body in (
            ("/qa/cases/SOL-1/golden/preview", proposal(api.db)),
            ("/qa/cases/SOL-1/golden", proposal(api.db) | {"seen": ""}),
            ("/qa/cases/SOL-1/golden-type/preview", right_type()),
            ("/qa/cases/SOL-1/golden-type", right_type() | {"seen": ""}),
            ("/qa/golden-cases/S7/withdraw", {"reason": "Molesta"}),
        ):
            assert (await api.post(path, json=body)).status_code == 403, (who.sub, path)


async def test_a_senior_without_authority_in_the_product_saves_nothing(api):
    api.db.case.kind = "LIFE"
    r = await api.post("/qa/cases/SOL-1/golden/preview", json=proposal(api.db))
    assert r.status_code == 403 and "no tiene autorización en Life" in r.json()["detail"]


async def test_an_old_evaluation_does_not_cover_a_new_case(monkeypatch):
    async def cases(s, agent):
        return [{"id": "S1"}, {"id": "S2"}]

    monkeypatch.setattr(golden, "saved_cases", cases)
    assert "S2" in await golden.new_cases_blocker(None, "x", {"saved": ["S1"]})
    assert "S1, S2" in await golden.new_cases_blocker(None, "x", {})
    assert await golden.new_cases_blocker(None, "x", {"saved": ["S1", "S2"]}) is None
