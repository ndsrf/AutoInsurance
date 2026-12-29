"""Qué ve cada rol. Es la única tabla: de ella salen el menú del portal y los permisos de lectura de la API.

El superusuario lo ve todo y no figura en ninguna fila. Tampoco tiene ningún rol que decida, así que no puede
aprobar ni cambiar nada: eso lo exige cada operación con `require`.
"""

from collections.abc import Collection

from ..contracts import Role

UW = frozenset({Role.UNDERWRITER, Role.SENIOR_UNDERWRITER})
OPS = frozenset({Role.CLAIMS, Role.FINANCE})
# Quien trabaja con Expedientes y pólizas. Gobierno IA no: supervisa los agentes, no a los clientes.
CASEWORK = UW | OPS
STAFF = CASEWORK | {Role.GOVERNANCE}

# Tipos de Expediente que puede abrir cada rol.
VIEW: dict[str, frozenset[Role]] = {
    "PROPERTY": UW,
    "LIFE": UW,
    "ENDORSEMENT": UW,
    "CLAIM": OPS,
    "PAYOUT": OPS,
    "PREMIUM": OPS,
}

# En el orden del menú. La primera que ve una persona es su pantalla de inicio.
SCREENS: dict[str, frozenset[Role]] = {
    "/underwriting": UW,
    "/operations": OPS,
    "/mails": CASEWORK,
    "/policies": CASEWORK,
    "/readings": CASEWORK,
    "/governance": frozenset({Role.GOVERNANCE}),
    "/team": STAFF,
    "/qa": UW | {Role.GOVERNANCE},
    "/product": frozenset({Role.SENIOR_UNDERWRITER, Role.GOVERNANCE}),
    "/alerts": STAFF,
}


def can_see(roles: Collection[str], allowed: Collection[Role]) -> bool:
    return Role.SUPERUSER in roles or bool(set(allowed) & set(roles))


def kinds_for(roles: Collection[str]) -> list[str]:
    return [kind for kind, allowed in VIEW.items() if can_see(roles, allowed)]


def screens_for(roles: Collection[str]) -> list[str]:
    return [path for path, allowed in SCREENS.items() if can_see(roles, allowed)]
