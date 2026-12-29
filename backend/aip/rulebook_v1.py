"""El formato 1 del Paquete de reglas, en el que Property y Life no eran Ramos (ADR 016).

Una versión publicada no se edita y un Expediente abierto lleva dentro la suya, así que se siguen leyendo. Aquí está lo
que el producto daba por sabido de los dos ramos y ahora escribe cada Compañía. No se edita: es de las versiones antiguas.
"""

from typing import Any

OLD = ("property", "life")


def _field(id: str, etiqueta: str, tipo: str, si_falta: str = "si_se_usa", **more: Any) -> dict[str, Any]:
    return {"id": id, "etiqueta": etiqueta, "tipo": tipo, "si_falta": si_falta, **more}


DEFINITIONS: dict[str, dict[str, Any]] = {
    "property": {
        "nombre": "Property",
        "descripcion": "Seguro de un edificio, local o nave",
        "titulos": ["multirriesgo", "property"],
        "palabras": ["cubierta", "inmueble", "edificio", "superficie", "contra incendios", "construcción"],
        "consultas": {"ubicacion": "direccion", "catastro": "direccion", "siniestralidad": "nif"},
        "investigacion": {"actividad": "actividad", "direccion": "direccion"},
        "calculados": [
            {
                "id": "diferencia_catastro",
                "etiqueta": "Años de diferencia con Catastro",
                "diferencia": ["anio_construccion", "anio_catastro"],
            }
        ],
        "campos": [
            _field("actividad", "Actividad", "texto"),
            _field("direccion", "Dirección del riesgo", "texto", "pedir"),
            _field("anio_construccion", "Año de construcción", "entero"),
            _field("cubierta", "Material de cubierta", "texto"),
            _field(
                "proteccion",
                "Protección contra incendios",
                "texto",
                agrupa={
                    "grupos": [
                        {"es": "rociadores", "si_dice": ["rociadores"], "salvo": ["sin rociadores"]},
                        {"es": "bie", "si_dice": ["bie"]},
                    ],
                    "resto": "ninguna",
                },
            ),
            _field("superficie", "Superficie construida", "numero"),
        ],
    },
    "life": {
        "nombre": "Life",
        "descripcion": "Seguro de vida de una persona",
        "titulos": ["seguro de vida"],
        "palabras": [
            "fumador",
            "tabaco",
            "antecedentes médicos",
            "fallecimiento",
            "masa corporal",
            "profesión",
        ],
        "suma": {"campo": "capital", "etiqueta": "Capital asegurado"},
        "rechazo": "propuesta",
        "consultas": {"mortalidad": ["edad", "fumador"]},
        "calculados": [
            {
                "id": "con_antecedentes",
                "etiqueta": "Declara antecedentes médicos",
                "declara": "antecedentes",
                "salvo": ["ninguno", "ninguna"],
            }
        ],
        "campos": [
            _field("edad", "Edad", "entero"),
            _field("profesion", "Profesión", "texto"),
            _field("fumador", "Fumador", "si_no"),
            _field("imc", "Índice de masa corporal", "numero"),
            _field("antecedentes", "Antecedentes médicos", "texto"),
        ],
    },
}


def upgrade(raw: Any) -> Any:
    """El mismo paquete en el formato de ahora. El que ya lo está no cambia."""
    if not isinstance(raw, dict) or not any(name in raw for name in OLD):
        return raw
    out = {k: v for k, v in raw.items() if k not in OLD}
    ramos = list(out.get("ramos") or [])
    for name in OLD:
        if isinstance(section := raw.get(name), dict):
            known = DEFINITIONS[name]
            own = [*known["campos"], *(section.get("campos") or [])]
            ramos.append({"id": name, **known, **section, "campos": own})
    return {**out, "formato": 2, "ramos": ramos}
