"""Rating y decisión de suscripción. Funciones puras: aquí decide el código, no el modelo."""

import math
from collections.abc import Sequence
from typing import Any

from ..contracts import Decision, Evidence, Extraction, Fit, ProductTerms, Rating, Route
from ..llm.schemas import SPECS, FieldSpec, specs_of
from ..lookups import NO_MORTALITY, UNKNOWN_ADDRESS
from ..money import euros
from ..products import INITIAL
from ..reference import EXCLUDED_ACTIVITIES, EXCLUDED_PROFESSIONS

# Sin estos datos no hay prima: se piden, no se suponen.
RATING_FACTS = {
    "PROPERTY": (
        "nif",
        "actividad",
        "direccion",
        "anio_construccion",
        "cubierta",
        "proteccion",
        "suma_asegurada",
    ),
    "LIFE": ("edad", "fumador", "imc", "antecedentes", "capital"),
}
# Motivos que solo son consecuencia de un dato vacío: dato -> motivo.
FOLLOWS_FROM = {"direccion": UNKNOWN_ADDRESS, "edad": NO_MORTALITY, "fumador": NO_MORTALITY}
# En un Suplemento de Life la póliza debe traer estos; los demás no cambian la variación. Con reglas de la Compañía
# los dice su Ramo: `company.policy_facts`.
POLICY_FACTS = {"PROPERTY": (), "LIFE": ("edad", "fumador")}


def _roof(roof: str) -> str:
    low = roof.lower()
    if "sándwich" in low or "poliuretano" in low:
        return "roof_sandwich"
    return "roof_wood" if "madera" in low else "roof_other"


def _protection(text: str) -> str:
    low = text.lower()
    if "rociadores" in low and "sin rociadores" not in low:
        return "sprinklers"
    return "hoses" if "bie" in low else "no_protection"


def _built(year: int) -> str:
    for limit in (1970, 1990, 2010):
        if year < limit:
            return f"built_before_{limit}"
    return "built_since_2010"


def _zone(risk: str, level: str | None) -> str:
    known = {"bajo": "low", "medio": "medium"}
    return f"{risk}_{known.get(level or '', 'high')}"


def _step(label: str, factor: float, decimals: int = 4) -> dict[str, Any]:
    return {"label": label, "factor": round(factor, decimals)}


def activity_rate(activity: Any, terms: ProductTerms) -> float | None:
    """Tasa por mil de la primera actividad de la tarifa que aparece en el texto."""
    text = str(activity or "").lower()
    return next((r.rate for r in terms.activity_rates if r.activity in text), None)


def excluded_activity(activity: Any) -> str | None:
    text = str(activity or "").lower()
    return next((word for word in EXCLUDED_ACTIVITIES if word in text), None)


def rate_property(risk: dict[str, Any], enrichment: dict[str, Any], terms: ProductTerms) -> Rating:
    f = terms.factors
    # Si la tarifa no reconoce lo declarado, vale la clase que confirmó la Investigación.
    known = activity_rate(risk.get("actividad"), terms) or activity_rate(
        (enrichment.get("activity") or {}).get("tariff_class"), terms
    )
    rate = f["unknown_activity"] if known is None else known
    geo = enrichment.get("geo") or {}
    losses = int((enrichment.get("losses") or {}).get("count", 0))
    steps = [
        _step(f"Actividad ({rate} por mil)", rate / 1000, 6),
        _step("Antigüedad del edificio", f[_built(int(risk.get("anio_construccion") or 0))]),
        _step("Cubierta", f[_roof(str(risk.get("cubierta") or ""))]),
        _step("Protección contra incendios", f[_protection(str(risk.get("proteccion") or ""))]),
        _step("Inundación", f[_zone("flood", geo.get("flood"))]),
        _step("Incendio en la zona", f[_zone("fire", geo.get("fire"))]),
        _step("Siniestralidad previa", 1 + f["per_loss"] * losses),
    ]
    factors = [s["factor"] for s in steps]
    premium = float(risk.get("suma_asegurada") or 0) * math.prod(factors)
    load = math.prod(factors[1:])
    profile = "bajo" if load < 1.05 else "medio" if load < 1.6 else "alto"
    return Rating(
        premium=round(max(premium, f["min_premium"]), 2),
        classified=known is not None,
        risk_profile=profile,
        breakdown=steps,
    )


def rate_life(risk: dict[str, Any], enrichment: dict[str, Any], terms: ProductTerms) -> Rating:
    f = terms.factors
    qx = float((enrichment.get("actuarial") or {}).get("qx_per_mille", 5))
    imc = float(risk.get("imc") or 25)
    history = str(risk.get("antecedentes") or "").lower() not in ("", "ninguno", "ninguna")
    steps = [
        _step(f"Mortalidad (qx {qx} por mil)", qx / 1000),
        _step("Gastos y margen", f["margin"]),
        _step("Índice de masa corporal", f["high_bmi"] if imc >= 30 else 1.0),
        _step("Antecedentes médicos", f["history"] if history else 1.0),
    ]
    load = math.prod(s["factor"] for s in steps[2:])
    premium = float(risk.get("capital") or 0) * math.prod(s["factor"] for s in steps)
    profile = "bajo" if load == 1 else "medio" if load < 1.5 else "alto"
    return Rating(premium=round(max(premium, f["min_premium"]), 2), risk_profile=profile, breakdown=steps)


def rate(
    lob: str, risk: dict[str, Any], enrichment: dict[str, Any], terms: ProductTerms | None = None
) -> Rating:
    """Sin `terms` usa la versión inicial del producto."""
    return (rate_life if lob == "LIFE" else rate_property)(risk, enrichment, terms or INITIAL[lob].terms)


def missing_facts(lob: str, risk: dict[str, Any]) -> list[str]:
    return [name for name in RATING_FACTS[lob] if risk.get(name) is None]


def risk_values(ex: Extraction) -> dict[str, Any]:
    return {k: f.value for k, f in ex.fields.items() if f.value is not None}


def unverified(spec: FieldSpec, f: Evidence) -> str:
    return f"{spec.label}: {f.note or 'sin verificar'}"


def critical_doubts(
    kind: str, ex: Extraction, minimum: float, specs: Sequence[FieldSpec] | None = None
) -> list[str]:
    """`specs`: los campos de la Compañía, desde la v10. Sin ellos, los de siempre."""
    doubts = []
    for spec in specs_of(kind) if specs is None else specs:
        f = ex.fields.get(spec.name, Evidence())
        if not spec.critical or f.confidence >= minimum:
            continue
        if f.value is None or not f.verified:
            doubts.append(unverified(spec, f))
        else:
            doubts.append(f"{spec.label}: confianza {f.confidence:.0%}, mínimo {minimum:.0%}")
    return doubts


def sure(ex: Extraction, field: str, minimum: float) -> bool:
    f = ex.fields.get(field)
    return bool(f and f.verified and f.confidence >= minimum)


def decide_property(
    ex: Extraction,
    enrichment: dict[str, Any],
    rating: Rating,
    t: dict[str, float],
    unclassified_ok: bool = False,
) -> Decision:
    """Una actividad sin tasa va a una persona. `unclassified_ok` es lo anterior a la v8."""
    risk = risk_values(ex)
    geo = enrichment.get("geo") or {}
    cad = enrichment.get("building") or {}
    minimum = t["min_confidence"]

    # Ruta C: solo con datos fiables. Una duda en el dato que excluye va a una persona.
    word = excluded_activity(risk.get("actividad"))
    if word and sure(ex, "actividad", minimum):
        return Decision(route=Route.AUTO_REJECT, reasons=[f"Actividad excluida del apetito: {word}"])
    if sure(ex, "direccion", minimum) and geo.get("found") and not geo.get("covered"):
        return Decision(route=Route.AUTO_REJECT, reasons=["Zona sin cobertura"])

    reasons = [f"Posible prompt injection: «{f}»" for f in ex.injection_flags]
    reasons += critical_doubts("PROPERTY", ex, minimum)
    researched = (enrichment.get("research") or {}).get("reasons", [])
    reasons += researched
    if not rating.classified and not researched and not unclassified_ok:
        reasons.append("Actividad sin clasificar en la tarifa")
    total = float(risk.get("suma_asegurada") or 0)
    if total > t["max_sum_auto"]:
        reasons.append(f"Suma asegurada por encima del límite automático ({euros(t['max_sum_auto'], 0)})")
    if rating.premium > t["max_premium_auto"]:
        reasons.append(f"Prima por encima del límite automático ({euros(t['max_premium_auto'], 0)})")
    if not geo.get("found"):
        reasons.append(UNKNOWN_ADDRESS)
    elif "alto" in (geo.get("flood"), geo.get("fire")):
        reasons.append("Riesgo alto de inundación o incendio en la zona")
    if cad.get("found") and risk.get("anio_construccion"):
        if abs(int(risk["anio_construccion"]) - cad["year"]) > 2:
            reasons.append(
                f"Discrepancia: el PDF indica {risk['anio_construccion']} y Catastro {cad['year']}"
            )
    if (enrichment.get("losses") or {}).get("count", 0) > t["max_losses"]:
        reasons.append("Siniestralidad previa elevada")
    if reasons:
        return Decision(route=Route.HUMAN_REVIEW, reasons=reasons)
    return Decision(route=Route.AUTO_APPROVE, reasons=["Riesgo dentro de apetito y datos verificados"])


def decide_life(
    ex: Extraction,
    enrichment: dict[str, Any],
    rating: Rating,
    t: dict[str, float],
    life_rejects: bool = False,
) -> Decision:
    """Una exclusión solo propone el rechazo: lo decide una persona. `life_rejects` es lo anterior a la v7."""
    risk = risk_values(ex)
    minimum = t["min_confidence"]
    excluded: list[str] = []
    if sure(ex, "edad", minimum) and risk["edad"] > t["max_age"]:
        excluded.append(f"Edad por encima del máximo ({t['max_age']:.0f})")
    if sure(ex, "profesion", minimum):
        for word in EXCLUDED_PROFESSIONS:
            if word in str(risk["profesion"]).lower():
                excluded.append(f"Profesión excluida: {word}")
                break
    if excluded and life_rejects:
        return Decision(route=Route.AUTO_REJECT, reasons=excluded[:1])

    reasons = [f"Propuesta de rechazo. {e}" for e in excluded]
    reasons += [f"Posible prompt injection: «{f}»" for f in ex.injection_flags]
    reasons += critical_doubts("LIFE", ex, minimum)
    if float(risk.get("capital") or 0) > t["max_sum_auto"]:
        reasons.append(f"Capital por encima del límite automático ({euros(t['max_sum_auto'], 0)})")
    if str(risk.get("antecedentes") or "").lower() not in ("", "ninguno", "ninguna"):
        reasons.append("Antecedentes médicos: requiere suscripción médica")
    if float(risk.get("imc") or 0) >= 30:
        reasons.append("Índice de masa corporal de 30 o más")
    if "actuarial" not in enrichment:
        reasons.append(NO_MORTALITY)
    elif not enrichment["actuarial"]["found"]:
        reasons.append("Edad fuera de las tablas actuariales")
    if reasons:
        return Decision(route=Route.HUMAN_REVIEW, reasons=reasons)
    return Decision(route=Route.AUTO_APPROVE, reasons=["Riesgo dentro de apetito y datos verificados"])


def decide(
    kind: str,
    ex: Extraction,
    enrichment: dict[str, Any],
    rating: Rating,
    t: dict[str, float],
    life_rejects: bool = False,
    unclassified_ok: bool = False,
) -> Decision:
    if kind == "LIFE":
        return decide_life(ex, enrichment, rating, t, life_rejects)
    return decide_property(ex, enrichment, rating, t, unclassified_ok)


# --- Suplementos -------------------------------------------------------------
def sum_key(terms: dict[str, Any]) -> str:
    return "capital" if "capital" in terms else "suma_asegurada"


def endorsement_changes(ex: Extraction, terms: dict[str, Any]) -> dict[str, Any]:
    """Solo los cambios reales respecto a la póliza vigente."""
    risk = risk_values(ex)
    out: dict[str, Any] = {}
    key = sum_key(terms)
    if risk.get("suma_asegurada") and risk["suma_asegurada"] != terms.get(key):
        out[key] = risk["suma_asegurada"]
    if risk.get("direccion") and risk["direccion"] != terms.get("direccion"):
        out["direccion"] = risk["direccion"]
    current = terms.get("coberturas", [])
    if risk.get("cobertura") and risk["cobertura"] not in current:
        out["coberturas"] = [*current, risk["cobertura"]]
    return out


def offered_coverages(
    changes: dict[str, Any], terms: dict[str, Any], offered: Sequence[str], fit: Fit | None = None
) -> tuple[dict[str, Any], list[str]]:
    """Quita del cambio la cobertura que el ramo no ofrece, y dice cuál. Una póliza conserva las que ya tenía."""
    current = terms.get("coberturas", [])
    names = {c.casefold(): c for c in [*offered, *current]}
    out, unknown = dict(changes), []
    added = []
    for asked in out.pop("coberturas", [])[len(current) :]:
        found = names.get(asked.strip().casefold())
        if found is None and fit and fit.text == asked and fit.terms and len(fit.terms) == 1:
            # No la llama por su nombre: la IA propone cuál es y una persona lo confirma.
            found = names[fit.terms[0].casefold()]
            unknown.append(f"La IA entiende «{asked}» como la cobertura {found}, y no está escrito así")
        if found is None:
            unknown.append(f"El ramo no tiene la cobertura {asked}")
        elif found not in current:
            added.append(found)
    if added:
        out["coberturas"] = [*current, *added]
    return out, unknown


def endorsement_diff(changes: dict[str, Any], terms: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"field": k, "before": terms.get(k), "after": v} for k, v in changes.items()]


def endorsement_facts(
    ex: Extraction, needed: Sequence[str], terms: dict[str, Any], minimum: float
) -> dict[str, Any]:
    """Condiciones de la póliza, completadas con lo que falta si el Suplemento lo aporta con garantías."""
    given = {k: ex.val(k) for k in needed if terms.get(k) is None and sure(ex, k, minimum)}
    return {**terms, **given}


def missing_policy_facts(needed: Sequence[str], facts: dict[str, Any]) -> list[str]:
    labels = {s.name: s.label for s in SPECS["ENDORSEMENT"]}
    return [labels[k] for k in needed if facts.get(k) is None]


def rate_endorsement(
    lob: str,
    policy: dict[str, Any],
    changes: dict[str, Any],
    enrichment: dict[str, Any],
    product: ProductTerms | None = None,
) -> tuple[Rating, float]:
    """Prorratea la prima vigente por la variación del rating, más el recargo por cobertura nueva."""
    terms = policy["terms"]
    product = product or INITIAL[lob].terms
    before = rate(lob, terms, enrichment.get("before", enrichment), product)
    after = rate(lob, {**terms, **changes}, enrichment, product)
    added = len(changes.get("coberturas", terms.get("coberturas", []))) - len(terms.get("coberturas", []))
    ratio = after.premium / before.premium * (1 + product.factors["extra_coverage"] * added)
    premium = round(policy["premium"] * ratio, 2)
    rating = Rating(premium=premium, risk_profile=after.risk_profile, breakdown=after.breakdown)
    return rating, round(premium - policy["premium"], 2)


def decide_endorsement(
    ex: Extraction,
    policy: dict[str, Any] | None,
    changes: dict[str, Any],
    enrichment: dict[str, Any],
    t: dict[str, float],
    life_rejects: bool = False,
) -> Decision:
    if not sure(ex, "poliza", t["min_confidence"]):
        return Decision(route=Route.HUMAN_REVIEW, reasons=critical_doubts("ENDORSEMENT", ex, 1.01)[:1])
    if policy is None:
        return Decision(route=Route.AUTO_REJECT, reasons=["La póliza no existe en el PAS"])
    if not policy["in_force"]:
        if policy.get("lob") == "LIFE" and not life_rejects:
            why = "Propuesta de rechazo. La póliza no está firmada y vigente"
            return Decision(route=Route.HUMAN_REVIEW, reasons=[why])
        return Decision(route=Route.AUTO_REJECT, reasons=["La póliza no está firmada y vigente"])

    reasons = [f"Posible prompt injection: «{f}»" for f in ex.injection_flags]
    if not changes:
        reasons.append("No se identifica ningún cambio respecto a la póliza vigente")
    sources = {"coberturas": "cobertura", "capital": "suma_asegurada"}
    for name in changes:
        f = ex.fields.get(sources.get(name, name), Evidence())
        if f.confidence < t["min_confidence"]:
            reasons.append(f"Confianza {f.confidence:.0%} en el cambio de {name}")
    key = sum_key(policy["terms"])
    if new_sum := changes.get(key):
        old = float(policy["terms"].get(key) or 0)
        if old and new_sum / old - 1 > t["max_increase"]:
            reasons.append(f"Aumento de suma asegurada superior al {t['max_increase']:.0%}")
        if new_sum > t["max_sum_auto"]:
            reasons.append("Nueva suma asegurada por encima del límite automático")
    if "direccion" in changes:
        geo = enrichment.get("geo") or {}
        if not geo.get("found") or not geo.get("covered") or "alto" in (geo["flood"], geo["fire"]):
            reasons.append("La nueva ubicación requiere revisión")
    if reasons:
        return Decision(route=Route.HUMAN_REVIEW, reasons=reasons)
    return Decision(route=Route.AUTO_APPROVE, reasons=["Cambio dentro de los límites automáticos"])
