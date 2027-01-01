"""EIAC 07.1: un fichero XML por bróker y bloque, comprobado antes de entregarlo.

Está hecho con la documentación pública del estándar. No se ha validado contra los XSD oficiales, y hay datos que EIAC
pide y la plataforma no tiene: `MISSING` los nombra.

- Nivel 1, sintaxis: estructura, campos obligatorios, formatos y longitudes (`structure`).
- Nivel 2, calidad: importes que cuadran, fechas coherentes y pólizas que existen (`quality`).
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from ... import config
from ...rulebook import EiacTerms
from ..canonical import catalogs as cat
from ..canonical.catalogs import Block
from ..canonical.events import CloudEvent
from ..canonical.models import (
    Cdr,
    Claim,
    ClaimPayment,
    Endorsement,
    Party,
    Policy,
    PolicyRef,
    Premium,
    Receipt,
    Renewal,
)

VERSION = "7.1"
ROOT = "EIAC"  # la documentación habla de «un único elemento raíz» y no dice su nombre
OBJECT = {Block.POLICIES: "Poliza", Block.RECEIPTS: "Recibo", Block.CLAIMS: "Siniestro"}
CLASS = {Block.POLICIES: "ClasePoliza", Block.RECEIPTS: "ClaseRecibo", Block.CLAIMS: "ClaseSiniestro"}
MISSING = ("Domicilio y Sexo del tomador", "DatosComisiones del recibo", "TipologiaSiniestro sin configurar")
ZONE = ZoneInfo(config.TIMEZONE)


# --- Nivel 1: estructura -----------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Node:
    """Un elemento de EIAC: lo que lleva dentro, en orden, o qué texto admite."""

    name: str
    children: tuple["Node", ...] = ()
    text: str = ""
    required: bool = True
    many: bool = False


def _n(name: str, *children: Node, text: str = "", required: bool = True, many: bool = False) -> Node:
    return Node(name, children, text, required, many)


def _t(name: str, longest: int, required: bool = True) -> Node:
    return Node(name, text=rf"[^\x00-\x1f]{{1,{longest}}}", required=required)


def _c(name: str, codes: Collection[str], required: bool = True) -> Node:
    return Node(name, text="|".join(sorted(set(codes))), required=required)


_CODE, _AMOUNT = r"[A-Z0-9]{2,5}", r"-?\d{1,12}\.\d{2}"
_STAMP, _DAY = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", r"\d{4}-\d\d-\d\d"


def _amount(name: str, required: bool = True) -> Node:
    return _n(name, text=_AMOUNT, required=required)


def _stamp(name: str, required: bool = True) -> Node:
    return _n(name, text=_STAMP, required=required)


def _ids(name: str) -> Node:
    return _n(name, _t("CodigoInterno", 20), _n("CodigoDGS", text=r"[A-Z0-9/ -]{5,22}"))


def _process(block: Block, required: bool = True, many: bool = False) -> Node:
    return _n(
        "DetalleProceso",
        _n(CLASS[block], text=_CODE),
        _c("Transaccion", ["OR"]),
        _c("Periodo", ["DI"]),
        required=required,
        many=many,
    )


_POLICY_DATA = _n(
    "DatosPoliza",
    _t("IdPoliza", 40),
    _t("NumeroSuplemento", 20, required=False),
    _n("DatosMediador", _ids("IdMediador"), _c("ClaseMediador", ["CO"])),
    _n("CodigoEntidad", text=r"[A-Z]\d{4}"),
    _n(
        "DatosRamo",
        _c("RamoDGS", cat.DGSFP_LINES),
        _t("RamoEntidad", 20),
        _t("DescripcionRamo", 80),
    ),
    _t("IdSolicitudMediador", 40, required=False),
)
_AMOUNTS = (
    _amount("PrimaTotal"),
    _amount("PrimaNeta"),
    _n(
        "DatosCargos",
        _n(
            "Cargo",
            _n("ClaseCargo", text=_CODE),
            _amount("Importe"),
            _t("DescripcionCargo", 80, required=False),
            many=True,
        ),
        required=False,
    ),
)
_COLLECTION = _n("GestionCobro", _c("ClaseGestion", ["CO"]), _n("DatosFormaPago", _c("FormaPago", ["IN"])))
_PERSON = (
    _c("TipoIdentificacion", cat.EIAC_IDENTIFICATION.values()),
    _t("IdPersona", 20),
    _t("Nombre", 80, required=False),
    _t("Apellido1", 80, required=False),
    _t("Apellido2", 80, required=False),
    _c("Sexo", ["ND"], required=False),
    _t("RazonSocial", 80, required=False),
)
OBJECTS: dict[Block, Node] = {
    Block.POLICIES: _n(
        "Poliza",
        _process(Block.POLICIES),
        _POLICY_DATA,
        _c("SituacionPoliza", cat.EIAC_POLICY_STATUS.values()),
        _c("ClasePoliza", ["NP", "CA", "SU"]),
        _n(
            "Suplementos",
            _n(
                "Suplemento",
                _t("IdSuplemento", 20),
                _t("Detalle", 80),
                _n("Fechas", _stamp("FechaSituacion"), _stamp("FechaEfecto"), _stamp("FechaEmision")),
                _c("Situacion", ["AC"]),
                _c("ClaseSuplemento", ["IC", "DC", "CC", "CR", "NI"]),
                _t("DescripcionClaseSuplemento", 80, required=False),
            ),
            required=False,
        ),
        _n(
            "Fechas",
            _stamp("FechaSituacion"),
            _stamp("FechaEfectoInicial"),
            _stamp("FechaEfectoActual"),
            _stamp("FechaVencimiento"),
            _stamp("FechaEmision"),
        ),
        _c("DuracionPoliza", ["RE"]),
        _n(
            "DatosRiesgos",
            _n(
                "Riesgo",
                _t("DescripcionRiesgo", 200),
                _stamp("FechaInicio"),
                _n(
                    "DatosCoberturas",
                    _n(
                        "Cobertura",
                        _t("IdCobertura", 20),
                        _t("DescripcionCobertura", 80),
                        _amount("CapitalAsegurado", required=False),
                        _n(
                            "DatosFranquicias",
                            _n("Franquicia", _c("ClaseFranquicia", ["PS"]), _amount("ValorExacto")),
                            required=False,
                        ),
                        many=True,
                    ),
                ),
                _t("OtrosRiesgos", 200),
            ),
        ),
        _n("DatosImportes", _n("Importes", *_AMOUNTS)),
        _c("FraccionPago", cat.EIAC_FREQUENCY.values()),
        _COLLECTION,
        _n("Tomador", *_PERSON),
    ),
    Block.RECEIPTS: _n(
        "Recibo",
        _process(Block.RECEIPTS),
        _POLICY_DATA,
        _n(
            "DatosRecibo",
            _t("IdRecibo", 40),
            _c("SituacionRecibo", cat.EIAC_RECEIPT_STATUS.values()),
            _c("ClaseRecibo", cat.EIAC_MOVEMENT.values()),
            _n(
                "Fechas",
                _stamp("FechaSituacion"),
                _stamp("FechaEfectoActual"),
                _stamp("FechaVencimiento"),
                _stamp("FechaEmision"),
            ),
            _COLLECTION,
            _n("DatosImportes", *_AMOUNTS),
            _n(
                "MovimientosRecibo",
                _n(
                    "Movimiento",
                    _n("NumeroOrden", text=r"\d{1,3}"),
                    _c("ClaseMovimiento", ["EM", "CO", "NM"]),
                    _stamp("FechaMovimiento"),
                ),
            ),
        ),
        _t("ErrorDevolucion", 200, required=False),
    ),
    Block.CLAIMS: _n(
        "Siniestro",
        _process(Block.CLAIMS),
        _POLICY_DATA,
        _n(
            "DatosSiniestro",
            _t("IdSiniestroEntidad", 40),
            _stamp("FechaDeclaracion"),
            _stamp("FechaOcurrencia"),
            _c("PosicionSiniestro", ["NA"]),
            _n(
                "SituacionesSiniestro",
                _n(
                    "Situacion",
                    _c("SituacionSiniestro", cat.EIAC_CLAIM_STATUS.values()),
                    _stamp("FechaSituacion"),
                ),
            ),
            _t("DescripcionSiniestro", 200),
            _n("TipologiaSiniestro", text=_CODE),
            _n("Asegurado", *_PERSON),
            _amount("ImporteIndemnizacion", required=False),
            _amount("TotalPagos", required=False),
            _n(
                "PagosSiniestro",
                _n(
                    "PagoSiniestro",
                    _n("NumeroOrden", text=r"\d{1,3}"),
                    _stamp("FechaPago"),
                    _stamp("FechaLiquidacion"),
                    _amount("ImportePago"),
                ),
                required=False,
            ),
        ),
    ),
}


def _file(block: Block) -> Node:
    header = _n(
        "Cabecera",
        _stamp("FechaCreacion"),
        _ids("Emisor"),
        _ids("Receptor"),
        _n("DatosProcesos", _n("DetalleProcesos", _process(block, many=True))),
        _n(
            "DatosLote",
            _t("IdLote", 50),
            _n("NumeroFicheros", text=r"\d{1,4}"),
            _n("SecuenciaFichero", text=r"\d{1,4}"),
        ),
        _c("Version", [re.escape(VERSION)]),
    )
    return _n(ROOT, header, _n("Objetos", Node(**{**OBJECTS[block].__dict__, "many": True})))


def _walk(el: ET.Element, node: Node, path: str) -> list[str]:
    """Sin el valor que falla: puede ser un dato personal."""
    here = f"{path}/{node.name}"
    if not node.children:
        value = el.text or ""
        if len(el):
            return [f"{here}: no lleva nada dentro"]
        if not re.fullmatch(node.text, value):
            return [f"{here}: {'está vacío' if not value else 'formato, código o longitud no válidos'}"]
        if node.text in (_STAMP, _DAY):
            try:
                datetime.fromisoformat(value)
            except ValueError:
                return [f"{here}: la fecha no existe"]
        return []
    out, left = [], list(el)
    for child in node.children:
        found = 0
        while left and left[0].tag == child.name and (child.many or not found):
            out += _walk(left.pop(0), child, here)
            found += 1
        if child.required and not found:
            out.append(f"{here}/{child.name}: falta")
    return out + [f"{here}/{x.tag}: sobra, está repetido o fuera de orden" for x in left]


def structure(xml: str, block: Block) -> list[str]:
    """Nivel 1 de un fichero entero."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return ["No es XML bien formado"]
    return _walk(root, _file(block), "") if root.tag == ROOT else [f"La raíz tiene que ser {ROOT}"]


# --- Nivel 2: calidad ------------------------------------------------------------------------------------------------
def _balance(p: Premium) -> list[str]:
    if not (gap := p.gap):
        return []
    charges = sum((c.amount for c in p.charges), Decimal(0))
    return [
        f"Descuadre de prima: neta {p.net:.2f} + impuestos y recargos {charges:.2f} no da el total {p.total:.2f} "
        f"(diferencia {gap:.2f})"
    ]


def _policy_of(entity: Cdr) -> PolicyRef:
    if isinstance(entity, Endorsement | Renewal):
        return entity.policy
    if isinstance(entity, ClaimPayment):
        return entity.claim.policy
    if isinstance(entity, Policy):
        return entity
    assert isinstance(entity, Receipt | Claim)
    return entity.policy


def _configured(ref: PolicyRef, terms: EiacTerms) -> list[str]:
    out = []
    if ref.broker.id not in terms.mediadores:
        out.append(f"Falta el código de mediador de {ref.broker.id} en integraciones.yaml")
    if ref.line.id not in terms.ramos:
        out.append(f"Falta el ramo de la DGSFP de «{ref.line.id}» en integraciones.yaml")
    return out


def quality(event: CloudEvent, terms: EiacTerms, known: Collection[str]) -> list[str]:
    """Nivel 2 de un movimiento. `known`: las pólizas que el bróker ya tiene o recibe en este lote.

    Una póliza que vence antes de su efecto no llega aquí: la rechaza el CDR."""
    entity = event.entity()
    ref = _policy_of(entity)
    out = _configured(ref, terms)
    if not isinstance(entity, Policy) and ref.policy_id not in known:
        out.append(f"{event.subject} es huérfano: la póliza {ref.policy_id} no consta como emitida")
    if isinstance(entity, Policy | Endorsement | Renewal):
        p = entity if isinstance(entity, Policy) else entity.policy
        out += _balance(p.premium)
        if not p.coverages:
            out.append("La póliza no tiene coberturas")
        if p.holder.identification is None:
            out.append("El tomador no tiene NIF")
    if isinstance(entity, Receipt):
        out += _balance(entity.premium)
        if entity.period_to < entity.due_date:
            out.append("El vencimiento del recibo es anterior a su efecto")
    if isinstance(entity, Claim | ClaimPayment):
        c = entity if isinstance(entity, Claim) else entity.claim
        if c.occurred_on is None:
            out.append("El siniestro no tiene fecha de ocurrencia")
        elif c.occurred_on > _local(c.reported_at).date():
            out.append("El siniestro se declara antes de ocurrir")
        if c.insured.identification is None:
            out.append("El asegurado no tiene NIF")
    return out


# --- CDR -> XML --------------------------------------------------------------------------------------------------------
Tree = dict[str, Any]  # etiqueta -> texto, árbol, lista de árboles o None si no consta


def _local(at: datetime) -> datetime:
    return at.astimezone(ZONE)


def _when(value: datetime | date) -> str:
    if isinstance(value, datetime):
        return _local(value).strftime("%Y-%m-%dT%H:%M:%S")
    return f"{value.isoformat()}T00:00:00"


def _euros(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.2f}"


def _build(parent: ET.Element, tree: Tree) -> ET.Element:
    for tag, value in tree.items():
        if value is None:
            continue
        for item in value if isinstance(value, list) else [value]:
            child = ET.SubElement(parent, tag)
            if isinstance(item, dict):
                _build(child, item)
            else:
                child.text = str(item)
    return parent


class EiacTranslator:
    """Los movimientos de un bróker en un bloque -> un fichero EIAC."""

    def __init__(
        self,
        block: Block,
        terms: EiacTerms,
        *,
        company: str,
        broker: str,
        lot: str,
        sequence: int,
        at: datetime,
    ) -> None:
        self.block, self.terms = block, terms
        self.company, self.broker = company, broker
        self.lot, self.sequence, self.at = lot, sequence, at

    def translate(self, events: Sequence[CloudEvent]) -> str:
        root = ET.Element(ROOT)
        objects = [self._object(e) for e in events]
        classes = sorted({self._class(e) for e in events})
        header: Tree = {
            "FechaCreacion": _when(self.at),
            "Emisor": {"CodigoInterno": self.company[:20], "CodigoDGS": self.terms.entidad},
            "Receptor": self._mediator(self.broker),
            "DatosProcesos": {"DetalleProcesos": {"DetalleProceso": [self._process(c) for c in classes]}},
            "DatosLote": {"IdLote": self.lot, "NumeroFicheros": 1, "SecuenciaFichero": 1},
            "Version": VERSION,
        }
        _build(root, {"Cabecera": header, "Objetos": {OBJECT[self.block]: objects}})
        ET.indent(root)
        return ET.tostring(root, encoding="unicode", xml_declaration=False) + "\n"

    def check(self, event: CloudEvent) -> list[str]:
        """Nivel 1 de un solo movimiento: así uno malo no arrastra a los demás."""
        try:
            el = _build(ET.Element(OBJECT[self.block]), self._object(event))
        except KeyError:
            return []  # falta un código de la Compañía: lo dice el nivel 2
        return _walk(el, OBJECTS[self.block], "")

    def _mediator(self, broker: str) -> Tree:
        return {"CodigoInterno": broker[:20], "CodigoDGS": self.terms.mediadores[broker]}

    def _process(self, class_: str) -> Tree:
        return {CLASS[self.block]: class_, "Transaccion": "OR", "Periodo": "DI"}

    @staticmethod
    def _class(event: CloudEvent) -> str:
        entity = event.entity()
        if isinstance(entity, Receipt):
            return cat.EIAC_MOVEMENT[entity.movement] if event.type == "receipt.issued" else "MO"
        return {
            "policy.bound": "NP", "endorsement.issued": "SU", "policy.renewed": "CA",
            "claim.opened": "DE", "claim.paid": "MO",
        }[event.type]  # fmt: skip

    def _object(self, event: CloudEvent) -> Tree:
        entity = event.entity()
        own: Tree = {"DetalleProceso": self._process(self._class(event))}
        if isinstance(entity, Receipt):
            return own | self._receipt(event, entity)
        if isinstance(entity, Claim):
            return own | self._claim(entity, None)
        if isinstance(entity, ClaimPayment):
            return own | self._claim(entity.claim, entity)
        assert isinstance(entity, Policy | Endorsement | Renewal)
        return own | self._policy(event, entity)

    def _policy_data(
        self, ref: PolicyRef, endorsement: str | None = None, request: str | None = None
    ) -> Tree:
        code = self.terms.ramos[ref.line.id]
        return {
            "IdPoliza": ref.policy_id,
            "NumeroSuplemento": endorsement,
            "DatosMediador": {"IdMediador": self._mediator(ref.broker.id), "ClaseMediador": "CO"},
            "CodigoEntidad": self.terms.entidad,
            "DatosRamo": {
                "RamoDGS": code,
                "RamoEntidad": ref.line.id,
                "DescripcionRamo": ref.line.name or cat.DGSFP_LINES[code],
            },
            "IdSolicitudMediador": request,
        }

    def _amounts(self, p: Premium) -> Tree:
        charges = [
            {
                "ClaseCargo": self.terms.cargos.get(c.name, cat.NOT_INFORMED),
                "Importe": _euros(c.amount),
                "DescripcionCargo": c.name[:80],
            }
            for c in p.charges
        ]
        return {
            "PrimaTotal": _euros(p.total),
            "PrimaNeta": _euros(p.net),
            "DatosCargos": {"Cargo": charges} if charges else None,
        }

    def _policy(self, event: CloudEvent, entity: Policy | Endorsement | Renewal) -> Tree:
        p = entity if isinstance(entity, Policy) else entity.policy
        endorsement = entity if isinstance(entity, Endorsement) else None
        issued = p.issued_at if endorsement is None else endorsement.signed_at
        place = str(p.risk.get("direccion") or p.line.name or p.line.id)[:200]
        deductible = (
            {"Franquicia": {"ClaseFranquicia": "PS", "ValorExacto": _euros(p.deductible.amount)}}
            if p.deductible.amount
            else None
        )
        return {
            "DatosPoliza": self._policy_data(
                p,
                endorsement.endorsement_id if endorsement else None,
                p.broker.reference,
            ),
            "SituacionPoliza": cat.EIAC_POLICY_STATUS[p.status],
            "ClasePoliza": self._class(event),
            "Suplementos": {"Suplemento": self._endorsement(endorsement)} if endorsement else None,
            "Fechas": {
                "FechaSituacion": _when(event.time),
                "FechaEfectoInicial": _when(p.effective_from),
                "FechaEfectoActual": _when(endorsement.effective_from if endorsement else p.effective_from),
                "FechaVencimiento": _when(p.effective_to),
                "FechaEmision": _when(issued),
            },
            "DuracionPoliza": "RE",
            "DatosRiesgos": {
                "Riesgo": {
                    "DescripcionRiesgo": place,
                    "FechaInicio": _when(p.effective_from),
                    "DatosCoberturas": {
                        "Cobertura": [
                            {
                                "IdCobertura": str(n),
                                "DescripcionCobertura": c.name[:80],
                                "CapitalAsegurado": _euros(c.limit if c.limit is not None else p.sum_insured),
                                "DatosFranquicias": deductible,
                            }
                            for n, c in enumerate(p.coverages, 1)
                        ]
                    },
                    "OtrosRiesgos": place,
                }
            },
            "DatosImportes": {"Importes": self._amounts(p.premium)},
            "FraccionPago": cat.EIAC_FREQUENCY[p.payment_frequency],
            "GestionCobro": _COLLECT,
            "Tomador": _person(p.holder),
        }

    @staticmethod
    def _endorsement(e: Endorsement) -> Tree:
        names = ", ".join(sorted(e.changes)) or "condiciones"
        total = next((e.changes[k] for k in ("suma_asegurada", "capital") if k in e.changes), None)
        kind = cat.NOT_INFORMED
        if set(e.changes) <= {"suma_asegurada", "capital"} and total is not None and e.premium_delta:
            kind = "IC" if e.premium_delta > 0 else "DC"
        elif set(e.changes) == {"direccion"}:
            kind = "CR"
        return {
            "IdSuplemento": e.endorsement_id,
            "Detalle": f"Cambia {names}"[:80],
            "Fechas": {
                "FechaSituacion": _when(e.signed_at),
                "FechaEfecto": _when(e.effective_from),
                "FechaEmision": _when(e.signed_at),
            },
            "Situacion": "AC",
            "ClaseSuplemento": kind,
            "DescripcionClaseSuplemento": f"Cambio de {names}"[:80] if kind == cat.NOT_INFORMED else None,
        }

    def _receipt(self, event: CloudEvent, r: Receipt) -> Tree:
        moved = r.paid_at if event.type == "receipt.paid" and r.paid_at else event.time
        gap = (
            f"Cobro con diferencia: esperado {r.mismatch.expected:.2f}, recibido {r.mismatch.received:.2f}"
            if r.mismatch
            else None
        )
        return {
            "DatosPoliza": self._policy_data(r.policy),
            "DatosRecibo": {
                "IdRecibo": r.receipt_id,
                "SituacionRecibo": cat.EIAC_RECEIPT_STATUS[r.status],
                "ClaseRecibo": cat.EIAC_MOVEMENT[r.movement],
                "Fechas": {
                    "FechaSituacion": _when(event.time),
                    "FechaEfectoActual": _when(r.due_date),
                    "FechaVencimiento": _when(r.period_to),
                    "FechaEmision": _when(r.issued_at),
                },
                "GestionCobro": _COLLECT,
                "DatosImportes": self._amounts(r.premium),
                "MovimientosRecibo": {
                    "Movimiento": {
                        "NumeroOrden": r.number,
                        "ClaseMovimiento": {"receipt.issued": "EM", "receipt.paid": "CO"}.get(
                            event.type, "NM"
                        ),
                        "FechaMovimiento": _when(moved),
                    }
                },
            },
            "ErrorDevolucion": gap,
        }

    def _claim(self, c: Claim, payment: ClaimPayment | None) -> Tree:
        status = "PAID" if payment else c.status
        return {
            "DatosPoliza": self._policy_data(c.policy),
            "DatosSiniestro": {
                "IdSiniestroEntidad": c.claim_id,
                "FechaDeclaracion": _when(c.reported_at),
                "FechaOcurrencia": _when(c.occurred_on) if c.occurred_on else None,
                "PosicionSiniestro": "NA",
                "SituacionesSiniestro": {
                    "Situacion": {
                        "SituacionSiniestro": cat.EIAC_CLAIM_STATUS[status],
                        "FechaSituacion": _when(payment.paid_at if payment else c.updated_at),
                    }
                },
                "DescripcionSiniestro": c.coverage or "Siniestro sin cobertura determinada",
                "TipologiaSiniestro": self.terms.tipologias.get(c.coverage or "", cat.NOT_INFORMED),
                "Asegurado": _person(c.insured),
                "ImporteIndemnizacion": _euros(c.payable_amount),
                "TotalPagos": _euros(payment.amount) if payment else None,
                "PagosSiniestro": {
                    "PagoSiniestro": {
                        "NumeroOrden": 1,
                        "FechaPago": _when(payment.paid_at),
                        "FechaLiquidacion": _when(payment.paid_at),
                        "ImportePago": _euros(payment.amount),
                    }
                }
                if payment
                else None,
            },
        }


_COLLECT: Tree = {"ClaseGestion": "CO", "DatosFormaPago": {"FormaPago": "IN"}}


def _person(p: Party) -> Tree:
    """La plataforma guarda el nombre entero. En una persona, los apellidos son las dos últimas palabras."""
    found = p.identification
    out: Tree = {
        "TipoIdentificacion": cat.EIAC_IDENTIFICATION[found.type] if found else None,
        "IdPersona": found.number if found else None,
    }
    if not found or found.type not in ("NIF", "NIE"):
        return out | {"RazonSocial": p.name[:80]}
    words = p.name.split()
    surnames = words[-2:] if len(words) > 2 else words[1:]
    return out | {
        "Nombre": " ".join(words[: len(words) - len(surnames)])[:80],
        "Apellido1": surnames[0][:80] if surnames else None,
        "Apellido2": surnames[1][:80] if len(surnames) > 1 else None,
        "Sexo": "ND",
    }


def file_name(terms: EiacTerms, broker: str, at: datetime, sequence: int) -> str:
    """El de la norma: EIAC-ENV-emisor-receptor-fecha-secuencia."""
    to = re.sub(r"[^A-Z0-9]", "", terms.mediadores[broker])
    return f"EIAC-ENV-{terms.entidad}-{to}-{_local(at):%Y%m%d%H%M%S}-{sequence}.XML"
