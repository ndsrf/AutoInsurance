"""Contrato de extracción: qué campos existen, de qué tipo son y cuáles son críticos."""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..lines import is_line
from ..reference import is_nif

# Palabras que hacen dudoso el valor al que acompañan.
HEDGES = re.compile(
    r"\b(parcialmente|aprox\w*|sin confirmar|pendiente de|según el cliente|estimad\w+|ilegible)",
    re.IGNORECASE,
)

# Lo que se escribe en una casilla cuando no se contesta. «Ninguno» sí es una respuesta.
BLANK = re.compile(
    r"[\s._\-–—?¿]*"
    r"|(pendiente( de (contestar|confirmar|respuesta|completar|informar|recibir|aportar|rellenar))?"
    r"|sin (contestar|respuesta|cumplimentar|rellenar|especificar|confirmar|datos?)"
    r"|no (consta|contesta|informad[oa]|indicad[oa]|especificad[oa]|disponible|facilitad[oa])"
    r"|(por|a) (confirmar|completar|determinar)"
    r"|n\.?\s?/?\s?[acd]\.?)[\s.]*",
    re.IGNORECASE,
)


def is_blank(raw: str) -> bool:
    return BLANK.fullmatch(raw) is not None


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    type: str  # text | money | int | number | date | bool | iban | nif | option
    critical: bool = True
    # Frases con las que el dato puede aparecer en prosa. `v` es el valor y `q` la cita.
    prose: tuple[str, ...] = ()
    question: str = ""  # cómo se le pregunta al bróker; sin ella, por su etiqueta
    options: tuple[str, ...] = ()
    # Indicaciones de lectura de la Compañía (ADR 017).
    how: str = ""
    also: tuple[str, ...] = ()  # otros nombres con los que aparece
    unlike: tuple[str, ...] = ()  # datos parecidos que no son este
    example: str = ""


F = FieldSpec
SPECS: dict[str, list[FieldSpec]] = {
    # Property y Life: las casillas de su formulario estándar, y los campos de los Expedientes que empezaron antes
    # de que hubiera reglas por Compañía. Lo que se pide hoy está en `ramos/` de cada Compañía.
    "PROPERTY": [
        F("tomador", "Tomador", "text"),
        F("nif", "NIF/CIF", "nif"),
        F("actividad", "Actividad", "text"),
        F("direccion", "Dirección del riesgo", "text"),
        F("anio_construccion", "Año de construcción", "int"),
        F("cubierta", "Material de cubierta", "text",
          prose=(r"(?P<q>(?:La )?cubierta[^.]*?\b(?P<v>panel sándwich de poliuretano|panel sándwich"
                 r"|madera|hormigón|chapa|teja)\b[^.]*\.)",)),
        F("proteccion", "Protección contra incendios", "text"),
        F("superficie", "Superficie construida", "number", False),
        F("suma_asegurada", "Suma asegurada", "money"),
        F("efecto", "Fecha de efecto", "date", False),
    ],
    "LIFE": [
        F("tomador", "Tomador", "text"),
        F("nif", "NIF/CIF", "nif"),
        F("edad", "Edad", "int"),
        F("profesion", "Profesión", "text"),
        F("fumador", "Fumador", "bool"),
        F("imc", "Índice de masa corporal", "number"),
        F("antecedentes", "Antecedentes médicos", "text"),
        F("capital", "Capital asegurado", "money"),
        F("efecto", "Fecha de efecto", "date", False),
    ],
    "ENDORSEMENT": [
        F("poliza", "Número de póliza", "text"),
        F("tomador", "Tomador", "text", False),
        F("nif", "NIF/CIF", "nif", False),
        F("suma_asegurada", "Nueva suma asegurada", "money", False),
        F("cobertura", "Cobertura adicional", "text", False),
        F("direccion", "Nueva dirección del riesgo", "text", False),
        # Solo hacen falta si la póliza de Life no los guarda.
        F("edad", "Edad", "int", False),
        F("fumador", "Fumador", "bool", False),
        F("efecto", "Fecha de efecto", "date", False),
    ],
    "CLAIM": [
        F("poliza", "Número de póliza", "text"),
        F("asegurado", "Asegurado", "text", False),
        F("nif", "NIF/CIF", "nif", False),
        F("fecha", "Fecha de ocurrencia", "date"),
        F("tipo", "Tipo de siniestro", "text"),
        F("descripcion", "Descripción de los hechos", "text", False,
          prose=(r"Descripción de los hechos\s+(?P<q>(?P<v>.+\.))",)),
        F("factura", "Número de factura", "text"),
        F("importe", "Importe reclamado", "money"),
        F("beneficiario", "Beneficiario", "text"),
        F("iban", "IBAN", "iban"),
    ],
    "PREMIUM": [
        F("referencia", "Referencia de póliza o suplemento", "text"),
        F("ordenante", "Ordenante", "text", False),
        F("importe", "Importe transferido", "money"),
        F("fecha", "Fecha de transferencia", "date", False),
        F("ref_banco", "Referencia bancaria", "text", False),
    ],
}  # fmt: skip


def line_specs(total: str = "suma_asegurada", label: str = "Suma asegurada") -> list[FieldSpec]:
    """Lo que lleva la solicitud de cualquier Ramo. Lo demás son los campos de su definición."""
    return [
        F("tomador", "Tomador", "text"),
        F("nif", "NIF/CIF", "nif"),
        F(total, label, "money"),
        F("efecto", "Fecha de efecto", "date", False),
    ]


LINE_SPECS = line_specs()

FREQUENCIES = ("anual", "semestral", "trimestral", "mensual")


def contract_specs(on_people: bool) -> list[FieldSpec]:
    """Lo que el contrato necesita y no depende del riesgo, desde la versión 17 del workflow (ADR 027).

    Solo la persona asegurada de un seguro de personas es imprescindible. Lo demás tiene un valor pactado que el
    bróker ve escrito en la Oferta antes de aceptar."""
    return [
        F("vencimiento", "Fecha de vencimiento", "date", False),
        F("forma_pago", "Forma de pago", "option", False, options=FREQUENCIES),
        F("iban_tomador", "IBAN para domiciliar la prima", "iban", False),
        F("persona_asegurada", "Persona asegurada", "text", on_people),
        F("nif_asegurado", "NIF de la persona asegurada", "nif", False),
        *([F("beneficiarios", "Beneficiarios", "text", False)] if on_people else []),
    ]


CONTRACT = tuple(s.name for s in contract_specs(True))
# Los que identifican a alguien: ni los agentes de apoyo ni un caso guardado los ven.
CONTRACT_PERSONAL = ("iban_tomador", "persona_asegurada", "nif_asegurado", "beneficiarios")


def specs_of(kind: str) -> list[FieldSpec]:
    """Los campos que el producto conoce de un trámite. Vacío si no se lee ningún documento.

    Los de un Ramo los dice su definición: ver `rules/form.py`."""
    return SPECS.get(kind) or (LINE_SPECS if is_line(kind) else [])


def is_read(kind: str | None) -> bool:
    return kind is not None and bool(specs_of(kind))


# Cómo se le explica a una persona qué se espera en cada casilla.
EXPECTED = {
    "text": "texto",
    "money": "importe en euros",
    "int": "número entero",
    "number": "número",
    "date": "fecha",
    "bool": "sí o no",
    "iban": "IBAN",
    "nif": "NIF o CIF",
    "option": "una de las opciones",
}


def expected(spec: FieldSpec) -> str:
    return " o ".join(spec.options) if spec.options else EXPECTED[spec.type]


def read_value(spec: FieldSpec, raw: str) -> Any:
    """El valor de un campo a partir de su texto. De una lista cerrada, solo si se nombra una opción."""
    if not spec.options:
        return normalize(raw, spec.type)
    found = [o for o in spec.options if re.search(rf"(?<!\w){re.escape(o)}(?!\w)", raw, re.IGNORECASE)]
    return found[0] if len(found) == 1 else None


OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["fields", "summary"],
    "properties": {
        "summary": {"type": "string"},
        "fields": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "value", "page", "quote", "confidence"],
                "properties": {
                    "name": {"type": "string"},
                    "value": {"type": "string"},
                    "page": {"type": "integer"},
                    "quote": {"type": "string"},
                    "confidence": {"type": "number"},
                },
            },
        },
    },
}


QUOTE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["page", "quote"],
    "properties": {"page": {"type": "integer"}, "quote": {"type": "string"}},
}


# Lo que devuelve la Clasificación. Los tipos admitidos están en `classify.LABELS`.
TYPE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["type", "confidence", "page", "quote", "why", "reference", "identity", "orders"],
    "properties": {
        "type": {"type": "string"},
        "confidence": {"type": "number"},
        "page": {"type": "integer"},
        "quote": {"type": "string"},
        "why": {"type": "string"},
        # Cómo llama el bróker a esta solicitud. Vacío si no lo dice.
        "reference": {"type": "string"},
        # Lo que la distingue de otra solicitud igual del mismo cliente.
        "identity": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "value"],
                "properties": {"name": {"type": "string"}, "value": {"type": "string"}},
            },
        },
        "orders": {"type": "array", "items": QUOTE_SCHEMA},
    },
}


# Lo que devuelve la Comprobación (ADR 020).
CHECK_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["checks", "missing", "orders"],
    "properties": {
        "checks": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "verdict"],
                "properties": {
                    "name": {"type": "string"},
                    "verdict": {"type": "string", "enum": ["SUPPORTS", "CONTRADICTS", "UNCLEAR", "BLANK"]},
                },
            },
        },
        "missing": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "state", "page", "quote"],
                "properties": {
                    "name": {"type": "string"},
                    "state": {"type": "string", "enum": ["MENTIONED", "BLANK"]},
                    "page": {"type": "integer"},
                    "quote": {"type": "string"},
                },
            },
        },
        "orders": {"type": "array", "items": QUOTE_SCHEMA},
    },
}


# Lo que devuelve Privacidad.
PII_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["found", "health"],
    "properties": {
        "found": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "text"],
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": ["NOMBRE", "DIRECCION", "CONTACTO", "IDENTIFICADOR"],
                    },
                    "text": {"type": "string"},
                },
            },
        },
        "health": {"type": "boolean"},
    },
}


# Lo que devuelve el agente de Correo.
MAIL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["previous", "reference"],
    "properties": {"previous": {"type": "string"}, "reference": {"type": "string"}},
}


# Lo que devuelve el agente de Ofertas.
OFFER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["intent", "quote", "deductible", "deductible_quote", "offer", "points", "changes"],
    "properties": {
        "intent": {"type": "string", "enum": ["ACCEPT", "DECLINE", "CHANGE", "OTHER"]},
        "quote": {"type": "string"},
        "deductible": {"type": "string"},
        "deductible_quote": {"type": "string"},
        "offer": {"type": "string"},
        "points": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "quote"],
                "properties": {
                    "kind": {"type": "string", "enum": ["CHANGE", "CONDITION", "QUESTION"]},
                    "quote": {"type": "string"},
                },
            },
        },
        "changes": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "value", "quote"],
                "properties": {
                    "kind": {"type": "string", "enum": ["DATE", "PAYMENT", "ADD", "REMOVE"]},
                    "value": {"type": "string"},
                    "quote": {"type": "string"},
                },
            },
        },
    },
}


# Lo que devuelve la Ingesta: dónde se habla de cada campo, sin decir qué significa.
LOCATE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["fields"],
    "properties": {
        "fields": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "page", "quote"],
                "properties": {
                    "name": {"type": "string"},
                    "page": {"type": "integer"},
                    "quote": {"type": "string"},
                },
            },
        },
    },
}


# Qué Consulta quiere la Investigación a continuación.
MATCH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["fits"],
    "properties": {
        "fits": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "terms"],
                "properties": {
                    "name": {"type": "string"},
                    "terms": {"type": "array", "items": {"type": "string"}},
                },
            },
        }
    },
}


# Lo que devuelve Preguntas: frases sueltas, cada una con las fuentes en las que se apoya.
GROUPS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["groups"],
    "properties": {
        "groups": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["title", "examples"],
                "properties": {
                    "title": {"type": "string"},
                    "examples": {"type": "array", "items": {"type": "integer"}},
                },
            },
        }
    },
}

CHANGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["part", "texts", "why"],
    "properties": {
        "part": {
            "type": "string",
            "enum": ["tambien_aparece_como", "no_confundir_con", "como_leerlo", "prompt", "nada"],
        },
        "texts": {"type": "array", "items": {"type": "string"}},
        "why": {"type": "string"},
    },
}

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["outcome", "statements"],
    "properties": {
        "outcome": {"type": "string", "enum": ["ANSWERED", "NOT_FOUND", "DECISION"]},
        "statements": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "citations"],
                "properties": {
                    "text": {"type": "string"},
                    "citations": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["source", "quote"],
                            "properties": {"source": {"type": "string"}, "quote": {"type": "string"}},
                        },
                    },
                },
            },
        },
    },
}


CHOICE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["action", "tool", "argument", "why"],
    "properties": {
        "action": {"type": "string", "enum": ["LOOKUP", "FINISH"]},
        "tool": {"type": "string"},
        "argument": {"type": "string"},
        "why": {"type": "string"},
    },
}


def normalize(raw: str, type_: str) -> Any:
    """Convierte el texto propuesto por el modelo. Devuelve None si no es válido."""
    raw = raw.strip()
    if not raw:
        return None
    if type_ == "text":
        return raw
    if type_ in ("money", "number", "int"):
        m = re.search(r"-?\d[\d.,]*", raw)
        if not m:
            return None
        num = m.group().rstrip(".,")
        if type_ == "money" and re.fullmatch(r"-?\d{1,3},\d{3}", num):
            return None  # «1,200»: no se sabe si la coma separa miles o decimales
        if "," in num and num.rfind(".") > num.rfind(","):
            num = num.replace(",", "")  # 1,200.50
        elif "," in num:
            num = num.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", num):
            num = num.replace(".", "")
        try:
            v = float(num)
        except ValueError:
            return None
        return int(v) if type_ == "int" else round(v, 2)
    if type_ == "date":
        for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(raw[:10], fmt).date().isoformat()
            except ValueError:
                continue
        return None
    if type_ == "bool":
        return {"sí": True, "si": True, "true": True, "no": False, "false": False}.get(raw.lower())
    compact = re.sub(r"[\s.-]", "", raw).upper()
    if type_ == "nif":
        return compact if is_nif(compact) else None
    return compact  # iban: el dígito de control lo valida Finanzas


# Lo que devuelve la Redacción de reglas. `content` es YAML: el mismo que lee y valida el paquete.
RULES_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["proposals"],
    "properties": {
        "proposals": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["section", "part", "content", "page", "quote"],
                "properties": {
                    "section": {"type": "string"},
                    "part": {"type": "string"},
                    "content": {"type": "string"},
                    "page": {"type": "integer"},
                    "quote": {"type": "string"},
                },
            },
        }
    },
}
