"""Paquete de reglas de una Compañía: qué puede contener y cuándo es válido (ADR 014, 015 y 016).

El paquete son datos. Aquí está su forma, no su contenido: ningún criterio, tarifa o límite de una
Compañía se escribe en este repositorio fuera de `companias/`. Los nombres de los campos son los de los
ficheros YAML, para que se lean igual en los dos sitios.
"""

import hashlib
import json
import math
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from itertools import pairwise
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

from . import lines, rulebook_v1
from .interop.canonical.catalogs import DGSFP_LINES, EIAC_CHARGES
from .interop.canonical.events import EVENTS
from .llm.schemas import FieldSpec, contract_specs, line_specs
from .lookups import LINE_LOOKUPS

FORMAT = 2
Then = Literal["rechazar", "revisar", "siu", "cambiar", "no_renovar"]
Outcome = Literal["aprobar", "revisar", "rechazar", "siu", "cambiar", "no_renovar"]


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
    "suplementos": (
        Fact("ramo", "Ramo de la póliza", "opcion"),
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
    "renovaciones": (
        Fact("ramo", "Ramo de la póliza", "opcion"),
        Fact("siniestros", "Siniestros del periodo", "numero"),
        Fact("importe_siniestros", "Importe de los siniestros del periodo", "dinero"),
        Fact("siniestralidad", "Siniestralidad: siniestros entre prima", "proporcion"),
        Fact("siniestros_abiertos", "Siniestros sin cerrar", "numero"),
        Fact("siniestros_en_siu", "Siniestros derivados a SIU", "numero"),
        Fact("prima_cobrada", "La prima del periodo está cobrada", "si_no"),
        Fact("prima_actual", "Prima actual", "dinero"),
        Fact("prima_tarifa", "Prima con la tarifa de hoy", "dinero", may_miss=True),
        Fact("variacion_prima", "Variación de la prima con la tarifa de hoy", "proporcion", may_miss=True),
    ),
    "herramientas": (),
    "integraciones": (),
}  # fmt: skip
FACTS = {section: {f.name: f for f in facts} for section, facts in _FACTS.items()}
# Lo que aporta cada Consulta de un Ramo: clave de la respuesta -> dato.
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
        "fire_station_km": Fact("km_bomberos", "Distancia al parque de bomberos (km)", "numero", may_miss=True),
    },
    "catastro": {
        "year": Fact("anio_catastro", "Año según Catastro", "numero", may_miss=True),
    },
    "mortalidad": {
        "qx_per_mille": Fact("mortalidad", "Mortalidad (qx por mil)", "numero", may_miss=True),
    },
}  # fmt: skip

# Las que tiene cualquier Compañía. Las demás son las de sus Ramos.
SECTIONS = {
    "suplementos": "Suplementos",
    "siniestros": "Siniestros",
    "pagos": "Pagos",
    "primas": "Primas",
    "renovaciones": "Renovaciones",
    "herramientas": "Herramientas",
    "integraciones": "Integraciones",
}
# Las que un paquete puede no tener: los anteriores a que existieran se siguen leyendo.
OPTIONAL = ("renovaciones", "herramientas", "integraciones")
SECTION_OF = {
    "ENDORSEMENT": "suplementos",
    "CLAIM": "siniestros",
    "PAYOUT": "pagos",
    "PREMIUM": "primas",
    "RENEWAL": "renovaciones",
}
KIND_OF = {section: kind for kind, section in SECTION_OF.items()}
# Solo suscripción rechaza por una regla de la Compañía. El dinero que ya se debe no lo niega una regla: lo mira
# una persona.
COVER_ACTIONS: tuple[Then, ...] = ("rechazar", "revisar")
ACTIONS: dict[str, tuple[Then, ...]] = {
    "suplementos": ("revisar",),
    "siniestros": ("revisar", "siu"),
    "pagos": ("revisar",),
    "primas": ("revisar",),
    "renovaciones": ("cambiar", "no_renovar", "revisar"),
    "herramientas": (),
    "integraciones": (),
}


# --- Secciones de los Ramos: `ciber` y, si tiene reglas de siniestros propias, `siniestros_ciber` ---------
def line_of(section: str) -> str | None:
    """El Ramo al que pertenece una sección, o None si es de las fijas."""
    return None if section in SECTIONS else section.removeprefix(lines.CLAIMS)


def is_claims(section: str) -> bool:
    return section == "siniestros" or section.startswith(lines.CLAIMS)


def is_cover(section: str) -> bool:
    """Si tiene tarifa: la suscripción de cada Ramo."""
    return line_of(section) is not None and not is_claims(section)


def section_of(kind: str) -> str:
    return SECTION_OF.get(kind) or lines.section(kind)


def kind_of(section: str) -> str:
    if is_claims(section):
        return "CLAIM"
    return KIND_OF.get(section) or lines.kind(section)


def actions_of(section: str) -> tuple[Then, ...]:
    if section in ACTIONS:
        return ACTIONS[section]
    return ACTIONS["siniestros"] if is_claims(section) else COVER_ACTIONS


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
Word = Annotated[str, AfterValidator(lambda v: v.strip().lower()), Field(min_length=1, max_length=60)]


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


# --- Campos de un Ramo ---------------------------------------------------------------------------------------
class Group(Strict):
    """Lo que dice un texto, reducido a una opción: `Rociadores automáticos` es `rociadores`."""

    es: Annotated[str, AfterValidator(lambda v: v.strip().lower())]
    si_dice: list[Word] = Field(min_length=1)
    salvo: list[Word] = []

    def fits(self, says: Callable[[str], bool]) -> bool:
        return any(map(says, self.si_dice)) and not any(map(says, self.salvo))


class Grouping(Strict):
    grupos: list[Group] = Field(min_length=1)  # gana el primero que encaja
    resto: Annotated[str, AfterValidator(lambda v: v.strip().lower())]

    def options(self) -> list[str]:
        return [*(g.es for g in self.grupos), self.resto]


def _one_line(text: str) -> str:
    return " ".join(text.split())


OtherName = Annotated[
    str, AfterValidator(_one_line), Field(min_length=3, max_length=60, pattern=r"^[^\W_][^:{},\n]*$")
]


class Readable(Strict):
    """Indicaciones de lectura: cómo se encuentra un dato y qué cuenta como tal (ADR 017)."""

    como_leerlo: Annotated[str, AfterValidator(_one_line)] = Field(default="", max_length=300)
    tambien_aparece_como: list[OtherName] = Field(default=[], max_length=10)
    no_confundir_con: list[OtherName] = Field(default=[], max_length=10)
    ejemplo: Annotated[str, AfterValidator(_one_line)] = Field(default="", max_length=200)

    def hints(self) -> dict[str, Any]:
        """Como las recibe quien lee."""
        return {
            "how": self.como_leerlo,
            "also": tuple(self.tambien_aparece_como),
            "unlike": tuple(self.no_confundir_con),
            "example": self.ejemplo,
        }


HINTS = tuple(Readable.model_fields)


class OwnField(Readable):
    """Un dato de la solicitud. Se busca en los documentos por su etiqueta y se pide al bróker si hace falta."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=40)
    etiqueta: str = Field(min_length=3, max_length=48, pattern=r"^[^\W\d_][^:{}\n]*$")
    tipo: Literal["texto", "numero", "entero", "dinero", "si_no", "opcion"]
    valores: list[Annotated[str, AfterValidator(lambda v: v.strip().lower())]] = []
    pregunta: str = Field(default="", max_length=200)
    # Todas tienen que cumplirse. Si no, el dato no se aplica a ese riesgo: ni se pide ni cuenta.
    solo_si: list[Condition] = []
    # `si_se_usa`: se pide solo mientras lo use alguna regla.
    si_falta: Literal["pedir", "si_se_usa", "revisar", "recargo"] = "pedir"
    # Solo en un texto: las reglas ven a qué grupo pertenece, no lo que pone.
    agrupa: Grouping | None = None

    @property
    def asked(self) -> bool:
        """Las reglas pueden contar con que consta: si lo usan, se le pide al bróker."""
        return self.si_falta in ("pedir", "si_se_usa") and not self.solo_si

    def fact(self) -> Fact:
        type_: Any = "opcion" if self.agrupa else "numero" if self.tipo == "entero" else self.tipo
        options = self.agrupa.options() if self.agrupa else self.valores
        missing = self.si_falta not in ("pedir", "si_se_usa")
        return Fact(self.id, self.etiqueta, type_, (self.id,), tuple(options), missing)

    def value(self, raw: Any, says: Callable[[str], bool] | None = None) -> Any:
        """El dato como lo usan las reglas. `says`: si el texto habla de una palabra; sin él, si la contiene."""
        if self.agrupa is None or raw is None or raw in self.agrupa.options():
            return raw
        text = str(raw).lower()
        return next(
            (g.es for g in self.agrupa.grupos if g.fits(says or text.__contains__)), self.agrupa.resto
        )


class Derived(Strict):
    """Un dato que se calcula con otros. Lleva `diferencia` o `declara`."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=40)
    etiqueta: str = Field(min_length=3, max_length=48, pattern=r"^[^\W\d_][^:{}\n]*$")
    diferencia: tuple[str, str] | None = None  # entre dos números, sin signo
    declara: str | None = None  # si ese texto dice algo que no esté en `salvo`
    salvo: list[Word] = []

    @property
    def operands(self) -> tuple[str, ...]:
        return self.diferencia or ((self.declara,) if self.declara else ())

    def value(self, values: dict[str, Any]) -> Any:
        """None si falta alguno de los datos de los que sale."""
        if any(values.get(n) is None for n in self.operands):
            return None
        if self.diferencia:
            a, b = (values[n] for n in self.diferencia)
            return abs(a - b)
        return str(values[self.declara or ""]).strip().lower() not in ("", *self.salvo)


class SumField(Readable):
    """El importe asegurado: lo que limita quién decide y cuántas firmas hacen falta."""

    # Lista cerrada: el siniestro, el Suplemento y la póliza ya emitida la buscan con uno de estos nombres.
    campo: Literal["suma_asegurada", "capital"] = "suma_asegurada"
    etiqueta: str = Field(
        default="Suma asegurada", min_length=3, max_length=48, pattern=r"^[^\W\d_][^:{}\n]*$"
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


class Changes(Strict):
    """Lo que cambia en una póliza al renovarla. Si saltan varios criterios, los recargos se suman y manda la Franquicia mayor."""

    recargo: float | None = None  # proporción sobre la prima con la tarifa de hoy
    franquicia: float | None = None  # si la póliza ya tiene una mayor, se queda la suya


class RenewalRule(Rule):
    cambios: Changes | None = None  # con `cambiar`, y solo entonces


class RenewalTerms(Strict):
    buscar_con_dias: int  # antes del vencimiento
    variacion_automatica: float  # proporción de prima, arriba o abajo, que no necesita a una persona


class Section(Strict):
    criterios: list[Rule] = []
    pruebas: Examples = Examples()


class ChangeSection(Section):
    condiciones: ChangeTerms


class ClaimSection(Section):
    condiciones: ClaimTerms


class PayoutSection(Section):
    condiciones: PayoutTerms


class PremiumSection(Section):
    condiciones: PremiumTerms


class RenewalSection(Section):
    criterios: list[RenewalRule] = []
    condiciones: RenewalTerms


# --- Ramos: un producto entero escrito con datos (ADR 015 y 016) ----------------------------------------
class Sublimit(Strict):
    cobertura: str
    hasta: float


def _named(key: str, value: str) -> Any:
    """En el fichero, `{Rescate: 50000}`; dentro, una lista, porque el orden cuenta."""
    return lambda raw: [{key: str(k), value: v} for k, v in raw.items()] if isinstance(raw, dict) else raw


class DeductibleOption(Strict):
    importe: float
    vale: float  # por cuánto se multiplica la prima


def _amounts(raw: Any) -> Any:
    """En el fichero, `{500: 0.93}`."""
    return [{"importe": k, "vale": v} for k, v in raw.items()] if isinstance(raw, dict) else raw


class Months(Strict):
    """Cuánto puede durar una póliza sin que lo vea nadie."""

    minimo: int = Field(default=12, ge=1, le=120)
    maximo: int = Field(default=12, ge=1, le=120)


class Tax(Strict):
    """Un impuesto o recargo que se cobra con la prima. Los de la suma asegurada son por año."""

    nombre: str = Field(min_length=3, max_length=60, pattern=r"^[^\n]*$")
    sobre: Literal["prima", "suma"]
    vale: float  # en proporción a su base


Frequency = Literal["anual", "semestral", "trimestral", "mensual"]


class Covers(BaseModel):
    """En qué se aparta una póliza de las coberturas de su Ramo, porque lo ha pedido el bróker."""

    removed: list[str] = []
    added: list[str] = []


class CoverPrice(Strict):
    cobertura: str = Field(min_length=3, max_length=60, pattern=r"^[^\W\d_][^:{},\n]*$")
    vale: float  # por cuánto se multiplica la prima


def _priced(raw: Any) -> Any:
    """En el fichero, `{Cristales: 0.97}`."""
    return [{"cobertura": str(k), "vale": v} for k, v in raw.items()] if isinstance(raw, dict) else raw


class BrokerChanges(Strict):
    """Lo que el bróker puede pedir al contestar a una Oferta sin que lo vea nadie (ADR 028)."""

    efecto_dias: int = Field(default=0, ge=0, le=180)  # antes o después de la fecha aprobada
    forma_de_pago: bool = False  # cualquiera de las que ofrece el Ramo
    quitar_coberturas: Annotated[list[CoverPrice], BeforeValidator(_priced)] = []
    anadir_coberturas: Annotated[list[CoverPrice], BeforeValidator(_priced)] = []


class LineTerms(CoverTerms):
    # Las que el bróker puede elegir en vez de la del Ramo sin que lo vea nadie.
    otras_franquicias: Annotated[list[DeductibleOption], BeforeValidator(_amounts)] = []
    validez_oferta_dias: int = Field(default=30, ge=1, le=365)
    # Lo más que se paga por una cobertura. Las que no figuran llegan a la suma asegurada.
    sublimites: Annotated[list[Sublimit], BeforeValidator(_named("cobertura", "hasta"))] = []
    duracion_meses: Months = Months()
    # Las que se ofrecen, con su recargo en proporción a la prima. El pago anual siempre se admite.
    formas_de_pago: dict[Frequency, float] = {}
    impuestos: list[Tax] = Field(default=[], max_length=10)
    cambios_del_broker: BrokerChanges = BrokerChanges()

    @property
    def payments(self) -> dict[str, float]:
        return {"anual": 0.0, **self.formas_de_pago}

    @property
    def every_cover(self) -> list[str]:
        """También las que solo tiene quien las pide."""
        return [*self.coberturas, *(c.cobertura for c in self.cambios_del_broker.anadir_coberturas)]

    def covered(self, covers: Covers) -> list[str]:
        """Las coberturas con lo que ha pedido el bróker, si estas reglas todavía lo admiten."""
        optional = {c.cobertura for c in self.cambios_del_broker.quitar_coberturas}
        gone = optional & set(covers.removed)
        extra = [c for c in self.every_cover if c not in self.coberturas and c in covers.added]
        return [*(c for c in self.coberturas if c not in gone), *extra]

    def cover_steps(self, covers: Covers) -> list[dict[str, Any]]:
        """Lo que eso cambia en la prima, como un paso más de la tarifa."""
        changes = self.cambios_del_broker
        without = [("Sin", c) for c in changes.quitar_coberturas if c.cobertura in covers.removed]
        extra = [("Con", c) for c in changes.anadir_coberturas if c.cobertura in covers.added]
        return [{"label": f"{w} la cobertura {c.cobertura}", "factor": c.vale} for w, c in without + extra]


# Condiciones que un paquete guardado puede no tener, y lo que valen entonces.
ADDED_LATER = {
    "duracion_meses": Months().model_dump(),
    "formas_de_pago": {},
    "impuestos": [],
    "cambios_del_broker": BrokerChanges().model_dump(),
}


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
    con: str | list[str]  # campo de la solicitud con el que se pregunta, o los que hagan falta

    @property
    def fields(self) -> tuple[str, ...]:
        return (self.con,) if isinstance(self.con, str) else tuple(self.con)

    def given(self, values: dict[str, Any]) -> list[Any] | None:
        """Lo que se envía a una Herramienta, en el orden de `recibe`, o None si falta algún dato."""
        found = [values.get(n) for n in self.fields]
        return None if any(v is None for v in found) else found

    def argument(self, values: dict[str, Any]) -> Any:
        """Lo que se envía a la fuente, o None si falta algún dato."""
        given = [values.get(n) for n in self.fields]
        if any(v is None for v in given):
            return None
        return str(given[0]) if isinstance(self.con, str) else given


# --- Herramientas: Consultas que añade la Compañía, en un servicio suyo (ADR 029) ------------------------------
Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{2,39}$")]
Label = Annotated[str, Field(min_length=3, max_length=60, pattern=r"^[^\W\d_][^:{}\n]*$")]
# Lo que añade la plataforma a cada respuesta.
RESERVED = ("found", "failed", "skipped", "label", "labels")
# Con http solo se llama a un servicio de la misma red, que no lleva punto en el nombre.
TOOL_URL = re.compile(r"(?:https://[\w.-]+|http://[\w-]+)(?::\d{1,5})?(?:/[\w./~-]*)?")


class ToolInput(Strict):
    nombre: Name
    tipo: Literal["texto", "numero", "entero", "dinero", "si_no", "opcion"]


class ToolOutput(Strict):
    id: Name  # cómo lo llaman las reglas
    campo: str = Field(default="", pattern=r"^[A-Za-z_]\w{0,39}$|^$")  # cómo lo llama el servicio, si es otro
    etiqueta: Label
    # Sin textos: lo que escribe un tercero no se interpreta.
    tipo: Literal["numero", "dinero", "proporcion", "si_no", "opcion"]
    valores: list[Word] = Field(default=[], max_length=30)

    @property
    def key(self) -> str:
        return self.campo or self.id

    def fact(self, sources: tuple[str, ...] = ()) -> Fact:
        return Fact(self.id, self.etiqueta, self.tipo, sources, tuple(self.valores), may_miss=True)

    def accepts(self, value: Any) -> bool:
        if self.tipo == "si_no":
            return isinstance(value, bool)
        if self.tipo == "opcion":
            return isinstance(value, str) and value in self.valores
        return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


class ToolExample(Strict):
    """Datos ficticios con los que se prueba el servicio. Sin `responde`, no le tiene que constar nada."""

    envia: dict[str, bool | float | str]
    responde: dict[str, bool | float | str] = {}


class Tool(Strict):
    """Dónde se pregunta, qué se envía y qué contesta. El código es del cliente y corre aparte."""

    id: Name
    nombre: Label
    descripcion: str = Field(min_length=10, max_length=200, pattern=r"^[^\n]*$")
    url: str = Field(max_length=300)
    # Si pide contraseña. La de verdad está en el servidor, en `TOOL_KEY_<ID>`.
    clave: bool = False
    segundos: float = Field(default=5, ge=0.5, le=10)
    recibe: Annotated[list[ToolInput], BeforeValidator(_named("nombre", "tipo"))] = Field(
        min_length=1, max_length=5
    )
    devuelve: list[ToolOutput] = Field(min_length=1, max_length=20)
    # Cuando contesta que no le consta. Si no contesta, siempre lo mira una persona.
    si_no_consta: Literal["revisar", "seguir"] = "revisar"
    ejemplos: list[ToolExample] = Field(min_length=2, max_length=20)

    @property
    def types(self) -> tuple[str, ...]:
        return tuple(x.tipo for x in self.recibe)

    @property
    def unknown(self) -> str:
        """Por qué falta un dato suyo. Vacío: no es una duda."""
        return f"Sin respuesta útil: {self.nombre}" if self.si_no_consta == "revisar" else ""

    def problems(self) -> list[str]:
        check = _Check(f"Herramienta «{self.id}»")
        if not TOOL_URL.fullmatch(self.url):
            check.fail(
                "la url empieza por https://, o por http:// si el servicio está en la misma red, "
                "y no lleva usuario, contraseña ni parámetros"
            )
        inputs, ids = [x.nombre for x in self.recibe], [x.id for x in self.devuelve]
        keys = [x.key for x in self.devuelve]
        if any(len(set(names)) < len(names) for names in (inputs, ids, keys)):
            check.fail("hay datos repetidos en «recibe» o en «devuelve»")
        if used := set(keys) & set(RESERVED):
            check.fail(f"«{', '.join(sorted(used))}» no puede ser el nombre de un dato: ponle otro")
        for x in self.devuelve:
            if (x.tipo == "opcion") != bool(x.valores) or len(set(x.valores)) < len(x.valores):
                check.fail(
                    f"«{x.id}»: un dato de tipo «opcion» lleva sus valores, sin repetir, y los demás no"
                )
        outputs = {x.key: x for x in self.devuelve}
        for n, e in enumerate(self.ejemplos, 1):
            if set(e.envia) != set(inputs):
                check.fail(f"el ejemplo {n} tiene que enviar {', '.join(inputs)}")
            for k, v in e.responde.items():
                if k not in outputs or not outputs[k].accepts(v):
                    check.fail(f"el ejemplo {n} espera en «{k}» algo que «devuelve» no admite")
        if len({bool(e.responde) for e in self.ejemplos}) < 2:
            check.fail("hace falta un ejemplo con respuesta y otro sin «responde», que no le conste")
        return check.found


class NoTerms(Strict):
    pass


class ToolSection(Section):
    condiciones: NoTerms = NoTerms()
    lista: Annotated[list[Tool], AfterValidator(lambda found: sorted(found, key=lambda x: x.id))] = Field(
        min_length=1, max_length=30
    )


# --- Integraciones (ADR 030) ---------------------------------------------------------------------------------
BrokerId = Annotated[str, Field(pattern=r"^[A-Z0-9][A-Z0-9-]{1,39}$")]
# Código de un mediador o de una clave de EIAC.
DgsfpCode = Annotated[str, Field(pattern=r"^[A-Z0-9][A-Z0-9/ -]{3,21}$")]
EiacCode = Annotated[str, Field(pattern=r"^[A-Z0-9]{2,5}$")]
ClaimCode = Annotated[str, Field(pattern=r"^(1\d|2[01])(\d\d)?$")]  # claves_tipologiasiniestro


class EiacTerms(Strict):
    """Cómo se llama en EIAC lo que tiene esta Compañía. Lo que falta aquí no se exporta, y el lote dice por qué."""

    entidad: str = Field(pattern=r"^[A-Z]\d{4}$")  # clave de la DGSFP
    mediadores: dict[BrokerId, DgsfpCode] = {}
    sin_eiac: list[BrokerId] = Field(
        default=[], max_length=500
    )  # trabajan solo por correo: no se les hacen lotes
    ramos: dict[str, str] = {}  # id del Ramo -> ramo de la DGSFP
    # Nombre del impuesto o recargo -> clase de cargo. Sin él, va como no informado, con su nombre.
    cargos: dict[str, EiacCode] = {}
    tipologias: dict[
        str, ClaimCode
    ] = {}  # Cobertura -> tipología de siniestro. Sin ella, su siniestro no sale


class IntegrationExample(Strict):
    """Datos ficticios. Con `envia`, una entrada; con `evento`, una salida que inventa la plataforma."""

    envia: Any = None
    # De la respuesta, lo que tiene que coincidir. Vacío en una entrada: el servicio tiene que rechazarla.
    responde: dict[str, Any] = {}
    evento: str | None = None


class Integration(Strict):
    """Un traductor de la Compañía o de un bróker: un servicio HTTP que habla CDR por un lado y lo suyo por el otro."""

    id: Name
    nombre: Label
    descripcion: str = Field(min_length=10, max_length=200, pattern=r"^[^\n]*$")
    direccion: Literal["entrada", "salida", "ambas"]
    url: str = Field(max_length=300)
    # Si pide contraseña. La de verdad está en el servidor, en `INTEGRATION_KEY_<ID>`.
    clave: bool = True
    segundos: float = Field(default=10, ge=0.5, le=30)
    eventos: list[str] = Field(default=[], max_length=len(EVENTS))  # los que recibe, si es de salida
    brokers: list[BrokerId] = Field(default=[], max_length=200)  # sin ninguno, los de todos
    ejemplos: list[IntegrationExample] = Field(min_length=1, max_length=20)

    @property
    def inbound(self) -> bool:
        return self.direccion != "salida"

    @property
    def outbound(self) -> bool:
        return self.direccion != "entrada"

    def wants(self, event_type: str, broker_id: str) -> bool:
        return self.outbound and event_type in self.eventos and broker_id in (self.brokers or [broker_id])

    def problems(self) -> list[str]:
        check = _Check(f"Integración «{self.id}»")
        if not TOOL_URL.fullmatch(self.url):
            check.fail(
                "la url empieza por https://, o por http:// si el servicio está en la misma red, "
                "y no lleva usuario, contraseña ni parámetros"
            )
        if unknown := [e for e in self.eventos if e not in EVENTS]:
            check.fail(f"no existe el evento {', '.join(unknown)}: hay {', '.join(EVENTS)}")
        if self.outbound != bool(self.eventos):
            check.fail("los «eventos» van si la dirección es salida o ambas, y solo entonces")
        if len(set(self.eventos)) < len(self.eventos) or len(set(self.brokers)) < len(self.brokers):
            check.fail("hay eventos o brókeres repetidos")
        received = [e for e in self.ejemplos if e.evento is None]
        for n, e in enumerate(self.ejemplos, 1):
            if (e.evento is None) == (e.envia is None):
                check.fail(f"el ejemplo {n} lleva «envia», si es de entrada, o «evento», si es de salida")
            elif e.evento is not None and e.evento not in self.eventos:
                check.fail(f"el ejemplo {n} usa un evento que no está en «eventos»")
            elif e.evento is not None and e.responde.get("status", "ACCEPTED") not in (
                "ACCEPTED",
                "REJECTED",
            ):
                check.fail(f"el ejemplo {n} espera un «status» que no es ACCEPTED ni REJECTED")
        if not self.inbound and received:
            check.fail("los ejemplos con «envia» son de entrada, y esta integración es de salida")
        if self.inbound and len({bool(e.responde) for e in received}) < 2:
            check.fail(
                "de entrada hace falta un ejemplo con «responde» y otro sin él, que el servicio rechace"
            )
        if self.outbound and not any(e.evento for e in self.ejemplos):
            check.fail("de salida hace falta un ejemplo con «evento»")
        return check.found


class IntegrationSection(Section):
    condiciones: NoTerms = NoTerms()
    eiac: EiacTerms | None = None
    lista: Annotated[list[Integration], AfterValidator(lambda found: sorted(found, key=lambda x: x.id))] = (
        Field(default=[], max_length=50)
    )

    def problems(self) -> list[str]:
        out = [x for i in self.lista for x in i.problems()]
        if len({i.id for i in self.lista}) < len(self.lista):
            out.append("Integraciones: hay dos con el mismo id")
        if self.criterios or self.pruebas != Examples():
            out.append("Integraciones: no llevan criterios ni casos")
        if self.eiac and (wrong := sorted(set(self.eiac.ramos.values()) - set(DGSFP_LINES))):
            out.append(f"Integraciones, eiac: {', '.join(wrong)} no es un ramo de la DGSFP")
        if self.eiac and (both := sorted(set(self.eiac.sin_eiac) & set(self.eiac.mediadores))):
            out.append(f"Integraciones, eiac: {', '.join(both)} está en «mediadores» y en «sin_eiac»")
        if self.eiac and (wrong := sorted(set(self.eiac.cargos.values()) - EIAC_CHARGES)):
            out.append(f"Integraciones, eiac: {', '.join(wrong)} no es una clase de cargo")
        if not self.eiac and not self.lista:
            out.append("Integraciones: está vacía")
        return out


class Investigation(Strict):
    """Si la tarifa no reconoce la actividad, un agente la investiga con Consultas (ADR 011)."""

    actividad: str
    direccion: str | None = None  # para consultar la última inspección


Phrase = Annotated[
    str, AfterValidator(lambda v: " ".join(v.lower().split())), Field(min_length=3, max_length=60)
]


class Line(Section):
    """Un Ramo que esta Compañía define. Lo tramitan los mismos workflows para todos."""

    campos: list[OwnField] = Field(default=[], max_length=60)
    prima: Price

    id: str = Field(pattern=r"^[a-z][a-z0-9]{2,19}$")
    nombre: str = Field(min_length=3, max_length=40, pattern=r"^[^\W\d_][^:{}\n]*$")
    # Lo que lee la Clasificación para reconocer una solicitud.
    descripcion: str = Field(min_length=10, max_length=200, pattern=r"^[^\n]*$")
    # La reserva, si la IA no responde: cómo se titula y de qué habla.
    titulos: list[Phrase] = Field(default=[], max_length=10)
    palabras: list[Phrase] = Field(default=[], max_length=20)
    consultas: Annotated[list[LineLookup], BeforeValidator(_named("consulta", "con"))] = []
    condiciones: LineTerms
    suma: SumField = SumField()
    calculados: list[Derived] = Field(default=[], max_length=20)
    investigacion: Investigation | None = None
    # `propuesta`: lo que rechace un criterio lo firma una persona.
    rechazo: Literal["automatico", "propuesta"] = "automatico"
    # Sin ellas, sus siniestros siguen las comunes de la Compañía.
    siniestros: LineClaims | None = None

    @property
    def on_people(self) -> bool:
        return self.id in lines.ON_PEOPLE or any(u.consulta == "mortalidad" for u in self.consultas)

    @property
    def proposes_rejection(self) -> bool:
        """En un seguro de personas, siempre: es un control del producto."""
        return self.rechazo == "propuesta" or self.on_people

    def specs(self) -> list[FieldSpec]:
        """Los campos que llevan todas las solicitudes, con el nombre que este Ramo da a su importe."""
        specs = line_specs(self.suma.campo, self.suma.etiqueta)
        return [replace(s, **self.suma.hints()) if s.name == self.suma.campo else s for s in specs]

    def readable(self) -> dict[str, Readable]:
        """Los datos que admiten Indicaciones de lectura."""
        return {self.suma.campo: self.suma, **{f.id: f for f in self.campos}}


class Package(Strict):
    """Todas las reglas de una Compañía."""

    formato: Literal[2] = FORMAT
    compania: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=60)
    nombre: str = Field(min_length=1, max_length=80)
    suplementos: ChangeSection
    siniestros: ClaimSection
    pagos: PayoutSection
    primas: PremiumSection
    renovaciones: RenewalSection | None = None  # sin ella, no se tramitan
    herramientas: ToolSection | None = None
    integraciones: IntegrationSection | None = None

    # Por orden de id: dos paquetes con los mismos Ramos son iguales se escriban como se escriban.
    ramos: Annotated[list[Line], AfterValidator(lambda found: sorted(found, key=lambda x: x.id))] = Field(
        default=[], max_length=20
    )

    @model_validator(mode="before")
    @classmethod
    def _of_any_format(cls, raw: Any) -> Any:
        """Una versión guardada no se edita: la que tenía Property y Life aparte se lee como la de ahora."""
        return rulebook_v1.upgrade(raw)

    def line(self, name: str | None) -> Line | None:
        return next((x for x in self.ramos if x.id == name), None)

    def tool(self, name: str) -> Tool | None:
        """La Herramienta con ese nombre. Si se llama como una Consulta del producto, la sustituye."""
        return next((x for x in self.herramientas.lista if x.id == name), None) if self.herramientas else None

    def integration(self, name: str) -> Integration | None:
        return next((x for x in getattr(self.integraciones, "lista", []) if x.id == name), None)

    def lookup_facts(self, name: str) -> dict[str, Fact]:
        """Lo que aporta una Consulta: clave de la respuesta -> dato."""
        tool = self.tool(name)
        return {x.key: x.fact() for x in tool.devuelve} if tool else LOOKUP_FACTS.get(name, {})

    def lookup_names(self) -> list[str]:
        return list(dict.fromkeys([*LOOKUP_FACTS, *(x.id for x in getattr(self.herramientas, "lista", []))]))

    def sections(self) -> dict[str, str]:
        """Secciones y cómo se llaman: las de cada Ramo y las fijas."""
        out = {}
        for x in self.ramos:
            out[x.id] = x.nombre
            if x.siniestros:
                out[f"{lines.CLAIMS}{x.id}"] = f"Siniestros de {x.nombre}"
        return out | {k: v for k, v in SECTIONS.items() if k not in OPTIONAL or getattr(self, k)}

    def section(self, name: str) -> Any:
        if name in SECTIONS:
            if (fixed := getattr(self, name)) is None:
                raise KeyError(name)
            return fixed
        found = self.line(line_of(name))
        out = found.siniestros if found and is_claims(name) else found
        if out is None:
            raise KeyError(name)
        return out

    def base(self, name: str) -> str | None:
        """El importe que multiplica la tarifa."""
        return self.section(name).prima.base if is_cover(name) else None

    def own_fields(self, name: str) -> list[OwnField]:
        return getattr(self.section(name), "campos", [])

    def known_facts(self, name: str) -> dict[str, Fact]:
        """Los datos que el producto conoce en una sección."""
        if name in ("suplementos", "renovaciones"):
            ramo = FACTS[name]["ramo"]
            return FACTS[name] | {"ramo": replace(ramo, options=(*ramo.options, *(x.id for x in self.ramos)))}
        if name in FACTS:
            return FACTS[name]
        if is_claims(name):
            return FACTS["siniestros"]
        line = self.section(name)
        facts = {f.name: f for f in line_facts(line.suma)}
        for use in line.consultas:
            for f in self.lookup_facts(use.consulta).values():
                facts[f.name] = replace(f, sources=use.fields)
        return facts

    def facts(self, name: str) -> dict[str, Fact]:
        """Datos que pueden usar las reglas de una sección: los del producto, sus campos y los calculados."""
        facts = self.known_facts(name) | {f.id: f.fact() for f in self.own_fields(name)}
        for d in getattr(self.section(name), "calculados", []):
            of = [facts[n] for n in d.operands if n in facts]
            sources = tuple(dict.fromkeys(s for f in of for s in f.sources))
            type_: Any = "numero" if d.diferencia else "si_no"
            facts[d.id] = Fact(d.id, d.etiqueta, type_, sources, may_miss=any(f.may_miss for f in of))
        return facts

    def silent(self, name: str) -> set[str]:
        """Datos que pueden faltar sin que sea una duda: su Consulta no dice por qué, como la de Catastro."""
        out = {
            f.name
            for use in getattr(self.section(name), "consultas", [])
            if not (self.tool(use.consulta) or LINE_LOOKUPS[use.consulta]).unknown
            for f in self.lookup_facts(use.consulta).values()
            if f.may_miss
        }
        return out | {d.id for d in getattr(self.section(name), "calculados", []) if out & set(d.operands)}

    def digest(self) -> str:
        """Huella del contenido. Dos versiones con la misma dicen lo mismo."""
        content = self.model_dump(mode="json")
        for name in OPTIONAL:
            if content[name] is None:
                del content[name]
        for line in content["ramos"]:
            for k in ADDED_LATER:  # igual: sin ellas, la de antes
                if line["condiciones"][k] == ADDED_LATER[k]:
                    del line["condiciones"][k]
            for f in (line["suma"], *line["campos"]):
                for k in HINTS:
                    if not f[k]:  # sin ellas, la huella es la de antes de que existieran
                        del f[k]
        body = json.dumps(content, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(body.encode()).hexdigest()


def line_facts(total: SumField) -> tuple[Fact, ...]:
    """Los de cualquier Ramo. Los demás son sus campos, salen de sus Consultas o se calculan."""
    return (
        Fact(total.campo, total.etiqueta, "dinero", (total.campo,)),
        Fact("prima", "Prima anual", "dinero"),
    )


# --- Comprobaciones que dependen del catálogo de datos --------------------------------------------------
# Días. Dos meses son 62 como mucho, y hace falta tiempo para decidir.
MIN_NOTICE, MAX_NOTICE = 62, 180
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

    def share(self, name: str, value: float) -> None:
        if not math.isfinite(value) or not 0 <= value < 1:
            self.fail(f"«{name}» es una proporción: 0,08 es el 8 %")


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
    line = package.section(section)
    fields, known = line.campos, package.known_facts(section)
    specs = [*line.specs(), *contract_specs(line.on_people)]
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
        if f.agrupa and (f.tipo != "texto" or len(set(f.agrupa.options())) < len(f.agrupa.options())):
            check.fail("«agrupa» solo vale en un texto, con grupos distintos entre sí y del resto")
        if not all(_WORD.fullmatch(v) for v in [*f.valores, *(f.agrupa.options() if f.agrupa else [])]):
            check.fail("los valores no pueden estar vacíos ni llevar comas o corchetes")
        for c in f.solo_si:
            if c.dato == f.id:
                check.fail("no puede depender de sí mismo")
            else:
                _condition(c, simple, check)
        out += check.found
    _hints(label, line, out)
    _derived(label, line, package.facts(section), names, labels, out)


def _hints(label: str, line: "Line", out: list[str]) -> None:
    """Un nombre lleva a un solo dato: si sirviera para dos, el valor acabaría en el que no es."""
    fixed = [*line.specs(), *contract_specs(line.on_people)]
    owner = {s.label.lower(): s.name for s in fixed} | {f.etiqueta.lower(): f.id for f in line.campos}
    for name, f in line.readable().items():
        check = _Check(f"{label}, campo «{name}»")
        for other in f.tambien_aparece_como:
            if owner.setdefault(other.lower(), name) != name:
                check.fail(f"«{other}» ya es el nombre de «{owner[other.lower()]}»")
        same = {x.lower() for x in (f.etiqueta, *f.tambien_aparece_como)}
        if clash := [x for x in f.no_confundir_con if x.lower() in same]:
            check.fail(f"«{clash[0]}» no puede ser a la vez su nombre y otro dato")
        out += check.found


def _derived(
    label: str, line: "Line", facts: dict[str, Fact], names: set[str], labels: set[str], out: list[str]
) -> None:
    computed = {d.id for d in line.calculados}
    texts = {f.id for f in line.campos if f.tipo == "texto" and not f.agrupa}
    for d in line.calculados:
        check = _Check(f"{label}, dato calculado «{d.id}»")
        if d.id in names or d.etiqueta.lower() in labels:
            check.fail("ya hay un dato con ese nombre")
        names.add(d.id)
        labels.add(d.etiqueta.lower())
        if (d.diferencia is None) == (d.declara is None):
            check.fail("indica una sola de estas: diferencia o declara")
        elif d.declara and d.declara not in texts:
            check.fail(f"«declara» necesita un campo de texto, no «{d.declara}»")
        elif d.diferencia and any(
            n in computed or n not in facts or facts[n].type != "numero" for n in d.diferencia
        ):
            check.fail("«diferencia» necesita dos datos numéricos que no se calculen")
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
        if (r.entonces == "cambiar") != (getattr(r, "cambios", None) is not None):
            check.fail("«cambios» acompaña a «cambiar», y solo a «cambiar»")
        if changes := getattr(r, "cambios", None):
            if changes.recargo is None and changes.franquicia is None:
                check.fail("indica un recargo, una franquicia o los dos")
            for key, value in changes:
                if value is not None:
                    check.number(key, value)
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
    """Importes de la solicitud sobre los que se puede calcular la prima de un Ramo."""
    line = package.section(section)
    return [line.suma.campo, *(f.id for f in line.campos if f.tipo == "dinero" and f.asked)]


def _price(section: str, label: str, p: Price, package: Package, out: list[str]) -> None:
    check = _Check(f"{label}, prima")
    if p.base not in _bases(package, section):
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


def _examples(
    section: str, label: str, e: Examples, package: Package, facts: dict[str, Fact], out: list[str]
) -> None:
    ids = [c.id for c in e.casos]
    if len(set(ids)) < len(ids):
        out.append(f"{label}: hay casos con el mismo id")
    needed = {
        "renovaciones": ["variacion_prima"],
        "pagos": ["importe"],
        "primas": ["importe_esperado", "importe_recibido"],
    }
    if is_claims(section):
        needed[section] = ["importe_a_pagar"]
    elif is_cover(section):
        needed[section] = [package.section(section).suma.campo]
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
    if len(set(ids)) < len(ids) or len(set(names)) < len(names):
        out.append("Hay ramos con el mismo id o el mismo nombre")
    return out


def _line(line: Line, package: Package, out: list[str]) -> None:
    """Lo que solo tiene un Ramo: coberturas con su límite, Consultas y tipos de siniestro."""
    check, terms = _Check(line.nombre), line.condiciones
    covers = terms.coberturas
    if not covers or len(set(covers)) < len(covers):
        check.fail("indica al menos una cobertura, sin repetir")
    limited = [x.cobertura for x in terms.sublimites]
    if set(limited) - set(covers) or len(set(limited)) < len(limited):
        check.fail("cada sublímite es de una cobertura del ramo, sin repetir")
    for x in terms.sublimites:
        check.number(f"sublímite de {x.cobertura}", x.hasta)
    amounts = [x.importe for x in terms.otras_franquicias]
    if amounts != sorted(set(amounts)) or any(a <= terms.franquicia for a in amounts):
        check.fail("las otras franquicias son mayores que la del ramo, de menor a mayor y sin repetir")
    for x in terms.otras_franquicias:
        check.number(f"franquicia de {x.importe:g}", x.vale)
    if any(a.vale < b.vale for a, b in pairwise(terms.otras_franquicias)) or any(
        x.vale > 1 for x in terms.otras_franquicias
    ):
        check.fail("con una franquicia mayor la prima no puede subir")
    if terms.duracion_meses.minimo > terms.duracion_meses.maximo:
        check.fail("en «duracion_meses», el mínimo no puede ser mayor que el máximo")
    for name, value in terms.formas_de_pago.items():
        check.share(f"recargo del pago {name}", value)
    if terms.payments["anual"]:
        check.fail("el pago anual no lleva recargo por fraccionar")
    names = [x.nombre.lower() for x in terms.impuestos]
    if len(set(names)) < len(names):
        check.fail("hay impuestos o recargos repetidos")
    for x in terms.impuestos:
        check.share(x.nombre, x.vale)
    _broker_changes(terms, check)
    if line.siniestros:
        _types(line.siniestros.condiciones.tipos, terms.every_cover, check)
    asked = {"tomador": "texto", "nif": "texto"} | {f.id: f.tipo for f in line.campos if f.asked}
    used = [u.consulta for u in line.consultas]
    known = package.lookup_names()
    if set(used) - set(known) or len(set(used)) < len(used):
        check.fail(f"las Consultas que existen son {', '.join(known)}, una vez cada una")
    given = [f.name for u in line.consultas for f in package.lookup_facts(u.consulta).values()]
    if twice := sorted({n for n in given if given.count(n) > 1 or n in (line.suma.campo, "prima")}):
        check.fail(f"dos Consultas no pueden aportar el mismo dato: {', '.join(twice)}")
    for u in line.consultas:
        source = package.tool(u.consulta) or LINE_LOOKUPS.get(u.consulta)
        wanted = source.types if source else ("texto",)
        if tuple(asked.get(n) for n in u.fields) != wanted:
            kinds = " y ".join(f"un campo de tipo {t}" for t in wanted)
            check.fail(
                f"la Consulta «{u.consulta}» necesita {kinds} que siempre se pida, no «{', '.join(u.fields)}»"
            )
    if about := line.investigacion:
        for name in filter(None, (about.actividad, about.direccion)):
            if asked.get(name) != "texto":
                check.fail(f"la Investigación necesita un campo de texto que siempre se pida, no «{name}»")
    if line.on_people and line.rechazo == "automatico":
        check.fail("en un seguro de personas los rechazos son una propuesta: indica «rechazo: propuesta»")
    if not line.titulos and len(line.palabras) < 2:
        check.fail("indica algún título o dos palabras con las que reconocer una solicitud")
    out += check.found


def _broker_changes(terms: LineTerms, check: _Check) -> None:
    changes, covers = terms.cambios_del_broker, terms.coberturas
    if changes.forma_de_pago and not terms.formas_de_pago:
        check.fail("para cambiar la forma de pago hace falta ofrecer alguna además de la anual")
    out, extra = changes.quitar_coberturas, changes.anadir_coberturas
    names = [c.cobertura for c in out]
    if set(names) - set(covers) or len(set(names)) < len(names):
        check.fail("las coberturas que se pueden quitar son del ramo, sin repetir")
    elif covers and set(names) == set(covers):
        check.fail("no se pueden quitar todas las coberturas: tiene que quedar alguna fija")
    known = [c.casefold() for c in (*covers, *(c.cobertura for c in extra))]
    if len(set(known)) < len(known):
        check.fail("las coberturas que se pueden añadir son otras que las del ramo, sin repetir")
    for c in (*out, *extra):
        check.number(f"prima al cambiar {c.cobertura}", c.vale)
    if any(c.vale > 1 for c in out):
        check.fail("al quitar una cobertura la prima no puede subir")
    if any(c.vale < 1 for c in extra):
        check.fail("al añadir una cobertura la prima no puede bajar")


def _types(types: list[DamageType], covers: list[str], check: _Check) -> None:
    names = [t.tipo for t in types]
    if not names or not all(names) or len(set(names)) < len(names):
        check.fail("indica los tipos de siniestro, sin vacíos ni repetidos")
    if other := {t.cobertura for t in types} - set(covers):
        check.fail(f"hay tipos de siniestro de coberturas que no tiene: {', '.join(sorted(other))}")
    if other := [c for c in covers if c not in {t.cobertura for t in types}]:
        check.fail(f"ningún tipo de siniestro corresponde a {', '.join(other)}")


def problems(p: Package) -> list[str]:
    """Por qué un paquete no se puede usar. Vacío si vale."""
    if clash := _line_names(p):
        return clash
    out: list[str] = []
    if p.herramientas:
        ids = [t.id for t in p.herramientas.lista]
        if len(set(ids)) < len(ids):
            out.append("Herramientas: hay dos con el mismo id")
        out += [x for t in p.herramientas.lista for x in t.problems()]
        if p.herramientas.criterios or p.herramientas.pruebas != Examples():
            out.append("Herramientas: los criterios y los casos van en el ramo que las usa")
    if p.integraciones:
        out += p.integraciones.problems()
    for name, label in p.sections().items():
        section = p.section(name)
        check = _Check(f"{label}, condiciones")
        for key, value in section.condiciones:
            if isinstance(value, float):
                # Con 0, nada se aprueba solo: es una decisión válida.
                check.number(
                    key,
                    value,
                    zero=key in ("franquicia", "tolerancia", "automatico_hasta", "variacion_automatica"),
                )
        out += check.found
        if is_cover(name):
            _line(section, p, out)
            if set(u.consulta for u in section.consultas) - set(p.lookup_names()):
                continue  # sin saber qué aporta, lo demás no se puede comprobar
            _own_fields(name, label, p, out)
        facts = p.facts(name)
        _rules(name, label, section.criterios, facts, out)
        _examples(name, label, section.pruebas, p, facts, out)
        if is_cover(name):
            _price(name, label, section.prima, p, out)
    mapped = [m.cobertura for m in p.siniestros.condiciones.cobertura_por_tipo]
    types = [m.tipo for m in p.siniestros.condiciones.cobertura_por_tipo]
    if not all(types) or len(set(types)) < len(types):
        out.append("Siniestros, condiciones: hay tipos de siniestro vacíos o repetidos")
    for line in p.ramos:
        if not line.siniestros and (other := [c for c in line.condiciones.every_cover if c not in mapped]):
            out.append(f"{line.nombre}: ningún tipo de siniestro corresponde a {', '.join(other)}")
    if p.renovaciones and not MIN_NOTICE < p.renovaciones.condiciones.buscar_con_dias <= MAX_NOTICE:
        out.append(
            f"Renovaciones, condiciones: «buscar_con_dias» va de {MIN_NOTICE + 1} a {MAX_NOTICE}: "
            "un cambio o una oposición se comunican con dos meses"
        )
    if p.pagos.condiciones.automatico_hasta > p.pagos.condiciones.tope_diario:
        out.append("Pagos, condiciones: un pago automático no puede superar el tope diario")
    return out


# --- Diferencias -------------------------------------------------------------------------------------------
def changed_sections(a: Package, b: Package) -> list[str]:
    """También las de un Ramo que solo está en uno de los dos."""
    return [
        s
        for s in {**a.sections(), **b.sections()}
        if _content(a, s) != _content(b, s) or _tools_of(a, s) != _tools_of(b, s)
    ]


def _tools_of(p: Package, section: str) -> list[Tool]:
    """Si cambia una Herramienta que un Ramo usa, también lo aprueba quien responde de ese Ramo."""
    if section not in p.sections() or not is_cover(section):
        return []
    return [t for u in p.section(section).consultas if (t := p.tool(u.consulta))]


def hint_changes(a: Package, b: Package) -> dict[str, dict[str, list[str]]]:
    """Indicaciones de lectura que no son las de `a`, por Ramo y campo de `b`."""
    out: dict[str, dict[str, list[str]]] = {}
    for line in b.ramos:
        old = found.readable() if (found := a.line(line.id)) else {}
        for name, f in line.readable().items():
            before = old.get(name) or Readable()
            if parts := [k for k in HINTS if getattr(f, k) != getattr(before, k)]:
                out.setdefault(line.id, {})[name] = parts
    return out


def with_hints_of(p: Package, a: Package) -> Package:
    """`p` con las Indicaciones de lectura de `a`: lo que se lea distinto se debe solo a ellas."""

    def back(f: Any, old: dict[str, Readable], name: str) -> Any:
        before = old.get(name) or Readable()
        return f.model_copy(update={k: getattr(before, k) for k in HINTS})

    ramos = []
    for line in p.ramos:
        old = found.readable() if (found := a.line(line.id)) else {}
        campos = [back(f, old, f.id) for f in line.campos]
        suma = back(line.suma, old, line.suma.campo)
        ramos.append(line.model_copy(update={"campos": campos, "suma": suma}))
    return p.model_copy(update={"ramos": ramos})


def _content(p: Package, section: str) -> dict[str, Any]:
    """Los siniestros de un Ramo son otra sección: los aprueba otra persona."""
    if section not in p.sections():
        return {}
    body = p.section(section).model_dump(mode="json")
    if is_cover(section):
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
