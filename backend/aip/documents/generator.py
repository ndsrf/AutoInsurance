"""Generador de PDFs de ejemplo. Datos ficticios, maquetación realista."""

import io
import random
from collections.abc import Callable
from datetime import date
from typing import Any

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import HRFlowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer

from ..money import euros
from ..samples import SAMPLE_FILES, SCENARIOS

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


def _pdf(title: str, broker: str, pages: list[list[tuple[str, Any]]]) -> bytes:
    """Cada página es una lista de ('h', texto), ('p', texto) o ('kv', (etiqueta, valor))."""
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
            else:
                story.append(Paragraph(f"<b>{content[0]}:</b> {content[1]}", BODY))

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
        d.get("broker", "Atlas Correduría"),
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
            ],
        ],
    )  # fmt: skip


def life_application(d: dict[str, Any]) -> bytes:
    return _pdf(
        "Solicitud de seguro de Vida",
        d.get("broker", "Atlas Correduría"),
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
        d.get("broker", "Norte Brokers"),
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
        d.get("broker", "Atlas Correduría"),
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


def premium_receipt(d: dict[str, Any]) -> bytes:
    return _pdf(
        "Justificante de transferencia de prima",
        d.get("broker", "Mediación Sur"),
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


def sample_pdf(name: str) -> bytes:
    """PDF de `data/samples`: el nombre es la semilla, así que siempre lleva los mismos datos."""
    scenario = SCENARIOS[SAMPLE_FILES[name]]
    return GENERATORS[scenario.kind](scenario.build(random.Random(name)))
