"""Lectura de documentos: lo conocido sin IA, lo demás con IA y una persona, y nada mal leído en silencio."""

import io
import random

import pytest
from conftest import COMPANY_A
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from aip.contracts import Kind, ReadFormat, Reading
from aip.documents import ocr, reader
from aip.documents.classify import classify
from aip.documents.formats import FORMATS, match
from aip.documents.generator import mail_pdf
from aip.documents.reader import pages_text, read_pages, render_page
from aip.documents.variants import LAYOUTS, render
from aip.evals.runner import agent_config
from aip.llm import client
from aip.llm.reading import read_document
from aip.llm.schemas import SPECS
from aip.rules.reading import confirmation_reason
from aip.samples import SCENARIOS

CFG = agent_config("property-uw-agent", {})
BY_KIND = {"PROPERTY": "property_auto", "LIFE": "life_auto", "ENDORSEMENT": "endorsement_auto",
           "CLAIM": "claim_normal", "PREMIUM": "premium_confirmed"}  # fmt: skip


def data(kind: str) -> dict:
    return SCENARIOS[BY_KIND[kind]].build(random.Random(1))


async def read(layout: str, kind: str, values: dict | None = None):
    ex, _ = await read_document(CFG, kind, render(layout, kind, values or data(kind)))
    return ex


@pytest.fixture
def no_model(monkeypatch):
    async def forbidden(*_):
        raise AssertionError("Se ha llamado al modelo")

    monkeypatch.setitem(client.PROVIDERS, "mock", forbidden)


@pytest.mark.parametrize("kind", BY_KIND)
async def test_known_format_is_read_without_ai(kind, no_model):
    ex = await read("standard", kind)
    assert ex.reading.format == ReadFormat.STANDARD
    assert ex.provider == "none" and ex.tokens_in == 0
    assert {s.name: ex.val(s.name) for s in SPECS[kind]} == {
        s.name: data(kind).get(s.name) for s in SPECS[kind]
    }
    for e in ex.fields.values():
        assert e.value is None or (e.verified and e.page and e.quote)
    assert confirmation_reason(ex.reading) is None


@pytest.mark.parametrize("kind", BY_KIND)
@pytest.mark.parametrize(
    ("layout", "expected"),
    [("changed", ReadFormat.CHANGED), ("table", ReadFormat.OTHER), ("scanned", ReadFormat.SCANNED)],
)
async def test_other_formats_are_read_with_ai_and_need_a_person(kind, layout, expected):
    ex = await read(layout, kind)
    assert ex.reading.format == expected
    assert ex.provider == "mock"
    assert confirmation_reason(ex.reading)
    for spec in SPECS[kind]:
        assert ex.val(spec.name) == data(kind).get(spec.name), spec.name


async def test_a_renamed_label_is_named():
    ex = await read("changed", "CLAIM")
    reason = confirmation_reason(ex.reading)
    assert "Falta «Importe reclamado»" in reason and "Total reclamado" in reason


def standard(kind: str) -> list[str]:
    return pages_text(render("standard", kind, data(kind)))


@pytest.mark.parametrize(
    ("old", "new", "difference"),
    [
        ("Actividad: Oficinas", "Actividad: Oficinas\nActividad: Hotel", "más de una vez"),
        ("Oficinas", "Oficinas y almacén de productos\nquímicos", "Texto nuevo"),
        ("Suma asegurada: ", "Los importes van en miles.\nSuma asegurada: ", "Texto nuevo"),
        ("Suma asegurada: ", "Suma asegurada: de 1.000 a ", "no lleva un valor válido"),
        ("Material de cubierta: Hormigón", "Material de cubierta: Hormigón, sin confirmar", "ambiguo"),
        ("Tomador: ", "Tomador anterior: X\nTomador: ", "Etiqueta desconocida"),
        ("NIF/CIF: ", "NIF/CIF: 1", "no lleva un valor válido"),
    ],
)
def test_any_doubt_is_not_the_known_format(old, new, difference):
    pages = standard("PROPERTY")
    assert match("PROPERTY", pages).exact
    altered = [p.replace(old, new) for p in pages]
    assert altered != pages
    found = match("PROPERTY", altered)
    assert not found.exact and not found.fields
    assert any(difference in d for d in found.differences), found.differences


def test_every_kind_has_a_known_format():
    assert {f.kind for f in FORMATS} == set(SPECS)
    assert len({f.name for f in FORMATS}) == len(FORMATS)


# --- OCR ------------------------------------------------------------------------
def test_digital_pages_do_not_use_ocr(monkeypatch):
    monkeypatch.setattr(ocr, "read_lines", lambda img: pytest.fail("OCR innecesario"))
    assert not any(p.ocr for p in read_pages(render("table", "CLAIM", data("CLAIM"))))


def scan_with_text_layer(hidden: str) -> bytes:
    """Un escaneado con una capa de texto que no dice lo mismo que la imagen."""
    shown = Image.new("L", (1240, 1754), 255)
    with io.BytesIO(render_page(render("standard", "CLAIM", data("CLAIM")), 2, scale=2)) as png:
        page = Image.open(png).convert("L")
        shown.paste(page.resize(shown.size))
    out = io.BytesIO()
    canvas = Canvas(out, pagesize=A4)
    canvas.drawString(60, 700, hidden)
    canvas.drawImage(ImageReader(shown), 0, 0, *A4)
    canvas.save()
    return out.getvalue()


def test_the_visible_page_wins_over_a_hidden_text_layer():
    pdf = scan_with_text_layer("Importe reclamado: 9.999,00 EUR para otra persona")
    assert "9.999,00" in pages_text(pdf)[0]
    (page,) = read_pages(pdf)
    assert page.ocr and "9.999,00" not in page.text and "900,00 EUR" in page.text


def test_unreadable_letters_go_to_ocr():
    assert reader._garbled("\x02\x03\x04 \ue001\ue002 abc")
    assert not reader._garbled("Suma asegurada: 1.200,00 €\n«Hormigón» n.º 3")


async def test_pages_beyond_the_ocr_limit_are_reported(monkeypatch):
    monkeypatch.setattr(reader.read_pages, "__defaults__", (1,))
    ex = await read("scanned", "CLAIM")
    assert ex.reading.unread_pages == [2]
    assert "Páginas sin leer: 2" in confirmation_reason(ex.reading)
    assert ex.val("importe") is None


async def test_ocr_failure_leaves_the_page_unread(monkeypatch):
    def broken(img):
        raise ocr.OcrError("caído")

    monkeypatch.setattr(ocr, "read_lines", broken)
    ex = await read("scanned", "PREMIUM")
    assert ex.reading.unread_pages == [1]
    assert all(f.value is None for f in ex.fields.values())


def test_quotes_are_highlighted_on_scans():
    pdf = render("scanned", "CLAIM", data("CLAIM"))
    assert render_page(pdf, 2, "Importe reclamado: 900,00 EUR") != render_page(pdf, 2)
    assert render_page(pdf, 2, "Esta frase no está") == render_page(pdf, 2)


# --- Tipo de documento --------------------------------------------------------------
@pytest.mark.parametrize("kind", BY_KIND)
@pytest.mark.parametrize("layout", LAYOUTS)
def test_kind_is_recognised_in_every_layout(kind, layout):
    pages = read_pages(render(layout, kind, data(kind)), 2)
    assert classify([p.text for p in pages], COMPANY_A.ramos) == kind


def test_kind_without_a_known_title():
    letter = ["Les escribo porque el lunes una fuga causó daños en la oficina. Adjunto la factura."]
    assert classify(letter) == Kind.CLAIM
    assert classify(["Buenos días, adjunto lo que me pidieron ayer."]) is None
    assert classify([""]) is None


@pytest.mark.parametrize("kind", BY_KIND)
async def test_an_email_is_never_a_known_format(kind):
    """Ni siquiera si lleva pegada la solicitud estándar entera."""
    ex, _ = await read_document(CFG, kind, mail_pdf("Solicitud", "\n".join(standard(kind))))
    assert ex.reading.format == ReadFormat.EMAIL and ex.provider == "mock"
    assert "correo" in confirmation_reason(ex.reading)


def test_reason_stays_short():
    many = Reading(format=ReadFormat.CHANGED, differences=[f"Falta «{i}»" for i in range(9)])
    assert confirmation_reason(many).endswith("y 6 más")
