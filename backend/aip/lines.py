"""Cómo se nombran los Ramos (ADR 015 y 016).

Un Ramo `ciber` abre Expedientes de tipo `CIBER`. Lo que no es un trámite fijo del producto es un Ramo, también
Property y Life; si la Compañía lo tiene o no lo dice su paquete de reglas.
"""

FIXED = ("ENDORSEMENT", "CLAIM", "PAYOUT", "PREMIUM", "RENEWAL")
# Nombres que ya significan otra cosa para la Clasificación o para los permisos.
RESERVED = {
    *FIXED,
    "MEDICAL",
    "REPORT",
    "INVOICE",
    "NODATA",
    "OTHER",
    "UNKNOWN",
    "APPLICATION",
    "RAMOS",
    "RENOVACIONES",
}
CLAIMS = "siniestros_"  # prefijo de la sección de un Ramo con reglas de siniestros propias
# Seguros de personas: en ellos un rechazo es siempre una propuesta, lo escriba como lo escriba la Compañía.
ON_PEOPLE = {"life"}
KIND = r"^[A-Z][A-Z0-9]{2,19}$"


def is_line(kind: str) -> bool:
    return kind not in FIXED


def kind(line: str) -> str:
    return line.upper()


def section(kind: str) -> str:
    return kind.lower()


def label(kind: str) -> str:
    """Cuando no hay paquete a mano que diga su nombre."""
    return kind.capitalize()


def form_title(kind: str) -> str:
    """Título del formulario estándar. Se deduce del ramo para que cualquiera lo reconozca igual."""
    return f"Solicitud de seguro {label(kind)}"
