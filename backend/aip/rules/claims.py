"""Cobertura y decisión de siniestros."""

from datetime import date
from typing import Any

from ..contracts import Decision, Extraction, Fit, Route
from ..money import euros
from .fitting import says
from .underwriting import critical_doubts, risk_values

COVERAGE_BY_TYPE = {
    "incendio": "Incendio",
    "agua": "Agua",
    "robo": "Robo",
    "cristal": "Cristales",
    "fallecimiento": "Fallecimiento",
}


def verify_policy(
    policy: dict[str, Any] | None, policy_id: str | None, occurred: str | None
) -> Decision | None:
    """Puerta obligatoria contra el PAS. None significa que el siniestro puede seguir."""
    if policy is None:
        return Decision(
            route=Route.AUTO_REJECT, reasons=[f"La póliza {policy_id or '(sin número)'} no existe en el PAS"]
        )
    if not policy.get("signed_at"):
        return Decision(
            route=Route.AUTO_REJECT,
            reasons=[f"La póliza {policy['id']} consta sin firmar en el PAS ({policy['status']})"],
        )
    if occurred is None:
        return None
    day = date.fromisoformat(occurred)
    start = date.fromisoformat(policy["effective_from"])
    end = date.fromisoformat(policy["effective_to"])
    if not start <= day <= end:
        return Decision(
            route=Route.AUTO_REJECT,
            reasons=[f"Póliza no vigente en la fecha de ocurrencia ({day:%d/%m/%Y})"],
        )
    return None


def coverage(
    claim: dict[str, Any], policy: dict[str, Any], types: dict[str, str] | None = None, fit: Fit | None = None
) -> dict[str, Any]:
    """`types` son los de la Compañía. Sin ellos usa los anteriores a la v10. `fit`: cómo se entiende el tipo."""
    kind = str(claim.get("tipo") or "")
    needed = next((c for k, c in (types or COVERAGE_BY_TYPE).items() if says(k, kind, fit)), None)
    covered = needed in policy["terms"].get("coberturas", []) if needed else None
    limit = float(policy["terms"].get("suma_asegurada") or policy["terms"].get("capital") or 0)
    # Solo los llevan las pólizas de un Ramo que los tenga.
    limit = min(limit, float((policy["terms"].get("sublimites") or {}).get(needed, limit)))
    amount = float(claim.get("importe") or 0)
    payable = round(max(min(amount, limit) - float(policy["deductible"]), 0), 2)
    return {
        "coverage": needed,
        "covered": covered,
        "limit": limit,
        "deductible": float(policy["deductible"]),
        "claimed": amount,
        "payable": payable,
    }


def decide_claim(
    ex: Extraction, cover: dict[str, Any], fraud: dict[str, Any], t: dict[str, float]
) -> Decision:
    # El rojo del motor externo bloquea toda automatización, sin excepciones.
    if fraud["level"] == "RED":
        return Decision(route=Route.SIU, reasons=fraud["alerts"])
    if cover["covered"] is False:
        return Decision(
            route=Route.HUMAN_REVIEW,
            reasons=[f"La póliza no incluye la cobertura {cover['coverage']}"],
        )
    reasons = [f"Posible prompt injection: «{f}»" for f in ex.injection_flags]
    reasons += critical_doubts("CLAIM", ex, t["min_confidence"])
    if cover["covered"] is None:
        reasons.append("Tipo de siniestro sin cobertura asociada")
    if fraud["level"] == "AMBER":
        reasons += fraud["alerts"] or ["Alerta ámbar del motor de fraude"]
    if cover["payable"] > t["max_auto_amount"]:
        reasons.append(f"Importe por encima del límite automático ({euros(t['max_auto_amount'], 0)})")
    if cover["payable"] <= 0:
        reasons.append("El importe no supera la franquicia")
    if reasons:
        return Decision(route=Route.HUMAN_REVIEW, reasons=reasons)
    return Decision(
        route=Route.AUTO_APPROVE, reasons=["Cobertura clara, fraude bajo e importe dentro de umbral"]
    )


__all__ = ["coverage", "decide_claim", "risk_values", "verify_policy"]
