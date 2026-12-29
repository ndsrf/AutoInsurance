"""Mock de las APIs internas de evaluación. La lógica son funciones puras reutilizables en evals."""

from typing import Any

from ..reference import CNAES, DOMAINS, INSPECTIONS, REGISTERED, find_site, site_key
from .common import make_app

app = make_app("Mock APIs de Evaluación", "Geolocalización, catastro, siniestralidad y actuarial.")

# Siniestros de los últimos 3 años por NIF.
LOSSES = {"B48330039": 1, "B46770073": 2}


def geo(address: str) -> dict[str, Any]:
    site = find_site(address)
    if site is None:
        return {"found": False}
    return {
        "found": True,
        "address": site.address,
        "flood": site.flood,
        "fire": site.fire,
        "fire_station_km": site.fire_station_km,
        "covered": site.covered,
    }


def building(address: str) -> dict[str, Any]:
    site = find_site(address)
    if site is None:
        return {"found": False}
    return {"found": True, "type": site.building, "year": site.year, "source": "Catastro (simulado)"}


def losses(nif: str) -> dict[str, Any]:
    return {"count": LOSSES.get(nif, 0), "years": 3}


def mortality(age: int, smoker: bool) -> dict[str, Any]:
    if not 18 <= age <= 85:
        return {"found": False}
    qx = 0.35 * 1.085 ** (age - 25) * (1.9 if smoker else 1)
    return {"found": True, "qx_per_mille": round(qx, 3), "table": "DEMO-2026"}


def company(nif: str) -> dict[str, Any]:
    codes = REGISTERED.get(nif, [])
    return {"found": bool(codes), "codes": [{"code": c, "label": CNAES[c].label} for c in codes]}


def activities(text: str) -> dict[str, Any]:
    low = f"{text.lower()} "
    hits = [c for c in CNAES.values() if any(w in low for w in c.words)]
    return {"found": bool(hits), "codes": [{"code": c.code, "label": c.label} for c in hits]}


def cnae(code: str) -> dict[str, Any]:
    c = CNAES.get(code)
    if c is None:
        return {"found": False}
    return {
        "found": True,
        "code": c.code,
        "label": c.label,
        "tariff_class": c.tariff_class,
        "hazards": list(c.hazards),
        "inspection_required": c.inspection_required,
    }


def exposure(name: str) -> dict[str, Any]:
    """Lo que se ve de una empresa desde fuera. Sin entrar en ningún sistema."""
    found = DOMAINS.get(name.lower().removeprefix("https://").removeprefix("www.").strip("/ "))
    return {"found": True, **found} if found else {"found": False}


def inspection(address: str) -> dict[str, Any]:
    found = INSPECTIONS.get(site_key(address) or "")
    return {"found": True, **found} if found else {"found": False}


@app.get("/company", tags=["Investigación"])
async def get_company(nif: str) -> dict[str, Any]:
    return company(nif)


@app.get("/activities", tags=["Investigación"])
async def get_activities(text: str) -> dict[str, Any]:
    return activities(text)


@app.get("/cnae", tags=["Investigación"])
async def get_cnae(code: str) -> dict[str, Any]:
    return cnae(code)


@app.get("/inspection", tags=["Investigación"])
async def get_inspection(address: str) -> dict[str, Any]:
    return inspection(address)


@app.get("/domain", tags=["Ramos configurables"])
async def get_domain(domain: str) -> dict[str, Any]:
    return exposure(domain)


@app.get("/geo", tags=["Property"])
async def get_geo(address: str) -> dict[str, Any]:
    return geo(address)


@app.get("/building", tags=["Property"])
async def get_building(address: str) -> dict[str, Any]:
    return building(address)


@app.get("/losses", tags=["Property"])
async def get_losses(nif: str) -> dict[str, Any]:
    return losses(nif)


@app.get("/actuarial/mortality", tags=["Life"])
async def get_mortality(age: int, smoker: bool = False) -> dict[str, Any]:
    return mortality(age, smoker)
