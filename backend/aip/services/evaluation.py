"""Mock de las APIs internas de evaluación. La lógica son funciones puras reutilizables en evals."""

from typing import Any

from ..reference import find_site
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
