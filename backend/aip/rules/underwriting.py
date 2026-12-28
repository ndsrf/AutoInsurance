"""Rating y decisión de suscripción. Funciones puras: aquí decide el código, no el modelo."""

import math
from typing import Any

from ..contracts import Decision, Evidence, Extraction, Rating, Route
from ..llm.schemas import SPECS
from ..money import euros
from ..reference import EXCLUDED_ACTIVITIES, EXCLUDED_PROFESSIONS

ACTIVITY_RATES = [  # (palabra clave, tasa por mil)
    ("logística", 2.2), ("almacén", 2.2), ("industrial", 2.5), ("fabricación", 2.6),
    ("hotel", 1.6), ("comercio", 1.3), ("oficina", 0.9), ("comunidad", 1.0), ("vivienda", 1.0),
]  # fmt: skip
UNKNOWN_ACTIVITY_RATE = 2.4
FLOOD = {"bajo": 1.0, "medio": 1.12, "alto": 1.4}
FIRE = {"bajo": 1.0, "medio": 1.1, "alto": 1.3}


def _roof_factor(roof: str) -> float:
    low = roof.lower()
    if "sándwich" in low or "poliuretano" in low:
        return 1.25
    if "madera" in low:
        return 1.4
    return 1.0


def _protection_factor(text: str) -> float:
    low = text.lower()
    if "rociadores" in low and "sin rociadores" not in low:
        return 0.85
    return 0.95 if "bie" in low else 1.1


def _step(label: str, factor: float) -> dict[str, Any]:
    return {"label": label, "factor": round(factor, 4)}


def rate_property(risk: dict[str, Any], enrichment: dict[str, Any]) -> Rating:
    activity = str(risk.get("actividad") or "").lower()
    rate = next((r for k, r in ACTIVITY_RATES if k in activity), UNKNOWN_ACTIVITY_RATE)
    year = int(risk.get("anio_construccion") or 0)
    age = 1.3 if year < 1970 else 1.15 if year < 1990 else 1.0 if year < 2010 else 0.92
    geo = enrichment.get("geo") or {}
    losses = int((enrichment.get("losses") or {}).get("count", 0))
    steps = [
        _step(f"Actividad ({rate} por mil)", rate / 1000),
        _step("Antigüedad del edificio", age),
        _step("Cubierta", _roof_factor(str(risk.get("cubierta") or ""))),
        _step("Protección contra incendios", _protection_factor(str(risk.get("proteccion") or ""))),
        _step("Inundación", FLOOD.get(geo.get("flood"), 1.4)),
        _step("Incendio en la zona", FIRE.get(geo.get("fire"), 1.3)),
        _step("Siniestralidad previa", 1 + 0.12 * losses),
    ]
    factors = [s["factor"] for s in steps]
    premium = float(risk.get("suma_asegurada") or 0) * math.prod(factors)
    load = math.prod(factors[1:])
    profile = "bajo" if load < 1.05 else "medio" if load < 1.6 else "alto"
    return Rating(premium=round(max(premium, 120), 2), risk_profile=profile, breakdown=steps)


def rate_life(risk: dict[str, Any], enrichment: dict[str, Any]) -> Rating:
    qx = float((enrichment.get("actuarial") or {}).get("qx_per_mille", 5))
    imc = float(risk.get("imc") or 25)
    history = str(risk.get("antecedentes") or "").lower() not in ("", "ninguno", "ninguna")
    steps = [
        _step(f"Mortalidad (qx {qx} por mil)", qx / 1000),
        _step("Gastos y margen", 1.35),
        _step("Índice de masa corporal", 1.25 if imc >= 30 else 1.0),
        _step("Antecedentes médicos", 1.4 if history else 1.0),
    ]
    load = math.prod(s["factor"] for s in steps[2:])
    premium = float(risk.get("capital") or 0) * math.prod(s["factor"] for s in steps)
    profile = "bajo" if load == 1 else "medio" if load < 1.5 else "alto"
    return Rating(premium=round(max(premium, 60), 2), risk_profile=profile, breakdown=steps)


def rate(lob: str, risk: dict[str, Any], enrichment: dict[str, Any]) -> Rating:
    return rate_life(risk, enrichment) if lob == "LIFE" else rate_property(risk, enrichment)


def risk_values(ex: Extraction) -> dict[str, Any]:
    return {k: f.value for k, f in ex.fields.items() if f.value is not None}


def critical_doubts(kind: str, ex: Extraction, minimum: float) -> list[str]:
    doubts = []
    for spec in SPECS[kind]:
        f = ex.fields.get(spec.name, Evidence())
        if not spec.critical or f.confidence >= minimum:
            continue
        if f.value is None or not f.verified:
            doubts.append(f"{spec.label}: {f.note or 'sin verificar'}")
        else:
            doubts.append(f"{spec.label}: confianza {f.confidence:.0%}, mínimo {minimum:.0%}")
    return doubts


def _sure(ex: Extraction, field: str, minimum: float) -> bool:
    f = ex.fields.get(field)
    return bool(f and f.verified and f.confidence >= minimum)


def decide_property(
    ex: Extraction, enrichment: dict[str, Any], rating: Rating, t: dict[str, float]
) -> Decision:
    risk = risk_values(ex)
    geo = enrichment.get("geo") or {}
    cad = enrichment.get("building") or {}
    minimum = t["min_confidence"]

    # Ruta C: solo con datos fiables. Una duda en el dato que excluye va a una persona.
    activity = str(risk.get("actividad") or "").lower()
    if _sure(ex, "actividad", minimum):
        for word in EXCLUDED_ACTIVITIES:
            if word in activity:
                return Decision(route=Route.AUTO_REJECT, reasons=[f"Actividad excluida del apetito: {word}"])
    if _sure(ex, "direccion", minimum) and geo.get("found") and not geo.get("covered"):
        return Decision(route=Route.AUTO_REJECT, reasons=["Zona sin cobertura"])

    reasons = [f"Posible prompt injection: «{f}»" for f in ex.injection_flags]
    reasons += critical_doubts("PROPERTY", ex, minimum)
    total = float(risk.get("suma_asegurada") or 0)
    if total > t["max_sum_auto"]:
        reasons.append(f"Suma asegurada por encima del límite automático ({euros(t['max_sum_auto'], 0)})")
    if rating.premium > t["max_premium_auto"]:
        reasons.append(f"Prima por encima del límite automático ({euros(t['max_premium_auto'], 0)})")
    if not geo.get("found"):
        reasons.append("La API de geolocalización no reconoce la dirección")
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


def decide_life(ex: Extraction, enrichment: dict[str, Any], rating: Rating, t: dict[str, float]) -> Decision:
    risk = risk_values(ex)
    minimum = t["min_confidence"]
    if _sure(ex, "edad", minimum) and risk["edad"] > t["max_age"]:
        return Decision(route=Route.AUTO_REJECT, reasons=[f"Edad por encima del máximo ({t['max_age']:.0f})"])
    if _sure(ex, "profesion", minimum):
        for word in EXCLUDED_PROFESSIONS:
            if word in str(risk["profesion"]).lower():
                return Decision(route=Route.AUTO_REJECT, reasons=[f"Profesión excluida: {word}"])

    reasons = [f"Posible prompt injection: «{f}»" for f in ex.injection_flags]
    reasons += critical_doubts("LIFE", ex, minimum)
    if float(risk.get("capital") or 0) > t["max_sum_auto"]:
        reasons.append(f"Capital por encima del límite automático ({euros(t['max_sum_auto'], 0)})")
    if str(risk.get("antecedentes") or "").lower() not in ("", "ninguno", "ninguna"):
        reasons.append("Antecedentes médicos: requiere suscripción médica")
    if float(risk.get("imc") or 0) >= 30:
        reasons.append("Índice de masa corporal de 30 o más")
    if not (enrichment.get("actuarial") or {}).get("found"):
        reasons.append("Edad fuera de las tablas actuariales")
    if reasons:
        return Decision(route=Route.HUMAN_REVIEW, reasons=reasons)
    return Decision(route=Route.AUTO_APPROVE, reasons=["Riesgo dentro de apetito y datos verificados"])


def decide(
    kind: str, ex: Extraction, enrichment: dict[str, Any], rating: Rating, t: dict[str, float]
) -> Decision:
    return (decide_life if kind == "LIFE" else decide_property)(ex, enrichment, rating, t)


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


def endorsement_diff(changes: dict[str, Any], terms: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"field": k, "before": terms.get(k), "after": v} for k, v in changes.items()]


def rate_endorsement(
    lob: str, policy: dict[str, Any], changes: dict[str, Any], enrichment: dict[str, Any]
) -> tuple[Rating, float]:
    """Prorratea la prima vigente por la variación del rating. Una cobertura nueva suma un 6 %."""
    terms = policy["terms"]
    before = rate(lob, terms, enrichment.get("before", enrichment))
    after = rate(lob, {**terms, **changes}, enrichment)
    added = len(changes.get("coberturas", terms.get("coberturas", []))) - len(terms.get("coberturas", []))
    ratio = after.premium / before.premium * (1 + 0.06 * added)
    premium = round(policy["premium"] * ratio, 2)
    rating = Rating(premium=premium, risk_profile=after.risk_profile, breakdown=after.breakdown)
    return rating, round(premium - policy["premium"], 2)


def decide_endorsement(
    ex: Extraction,
    policy: dict[str, Any] | None,
    changes: dict[str, Any],
    enrichment: dict[str, Any],
    t: dict[str, float],
) -> Decision:
    if not _sure(ex, "poliza", t["min_confidence"]):
        return Decision(route=Route.HUMAN_REVIEW, reasons=critical_doubts("ENDORSEMENT", ex, 1.01)[:1])
    if policy is None:
        return Decision(route=Route.AUTO_REJECT, reasons=["La póliza no existe en el PAS"])
    if not policy["in_force"]:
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
