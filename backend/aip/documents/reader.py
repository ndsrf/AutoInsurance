"""Lectura de PDFs: texto por página, con OCR si hace falta, y render con la cita resaltada."""

import io
import re
import threading
import unicodedata
from dataclasses import dataclass

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageChops, ImageDraw

from . import ocr

MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 60
# De todo un envío.
MAX_DOCUMENTS = 10
MAX_TOTAL_BYTES = 40 * 1024 * 1024
MAX_TOTAL_PAGES = 100
MAX_PIXELS = 40_000_000
IMAGES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")
MAX_OCR_PAGES = 12  # cabe en el plazo de la lectura, también con la máquina cargada
OCR_SCALE = 200 / 72
EICAR = b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE"
# PDFium no admite hilos: dos lecturas a la vez tumban el proceso entero.
PDFIUM = threading.Lock()


class InvalidDocument(ValueError):
    pass


def as_pdf(data: bytes) -> bytes:
    """Una foto o un logotipo adjunto se guarda como PDF de una página. Lo demás queda como está."""
    if not data.startswith(IMAGES) or EICAR in data or len(data) > MAX_BYTES:
        return data
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as img:
            if img.width * img.height > MAX_PIXELS:
                raise InvalidDocument("La imagen es demasiado grande")
            # Sin transparencia ni metadatos.
            flat = Image.new("RGB", img.size, "white")
            rgba = img.convert("RGBA")
            flat.paste(rgba, mask=rgba.getchannel("A"))
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as e:
        raise e if isinstance(e, InvalidDocument) else InvalidDocument("Imagen dañada") from e
    out = io.BytesIO()
    flat.save(out, "PDF", resolution=max(flat.size) / 11.0)
    return out.getvalue()


def inspect(data: bytes) -> int:
    """Control perimetral de adjuntos. Devuelve el número de páginas."""
    if len(data) > MAX_BYTES:
        raise InvalidDocument("El documento supera 15 MB")
    if EICAR in data:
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
    """Solo la capa de texto, sin OCR."""
    with PDFIUM, pdfium.PdfDocument(data) as doc:
        return [p.get_textpage().get_text_range().replace("\r\n", "\n") for p in doc]


@dataclass(frozen=True)
class Page:
    text: str
    ocr: bool = False
    unread: bool = False


def read_pages(data: bytes, max_ocr: int = MAX_OCR_PAGES) -> list[Page]:
    """Texto de cada página. Las que no lo llevan de forma fiable pasan por OCR.

    Las que superan `max_ocr`, o cuyo OCR falla, quedan marcadas como no leídas.
    """
    pages: list[Page] = []
    used = 0
    with PDFIUM, pdfium.PdfDocument(data) as doc:
        count = len(doc)
    for index in range(count):
        # El candado se suelta entre páginas: el OCR es lento y no usa PDFium.
        with PDFIUM, pdfium.PdfDocument(data) as doc:
            page = doc[index]
            text = page.get_textpage().get_text_range().replace("\r\n", "\n")
            img = None
            if scanned := _needs_ocr(page, text):
                used += 1
                if used <= max_ocr:
                    img = page.render(scale=OCR_SCALE).to_pil().convert("L")
        if not scanned:
            pages.append(Page(text))
        elif img is None:
            pages.append(Page("", ocr=True, unread=True))
        else:
            try:
                pages.append(Page(ocr.text_of(ocr.read_lines(img)), ocr=True))
            except ocr.OcrError:
                pages.append(Page("", ocr=True, unread=True))
    return pages


def _needs_ocr(page: pdfium.PdfPage, text: str) -> bool:
    """Sin texto, con letras ilegibles o tapada por una imagen: lo que se ve no es lo que se lee."""
    objects = list(page.get_objects(max_depth=3))
    if len("".join(text.split())) < 20:
        return bool(objects)
    if _garbled(text):
        return True
    area = page.get_width() * page.get_height()
    for obj in objects:
        if obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE:
            left, bottom, right, top = obj.get_bounds()
            if abs((right - left) * (top - bottom)) > area / 2:
                return True
    return False


def _garbled(text: str) -> bool:
    """Una fuente sin tabla de caracteres da símbolos en vez de letras."""
    chars = [c for c in text if not c.isspace()]
    bad = sum(c == "\ufffd" or unicodedata.category(c) in ("Cc", "Co", "Cn") for c in chars)
    return bad > len(chars) / 20


def squash(text: str) -> str:
    return "".join(text.split()).lower()


def _quote_pattern(quote: str) -> re.Pattern[str] | None:
    chars = "".join(quote.split())
    if not chars:
        return None
    body = r"\s*".join(re.escape(c) for c in chars)
    return re.compile(rf"(?<!\d)(?<!\d[.,]){body}(?![.,]?\d)", re.IGNORECASE)


def contains_quote(page_text: str, quote: str) -> bool:
    """Coincidencia literal salvo espacios. Una cita que corta una cifra («1» de «1.200») no vale."""
    pattern = _quote_pattern(quote)
    return pattern is not None and pattern.search(page_text) is not None


def position_of(text: str, quote: str) -> int | None:
    """Dónde empieza la cita, con los mismos márgenes que `contains_quote`."""
    pattern = _quote_pattern(quote)
    m = pattern.search(text) if pattern else None
    return m.start() if m else None


def whole_phrases(page_text: str, quote: str) -> list[str]:
    """Cada sitio donde está la cita, sin palabras cortadas y hasta el final de su frase o renglón."""
    if not (pattern := _quote_pattern(quote)):
        return []
    out = []
    for m in pattern.finditer(page_text):
        start = m.start()
        while start and page_text[start - 1].isalnum():
            start -= 1
        rest = re.match(r"[^\n.;]*", page_text[m.end() :])
        out.append(page_text[start : m.end()] + (rest.group() if rest else ""))
    return out


def render_page(data: bytes, number: int, quote: str | None = None, scale: float = 1.6) -> bytes:
    with PDFIUM, pdfium.PdfDocument(data) as doc:
        if not 1 <= number <= len(doc):
            raise InvalidDocument("Página inexistente")
        page = doc[number - 1]
        img = page.render(scale=scale).to_pil().convert("RGB")
        scan = None
        if quote:
            if _needs_ocr(page, page.get_textpage().get_text_range()):
                scan = page.render(scale=OCR_SCALE).to_pil().convert("L")
            else:
                img = _highlight(img, page, quote, scale)
    if quote and scan:
        img = _highlight_scan(img, scan, quote, scale / OCR_SCALE)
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
    height = page.get_height()
    boxes = []
    for i in range(tp.count_rects(first, last - first + 1)):
        left, bottom, right, top = tp.get_rect(i)
        boxes.append((left * scale, (height - top) * scale, right * scale, (height - bottom) * scale))
    return _paint(img, boxes, 2 * scale)


def _highlight_scan(img: Image.Image, scan: Image.Image, quote: str, ratio: float) -> Image.Image:
    try:
        words = [w for line in ocr.read_lines(scan) for w in line]
    except ocr.OcrError:
        return img
    owner = [i for i, w in enumerate(words) for _ in squash(w.text)]
    start = "".join(squash(w.text) for w in words).find(squash(quote))
    if start < 0:
        return img
    found = words[owner[start] : owner[start + len(squash(quote)) - 1] + 1]
    return _paint(img, [tuple(v * ratio for v in w.box) for w in found], 3)


def _paint(img: Image.Image, boxes: list[tuple[float, ...]], margin: float) -> Image.Image:
    layer = Image.new("RGB", img.size, "white")
    draw = ImageDraw.Draw(layer)
    for left, top, right, bottom in boxes:
        draw.rectangle([left - margin, top - margin, right + margin, bottom + margin], fill="#ffe45c")
    return ImageChops.multiply(img, layer)
