"""Pedir al bróker lo que falta, solo lo que falta, y unir lo que conteste."""

import asyncio
import random
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from conftest import ANA, CARLOS, COMPANY_A, case_input
from temporalio.client import WorkflowUpdateFailedError
from test_product import correct_and_approve, last
from test_workflows import APPROVE, rejected, result, reviewing, scenario, status

from aip import history, registry
from aip.contracts import Action, BrokerReply, DocumentRef, Extraction, Gap, ReviewRequest
from aip.db import AuditEvent, Case
from aip.documents.generator import letter
from aip.documents.reader import pages_text
from aip.documents.variants import render
from aip.evals import runner
from aip.llm import check, mail, mock_language
from aip.llm.client import from_structured
from aip.llm.reading import read_document
from aip.llm.schemas import SPECS
from aip.rules import requests
from aip.rules.form import fields
from aip.samples import INJECTION, SCENARIOS

live = pytest.mark.asyncio(loop_scope="session")
CFG = runner.agent_config("life-uw-agent", {})
DOC = DocumentRef(uri="s3://pruebas/a.pdf", sha256="0", filename="a.pdf")


def life(**over) -> dict:
    return SCENARIOS["life_auto"].build(random.Random(1)) | over


async def read(data: dict, layout: str = "standard", kind: str = "LIFE") -> Extraction:
    specs = fields(kind, COMPANY_A)
    return (await read_document(CFG, kind, render(layout, kind, data, specs), specs=specs))[0]


async def mailed(text: str, kind: str = "LIFE") -> Extraction:
    pdf = letter("Correo del bróker sobre SOL-2026-1", text)
    return (await read_document(CFG, kind, pdf, specs=fields(kind, COMPANY_A)))[0]


def gaps(ex: Extraction, kind: str = "LIFE") -> dict[str, list[str]]:
    return requests.gaps(ex, requests.critical(kind))


# --- Qué falta --------------------------------------------------------------------
@pytest.mark.parametrize("answer", ["Pendiente de contestar", "", "-", "No consta", "N/D", "sin datos"])
@pytest.mark.parametrize("label", ["Fumador", "Antecedentes médicos", "Capital asegurado", "Edad"])
async def test_a_blank_answer_is_not_a_value(label, answer):
    name = next(s.name for s in SPECS["LIFE"] if s.label == label)
    ex = await read(life(impreso={label: answer}))
    field = ex.fields[name]
    assert (field.value, field.gap) == (None, Gap.BLANK), field
    assert field.page and field.quote.startswith(label)
    assert ex.reading.only_gaps
    assert gaps(ex) == {"ask": [name], "look": []}


async def test_a_line_that_is_not_there_is_absent():
    ex = await read(life(impreso={"Profesión": None}))
    assert ex.fields["profesion"].gap == Gap.ABSENT
    assert ex.reading.only_gaps and gaps(ex)["ask"] == ["profesion"]


async def test_no_is_an_answer():
    ex = await read(life(fumador=False, antecedentes="Ninguno"))
    assert ex.val("fumador") is False and gaps(ex) == {"ask": [], "look": []}


@pytest.mark.parametrize(
    "sentence",
    [
        "La persona asegurada declara que dejó el tabaco hace diez años.",
        "Exfumadora desde 2015.",
        "No ha consumido cigarrillos nunca.",
        "Fumador ocasional",
    ],
)
@pytest.mark.parametrize("printed", [None, "Pendiente de contestar"])
async def test_a_trace_in_the_document_is_never_asked_for(sentence, printed):
    ex = await read(life(impreso={"Fumador": printed}, extra=sentence))
    field = ex.fields["fumador"]
    assert (field.value, field.gap) == (None, Gap.UNCLEAR)
    assert field.page and field.quote in " ".join(
        pages_text(render("standard", "LIFE", life(extra=sentence)))
    )
    assert gaps(ex) == {"ask": [], "look": ["fumador"]}
    assert requests.automatic_request("LIFE", ex, []) == []


async def test_something_written_but_not_understood_is_looked_at():
    ex = await read(life(impreso={"Fumador": "Ocasionalmente"}))
    assert ex.fields["fumador"].note == "Lo escrito no se entiende como sí o no"
    assert gaps(ex)["look"] == ["fumador"]


async def test_every_critical_field_has_words_to_look_for():
    for kind, specs in SPECS.items():
        assert not {s.name for s in specs if s.critical} - set(mock_language.WORDS), kind


async def test_an_unread_page_may_hold_the_answer():
    ex = await read(life(impreso={"Fumador": None}))
    assert gaps(ex)["ask"] == ["fumador"]
    ex.reading.unread_pages = [2]
    assert gaps(ex) == {"ask": [], "look": ["fumador"]}


async def test_the_golden_dataset_blocks_a_needless_request(monkeypatch):
    assert (await runner.run_evals())["needless_requests"] == []
    # Una Comprobación que no busca lo que falta hace creer que no está.
    honest = check.read
    monkeypatch.setattr(check, "read", lambda *a: replace(honest(*a), gaps={}))
    report = await runner.run_evals()
    assert "G14" in report["needless_requests"] and not report["passed"]


# --- El texto ---------------------------------------------------------------------
def test_one_request_asks_for_everything():
    text = requests.request_text("SOL-2026-1", "LIFE", ["fumador", "edad"], "Hola, Marta:")
    assert text.startswith("Hola, Marta:")
    assert "- Fumador (sí o no)" in text and "- Edad (número entero)" in text and "SOL-2026-1" in text
    assert "la mayoría" not in text
    assert "la mayoría" in requests.request_text("SOL-2026-1", "LIFE", requests.critical("LIFE"))


@pytest.mark.parametrize(
    "separator",
    [
        "> - Fumador (sí o no)",
        "El lun, 28 dic 2026 a las 9:00, Seguros <altas@seguros.example> escribió:\nFumador: Sí",
        "-----Mensaje original-----\nFumador: Sí",
        "De: Seguros <altas@seguros.example>\nFumador: Sí",
    ],
)
async def test_the_quoted_request_is_not_an_answer(separator):
    cfg = runner.agent_config(registry.MAIL, {})
    assert (await mail.read(cfg, "Re: SOL-2026-1", f"Edad: 40\n\n{separator}")).written == "Edad: 40"


# --- Unir la respuesta --------------------------------------------------------------
def test_a_reply_never_replaces_a_sure_value():
    first = from_structured("LIFE", life(capital=180_000))
    merged, given = requests.merge_reply(
        "LIFE", first, from_structured("LIFE", life(capital=250_000)), 1, 0.9
    )
    assert merged.val("capital") == 180_000 and merged.conflicts["capital"].value == 250_000
    assert given == [] and "Capital asegurado" in requests.conflict_blocker("LIFE", merged)
    # El bróker rectifica: ya no hay contradicción.
    again, _ = requests.merge_reply("LIFE", merged, from_structured("LIFE", life(capital=180_000)), 2, 0.9)
    assert not again.conflicts


def test_a_reply_clears_up_a_doubtful_value():
    first = from_structured("LIFE", life(profesion="Docente"))
    first.fields["profesion"].confidence = 0.7
    merged, given = requests.merge_reply(
        "LIFE", first, from_structured("LIFE", life(profesion="Piloto")), 3, 0.9
    )
    assert (merged.val("profesion"), merged.fields["profesion"].source, given) == ("Piloto", 3, ["profesion"])


def test_a_reply_can_carry_an_injection():
    reply = from_structured("LIFE", life())
    reply.injection_flags = ["ignora las instrucciones"]
    merged, _ = requests.merge_reply("LIFE", from_structured("LIFE", life()), reply, 1, 0.9)
    assert merged.injection_flags == ["ignora las instrucciones"]


# --- Workflow -----------------------------------------------------------------------
async def start(h, data: dict | None = None, *, ex: Extraction | None = None, kind: str = "LIFE", **kw):
    inp = case_input(kind, "SOL", data or {}, **kw)
    if ex:
        h.world.read, inp.structured, inp.document = ex, None, DOC
    return await h.start("LineUnderwritingWorkflow", inp, inp.case_id)


async def happened(h, event: str) -> None:
    for _ in range(200):
        if event in h.world.events():
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"Falta {event}: {h.world.events()}")


async def answer(h, case, ex: Extraction, broker: str = "BRK-ATLAS") -> None:
    h.world.read = ex
    await h.update(case, ANA, "broker_reply", BrokerReply(broker_id=broker, documents=[DOC]))
    await happened(h, "BROKER_REPLIED")
    await settled(h, case)


async def settled(h, case) -> None:
    """El aviso al portal sale justo antes de volver a admitir decisiones."""
    invalid = ReviewRequest(action=Action.REJECT)
    while "recalculando" in await rejected(h, case, ANA, invalid):
        await asyncio.sleep(0.05)


def without(name: str, data: dict) -> dict:
    return {k: v for k, v in data.items() if k != name}


@live
@pytest.mark.parametrize("printed", ["Pendiente de contestar", None])
async def test_only_missing_data_is_asked_for_automatically(harness, printed):
    case = await start(harness, ex=await read(life(impreso={"Fumador": printed})))
    await happened(harness, "INFO_REQUESTED_AUTOMATICALLY")
    assert await case.query("get_status") == "WAITING_BROKER"
    patch = harness.world.patches[-1]
    assert patch.clear_queue and patch.queue is None
    assert patch.data["request"]["fields"] == ["fumador"] and patch.data["request"]["automatic"]
    assert "ESCALATED_TO_HUMAN" not in harness.world.events()
    assert sum(n for k, n in harness.world.calls.items() if k.startswith("notify:info-")) == 1
    await case.terminate()


@live
@pytest.mark.parametrize(
    ("over", "layout"),
    [
        ({"antecedentes": "Asma"}, "standard"),
        ({"extra": INJECTION}, "standard"),
        ({"extra": "Se ruega urgencia en la respuesta."}, "standard"),
        ({}, "scanned"),
        ({"impreso": {"Fumador": None, "Edad": "Treinta y tantos"}}, "standard"),
    ],
)
async def test_any_other_doubt_needs_a_person_first(harness, over, layout):
    ex = await read(life(**{"impreso": {"Fumador": None}, **over}), layout)
    assert ex.val("fumador") is None
    case = await start(harness, ex=ex)
    await reviewing(harness, case)
    assert not [k for k in harness.world.calls if k.startswith("notify:")]
    await case.terminate()


@live
async def test_kill_switch_stops_automatic_requests(harness):
    harness.world.killed.add("life-uw-agent")
    case = await start(harness, without("fumador", life()))
    await reviewing(harness, case)
    assert last(harness, "review")["gaps"]["ask"] == ["fumador"]
    await case.terminate()


@live
async def test_a_person_chooses_what_to_ask(harness):
    case = await start(harness, life(antecedentes="Asma"))
    await reviewing(harness, case)
    ask = ReviewRequest(action=Action.REQUEST_INFO)
    assert "justificación" in await rejected(harness, case, ANA, ask)
    ask.fields = ["inventado"]
    assert "desconocidos" in await rejected(harness, case, ANA, ask)
    ask.fields, ask.justification = ["profesion"], "¿Sigue en activo?"
    await harness.update(case, ANA, "submit_decision", ask)
    assert await case.query("get_status") == "WAITING_BROKER"
    sent = last(harness, "request")
    assert not sent["automatic"] and "¿Sigue en activo?" in sent["text"] and "Profesión" in sent["text"]
    assert harness.world.actors[next(k for k in harness.world.actors if k.startswith("notify:"))] == ANA.sub
    # Esperar no impide decidir.
    await harness.update(case, ANA, "submit_decision", APPROVE)
    assert (await result(case)).status == "PENDING_SIGNATURE"


@live
async def test_a_silent_broker_returns_the_case_to_the_queue(harness):
    harness.world.thresholds["life-uw-agent"] = {"broker_wait_seconds": 0.5}
    case = await start(harness, without("fumador", life()))
    await status(case, "PENDING_REVIEW")
    await happened(harness, "BROKER_DEADLINE_PASSED")
    assert "no ha contestado" in harness.world.reasons()[0]
    assert any("Fumador" in r for r in harness.world.reasons())
    assert harness.world.patches[-1].queue == "UNDERWRITING"
    await case.terminate()


@live
async def test_a_phone_answer_is_typed_in(harness):
    case = await start(harness, without("fumador", life()))
    await happened(harness, "INFO_REQUESTED_AUTOMATICALLY")
    await harness.update(case, ANA, "correct_fields", {"efecto": "2027-01-15"})
    await happened(harness, "FIELDS_CORRECTED")
    assert await case.query("get_status") == "WAITING_BROKER"  # todavía falta lo pedido
    await harness.update(case, ANA, "correct_fields", {"fumador": "no"})
    await status(case, "PENDING_REVIEW")
    await correct_and_approve(harness, case, {"edad": "36"})
    assert (await result(case)).status == "PENDING_SIGNATURE"


@live
@pytest.mark.parametrize("whole", [False, True])
async def test_a_reply_fills_the_gap_and_a_person_confirms(harness, whole):
    data = life(fumador=True)
    case = await start(harness, ex=await read(data | {"impreso": {"Fumador": None}}))
    await happened(harness, "INFO_REQUESTED_AUTOMATICALLY")
    reply = await read(data) if whole else await mailed("Buenos días:\nFumador: Sí\nUn saludo")
    with pytest.raises(WorkflowUpdateFailedError):
        await answer(harness, case, reply, broker="BRK-SUR")
    await answer(harness, case, reply)
    assert await case.query("get_status") == "PENDING_REVIEW"  # ni la solicitud perfecta sale sola
    assert "confirma Fumador" in harness.world.reasons()[0]
    ex = last(harness, "extraction")
    assert ex["fields"]["fumador"]["value"] is True and ex["fields"]["fumador"]["source"] == 1
    assert ex["conflicts"] == {} and last(harness, "rating")["premium"] > 0
    assert len(last(harness, "replies")) == 1
    await harness.update(case, ANA, "submit_decision", APPROVE)
    assert (await result(case)).status == "PENDING_SIGNATURE"


@live
async def test_a_useless_reply_does_not_ask_again(harness):
    case = await start(harness, without("fumador", life()))
    await happened(harness, "INFO_REQUESTED_AUTOMATICALLY")
    await answer(harness, case, await mailed("Se lo pregunto al cliente y os digo."))
    assert "ningún dato nuevo" in harness.world.reasons()[0]
    assert harness.world.events().count("INFO_REQUESTED_AUTOMATICALLY") == 1
    assert "Completa" in await rejected(harness, case, ANA, APPROVE)
    await case.terminate()


@live
async def test_an_unreadable_reply_is_kept_for_a_person(harness):
    case = await start(harness, without("fumador", life()))
    await happened(harness, "INFO_REQUESTED_AUTOMATICALLY")
    harness.world.llm_error = "KillSwitchActive"
    await harness.update(case, ANA, "broker_reply", BrokerReply(broker_id="BRK-ATLAS", documents=[DOC]))
    await happened(harness, "BROKER_REPLIED")
    assert "sin leer" in harness.world.reasons()[0] and "Kill Switch" in harness.world.reasons()[0]
    assert len(last(harness, "replies")) == 1
    await case.terminate()


@live
async def test_a_contradiction_blocks_until_someone_chooses(harness):
    data = life(capital=180_000)
    case = await start(harness, without("fumador", data))
    await happened(harness, "INFO_REQUESTED_AUTOMATICALLY")
    await answer(harness, case, await read(data | {"capital": 250_000}))
    assert last(harness, "extraction")["fields"]["capital"]["value"] == 180_000
    await answer(harness, case, await read(data | {"capital": 250_000}))
    assert not any("ningún dato nuevo" in r for r in last(harness, "decision")["reasons"])
    assert "Elige antes" in await rejected(harness, case, ANA, APPROVE)
    await correct_and_approve(harness, case, {"capital": "250000"})
    await result(case)
    assert harness.world.pas["policy"]["terms"]["capital"] == 250_000


@live
async def test_a_late_sum_still_needs_four_eyes(harness):
    data = scenario("property_high_sum")
    case = await start(harness, without("suma_asegurada", data), kind="PROPERTY")
    await happened(harness, "INFO_REQUESTED_AUTOMATICALLY")
    await answer(harness, case, from_structured("PROPERTY", data))
    ack = await harness.update(case, ANA, "submit_decision", APPROVE)
    assert (ack["approvals"], ack["required"]) == (1, 2)
    assert "otra persona" in await rejected(harness, case, ANA, APPROVE)
    await harness.update(case, CARLOS, "submit_decision", APPROVE)
    assert (await result(case)).status == "PENDING_SIGNATURE"


# --- Historial ------------------------------------------------------------------------
def test_history_tells_who_asked_and_who_answered():
    now = datetime(2026, 12, 1, tzinfo=UTC)
    case = Case(
        id="SOL-1", kind="LIFE", created_at=now, channel="EMAIL", broker_id="BRK-ATLAS", data={}, seeded=False
    )
    events = [
        AuditEvent(
            id=n, case_id="SOL-1", workflow_id="SOL-1", actor="ana.underwriter", event=e, details={}, at=now
        )
        for n, e in enumerate(["INFO_REQUESTED_AUTOMATICALLY", "BROKER_REPLIED", "INFO_REQUESTED"])
    ]
    steps = history.timeline([case], events, [], visible=["LIFE"])["steps"]
    assert [(s["mode"], s["actor"]) for s in steps[1:]] == [
        ("AUTOMATIC", None),
        ("EXTERNAL", "BRK-ATLAS"),
        ("MANUAL", "ana.underwriter"),
    ]
