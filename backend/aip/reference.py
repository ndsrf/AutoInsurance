"""Datos de referencia ficticios compartidos por semillas, mocks y generador de PDFs."""

import re
from dataclasses import dataclass

BROKERS = [
    ("BRK-ATLAS", "Atlas Correduría", "atlas-correduria.example"),
    ("BRK-NORTE", "Norte Brokers", "nortebrokers.example"),
    ("BRK-SUR", "Mediación Sur", "mediacionsur.example"),
]
BLOCKED_BROKER = ("BRK-GRIS", "Correduría Gris (autorización retirada)", "correduriagris.example")

USERS = [
    ("ana.underwriter", "Ana García", "Suscriptora Property / Life", ["underwriter"]),
    (
        "carlos.qa",
        "Carlos Ruiz",
        "Suscriptor sénior / QA",
        ["underwriter", "senior_underwriter"],
    ),
    ("laura.claims", "Laura Medina", "Tramitadora de siniestros", ["claims_handler"]),
    ("david.finance1", "David Soler", "Finanzas (firmante 1)", ["finance"]),
    ("elena.finance2", "Elena Prat", "Finanzas (firmante 2)", ["finance"]),
    # Con límite alto: Laura y David no pueden aprobar cualquier importe.
    ("hugo.claims", "Hugo Rivas", "Responsable de siniestros", ["claims_handler"]),
    ("sergio.finance3", "Sergio Lago", "Tesorero", ["finance"]),
    ("admin.arch", "Alex Molina", "Gobierno IA / Arquitectura", ["ai_governance"]),
    # Segundas firmas: quien propone un cambio o pausa un agente no lo aprueba ni lo reactiva.
    ("marta.senior", "Marta Vidal", "Suscriptora sénior", ["underwriter", "senior_underwriter"]),
    (
        "lucia.vida",
        "Lucía Ferrer",
        "Suscriptora sénior de Life",
        ["underwriter", "senior_underwriter"],
    ),
    ("nuria.gov", "Nuria Sanz", "Gobierno IA (segunda firma)", ["ai_governance"]),
    ("rosa.claims", "Rosa Campos", "Sénior de siniestros", ["claims_handler", "senior_claims"]),
    ("pablo.finance", "Pablo Rey", "Sénior de finanzas", ["finance", "senior_finance"]),
    ("super.lectura", "Superusuario", "Lo ve todo y gestiona usuarios", ["superuser"]),
]

# Hasta qué importe puede aprobar cada persona en cada área: suma asegurada en suscripción, importe a pagar
# en siniestros, transferencia en pagos y prima en cobros. Con 0 no puede hacer nada en ella.
AUTHORITY_LIMITS = {
    "ana.underwriter": {"PROPERTY": 5_000_000, "LIFE": 500_000},
    "carlos.qa": {"PROPERTY": 25_000_000, "LIFE": 0},
    "marta.senior": {"PROPERTY": 25_000_000, "LIFE": 5_000_000},
    "lucia.vida": {"PROPERTY": 0, "LIFE": 5_000_000},
    "laura.claims": {"CLAIM": 5_000},
    "hugo.claims": {"CLAIM": 250_000},
    "david.finance1": {"PAYOUT": 10_000, "PREMIUM": 5_000},
    "elena.finance2": {"PAYOUT": 250_000, "PREMIUM": 100_000},
    # Hacen falta dos con límite alto: cada firma de un pago cubre el importe entero.
    "sergio.finance3": {"PAYOUT": 250_000, "PREMIUM": 0},
    "rosa.claims": {"CLAIM": 250_000},
    "pablo.finance": {"PAYOUT": 250_000, "PREMIUM": 100_000},
}
# Los de un Ramo, solo si la Compañía empieza con él: uno nuevo nace sin límites para nadie.
LINE_LIMITS = {"CIBER": {"ana.underwriter": 1_000_000, "marta.senior": 5_000_000}}
# Responden de las versiones iniciales. Las siguientes, quien las promociona.
AGENT_RESPONSIBLE = "admin.arch"
PRODUCT_RESPONSIBLE = {"PROPERTY": "carlos.qa", "LIFE": "lucia.vida"}
RULES_RESPONSIBLE = {
    "property": "carlos.qa",
    "life": "lucia.vida",
    "suplementos": "carlos.qa",
    "renovaciones": "carlos.qa",
    "siniestros": "rosa.claims",
    "pagos": "pablo.finance",
    "primas": "pablo.finance",
    "herramientas": "nuria.gov",
    "integraciones": "nuria.gov",
    "ciber": "marta.senior",
    "siniestros_ciber": "rosa.claims",
}


@dataclass(frozen=True)
class Site:
    """Ficha que devuelven las APIs internas para una dirección conocida."""

    address: str
    flood: str
    fire: str
    fire_station_km: float
    covered: bool
    building: str
    year: int


SITES = {
    "guadalhorce": Site(
        "Polígono Guadalhorce, Calle Hermanos Lumière 12, Málaga",
        "medio", "medio", 3.1, True, "Industrial tipo B", 2004,
    ),
    "castellana": Site(
        "Paseo de la Castellana 210, Madrid",
        "bajo", "bajo", 1.8, True, "Oficinas", 2012,
    ),
    "gran via": Site(
        "Gran Vía 45, Bilbao",
        "bajo", "bajo", 1.2, True, "Comercial", 2009,
    ),
    "zuera": Site(
        "Polígono El Campillo, Parcela 8, Zuera",
        "bajo", "medio", 6.4, True, "Industrial tipo A", 2015,
    ),
    "ribera baixa": Site(
        "Camí de la Ribera Baixa 3, Sueca",
        "alto", "bajo", 7.9, True, "Residencial colectivo", 1998,
    ),
    "tajogaite": Site(
        "Camino de Tajogaite s/n, Los Llanos de Aridane",
        "bajo", "alto", 14.5, False, "Rural", 1986,
    ),
}  # fmt: skip


# Lo que ve el análisis externo de cada dominio ficticio.
DOMAINS = {
    "alameda-distribuciones.example": {"exposed_services": 0, "mail_protected": True, "leaks": 0},
    "ferreteria-ebro.example": {"exposed_services": 1, "mail_protected": True, "leaks": 0},
    "textil-moncayo.example": {"exposed_services": 7, "mail_protected": False, "leaks": 3},
    "clinica-arenal.example": {"exposed_services": 0, "mail_protected": True, "leaks": 0},
    "asesoria-prado.example": {"exposed_services": 0, "mail_protected": True, "leaks": 1},
}


def iban(bank: str, branch: str, account: str) -> str:
    """IBAN español con dígitos de control válidos."""
    bban = f"{bank}{branch}{_ccc_digit(bank + branch)}{_ccc_digit(account)}{account}"
    check = 98 - int(bban + "142800") % 97
    return f"ES{check:02d}{bban}"


def _ccc_digit(digits: str) -> str:
    weights = [1, 2, 4, 8, 5, 10, 9, 7, 3, 6]
    r = 11 - sum(int(d) * w for d, w in zip(digits.zfill(10), weights, strict=True)) % 11
    return {10: "1", 11: "0"}.get(r, str(r))


# Titulares que el banco reconoce al verificar la cuenta.
BENEFICIARIES = [
    ("Talleres Sur SL", iban("9999", "0001", "0000004821")),
    ("Reformas Norte SL", iban("9999", "0002", "0000001104")),
    ("Fontanería Levante SL", iban("9999", "0003", "0000009920")),
    ("Cristalería Moderna SL", iban("9999", "0004", "0000003377")),
]
HOLDER_ACCOUNT = iban("9999", "0012", "0000005566")  # la de un tomador que domicilia la prima
FRAUD_BENEFICIARY = ("Comercial Equis SL", iban("9999", "0009", "0000007731"))

SANCTIONED = ["Volkov Trading Ltd", "Shell Holdings Offshore"]

# Factura ya liquidada en el sector: el motor de fraude la marca como duplicada.
KNOWN_INVOICE = "F-2025-0099"

EXCLUDED_ACTIVITIES = ["pirotecnia", "explosivos", "almacenamiento de residuos peligrosos"]
EXCLUDED_PROFESSIONS = ["especialista de riesgo", "desactivación de explosivos"]

SEED_POLICIES = [
    dict(
        id="POL-2026-1001", lob="PROPERTY", broker_id="BRK-ATLAS",
        holder_name="Logística Guadalhorce SL", holder_nif="B29000011",
        terms={"actividad": "Logística", "direccion": SITES["guadalhorce"].address,
               "anio_construccion": 2004, "cubierta": "Hormigón", "proteccion": "BIEs",
               "suma_asegurada": 1_800_000, "coberturas": ["Incendio", "Agua", "Robo", "Cristales"]},
        premium=4600, deductible=150, signed=True, paid=True, days=(-150, 215),
    ),
    dict(
        id="POL-2026-1002", lob="PROPERTY", broker_id="BRK-NORTE",
        holder_name="Oficinas Castellana SA", holder_nif="A28000022",
        terms={"actividad": "Oficinas", "direccion": SITES["castellana"].address,
               "anio_construccion": 2012, "cubierta": "Hormigón", "proteccion": "Rociadores",
               "suma_asegurada": 2_100_000, "coberturas": ["Incendio", "Agua"]},
        premium=1478, deductible=300, signed=True, paid=True, days=(-90, 275),
    ),
    dict(
        id="POL-2026-1003", lob="PROPERTY", broker_id="BRK-SUR",
        holder_name="Panadería La Espiga SL", holder_nif="B41000033",
        terms={"actividad": "Comercio", "direccion": SITES["gran via"].address,
               "anio_construccion": 2009, "cubierta": "Teja", "proteccion": "Extintores",
               "suma_asegurada": 350_000, "coberturas": ["Incendio", "Agua", "Robo"]},
        premium=460, deductible=100, signed=False, paid=False, days=(-20, 345),
    ),
    dict(
        id="POL-2026-1004", lob="PROPERTY", broker_id="BRK-SUR",
        holder_name="Muebles Zuera SL", holder_nif="B50000044",
        terms={"actividad": "Industrial", "direccion": SITES["zuera"].address,
               "anio_construccion": 2015, "cubierta": "Hormigón", "proteccion": "Rociadores",
               "suma_asegurada": 1_600_000, "coberturas": ["Incendio", "Agua", "Robo"]},
        premium=3200, deductible=500, signed=True, paid=False, days=(-10, 355),
    ),
    dict(
        id="POL-2026-1005", lob="LIFE", broker_id="BRK-ATLAS",
        holder_name="Marta Ibáñez Soto", holder_nif="12345678Z",
        insured_name="Marta Ibáñez Soto", beneficiaries="Herederos legales",
        terms={"edad": 38, "fumador": False, "capital": 150_000, "coberturas": ["Fallecimiento"]},
        premium=310, deductible=0, signed=True, paid=False, days=(-60, 305),
    ),
    dict(
        id="POL-2025-0900", lob="PROPERTY", broker_id="BRK-NORTE",
        holder_name="Librería Central SL", holder_nif="B48000055",
        terms={"actividad": "Comercio", "direccion": SITES["gran via"].address,
               "anio_construccion": 2009, "cubierta": "Teja", "proteccion": "Extintores",
               "suma_asegurada": 200_000, "coberturas": ["Incendio", "Agua"]},
        premium=290, deductible=100, signed=True, paid=True, days=(-700, -335),
    ),
    dict(
        id="POL-2026-1006", lob="CIBER", broker_id="BRK-ATLAS",
        holder_name="Clínica Dental Arenal SL", holder_nif="B48330039",
        terms={"sector": "Clínica dental", "facturacion": 1_400_000, "web": "clinica-arenal.example",
               "doble_factor": True, "copias": "diarias", "suma_asegurada": 250_000,
               "coberturas": ["Respuesta a incidentes", "Recuperación de datos", "Rescate",
                              "Responsabilidad frente a terceros"],
               "sublimites": {"Rescate": 50_000}},
        premium=1253, deductible=500, signed=True, paid=True, days=(-60, 305),
    ),
    # Vencen pronto: una por cada propuesta de renovación, y otra a la que le falta un dato.
    dict(
        id="POL-2026-1007", lob="PROPERTY", broker_id="BRK-NORTE",
        holder_name="Papelería Indautxu SL", holder_nif="B48770018",
        terms={"actividad": "Comercio", "direccion": SITES["gran via"].address,
               "anio_construccion": 2009, "cubierta": "Hormigón", "proteccion": "Rociadores",
               "suma_asegurada": 600_000, "coberturas": ["Incendio", "Agua"]},
        premium=640, deductible=300, signed=True, paid=True, days=(-280, 85),
    ),
    dict(
        id="POL-2026-1008", lob="PROPERTY", broker_id="BRK-ATLAS",
        holder_name="Consultora Chamartín SL", holder_nif="B28660024",
        terms={"actividad": "Oficinas", "direccion": SITES["castellana"].address,
               "anio_construccion": 2012, "cubierta": "Hormigón", "proteccion": "Rociadores",
               "suma_asegurada": 900_000, "coberturas": ["Incendio", "Agua"]},
        premium=720, deductible=300, signed=True, paid=True, days=(-283, 82),
        claims=((-190, 310), (-120, 260)),
    ),
    dict(
        id="POL-2026-1009", lob="PROPERTY", broker_id="BRK-SUR",
        holder_name="Maderas Campillo SL", holder_nif="B50550036",
        terms={"actividad": "Industrial", "direccion": SITES["zuera"].address,
               "anio_construccion": 2015, "cubierta": "Hormigón", "proteccion": "Rociadores",
               "suma_asegurada": 800_000, "coberturas": ["Incendio", "Agua", "Robo"]},
        premium=1900, deductible=300, signed=True, paid=True, days=(-281, 84),
        claims=((-230, 3100), (-150, 2400), (-90, 1900)),
    ),
    dict(
        id="POL-2026-1010", lob="LIFE", broker_id="BRK-ATLAS",
        holder_name="Elena Robles Vega", holder_nif="23456789D",
        insured_name="Elena Robles Vega", beneficiaries="Herederos legales",
        terms={"edad": 45, "profesion": "Profesora", "imc": 24.1, "antecedentes": "Ninguno",
               "capital": 120_000, "coberturas": ["Fallecimiento"]},
        premium=300, deductible=0, signed=True, paid=True, days=(-279, 86),
    ),
]  # fmt: skip


@dataclass(frozen=True)
class Cnae:
    """Ficha del catálogo de actividades. `words` son las que la reconocen en un texto."""

    code: str
    label: str
    words: tuple[str, ...]
    tariff_class: str | None
    hazards: tuple[str, ...] = ()
    inspection_required: bool = False


CNAES = {
    c.code: c
    for c in [
        Cnae("8211", "Servicios administrativos y espacios de trabajo compartidos", ("coworking", "despachos"), "oficina"),
        Cnae("1071", "Fabricación de pan y bollería fresca", ("obrador", "churr", "pan ", "bollería"), "fabricación",
             ("Hornos o freidoras industriales",), True),
        Cnae("3831", "Separación y clasificación de materiales", ("reacondicionamiento", "baterías"), "industrial",
             ("Almacenamiento de baterías de litio",), True),
        Cnae("9329", "Otras actividades recreativas", ("escape room", "salas de juego"), None),
        Cnae("6920", "Contabilidad y asesoría fiscal", ("asesoría", "gestoría"), "oficina"),
    ]
}  # fmt: skip
# CNAE que cada empresa tiene en el registro mercantil.
REGISTERED = {
    "B50770014": ["8211"],
    "B46990021": ["3831"],
    "B28550051": ["6920"],
}
# Última inspección por dirección: solo consta en algunos edificios.
INSPECTIONS = {
    "zuera": {"date": "2025-03-12", "favourable": False, "notes": "Sin sala separada para baterías"}
}


def site_key(address: str) -> str | None:
    site = find_site(address)
    return next((k for k, v in SITES.items() if v is site), None)


def find_site(address: str) -> Site | None:
    low = address.lower()
    aliases = {
        "lumière": "guadalhorce",
        "gran vía": "gran via",
        "campillo": "zuera",
    }
    for key, site in SITES.items():
        if key in low:
            return site
    for alias, key in aliases.items():
        if alias in low:
            return SITES[key]
    return None


def is_iban(value: str) -> bool:
    """De cualquier país, por su dígito de control."""
    digits = "".join(str(int(c, 36)) for c in value[4:] + value[:4] if c.isalnum())
    return 15 <= len(value) <= 34 and value[:2].isalpha() and value[2:4].isdigit() and int(digits) % 97 == 1


def is_nif(value: str) -> bool:
    return bool(re.fullmatch(r"\d{8}[A-Z]|[XYZ]\d{7}[A-Z]|[A-HJNP-SUVW]\d{7}[0-9A-J]", value))
