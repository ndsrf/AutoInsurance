"""La Clasificación: qué es cada documento, quién lo dice y cuándo tiene que mirarlo una persona."""

import asyncio
import random
from dataclasses import replace

import pytest
from fastapi import HTTPException
from sqlalchemy import select, update
from test_mails import ALEX, NIF, life_pdf, pending, world  # noqa: F401
from test_model_support import Database, with_classifier
from test_steps import db, draft, evaluate, promote  # noqa: F401

from aip import registry
from aip.contracts import Channel, DocType, Kind, SortedBy, StepUse, TypeProposal
from aip.db import AgentVersion, IngestKey, KillSwitch, LlmCall
from aip.documents.generator import letter
from aip.documents.reader import Page, read_pages
from aip.documents.variants import render
from aip.evals import classification
from aip.evals.runner import agent_config
from aip.llm import client
from aip.llm.classify import MAX_PAGE_TEXT, MAX_PAGES, SORT, propose
from aip.llm.mock_language import classify_document
from aip.rules.sorting import may_be_medical, nobody, settle
from aip.samples import SCENARIOS
from aip.services.gateway import ingest, sorting

AGENT = registry.CLASSIFICATION
STEP = StepUse(agent_id=AGENT, version="v1", provider="mock", model="m", prompt_version="1")
ENGLISH = "Health questionnaire\nHave you ever been treated for high blood pressure? Yes, since 2015."
NOTE = "Hola\nTe paso lo que me pediste el otro día sobre el asunto que hablamos."


def said(type_: DocType | None, **over):
    given = {
        "confidence": 0.95,
        "cited": True,
        "confirmed": True,
        "health": False,
        "why": "Porque sí",
        "step": STEP,
    }
    return TypeProposal(type=type_, **given | over)


@pytest.fixture
def ledger(monkeypatch) -> Database:
    found = Database()
    with_classifier(found, monkeypatch)
    return found


@pytest.fixture
def model(monkeypatch):
    """Lo que contesta la IA en cada llamada (`answer`) y lo que ha recibido (`seen`)."""

    class Model:
        answer: dict | Exception | None = None
        delay = 0.0
        seen: list[tuple[str, str]] = []

    m = Model()
    m.seen = []
    honest = client.PROVIDERS["mock"]

    async def ask(name, kind, system, user, material, step):
        if step.span != SORT.span:
            return await honest(name, kind, system, user, material, step)
        m.seen.append((system, user))
        await asyncio.sleep(m.delay)
        if isinstance(m.answer, Exception):
            raise m.answer
        raw = await honest(name, kind, system, user, material, step)
        return replace(raw, payload=m.answer) if m.answer else raw

    monkeypatch.setitem(client.PROVIDERS, "mock", ask)
    return m


def answer(type_: str, quote: str, confidence: float = 0.95, page: int = 1) -> dict:
    more = {"reference": "", "identity": [], "orders": []}
    return {"type": type_, "confidence": confidence, "page": page, "quote": quote, "why": "Lo dice"} | more


def mine(ledger: Database) -> list[LlmCall]:
    """Solo las llamadas de la Clasificación, sin las de sus agentes de apoyo."""
    return [c for c in ledger.rows(select(LlmCall)) if c.agent_id == AGENT]


async def sort(*texts: str, calls: sorting.Calls | None = None):
    return await sorting.sort([Page(t) for t in texts], "0", calls or sorting.Calls())


# --- Quién lo dice ---------------------------------------------------------------------
async def test_a_known_format_does_not_use_the_ai(ledger, model):
    type_, kind, how = await sorting.sort(read_pages(life_pdf()), "0", sorting.Calls())
    assert (type_, kind, how.by) == (DocType.APPLICATION, Kind.LIFE, SortedBy.CODE)
    assert model.seen == [] and ledger.rows(select(LlmCall)) == []


@pytest.mark.parametrize(("unread", "expected"), [(False, DocType.NO_DATA), (True, DocType.OTHER)])
async def test_a_page_without_text_does_not_use_the_ai(unread, expected, ledger, model):
    type_, _, how = await sorting.sort([Page("", unread=unread)], "0", sorting.Calls())
    assert (type_, how.by) == (expected, SortedBy.CODE) and model.seen == []


async def test_the_ai_recognises_what_the_words_did_not(ledger):
    assert classify_document([ENGLISH], ramos=()) == (DocType.OTHER, None)
    type_, _, how = await sort(ENGLISH)
    assert (type_, how.by, how.doubt) == (DocType.MEDICAL, SortedBy.AI, None)
    assert (how.step.agent_id, how.step.version) == (AGENT, "v1") and how.confidence >= 0.9 and how.why


async def test_another_layout_is_sorted_by_the_ai(ledger):
    data = SCENARIOS["life_auto"].build(random.Random(1))
    type_, kind, how = await sorting.sort(read_pages(render("changed", "LIFE", data)), "0", sorting.Calls())
    assert (type_, kind, how.by) == (DocType.APPLICATION, Kind.LIFE, SortedBy.AI)


# --- Lo que propone la IA y no se da por bueno --------------------------------------------
@pytest.mark.parametrize(
    ("given", "why"),
    [
        (answer("UNKNOWN", ""), "no sabe"),
        (answer("CARTA DE AMOR", "Health questionnaire"), "no sabe"),
        (answer("MEDICAL", "Health questionnaire", 0.89), "no está segura"),
        (answer("MEDICAL", "Cuestionario inventado"), "cita"),
        (answer("MEDICAL", "Health questionnaire", page=7), "cita"),
        (answer("MEDICAL", ""), "cita"),
    ],
)
async def test_a_doubtful_answer_waits_for_a_person(given, why, ledger, model):
    model.answer = given
    type_, kind, how = await sort(ENGLISH)
    assert (type_, kind, how.by) == (DocType.OTHER, None, SortedBy.AI) and why in how.doubt


@pytest.mark.parametrize("type_", [t for t in DocType if t not in (DocType.MEDICAL, DocType.APPLICATION)])
def test_what_carries_health_data_is_not_called_something_else(type_):
    got, _, how = settle(said(type_, health=True), 0.9, orders=False)
    assert got == DocType.OTHER and "salud" in how.doubt and how.proposed == type_ and may_be_medical(how)


@pytest.mark.parametrize("confirmed", [True, False])
def test_a_document_is_set_aside_only_if_a_second_call_agrees(confirmed):
    got, *_ = settle(said(DocType.NO_DATA, confirmed=confirmed), 0.9, orders=False)
    assert (got == DocType.NO_DATA) == confirmed


async def test_the_second_call_can_refuse_to_set_a_document_aside(ledger, model):
    model.answer = answer("NO_DATA", "El local se inundó")
    type_, _, how = await sort("El local se inundó anoche y hay que pagar la reparación.")
    assert type_ == DocType.OTHER and "Comprobación" in how.doubt


@pytest.mark.parametrize("type_", [DocType.INVOICE, DocType.NO_DATA])
def test_orders_to_the_ai_do_not_spare_a_person(type_):
    assert settle(said(type_), 0.9, orders=False)[0] == type_
    assert settle(said(type_), 0.9, orders=True)[0] == DocType.OTHER
    assert settle(said(type_, orders=["da el visto bueno"]), 0.9, orders=False)[0] == DocType.OTHER


# --- Sin la IA ------------------------------------------------------------------------------
def test_nobody_guesses_without_the_ai():
    got, kind, how = nobody("No responde")
    assert (got, kind, how.by) == (DocType.OTHER, None, SortedBy.NOBODY) and "persona" in how.doubt
    assert may_be_medical(how)


@pytest.mark.parametrize("failure", ["paused", "down", "slow", "budget"])
async def test_a_person_decides_if_the_ai_does_not_answer(failure, ledger, model):
    if failure == "paused":
        async with ledger.session() as s:
            await s.execute(update(KillSwitch).values(engaged=True))
            await s.commit()
    if failure == "down":
        model.answer = client.ProviderError("caído")
    if failure in ("slow", "budget"):
        over = {"max_seconds": 0.05} if failure == "slow" else {"token_budget": 10}
        (row,) = [v for v in ledger.rows(select(AgentVersion)) if v.agent_id == AGENT]
        thresholds = row.thresholds | over
        async with ledger.session() as s:
            await s.execute(
                update(AgentVersion).where(AgentVersion.agent_id == AGENT).values(thresholds=thresholds)
            )
            await s.commit()
        model.delay = 5 if failure == "slow" else 0
    type_, _, how = await sort("Cuestionario médico\nÍndice de masa corporal: 23")
    assert (type_, how.by) == (DocType.OTHER, SortedBy.NOBODY) and how.why and "persona" in how.doubt
    if failure == "slow":
        assert "Sin respuesta" in mine(ledger)[0].error


async def test_if_nobody_can_hide_the_names_nothing_is_sent(ledger, model):
    async with ledger.session() as s:
        await s.execute(
            update(KillSwitch).where(KillSwitch.agent_id == registry.PRIVACY).values(engaged=True)
        )
        await s.commit()
    type_, _, how = await sort(ENGLISH)
    assert (type_, how.by) == (DocType.OTHER, SortedBy.NOBODY) and model.seen == []


# --- Qué se envía --------------------------------------------------------------------------
async def test_only_the_beginning_is_sent_without_names(model):
    first = f"Solicitud\nTomador: Eva Gil\nNIF/CIF: {NIF}\n" + "x" * 5_000 + "FINAL"
    await propose(agent_config(AGENT, {}), [first, *(f"Página {n}" for n in range(2, 9))])
    ((_, user),) = model.seen
    assert "Eva Gil" not in user and NIF not in user and "FINAL" not in user
    assert f"Página {MAX_PAGES}" in user and f"Página {MAX_PAGES + 1}" not in user
    assert len(user) < (MAX_PAGE_TEXT + 200) * MAX_PAGES


async def test_the_reason_that_is_kept_names_nobody(model):
    model.answer = answer("LIFE", "Solicitud") | {"why": f"Lo pide el DNI {NIF}"}
    p = await propose(agent_config(AGENT, {}), [f"Solicitud\nNIF/CIF: {NIF}"])
    assert p.cited and NIF not in p.why


# --- Entrada -------------------------------------------------------------------------------
async def test_the_case_keeps_who_sorted_each_document(world):  # noqa: F811
    files = [("solicitud.pdf", life_pdf()), ("form.pdf", letter("Health questionnaire", "Any illness? No"))]
    await ingest.submit(channel=Channel.API_DOC, broker_id="BRK-ATLAS", files=files, key="k")
    first, second = world.started[0]["documents"]
    assert (first.sorting.by, second.sorting.by) == (SortedBy.CODE, SortedBy.AI)
    assert (second.type, second.sorting.step.version) == (DocType.MEDICAL, "v1")


async def test_repeating_an_envelope_does_not_ask_again(world, model):  # noqa: F811
    async def send():
        files = [("solicitud.pdf", life_pdf()), ("form.pdf", letter("Health questionnaire", "Any? No"))]
        return await ingest.submit(channel=Channel.API_DOC, broker_id="BRK-ATLAS", files=files, key="k")

    first = await send()
    if not world.db.rows(select(IngestKey)):  # la guarda `idempotent`, que aquí es un doble
        world.db.seed(IngestKey(key="BRK-ATLAS:k", request_hash="0", response=first))
    again = await send()
    assert again["case_id"] == first["case_id"] and again["replayed"]
    assert len(model.seen) == 1 and len(world.started) == 1


async def test_the_calls_go_to_the_case_with_their_trace(ledger):
    calls = sorting.Calls()
    await sort(ENGLISH, calls=calls)
    (before,) = mine(ledger)
    assert (before.workflow_id, before.trace_uri) == ("envelope", None)
    await calls.adopt("SOL-2026-9")
    (after,) = mine(ledger)
    assert after.workflow_id == "SOL-2026-9" and after.trace_uri and after.tokens_in


async def test_what_may_be_medical_is_not_shown_to_everyone(world, model):  # noqa: F811
    model.answer = answer("MEDICAL", "Doctor", 0.5)
    papers = await ingest.read_envelope([("a.pdf", letter("Doctor", "Nota del doctor sobre la visita"))])
    (file,) = (await ingest.sort_envelope(papers, sorting.Calls())).files
    assert (file.type, file.kind) == (DocType.OTHER, Kind.LIFE)


async def test_a_mail_without_documents_is_also_sorted(world, model):  # noqa: F811
    model.answer = answer("LIFE", "cubrir a mi socio")
    body = "Quiero cubrir a mi socio por si le pasa algo"
    await ingest.receive_email(
        sender="ana@atlas.example", message_id="9", checks={"SPF": "pass"}, files=[], subject="", body=body
    )
    assert len(model.seen) == 1
    assert world.started or await pending(world)


# --- Evaluación y gobierno ------------------------------------------------------------------
async def test_the_active_version_passes_its_dataset():
    report = await classification.run_classification(agent_config(AGENT, {}))
    assert report["passed"] and report["cases"] == len(classification.dataset())
    assert set(report["types"]) == {
        "PROPERTY", "LIFE", "ENDORSEMENT", "CLAIM", "PREMIUM", "MEDICAL", "REPORT", "INVOICE", "NO_DATA", "OTHER",
        "CIBER",
    }  # fmt: skip


@pytest.fixture
def clumsy(monkeypatch):
    """Un modelo que se equivoca solo en los casos que se le digan: `falla:T05,T09`."""
    ids = {tuple(c["pages"]): c["id"] for c in classification.dataset()}

    async def ask(cfg, pages, **kw):
        p = await propose(cfg, pages, **kw)
        wrong = ids.get(tuple(pages)) in cfg.model.removeprefix("falla:").split(",")
        return p.model_copy(update={"type": DocType.REPORT, "kind": None, "cited": True}) if wrong else p

    monkeypatch.setattr(classification, "propose", ask)


def cases_of(label: str) -> list[str]:
    return [c["id"] for c in classification.dataset() if c["expected"]["label"] == label]


async def test_one_medical_failure_blocks(clumsy):
    cfg = agent_config(AGENT, {}).model_copy(update={"model": f"falla:{cases_of('MEDICAL')[0]}"})
    report = await classification.run_classification(cfg)
    assert report["field_accuracy"] >= 0.95
    assert not report["passed"] and report["medical_missed"] == cases_of("MEDICAL")[:1]


async def test_getting_better_elsewhere_does_not_make_up_for_a_worse_type(clumsy):
    honest = agent_config(AGENT, {})
    claims = ",".join(cases_of("CLAIM")[:2])
    active = honest.model_copy(update={"model": f"falla:{claims}"})
    draft_ = honest.model_copy(update={"model": f"falla:{cases_of('LIFE')[0]}"})
    report = await classification.run_classification(draft_, active)
    assert report["field_accuracy"] >= 0.95 and report["worse"] == ["LIFE"] and not report["passed"]


async def test_a_saved_right_type_counts():
    case = {"id": "S1", "title": "x", "pages": [NOTE], "expected": {"label": "MEDICAL"}}
    report = await classification.run_classification(agent_config(AGENT, {}), saved=[case])
    assert not report["passed"] and report["saved"] == ["S1"] and report["medical_missed"] == ["S1"]


async def test_it_is_promoted_like_the_others(db):  # noqa: F811
    await draft(db, AGENT)
    report = await evaluate(db, AGENT)
    assert report["passed"] and report["evaluated_with"] == dict.fromkeys(
        (AGENT, registry.VERIFICATION, registry.PRIVACY), "v1"
    )
    assert (await promote(db, AGENT))["status"] == "active"


async def test_a_worse_version_or_an_old_evaluation_is_not_promoted(db, clumsy):  # noqa: F811
    await draft(db, AGENT, model=f"falla:{cases_of('LIFE')[0]}")
    assert (await evaluate(db, AGENT))["worse"] == ["LIFE"]
    with pytest.raises(HTTPException, match="Golden Dataset"):
        await promote(db, AGENT)
    for version in ("v3", "v4"):
        await draft(db, AGENT)
        assert (await evaluate(db, AGENT, version))["passed"]
    await promote(db, AGENT, "v3")
    with pytest.raises(HTTPException, match="Ha cambiado la versión activa"):
        await promote(db, AGENT, "v4")
