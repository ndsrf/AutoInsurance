"""Correos sin nuestra referencia: a qué Expediente van, cuándo decide una persona y qué ve cada rol."""

import base64
import json
import random
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from test_model_support import Database, with_classifier

from aip import registry
from aip.contracts import DocumentRef, Identity, Kind
from aip.db import AuditEvent, Broker, Case, Mail
from aip.documents.formats import MAIL_TITLE
from aip.documents.generator import letter, mail_pdf
from aip.documents.reader import pages_text
from aip.documents.variants import render
from aip.evals.runner import agent_config
from aip.llm import mail
from aip.llm.reading import read_document
from aip.rules.matching import Candidate, Place, awaited, place
from aip.samples import SCENARIOS
from aip.security.crypto import customer_ref
from aip.services.gateway import ingest, mails, placement

NIF = "23456789D"
ANA = Identity(sub="ana.underwriter", name="Ana", roles=["underwriter"])
LAURA = Identity(sub="laura.claims", name="Laura", roles=["claims_handler"])
ALEX = Identity(sub="admin.arch", name="Alex", roles=["ai_governance"])
SMOKER = f"Hola, sobre mi cliente con DNI {NIF}:\nFumador: No"


def waiting(
    id: str, *fields: str, kind: str = "LIFE", broker: str = "BRK-ATLAS", nif: str = NIF, **kw
) -> Case:
    known = {f: {"value": None} for f in fields}
    defaults = {
        "namespace": "n",
        "channel": "EMAIL",
        "customer_ref": customer_ref(nif),
        "status": "WAITING_BROKER" if fields else "PENDING_REVIEW",
        "data": {"request": {"fields": list(fields)}, "extraction": {"fields": known}} if fields else {},
    }
    return Case(id=id, kind=kind, broker_id=broker, **(defaults | kw))


@pytest.fixture
def world(monkeypatch):
    db, sealed = Database(), {}
    db.seed(
        Broker(id="BRK-ATLAS", name="Atlas", email_domain="atlas.example", authorized=True),
        Broker(id="BRK-NORTE", name="Norte", email_domain="norte.example", authorized=True),
    )
    w = SimpleNamespace(db=db, sealed=sealed, started=[], joined=[], bound=[], refuse=None, answers={})

    async def start(**kw):
        w.started.append(kw)
        return {"case_id": "SOL-2026-9", "kind": kw["kind"], "status": "RECEIVED"}

    async def once(s, table, key, body, execute):
        if key in w.answers:
            assert w.answers[key][0] == body
            return w.answers[key][1], True
        w.answers[key] = (body, await execute())
        return w.answers[key][1], False

    async def update(case, name, reply, id=None):
        if w.refuse:
            raise HTTPException(409, w.refuse)
        w.joined.append((case.id, reply, id))

    async def store_document(case_id, filename, data, pages, type=None, sorting=None):
        uri = f"{case_id}/{filename}"
        sealed[uri] = data
        return DocumentRef(uri=uri, sha256="0", filename=filename, pages=pages, type=type, sorting=sorting)

    async def store_record(key, folder, record):
        sealed[key] = json.dumps(record).encode()
        return key, "0"

    async def load(uri, sha256):
        return sealed[uri]

    async def delete(uri):
        del sealed[uri]

    async def http(method, url, json=None, **kw):
        w.bound.append((url.rsplit("/", 2)[1], json["customer_ref"]))

    for module in (ingest, placement, mails):
        monkeypatch.setattr(module, "Session", db.session)
    with_classifier(db, monkeypatch)
    monkeypatch.setattr(ingest, "_start", start)
    monkeypatch.setattr(ingest, "idempotent", once)
    monkeypatch.setattr(ingest, "workflow_update", update)
    monkeypatch.setattr(ingest, "store_document", store_document)
    monkeypatch.setattr(placement, "store_record", store_record)
    monkeypatch.setattr(placement, "http", http)
    monkeypatch.setattr(mails, "load_sealed", load)
    monkeypatch.setattr(mails, "delete_sealed", delete)
    return w


async def send(body: str, subject: str = "", pdf: bytes | None = None, id: str = "1", domain="atlas.example"):
    return await ingest.receive_email(
        sender=f"ana@{domain}",
        message_id=id,
        checks={"SPF": "pass"},
        files=[("adjunto.pdf", pdf)] if pdf else [],
        subject=subject,
        body=body,
    )


def events(w, name: str) -> list[AuditEvent]:
    return w.db.rows(select(AuditEvent).where(AuditEvent.event == name))


async def pending(w, who: Identity = ANA) -> list[dict]:
    async with w.db.session() as s:
        return await mails.list_mails(s, "pending", who)


def life_pdf(**over) -> bytes:
    return render("standard", "LIFE", SCENARIOS["life_auto"].build(random.Random(1)) | {"nif": NIF} | over)


# --- Se une solo -------------------------------------------------------------------
async def test_a_dni_and_the_awaited_value_join_the_case(world):
    world.db.seed(waiting("SOL-2026-1", "fumador"))
    r = await send(SMOKER)
    assert (r["case_id"], r["status"]) == ("SOL-2026-1", "REPLY_JOINED")
    ((case_id, reply, _),) = world.joined
    assert case_id == "SOL-2026-1" and not world.started
    text = " ".join(pages_text(world.sealed[reply.documents[0].uri]))
    assert "Fumador: No" in text
    (event,) = events(world, "MAIL_MATCHED")
    assert event.case_id == "SOL-2026-1" and "mismo DNI o NIF" in event.details["reason"]
    assert await pending(world) == []


@pytest.mark.parametrize("written", ["23.456.789-D", "23456789 d", "23456789-D"])
async def test_the_dni_is_understood_however_it_is_written(written, world):
    world.db.seed(waiting("SOL-2026-1", "fumador"))
    assert (await send(f"DNI {written}. No fuma."))["case_id"] == "SOL-2026-1"


async def test_the_broker_reference_also_joins(world):
    world.db.seed(waiting("SOL-2026-1", "fumador", broker_reference="ATL-77/B"))
    r = await send("Nuestra referencia: atl-77/b. Fumador: No")
    assert r["case_id"] == "SOL-2026-1"
    assert "referencia del bróker" in events(world, "MAIL_MATCHED")[0].details["reason"]


async def test_a_late_answer_still_joins(world):
    world.db.seed(waiting("SOL-2026-1", "fumador", status="PENDING_REVIEW"))
    assert (await send(SMOKER))["case_id"] == "SOL-2026-1"


@pytest.mark.parametrize(
    ("subject", "body"),
    [
        (MAIL_TITLE, f"Datos de mi cliente DNI {NIF}. Fumador: No"),
        ("Datos de mi cliente", f"Hola, sobre el cliente con DNI {NIF}, fumador: No"),
    ],
)
async def test_the_dni_and_the_greeting_are_not_taken_for_a_name(subject, body, world):
    ex, _ = await read_document(agent_config("life-uw-agent", {}), "LIFE", mail_pdf(subject, body))
    assert ex.val("tomador") is None and ex.val("nif") == NIF and ex.val("fumador") is False


async def test_the_same_mail_twice_is_joined_once(world):
    world.db.seed(waiting("SOL-2026-1", "fumador"))
    await send(SMOKER)
    assert (await send(SMOKER))["replayed"] and len(world.joined) == 1


# --- Elige una persona -----------------------------------------------------------------
@pytest.mark.parametrize(
    ("cases", "body", "reason"),
    [
        ([waiting("SOL-2026-1", "fumador"), waiting("SOL-2026-2", "imc")], SMOKER, "varios Expedientes"),
        ([waiting("SOL-2026-1", "imc")], SMOKER, "no esperaba estos datos"),
        ([waiting("SOL-2026-1")], SMOKER, "no esperaba estos datos"),
        ([], SMOKER, "ningún Expediente abierto"),
        ([], "Hola, ¿cómo va lo mío?", "No trae referencia"),
        ([], "Seguro de vida. Fumador: No. Es para SOL-2026-404.", "Nombra SOL-2026-404"),
        ([waiting("SOL-2026-1", "fumador")], "Fumador: No", "No trae referencia"),
        ([waiting("SOL-2026-1", "fumador", broker="BRK-NORTE")], SMOKER, "ningún Expediente abierto"),
        ([waiting("SOL-2026-1", "fumador", nif="34567890V")], SMOKER, "ningún Expediente abierto"),
        (
            [waiting("SOL-2026-1", "fumador", broker_reference="ATL-1")],
            f"{SMOKER}\nNuestra referencia: ATL-2",
            "referencia del bróker no es la del Expediente",
        ),
    ],
)
async def test_any_doubt_waits_for_a_person(cases, body, reason, world):
    world.db.seed(*(Case(**{k: v for k, v in vars(c).items() if not k.startswith("_")}) for c in cases))
    r = await send(body)
    assert r["status"] == "UNASSIGNED" and r["case_id"] is None and reason in r["reason"]
    assert not world.started and not world.joined


async def test_a_typo_in_the_dni_joins_nothing(world):
    world.db.seed(waiting("SOL-2026-1", "fumador"))
    assert (await send(SMOKER.replace("23456789D", "23456798D")))["status"] == "UNASSIGNED"


async def test_our_own_request_quoted_below_is_not_an_answer(world):
    world.db.seed(waiting("SOL-2026-1", "fumador"))
    quoted = "\n\nEl lun, Seguros escribió:\n> Para seguir necesitamos:\n> - Fumador (sí o no)\n> SOL-2026-1"
    r = await send(f"Recibido, DNI {NIF}. Lo miro y os digo.{quoted}")
    assert r["status"] == "UNASSIGNED" and "no esperaba" in r["reason"]


async def test_a_case_that_moves_on_does_not_lose_the_mail(world):
    world.db.seed(waiting("SOL-2026-1", "fumador"))
    world.refuse = "El Expediente no espera ninguna respuesta"
    r = await send(SMOKER)
    assert r["status"] == "UNASSIGNED" and "no espera ninguna respuesta" in r["reason"]
    assert (await pending(world))[0]["candidates"][0]["id"] == "SOL-2026-1"


# --- Solicitud nueva ---------------------------------------------------------------------
async def test_a_whole_request_opens_a_case(world):
    text = f"Seguro de vida\nTomador: Lucía Vega\nNIF: {NIF}\nEdad: 36\nFumador: No\nProfesión: Docente"
    assert (await send(text))["case_id"] == "SOL-2026-9"
    assert world.started[0]["kind"] == Kind.LIFE


async def test_a_whole_request_does_not_duplicate_an_open_one(world):
    world.db.seed(waiting("SOL-2026-1", "fumador"))
    text = f"Seguro de vida\nTomador: Lucía Vega\nNIF: {NIF}\nEdad: 36\nFumador: No\nProfesión: Docente"
    r = await send(text)
    assert r["status"] == "UNASSIGNED" and "ya tiene otra abierta" in r["reason"] and not world.started


async def test_a_recognised_pdf_opens_a_case_unless_it_may_be_the_answer(world):
    world.db.seed(waiting("SOL-2026-1"))
    assert (await send("", pdf=life_pdf()))["case_id"] == "SOL-2026-9"
    world.db.seed(waiting("SOL-2026-2", "fumador", nif="34567890V"))
    r = await send("", pdf=life_pdf(nif="34567890V"), id="2")
    assert r["status"] == "UNASSIGNED" and len(world.started) == 1


async def test_the_simulator_always_opens_its_case(world):
    world.db.seed(waiting("SOL-2026-1", "fumador"))
    r = await ingest.receive_email(
        sender="ana@atlas.example", message_id="1", checks={}, files=[("a.pdf", life_pdf())], new=True
    )
    assert r["case_id"] == "SOL-2026-9"


# --- Referencia del bróker ------------------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Nuestra referencia: ATL-77", "ATL-77"),
        ("N/Ref. 2026/0412", "2026/0412"),
        ("nuestra referencia es abc123, gracias", "ABC123"),
        ("Ref. bróker: X-9", "X-9"),
        ("Su referencia: SOL-2026-1", None),
        ("Nuestra referencia SOL-2026-1", None),
        ("Nuestra referencia es la de siempre", None),
    ],
)
async def test_broker_reference(text, found):
    assert (await mail.read(agent_config(registry.MAIL, {}), "Alta", text)).reference == found


@pytest.mark.parametrize("raw", ["", "la-de-siempre", "ATL 77", "ATL-99", "A" * 39 + "77"])
def test_a_reference_must_be_written_and_carry_a_figure(raw):
    assert mail.valid_reference(raw, "Nuestra referencia: ATL-77 o la-de-siempre") is None


# --- La bandeja ---------------------------------------------------------------------------------
async def unassigned(world, *cases: Case, body: str = SMOKER) -> str:
    world.db.seed(*cases)
    return (await send(body))["mail_id"]


async def test_a_person_assigns_it(world):
    mail_id = await unassigned(world, waiting("SOL-2026-1", "imc"))
    async with world.db.session() as s:
        shown = await mails.get_mail(mail_id, s, ANA)
    assert SMOKER in shown["text"] and shown["candidates"][0]["awaiting"] == ["Índice de masa corporal"]
    await mails.assign(mail_id, mails.Assign(case_id="sol-2026-1"), ANA)
    assert world.joined[0][0] == "SOL-2026-1"
    (event,) = events(world, "MAIL_ASSIGNED")
    assert (event.case_id, event.actor) == ("SOL-2026-1", "ana.underwriter")
    with pytest.raises(HTTPException, match="ya está en el Expediente"):
        await mails.assign(mail_id, mails.Assign(case_id="SOL-2026-1"), ANA)


async def test_the_copy_is_erased_once_assigned(world):
    mail_id = await unassigned(world, waiting("SOL-2026-1", "imc"))
    assert mail_id in world.sealed
    await mails.assign(mail_id, mails.Assign(case_id="SOL-2026-1"), ANA)
    assert mail_id not in world.sealed and world.db.rows(select(Mail))[0].content_uri is None


async def test_a_refused_assignment_keeps_the_mail(world):
    mail_id = await unassigned(world, waiting("SOL-2026-1", "imc"))
    world.refuse = "El Expediente no espera ninguna respuesta"
    with pytest.raises(HTTPException, match="no espera"):
        await mails.assign(mail_id, mails.Assign(case_id="SOL-2026-1"), ANA)
    assert (await pending(world))[0]["id"] == mail_id and mail_id in world.sealed


async def test_it_is_never_assigned_to_another_broker(world):
    mail_id = await unassigned(world, waiting("SOL-2026-1", "imc", broker="BRK-NORTE"))
    with pytest.raises(HTTPException, match="otro bróker") as e:
        await mails.assign(mail_id, mails.Assign(case_id="SOL-2026-1"), ANA)
    assert e.value.status_code == 409 and not world.joined


async def test_a_person_opens_a_new_case_with_it(world):
    mail_id = await unassigned(world)
    r = await mails.open_new(mail_id, mails.Open(kind="LIFE"), ANA)
    assert r["case_id"] == "SOL-2026-9" and world.started[0]["kind"] == "LIFE"
    with pytest.raises(HTTPException) as e:
        await mails.open_new(mail_id, mails.Open(kind="CLAIM"), ANA)
    assert e.value.status_code == 403


async def test_a_discarded_mail_can_be_recovered(world):
    mail_id = await unassigned(world, waiting("SOL-2026-1", "imc"))
    async with world.db.session() as s:
        await mails.discard(mail_id, mails.Discard(reason="Publicidad"), s, ANA)
    assert await pending(world) == []
    assert events(world, "MAIL_DISCARDED")[0].details["reason"] == "Publicidad"
    await mails.assign(mail_id, mails.Assign(case_id="SOL-2026-1"), ANA)
    assert world.joined


async def test_an_unrecognised_pdf_waits_with_its_mail(world):
    pdf = letter("Nota", "Documento sin nada reconocible")
    mail_id = (await send(f"Adjunto lo de {NIF}", pdf=pdf))["mail_id"]
    stored = json.loads(world.sealed[mail_id])
    assert base64.b64decode(stored["files"][0]["data"]) == pdf
    async with world.db.session() as s:
        r = await mails.attachment(mail_id, 0, s, ANA)
        assert r.body == pdf


async def test_the_key_follows_the_customer(world):
    """Para que el borrado de datos de un cliente alcance también a sus correos sin asignar."""
    mail_id = await unassigned(world)
    assert world.bound == [(mail_id, customer_ref(NIF))]


async def test_each_role_sees_its_mails(world):
    await unassigned(world, waiting("SOL-2026-1", "imc"))
    assert len(await pending(world, ANA)) == 1
    assert await pending(world, LAURA) == []
    await send("Hola, ¿cómo va lo mío?", id="2")  # sin pistas, lo ve quien trabaja con Expedientes
    assert len(await pending(world, ANA)) == 2
    assert len(await pending(world, LAURA)) == 1
    assert await pending(world, ALEX) == []


async def test_a_candidate_of_another_area_is_only_counted(world):
    await unassigned(world, waiting("SOL-2026-1", "imc"), waiting("CLM-2026-2", kind="CLAIM"))
    (mail,) = await pending(world, LAURA)
    assert [c["id"] for c in mail["candidates"]] == ["CLM-2026-2"] and mail["hidden_candidates"] == 1


# --- La regla, sola --------------------------------------------------------------------------------
def test_a_dni_alone_never_joins():
    v = place([Candidate("SOL-1", "LIFE", (), True)], kind=None, complete=False, pdf=False, identified=True)
    assert v.place == Place.INBOX


def test_an_answered_field_is_no_longer_awaited():
    data = {
        "request": {"fields": ["fumador", "imc"]},
        "extraction": {"fields": {"fumador": {"value": False}}},
    }
    assert awaited("WAITING_BROKER", data) == ["imc"]
    assert awaited("PROCESSING", data) == []
