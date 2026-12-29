"""Generador de PDFs de ejemplo. Datos ficticios, maquetación realista."""

import io
from collections.abc import Callable
from datetime import date
from typing import Any
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import HRFlowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer

from ..lines import form_title, is_line
from ..money import euros
from .formats import MAIL_TITLE

INK = HexColor("#1d2b36")
ACCENT = HexColor("#0f5c63")
H1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, leading=22, textColor=ACCENT)
H2 = ParagraphStyle(
    "h2", fontName="Helvetica-Bold", fontSize=12, leading=16, textColor=INK, spaceBefore=14, spaceAfter=6
)
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=10.5, leading=16, textColor=INK, spaceAfter=8)


def fecha(v: date | str) -> str:
    d = date.fromisoformat(v) if isinstance(v, str) else v
    return d.strftime("%d/%m/%Y")


def _pdf(title: str, d: dict[str, Any], broker: str, pages: list[list[tuple[str, Any]]]) -> bytes:
    """Cada página es una lista de ('h', texto), ('p', texto) o ('kv', (etiqueta, valor)).

    `d["etiquetas"]` cambia el nombre impreso de algunos datos. `d["impreso"]` cambia lo que se
    escribe en una casilla: un texto, "" para dejarla vacía o None para quitar el renglón.
    """
    broker = d.get("broker", broker)
    renamed = d.get("etiquetas", {})
    printed = d.get("impreso", {})
    story: list[Any] = []
    for i, page in enumerate(pages):
        if i:
            story.append(PageBreak())
        else:
            story += [
                Paragraph(title, H1),
                Paragraph(f"Presentado por {broker}. Documento ficticio de demostración.", BODY),
                HRFlowable(width="100%", color=ACCENT, thickness=1),
                Spacer(1, 10),
            ]
        for tag, content in page:
            if tag == "h":
                story.append(Paragraph(content, H2))
            elif tag == "p":
                story.append(Paragraph(content, BODY))
            elif (value := printed.get(content[0], content[1])) is not None:
                story.append(Paragraph(f"<b>{renamed.get(content[0], content[0])}:</b> {value}", BODY))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(HexColor("#6b7780"))
        canvas.drawString(2.2 * cm, 1.3 * cm, title)
        canvas.drawRightString(A4[0] - 2.2 * cm, 1.3 * cm, f"Página {doc.page} de {len(pages)}")
        canvas.restoreState()

    out = io.BytesIO()
    SimpleDocTemplate(
        out,
        pagesize=A4,
        title=title,
        author=broker,
        leftMargin=2.2 * cm,
        rightMargin=2.2 * cm,
        topMargin=2 * cm,
        bottomMargin=2.2 * cm,
        invariant=1,
    ).build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


def property_application(d: dict[str, Any]) -> bytes:
    """`roof_text` permite redactar la cubierta de forma ambigua para bajar la confianza."""
    roof = [("kv", ("Material de cubierta", d["cubierta"]))]
    if d.get("roof_text"):
        roof = [("p", d["roof_text"])]
    return _pdf(
        "Solicitud de seguro multirriesgo Property",
        d,
        "Atlas Correduría",
        [
            [
                ("h", "1. Datos del tomador"),
                ("kv", ("Tomador", d["tomador"])),
                ("kv", ("NIF/CIF", d["nif"])),
                ("kv", ("Contacto", "administracion@cliente.example, tel. 600 123 456")),
                ("kv", ("Fecha de efecto", fecha(d["efecto"]))),
                ("p", "Se solicita cobertura para el riesgo descrito en las páginas siguientes."),
            ],
            [
                ("h", "2. Actividad y ubicación"),
                ("kv", ("Actividad", d["actividad"])),
                ("kv", ("Dirección del riesgo", d["direccion"])),
                ("p", d.get("activity_text", "La actividad se desarrolla en horario diurno, con "
                      "personal propio y accesos controlados.")),
            ],
            [
                ("h", "3. Características constructivas"),
                ("kv", ("Año de construcción", d["anio_construccion"])),
                ("kv", ("Superficie construida", f"{d.get('superficie', 1200)} m2")),
                *roof,
                ("kv", ("Protección contra incendios", d["proteccion"])),
            ],
            [
                ("h", "4. Capitales y coberturas"),
                ("kv", ("Suma asegurada", euros(d["suma_asegurada"]))),
                ("p", "Coberturas solicitadas: incendio, daños por agua, robo y cristales."),
                *([("p", d["extra"])] if d.get("extra") else []),
                *(("kv", pair) for pair in d.get("own", [])),
            ],
        ],
    )  # fmt: skip


def life_application(d: dict[str, Any]) -> bytes:
    return _pdf(
        "Solicitud de seguro de Vida",
        d,
        "Atlas Correduría",
        [
            [
                ("h", "1. Datos de la persona asegurada"),
                ("kv", ("Tomador", d["tomador"])),
                ("kv", ("NIF/CIF", d["nif"])),
                ("kv", ("Edad", f"{d['edad']} años")),
                ("kv", ("Profesión", d["profesion"])),
                ("kv", ("Fecha de efecto", fecha(d["efecto"]))),
            ],
            [
                ("h", "2. Cuestionario de salud"),
                ("kv", ("Fumador", "Sí" if d["fumador"] else "No")),
                ("kv", ("Índice de masa corporal", str(d["imc"]).replace(".", ","))),
                ("kv", ("Antecedentes médicos", d.get("antecedentes", "Ninguno"))),
                *([("p", d["extra"])] if d.get("extra") else []),
                *(("kv", pair) for pair in d.get("own", [])),
            ],
            [
                ("h", "3. Capital"),
                ("kv", ("Capital asegurado", euros(d["capital"]))),
                ("p", "Cobertura solicitada: fallecimiento por cualquier causa."),
            ],
        ],
    )


def endorsement_request(d: dict[str, Any]) -> bytes:
    changes = []
    if d.get("suma_asegurada"):
        changes.append(("kv", ("Nueva suma asegurada", euros(d["suma_asegurada"]))))
    if d.get("cobertura"):
        changes.append(("kv", ("Cobertura adicional", d["cobertura"])))
    if d.get("direccion"):
        changes.append(("kv", ("Nueva dirección del riesgo", d["direccion"])))
    return _pdf(
        "Solicitud de suplemento de póliza",
        d,
        "Norte Brokers",
        [
            [
                ("h", "1. Póliza afectada"),
                ("kv", ("Número de póliza", d["poliza"])),
                ("kv", ("Tomador", d["tomador"])),
                ("kv", ("NIF/CIF", d["nif"])),
                ("kv", ("Fecha de efecto", fecha(d["efecto"]))),
            ],
            [
                ("h", "2. Modificaciones solicitadas"),
                *changes,
                ("p", d.get("motivo", "El cambio responde a la incorporación de nuevo mobiliario "
                      "y equipos informáticos.")),
            ],
        ],
    )  # fmt: skip


def claim_report(d: dict[str, Any]) -> bytes:
    return _pdf(
        "Parte de siniestro",
        d,
        "Atlas Correduría",
        [
            [
                ("h", "1. Identificación"),
                ("kv", ("Número de póliza", d["poliza"])),
                ("kv", ("Asegurado", d["asegurado"])),
                ("kv", ("NIF/CIF", d["nif"])),
                ("kv", ("Fecha de ocurrencia", fecha(d["fecha"]))),
                ("kv", ("Tipo de siniestro", d["tipo"])),
                ("h", "2. Descripción de los hechos"),
                ("p", d["descripcion"]),
            ],
            [
                ("h", "3. Factura de reparación"),
                ("kv", ("Número de factura", d["factura"])),
                ("kv", ("Importe reclamado", euros(d["importe"]))),
                ("h", "4. Datos de pago"),
                ("kv", ("Beneficiario", d["beneficiario"])),
                ("kv", ("IBAN", " ".join(d["iban"][i : i + 4] for i in range(0, 24, 4)))),
            ],
        ],
    )


def letter(title: str, text: str) -> bytes:
    """El texto de un correo como PDF: se guarda, se cita y se enseña igual que un documento."""
    out = io.BytesIO()
    paragraphs = [Paragraph(escape(line), BODY) for line in text.splitlines() if line.strip()]
    SimpleDocTemplate(out, pagesize=A4, title=title, invariant=1).build([Paragraph(title, H1), *paragraphs])
    return out.getvalue()


def mail_pdf(subject: str, body: str) -> bytes:
    """Una solicitud que llega solo por correo: el asunto también puede llevar datos."""
    return letter(MAIL_TITLE, f"{subject.strip()}\n{body.strip()}".strip())


def premium_receipt(d: dict[str, Any]) -> bytes:
    return _pdf(
        "Justificante de transferencia de prima",
        d,
        "Mediación Sur",
        [
            [
                ("h", "Orden de transferencia"),
                ("kv", ("Referencia de póliza o suplemento", d["referencia"])),
                ("kv", ("Ordenante", d["ordenante"])),
                ("kv", ("Importe transferido", euros(d["importe"]))),
                ("kv", ("Fecha de transferencia", fecha(d["fecha"]))),
                ("kv", ("Referencia bancaria", d.get("ref_banco", "TRF-000001"))),
                ("p", "Transferencia ordenada en concepto de pago de prima."),
            ]
        ],
    )


GENERATORS: dict[str, Callable[[dict[str, Any]], bytes]] = {
    "PROPERTY": property_application,
    "LIFE": life_application,
    "ENDORSEMENT": endorsement_request,
    "CLAIM": claim_report,
    "PREMIUM": premium_receipt,
}


def line_application(kind: str) -> Callable[[dict[str, Any]], bytes]:
    """El formulario de un Ramo configurable sale de su definición: no hay que diseñar ninguno."""

    def draw(d: dict[str, Any]) -> bytes:
        return _pdf(
            form_title(kind),
            d,
            "Atlas Correduría",
            [
                [
                    ("h", "1. Datos del tomador"),
                    ("kv", ("Tomador", d["tomador"])),
                    ("kv", ("NIF/CIF", d["nif"])),
                    ("kv", ("Suma asegurada", euros(d["suma_asegurada"]))),
                    *([("kv", ("Fecha de efecto", fecha(d["efecto"])))] if d.get("efecto") else []),
                ],
                [
                    ("h", "2. Datos del riesgo"),
                    *(("kv", pair) for pair in d.get("own", [])),
                    *([("p", d["extra"])] if d.get("extra") else []),
                ],
            ],
        )

    return draw


def generator_of(kind: str) -> Callable[[dict[str, Any]], bytes]:
    return line_application(kind) if is_line(kind) else GENERATORS[kind]


# --- Lo que acompaña a una solicitud ---------------------------------------------
def medical_form(d: dict[str, Any]) -> bytes:
    d = {**d, "impreso": {}}  # lo que la solicitud deja en blanco, aquí está contestado
    return _pdf(
        "Cuestionario médico",
        d,
        "Atlas Correduría",
        [
            [
                ("h", "1. Persona asegurada"),
                ("kv", ("Tomador", d["tomador"])),
                ("kv", ("NIF/CIF", d["nif"])),
                ("h", "2. Datos de salud"),
                ("kv", ("Índice de masa corporal", str(d["imc"]).replace(".", ","))),
                ("kv", ("Antecedentes médicos", d.get("antecedentes", "Ninguno"))),
            ]
        ],
    )


def invoice(d: dict[str, Any]) -> bytes:
    """La emite el taller: lleva su CIF y su fecha, que no son los del siniestro."""
    return _pdf(
        "Factura",
        d,
        d["beneficiario"],
        [
            [
                ("kv", ("Número de factura", d["factura"])),
                ("kv", ("Emisor", d["beneficiario"])),
                ("kv", ("CIF", "B12345674")),
                ("p", "Mano de obra y materiales, según el presupuesto aceptado."),
                ("kv", ("Total a pagar", euros(d["importe"]))),
            ]
        ],
    )


def english_form(d: dict[str, Any]) -> bytes:
    """Un cuestionario médico cuyo título no conoce el código: solo lo reconoce la IA."""
    return _pdf(
        "Health questionnaire",
        d,
        "Fictional International Broker",
        [
            [
                ("kv", ("Applicant", d["tomador"])),
                ("kv", ("ID number", d["nif"])),
                ("p", "Have you ever been treated for high blood pressure? No."),
                ("p", "Are you waiting for the result of any medical test? No."),
            ]
        ],
    )


def conditions(d: dict[str, Any]) -> bytes:
    text = (
        "Este documento describe las coberturas, las exclusiones y los plazos de comunicación del contrato."
    )
    return _pdf("Condiciones generales", d, "Atlas Correduría", [[("p", text)]])


def logo(d: dict[str, Any] | None = None) -> bytes:
    """Un logotipo ficticio, como imagen: su texto no se puede leer como texto del PDF."""
    img = Image.new("RGB", (520, 150), "white")
    draw = ImageDraw.Draw(img)
    draw.ellipse([10, 15, 130, 135], fill="#0f5c63")
    draw.polygon([(70, 35), (110, 110), (30, 110)], fill="#ffe45c")
    draw.rectangle([160, 45, 500, 65], fill="#0f5c63")
    draw.rectangle([160, 85, 400, 97], fill="#6b7780")
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


EXTRAS: dict[str, tuple[str, Callable[[dict[str, Any]], bytes]]] = {
    "medical_form": ("cuestionario_medico.pdf", medical_form),
    "invoice": ("factura.pdf", invoice),
    "english_form": ("health_questionnaire.pdf", english_form),
    "conditions": ("condiciones_generales.pdf", conditions),
    "logo": ("logo.png", logo),
}
