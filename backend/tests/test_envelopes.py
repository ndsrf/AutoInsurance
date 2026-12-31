"""Varios documentos en un envío: qué es cada uno, qué aporta y cuándo hay que repartirlo."""

import asyncio
import io
import random

import httpx
import pytest
from conftest import CARLOS, COMPANY_A, LAURA, case_input
from fastapi import HTTPException
from PIL import Image
from sqlalchemy import select
from test_mails import ALEX, ANA, NIF, events, life_pdf, pending, waiting, world  # noqa: F401
from test_requests import ANA as ANA_ID
from test_requests import happened
from test_workflows import APPROVE, rejected, result, reviewing, status

from aip import config, watcher
from aip.contracts import (
    CaseInput,
    Channel,
    DocType,
    DocumentRef,
    Evidence,
    Extraction,
    Kind,
    ReadFormat,
    Reading,
)
from aip.db import Mail
from aip.documents.generator import EXTRAS, letter
from aip.documents.reader import MAX_DOCUMENTS, InvalidDocument, as_pdf, inspect, pages_text, read_pages
from aip.documents.variants import render
from aip.evals.runner import agent_config
from aip.llm.client import from_structured
from aip.llm.mock_language import classify_document
from aip.llm.reading import read_document
from aip.rules import envelope
from aip.rules.envelope import Paper, Part, split
from aip.rules.form import fields
from aip.samples import SCENARIOS
from aip.services.gateway import ingest, mails

live = pytest.mark.asyncio(loop_scope="session")
A = DocType.APPLICATION


def data(scenario: str, **over) -> dict:
    return SCENARIOS[scenario].build(random.Random(1)) | over


def claim_pdf(**over) -> bytes:
    return render("standard", "CLAIM", data("claim_normal", **over))


def extra(name: str, d: dict | None = None) -> bytes:
    return EXTRAS[name][1](d or data("life_medical_form", nif=NIF))


# --- Qué es cada documento ------------------------------------------------------------
@pytest.mark.parametrize("scenario", [s for s in SCENARIOS if SCENARIOS[s].layout != "email"])
def test_every_application_is_recognised(scenario):
    sc = SCENARIOS[scenario]
    pages = [
        p.text for p in read_pages(render(sc.layout, sc.kind, data(scenario), fields(sc.kind, COMPANY_A)), 1)
    ]
    assert classify_document(pages, ramos=COMPANY_A.ramos) == (A, sc.kind)


@pytest.mark.parametrize(
    ("title", "text", "expected"),
    [
        ("Cuestionario médico", "Índice de masa corporal: 23", DocType.MEDICAL),
        ("Informe médico", "Paciente con hipertensión en tratamiento", DocType.MEDICAL),
        ("Informe pericial", "Visitado el inmueble, la cubierta es de teja", DocType.REPORT),
        ("Factura", "Total a pagar: 100,00 EUR por la reparación", DocType.INVOICE),
        ("Condiciones generales", "Del seguro de vida, con sus exclusiones", DocType.NO_DATA),
        ("Hola", "Te paso lo que me pediste el otro día", DocType.OTHER),
    ],
)
def test_supporting_documents_are_told_apart(title, text, expected):
    assert classify_document(pages_text(letter(title, text))) == (expected, None)


def test_a_logo_is_kept_as_a_page_without_data():
    pdf = as_pdf(extra("logo"))
    assert inspect(pdf) == 1
    assert classify_document([p.text for p in read_pages(pdf)]) == (DocType.NO_DATA, None)
    # Sin leer no se puede decir que no lleve nada.
    assert classify_document([""], unread=True) == (DocType.OTHER, None)


def test_a_broken_or_infected_image_is_rejected():
    png = extra("logo")
    with pytest.raises(InvalidDocument, match="dañada"):
        as_pdf(png[:60])
    with pytest.raises(InvalidDocument, match="antivirus"):
        inspect(as_pdf(png + b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE"))


def test_a_huge_image_is_rejected():
    out = io.BytesIO()
    Image.new("1", (9000, 9000)).save(out, "PNG")
    with pytest.raises(InvalidDocument, match="demasiado grande"):
        as_pdf(out.getvalue())


# --- De quién es cada documento ---------------------------------------------------------
def paper(type_: DocType, kind=None, *subjects: str, **identity: str) -> Paper:
    return Paper(type_, kind, frozenset(subjects), identity)


def test_everything_goes_with_the_only_application():
    papers = [paper(DocType.INVOICE, Kind.CLAIM), paper(A, "LIFE", "N1"), paper(DocType.OTHER)]
    assert split(papers) == ([Part("LIFE", (1, 0, 2))], [])


@pytest.mark.parametrize(
    ("other", "parts"),
    [
        (paper(A, "LIFE", "N1", nif="n1"), 1),
        (paper(A, "LIFE", "N1"), 1),
        (paper(A, "LIFE", "N2", nif="n2"), 2),
        (paper(A, "LIFE"), 2),  # sin nada en común no se dan por la misma
        (paper(A, "PROPERTY", "N1", nif="n1"), 2),
    ],
)
def test_two_applications_are_the_same_only_if_nothing_differs(other, parts):
    assert len(split([paper(A, "LIFE", "N1", nif="n1"), other])[0]) == parts


def test_two_properties_of_one_customer_are_two_requests():
    first = paper(A, "PROPERTY", "N1", nif="n1", direccion="calle1")
    assert len(split([first, paper(A, "PROPERTY", "N1", nif="n1", direccion="calle2")])[0]) == 2


def test_a_supporting_document_goes_to_its_customer_or_waits():
    papers = [
        paper(A, "LIFE", "N1"),
        paper(A, "LIFE", "N2"),
        paper(DocType.MEDICAL, "LIFE", "N2"),
        paper(DocType.MEDICAL, "LIFE"),
        paper(DocType.OTHER, None, "N3"),
    ]
    assert split(papers) == ([Part("LIFE", (0,)), Part("LIFE", (1, 2))], [3, 4])


def test_an_invoice_says_nothing_about_the_customer():
    read = from_structured("CLAIM", data("claim_normal"))
    kept = envelope.contribution(DocType.INVOICE, read).fields
    assert set(kept) == {"factura", "importe"}
    assert envelope.contribution(A, read) == read


# --- La entrada ------------------------------------------------------------------------------
async def send(files: list[tuple[str, bytes]], subject: str = "", body: str = "", id: str = "1"):
    return await ingest.receive_email(
        sender="ana@atlas.example",
        message_id=id,
        checks={"SPF": "pass"},
        files=files,
        subject=subject,
        body=body,
    )


async def test_five_documents_open_one_case(world):  # noqa: F811
    r = await send(
        [
            ("condiciones.pdf", extra("conditions")),
            ("cuestionario.pdf", extra("medical_form")),
            ("logo.png", extra("logo")),
            ("solicitud.pdf", life_pdf()),
            ("nota.pdf", letter("Nota", f"Del cliente con DNI {NIF}")),
        ]
    )
    (case,) = world.started
    assert (r["case_id"], case["kind"]) == ("SOL-2026-9", "LIFE")
    assert [(d.filename, d.type) for d in case["documents"]] == [
        ("solicitud.pdf", "APPLICATION"),
        ("condiciones.pdf", "NO_DATA"),
        ("cuestionario.pdf", "MEDICAL"),
        ("logo.png", "NO_DATA"),
        ("nota.pdf", "OTHER"),
    ]


async def test_the_same_document_twice_counts_once(world):  # noqa: F811
    await send([("a.pdf", life_pdf()), ("copia.pdf", life_pdf())])
    assert [d.filename for d in world.started[0]["documents"]] == ["a.pdf"]


async def test_one_bad_document_rejects_the_whole_envelope(world):  # noqa: F811
    with pytest.raises(HTTPException, match="«notas.docx»: El adjunto no es un PDF") as e:
        await send([("a.pdf", life_pdf()), ("notas.docx", b"PK\x03\x04")])
    assert e.value.status_code == 422 and not world.started


async def test_an_envelope_has_limits(world, monkeypatch):  # noqa: F811
    with pytest.raises(HTTPException, match=f"{MAX_DOCUMENTS} documentos"):
        await send([(f"{n}.pdf", b"") for n in range(MAX_DOCUMENTS + 1)])
    with monkeypatch.context() as m, pytest.raises(HTTPException, match="0 MB"):
        m.setattr(ingest, "MAX_TOTAL_BYTES", 10)
        await send([("a.pdf", life_pdf())])
    with monkeypatch.context() as m, pytest.raises(HTTPException, match="4 páginas"):
        m.setattr(ingest, "MAX_TOTAL_PAGES", 4)
        await send([("a.pdf", life_pdf()), ("b.pdf", claim_pdf())])
    assert not world.started


async def test_a_reply_may_bring_several_documents(world):  # noqa: F811
    world.db.seed(waiting("SOL-2026-1", "imc"))
    files = [("cuestionario.pdf", extra("medical_form")), ("condiciones.pdf", extra("conditions"))]
    r = await send(files, subject="RE: SOL-2026-1", body="Aquí va")
    assert r["status"] == "REPLY_JOINED"
    documents = world.joined[0][1].documents
    assert [(d.filename, d.type) for d in documents] == [
        ("correo.pdf", None),
        ("cuestionario.pdf", "MEDICAL"),
        ("condiciones.pdf", "NO_DATA"),
    ]


# --- Dos solicitudes en un envío --------------------------------------------------------------
async def two(world, channel: Channel = Channel.EMAIL) -> str:  # noqa: F811
    claim = data("claim_normal")
    files = [
        ("vida.pdf", life_pdf()),
        ("parte.pdf", claim_pdf()),
        ("factura.pdf", extra("invoice", claim)),
        ("cuestionario.pdf", extra("medical_form")),
        ("nota.pdf", letter("Nota", "Os mando todo junto, gracias por la ayuda")),
    ]
    if channel == Channel.EMAIL:
        r = await send(files)
    else:
        r = await ingest.submit(channel=channel, broker_id="BRK-ATLAS", files=files, key="k")
    assert r["case_id"] is None and "2 solicitudes distintas" in r["reason"] and not world.started
    return r["mail_id"]


async def shown(world, mail_id: str, who) -> dict:  # noqa: F811
    async with world.db.session() as s:
        return await mails.get_mail(mail_id, s, who)


async def test_two_requests_wait_with_a_proposal(world):  # noqa: F811
    mail_id = await two(world)
    ana, laura = await shown(world, mail_id, ANA), await shown(world, mail_id, LAURA)
    assert [(f["filename"], f["part"]) for f in ana["files"]] == [
        ("vida.pdf", 0),
        ("cuestionario.pdf", 0),
        ("nota.pdf", None),
    ]
    assert [(f["filename"], f["part"]) for f in laura["files"]] == [
        ("parte.pdf", 1),
        ("factura.pdf", 1),
        ("nota.pdf", None),
    ]
    assert ana["hidden_files"] == laura["hidden_files"] == 2
    assert await pending(world, ALEX) == []


async def test_each_area_only_opens_its_documents(world):  # noqa: F811
    mail_id = await two(world)
    medical = next(f["number"] for f in (await shown(world, mail_id, ANA))["files"] if f["type"] == "MEDICAL")
    async with world.db.session() as s:
        assert (await mails.attachment(mail_id, medical, s, ANA)).media_type == "application/pdf"
        with pytest.raises(HTTPException) as e:
            await mails.attachment(mail_id, medical, s, LAURA)
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        await mails.split_mail(mail_id, mails.Split(parts=[{"files": [medical], "kind": "CLAIM"}]), LAURA)
    assert e.value.status_code == 403
    with pytest.raises(HTTPException, match="otra área"):
        await mails.open_new(mail_id, mails.Open(kind="CLAIM"), LAURA)
    async with world.db.session() as s:
        with pytest.raises(HTTPException, match="otra área"):
            await mails.discard(mail_id, mails.Discard(reason="No es nuestro"), s, LAURA)
    assert not world.started


@pytest.mark.parametrize("channel", [Channel.EMAIL, Channel.API_DOC])
async def test_each_area_confirms_its_part(world, channel):  # noqa: F811
    mail_id = await two(world, channel)
    mine = [f["number"] for f in (await shown(world, mail_id, ANA))["files"]]
    await mails.split_mail(mail_id, mails.Split(parts=[{"files": mine, "kind": "LIFE"}]), ANA)
    first = world.started[0]
    assert (first["kind"], first["channel"]) == ("LIFE", channel)
    assert [d.filename for d in first["documents"]] == ["vida.pdf", "cuestionario.pdf", "nota.pdf"]
    assert mail_id in world.sealed  # queda la parte de siniestros
    assert await pending(world, ANA) == [] and len(await pending(world, LAURA)) == 1
    with pytest.raises(HTTPException) as e:
        await mails.split_mail(mail_id, mails.Split(parts=[{"files": mine, "kind": "LIFE"}]), CARLOS)
    assert e.value.status_code in (403, 409) and len(world.started) == 1
    rest = [f["number"] for f in (await shown(world, mail_id, LAURA))["files"] if not f["case_id"]]
    await mails.split_mail(mail_id, mails.Split(parts=[{"files": rest, "kind": "CLAIM"}]), LAURA)
    assert [d.filename for d in world.started[1]["documents"]] == ["parte.pdf", "factura.pdf"]
    assert mail_id not in world.sealed and await pending(world, LAURA) == []
    assert len(world.db.rows(select(Mail))[0].parts) == 2 and len(events(world, "MAIL_ASSIGNED")) == 2


async def test_a_person_can_say_they_are_one(world):  # noqa: F811
    files = [("a.pdf", life_pdf()), ("b.pdf", life_pdf(nif="34567890V"))]
    mail_id = (await send(files))["mail_id"]
    await mails.open_new(mail_id, mails.Open(kind="LIFE"), ANA)
    assert len(world.started) == 1 and len(world.started[0]["documents"]) == 2


async def test_a_failure_half_way_keeps_the_rest(world):  # noqa: F811
    world.db.seed(waiting("SOL-2026-1", "imc"))
    files = [("a.pdf", life_pdf()), ("b.pdf", life_pdf(nif="34567890V"))]
    mail_id = (await send(files))["mail_id"]
    world.refuse = "El Expediente no espera ninguna respuesta"
    parts = [{"files": [0], "kind": "LIFE"}, {"files": [1], "case_id": "SOL-2026-1"}]
    with pytest.raises(HTTPException, match=r"solo en parte \(SOL-2026-9\)"):
        await mails.split_mail(mail_id, mails.Split(parts=parts), ANA)
    left = (await shown(world, mail_id, ANA))["files"]
    assert [(f["filename"], f["case_id"]) for f in left] == [("a.pdf", "SOL-2026-9"), ("b.pdf", None)]
    with pytest.raises(HTTPException, match="ya está repartido"):
        await mails.split_mail(mail_id, mails.Split(parts=parts), ANA)
    assert len(world.started) == 1


async def test_a_reply_with_another_request_is_not_joined(world):  # noqa: F811
    world.db.seed(waiting("SOL-2026-1", "imc"))
    files = [("cuestionario.pdf", extra("medical_form")), ("parte.pdf", claim_pdf())]
    r = await send(files, subject="RE: SOL-2026-1")
    assert r["status"] == "UNASSIGNED" and "también trae una solicitud distinta" in r["reason"]
    assert not world.joined and not world.started


# --- Juntar los datos ---------------------------------------------------------------------------
def ref(name: str, type_: DocType = A) -> DocumentRef:
    return DocumentRef(uri=f"s3://pruebas/{name}", sha256="0", filename=name, pages=1, type=type_)


async def begin(h, kind: str, reads: dict[str, Extraction], *extras: tuple[str, DocType]):
    h.world.read = reads
    inp: CaseInput = case_input(kind, "SOL", {})
    inp.structured, inp.document = None, ref("principal.pdf")
    inp.attachments = [ref(*e) for e in extras]
    name = {"LIFE": "LineUnderwritingWorkflow", "CLAIM": "ClaimsProcessingWorkflow"}[kind]
    return await h.start(name, inp, inp.case_id)


async def read(kind: str, pdf: bytes) -> Extraction:
    agent = {"LIFE": "life-uw-agent", "CLAIM": "claims-agent"}[kind]
    return (await read_document(agent_config(agent, {}), kind, pdf, specs=fields(kind, COMPANY_A)))[0]


def extracted(h) -> dict:
    return next(p.data for p in h.world.patches if p.event == "DATA_EXTRACTED")


@live
async def test_the_medical_form_fills_what_the_application_leaves_blank(harness):
    d = data("life_medical_form")
    reads = {
        "principal.pdf": await read("LIFE", render("standard", "LIFE", d, fields("LIFE", COMPANY_A))),
        "form.pdf": await read("LIFE", extra("medical_form", d)),
    }
    assert reads["principal.pdf"].val("imc") is None
    case = await begin(harness, "LIFE", reads, ("form.pdf", DocType.MEDICAL), ("cg.pdf", DocType.NO_DATA))
    await reviewing(harness, case)
    found = extracted(harness)
    values = found["extraction"]["fields"]
    assert (values["imc"]["value"], values["imc"]["source"]) == (23.4, 1)
    assert values["nif"]["source"] == 0 and found["extraction"]["conflicts"] == {}
    assert found["replies"][0]["fields"] == ["imc", "antecedentes"] and found["replies"][1]["fields"] == []
    assert "cg.pdf" not in harness.world.opened  # lo que no lleva datos no se lee
    why = " ".join(harness.world.reasons())
    assert "Confirma Índice de masa corporal, Antecedentes médicos: sale de «form.pdf»" in why
    assert "un documento médico" in why
    await harness.update(case, ANA_ID, "submit_decision", APPROVE)
    assert (await result(case)).status == "PENDING_SIGNATURE"


@live
async def test_a_matching_invoice_does_not_stop_a_payment(harness):
    d = data("claim_normal")
    reads = {
        "principal.pdf": await read("CLAIM", render("standard", "CLAIM", d)),
        "f.pdf": await read("CLAIM", extra("invoice", d)),
    }
    case = await begin(harness, "CLAIM", reads, ("f.pdf", DocType.INVOICE), ("logo.png", DocType.NO_DATA))
    assert (await result(case)).status == "PAYMENT_PENDING"
    assert harness.world.payouts[0].amount > 0


@live
async def test_an_invoice_for_another_amount_does(harness):
    d = data("claim_normal")
    reads = {
        "principal.pdf": from_structured("CLAIM", d),
        "f.pdf": await read("CLAIM", extra("invoice", d | {"importe": d["importe"] + 500})),
    }
    case = await begin(harness, "CLAIM", reads, ("f.pdf", DocType.INVOICE))
    await reviewing(harness, case)
    assert extracted(harness)["extraction"]["fields"]["importe"]["value"] == d["importe"]
    assert "Importe reclamado: los documentos del envío no coinciden" in harness.world.reasons()
    assert "Elige antes" in await rejected(harness, case, LAURA, APPROVE)
    await case.terminate()


@live
@pytest.mark.parametrize("reading", [None, Extraction(fields={"importe": Evidence()})])
async def test_an_invoice_that_cannot_be_checked_waits(harness, reading):
    reads = {"principal.pdf": from_structured("CLAIM", data("claim_normal"))}
    if reading:
        reads["f.pdf"] = reading
    case = await begin(harness, "CLAIM", reads, ("f.pdf", DocType.INVOICE))
    await reviewing(harness, case)
    expected = "No se ha podido cotejar" if reading else "está sin leer"
    assert expected in " ".join(harness.world.reasons())
    await case.terminate()


@live
@pytest.mark.parametrize("type_", [DocType.MEDICAL, DocType.REPORT, DocType.OTHER])
async def test_what_no_field_collects_is_seen_by_a_person(harness, type_):
    whole = from_structured("LIFE", data("life_auto"), fields("LIFE", COMPANY_A))
    empty = Extraction(reading=Reading(format=ReadFormat.OTHER))
    case = await begin(harness, "LIFE", {"principal.pdf": whole, "x.pdf": empty}, ("x.pdf", type_))
    await reviewing(harness, case)
    assert "míralo antes de decidir" in harness.world.reasons()[0]
    await case.terminate()


@live
async def test_a_document_without_data_changes_nothing(harness):
    reads = {"principal.pdf": from_structured("LIFE", data("life_auto"), fields("LIFE", COMPANY_A))}
    case = await begin(harness, "LIFE", reads, ("cg.pdf", DocType.NO_DATA))
    await status(case, "OFFER_SENT")
    assert harness.world.opened == ["principal.pdf"]


@live
async def test_the_broker_is_not_asked_for_what_came_in_another_document(harness):
    d = data("life_medical_form")
    reads = {"principal.pdf": await read("LIFE", render("standard", "LIFE", d, fields("LIFE", COMPANY_A)))}
    case = await begin(harness, "LIFE", reads)
    await happened(harness, "INFO_REQUESTED_AUTOMATICALLY")  # sin el cuestionario, sí
    await case.terminate()


# --- SFTP ----------------------------------------------------------------------------------------
async def test_a_folder_is_one_envelope(tmp_path, monkeypatch):
    sent = []

    def gateway(request: httpx.Request) -> httpx.Response:
        sent.append(request.read())
        return httpx.Response(202, json={})

    monkeypatch.setattr(config, "INGEST_TOKEN", "t")
    folder = tmp_path / "BRK-ATLAS" / "SOL-2026-1 documentos"
    folder.mkdir(parents=True)
    (folder.parent / "suelto.pdf").write_bytes(b"uno")
    (folder / "a.pdf").write_bytes(b"dos")
    (folder / "logo.png").write_bytes(b"tres")
    (folder.parent / "vacía").mkdir()
    assert {p.name for p in watcher.pending(tmp_path)} == {"suelto.pdf", "SOL-2026-1 documentos"}
    async with httpx.AsyncClient(transport=httpx.MockTransport(gateway)) as client:
        await watcher.process(client, folder)
    assert len(sent) == 1 and b"a.pdf" in sent[0] and b"logo.png" in sent[0] and b"SOL-2026-1" in sent[0]
    assert {p.name for p in watcher.pending(tmp_path)} == {"suelto.pdf"}
    assert (folder.parent / "procesados" / folder.name / "a.pdf").exists()


def test_a_folder_still_being_copied_waits(tmp_path):
    folder = tmp_path / "BRK-ATLAS" / "envío"
    folder.mkdir(parents=True)
    (folder / "a.pdf").write_bytes(b"uno")
    (folder / ".b.pdf.part").write_bytes(b"medio")
    assert watcher.pending(tmp_path) == []


async def test_a_folder_waits_longer_than_a_file(tmp_path, monkeypatch):
    """Entre un fichero y el siguiente hay una pausa: con dos lecturas iguales no basta."""
    folder = tmp_path / "BRK-ATLAS" / "envío"
    folder.mkdir(parents=True)
    (folder / "a.pdf").write_bytes(b"uno")
    (folder.parent / "suelto.pdf").write_bytes(b"dos")
    (folder.parent / "procesados").mkdir()
    order, rounds = [], 0

    async def process(client, path):
        order.append((path.name, rounds))
        path.rename(folder.parent / "procesados" / path.name)

    async def tick(_):
        nonlocal rounds
        rounds += 1
        if rounds > 8:
            raise asyncio.CancelledError

    monkeypatch.setattr(config, "SFTP_DIR", str(tmp_path))
    monkeypatch.setattr(watcher, "process", process)
    monkeypatch.setattr(watcher.asyncio, "sleep", tick)
    with pytest.raises(asyncio.CancelledError):
        await watcher.main()
    assert order == [("suelto.pdf", watcher.STEADY), ("envío", watcher.STEADY_FOLDER)]
