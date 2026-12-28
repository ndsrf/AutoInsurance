"""Lectura de PDFs: texto por página y render con la cita resaltada."""

import io
import re
import threading

import pypdfium2 as pdfium
from PIL import Image, ImageChops, ImageDraw

MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 60
# PDFium no admite hilos: dos lecturas a la vez tumban el proceso entero.
PDFIUM = threading.Lock()


class InvalidDocument(ValueError):
    pass


def inspect(data: bytes) -> int:
    """Control perimetral de adjuntos. Devuelve el número de páginas."""
    if len(data) > MAX_BYTES:
        raise InvalidDocument("El documento supera 15 MB")
    if b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in data:
        raise InvalidDocument("El antivirus ha bloqueado el adjunto")
    if not data.startswith(b"%PDF-"):
        raise InvalidDocument("El adjunto no es un PDF")
    try:
        with PDFIUM, pdfium.PdfDocument(data) as doc:
            n = len(doc)
    except pdfium.PdfiumError as e:
        raise InvalidDocument("PDF dañado o cifrado") from e
    if not 1 <= n <= MAX_PAGES:
        raise InvalidDocument(f"El PDF debe tener entre 1 y {MAX_PAGES} páginas")
    return n


def pages_text(data: bytes) -> list[str]:
    with PDFIUM, pdfium.PdfDocument(data) as doc:
        return [p.get_textpage().get_text_range().replace("\r\n", "\n") for p in doc]


def squash(text: str) -> str:
    return "".join(text.split()).lower()


def contains_quote(page_text: str, quote: str) -> bool:
    """Coincidencia literal salvo espacios. Una cita que corta una cifra («1» de «1.200») no vale."""
    chars = "".join(quote.split())
    if not chars:
        return False
    body = r"\s*".join(re.escape(c) for c in chars)
    return re.search(rf"(?<!\d)(?<!\d[.,]){body}(?![.,]?\d)", page_text, re.IGNORECASE) is not None


def render_page(data: bytes, number: int, quote: str | None = None, scale: float = 1.6) -> bytes:
    with PDFIUM, pdfium.PdfDocument(data) as doc:
        if not 1 <= number <= len(doc):
            raise InvalidDocument("Página inexistente")
        page = doc[number - 1]
        img = page.render(scale=scale).to_pil().convert("RGB")
        if quote:
            img = _highlight(img, page, quote, scale)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def _highlight(img: Image.Image, page: pdfium.PdfPage, quote: str, scale: float) -> Image.Image:
    tp = page.get_textpage()
    text = "".join(tp.get_text_range(i, 1) or " " for i in range(tp.count_chars()))
    keep = [i for i, ch in enumerate(text) if not ch.isspace()]
    start = "".join(text[i] for i in keep).lower().find(squash(quote))
    if start < 0:
        return img
    first, last = keep[start], keep[start + len(squash(quote)) - 1]
    layer = Image.new("RGB", img.size, "white")
    draw = ImageDraw.Draw(layer)
    height = page.get_height()
    for i in range(tp.count_rects(first, last - first + 1)):
        left, bottom, right, top = tp.get_rect(i)
        draw.rectangle(
            [
                (left - 2) * scale,
                (height - top - 2) * scale,
                (right + 2) * scale,
                (height - bottom + 2) * scale,
            ],
            fill="#ffe45c",
        )
    return ImageChops.multiply(img, layer)
