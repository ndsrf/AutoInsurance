"""Correcciones de ejemplo, para que «Aprendizaje» tenga algo que enseñar desde el primer día. Todo es ficticio (ADR 026).

Pasan por el mismo código que las de verdad: el documento se guarda cifrado y `corrections.note` anota lo corregido.
"""

import asyncio
import logging
import random
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from . import config, registry, rulebook_store
from .contracts import Cause, DocType, Evidence, Extraction, ReadFormat, Reading, Sorting, StepUse
from .corrections import note
from .db import Case, Correction, ReadingReview, Session
from .documents.reader import read_pages
from .documents.variants import cells_of, render
from .llm.schemas import read_value
from .reference import BROKERS
from .rulebook import Package, section_of
from .rules.form import fields
from .samples import property_data, two_sums
from .storage import store_document

log = logging.getLogger("aip.bootstrap")
KIND = "PROPERTY"
ANA, CARLOS, MARTA = "ana.underwriter", "carlos.qa", "marta.senior"
# Quién corrigió cada uno: hacen falta al menos dos personas.
SUMS = (ANA, CARLOS, ANA, MARTA, CARLOS, ANA, MARTA)
DATES = (ANA, ANA, CARLOS)


def _day(value: str) -> str:
    return date.fromisoformat(value).strftime("%d/%m/%Y")


def _examples() -> list[tuple[dict[str, Any], dict[str, Any], str, Cause]]:
    """Lo que lleva cada documento, lo que cambió una persona, quién fue y por qué."""
    r, out = random.Random(26), []
    for n, by in enumerate(SUMS):
        d = two_sums(r, 320_000 + n * 70_000)
        out.append((d, {"suma_asegurada": d["suma_asegurada"]}, by, Cause.MISREAD))
    for n, by in enumerate(DATES):
        right = (date.today() + timedelta(days=20 + n)).isoformat()
        written = (date.today() - timedelta(days=30 + n)).isoformat()
        cells = {"efecto": [("Entrada en vigor", _day(right)), ("Vigencia desde", _day(written))]}
        out.append((property_data(r, efecto=right, celdas=cells), {"efecto": right}, by, Cause.MISREAD))
    out.append((property_data(r, superficie=1200), {"superficie": 1350}, CARLOS, Cause.CHANGED))
    out.append((property_data(r, superficie=640), {"superficie": 700}, ANA, Cause.CHANGED))
    out.append((property_data(r, superficie=2100), {"superficie": 480}, MARTA, Cause.WRONG_DOCUMENT))
    return out


def _read(d: dict[str, Any], package: Package) -> dict[str, Evidence]:
    """Lo que entendió la IA: en una casilla con dos valores, el equivocado."""
    out = {}
    for spec in fields(KIND, package):
        rows = cells_of(spec.name, spec.type, d) if spec.name in d else []
        if rows:
            label, text = rows[-1]
            out[spec.name] = Evidence(
                value=read_value(spec, text), page=1, quote=f"{label} {text}", confidence=0.82, verified=True
            )
    return out


async def seed(s: AsyncSession, package: Package) -> None:
    """Solo si no hay ninguna corrección: los ejemplos no se mezclan con las de verdad."""
    if await s.scalar(select(Correction.id).limit(1)) or section_of(KIND) not in package.sections():
        return
    active = next(a for a in registry.AGENTS if a["agent_id"] == registry.agent_for(KIND))
    step = StepUse(
        agent_id=active["agent_id"], version="v1", provider=registry.MODEL[0], model=registry.MODEL[1],
        prompt_version=active["prompt_version"],
    )  # fmt: skip
    specs = fields(KIND, package)
    for n, (d, right, by, cause) in enumerate(_examples()):
        case_id, at = f"HIS-2026-{7100 + n}", datetime.now(UTC) - timedelta(days=3 + n)
        pdf = render("table", KIND, d, specs)
        ref = await store_document(
            case_id,
            f"solicitud_{7100 + n}.pdf",
            pdf,
            len(read_pages(pdf)),
            DocType.APPLICATION,
            Sorting(by="CODE"),
        )
        ex = Extraction(
            fields=_read(d, package), reading=Reading(format=ReadFormat.OTHER), provider=step.provider,
            model=step.model, prompt_version=step.prompt_version, steps=[step],
        )  # fmt: skip
        case = Case(
            id=case_id, kind=KIND, namespace=config.NS_PROPERTY, channel="EMAIL", broker_id=BROKERS[n % 3][0],
            title=d["tomador"], status="PENDING_SIGNATURE", route="HUMAN_REVIEW", amount=d["suma_asegurada"],
            config_version="v1", rules_version="v1", document=ref.model_dump(mode="json"),
            data={"extraction": ex.model_dump(mode="json")},
            created_at=at, updated_at=at, closed_at=at + timedelta(hours=2), seeded=True,
        )  # fmt: skip
        s.add(case)
        await s.flush()
        for row in await note(s, case, KIND, specs, {k: str(v) for k, v in right.items()}, by, cause):
            row.at = at + timedelta(hours=1)
        if cause == Cause.MISREAD:
            s.add(
                ReadingReview(
                    case_id=case_id,
                    wrong=[*right],
                    fields=len(specs),
                    reviewer=by,
                    at=at + timedelta(hours=1),
                )
            )
    await s.commit()
    log.info("Correcciones de ejemplo listas")


async def main() -> None:
    async with Session() as s:
        await seed(s, rulebook_store.package_of(await rulebook_store.active(s)))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(main())
