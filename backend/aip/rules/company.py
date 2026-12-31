"""Decisión de cada tipo de Expediente: el paquete de la Compañía más los controles del producto (ADR 014 y 016).

Los controles van aquí, en código, y ningún paquete los quita: solo se decide sin una persona con datos
verificados, una posible prompt injection se revisa, en un seguro de personas no se rechaza solo, el Semáforo de
fraude en rojo va a SIU, el ámbar lo ve una persona y un pago sin umbral automático lleva dos firmas.
"""

from collections.abc import Iterable
from datetime import date
from typing import Any

from .. import lines
from ..contracts import (
    Decision,
    DocType,
    Evidence,
    Extraction,
    Fit,
    Gap,
    ProductTerms,
    Rating,
    Route,
)
from ..lookups import LINE_LOOKUPS
from ..rulebook import Covers, Line, Package, line_of, section_of
from . import claims, contract, engine, fitting
from .engine import Data, Fired, judge
from .fitting import says
from .form import fields, has_contract
from .underwriting import (
    activity_rate,
    critical_doubts,
    offered_coverages,
    risk_values,
    sum_key,
    sure,
    unverified,
)

REJECTION = "Propuesta de rechazo. "
NO_ANSWER = "La herramienta {} no ha contestado bien"
APPROVED = "Riesgo dentro de apetito y datos verificados"
LIGHTS = {"GREEN": "verde", "AMBER": "ambar"}
# Si la póliza no guarda uno de estos, el mismo valor supuesto va en el antes y en el después: no cambia la variación.
NEUTRAL = {"imc": 25, "anio_construccion": 0, "siniestros_previos": 0}


# --- De los datos del Expediente a los del catálogo --------------------------------------------------------
# Cómo se guardaban las respuestas de Property y Life antes de la versión 12 de los workflows.
OLD_NAMES = {
    "ubicacion": "geo",
    "catastro": "building",
    "siniestralidad": "losses",
    "mortalidad": "actuarial",
}


def answers(enrichment: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Lo que contestó cada Consulta, también en un Expediente anterior."""
    if "lookups" in enrichment:
        return enrichment["lookups"]
    given = {name: enrichment[old] for name, old in OLD_NAMES.items() if enrichment.get(old) is not None}
    return {"siniestralidad": {"count": 0}} | given


def _looked_up(package: Package, line: Line, risk: dict[str, Any], enrichment: dict[str, Any]) -> Data:
    """Lo que han contestado las Consultas del Ramo y, si algo no consta, por qué."""
    values, unknown, found = {}, {}, answers(enrichment)
    for use in line.consultas:
        asked = use.argument(risk) is not None
        answer = found.get(use.consulta) or {"found": False}
        if tool := package.tool(use.consulta):
            why = NO_ANSWER.format(tool.nombre) if answer.get("failed") else tool.unknown
            if answer.get("skipped"):
                why = ""
        else:
            source = LINE_LOOKUPS[use.consulta]
            why = source.unknown if asked or use.consulta in found else source.unasked
        for key, fact in package.lookup_facts(use.consulta).items():
            value = answer.get(key) if answer.get("found", True) else None
            if value is not None:
                values[fact.name] = value
            elif why:
                unknown[fact.name] = why
    return Data(values, unknown)


def silent_tools(enrichment: dict[str, Any]) -> list[str]:
    """Las Herramientas que no han contestado, o no como dicen. Lo ve una persona aunque ninguna regla use sus datos."""
    found = [*answers(enrichment).items(), *answers(enrichment.get("before") or {}).items()]
    return list(dict.fromkeys(NO_ANSWER.format(x.get("label", n)) for n, x in found if x.get("failed")))


def without_tools(kind: str, enrichment: dict[str, Any], package: Package) -> dict[str, Any]:
    """Al volver a decidir un Expediente o un documento de prueba no se llama a nadie: una Herramienta a la que
    entonces no se preguntó no aporta nada, ni una duda. Sus criterios se prueban con los casos del Ramo."""
    found = answers(enrichment)
    uses = package.section(section_of(kind)).consultas
    missing = [u.consulta for u in uses if package.tool(u.consulta) and u.consulta not in found]
    if not missing:
        return enrichment
    return {**enrichment, "lookups": found | {name: {"found": False, "skipped": True} for name in missing}}


def risk_data(
    kind: str,
    risk: dict[str, Any],
    enrichment: dict[str, Any],
    package: Package,
    unclear: set[str] | None = None,
) -> Data:
    """`unclear`: campos vacíos que quizá estén en el documento sin haberse entendido."""
    section, fits = section_of(kind), fitting.of(enrichment.get("fits"))
    line: Line = package.section(section)
    data = _looked_up(package, line, risk, enrichment)
    own = engine.own_data(section, package, risk, unclear, fits)
    values = {line.suma.campo: risk.get(line.suma.campo)} | data.values | own.values
    # Si la tarifa no reconoce lo declarado, vale la clase que confirmó la Investigación.
    known = (enrichment.get("activity") or {}).get("tariff_class")
    return Data(
        values | engine.derived(section, package, values),
        data.unknown | own.unknown,
        {line.investigacion.actividad: known} if line.investigacion and known else {},
        own.not_applicable,
        own.surcharged,
        fits,
    )


def _unclear(ex: Extraction) -> set[str]:
    return {name for name, f in ex.fields.items() if f.value is None and f.gap == Gap.UNCLEAR}


def incomplete(
    kind: str, risk: dict[str, Any], package: Package, fits: fitting.Fits | None = None
) -> list[str]:
    """Campos que faltan para poder calcular la prima."""
    needed = engine.priced_fields(section_of(kind), package)
    return [
        s.name
        for s in fields(kind, package, risk, fits)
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
    kind: str,
    ex: Extraction,
    package: Package,
    minimum: float,
    section: str | None = None,
    fits: fitting.Fits | None = None,
) -> list[str]:
    """Lo crítico y lo que usan las reglas de esta Compañía: ninguna decide con un dato sin verificar."""
    specs = fields(kind, package, risk_values(ex), fits, contract=has_contract(ex))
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
    kind: str,
    ex: Extraction,
    enrichment: dict[str, Any],
    package: Package,
    minimum: float,
    covers: Covers | None = None,
) -> tuple[Rating | None, Decision]:
    """Prima y decisión de una solicitud, con lo que ha entendido el agente de Encaje (`enrichment["fits"]`).

    Se decide también con las palabras tal cual. Si no sale lo mismo, la prima es la del agente y decide una persona."""
    rating, said = _underwrite(kind, ex, enrichment, package, minimum, covers)
    if not (fits := fitting.of(enrichment.get("fits"))):
        return rating, said
    literal = {k: v for k, v in enrichment.items() if k != "fits"}
    other, written = _underwrite(kind, ex, literal, package, minimum, covers)
    labels = fitting.labels(section_of(kind), package)
    return rating, fitting.agree(said, written, (rating, said) == (other, written), fits, labels)


def _underwrite(
    kind: str,
    ex: Extraction,
    enrichment: dict[str, Any],
    package: Package,
    minimum: float,
    covers: Covers | None = None,
) -> tuple[Rating | None, Decision]:
    """Sin todos los datos no hay prima."""
    section, risk, fits = section_of(kind), risk_values(ex), fitting.of(enrichment.get("fits"))
    data = risk_data(kind, risk, enrichment, package, _unclear(ex))
    # Sin lo que siempre da una Consulta tampoco hay prima, aunque la solicitud esté completa.
    unanswered = any(not package.facts(section)[name].may_miss for name in data.unknown)
    complete = not (unanswered or incomplete(kind, risk, package, fits))
    verdict = judge(section, package, data, complete=complete, covers=covers)
    rejects = _trusted(section, package, verdict.of("rechazar"), ex, minimum)
    if rejects and not package.section(section).proposes_rejection:
        return verdict.rating, Decision(route=Route.AUTO_REJECT, reasons=rejects)

    reasons = [f"{REJECTION}{r}" for r in rejects]
    reasons += [f"Posible prompt injection: «{f}»" for f in ex.injection_flags]
    reasons += silent_tools(enrichment)
    reasons += doubts(kind, ex, package, minimum, fits=fits)
    reasons += contract.reviews(ex, package.section(section), minimum)
    researched = (enrichment.get("research") or {}).get("reasons", [])
    reasons += researched
    reviews = verdict.reviews()
    if researched and (about := package.section(section).investigacion):
        # La Investigación ya dice por qué no se clasifica, con más detalle.
        reviews = [r for r in reviews if r != engine.unclassified(package.facts(section)[about.actividad])]
    reasons += reviews
    if reasons:
        return verdict.rating, Decision(route=Route.HUMAN_REVIEW, reasons=list(dict.fromkeys(reasons)))
    return verdict.rating, Decision(route=Route.AUTO_APPROVE, reasons=[APPROVED])


def will_reject(
    kind: str, ex: Extraction, enrichment: dict[str, Any], package: Package, minimum: float
) -> bool:
    """Si ya se va a rechazar: entonces no hace falta investigar la actividad."""
    section = section_of(kind)
    data = risk_data(kind, risk_values(ex), enrichment, package)
    verdict = judge(section, package, data, complete=False)
    return bool(_trusted(section, package, verdict.of("rechazar"), ex, minimum))


def needs_research(
    kind: str, ex: Extraction, enrichment: dict[str, Any], package: Package, minimum: float
) -> bool:
    """Si la actividad se ha leído bien, la tarifa no la reconoce y el Expediente no se va a rechazar."""
    about, risk, terms = (
        package.section(section_of(kind)).investigacion,
        risk_values(ex),
        tariff(kind, package),
    )
    if about is None or terms is None or activity_rate(risk.get(about.actividad), terms) is not None:
        return False
    if (
        incomplete(kind, risk, package, fitting.of(enrichment.get("fits")))
        or ex.injection_flags
        or not sure(ex, about.actividad, minimum)
    ):
        return False
    return not will_reject(kind, ex, enrichment, package, minimum)


def research_about(kind: str, risk: dict[str, Any], package: Package) -> dict[str, Any]:
    """Los datos que usa la Investigación, con los nombres que ella conoce."""
    about = package.section(section_of(kind)).investigacion
    assert about
    wanted = {"tomador": "tomador", "nif": "nif", "actividad": about.actividad, "direccion": about.direccion}
    return {name: risk[field] for name, field in wanted.items() if field in risk}


def tariff(kind: str, package: Package) -> ProductTerms | None:
    """Las actividades que reconoce la tarifa, como las espera la Investigación. None si no se investigan."""
    section = section_of(kind)
    line: Line = package.section(section)
    step = engine.prices_by(section, package, line.investigacion.actividad) if line.investigacion else None
    if step is None or step.resto is not None:
        return None
    rates = [{"activity": v.es, "rate": v.vale} for v in step.valores or []]
    return ProductTerms(
        activity_rates=rates,
        factors={},
        coverages=line.condiciones.coberturas,
        deductible=line.condiciones.franquicia,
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


# Lo que un Suplemento puede aportar si la póliza no lo guarda y una Consulta lo necesita.
SUPPLIED = ("edad", "fumador")


def policy_facts(lob: str, package: Package) -> list[str]:
    """Datos sin los que no se puede recalcular la prima de una póliza."""
    needed = {n for use in package.section(section_of(lob)).consultas for n in use.fields}
    return [n for n in SUPPLIED if n in needed]


def unmoved(package: Package, lob: str) -> list[str]:
    """Consultas que un Suplemento no repite: lo que dicen es igual antes y después, y la variación no lo cuenta."""
    uses = package.section(section_of(lob)).consultas
    return [
        u.consulta
        for u in uses
        if {f.name for f in package.lookup_facts(u.consulta).values()} <= set(NEUTRAL)
    ]


def line_changes(
    lob: str,
    changes: dict[str, Any],
    package: Package,
    terms: dict[str, Any] | None = None,
    fit: Fit | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Cambian la suma, las coberturas y, si el Ramo la tiene, la dirección. De lo demás decide una persona.

    `terms`: la póliza, desde la versión 13. Antes, solo un Ramo con siniestros propios miraba sus coberturas.
    `fit`: con qué cobertura encaja la que pide, si no la llama por su nombre.
    """
    out, why, line = dict(changes), [], package.section(section_of(lob))
    if "direccion" in out and not any(f.id == "direccion" for f in line.campos):
        del out["direccion"]
        why.append("Pide cambiar la dirección, que la póliza de este ramo no guarda")
    if terms is not None:
        out, unknown = offered_coverages(out, terms, line.condiciones.coberturas, fit)
        return out, [*why, *unknown]
    if line.siniestros is None:
        return out, why  # sus coberturas son las comunes a varios ramos
    known = line.condiciones.coberturas
    if added := [c for c in out.get("coberturas", []) if c not in known]:
        why.append(f"El ramo no tiene la cobertura {', '.join(added)}")
        del out["coberturas"]
    return out, why


def _new_zone(enrichment: dict[str, Any]) -> str:
    geo = answers(enrichment).get("ubicacion") or {}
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
        line = package.line(section_of(policy["lob"]))
        if line.proposes_rejection if line else section_of(policy["lob"]) in lines.ON_PEOPLE:
            return Decision(route=Route.HUMAN_REVIEW, reasons=[f"{REJECTION}{why}"])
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
            "cobertura_nueva": changes["coberturas"][-1] if "coberturas" in changes else None,
            "zona_nueva": _new_zone(enrichment) if "direccion" in changes else None,
            "variacion_prima": delta,
        }
    )
    reasons += silent_tools(enrichment)
    reasons += judge("suplementos", package, data).reviews()
    if reasons:
        return Decision(route=Route.HUMAN_REVIEW, reasons=reasons)
    return Decision(route=Route.AUTO_APPROVE, reasons=["Cambio dentro de los límites automáticos"])


# --- Siniestros ----------------------------------------------------------------------------------------------------
PAPERS = {"factura": (DocType.INVOICE, "la factura"), "informe": (DocType.REPORT, "un informe")}


def claims_section(package: Package, lob: str | None) -> str:
    """Las reglas de siniestros del Ramo de la póliza o, si no tiene propias, las comunes."""
    line = package.line(section_of(lob)) if lob else None
    return f"{lines.CLAIMS}{line.id}" if line and line.siniestros else "siniestros"


def coverage_types(package: Package, lob: str | None = None) -> dict[str, str]:
    section = claims_section(package, lob)
    terms = package.section(section).condiciones
    return {m.tipo: m.cobertura for m in (terms.tipos if line_of(section) else terms.cobertura_por_tipo)}


def missing_papers(
    package: Package,
    lob: str | None,
    kind: Any,
    sent: Iterable[DocType | str | None],
    fit: Fit | None = None,
) -> list[str]:
    """Documentos que el ramo exige para ese tipo de siniestro y no han llegado."""
    section, text, have = claims_section(package, lob), str(kind or ""), set(sent)
    if not line_of(section):
        return []
    damage = next((t for t in package.section(section).condiciones.tipos if says(t.tipo, text, fit)), None)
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
    fits: fitting.Fits | None = None,
) -> Decision:
    """`sent`: qué son los documentos que acompañan al parte. `fits`: cómo entiende el agente de Encaje su tipo.

    Con ello se decide también con las palabras tal cual: si no sale lo mismo, decide una persona."""
    sent = list(sent)
    said = _decide_claim(ex, policy, cover, fraud, package, minimum, sent, fits or {})
    if not fits:
        return said
    labels = fitting.labels(claims_section(package, policy.get("lob")), package)
    literal = claims.coverage(risk_values(ex), policy, coverage_types(package, policy.get("lob")))
    written = _decide_claim(ex, policy, literal, fraud, package, minimum, sent, {})
    return fitting.agree(said, written, (said, cover) == (written, literal), fits, labels)


def _decide_claim(
    ex: Extraction,
    policy: dict[str, Any],
    cover: dict[str, Any],
    fraud: dict[str, Any],
    package: Package,
    minimum: float,
    sent: Iterable[DocType | str | None],
    fits: fitting.Fits,
) -> Decision:
    section = claims_section(package, policy.get("lob"))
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
            },
            fits=fits,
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
    reasons += missing_papers(package, policy.get("lob"), claim.get("tipo"), sent, fits.get("tipo"))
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
