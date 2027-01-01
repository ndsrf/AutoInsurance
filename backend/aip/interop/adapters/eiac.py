"""EIAC 07.1: un fichero XML por bróker y bloque, comprobado antes de entregarlo.

- Nivel 1, sintaxis: los XSD oficiales, en `eiac_v07_1/`. Son copia literal de los que publica CIMA
  (https://www.cimaseg.es/mundo-eiac/, V07-1_V06 del 4 de septiembre de 2026): no se editan.
- Nivel 2, calidad: importes que cuadran, fechas coherentes y pólizas que existen (`quality`).

Los XSD no exigen todo lo que pide la documentación. Falta lo que la plataforma no tiene: el domicilio y el sexo del
tomador, el importe de la comisión y los datos propios de cada tipo de riesgo.
"""

import re
from collections.abc import Collection, Sequence
from datetime import date, datetime
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from lxml import etree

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
NAMESPACE = "http://www.tirea.es/EIAC/ProcesosEIAC"
SCHEMA = Path(__file__).parent / "eiac_v07_1" / "ProcesosEIAC-V07-1_V06.xsd"
OBJECT = {Block.POLICIES: "Poliza", Block.RECEIPTS: "Recibo", Block.CLAIMS: "Siniestro"}
CLASS = {Block.POLICIES: "ClasePoliza", Block.RECEIPTS: "ClaseRecibo", Block.CLAIMS: "ClaseSiniestro"}
OTHER_CAUSES = "1713"  # un siniestro sin cobertura determinada
RISK = "1"  # una póliza asegura un solo riesgo
ZONE = ZoneInfo(config.TIMEZONE)


# --- Nivel 1: los XSD oficiales ------------------------------------------------------------------------------------
@cache
def _schema() -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(SCHEMA, etree.XMLParser(no_network=True)))


def _names(text: str) -> str:
    return ", ".join(re.findall(rf"\{{{re.escape(NAMESPACE)}\}}(\w+)", text))


def _explain(root: etree._Element, error: Any) -> str:
    """El mensaje de libxml2 repite el valor que falla, y puede ser un dato personal: aquí solo va dónde está."""
    (el,) = root.getroottree().xpath(error.path)
    path = "/".join(etree.QName(x).localname for x in [*reversed(list(el.iterancestors())), el])
    wanted = _names(error.message.partition("Expected is")[2])
    if error.type_name != "SCHEMAV_ELEMENT_CONTENT":
        return f"{path}: {'formato, código o longitud no válidos' if el.text else 'está vacío'}"
    if "Missing child" in error.message:
        return f"{path}: falta {wanted}"
    return f"{path}: sobra o está fuera de orden" + (f". Aquí va {wanted}" if wanted else "")


def structure(xml: str | bytes) -> list[str]:
    """Nivel 1 de un fichero entero."""
    try:
        root = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True))
    except etree.XMLSyntaxError:
        return ["No es XML bien formado"]
    schema = _schema()
    if schema.validate(root):
        return []
    return list(dict.fromkeys(_explain(root, e) for e in schema.error_log))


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
        if c.coverage and c.coverage not in terms.tipologias:
            out.append(f"Falta la tipología de siniestro de «{c.coverage}» en integraciones.yaml")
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


def _build(parent: etree._Element, tree: Tree) -> etree._Element:
    for tag, value in tree.items():
        if value is None:
            continue
        for item in value if isinstance(value, list) else [value]:
            child = etree.SubElement(parent, f"{{{NAMESPACE}}}{tag}")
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
        root = etree.Element(f"{{{NAMESPACE}}}ProcesosEIAC", nsmap={None: NAMESPACE})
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
        return etree.tostring(root, encoding="unicode", pretty_print=True)

    def check(self, event: CloudEvent) -> list[str]:
        """Nivel 1 de un solo movimiento: así uno malo no arrastra a los demás."""
        try:
            return structure(self.translate([event]))
        except KeyError:
            return []  # falta un código de la Compañía: lo dice el nivel 2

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
            "Suplementos": {"Suplemento": self._endorsement(endorsement, p)} if endorsement else None,
            "Fechas": {
                "FechaSituacion": _when(event.time),
                "FechaEfectoInicial": _when(p.inception_date or p.effective_from),
                "FechaEfectoActual": _when(endorsement.effective_from if endorsement else p.effective_from),
                "FechaVencimiento": _when(p.effective_to),
                "FechaEmision": _when(issued),
            },
            "DuracionPoliza": "RE",
            "DatosRiesgos": {
                "Riesgo": {
                    "DescripcionRiesgo": place,
                    "FechaInicio": _when(p.effective_from),
                    "IdRiesgo": RISK,
                    # Cada ramo tiene su estructura, con datos que la plataforma no pide. Esta vale para todos.
                    "OtrosRiesgos": {"NombreRiesgo": p.line.id[:20], "DescripcionRiesgo": place},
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
                }
            },
            "DatosImportes": {"Importes": self._amounts(p.premium)},
            "FraccionPago": cat.EIAC_FREQUENCY[p.payment_frequency],
            "GestionCobro": _COLLECT,
            "Tomador": _person(p.holder),
        }

    @staticmethod
    def _endorsement(e: Endorsement, p: Policy) -> Tree:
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
                "FechaEfectoInicial": _when(p.inception_date or p.effective_from),
                "FechaEfectoActual": _when(e.effective_from),
                "FechaVencimiento": _when(p.effective_to),
                "FechaEmision": _when(e.signed_at),
            },
            "Situacion": "AC",
            "ClaseSuplemento": kind,
            "DescripcionClaseSuplemento": f"Cambio de {names}"[:80] if kind == cat.NOT_INFORMED else None,
        }

    def _receipt(self, event: CloudEvent, r: Receipt) -> Tree:
        steps = [("EM", r.issued_at)]
        if event.type == "receipt.paid":
            steps.append(("CO", r.paid_at or event.time))
        gap = {
            "FechaError": _when(event.time),
            "MotivoDevolucion": "OT",
            "DescripcionMotivo": f"Cobro con diferencia: esperado {r.mismatch.expected:.2f}, "
            f"recibido {r.mismatch.received:.2f}",
        } if r.mismatch else None  # fmt: skip
        return {
            "DatosPoliza": self._policy_data(r.policy),
            "DatosRecibo": {
                "IdRecibo": r.receipt_id,
                "SituacionRecibo": cat.EIAC_RECEIPT_STATUS[r.status],
                "ClaseRecibo": cat.EIAC_MOVEMENT[r.movement],
                "Fechas": {
                    "FechaSituacion": _when(event.time),
                    "FechaEfectoInicial": _when(r.policy.inception_date) if r.policy.inception_date else None,
                    "FechaEfectoActual": _when(r.due_date),
                    "FechaVencimiento": _when(r.period_to),
                    "FechaEmision": _when(r.issued_at),
                },
                "GestionCobro": _COLLECT,
                "DatosImportes": {"Importes": self._amounts(r.premium)},
                # La plataforma no lleva comisiones. El elemento es obligatorio: va sin importe, no con un cero.
                "DatosComisiones": {"Comision": {"ClaseComision": "ME"}},
                "MovimientosRecibo": {
                    "Movimiento": [
                        {"NumeroOrden": n, "ClaseMovimiento": kind, "FechaMovimiento": _when(at)}
                        for n, (kind, at) in enumerate(steps, 1)
                    ]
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
                "TipologiaSiniestro": self.terms.tipologias[c.coverage] if c.coverage else OTHER_CAUSES,
                "Asegurado": {"IdRiesgo": RISK},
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
                "PorExpediente": "false",
            },
        }


_COLLECT: Tree = {"ClaseGestion": "CO", "DatosFormaPago": {"ClaseFormaPago": "IN"}}


def _person(p: Party) -> Tree:
    """La plataforma guarda el nombre entero. En una persona, los apellidos son las dos últimas palabras."""
    found = p.identification
    who: Tree = {
        "TipoIdentificacion": cat.EIAC_IDENTIFICATION[found.type] if found else None,
        "IdPersona": found.number if found else None,
    }
    if not found or found.type not in ("NIF", "NIE"):
        return {"PersonaJuridica": who | {"RazonSocial": p.name[:80]}}
    words = p.name.split()
    surnames = words[-2:] if len(words) > 2 else words[1:]
    return {
        "PersonaFisica": who
        | {
            "Nombre": " ".join(words[: len(words) - len(surnames)])[:80],
            "Apellido1": surnames[0][:80] if surnames else None,
            "Apellido2": surnames[1][:80] if len(surnames) > 1 else None,
            "Sexo": "ND",
        }
    }


def file_name(terms: EiacTerms, broker: str, at: datetime, sequence: int) -> str:
    """El de la norma: EIAC-ENV-emisor-receptor-fecha-secuencia."""
    to = re.sub(r"[^A-Z0-9]", "", terms.mediadores[broker])
    return f"EIAC-ENV-{terms.entidad}-{to}-{_local(at):%Y%m%d%H%M%S}-{sequence}.XML"
