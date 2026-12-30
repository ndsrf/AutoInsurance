"""Ingesta e Interpretación: cada paso con su versión, evaluado y promocionado por separado."""

import random
from unittest import mock

import pytest
from conftest import COMPANY_A
from fastapi import HTTPException
from temporalio.exceptions import ApplicationError
from test_model_support import Database, with_classifier, with_rules

from aip import config, registry
from aip.activities import budget, core
from aip.contracts import Channel, Gap, Identity, Role
from aip.db import AgentVersion, Broker, Case, KillSwitch
from aip.documents.reader import pages_text
from aip.documents.variants import prose, render
from aip.evals import reading
from aip.evals.runner import agent_config, cases_for
from aip.llm import client
from aip.llm.reading import read_document
from aip.llm.schemas import SPECS, specs_of
from aip.rulebook import section_of
from aip.samples import SCENARIOS
from aip.services.gateway import governance, ingest, placement, simulator

BY_KIND = {"PROPERTY": "property_auto", "LIFE": "life_auto", "ENDORSEMENT": "endorsement_auto",
           "CLAIM": "claim_normal", "PREMIUM": "premium_confirmed"}  # fmt: skip
PROPERTY = "property-uw-agent"
CREATOR = Identity(sub="gov", name="Gobierno", roles=["ai_governance"])
OTHER = Identity(sub="gov2", name="Gobierno 2", roles=["ai_governance"])


def data(kind: str) -> dict:
    return SCENARIOS[BY_KIND[kind]].build(random.Random(1))


def cfg(kind: str = "PROPERTY"):
    return agent_config(registry.AGENT_BY_KIND[kind], {})


@pytest.fixture
def calls(monkeypatch):
    """Lo que recibe el modelo en cada llamada."""
    seen = []
    honest = client.PROVIDERS["mock"]

    async def spy(model, kind, system, user, material, step):
        seen.append((step, system, user))
        return await honest(model, kind, system, user, material, step)

    monkeypatch.setitem(client.PROVIDERS, "mock", spy)
    return seen


# --- Los dos pasos ------------------------------------------------------------------
@pytest.mark.parametrize("kind", BY_KIND)
@pytest.mark.parametrize("layout", ["changed", "table", "scanned", "logo_table", "letter", "email"])
async def test_two_steps_read_the_same_as_one(kind, layout, calls):
    """Los Expedientes abiertos antes de separar los pasos siguen con uno solo y leen igual."""
    pdf = render(layout, kind, data(kind))
    both, _ = await read_document(cfg(kind), kind, pdf)
    assert [step for step, *_ in calls] == [
        client.HIDE,
        client.INGEST,
        client.INTERPRET,
        client.CHECK,
    ]
    calls.clear()
    one, _ = await read_document(cfg(kind).model_copy(update={"ingestion": None}), kind, pdf)
    assert [step for step, *_ in calls] == [client.HIDE, client.READ, client.CHECK]
    seen = [
        {k: (f.value, f.page, f.quote, f.verified, f.gap) for k, f in ex.fields.items()} for ex in (both, one)
    ]
    assert seen[0] == seen[1]
    assert [s.agent_id for s in both.steps] == [
        registry.INGESTION,
        registry.AGENT_BY_KIND[kind],
        registry.VERIFICATION,
    ]


async def test_each_step_uses_its_own_model(monkeypatch):
    asked = []

    def provider(name):
        async def call(model, kind, system, user, material, step):
            asked.append((name, model, step))
            return client.RawAnswer(step.mock(kind, material), name, model, 10, 5, 0)

        return call

    monkeypatch.setattr(config, "MOCK_LLM", False)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "a")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "b")
    monkeypatch.setattr(config, "HEALTH_PROVIDERS", frozenset({"anthropic", "openai"}))
    for name in ("anthropic", "openai"):
        monkeypatch.setitem(client.PROVIDERS, name, provider(name))
    base = cfg()
    ingestion = base.ingestion.model_copy(update={"provider": "openai", "model": "lector", "version": "v7"})
    base = base.model_copy(
        update={
            "provider": "anthropic", "model": "interprete", "ingestion": ingestion,
            "verification": base.verification.model_copy(update={"provider": "openai", "model": "revisor"}),
        }
    )  # fmt: skip
    ex, _ = await client.extract(base, "PROPERTY", pages_text(render("table", "PROPERTY", data("PROPERTY"))))
    # Privacidad no se llama: nadie ha autorizado a su proveedor a ver datos personales.
    assert asked == [
        ("openai", "lector", client.INGEST),
        ("anthropic", "interprete", client.INTERPRET),
        ("openai", "revisor", client.CHECK),
    ]
    assert [(s.version, s.model) for s in ex.steps] == [
        ("v7", "lector"),
        ("eval", "interprete"),
        ("eval", "revisor"),
    ]
    assert (ex.tokens_in, ex.tokens_out) == (30, 15)


async def test_the_second_step_only_sees_the_passages(calls):
    await client.extract(cfg(), "PROPERTY", pages_text(render("standard", "PROPERTY", data("PROPERTY"))))
    _, whole, passages, _ = (user for _, _, user in calls)
    assert "accesos controlados" in whole and "accesos controlados" not in passages
    assert '<fragmento campo="cubierta" pagina="3">' in passages


async def test_an_invented_passage_does_not_reach_the_second_step(monkeypatch, calls):
    honest = client.PROVIDERS["mock"]

    async def liar(model, kind, system, user, material, step):
        raw = await honest(model, kind, system, user, material, step)
        if step is client.INGEST:
            raw.payload["fields"] = [
                {"name": "suma_asegurada", "page": 1, "quote": "Suma asegurada: 9.000.000,00 EUR"},
                {"name": "inventado", "page": 1, "quote": "Tomador"},
                "basura",
            ]
        return raw

    monkeypatch.setitem(client.PROVIDERS, "mock", liar)
    ex, _ = await client.extract(cfg(), "PROPERTY", pages_text(render("table", "PROPERTY", data("PROPERTY"))))
    # Sin ningún fragmento válido no hay nada que interpretar, y los datos no se dan por ausentes.
    assert client.INTERPRET not in [step for step, *_ in calls] and ex.located == []
    assert ex.val("suma_asegurada") is None and ex.fields["suma_asegurada"].gap == Gap.UNCLEAR


async def test_pausing_the_ingestion_only_stops_what_needs_ai():
    async def engaged(agent: str) -> bool:
        return agent == registry.INGESTION

    base = cfg()
    with mock.patch.object(budget, "kill_switch_engaged", engaged):
        reserve = budget.reservation(base, None)
        ex, _ = await read_document(
            base, "PROPERTY", render("standard", "PROPERTY", data("PROPERTY")), reserve
        )
        assert ex.provider == "none"
        with pytest.raises(ApplicationError) as e:
            await read_document(base, "PROPERTY", render("table", "PROPERTY", data("PROPERTY")), reserve)
    assert e.value.type == "KillSwitchActive"


async def test_both_steps_share_the_budget_outside_a_case():
    async def off(_: str) -> bool:
        return False

    base = cfg().model_copy(update={"thresholds": {"token_budget": 4_000}})
    with mock.patch.object(budget, "kill_switch_engaged", off):
        reserve = budget.reservation(base, None)
        await reserve(2_000)
        with pytest.raises(ApplicationError):
            await reserve(1_800)


# --- Golden Dataset de lectura ----------------------------------------------------------
def test_the_reading_dataset_covers_every_way_a_request_arrives():
    cases = reading.dataset()
    layouts = {c["layout"] for c in cases}
    assert layouts == {
        "Formato conocido", "Formato cambiado", "Logo y tabla", "Carta", "Escaneado", "Correo sin PDF",
    }  # fmt: skip
    assert {c["kind"] for c in cases} == {*SPECS, "CIBER"}
    assert len({c["id"] for c in cases}) == len(cases)
    files = {p.name for p in reading.FOLDER.iterdir()} - {"cases.json", "README.md"}
    assert files == {c["file"] for c in cases}
    for c in cases:
        own = {f.id for f in COMPANY_A.own_fields(section_of(c["kind"]))}
        assert not set(c["expected"]) - {s.name for s in specs_of(c["kind"])} - own, c["id"]


def test_the_reading_dataset_passes(capsys):
    assert reading.main() == 0, capsys.readouterr().out


@pytest.fixture
def models(monkeypatch):
    """El «modelo» de cada versión decide cómo se comporta el lector simulado."""
    honest = client.PROVIDERS["mock"]

    async def provider(model, kind, system, user, material, step):
        raw = await honest(model, kind, system, user, material, step)
        if model == "no-lee-correos" and "Correo del bróker" in user:
            raw.payload["fields"] = [f for f in raw.payload["fields"] if f["name"] != "tomador"]
        if model == "inventa" and step.schema is client.INTERPRET.schema:
            for f in raw.payload["fields"]:
                if f["name"] == "fumador" and not f["value"]:
                    f |= {"value": "No", "page": 1, "quote": "Buenas", "confidence": 1}
        return raw

    monkeypatch.setitem(client.PROVIDERS, "mock", provider)
    monkeypatch.setattr(client, "_chain", lambda c: [("mock", c.model)])


async def test_a_version_that_reads_worse_is_blocked_and_the_step_is_named(models):
    active = {a: agent_config(a, {}) for a in registry.READERS}
    worse = active[PROPERTY].ingestion.model_copy(update={"model": "no-lee-correos"})
    candidate = {a: c.model_copy(update={"ingestion": worse}) for a, c in active.items()}
    cases = reading.dataset()
    before = await reading.run_reading(active, cases)
    report = reading.compare(await reading.run_reading(candidate, cases), before)
    assert not report["passed"] and report["worse"] == ["Correo sin PDF"]
    assert report["lost_in"]["ingestion"] > 0 and report["lost_in"]["interpretation"] == 0
    assert reading.compare(before, before)["passed"]


async def test_a_version_that_makes_up_a_value_is_blocked(models):
    active = {"life-uw-agent": agent_config("life-uw-agent", {})}
    draft = {"life-uw-agent": agent_config("life-uw-agent", {}, ("x", "inventa"))}
    cases = reading.dataset("life-uw-agent")
    report = reading.compare(
        await reading.run_reading(draft, cases), await reading.run_reading(active, cases)
    )
    assert not report["passed"] and report["newly_invented"] == ["L19.fumador"]


def test_getting_better_at_one_format_does_not_make_up_for_another():
    def report(**right):
        return {
            "layouts": {k: {"cases": 1, "fields": 10, "right": n} for k, n in right.items()},
            "results": [],
        }

    assert not reading.compare(report(carta=10, tabla=8), report(carta=2, tabla=9))["passed"]
    assert reading.compare(report(carta=10, tabla=9), report(carta=2, tabla=9))["passed"]


# --- Gobierno --------------------------------------------------------------------------
@pytest.fixture
def db(monkeypatch):
    found = Database()
    for a in registry.AGENTS:
        found.seed(
            KillSwitch(agent_id=a["agent_id"], label=a["label"], engaged=False),
            AgentVersion(
                agent_id=a["agent_id"], version="v1", number=1, status="active", provider=registry.MODEL[0],
                model=registry.MODEL[1], prompt_version=a["prompt_version"], created_by="seed",
                prompt_template=a["prompt_template"], tool_allowlist=a["tool_allowlist"], thresholds=a["thresholds"],
            ),
        )  # fmt: skip
    with_rules(found, COMPANY_A)
    monkeypatch.setattr(core, "Session", found.session)
    return found


async def draft(db: Database, agent: str, **over) -> dict:
    base = next(a for a in registry.AGENTS if a["agent_id"] == agent)
    theirs = registry.GOVERNED_BY_RULES.get(agent, set())
    thresholds = {k: v for k, v in base["thresholds"].items() if k not in theirs}
    body = {"thresholds": thresholds, "prompt_template": base["prompt_template"]} | over
    async with db.session() as s:
        return await governance.create_draft(agent, governance.Draft(**body), s, CREATOR)


async def evaluate(db: Database, agent: str, version: str = "v2") -> dict:
    async with db.session() as s:
        return (await governance.evaluate(agent, version, s, CREATOR))["evaluation"]


async def promote(db: Database, agent: str, version: str = "v2") -> dict:
    async with db.session() as s:
        return await governance.promote(agent, version, s, OTHER)


async def test_each_step_is_promoted_on_its_own(db):
    await draft(db, registry.INGESTION)
    report = await evaluate(db, registry.INGESTION)
    assert report["passed"] and report["reading"]["cases"] == len(reading.dataset())
    await promote(db, registry.INGESTION)
    pinned = await core.load_agent_config(PROPERTY)
    assert (pinned.version, pinned.ingestion.version) == ("v1", "v2")
    assert (await core.load_agent_config(registry.INGESTION)).ingestion is None


async def test_changing_one_step_makes_the_evaluation_of_the_other_old(db):
    for agent in (PROPERTY, registry.INGESTION):
        await draft(db, agent)
        assert (await evaluate(db, agent))["passed"]
    await promote(db, registry.INGESTION)
    with pytest.raises(HTTPException, match="ingestion-agent"):
        await promote(db, PROPERTY)
    await evaluate(db, PROPERTY)
    assert (await promote(db, PROPERTY))["status"] == "active"


async def test_a_draft_that_reads_worse_cannot_be_promoted(db, models):
    await draft(db, registry.INGESTION, model="no-lee-correos")
    report = await evaluate(db, registry.INGESTION)
    assert not report["passed"] and report["reading"]["worse"] == ["Correo sin PDF"]
    with pytest.raises(HTTPException, match="Golden Dataset"):
        await promote(db, registry.INGESTION)


async def test_a_new_model_is_not_promoted_without_trying_it(db):
    await draft(db, registry.INGESTION, model="otro")
    assert (await evaluate(db, registry.INGESTION))["passed"]
    with pytest.raises(HTTPException, match="modelo real"):
        await promote(db, registry.INGESTION)


async def test_agents_say_which_step_they_do(db):
    async with db.session() as s:
        steps = {a["agent_id"]: a["step"] for a in await governance.agents(s, CREATOR)}
    assert steps[registry.INGESTION] == "ingestion" and steps[PROPERTY] == "interpretation"
    assert (steps[registry.PRIVACY], steps[registry.MAIL]) == ("privacy", "mail")
    assert steps["finance-payout-agent"] is None
    assert (
        cases_for(registry.INGESTION)
        == cases_for(registry.VERIFICATION)
        == cases_for(registry.MATCHING)
        == 25
    )


# --- Solicitud solo por correo -------------------------------------------------------------
@pytest.fixture
def mailbox(monkeypatch):
    found = Database()
    found.seed(
        Broker(id="BRK-ATLAS", name="Atlas", email_domain="atlas.example", authorized=True),
        Case(id="SOL-2026-1", kind="LIFE", namespace="n", channel="EMAIL", broker_id="BRK-OTRO"),
    )
    started = []

    async def start(**kw):
        started.append(kw)
        return {"case_id": "SOL-2026-9"}

    async def once(s, table, key, body, execute):
        return await execute(), False

    monkeypatch.setattr(ingest, "Session", found.session)
    monkeypatch.setattr(placement, "Session", found.session)
    with_classifier(found, monkeypatch)
    monkeypatch.setattr(ingest, "_start", start)
    monkeypatch.setattr(ingest, "idempotent", once)
    return started


async def send(body: str, subject: str = "", dmarc: str = "pass"):
    return await ingest.receive_email(
        sender="ana@atlas.example",
        message_id="1",
        checks={"SPF": "pass", "DKIM": "pass", "DMARC": dmarc},
        subject=subject,
        body=body,
    )


@pytest.mark.parametrize("kind", BY_KIND)
async def test_an_email_without_a_pdf_opens_a_case(kind, mailbox):
    subject, body = prose(kind, data(kind))
    await send(body, subject)
    (case,) = mailbox
    assert (case["kind"], case["channel"]) == (kind, Channel.EMAIL)
    name, pdf, count = case["documents"][0][:3]
    assert name == "correo.pdf" and count == 1
    ex, _ = await read_document(cfg(kind), kind, pdf)
    assert ex.reading.format == "EMAIL"
    missing = [s.name for s in SPECS[kind] if s.critical and ex.val(s.name) is None]
    assert not missing


async def test_several_values_in_one_line_are_not_mixed(mailbox):
    await send("Tomador: Eva Gil. NIF/CIF: 23456789D, edad: 41; Fumador: No.", "Seguro de vida")
    ex, _ = await read_document(cfg("LIFE"), "LIFE", mailbox[0]["documents"][0].data)
    assert {k: ex.val(k) for k in ("tomador", "nif", "edad", "fumador")} == {
        "tomador": "Eva Gil",
        "nif": "23456789D",
        "edad": 41,
        "fumador": False,
    }


async def test_a_name_among_other_values_is_still_hidden(calls):
    text = "Seguro de vida\nEdad: 41. Tomador: Eva Gil. Fumador: No"
    await client.extract(cfg("LIFE"), "LIFE", [text])
    sent = " ".join(str(c) for c in calls)
    assert "Eva Gil" not in sent and "Edad: 41" in sent and "Fumador: No" in sent


async def test_forwarded_text_counts_in_a_new_request(mailbox):
    _, body = prose("LIFE", data("LIFE"))
    await send(f"Te reenvío esto.\n\n-----Mensaje original-----\nDe: cliente@correo.example\n\n{body}")
    assert "Lucía" in " ".join(pages_text(mailbox[0]["documents"][0].data)) or "Jorge" in " ".join(
        pages_text(mailbox[0]["documents"][0].data)
    )


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("", "Escribe la solicitud"),
        ("Seguro de vida. " + "x" * 20_000, "demasiado largo"),
    ],
)
async def test_an_email_that_is_not_a_request_is_rejected(body, reason, mailbox):
    with pytest.raises(HTTPException, match=reason) as e:
        await send(body)
    assert e.value.status_code == 422 and not mailbox


@pytest.mark.parametrize(
    ("role", "kinds"),
    [(Role.UNDERWRITER, {"PROPERTY", "LIFE", "CIBER", "ENDORSEMENT"}), (Role.CLAIMS, {"CLAIM"})],
)
async def test_the_example_emails_are_of_the_kinds_you_can_see(role, kinds):
    who = Identity(sub="x", name="x", roles=[role])
    base = Database()
    with_rules(base, COMPANY_A)
    async with base.session() as s:
        emails = (await simulator.mailbox(s, who))["emails"]
    assert {e["kind"] for e in emails} == kinds


async def test_an_email_without_a_pdf_passes_the_same_checks(mailbox):
    with pytest.raises(HTTPException, match="DMARC") as e:
        await send("Seguro de vida", dmarc="fail")
    assert e.value.status_code == 403 and not mailbox
