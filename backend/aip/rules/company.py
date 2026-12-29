"""Decisión de cada tipo de Expediente: el paquete de la Compañía más los controles del producto (ADR 014).

Los controles van aquí, en código, y ningún paquete los quita: solo se decide sin una persona con datos
verificados, una posible prompt injection se revisa, en Life no se rechaza solo, el Semáforo de fraude en rojo va
a SIU, el ámbar lo ve una persona y un pago sin umbral automático lleva dos firmas.
"""

from collections.abc import Iterable
from datetime import date
from typing import Any

from .. import lines
from ..contracts import Decision, DocType, Evidence, Extraction, Gap, ProductTerms, Rating, Route
from ..lookups import LINE_LOOKUPS
from ..rulebook import LOOKUP_FACTS, Package, line_of, section_of
from . import engine
from .engine import Data, Fired, declares_history, judge
from .form import fields
from .underwriting import (
    NO_MORTALITY,
    UNKNOWN_ADDRESS,
    activity_rate,
    critical_doubts,
    risk_values,
    sum_key,
    sure,
    unverified,
)

APPROVED = "Riesgo dentro de apetito y datos verificados"
LIGHTS = {"GREEN": "verde", "AMBER": "ambar"}
# Si la póliza no guarda uno de estos, el mismo valor supuesto va en el antes y en el después: no cambia la variación.
NEUTRAL = {"imc": 25, "anio_construccion": 0}


# --- De los datos del Expediente a los del catálogo --------------------------------------------------------
def _property(risk: dict[str, Any], enrichment: dict[str, Any]) -> Data:
    geo, cad = enrichment.get("geo") or {}, enrichment.get("building") or {}
    values = {
        k: risk.get(k) for k in ("actividad", "cubierta", "anio_construccion", "superficie", "suma_asegurada")
    }
    values["proteccion"] = (
        None if risk.get("proteccion") is None else engine.protection(str(risk["proteccion"]))
    )
    values["siniestros_previos"] = int((enrichment.get("losses") or {}).get("count", 0))
    unknown = {}
    zone = {"zona_inundacion": geo.get("flood"), "zona_incendio": geo.get("fire")}
    zone |= {"zona_cubierta": geo.get("covered"), "km_bomberos": geo.get("fire_station_km")}
    for name, value in zone.items():
        values[name] = value if geo.get("found") else None
        if values[name] is None:
            unknown[name] = UNKNOWN_ADDRESS
    if cad.get("found"):
        values["anio_catastro"] = cad["year"]
        if risk.get("anio_construccion"):
            values["diferencia_catastro"] = abs(int(risk["anio_construccion"]) - cad["year"])
    # Si la tarifa no reconoce lo declarado, vale la clase que confirmó la Investigación.
    known = (enrichment.get("activity") or {}).get("tariff_class")
    return Data(values, unknown, {"actividad": known} if known else {})


def _life(risk: dict[str, Any], enrichment: dict[str, Any]) -> Data:
    values = {k: risk.get(k) for k in ("edad", "profesion", "fumador", "imc", "antecedentes", "capital")}
    if risk.get("antecedentes") is not None:
        values["con_antecedentes"] = declares_history(risk["antecedentes"])
    table = enrichment.get("actuarial")
    if table and table["found"]:
        values["mortalidad"] = table["qx_per_mille"]
        return Data(values)
    return Data(values, {"mortalidad": "Edad fuera de las tablas actuariales" if table else NO_MORTALITY})


def _line(kind: str, risk: dict[str, Any], enrichment: dict[str, Any], package: Package) -> Data:
    """Un Ramo configurable: la suma y lo que han contestado sus Consultas. El resto son campos propios."""
    values, unknown = {"suma_asegurada": risk.get("suma_asegurada")}, {}
    for use in package.section(section_of(kind)).consultas:
        if risk.get(use.con) is None:
            continue  # falta un dato que ya se pide: no hay otra duda que contar
        answer = (enrichment.get("lookups") or {}).get(use.consulta) or {"found": False}
        for key, fact in LOOKUP_FACTS[use.consulta].items():
            values[fact.name] = answer.get(key) if answer.get("found", True) else None
            if values[fact.name] is None:
                unknown[fact.name] = f"Sin respuesta útil: {LINE_LOOKUPS[use.consulta].label}"
    return Data(values, unknown)


def risk_data(
    kind: str,
    risk: dict[str, Any],
    enrichment: dict[str, Any],
    package: Package,
    unclear: set[str] | None = None,
) -> Data:
    """`unclear`: campos vacíos que quizá estén en el documento sin haberse entendido."""
    if lines.is_line(kind):
        data = _line(kind, risk, enrichment, package)
    else:
        data = (_life if kind == "LIFE" else _property)(risk, enrichment)
    own = engine.own_data(section_of(kind), package, risk, unclear)
    return Data(
        data.values | own.values,
        data.unknown | own.unknown,
        data.alternatives,
        own.not_applicable,
        own.surcharged,
    )


def _unclear(ex: Extraction) -> set[str]:
    return {name for name, f in ex.fields.items() if f.value is None and f.gap == Gap.UNCLEAR}


def incomplete(kind: str, risk: dict[str, Any], package: Package) -> list[str]:
    """Campos que faltan para poder calcular la prima."""
    needed = engine.priced_fields(section_of(kind), package)
    return [
        s.name
        for s in fields(kind, package, risk)
        if s.critical and s.name in needed and risk.get(s.name) is None
    ]


# --- Suscripción -------------------------------------------------------------------------------------------------
def _trusted(section: str, package: Package, fired: list[Fired], ex: Extraction, minimum: float) -> list[str]:
    """Motivos de los criterios que se apoyan en datos fiables. Los demás no rechazan a nadie: `doubts` ya
    lleva esos datos a una persona."""

    facts = package.facts(section)

    def solid(f: Fired) -> bool:
        used = {s for c in f.rule.conditions() for s in facts[c.dato].sources}
        return all(sure(ex, s, minimum) for s in used)

    return [f.reason for f in fired if solid(f)]


def doubts(
    kind: str, ex: Extraction, package: Package, minimum: float, section: str | None = None
) -> list[str]:
    """Lo crítico y lo que usan las reglas de esta Compañía: ninguna decide con un dato sin verificar."""
    specs = fields(kind, package, risk_values(ex))
    out = critical_doubts(kind, ex, minimum, specs)
    used = engine.used_fields(section or section_of(kind), package)
    for spec in specs:
        f = ex.fields.get(spec.name, Evidence())
        # Si falta, las reglas ya dicen qué hacer: revisarlo o cobrar el recargo.
        if (
            not spec.critical
            and spec.name in used
            and f.value is not None
            and not sure(ex, spec.name, minimum)
        ):
            out.append(unverified(spec, f))
    return out


def underwrite(
    kind: str, ex: Extraction, enrichment: dict[str, Any], package: Package, minimum: float
) -> tuple[Rating | None, Decision]:
    """Prima y decisión de una solicitud. Sin todos los datos no hay prima."""
    section, risk = section_of(kind), risk_values(ex)
    data = risk_data(kind, risk, enrichment, package, _unclear(ex))
    verdict = judge(section, package, data, complete=not incomplete(kind, risk, package))
    rejects = _trusted(section, package, verdict.of("rechazar"), ex, minimum)
    if rejects and kind != "LIFE":
        return verdict.rating, Decision(route=Route.AUTO_REJECT, reasons=rejects)

    reasons = [f"Propuesta de rechazo. {r}" for r in rejects]
    reasons += [f"Posible prompt injection: «{f}»" for f in ex.injection_flags]
    reasons += doubts(kind, ex, package, minimum)
    researched = (enrichment.get("research") or {}).get("reasons", [])
    reasons += researched
    reviews = verdict.reviews()
    if researched:
        # La Investigación ya dice por qué no se clasifica, con más detalle.
        reviews = [r for r in reviews if r != "Actividad sin clasificar en la tarifa"]
    reasons += reviews
    if reasons:
        return verdict.rating, Decision(route=Route.HUMAN_REVIEW, reasons=list(dict.fromkeys(reasons)))
    return verdict.rating, Decision(route=Route.AUTO_APPROVE, reasons=[APPROVED])


def will_reject(ex: Extraction, enrichment: dict[str, Any], package: Package, minimum: float) -> bool:
    """Si Property ya se va a rechazar: entonces no hace falta investigar la actividad."""
    data = risk_data("PROPERTY", risk_values(ex), enrichment, package)
    verdict = judge("property", package, data, complete=False)
    return bool(_trusted("property", package, verdict.of("rechazar"), ex, minimum))


def needs_research(ex: Extraction, enrichment: dict[str, Any], package: Package, minimum: float) -> bool:
    """Si la actividad se ha leído bien, la tarifa no la reconoce y el Expediente no se va a rechazar."""
    risk, terms = risk_values(ex), tariff(package)
    if terms is None or activity_rate(risk.get("actividad"), terms) is not None:
        return False
    if incomplete("PROPERTY", risk, package) or ex.injection_flags or not sure(ex, "actividad", minimum):
        return False
    return not will_reject(ex, enrichment, package, minimum)


def tariff(package: Package) -> ProductTerms | None:
    """Las actividades que reconoce la tarifa, como las espera la Investigación. None si no pone precio por actividad."""
    step = engine.prices_by("property", package, "actividad")
    if step is None or step.resto is not None:
        return None
    terms = package.property.condiciones
    rates = [{"activity": v.es, "rate": v.vale} for v in step.valores or []]
    return ProductTerms(
        activity_rates=rates, factors={}, coverages=terms.coberturas, deductible=terms.franquicia
    )


# --- Suplementos -------------------------------------------------------------------------------------------------
def rate_endorsement(
    lob: str, policy: dict[str, Any], changes: dict[str, Any], enrichment: dict[str, Any], package: Package
) -> tuple[Rating, float]:
    """Prorratea la prima vigente por la variación de la tarifa de la póliza, más el recargo por cobertura nueva."""
    section, terms = section_of(lob), policy["terms"]
    rules, facts = package.section(section).prima, package.facts(section)

    def premium(values: dict[str, Any], found: dict[str, Any]) -> Rating:
        data = risk_data(lob, values, found, package)
        for name, fact in facts.items():
            if data.values.get(name) is None and not fact.may_miss and name != "prima":
                blank = {"texto": "", "si_no": False}.get(fact.type, 0)
                empty: Any = fact.options[-1] if fact.options else blank
                data.values[name] = NEUTRAL.get(name, empty)
        return engine.price(rules, facts, data)[0]

    before = premium(terms, enrichment.get("before", enrichment))
    after = premium({**terms, **changes}, enrichment)
    covers = terms.get("coberturas", [])
    added = len(changes.get("coberturas", covers)) - len(covers)
    ratio = after.premium / before.premium * (1 + rules.recargo_por_cobertura * added)
    total = round(policy["premium"] * ratio, 2)
    rating = Rating(
        premium=total,
        classified=after.classified,
        risk_profile=after.risk_profile,
        breakdown=after.breakdown,
    )
    return rating, round(total - policy["premium"], 2)


def line_changes(lob: str, changes: dict[str, Any], package: Package) -> tuple[dict[str, Any], list[str]]:
    """En un Ramo configurable solo cambian la suma y las coberturas que tiene. De lo demás decide una persona."""
    if not lines.is_line(lob):
        return changes, []
    out, why = dict(changes), []
    if out.pop("direccion", None):
        why.append("Pide cambiar la dirección, que la póliza de este ramo no guarda")
    known = package.section(section_of(lob)).condiciones.coberturas
    if added := [c for c in out.get("coberturas", []) if c not in known]:
        why.append(f"El ramo no tiene la cobertura {', '.join(added)}")
        del out["coberturas"]
    return out, why


def _new_zone(enrichment: dict[str, Any]) -> str:
    geo = enrichment.get("geo") or {}
    if not geo.get("found"):
        return "desconocido"
    if not geo.get("covered"):
        return "sin_cobertura"
    levels = [geo.get("flood"), geo.get("fire")]
    return next((level for level in ("alto", "medio", "bajo") if level in levels), "desconocido")


def decide_endorsement(
    ex: Extraction,
    policy: dict[str, Any] | None,
    changes: dict[str, Any],
    delta: float | None,
    enrichment: dict[str, Any],
    package: Package,
    minimum: float,
) -> Decision:
    if not sure(ex, "poliza", minimum):
        return Decision(route=Route.HUMAN_REVIEW, reasons=critical_doubts("ENDORSEMENT", ex, 1.01)[:1])
    if policy is None:
        return Decision(route=Route.AUTO_REJECT, reasons=["La póliza no existe en el PAS"])
    if not policy["in_force"]:
        why = "La póliza no está firmada y vigente"
        if policy.get("lob") == "LIFE":
            return Decision(route=Route.HUMAN_REVIEW, reasons=[f"Propuesta de rechazo. {why}"])
        return Decision(route=Route.AUTO_REJECT, reasons=[why])

    reasons = [f"Posible prompt injection: «{f}»" for f in ex.injection_flags]
    if not changes:
        reasons.append("No se identifica ningún cambio respecto a la póliza vigente")
    sources = {"coberturas": "cobertura", "capital": "suma_asegurada"}
    for name in changes:
        f = ex.fields.get(sources.get(name, name), Evidence())
        if f.confidence < minimum:
            reasons.append(f"Confianza {f.confidence:.0%} en el cambio de {name}")
    key = sum_key(policy["terms"])
    old, new = float(policy["terms"].get(key) or 0), changes.get(key)
    data = Data(
        {
            "ramo": section_of(policy["lob"]),
            "suma_nueva": new,
            "aumento_suma": new / old - 1 if new and old else None,
            "cobertura_nueva": ex.val("cobertura") if "coberturas" in changes else None,
            "zona_nueva": _new_zone(enrichment) if "direccion" in changes else None,
            "variacion_prima": delta,
        }
    )
    reasons += judge("suplementos", package, data).reviews()
    if reasons:
        return Decision(route=Route.HUMAN_REVIEW, reasons=reasons)
    return Decision(route=Route.AUTO_APPROVE, reasons=["Cambio dentro de los límites automáticos"])


# --- Siniestros ----------------------------------------------------------------------------------------------------
PAPERS = {"factura": (DocType.INVOICE, "la factura"), "informe": (DocType.REPORT, "un informe")}


def claims_section(lob: str) -> str:
    """Los siniestros de un Ramo configurable tienen sus propias reglas."""
    return f"{lines.CLAIMS}{section_of(lob)}" if lines.is_line(lob) else "siniestros"


def has_claims(package: Package, lob: str) -> bool:
    return claims_section(lob) in package.sections()


def coverage_types(package: Package, lob: str = "PROPERTY") -> dict[str, str]:
    section = claims_section(lob)
    terms = package.section(section).condiciones
    return {m.tipo: m.cobertura for m in (terms.tipos if line_of(section) else terms.cobertura_por_tipo)}


def missing_papers(package: Package, lob: str, kind: Any, sent: Iterable[DocType | str | None]) -> list[str]:
    """Documentos que el ramo exige para ese tipo de siniestro y no han llegado."""
    section, text, have = claims_section(lob), str(kind or "").lower(), set(sent)
    if not line_of(section):
        return []
    damage = next((t for t in package.section(section).condiciones.tipos if t.tipo in text), None)
    wanted = [PAPERS[d] for d in damage.documentos] if damage else []
    return [
        f"Falta {name}, que el ramo exige para «{damage.tipo}»" for type_, name in wanted if type_ not in have
    ]


def papers_of(replies: Iterable[dict[str, Any]]) -> list[str | None]:
    """Qué son los documentos que acompañan al parte."""
    return [(r.get("document") or {}).get("type") for r in replies]


def decide_claim(
    ex: Extraction,
    policy: dict[str, Any],
    cover: dict[str, Any],
    fraud: dict[str, Any],
    package: Package,
    minimum: float,
    sent: Iterable[DocType | str | None] = (),
) -> Decision:
    """`sent`: qué son los documentos que acompañan al parte."""
    section = claims_section(policy.get("lob") or "PROPERTY")
    # El rojo del motor externo bloquea toda automatización, sin excepciones.
    if fraud["level"] == "RED":
        return Decision(route=Route.SIU, reasons=fraud["alerts"])
    claim = risk_values(ex)
    days = None
    if claim.get("fecha"):
        days = (date.fromisoformat(claim["fecha"]) - date.fromisoformat(policy["effective_from"])).days
    verdict = judge(
        section,
        package,
        Data(
            {
                "tipo": claim.get("tipo"),
                "cobertura": cover["coverage"],
                "importe": claim.get("importe"),
                "importe_a_pagar": cover["payable"],
                "semaforo_fraude": LIGHTS.get(fraud["level"]),
                "dias_desde_efecto": days,
            }
        ),
    )
    referred = _trusted(section, package, verdict.of("siu"), ex, minimum)
    if referred:
        return Decision(route=Route.SIU, reasons=referred)
    if cover["covered"] is False:
        return Decision(
            route=Route.HUMAN_REVIEW, reasons=[f"La póliza no incluye la cobertura {cover['coverage']}"]
        )
    reasons = [f"Posible prompt injection: «{f}»" for f in ex.injection_flags]
    reasons += doubts("CLAIM", ex, package, minimum, section)
    reasons += missing_papers(package, policy.get("lob") or "PROPERTY", claim.get("tipo"), sent)
    if cover["covered"] is None:
        reasons.append("Tipo de siniestro sin cobertura asociada")
    if fraud["level"] != "GREEN":
        reasons += fraud["alerts"] or ["Alerta ámbar del motor de fraude"]
    reasons += verdict.reviews()
    if cover["payable"] <= 0:
        reasons.append("El importe no supera la franquicia")
    if reasons:
        return Decision(route=Route.HUMAN_REVIEW, reasons=reasons)
    return Decision(
        route=Route.AUTO_APPROVE, reasons=["Cobertura clara, fraude bajo e importe dentro de umbral"]
    )


# --- Finanzas -------------------------------------------------------------------------------------------------------
def payout_reviews(amount: float, fraud_level: str, by_rules: bool, package: Package) -> list[str]:
    """Por qué un pago necesita las dos firmas. Vacío: puede salir solo si cabe en el tope diario."""
    light = LIGHTS.get(fraud_level)
    data = Data(
        {"importe": amount, "semaforo_fraude": light, "aprobado_sin_persona": by_rules},
        {} if light else {"semaforo_fraude": "El siniestro no tiene Semáforo de fraude"},
    )
    return judge("pagos", package, data).reviews()


def premium_reviews(expected: float, received: float, package: Package) -> list[str]:
    off = abs(round(received - expected, 2))
    return judge(
        "primas",
        package,
        Data({"importe_esperado": expected, "importe_recibido": received, "diferencia": off}),
    ).reviews()
