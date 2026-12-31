"""Los mismos datos con otra maquetación: para probar que lo distinto se detecta y no se lee mal."""

import io
import random
from collections.abc import Callable, Sequence
from typing import Any

from PIL import Image
from pypdfium2 import PdfDocument
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Image as Picture
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

from ..lines import form_title, is_line
from ..llm.mock import ALIASES
from ..llm.schemas import FieldSpec, specs_of
from ..money import euros
from ..samples import EXTRA_FILES, SAMPLE_FILES, SCENARIOS
from .generator import ACCENT, BODY, EXTRAS, H1, fecha, generator_of, letter, logo, mail_pdf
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


def cells_of(name: str, type_: str, d: dict[str, Any]) -> list[tuple[str, str]]:
    """Lo que un impreso ajeno pone para un dato. Con `celdas`, algo más o algo distinto."""
    if other := d.get("celdas", {}).get(name):
        return other
    return [] if d.get(name) is None else [(ALIASES[name][0], _printed(d[name], type_))]


def _logo() -> Picture:
    """Un logotipo ficticio, como imagen: su texto no se puede leer como texto del PDF."""
    picture = Picture(io.BytesIO(logo()), width=5.2 * cm, height=1.5 * cm)
    picture.hAlign = "LEFT"
    return picture


def table(kind: str, d: dict[str, Any], with_logo: bool = False) -> bytes:
    """Una tabla en una sola página, con otros nombres para los datos."""
    rows = [
        [Paragraph(label, BODY), Paragraph(value, BODY)]
        for s in specs_of(kind)
        for label, value in cells_of(s.name, s.type, d)
    ]
    rows += [[Paragraph(label, BODY), Paragraph(value, BODY)] for label, value in d.get("own", [])]
    title = TITLES.get(kind) or f"Petición de cobertura · {form_title(kind).lower()}"
    grid = Table(rows, colWidths=[5.5 * cm, 11 * cm])
    grid.setStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")])
    if with_logo:
        grid.setStyle(
            [("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke), ("LINEABOVE", (0, 0), (-1, 0), 2, ACCENT)]
        )
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, title=title, invariant=1).build(
        [
            *([_logo(), Spacer(1, 14)] if with_logo else []),
            Paragraph(title, H1),
            Paragraph("Documento ficticio de demostración.", BODY),
            Spacer(1, 10),
            grid,
        ]
    )
    return out.getvalue()


def prose(kind: str, d: dict[str, Any]) -> tuple[str, str]:
    """Asunto y texto con los datos en frases, sin casillas ni tablas."""
    p = {s.name: _printed(d[s.name], s.type) for s in specs_of(kind) if d.get(s.name) is not None}
    if kind == "PROPERTY":
        return "Solicitud de seguro multirriesgo", (
            f"Buenos días:\n\nQuiero asegurar el local de la empresa {p['tomador']}, CIF {p['nif']}, que se dedica "
            f"a {p['actividad'].lower()}. El edificio está situado en {p['direccion']}. Fue construido en "
            f"{p['anio_construccion']} y ocupa {p['superficie']} metros cuadrados. La cubierta es de "
            f"{p['cubierta'].lower()} y cuenta con {p['proteccion'].lower()}.\n\nLa suma asegurada sería de "
            f"{p['suma_asegurada']}, con efecto desde el {p['efecto']}.\n\nUn saludo."
        )
    if kind == "LIFE":
        more = "".join(f"{label}: {value}\n" for label, value in d.get("own", []))
        more += "\n" if more else ""
        smokes = "Sí, fuma" if d["fumador"] else "No fuma"
        return "Alta de un seguro de vida", (
            f"Hola:\n\nOs paso los datos para un seguro de vida a nombre de {p['tomador']}, DNI {p['nif']}. Tiene "
            f"{p['edad']} años y trabaja como {p['profesion'].lower()}. {smokes}, su índice de masa corporal es "
            f"{p['imc']} y, en cuanto a antecedentes médicos, {p['antecedentes'].lower()}.\n\nEl capital que necesita "
            f"es de {p['capital']}, a partir del {p['efecto']}.\n\n{more}Gracias."
        )
    if is_line(kind):
        rows = [(s.label, p[s.name]) for s in specs_of(kind) if s.name in p]
        lines = "\n".join(f"{label}: {value}" for label, value in [*rows, *d.get("own", [])])
        return form_title(kind), f"Buenos días:\n\nOs envío los datos del cliente.\n\n{lines}\n\nUn saludo."
    if kind == "CLAIM":
        account = " ".join(d["iban"][i : i + 4] for i in range(0, 24, 4))
        return "Declaración de siniestro", (
            f"Buenas tardes:\n\nOs comunico un siniestro de la póliza {p['poliza']}, a nombre de {p['asegurado']}, "
            f"CIF {p['nif']}. Fueron {p['tipo'].lower()} y ocurrió el {p['fecha']}. {p['descripcion']}\n\n"
            f"La factura {p['factura']} asciende a {p['importe']}. Hay que pagar a {p['beneficiario']}, en la "
            f"cuenta {account}.\n\nQuedo a la espera."
        )
    if kind == "ENDORSEMENT":
        extra = f" y añadir la cobertura de {p['cobertura'].lower()}" if d.get("cobertura") else ""
        return "Suplemento de póliza", (
            f"Hola:\n\nLa empresa {p['tomador']}, CIF {p['nif']}, quiere modificar la póliza {p['poliza']}: subir la "
            f"suma asegurada hasta {p['suma_asegurada']}{extra}, con efecto desde el {p['efecto']}.\n\nGracias."
        )
    return "Justificante de transferencia de la prima", (
        f"Buenos días:\n\nLa transferencia de la prima de {p['referencia']} fue ordenada por {p['ordenante']} con "
        f"fecha {p['fecha']}. Se han transferido {p['importe']}, operación {p['ref_banco']}.\n\nUn saludo."
    )


def written_letter(kind: str, d: dict[str, Any]) -> bytes:
    """Una carta: los datos van en párrafos."""
    return letter(*prose(kind, d))


def email(kind: str, d: dict[str, Any]) -> bytes:
    """Un correo sin adjuntos, tal como lo guarda la entrada."""
    return mail_pdf(*prose(kind, d))


def changed(kind: str, d: dict[str, Any]) -> bytes:
    """El formato estándar, pero el bróker ha cambiado el nombre de un dato."""
    critical = [s for s in specs_of(kind) if s.critical]
    spec = next((s for s in critical if s.type == "money"), critical[-1])
    return generator_of(kind)(d | {"etiquetas": {spec.label: ALIASES[spec.name][0]}})


def scanned(kind: str, d: dict[str, Any]) -> bytes:
    """El formato estándar impreso y escaneado: solo imagen, algo torcida."""
    out = io.BytesIO()
    canvas = Canvas(out, pagesize=A4, invariant=1)
    canvas.setTitle("Documento escaneado")
    with PDFIUM, PdfDocument(generator_of(kind)(d)) as doc:
        images = [page.render(scale=150 / 72).to_pil().convert("L") for page in doc]
    for img in images:
        tilted = img.rotate(0.6, resample=Image.Resampling.BICUBIC, fillcolor=255)
        canvas.drawImage(ImageReader(tilted), 0, 0, *A4)
        canvas.showPage()
    canvas.save()
    return out.getvalue()


LAYOUTS: dict[str, Callable[[str, dict[str, Any]], bytes]] = {
    "standard": lambda kind, d: generator_of(kind)(d),
    "changed": changed,
    "table": table,
    "scanned": scanned,
    "logo_table": lambda kind, d: table(kind, d, with_logo=True),
    "letter": written_letter,
    "email": email,
}


def with_own(kind: str, d: dict[str, Any], own: Sequence[FieldSpec]) -> dict[str, Any]:
    """Añade, ya escritos, los datos que son de la Compañía."""
    known = {s.name for s in specs_of(kind)}
    printed = [
        (f.label, _printed(d[f.name], f.type))
        for f in own
        if f.name not in known and d.get(f.name) is not None
    ]
    return d | {"own": printed}


def render(layout: str, kind: str, d: dict[str, Any], own: Sequence[FieldSpec] = ()) -> bytes:
    """`own`: los campos de la Compañía."""
    return LAYOUTS[layout](kind, with_own(kind, d, own))


def extras(names: tuple[str, ...], d: dict[str, Any]) -> list[tuple[str, bytes]]:
    """Los documentos que acompañan a la solicitud: nombre y contenido."""
    return [(EXTRAS[name][0], EXTRAS[name][1](d)) for name in names]


def sample_pdf(name: str, own: Sequence[FieldSpec] = ()) -> bytes:
    """Fichero de `data/samples`: el nombre es la semilla, así que siempre lleva los mismos datos."""
    main, extra = EXTRA_FILES.get(name, (name, ""))
    scenario = SCENARIOS[SAMPLE_FILES[main]]
    data = scenario.build(random.Random(main))
    return EXTRAS[extra][1](data) if extra else render(scenario.layout, scenario.kind, data, own)
