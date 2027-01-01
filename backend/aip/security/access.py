"""Qué ve cada rol. Es la única tabla: de ella salen el menú del portal y los permisos de lectura de la API.

El superusuario lo ve todo y no figura en ninguna fila. Tampoco tiene ningún rol que decida, así que no puede
aprobar ni configurar nada: eso lo exige cada operación con `require`. Lo único que cambia son los usuarios.
"""

from collections.abc import Collection

from ..contracts import Role
from ..lines import is_line

UW = frozenset({Role.UNDERWRITER, Role.SENIOR_UNDERWRITER})
OPS = frozenset({Role.CLAIMS, Role.FINANCE})
# Quien trabaja con Expedientes y pólizas. Gobierno IA no: supervisa los agentes, no a los clientes.
CASEWORK = UW | OPS
# Responden de las reglas de su área.
SENIORS = frozenset({Role.SENIOR_UNDERWRITER, Role.SENIOR_CLAIMS, Role.SENIOR_FINANCE})
STAFF = CASEWORK | {Role.GOVERNANCE}

# Los perfiles que se pueden dar a una persona. Uno cada vez: mezclarlos dejaría firmar dos veces, o decidir y
# fijarse el límite.
PROFILES: dict[str, list[Role]] = {
    "underwriter": [Role.UNDERWRITER],
    "senior_underwriter": [Role.UNDERWRITER, Role.SENIOR_UNDERWRITER],
    "claims_handler": [Role.CLAIMS],
    "senior_claims": [Role.CLAIMS, Role.SENIOR_CLAIMS],
    "finance": [Role.FINANCE],
    "senior_finance": [Role.FINANCE, Role.SENIOR_FINANCE],
    "ai_governance": [Role.GOVERNANCE],
    "superuser": [Role.SUPERUSER],
}

# Trámites que puede abrir cada rol. Las solicitudes de cualquier Ramo, suscripción.
VIEW: dict[str, frozenset[Role]] = {
    "ENDORSEMENT": UW,
    "RENEWAL": UW,
    "CLAIM": OPS,
    "PAYOUT": OPS,
    "PREMIUM": OPS,
}

# Cada sénior ve el Resumen de su área, que se llama como su cola.
DASHBOARDS: dict[str, frozenset[Role]] = {
    "UNDERWRITING": frozenset({Role.SENIOR_UNDERWRITER}),
    "CLAIMS": frozenset({Role.SENIOR_CLAIMS}),
    "FINANCE": frozenset({Role.SENIOR_FINANCE}),
}

# En el orden del menú. La primera que ve una persona es su pantalla de inicio.
SCREENS: dict[str, frozenset[Role]] = {
    "/dashboard": SENIORS,
    "/underwriting": UW,
    "/renewals": UW,
    "/operations": OPS,
    "/mails": CASEWORK,
    "/policies": CASEWORK,
    "/readings": CASEWORK,
    "/governance": frozenset({Role.GOVERNANCE}),
    "/integrations": STAFF,
    "/team": STAFF,
    "/qa": UW | {Role.GOVERNANCE},
    "/rules": SENIORS | {Role.GOVERNANCE},
    "/learning": SENIORS | {Role.GOVERNANCE},
    "/alerts": STAFF,
    "/users": frozenset(),  # solo el superusuario
}


def can_see(roles: Collection[str], allowed: Collection[Role]) -> bool:
    return Role.SUPERUSER in roles or bool(set(allowed) & set(roles))


def profile_of(roles: Collection[str]) -> str | None:
    return next((name for name, given in PROFILES.items() if set(given) == set(roles)), None)


def viewers(kind: str) -> frozenset[Role]:
    return UW if is_line(kind) else VIEW[kind]


def can_open(roles: Collection[str], kind: str) -> bool:
    return can_see(roles, viewers(kind))


def kinds_for(roles: Collection[str]) -> list[str]:
    """Los trámites fijos. Para saber si se abre uno cualquiera, `can_open`."""
    return [kind for kind, allowed in VIEW.items() if can_see(roles, allowed)]


def dashboards_for(roles: Collection[str]) -> list[str]:
    return [area for area, allowed in DASHBOARDS.items() if can_see(roles, allowed)]


def screens_for(roles: Collection[str]) -> list[str]:
    return [path for path, allowed in SCREENS.items() if can_see(roles, allowed)]
