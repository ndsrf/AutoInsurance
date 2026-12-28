"""Registro de producto: valores iniciales, etiquetas y validación (ADR 006).

La versión inicial contiene los precios que estaban en el código. Después mandan los de PostgreSQL.
"""

import math

from .contracts import ActivityRate, ProductConfig, ProductTerms

INITIAL_VERSION = "v1"
LABELS = {"PROPERTY": "Property", "LIFE": "Life"}

# Las que el Motor de reglas de siniestros sabe asociar a un parte.
COVERAGES = {"PROPERTY": ["Incendio", "Agua", "Robo", "Cristales"], "LIFE": ["Fallecimiento"]}

FACTORS = {
    "PROPERTY": {
        "unknown_activity": "Tasa de una actividad sin clasificar (por mil)",
        "built_before_1970": "Edificio anterior a 1970",
        "built_before_1990": "Edificio de 1970 a 1989",
        "built_before_2010": "Edificio de 1990 a 2009",
        "built_since_2010": "Edificio de 2010 o posterior",
        "roof_sandwich": "Cubierta de panel sándwich o poliuretano",
        "roof_wood": "Cubierta de madera",
        "roof_other": "Otras cubiertas",
        "sprinklers": "Con rociadores",
        "hoses": "Con BIEs, sin rociadores",
        "no_protection": "Sin rociadores ni BIEs",
        "flood_low": "Inundación: riesgo bajo",
        "flood_medium": "Inundación: riesgo medio",
        "flood_high": "Inundación: riesgo alto o desconocido",
        "fire_low": "Incendio en la zona: riesgo bajo",
        "fire_medium": "Incendio en la zona: riesgo medio",
        "fire_high": "Incendio en la zona: riesgo alto o desconocido",
        "per_loss": "Recargo por siniestro previo (proporción)",
        "extra_coverage": "Recargo por cobertura añadida en un Suplemento (proporción)",
        "min_premium": "Prima mínima (EUR)",
    },
    "LIFE": {
        "margin": "Gastos y margen",
        "high_bmi": "Índice de masa corporal de 30 o más",
        "history": "Antecedentes médicos",
        "extra_coverage": "Recargo por cobertura añadida en un Suplemento (proporción)",
        "min_premium": "Prima mínima (EUR)",
    },
}
# Los recargos que se suman pueden ser 0; un factor que multiplica, no.
SURCHARGES = {"per_loss", "extra_coverage"}

INITIAL = {
    "PROPERTY": ProductConfig(
        lob="PROPERTY",
        version=INITIAL_VERSION,
        terms=ProductTerms(
            activity_rates=[
                ActivityRate(activity=a, rate=r)
                for a, r in [
                    ("logística", 2.2), ("almacén", 2.2), ("industrial", 2.5), ("fabricación", 2.6),
                    ("hotel", 1.6), ("comercio", 1.3), ("oficina", 0.9), ("comunidad", 1.0), ("vivienda", 1.0),
                ]
            ],
            factors={
                "unknown_activity": 2.4,
                "built_before_1970": 1.3, "built_before_1990": 1.15,
                "built_before_2010": 1.0, "built_since_2010": 0.92,
                "roof_sandwich": 1.25, "roof_wood": 1.4, "roof_other": 1.0,
                "sprinklers": 0.85, "hoses": 0.95, "no_protection": 1.1,
                "flood_low": 1.0, "flood_medium": 1.12, "flood_high": 1.4,
                "fire_low": 1.0, "fire_medium": 1.1, "fire_high": 1.3,
                "per_loss": 0.12, "extra_coverage": 0.06, "min_premium": 120,
            },
            coverages=COVERAGES["PROPERTY"],
            deductible=150,
        ),
    ),
    "LIFE": ProductConfig(
        lob="LIFE",
        version=INITIAL_VERSION,
        terms=ProductTerms(
            factors={
                "margin": 1.35, "high_bmi": 1.25, "history": 1.4, "extra_coverage": 0.06, "min_premium": 60,
            },
            coverages=COVERAGES["LIFE"],
            deductible=0,
        ),
    ),
}  # fmt: skip


def problems(lob: str, terms: ProductTerms) -> list[str]:
    """Por qué un producto no es válido. Vacío si lo es."""
    found = []
    labels = FACTORS[lob]
    if missing := sorted(set(labels) - set(terms.factors)):
        found.append(f"Faltan factores: {', '.join(missing)}")
    if unknown := sorted(set(terms.factors) - set(labels)):
        found.append(f"Factores desconocidos: {', '.join(unknown)}")
    for key, value in terms.factors.items():
        if not math.isfinite(value) or value < 0 or (value == 0 and key not in SURCHARGES):
            found.append(f"Valor no válido en «{labels.get(key, key)}»")
    names = [r.activity for r in terms.activity_rates]
    if lob != "PROPERTY" and names:
        found.append("Este ramo no usa tasas por actividad")
    if len(set(names)) < len(names):
        found.append("Hay actividades repetidas")
    for r in terms.activity_rates:
        if not r.activity or not math.isfinite(r.rate) or r.rate <= 0:
            found.append(f"Tasa no válida en «{r.activity or 'actividad sin nombre'}»")
    if not terms.coverages or len(set(terms.coverages)) < len(terms.coverages):
        found.append("Indica al menos una cobertura, sin repetir")
    if other := [c for c in terms.coverages if c not in COVERAGES[lob]]:
        found.append(f"Coberturas desconocidas: {', '.join(other)}")
    if not math.isfinite(terms.deductible) or terms.deductible < 0:
        found.append("La Franquicia no puede ser negativa")
    return found
