"""Catálogos que comparten el CDR y EIAC, con los códigos de los XSD oficiales de EIAC 07.1.

Lo que depende de cada Compañía se escribe en `integraciones.yaml`: su clase de cargo y su tipología de siniestro.
"""

from enum import StrEnum

# Ramo de la DGSFP (claves_ramo).
DGSFP_LINES: dict[str, str] = {
    "111": "Vida individual",
    "121": "Vida colectivo",
    "211": "Accidentes",
    "221": "Enfermedad",
    "231": "Asistencia sanitaria",
    "241": "Automóviles",
    "251": "Transportes",
    "261": "Incendios",
    "271": "Otros daños a los bienes",
    "272": "Otros daños a los bienes",
    "273": "Otros daños a los bienes",
    "281": "Responsabilidad civil",
    "282": "Responsabilidad civil",
    "291": "Crédito",
    "2101": "Caución",
    "2111": "Pérdidas pecuniarias diversas",
    "2121": "Defensa jurídica",
    "2131": "Asistencia",
    "2141": "Decesos",
    "2151": "Multirriesgo del hogar",
    "2161": "Multirriesgo de comunidades",
    "2171": "Multirriesgo de comercios",
    "2181": "Multirriesgo industrial",
    "2191": "Otros multirriesgos",
}


class IdentificationType(StrEnum):
    NIF = "NIF"
    CIF = "CIF"
    NIE = "NIE"
    OTHER = "OTHER"


class PaymentFrequency(StrEnum):
    ANNUAL = "ANNUAL"
    HALF_YEARLY = "HALF_YEARLY"
    QUARTERLY = "QUARTERLY"
    MONTHLY = "MONTHLY"
    SINGLE = "SINGLE"


class Movement(StrEnum):
    """Por qué existe una póliza o un recibo: alta, suplemento, renovación o devolución."""

    NEW = "NEW"
    ENDORSEMENT = "ENDORSEMENT"
    RENEWAL = "RENEWAL"
    REFUND = "REFUND"


class PolicyStatus(StrEnum):
    PENDING_SIGNATURE = "PENDING_SIGNATURE"
    IN_FORCE = "IN_FORCE"
    SCHEDULED = "SCHEDULED"  # firmada, su periodo no ha empezado
    EXPIRED = "EXPIRED"
    REJECTED = "REJECTED"


class ReceiptStatus(StrEnum):
    PENDING = "PENDING"
    PAID = "PAID"
    MISMATCHED = "MISMATCHED"


class ClaimStatus(StrEnum):
    OPEN = "OPEN"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    PAID = "PAID"


class ChargeType(StrEnum):
    INSTALMENT = "INSTALMENT"  # recargo por fraccionar el pago
    TAX = "TAX"  # impuestos y recargos legales


class Block(StrEnum):
    """Los tres ficheros de EIAC, en el orden en que se procesan: un recibo necesita su póliza."""

    POLICIES = "POLICIES"
    RECEIPTS = "RECEIPTS"
    CLAIMS = "CLAIMS"


EIAC_IDENTIFICATION = {"NIF": "NI", "CIF": "CI", "NIE": "EX", "OTHER": "OT"}
EIAC_FREQUENCY = {"ANNUAL": "AN", "HALF_YEARLY": "SE", "QUARTERLY": "TR", "MONTHLY": "ME", "SINGLE": "UN"}
EIAC_MOVEMENT = {"NEW": "NP", "ENDORSEMENT": "SU", "RENEWAL": "CA", "REFUND": "EX"}
EIAC_POLICY_STATUS = {
    "IN_FORCE": "EV",
    "SCHEDULED": "EV",
    "EXPIRED": "ES",
    "REJECTED": "AN",
    "PENDING_SIGNATURE": "PR",
}
# Un cobro que no cuadra sigue pendiente: el descuadre va en `ErrorDevolucion`.
EIAC_RECEIPT_STATUS = {"PENDING": "PE", "PAID": "CO", "MISMATCHED": "PE"}
EIAC_CLAIM_STATUS = {"OPEN": "AP", "APPROVED": "AP", "REJECTED": "RC", "PAID": "CE"}
EIAC_CHARGES = frozenset(
    ("AR", "CN", "CL", "IM", "IP", "RE", "REDD", "REPB", "RSOA", "RDM", "NI")
)  # claves_cargo
NOT_INFORMED = "NI"
