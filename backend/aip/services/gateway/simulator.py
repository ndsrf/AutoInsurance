"""Simulador Demo: sustituye a brókeres, firmantes y banco."""

import random
import secrets
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ... import config
from ...contracts import Channel, Identity
from ...db import Case, Endorsement, IncomingTransfer, Policy, Renewal
from ...documents.variants import extras, prose, render, sample_pdf, with_own
from ...llm.schemas import CONTRACT, FieldSpec, specs_of
from ...reference import BLOCKED_BROKER, BROKERS
from ...rulebook import Package
from ...rules.billing import receipt_reference, split_reference
from ...samples import EXTRA_FILES, SAMPLE_FILES, SCENARIOS, Scenario
from ...temporal import connect
from ..common import Db
from .deps import check_visible, fields_now, fields_of, http, opens, rules_now, visible
from .ingest import receive_email, simulating, submit, validate_structured

router = APIRouter(prefix="/sim", tags=["Simulador"], dependencies=[Depends(simulating)])

# Correos de ejemplo, sin PDF, para escribir a partir de ellos.
EMAILS = {
    "PROPERTY": "property_auto",
    "LIFE": "life_auto",
    "CIBER": "ciber_auto",
    "CLAIM": "claim_normal",
    "ENDORSEMENT": "endorsement_auto",
}

# Escenario del que salen los datos de ejemplo de una solicitud completa.
COMPLETE = {"PROPERTY": "property_auto", "LIFE": "life_auto", "CIBER": "ciber_auto"}


# Lo que contesta el bróker de ejemplo a un campo propio de la Compañía.
EXAMPLE = {"text": "Ninguno", "number": 10, "money": 1000, "bool": False}


class Launch(BaseModel):
    scenario: str
    channel: Literal["EMAIL", "SFTP", "API_DOC", "API_JSON"] = "EMAIL"
    force_qa: bool = False


def _offered(x: Scenario, ident: Identity, package: Package) -> bool:
    """Los de un Ramo, solo si esta Compañía lo tiene."""
    return opens(ident, x.kind) and (x.line is None or x.line in package.sections())


@router.get("/scenarios")
async def scenarios(s: Db, ident: Identity = Depends(simulating)) -> list[dict[str, str]]:
    package = await rules_now(s)
    return [
        {"id": x.id, "kind": x.kind, "label": x.label, "expected": x.expected}
        for x in SCENARIOS.values()
        if _offered(x, ident, package)
    ]


@router.get("/mailbox")
async def mailbox(s: Db, ident: Identity = Depends(simulating)) -> dict[str, Any]:
    """Remitentes, adjuntos y peticiones sin contestar para escribir un correo como bróker. El envío va a `POST /ingest/email`."""
    package = await rules_now(s)
    senders = [{"address": f"produccion@{d}", "name": n} for _, n, d in [*BROKERS, BLOCKED_BROKER]]
    senders.append({"address": "ventas@desconocido.example", "name": "Remitente desconocido"})
    samples = [
        {
            "name": name,
            "scenario": scenario,
            "label": SCENARIOS[scenario].label,
            "expected": SCENARIOS[scenario].expected,
            "with": [extra for extra, (main, _) in EXTRA_FILES.items() if main == name],
        }
        for name, scenario in SAMPLE_FILES.items()
        if _offered(SCENARIOS[scenario], ident, package)
    ]
    emails = []
    for kind, scenario in EMAILS.items():
        if not _offered(SCENARIOS[scenario], ident, package):
            continue
        data = SCENARIOS[scenario].build(random.Random(secrets.randbits(64)))
        subject, body = prose(kind, with_own(kind, data, await fields_now(s, kind)))
        emails.append({"kind": kind, "subject": subject, "body": body})
    waiting = await s.scalars(
        select(Case)
        .where(Case.status.in_(("WAITING_BROKER", "OFFER_SENT")), visible(ident))
        .order_by(Case.updated_at.desc())
        .limit(20)
    )
    domains = {id_: domain for id_, _, domain in BROKERS}
    requests = []
    for c in waiting:
        if c.broker_id not in domains:
            continue
        row = {"case_id": c.id, "sender": f"produccion@{domains[c.broker_id]}"}
        if c.status == "OFFER_SENT":
            offer = c.data["offers"][-1]
            others = [q["deductible"] for q in offer["options"]]
            requests.append(
                row | {"text": offer["text"], "labels": [], "can_complete": False}
                | {"offer": offer["number"], "deductibles": others, "changes": _asks(offer)}
            )  # fmt: skip
            continue
        asked = c.data["request"]
        labels = [f.label for f in await fields_of(s, c) if f.name in asked["fields"]]
        requests.append(
            row | {"text": asked["text"], "labels": labels, "can_complete": c.kind in COMPLETE, "offer": None}
        )
    names = {s["name"] for s in samples}
    more = [extra for extra, (main, _) in EXTRA_FILES.items() if main in names]
    return {"senders": senders, "samples": samples, "extras": more, "emails": emails, "requests": requests}


def _asks(offer: dict[str, Any]) -> list[tuple[str, str]]:
    """Cambios que admiten las reglas del Ramo, escritos como los pediría un bróker."""
    can, number, out = offer.get("changeable") or {}, offer["number"], []
    if dates := can.get("dates"):
        first, last, start = (date.fromisoformat(d) for d in (*dates, offer["effective_from"]))
        other = min(start + timedelta(days=7), last)
        other = other if other != start else first
        if other != start:
            said = f"Aceptamos la oferta {number} si empieza el {other:%d/%m/%Y}."
            out.append(("Prefiere otra fecha", said))
    out += [(f"Prefiere pago {p}", f"Preferimos pago {p}.") for p in (can.get("payments") or [])[:1]]
    out += [(f"Quita {c}", f"Hay que quitar la cobertura {c}.") for c in (can.get("remove") or [])[-1:]]
    return out + [(f"Añade {c}", f"Hay que añadir la cobertura {c}.") for c in (can.get("add") or [])[:1]]


def completed(kind: str, seed: str, known: dict[str, Any], own: list[FieldSpec]) -> dict[str, Any]:
    """Lo que se sabe manda. Lo que falta sale del ejemplo; del contrato, solo a quién se asegura."""
    data = SCENARIOS[COMPLETE[kind]].build(random.Random(seed)) | known
    if "persona_asegurada" in data:
        data["persona_asegurada"] = known.get("persona_asegurada", data["tomador"])
    for f in own:
        if f.name not in CONTRACT:
            data.setdefault(f.name, f.options[0] if f.options else EXAMPLE[f.type])
    return data


@router.get("/complete/{case_id}.pdf")
async def complete(case_id: str, s: Db, ident: Identity = Depends(simulating)) -> Response:
    """La solicitud entera, como la reenviaría el bróker: lo que ya se sabe y, en lo que falta, un ejemplo."""
    case = check_visible(await s.get(Case, case_id), ident)
    if case.kind not in COMPLETE or not (case.data or {}).get("extraction"):
        raise HTTPException(404, "No hay solicitud que completar")
    known = {k: f["value"] for k, f in case.data["extraction"]["fields"].items() if f["value"] is not None}
    known = {k: int(v) if isinstance(v, float) and v.is_integer() else v for k, v in known.items()}
    own = [f for f in await fields_of(s, case) if f.name not in {x.name for x in specs_of(case.kind)}]
    data = completed(case.kind, case_id, known, own)
    return Response(render("standard", case.kind, data, own), media_type="application/pdf")


@router.get("/samples/{name}")
async def sample(name: str, s: Db) -> Response:
    """El mismo PDF que el arranque deja en `data/samples`."""
    if name not in SAMPLE_FILES and name not in EXTRA_FILES:
        raise HTTPException(404, "PDF de ejemplo desconocido")
    kind = SCENARIOS[SAMPLE_FILES[EXTRA_FILES.get(name, (name, ""))[0]]].kind
    own = await fields_now(s, kind)
    media = "image/png" if name.endswith(".png") else "application/pdf"
    return Response(sample_pdf(name, own), media_type=media)


async def _pick_premium(s: AsyncSession) -> dict[str, Any]:
    """Elige una prima pendiente que no se esté conciliando ya."""
    busy = select(Case.policy_id).where(
        Case.kind == "PREMIUM", Case.closed_at.is_(None), Case.policy_id.is_not(None)
    )
    p = await s.scalar(
        select(Policy)
        .where(Policy.premium_paid_at.is_(None), Policy.status != "REJECTED", Policy.id.not_in(busy))
        .order_by(Policy.id != "POL-2026-1004", Policy.signed_at.is_(None), Policy.created_at.desc())
        .limit(1)
    )
    if p is None:
        raise HTTPException(409, "No quedan primas pendientes: emite antes una póliza nueva")
    due = next((r for r in (p.billing or {}).get("receipts", []) if not r["paid_at"]), None)
    return {
        "referencia": receipt_reference(p.id, due["number"]) if due else p.id,
        "ordenante": p.holder_name,
        "importe": due["total"] if due else float(p.premium),
    }


async def build(s: AsyncSession, scenario_id: str) -> tuple[str, dict[str, Any]]:
    scenario = SCENARIOS.get(scenario_id)
    if scenario is None:
        raise HTTPException(404, "Escenario desconocido")
    rng = random.Random(secrets.randbits(64))
    data = scenario.build(rng)
    if scenario.kind == "ENDORSEMENT":
        # Parte del estado actual de la póliza, que cambia al firmar suplementos.
        terms = (await s.get(Policy, data["poliza"])).terms
        growth = 1.05 if scenario_id == "endorsement_auto" else 1.9
        data["suma_asegurada"] = round(terms["suma_asegurada"] * growth, -3)
        if data.get("cobertura") in terms["coberturas"]:
            data["cobertura"] = None
    if scenario.kind == "PREMIUM":
        data |= await _pick_premium(s)
        if scenario_id == "premium_mismatch":
            data["importe"] = round(data["importe"] - 150, 2)
            if data["importe"] <= 0:
                raise HTTPException(409, "La prima pendiente es demasiado baja para simular el descuadre")
        await http(
            "POST",
            f"{config.BANK_URL}/demo/incoming",
            json={
                "reference": data["referencia"],
                "amount": data["importe"],
                "status": "IN_TRANSIT" if scenario_id == "premium_in_transit" else "CONFIRMED",
            },
        )
    return scenario.kind, data


@router.post("/launch", status_code=202)
async def launch(body: Launch, s: Db) -> dict[str, Any]:
    written = getattr(SCENARIOS.get(body.scenario), "layout", None) == "email"
    if written and body.channel not in ("EMAIL", "API_JSON"):
        raise HTTPException(422, "Este caso no lleva PDF: solo se puede enviar por correo o por la API JSON")
    accompanied = getattr(SCENARIOS.get(body.scenario), "extras", ())
    if accompanied and body.channel == "API_JSON":
        raise HTTPException(422, "Este caso lleva varios documentos: no se puede enviar por la API JSON")
    package = await rules_now(s)
    if (line := getattr(SCENARIOS.get(body.scenario), "line", None)) and line not in package.sections():
        raise HTTPException(409, f"Esta Compañía no tiene el ramo {line.capitalize()}")
    kind, data = await build(s, body.scenario)
    own = await fields_now(s, kind)
    await s.close()  # devuelve la conexión: el envío abre las suyas
    broker_id, name, domain = random.choice(BROKERS)
    if body.channel == "API_JSON":
        clean = {k: v for k, v in data.items() if k in {f.name for f in own} and v is not None}
        return await submit(
            channel=Channel.API_JSON,
            broker_id=broker_id,
            kind=kind,
            structured=await validate_structured(kind, clean),
            force_qa=body.force_qa,
        )
    if written:
        subject, text = prose(kind, data)
        return await receive_email(
            sender=f"produccion@{domain}",
            message_id=secrets.token_hex(8),
            checks={"SPF": "pass", "DKIM": "pass", "DMARC": "pass"},
            force_qa=body.force_qa,
            subject=subject,
            body=text,
            new=True,
        )
    pdf = render(SCENARIOS[body.scenario].layout, kind, {**data, "broker": name}, own)
    code = secrets.token_hex(3)
    filename = f"{body.scenario}_{code}.pdf"
    files = [(filename, pdf), *extras(accompanied, {**data, "broker": name})]
    if body.channel == "SFTP":
        folder = Path(config.SFTP_DIR) / broker_id
        folder.mkdir(parents=True, exist_ok=True)
        # Se escribe con otro nombre y se renombra: el vigilante nunca lee a medias.
        if len(files) == 1:
            tmp = folder / f".{filename}.part"
            tmp.write_bytes(pdf)
            tmp.rename(folder / filename)
        else:
            tmp = folder / f".{code}.part"
            tmp.mkdir()
            for each, content in files:
                (tmp / each).write_bytes(content)
            tmp.rename(folder / f"{body.scenario}_{code}")
        return {"case_id": None, "kind": kind, "status": "QUEUED_SFTP", "filename": filename}
    if body.channel == "EMAIL":
        return await receive_email(
            sender=f"produccion@{domain}",
            message_id=secrets.token_hex(8),
            checks={"SPF": "pass", "DKIM": "pass", "DMARC": "pass"},
            files=files,
            force_qa=body.force_qa,
            new=True,
        )
    return await submit(
        channel=Channel(body.channel),
        broker_id=broker_id,
        files=files,
        force_qa=body.force_qa,
    )


@router.get("/pending")
async def pending(s: Db, ident: Identity = Depends(simulating)) -> dict[str, Any]:
    """Acciones externas que esperan: firmas y transferencias en tránsito."""
    policies = await s.scalars(
        select(Policy).where(Policy.status == "PENDING_SIGNATURE").order_by(Policy.created_at.desc())
    )
    endorsements = await s.scalars(
        select(Endorsement)
        .where(Endorsement.status == "PENDING_SIGNATURE")
        .order_by(Endorsement.created_at.desc())
    )
    renewals = await s.scalars(
        select(Renewal).where(Renewal.status == "PENDING_SIGNATURE").order_by(Renewal.created_at.desc())
    )
    transit = await s.scalars(select(IncomingTransfer).where(IncomingTransfer.status == "IN_TRANSIT"))
    return {
        "signatures": [
            *({"reference": e.id, "label": f"Suplemento de {e.policy_id}"} for e in endorsements),
            *({"reference": r.id, "label": f"Renovación de {r.policy_id}"} for r in renewals),
            *({"reference": p.id, "label": p.holder_name} for p in policies),
        ]
        if opens(ident, "ENDORSEMENT")
        else [],
        "transfers": [{"reference": t.reference, "amount": float(t.amount)} for t in transit]
        if opens(ident, "PREMIUM")
        else [],
    }


class Sign(BaseModel):
    action: Literal["SIGN", "REJECT"] = "SIGN"


@router.post("/sign/{reference}")
async def sign(reference: str, body: Sign) -> dict[str, Any]:
    return await http("POST", f"{config.PAS_URL}/demo/sign/{reference}", json=body.model_dump())


@router.post("/confirm-transfer/{reference}")
async def confirm(reference: str, s: Db) -> dict[str, Any]:
    result = await http("POST", f"{config.BANK_URL}/demo/incoming/{reference}/confirm")
    policy_id, _ = split_reference(reference)
    waiting = await s.scalars(
        select(Case).where(Case.kind == "PREMIUM", Case.closed_at.is_(None), Case.policy_id == policy_id)
    )
    for case in waiting:
        client = await connect(case.namespace)
        await client.get_workflow_handle(case.id).signal("bank_movement")
    return result


@router.post("/lose-next-bank-response")
async def lose_response() -> dict[str, Any]:
    return await http("POST", f"{config.BANK_URL}/demo/lose-next-response")
