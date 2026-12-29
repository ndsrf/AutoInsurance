"""Paquete de reglas de una Compañía: qué puede contener y cuándo es válido (ADR 014).

El paquete son datos. Aquí está su forma, no su contenido: ningún criterio, tarifa o límite de una
Compañía se escribe en este repositorio fuera de `companias/`. Los nombres de los campos son los de los
ficheros YAML, para que se lean igual en los dos sitios.
"""

import hashlib
import json
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_serializer,
    model_validator,
)

from . import lines
from .llm.schemas import specs_of

FORMAT = 1
Then = Literal["rechazar", "revisar", "siu"]
Outcome = Literal["aprobar", "revisar", "rechazar", "siu"]


# --- Datos que el producto conoce ---------------------------------------------------
@dataclass(frozen=True)
class Fact:
    """Un dato que una regla puede usar. `sources` son los campos del documento de los que sale."""

    name: str
    label: str
    type: Literal["texto", "numero", "dinero", "proporcion", "si_no", "opcion"]
    sources: tuple[str, ...] = ()
    options: tuple[str, ...] = ()
    # Puede no constar aunque el Expediente esté completo: el precio tiene que decir qué hace entonces.
    may_miss: bool = False


LEVELS = ("bajo", "medio", "alto")
_FACTS: dict[str, tuple[Fact, ...]] = {
    "property": (
        Fact("actividad", "Actividad", "texto", ("actividad",)),
        Fact("cubierta", "Material de cubierta", "texto", ("cubierta",)),
        Fact("proteccion", "Protección contra incendios", "opcion", ("proteccion",),
             ("rociadores", "bie", "ninguna")),
        Fact("anio_construccion", "Año de construcción", "numero", ("anio_construccion",)),
        Fact("superficie", "Superficie construida", "numero", ("superficie",)),
        Fact("suma_asegurada", "Suma asegurada", "dinero", ("suma_asegurada",)),
        Fact("siniestros_previos", "Siniestros en los últimos 3 años", "numero", ("nif",)),
        Fact("zona_inundacion", "Riesgo de inundación", "opcion", ("direccion",), LEVELS, may_miss=True),
        Fact("zona_incendio", "Riesgo de incendio en la zona", "opcion", ("direccion",), LEVELS, may_miss=True),
        Fact("zona_cubierta", "Zona con cobertura", "si_no", ("direccion",), may_miss=True),
        Fact("km_bomberos", "Distancia al parque de bomberos (km)", "numero", ("direccion",), may_miss=True),
        Fact("anio_catastro", "Año según Catastro", "numero", ("direccion",), may_miss=True),
        Fact("diferencia_catastro", "Años de diferencia con Catastro", "numero",
             ("direccion", "anio_construccion"), may_miss=True),
        Fact("prima", "Prima anual", "dinero"),
    ),
    "life": (
        Fact("edad", "Edad", "numero", ("edad",)),
        Fact("profesion", "Profesión", "texto", ("profesion",)),
        Fact("fumador", "Fumador", "si_no", ("fumador",)),
        Fact("imc", "Índice de masa corporal", "numero", ("imc",)),
        Fact("antecedentes", "Antecedentes médicos", "texto", ("antecedentes",)),
        Fact("con_antecedentes", "Declara antecedentes médicos", "si_no", ("antecedentes",)),
        Fact("capital", "Capital asegurado", "dinero", ("capital",)),
        Fact("mortalidad", "Mortalidad (qx por mil)", "numero", ("edad", "fumador"), may_miss=True),
        Fact("prima", "Prima anual", "dinero"),
    ),
    "suplementos": (
        Fact("ramo", "Ramo de la póliza", "opcion", (), ("property", "life")),
        Fact("suma_nueva", "Nueva suma asegurada", "dinero", ("suma_asegurada",), may_miss=True),
        Fact("aumento_suma", "Aumento de la suma asegurada", "proporcion", ("suma_asegurada",), may_miss=True),
        Fact("cobertura_nueva", "Cobertura que se añade", "texto", ("cobertura",), may_miss=True),
        Fact("zona_nueva", "Riesgo de la nueva ubicación", "opcion", ("direccion",),
             (*LEVELS, "sin_cobertura", "desconocido"), may_miss=True),
        Fact("variacion_prima", "Variación de la prima", "dinero", may_miss=True),
    ),
    "siniestros": (
        Fact("tipo", "Tipo de siniestro", "texto", ("tipo",)),
        Fact("cobertura", "Cobertura afectada", "texto", ("tipo",), may_miss=True),
        Fact("importe", "Importe reclamado", "dinero", ("importe",)),
        Fact("importe_a_pagar", "Importe a pagar", "dinero", ("importe",)),
        Fact("semaforo_fraude", "Semáforo de fraude", "opcion", (), ("verde", "ambar")),
        Fact("dias_desde_efecto", "Días entre el efecto de la póliza y el siniestro", "numero", ("fecha",)),
    ),
    "pagos": (
        Fact("importe", "Importe del pago", "dinero"),
        Fact("semaforo_fraude", "Semáforo de fraude del siniestro", "opcion", (), ("verde", "ambar"),
             may_miss=True),
        Fact("aprobado_sin_persona", "El siniestro se aprobó sin intervención", "si_no"),
    ),
    "primas": (
        Fact("importe_esperado", "Prima pendiente", "dinero"),
        Fact("importe_recibido", "Importe recibido", "dinero"),
        Fact("diferencia", "Diferencia, sin signo", "dinero"),
    ),
}  # fmt: skip
FACTS = {section: {f.name: f for f in facts} for section, facts in _FACTS.items()}
# Los de cualquier Ramo configurable. Los demás son campos propios o salen de sus Consultas.
_LINE_FACTS = (
    Fact("suma_asegurada", "Suma asegurada", "dinero", ("suma_asegurada",)),
    Fact("prima", "Prima anual", "dinero"),
)
# Lo que aporta cada Consulta que puede pedir un Ramo: clave de la respuesta -> dato.
LOOKUP_FACTS: dict[str, dict[str, Fact]] = {
    "dominio": {
        "exposed_services": Fact("servicios_expuestos", "Servicios expuestos en internet", "numero", may_miss=True),
        "mail_protected": Fact("correo_protegido", "Correo protegido contra suplantación", "si_no", may_miss=True),
        "leaks": Fact("filtraciones", "Filtraciones de credenciales conocidas", "numero", may_miss=True),
    },
    "siniestralidad": {
        "count": Fact("siniestros_previos", "Siniestros en los últimos 3 años", "numero"),
    },
    "ubicacion": {
        "flood": Fact("zona_inundacion", "Riesgo de inundación", "opcion", options=LEVELS, may_miss=True),
        "fire": Fact("zona_incendio", "Riesgo de incendio en la zona", "opcion", options=LEVELS, may_miss=True),
        "covered": Fact("zona_cubierta", "Zona con cobertura", "si_no", may_miss=True),
    },
}  # fmt: skip

SECTIONS = {
    "property": "Property",
    "life": "Life",
    "suplementos": "Suplementos",
    "siniestros": "Siniestros",
    "pagos": "Pagos",
    "primas": "Primas",
}
SECTION_OF = {
    "PROPERTY": "property",
    "LIFE": "life",
    "ENDORSEMENT": "suplementos",
    "CLAIM": "siniestros",
    "PAYOUT": "pagos",
    "PREMIUM": "primas",
}
# Quién las aprueba. Quien paga no fija cuándo sale un pago sin firmas: eso lo aprueba Gobierno.
AREA_OF = {
    "property": "suscripcion",
    "life": "suscripcion",
    "suplementos": "suscripcion",
    "siniestros": "operaciones",
    "pagos": "operaciones",
    "primas": "operaciones",
}
KIND_OF = {section: kind for kind, section in SECTION_OF.items()}
BASES = {"property": "suma_asegurada", "life": "capital"}
# Solo suscripción rechaza por una regla de la Compañía, y en Life es una propuesta. El dinero que ya se debe
# no lo niega una regla: lo mira una persona.
ACTIONS: dict[str, tuple[Then, ...]] = {
    "property": ("rechazar", "revisar"),
    "life": ("rechazar", "revisar"),
    "suplementos": ("revisar",),
    "siniestros": ("revisar", "siu"),
    "pagos": ("revisar",),
    "primas": ("revisar",),
}


# --- Secciones de los Ramos configurables: `ciber` y `siniestros_ciber` ----------------------------------
def line_of(section: str) -> str | None:
    """El Ramo configurable al que pertenece una sección, o None si es de las fijas."""
    return None if section in SECTIONS else section.removeprefix(lines.CLAIMS)


def is_claims(section: str) -> bool:
    return section == "siniestros" or section.startswith(lines.CLAIMS)


def is_cover(section: str) -> bool:
    """Si tiene tarifa: Property, Life y la suscripción de cada Ramo configurable."""
    return section in BASES or (line_of(section) is not None and not is_claims(section))


def section_of(kind: str) -> str:
    return SECTION_OF.get(kind) or lines.section(kind)


def kind_of(section: str) -> str:
    if is_claims(section):
        return "CLAIM"
    return KIND_OF.get(section) or lines.kind(section)


def area_of(section: str) -> str:
    return AREA_OF.get(section) or ("operaciones" if is_claims(section) else "suscripcion")


def actions_of(section: str) -> tuple[Then, ...]:
    return ACTIONS.get(section) or ACTIONS["siniestros" if is_claims(section) else "property"]


# --- Condiciones -------------------------------------------------------------------------
OPERATORS = ("<=", ">=", "!=", "=", "<", ">", "contiene", "en")
OPERATORS_FOR = {
    "texto": ("contiene",),
    "numero": ("<", "<=", ">", ">=", "=", "!="),
    "dinero": ("<", "<=", ">", ">=", "=", "!="),
    "proporcion": ("<", "<=", ">", ">="),
    "si_no": ("=",),
    "opcion": ("=", "!=", "en"),
}
_CONDITION = re.compile(r"\s*(\w+)\s*(<=|>=|!=|=|<|>|\bcontiene\b|\ben\b)\s*(.+?)\s*", re.DOTALL)
_WORD = re.compile(r"[^\[\]{},\"'#:\n]+")
Value = bool | float | str | list[str]


def _scalar(text: str) -> bool | float | str:
    text = text.strip()
    if text in ("sí", "si"):
        return True
    if text == "no":
        return False
    return float(text) if re.fullmatch(r"-?\d+(\.\d+)?", text) else text


def _plain(value: float) -> str:
    """El número como se escribe, sin notación científica."""
    return str(int(value)) if value == int(value) else format(value, ".10f").rstrip("0")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Condition(Strict):
    """`actividad contiene [pirotecnia, explosivos]`: en el fichero es una frase; dentro, tres partes."""

    dato: str
    op: Literal["<=", ">=", "!=", "=", "<", ">", "contiene", "en"]
    valor: Value

    @model_validator(mode="before")
    @classmethod
    def _parse(cls, raw: Any) -> Any:
        if not isinstance(raw, str):
            return raw
        m = _CONDITION.fullmatch(raw)
        if not m:
            raise ValueError(f"No se entiende la condición «{raw}»")
        name, op, value = m.groups()
        if value.startswith("[") and value.endswith("]"):
            return {"dato": name, "op": op, "valor": [v.strip() for v in value[1:-1].split(",")]}
        parsed = _scalar(value)
        # Una sola palabra tras «contiene» o «en» es una lista de una.
        return {"dato": name, "op": op, "valor": [value] if op in ("contiene", "en") else parsed}

    def __str__(self) -> str:
        v = self.valor
        if isinstance(v, bool):
            text = "sí" if v else "no"
        elif isinstance(v, list):
            text = f"[{', '.join(v)}]"
        else:
            text = _plain(v) if isinstance(v, float) else v
        return f"{self.dato} {self.op} {text}"


class Rule(Strict):
    """Salta si se cumplen todas las de `si` y, cuando las hay, al menos una de `si_alguna`."""

    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=60)
    si: list[Condition] = []
    si_alguna: list[Condition] = []
    entonces: Then
    motivo: str = Field(min_length=3, max_length=200)

    def conditions(self) -> list[Condition]:
        return [*self.si, *self.si_alguna]


# --- Campos que pide esta Compañía y el producto no conoce ------------------------------------------------
class OwnField(Strict):
    """Un dato propio. Se busca en los documentos por su etiqueta y se pide al bróker si hace falta."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=40)
    etiqueta: str = Field(min_length=3, max_length=48, pattern=r"^[^\W\d_][^:{}\n]*$")
    tipo: Literal["texto", "numero", "dinero", "si_no", "opcion"]
    valores: list[Annotated[str, AfterValidator(lambda v: v.strip().lower())]] = []
    pregunta: str = Field(default="", max_length=200)
    # Todas tienen que cumplirse. Si no, el dato no se aplica a ese riesgo: ni se pide ni cuenta.
    solo_si: list[Condition] = []
    si_falta: Literal["pedir", "revisar", "recargo"] = "pedir"

    def fact(self) -> Fact:
        return Fact(
            self.id, self.etiqueta, self.tipo, (self.id,), tuple(self.valores), self.si_falta != "pedir"
        )


# --- Precio -------------------------------------------------------------------------------
class Named(Strict):
    es: Annotated[str, AfterValidator(lambda v: v.strip().lower())]
    vale: float


class Band(Strict):
    menor_que: float
    vale: float


def _pairs(raw: Any) -> Any:
    """En el fichero, `{oficina: 0.9}`; dentro, una lista, porque el orden cuenta y PostgreSQL no lo guarda."""
    if not isinstance(raw, dict):
        return raw
    return [{"es": {True: "sí", False: "no"}.get(k, str(k)), "vale": v} for k, v in raw.items()]


class Step(Strict):
    """Un factor que multiplica. Es fijo, o depende de un dato."""

    nombre: str = Field(min_length=1, max_length=80)
    fijo: float | None = None
    tasa_por_mil: str | None = None  # dato; sin `valores` ni `tramos`, la tasa es el propio dato
    factor: str | None = None  # dato
    valores: Annotated[list[Named] | None, BeforeValidator(_pairs)] = None
    tramos: list[Band] | None = None
    por_cada_uno: float | None = None
    resto: float | None = None
    # Valor provisional cuando el dato no consta. El Expediente pasa siempre a una persona.
    si_no_consta: float | None = None
    decimales: int | None = Field(default=None, ge=2, le=8)

    @property
    def dato(self) -> str | None:
        return self.tasa_por_mil or self.factor


class Profile(Strict):
    medio_desde: float
    alto_desde: float


class Price(Strict):
    base: str
    pasos: list[Step] = Field(min_length=1)
    prima_minima: float
    recargo_por_cobertura: float  # proporción por cada una que añade un Suplemento
    perfil: Profile


# --- Condiciones obligatorias de cada sección: un paquete no puede quitarlas, solo fijarlas ------------
class CoverTerms(Strict):
    automatico_hasta: float  # suma asegurada
    dos_firmas_por_encima_de: float
    coberturas: list[str]
    franquicia: float


class ChangeTerms(Strict):
    automatico_hasta: float  # nueva suma asegurada


class ClaimTerms(Strict):
    automatico_hasta: float  # importe a pagar
    cobertura_por_tipo: Annotated[list["Mapped"], BeforeValidator(lambda raw: _mapping(raw))]


class Mapped(Strict):
    tipo: Annotated[str, AfterValidator(lambda v: v.strip().lower())]
    cobertura: str


def _mapping(raw: Any) -> Any:
    return [{"tipo": str(k), "cobertura": v} for k, v in raw.items()] if isinstance(raw, dict) else raw


class PayoutTerms(Strict):
    automatico_hasta: float
    tope_diario: float


class PremiumTerms(Strict):
    tolerancia: float


# --- Casos: el examen que la Compañía pone a sus propias reglas ----------------------------------------
class Expected(Strict):
    decision: Outcome
    prima: float | None = None


class Example(Strict):
    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=60)
    titulo: str = Field(min_length=1, max_length=120)
    datos: dict[str, bool | float | str]
    esperado: Expected


class Examples(Strict):
    casos: list[Example] = []
    # Qué decide esta Compañía en un documento del Golden Dataset, si no es lo que dice el dataset.
    documentos: dict[str, Outcome] = {}


class Section(Strict):
    criterios: list[Rule] = []
    pruebas: Examples = Examples()


class CoverSection(Section):
    campos: list[OwnField] = Field(default=[], max_length=60)
    condiciones: CoverTerms
    prima: Price


class ChangeSection(Section):
    condiciones: ChangeTerms


class ClaimSection(Section):
    condiciones: ClaimTerms


class PayoutSection(Section):
    condiciones: PayoutTerms


class PremiumSection(Section):
    condiciones: PremiumTerms


# --- Ramos configurables: un producto entero escrito con datos (ADR 015) --------------------------------
class Sublimit(Strict):
    cobertura: str
    hasta: float


def _named(key: str, value: str) -> Any:
    """En el fichero, `{Rescate: 50000}`; dentro, una lista, porque el orden cuenta."""
    return lambda raw: [{key: str(k), value: v} for k, v in raw.items()] if isinstance(raw, dict) else raw


class LineTerms(CoverTerms):
    # Lo más que se paga por una cobertura. Las que no figuran llegan a la suma asegurada.
    sublimites: Annotated[list[Sublimit], BeforeValidator(_named("cobertura", "hasta"))] = []


class DamageType(Mapped):
    # Sin ellos, el siniestro lo ve una persona.
    documentos: list[Literal["factura", "informe"]] = []


class LineClaimTerms(Strict):
    automatico_hasta: float  # importe a pagar
    tipos: list[DamageType]


class LineClaims(Section):
    condiciones: LineClaimTerms


class LineLookup(Strict):
    consulta: str
    con: str  # campo de la solicitud con el que se pregunta


Phrase = Annotated[
    str, AfterValidator(lambda v: " ".join(v.lower().split())), Field(min_length=3, max_length=60)
]


class Line(CoverSection):
    """Un Ramo que esta Compañía define. Lo tramitan los mismos workflows para todos."""

    id: str = Field(pattern=r"^[a-z][a-z0-9]{2,19}$")
    nombre: str = Field(min_length=3, max_length=40, pattern=r"^[^\W\d_][^:{}\n]*$")
    # Lo que lee la Clasificación para reconocer una solicitud.
    descripcion: str = Field(min_length=10, max_length=200, pattern=r"^[^\n]*$")
    # La reserva, si la IA no responde: cómo se titula y de qué habla.
    titulos: list[Phrase] = Field(default=[], max_length=10)
    palabras: list[Phrase] = Field(default=[], max_length=20)
    consultas: Annotated[list[LineLookup], BeforeValidator(_named("consulta", "con"))] = []
    condiciones: LineTerms
    siniestros: LineClaims


class Package(Strict):
    """Todas las reglas de una Compañía."""

    formato: Literal[1] = FORMAT
    compania: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=60)
    nombre: str = Field(min_length=1, max_length=80)
    property: CoverSection
    life: CoverSection
    suplementos: ChangeSection
    siniestros: ClaimSection
    pagos: PayoutSection
    primas: PremiumSection

    # Por orden de id: dos paquetes con los mismos Ramos son iguales se escriban como se escriban.
    ramos: Annotated[list[Line], AfterValidator(lambda found: sorted(found, key=lambda x: x.id))] = Field(
        default=[], max_length=20
    )

    @model_serializer(mode="wrap")
    def _without_lines(self, handler: Any) -> dict[str, Any]:
        """Sin Ramos configurables, el contenido y su huella son los de siempre."""
        out = handler(self)
        if not out.get("ramos"):
            out.pop("ramos", None)
        return out

    def line(self, name: str | None) -> Line | None:
        return next((x for x in self.ramos if x.id == name), None)

    def sections(self) -> dict[str, str]:
        """Secciones y cómo se llaman: las fijas y dos por cada Ramo configurable."""
        out = dict(SECTIONS)
        for x in self.ramos:
            out |= {x.id: x.nombre, f"{lines.CLAIMS}{x.id}": f"Siniestros de {x.nombre}"}
        return out

    def section(self, name: str) -> Any:
        if name in SECTIONS:
            return getattr(self, name)
        found = self.line(line_of(name))
        if found is None:
            raise KeyError(name)
        return found.siniestros if is_claims(name) else found

    def base(self, name: str) -> str | None:
        """El importe que multiplica la tarifa. En un Ramo configurable lo elige la Compañía."""
        return BASES.get(name) or (self.section(name).prima.base if is_cover(name) else None)

    def own_fields(self, name: str) -> list[OwnField]:
        return getattr(self.section(name), "campos", [])

    def known_facts(self, name: str) -> dict[str, Fact]:
        """Los datos que el producto conoce en una sección."""
        if name == "suplementos":
            ramo = FACTS[name]["ramo"]
            return FACTS[name] | {"ramo": replace(ramo, options=(*ramo.options, *(x.id for x in self.ramos)))}
        if name in FACTS:
            return FACTS[name]
        if is_claims(name):
            return FACTS["siniestros"]
        facts = {f.name: f for f in _LINE_FACTS}
        for use in self.section(name).consultas:
            for f in LOOKUP_FACTS.get(use.consulta, {}).values():
                facts[f.name] = replace(f, sources=(use.con,))
        return facts

    def facts(self, name: str) -> dict[str, Fact]:
        """Datos que pueden usar las reglas de una sección: los del producto y los propios."""
        return self.known_facts(name) | {f.id: f.fact() for f in self.own_fields(name)}

    def digest(self) -> str:
        """Huella del contenido. Dos versiones con la misma dicen lo mismo."""
        body = json.dumps(self.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(body.encode()).hexdigest()


# --- Comprobaciones que dependen del catálogo de datos --------------------------------------------------
PLACEHOLDER = re.compile(r"\{(\w*)\}")


@dataclass
class _Check:
    where: str
    found: list[str] = field(default_factory=list)

    def fail(self, what: str) -> None:
        self.found.append(f"{self.where}: {what}")

    def number(self, name: str, value: float, zero: bool = False) -> None:
        if not math.isfinite(value) or value < 0 or (value == 0 and not zero):
            self.fail(f"«{name}» no puede valer {value:g}")


def _condition(c: Condition, facts: dict[str, Fact], check: _Check) -> None:
    fact = facts.get(c.dato)
    if fact is None:
        return check.fail(f"el dato «{c.dato}» no existe. Se pueden usar: {', '.join(facts)}")
    if c.op not in OPERATORS_FOR[fact.type]:
        return check.fail(f"«{c.dato}» no admite «{c.op}», solo {' '.join(OPERATORS_FOR[fact.type])}")
    if fact.type == "si_no":
        ok = isinstance(c.valor, bool)
    elif fact.type in ("numero", "dinero", "proporcion"):
        ok = isinstance(c.valor, float) and not isinstance(c.valor, bool)
    elif c.op in ("en", "contiene"):
        ok = (
            isinstance(c.valor, list)
            and bool(c.valor)
            and all(_WORD.fullmatch(v) and v.strip() for v in c.valor)
        )
        ok = ok and (fact.type == "texto" or set(c.valor) <= set(fact.options))
    else:
        ok = c.valor in fact.options
    if not ok:
        allowed = f", solo {', '.join(fact.options)}" if fact.options else ""
        check.fail(f"valor no válido en «{c}»{allowed}")
    return None


def _own_fields(section: str, label: str, package: Package, out: list[str]) -> None:
    fields, known, specs = (
        package.own_fields(section),
        package.known_facts(section),
        specs_of(kind_of(section)),
    )
    names = {*known, *(s.name for s in specs)}
    labels = {s.label.lower() for s in specs}
    # Una condición mira datos del documento, no otro campo que a su vez dependa de algo.
    simple = {n: f for n, f in known.items() if f.sources == (n,)}
    simple |= {f.id: f.fact() for f in fields if not f.solo_si}
    for f in fields:
        check = _Check(f"{label}, campo «{f.id}»")
        if f.id in names:
            check.fail("ya existe con ese nombre")
        if f.etiqueta.lower() in labels:
            check.fail(f"ya hay un campo que se llama «{f.etiqueta}»")
        names.add(f.id)
        labels.add(f.etiqueta.lower())
        if (f.tipo == "opcion") != bool(f.valores) or len(set(f.valores)) < len(f.valores):
            check.fail("un campo de tipo «opcion» lleva sus valores, sin repetir, y los demás no llevan")
        if not all(_WORD.fullmatch(v) for v in f.valores):
            check.fail("los valores no pueden estar vacíos ni llevar comas o corchetes")
        for c in f.solo_si:
            if c.dato == f.id:
                check.fail("no puede depender de sí mismo")
            else:
                _condition(c, simple, check)
        out += check.found


def _rules(section: str, label: str, rules: list[Rule], facts: dict[str, Fact], out: list[str]) -> None:
    seen: set[str] = set()
    for r in rules:
        check = _Check(f"{label}, criterio «{r.id}»")
        if r.id in seen:
            check.fail("está repetido")
        seen.add(r.id)
        if r.entonces not in actions_of(section):
            check.fail(f"aquí no se puede «{r.entonces}», solo {' o '.join(actions_of(section))}")
        if not r.conditions():
            check.fail("no tiene ninguna condición")
        for c in r.conditions():
            _condition(c, facts, check)
        numeric = any(isinstance(c.valor, float) and not isinstance(c.valor, bool) for c in r.conditions())
        words = any(c.op == "contiene" for c in r.conditions())
        for name in PLACEHOLDER.findall(r.motivo):
            known = name in facts or (name == "limite" and numeric) or (name == "coincide" and words)
            if not known:
                check.fail(f"el motivo usa «{{{name}}}», que no existe en este criterio")
        if re.search(r"[{}]", PLACEHOLDER.sub("", r.motivo)):
            check.fail("el motivo tiene una llave suelta")
        out += check.found


def _step(base: str, s: Step, facts: dict[str, Fact], own: OwnField | None, check: _Check) -> None:
    kinds = [s.fijo is not None, s.tasa_por_mil is not None, s.factor is not None]
    if sum(kinds) != 1:
        return check.fail("indica una sola de estas: fijo, tasa_por_mil o factor")
    ways = [s.valores is not None, s.tramos is not None, s.por_cada_uno is not None]
    if s.fijo is not None:
        if any(ways) or s.resto is not None or s.si_no_consta is not None:
            check.fail("un paso fijo no lleva nada más")
        return check.number("fijo", s.fijo)
    fact = facts.get(s.dato or "")
    if fact is None or fact.name == "prima" or fact.name == base:
        return check.fail(f"el dato «{s.dato}» no se puede usar en el precio")
    numeric = fact.type in ("numero", "dinero")
    direct = s.tasa_por_mil is not None and numeric and not any(ways)
    if sum(ways) != 1 and not direct:
        return check.fail("indica una sola de estas: valores, tramos o por_cada_uno")
    options = fact.options or (("sí", "no") if fact.type == "si_no" else ())
    if s.valores is not None:
        names = [v.es for v in s.valores]
        if numeric or not names or len(set(names)) < len(names) or not all(names):
            check.fail("los valores están vacíos, repetidos o no sirven para este dato")
        if options and set(names) - set(options):
            check.fail(f"valores desconocidos; los de «{fact.name}» son {', '.join(options)}")
        if options and s.resto is None and set(options) - set(names):
            check.fail(f"faltan valores o un «resto»: {', '.join(sorted(set(options) - set(names)))}")
        for v in s.valores:
            check.number(v.es, v.vale)
    if s.tramos is not None:
        limits = [b.menor_que for b in s.tramos]
        if not numeric or not limits or limits != sorted(set(limits)):
            check.fail("los tramos van de menor a mayor, sin repetir, y solo con números")
        if s.resto is None:
            check.fail("falta el «resto», para lo que supera el último tramo")
        for b in s.tramos:
            check.number(f"menor que {b.menor_que:g}", b.vale)
    if s.por_cada_uno is not None:
        if not numeric or s.tasa_por_mil is not None:
            check.fail("«por_cada_uno» solo sirve en un factor con un dato numérico")
        check.number("por_cada_uno", s.por_cada_uno, zero=True)
    if s.resto is not None:
        if s.valores is None and s.tramos is None:
            check.fail("«resto» acompaña a valores o a tramos")
        check.number("resto", s.resto)
    unmatched = fact.type == "texto" and s.resto is None
    if (fact.may_miss or unmatched) and s.si_no_consta is None:
        check.fail("falta «si_no_consta»: este dato puede no constar o no reconocerse")
    if s.si_no_consta is not None:
        check.number("si_no_consta", s.si_no_consta)
    if own and own.solo_si and s.tasa_por_mil is not None:
        check.fail("la tasa no puede salir de un campo que no siempre se aplica")
    if own and own.si_falta == "recargo" and s.si_no_consta is not None:
        known = [v.vale for v in s.valores or []] + [b.vale for b in s.tramos or []]
        known += [s.resto] if s.resto is not None else []
        if s.por_cada_uno is not None or not known or s.si_no_consta < max(known):
            check.fail(
                "con «si_falta: recargo», no contestar no puede salir más barato que ninguna respuesta"
            )
    return None


def _bases(package: Package, section: str) -> list[str]:
    """Importes de la solicitud sobre los que se puede calcular la prima de un Ramo configurable."""
    own = [
        f.id
        for f in package.own_fields(section)
        if f.tipo == "dinero" and f.si_falta == "pedir" and not f.solo_si
    ]
    return ["suma_asegurada", *own]


def _price(section: str, label: str, p: Price, package: Package, out: list[str]) -> None:
    check = _Check(f"{label}, prima")
    if section in BASES:
        if p.base != BASES[section]:
            check.fail(f"la base tiene que ser «{BASES[section]}»")
    elif p.base not in _bases(package, section):
        check.fail(
            f"la base tiene que ser un importe que siempre conste: {', '.join(_bases(package, section))}"
        )
    check.number("prima_minima", p.prima_minima)
    check.number("recargo_por_cobertura", p.recargo_por_cobertura, zero=True)
    if not 0 < p.perfil.medio_desde <= p.perfil.alto_desde:
        check.fail("el perfil medio empieza antes que el alto")
    if not any(s.tasa_por_mil for s in p.pasos):
        check.fail("falta un paso con «tasa_por_mil»: sin él, la prima sería la suma asegurada")
    names = [s.nombre for s in p.pasos]
    if len(set(names)) < len(names):
        check.fail("hay pasos con el mismo nombre")
    out += check.found
    own = {f.id: f for f in package.own_fields(section)}
    for s in p.pasos:
        one = _Check(f"{label}, prima, paso «{s.nombre}»")
        _step(p.base, s, package.facts(section), own.get(s.dato or ""), one)
        out += one.found
    priced = {s.dato for s in p.pasos}
    for f in own.values():
        # Un criterio no puede callar que le falta el dato: o se pide, o lo ve una persona.
        used = {c.dato for r in package.section(section).criterios for c in r.conditions()}
        if f.si_falta == "recargo" and (f.id in used or f.id not in priced):
            out.append(
                f"{label}, campo «{f.id}»: «si_falta: recargo» solo vale para un campo de la prima "
                "que no use ningún criterio"
            )


def _examples(section: str, label: str, e: Examples, facts: dict[str, Fact], out: list[str]) -> None:
    ids = [c.id for c in e.casos]
    if len(set(ids)) < len(ids):
        out.append(f"{label}: hay casos con el mismo id")
    needed = {"property": ["suma_asegurada"], "life": ["capital"], "pagos": ["importe"]}
    needed |= {"siniestros": ["importe_a_pagar"], "primas": ["importe_esperado", "importe_recibido"]}
    if line_of(section):
        needed[section] = ["importe_a_pagar" if is_claims(section) else "suma_asegurada"]
    for c in e.casos:
        check = _Check(f"{label}, caso «{c.id}»")
        if missing := [n for n in needed.get(section, []) if n not in c.datos]:
            check.fail(f"falta {', '.join(missing)}")
        for name, value in c.datos.items():
            fact = facts.get(name)
            if fact is None or name in ("prima", "diferencia"):
                check.fail(f"el dato «{name}» no existe o lo calcula el motor")
                continue
            wanted = {"texto": str, "opcion": str, "si_no": bool}.get(fact.type, float)
            if type(value) is not wanted or (fact.type == "opcion" and value not in fact.options):
                check.fail(f"valor no válido en «{name}»")
        if c.esperado.prima is not None and not is_cover(section):
            check.fail("esta sección no calcula ninguna prima")
        out += check.found


def _line_names(p: Package) -> list[str]:
    ids, names = [x.id for x in p.ramos], [x.nombre.lower() for x in p.ramos]
    out = [
        f"Ramo «{i}»: ese nombre lo usa el producto"
        for i in ids
        if lines.kind(i) in lines.RESERVED or i in SECTIONS
    ]
    if len(set(ids)) < len(ids) or len({*names, "property", "life"}) < len(names) + 2:
        out.append("Hay ramos con el mismo id o el mismo nombre")
    return out


def _line(line: Line, out: list[str]) -> None:
    """Lo que solo tiene un Ramo configurable: coberturas con su límite, Consultas y tipos de siniestro."""
    check, terms, types = _Check(line.nombre), line.condiciones, line.siniestros.condiciones.tipos
    covers = terms.coberturas
    if not covers or len(set(covers)) < len(covers):
        check.fail("indica al menos una cobertura, sin repetir")
    limited = [x.cobertura for x in terms.sublimites]
    if set(limited) - set(covers) or len(set(limited)) < len(limited):
        check.fail("cada sublímite es de una cobertura del ramo, sin repetir")
    for x in terms.sublimites:
        check.number(f"sublímite de {x.cobertura}", x.hasta)
    names = [t.tipo for t in types]
    if not names or not all(names) or len(set(names)) < len(names):
        check.fail("indica los tipos de siniestro, sin vacíos ni repetidos")
    if other := {t.cobertura for t in types} - set(covers):
        check.fail(f"hay tipos de siniestro de coberturas que no tiene: {', '.join(sorted(other))}")
    if other := [c for c in covers if c not in {t.cobertura for t in types}]:
        check.fail(f"ningún tipo de siniestro corresponde a {', '.join(other)}")
    text = {"tomador", "nif"} | {
        f.id for f in line.campos if f.tipo == "texto" and f.si_falta == "pedir" and not f.solo_si
    }
    used = [u.consulta for u in line.consultas]
    if set(used) - set(LOOKUP_FACTS) or len(set(used)) < len(used):
        check.fail(f"las Consultas que existen son {', '.join(LOOKUP_FACTS)}, una vez cada una")
    for u in line.consultas:
        if u.con not in text:
            check.fail(
                f"la Consulta «{u.consulta}» necesita un campo de texto que siempre se pida, no «{u.con}»"
            )
    if not line.titulos and len(line.palabras) < 2:
        check.fail("indica algún título o dos palabras con las que reconocer una solicitud")
    out += check.found


def problems(p: Package) -> list[str]:
    """Por qué un paquete no se puede usar. Vacío si vale."""
    if clash := _line_names(p):
        return clash
    out: list[str] = []
    for name, label in p.sections().items():
        section = p.section(name)
        check = _Check(f"{label}, condiciones")
        for key, value in section.condiciones:
            if isinstance(value, float):
                # Con 0, nada se aprueba solo: es una decisión válida.
                check.number(key, value, zero=key in ("franquicia", "tolerancia", "automatico_hasta"))
        out += check.found
        if line_of(name) and not is_claims(name):
            _line(section, out)
        facts = p.facts(name)
        if is_cover(name):
            _own_fields(name, label, p, out)
        _rules(name, label, section.criterios, facts, out)
        _examples(name, label, section.pruebas, facts, out)
        if is_cover(name):
            _price(name, label, section.prima, p, out)
    mapped = [m.cobertura for m in p.siniestros.condiciones.cobertura_por_tipo]
    types = [m.tipo for m in p.siniestros.condiciones.cobertura_por_tipo]
    if not all(types) or len(set(types)) < len(types):
        out.append("Siniestros, condiciones: hay tipos de siniestro vacíos o repetidos")
    for name in BASES:
        covers = p.section(name).condiciones.coberturas
        if not covers or len(set(covers)) < len(covers):
            out.append(f"{SECTIONS[name]}, condiciones: indica al menos una cobertura, sin repetir")
        if other := [c for c in covers if c not in mapped]:
            out.append(
                f"{SECTIONS[name]}, condiciones: ningún tipo de siniestro corresponde a {', '.join(other)}"
            )
    if p.pagos.condiciones.automatico_hasta > p.pagos.condiciones.tope_diario:
        out.append("Pagos, condiciones: un pago automático no puede superar el tope diario")
    return out


# --- Diferencias -------------------------------------------------------------------------------------------
def changed_sections(a: Package, b: Package) -> list[str]:
    """También las de un Ramo que solo está en uno de los dos."""
    return [s for s in {**a.sections(), **b.sections()} if _content(a, s) != _content(b, s)]


def _content(p: Package, section: str) -> dict[str, Any]:
    """Los siniestros de un Ramo son otra sección: los aprueba otra persona."""
    if section not in p.sections():
        return {}
    body = p.section(section).model_dump(mode="json")
    if line_of(section) and not is_claims(section):
        body.pop("siniestros")
    return body


# Cómo se llama cada elemento de una lista.
NAMED = ("id", "nombre", "es", "tipo", "cobertura", "consulta")


def _flatten(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        if set(value) == {"dato", "op", "valor"}:
            yield path, str(Condition(**value))
            return
        for k, v in value.items():
            yield from _flatten(v, f"{path} › {k}" if path else str(k))
    elif isinstance(value, list):
        # Por nombre, no por posición: insertar un criterio no cambia los siguientes.
        named = [next((v[k] for k in NAMED if k in v), None) if isinstance(v, dict) else None
                 for v in value]  # fmt: skip
        if value and all(named) and len(set(named)) == len(named):
            for name, v in zip(named, value, strict=True):
                rest = {k: x for k, x in v.items() if x != name or k not in NAMED}
                yield from _flatten(rest, f"{path} › {name}")
            yield f"{path} › orden", " · ".join(map(str, named))
        else:
            yield (
                path,
                ", ".join(
                    str(Condition(**v)) if isinstance(v, dict) and "op" in v else str(v) for v in value
                ),
            )
    elif value is not None:
        yield (
            path,
            ("sí" if value else "no")
            if isinstance(value, bool)
            else (_plain(value) if isinstance(value, float) else str(value)),
        )


def differences(a: Package, b: Package) -> list[dict[str, str | None]]:
    """Qué cambia de `a` a `b`, un renglón por valor."""
    out = []
    for name in changed_sections(a, b):
        old, new = (dict(_flatten(_content(p, name))) for p in (a, b))
        for path in dict.fromkeys([*old, *new]):
            before, after = old.get(path), new.get(path)
            if path.endswith("› orden"):
                # El orden solo importa si cambia entre los que ya estaban.
                was, now = (x.split(" · ") if x else [] for x in (before, after))
                if [x for x in was if x in now] == [x for x in now if x in was]:
                    continue
            if (before or None) != (after or None):  # una lista vacía es lo mismo que no estar
                out.append({"section": name, "path": path, "before": before, "after": after})
    return out
