"""Los mismos datos con otra maquetación: para probar que lo distinto se detecta y no se lee mal."""

import io
import random
from collections.abc import Callable
from typing import Any

from PIL import Image
from pypdfium2 import PdfDocument
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

from ..llm.mock import ALIASES
from ..llm.schemas import SPECS
from ..money import euros
from ..samples import SAMPLE_FILES, SCENARIOS
from .generator import BODY, GENERATORS, H1, fecha
from .reader import PDFIUM

TITLES = {
    "PROPERTY": "Petición de cobertura para inmueble · seguro multirriesgo",
    "LIFE": "Cuestionario previo · seguro de vida",
    "ENDORSEMENT": "Cambio en contrato vigente · suplemento",
    "CLAIM": "Comunicación de daños · declaración de siniestro",
    "PREMIUM": "Aviso de abono · justificante de transferencia",
}


def _printed(value: Any, type_: str) -> str:
    if type_ == "money":
        return euros(value)
    if type_ == "date":
        return fecha(value)
    if type_ == "bool":
        return "Sí" if value else "No"
    return str(value).replace(".", ",") if type_ == "number" else str(value)


def table(kind: str, d: dict[str, Any]) -> bytes:
    """Una tabla en una sola página, con otros nombres para los datos."""
    rows = [
        [Paragraph(ALIASES[s.name][0], BODY), Paragraph(_printed(d[s.name], s.type), BODY)]
        for s in SPECS[kind]
        if d.get(s.name) is not None
    ]
    grid = Table(rows, colWidths=[5.5 * cm, 11 * cm])
    grid.setStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")])
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, title=TITLES[kind], invariant=1).build(
        [
            Paragraph(TITLES[kind], H1),
            Paragraph("Documento ficticio de demostración.", BODY),
            Spacer(1, 10),
            grid,
        ]
    )
    return out.getvalue()


def changed(kind: str, d: dict[str, Any]) -> bytes:
    """El formato estándar, pero el bróker ha cambiado el nombre de un dato."""
    critical = [s for s in SPECS[kind] if s.critical]
    spec = next((s for s in critical if s.type == "money"), critical[-1])
    return GENERATORS[kind](d | {"etiquetas": {spec.label: ALIASES[spec.name][0]}})


def scanned(kind: str, d: dict[str, Any]) -> bytes:
    """El formato estándar impreso y escaneado: solo imagen, algo torcida."""
    out = io.BytesIO()
    canvas = Canvas(out, pagesize=A4, invariant=1)
    canvas.setTitle("Documento escaneado")
    with PDFIUM, PdfDocument(GENERATORS[kind](d)) as doc:
        images = [page.render(scale=150 / 72).to_pil().convert("L") for page in doc]
    for img in images:
        tilted = img.rotate(0.6, resample=Image.Resampling.BICUBIC, fillcolor=255)
        canvas.drawImage(ImageReader(tilted), 0, 0, *A4)
        canvas.showPage()
    canvas.save()
    return out.getvalue()


LAYOUTS: dict[str, Callable[[str, dict[str, Any]], bytes]] = {
    "standard": lambda kind, d: GENERATORS[kind](d),
    "changed": changed,
    "table": table,
    "scanned": scanned,
}


def render(layout: str, kind: str, d: dict[str, Any]) -> bytes:
    return LAYOUTS[layout](kind, d)


def sample_pdf(name: str) -> bytes:
    """PDF de `data/samples`: el nombre es la semilla, así que siempre lleva los mismos datos."""
    scenario = SCENARIOS[SAMPLE_FILES[name]]
    return render(scenario.layout, scenario.kind, scenario.build(random.Random(name)))
