"""Cuándo una persona debe confirmar lo que se ha leído de un PDF."""

from ..contracts import ReadFormat, Reading

SHOWN = 3  # diferencias que caben en un motivo


def confirmation_reason(reading: Reading | None) -> str | None:
    """Solo un formato conocido, leído por código, sigue sin que nadie lo mire."""
    if reading is None or reading.format == ReadFormat.STANDARD:
        return None
    if reading.unread_pages:
        pages = ", ".join(map(str, reading.unread_pages))
        return f"Páginas sin leer: {pages}. Completa los datos con el PDF"
    if reading.format == ReadFormat.SCANNED:
        return "Documento escaneado, leído con OCR e IA: confirma los datos con el PDF"
    if reading.format == ReadFormat.EMAIL:
        return "Llegó solo por correo, sin PDF, y se leyó con IA: confirma los datos con el texto"
    if reading.format == ReadFormat.CHANGED:
        found = "; ".join(reading.differences[:SHOWN])
        more = len(reading.differences) - SHOWN
        rest = f" y {more} más" if more > 0 else ""
        return f"El formato estándar ha cambiado, leído con IA: {found}{rest}"
    return "Formato no estándar, leído con IA: confirma los datos con el PDF"
