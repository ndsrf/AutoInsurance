"""CLI para probar la plataforma como lo haría una persona, o un agente de IA.

Usa solo las APIs públicas. Escribe JSON en la salida estándar y los errores en JSON
en la salida de error. Códigos de salida: 0 correcto, 1 la plataforma rechazó la
operación o el resultado no es el esperado, 2 uso incorrecto.
"""

import argparse
import asyncio
import json
import re
import sys
import uuid
from pathlib import Path
from typing import Any

import httpx
from client import (
    READER,
    ApiError,
    api,
    broker_request,
    case,
    complete_application,
    decide,
    launch,
    ok,
    poll,
    reply,
    send_email,
    wait,
)

PORTAL = "http://localhost:3000"
# Estados en los que el expediente ya no avanza sin una persona o un tercero.
SETTLED = (
    "PENDING_REVIEW", "PENDING_SIGNATURE", "REJECTED", "PAID", "SIU", "PREMIUM_PAID", "IN_TRANSIT",
    "BLOCKED", "PAYMENT_BLOCKED", "WAITING_BROKER", "OFFER_SENT", "OFFER_DECLINED", "OFFER_EXPIRED",
    "NOT_RENEWED",
)  # fmt: skip
KINDS = ("PROPERTY", "LIFE", "ENDORSEMENT", "CLAIM", "PREMIUM")
PROFILES = [
    "underwriter",
    "senior_underwriter",
    "claims_handler",
    "senior_claims",
    "finance",
    "senior_finance",
    "ai_governance",
    "superuser",
]
ACTIONS = {
    "aprobar": "APPROVE",
    "rechazar": "REJECT",
    "pedir-informacion": "REQUEST_INFO",
    "derivar-siu": "SEND_TO_SIU",
}
PROPOSALS = {"RENEW": "renovar", "CHANGE": "cambiar condiciones", "LAPSE": "no renovar"}
REVIEWER = {
    "UNDERWRITING": "ana.underwriter",
    "CLAIMS": "laura.claims",
    "FINANCE": "david.finance1",
}
# Sénior con autorización en cada ramo.
OWNER = {"PROPERTY": "carlos.qa", "LIFE": "lucia.vida"}
SCREEN = {
    "CLAIM": "/operations",
    "PAYOUT": "/operations?tab=payouts",
    "PREMIUM": "/operations?tab=premiums",
}


class Mismatch(Exception):
    """El flujo terminó, pero no como debía."""

    def __init__(self, evidence: Any) -> None:
        super().__init__("El resultado no es el esperado")
        self.evidence = evidence


def evidence(c: dict[str, Any]) -> dict[str, Any]:
    """Lo que una persona vería en el portal, en una estructura estable."""
    d = c["data"]
    decision, review, extraction = (
        d.get("decision") or {},
        d.get("review"),
        d.get("extraction") or {},
    )
    payout = payout_of(c["id"]) if c["kind"] == "CLAIM" else None
    return {
        "id": c["id"],
        "tipo": c["kind"],
        "titulo": c["title"],
        "estado": c["status"],
        "ruta": c["route"],
        "version_workflow": c["workflow_version"],
        "responsable": c["assigned_to"],
        "decidido_por_reglas": [
            {
                "reglas": r["rules"],
                "version": r["version"],
                "responsable": (r["responsible"] or {}).get("sub"),
            }
            for r in (d.get("automatic") or {}).get("rules", [])
        ],
        "motivos": decision.get("reasons", []),
        "canal": c["channel"],
        "broker": c["broker_id"],
        "referencia_del_broker": c["broker_reference"],
        "importe": c["amount"],
        "prima": c["premium"],
        "poliza": c["policy_id"],
        "version_reglas": c["rules_version"],
        "fraude": (d.get("fraud") or {}).get("level"),
        "pago": {"id": payout["id"], "estado": payout["status"]} if payout else None,
        "firmas": {
            "requeridas": review["required"],
            "de": [a["sub"] for a in review["approvals"]],
        }
        if review
        else None,
        "investigacion": researched((d.get("enrichment") or {}).get("research")),
        "encaje": {k: f["terms"] for k, f in fits(d).items()},
        "faltan": missing(c),
        "peticion": {
            "datos": d["request"]["fields"],
            "automatica": d["request"]["automatic"],
            "hasta": d["request"]["due_at"],
            "texto": d["request"]["text"],
        }
        if d.get("request")
        else None,
        "ofertas": [
            {
                "numero": o["number"],
                "estado": o["status"],
                "prima": o["premium"],
                "franquicia": o["deductible"],
                "empieza": o["effective_from"],
                "vence": o.get("effective_to"),
                "coberturas": o["coverages"],
                "pago": (o.get("billing") or {}).get("frequency"),
                "total_a_pagar": (o.get("billing") or {}).get("total"),
                "recibos": {r["due"]: r["total"] for r in (o.get("billing") or {}).get("receipts", [])},
                "otras_franquicias": {f"{q['deductible']:g}": q["premium"] for q in o["options"]},
                "hasta": o["valid_until"],
                "puede_cambiar": o.get("changeable"),
                "contesta": {
                    k: o["answer"].get(k) for k in ("intent", "quote", "deductible", "changes", "points")
                }
                if o["answer"]
                else None,
            }
            for o in d.get("offers", [])
        ],
        "respuestas": [r["document"]["filename"] for r in d.get("replies", []) if not r.get("attachment")],
        "documentos": documents(c),
        "sin_coincidir": {
            k: {
                "teniamos": extraction["fields"][k]["value"],
                "dice_el_broker": f["value"],
            }
            for k, f in (extraction.get("conflicts") or {}).items()
        },
        "campos": {
            k: {
                "valor": f["value"],
                "confianza": f["confidence"],
                "pagina": f["page"],
                "cita": f["quote"],
                **({"documento": f["source"]} if f.get("source") else {}),
            }
            for k, f in extraction.get("fields", {}).items()
        },
        "lectura": {"formato": (extraction.get("reading") or {}).get("format"), "pasos": steps(extraction)},
        "eventos": [f"{e['event']} ({e['actor']})" for e in c["audit"]],
        "portal": PORTAL + SCREEN.get(c["kind"], "/underwriting"),
    }


def fits(d: dict[str, Any]) -> dict[str, Any]:
    """Con qué palabras de las reglas encaja cada texto, según la IA. Un campo sin respuesta sale como null."""
    return d.get("fits") or (d.get("enrichment") or {}).get("fits") or {}


def sorted_by(document: dict[str, Any]) -> dict[str, Any]:
    """Quién dijo qué es un documento y, si no se dio por bueno, por qué."""
    if not (s := document.get("sorting")):
        return {}
    return {
        "clasificado_por": {"CODE": "código", "AI": "IA", "RESERVE": "reserva", "NOBODY": "nadie"}[s["by"]],
        "clasificacion": {
            "motivo": s["why"],
            "duda": s["doubt"],
            "parecia": s["proposed_kind"] or s["proposed"],
            "confianza": s["confidence"],
            "version": (s["step"] or {}).get("version"),
        },
    }


def documents(c: dict[str, Any]) -> list[dict[str, Any]]:
    """Todos los del expediente, en el orden al que apunta `documento` en cada campo."""
    first = (
        [
            {
                "documento": 0,
                "fichero": c["document"]["filename"],
                "tipo": "SOLICITUD",
                **sorted_by(c["document"]),
            }
        ]
        if c["document"]
        else []
    )
    return first + [
        {
            "documento": n,
            "fichero": r["document"]["filename"],
            "tipo": r["document"].get("type"),
            "llego_como": "adjunto" if r.get("attachment") else "respuesta",
            "aporta": r.get("fields", []),
            **({"sin_leer": r["problem"]} if r.get("problem") else {}),
            **sorted_by(r["document"]),
        }
        for n, r in enumerate(c["data"].get("replies", []), 1)
    ]


def missing(c: dict[str, Any]) -> dict[str, dict[str, str]] | None:
    """Datos que faltan: los que no están y los que quizá están sin entender."""
    gaps = (c["data"].get("review") or {}).get("gaps")
    if not gaps or c["status"] not in ("PENDING_REVIEW", "WAITING_BROKER"):
        return None
    fields = c["data"]["extraction"]["fields"]
    names = {"no_estan": gaps["ask"], "mirar_en_el_documento": gaps["look"]}
    return {k: {n: (fields.get(n) or {}).get("note") or "" for n in v} for k, v in names.items()}


def researched(research: dict[str, Any] | None) -> dict[str, Any] | None:
    """Qué consultó el agente cuando la tarifa no reconoce la actividad."""
    if not research:
        return None
    return {
        "final": research["end"],
        "consultas": [
            {
                "consulta": " ".join(filter(None, (s["tool"], s["argument"]))),
                "motivo": s["why"],
                "resultado": s["refused"] or s["result"],
            }
            for s in research["steps"]
        ],
    }


def steps(extraction: dict[str, Any]) -> dict[str, str]:
    """Con qué versión de IA se hizo cada paso de la lectura."""
    names = {"ingestion-agent": "ingesta", "verification-agent": "comprobacion"}
    return {
        names.get(s["agent_id"], "interpretacion"): f"{s['agent_id']} {s['version']} ({s['model']})"
        for s in extraction.get("steps", [])
    }


def reviewer(c: dict[str, Any]) -> str:
    """Su Responsable, porque nadie más puede. En las colas sin reparto, quien llegue al importe con menos límite."""
    if c["assigned_to"]:
        return c["assigned_to"]
    queue = c["queue"] or (c["data"].get("review") or {}).get("queue") or ""
    by_kind = {"CLAIM": "CLAIMS", "PAYOUT": "FINANCE", "PREMIUM": "FINANCE"}.get(c["kind"], "UNDERWRITING")
    queue = queue or by_kind
    default = REVIEWER[queue]
    if queue not in ("CLAIMS", "FINANCE"):
        return default
    review = c["data"].get("review") or {}
    needed, signed = (
        review.get("amount") or 0,
        {a["sub"] for a in review.get("approvals", [])},
    )
    limits = {
        m["username"]: m["limits"].get(c["kind"], 0)
        for m in ok(api("admin.arch", "GET", "/team"))["members"]
        if m["username"] not in signed
    }
    able = [u for u, limit in limits.items() if 0 < limit >= needed]
    return min(able, key=lambda u: limits[u], default=default)


def payout_of(claim_id: str) -> dict[str, Any] | None:
    r = api(READER, "GET", f"/cases/payout-{claim_id}")
    return None if r.status_code == 404 else ok(r)


def settle(case_id: str, args: argparse.Namespace) -> dict[str, Any]:
    if args.no_esperar:
        return {"id": case_id, "estado": "RECEIVED"}

    def stopped() -> bool:
        c = case(case_id)
        if c["status"] == "PAYMENT_PENDING":
            return (payout_of(case_id) or {}).get("status") == "PENDING_REVIEW"
        return c["status"] in SETTLED

    poll(stopped, f"{case_id} sigue en curso", args.espera)
    return evidence(case(case_id))


def cmd_escenarios(args: argparse.Namespace) -> Any:
    return ok(api(READER, "GET", "/sim/scenarios"))


def cmd_lanzar(args: argparse.Namespace) -> Any:
    return settle(launch(args.escenario, args.canal, force_qa=args.qa), args)


def cmd_remitentes(args: argparse.Namespace) -> Any:
    return ok(api(READER, "GET", "/sim/mailbox"))


def cmd_correo(args: argparse.Namespace) -> Any:
    subject, body = args.asunto, args.texto
    if args.ejemplo:
        found = ok(api(READER, "GET", "/sim/mailbox"))["emails"]
        mail = next(e for e in found if e["kind"] == args.ejemplo)
        subject, body = subject or mail["subject"], mail["body"]
    r = send_email(
        args.de,
        args.message_id or uuid.uuid4().hex,
        [(Path(p).name, Path(p).read_bytes()) for p in args.pdf],
        "fail" if args.suplantado else "pass",
        subject,
        body,
    )
    sent = ok(r)
    if sent["case_id"]:
        return settle(sent["case_id"], args)
    return {"correo": sent["mail_id"], "estado": "SIN_ASIGNAR", "motivo": sent["reason"]}


def cmd_correos(args: argparse.Namespace) -> Any:
    """Los que no se sabe a qué expediente pertenecen."""
    path = "/mails?status=resolved" if args.resueltos else "/mails"
    return [
        {
            "correo": m["id"],
            "broker": m["broker_id"],
            "motivo": m["reason"],
            "posibles": {c["id"]: c["awaiting"] for c in m["candidates"]},
            "expediente": m["case_id"],
        }
        for m in ok(api(args.como, "GET", path))
    ]


def part(text: str) -> dict[str, Any]:
    """«LIFE=0,2» abre un expediente con esos documentos; «SOL-2026-8800=1» los une a uno abierto."""
    target, _, numbers = text.partition("=")
    if not re.fullmatch(r"\d+(,\d+)*", numbers):
        raise ApiError(422, f"«{text}» no se entiende: escribe LIFE=0,2 o SOL-2026-8800=1")
    files = [int(n) for n in numbers.split(",")]
    return {"files": files, "case_id" if "-" in target else "kind": target}


def proposal(mail: dict[str, Any]) -> list[dict[str, Any]]:
    """El reparto que propone el código, solo con los documentos que ve esa persona."""
    left = [f for f in mail["files"] if not f["case_id"] and f["part"] is not None]
    parts = [[f for f in left if f["part"] == n] for n in sorted({f["part"] for f in left})]
    return [{"files": [f["number"] for f in files], "kind": files[0]["kind"]} for files in parts]


def cmd_ver_correo(args: argparse.Namespace) -> Any:
    m = ok(api(args.como, "GET", f"/mails/{args.correo}"))
    return {
        "correo": m["id"],
        "motivo": m["reason"],
        "texto": m["text"],
        "documentos": [
            {
                "documento": f["number"],
                "fichero": f["filename"],
                "tipo": f["type"],
                "solicitud_propuesta": f["part"],
                "tramite": f["kind"],
                "expediente": f["case_id"],
                **sorted_by(f),
            }
            for f in m["files"]
        ],
        "documentos_de_otra_area": m["hidden_files"],
    }


def cmd_asignar_correo(args: argparse.Namespace) -> Any:
    path = f"/mails/{args.correo}"
    if args.descartar:
        r = ok(api(args.como, "POST", f"{path}/discard", json={"reason": args.descartar}))
        return {"correo": r["id"], "estado": "DESCARTADO"}
    if args.nuevo:
        return settle(ok(api(args.como, "POST", f"{path}/open", json={"kind": args.nuevo}))["case_id"], args)
    if args.repartir is not None:
        parts = [part(p) for p in args.repartir] or proposal(ok(api(args.como, "GET", path)))
        cases = ok(api(args.como, "POST", f"{path}/split", json={"parts": parts}))["cases"]
        return [settle(c["case_id"], args) for c in cases]
    seen = len(case(args.a)["audit"])
    ok(api(args.como, "POST", f"{path}/assign", json={"case_id": args.a}))
    poll(lambda: heard(case(args.a), seen), "lectura del correo", 60)
    return evidence(case(args.a))


def cmd_responder(args: argparse.Namespace) -> Any:
    """Contesta a una petición o a una oferta como el bróker y espera a que se una al expediente."""
    who = args.de or broker_request(args.expediente)["sender"]
    files = [(Path(p).name, Path(p).read_bytes()) for p in args.pdf or []]
    if args.completa:
        files = [("solicitud_completa.pdf", complete_application(args.expediente))]
    seen = len(case(args.expediente)["audit"])
    ok(reply(args.expediente, args.texto, files, who))
    poll(lambda: heard(case(args.expediente), seen), "lectura de la respuesta", 60)
    return evidence(case(args.expediente))


def heard(c: dict[str, Any], seen: int) -> bool:
    """La respuesta ya está leída. Si era sobre una oferta, además se sabe en qué acaba."""
    events = {e["event"] for e in c["audit"][seen:]}
    return "BROKER_REPLIED" in events or ("OFFER_ANSWERED" in events and settled(c, seen))


ANSWERED = {
    "OFFER_SENT", "ESCALATED_TO_HUMAN", "POLICY_SENT_TO_PAS", "OFFER_DECLINED", "APPLICATION_REJECTED",
    "RENEWAL_SENT_TO_PAS",
}  # fmt: skip


def followed(c: dict[str, Any], seen: int) -> bool:
    """Hay un paso posterior a la respuesta. En revisión no basta el estado: ya era ese antes de contestar."""
    return bool(ANSWERED & {e["event"] for e in c["audit"][seen:]})


def settled(c: dict[str, Any], seen: int) -> bool:
    """Lo que ha contestado el bróker ya tiene consecuencia."""
    return followed(c, seen) or c["status"] == "PENDING_REVIEW"


RECORDED = {"aceptada": "ACCEPTED", "rechazada": "DECLINED", "retirar": "WITHDRAWN"}


def cmd_oferta(args: argparse.Namespace) -> Any:
    """Registra lo que el bróker ha contestado por teléfono a la última oferta, o la retira."""
    before = case(args.expediente)
    if not (sent := before["data"].get("offers")):
        raise ApiError(409, "Ese expediente no tiene ninguna oferta")
    body = {"offer": sent[-1]["number"], "answer": RECORDED[args.respuesta], "justification": args.motivo}
    seen = len(before["audit"])
    ok(api(args.como or reviewer(before), "POST", f"/cases/{args.expediente}/offer", json=body))
    poll(lambda: followed(c := case(args.expediente), seen) and c["status"] in SETTLED, "respuesta", 30)
    return evidence(case(args.expediente))


def cmd_ver(args: argparse.Namespace) -> Any:
    return evidence(case(args.expediente))


def cmd_preguntar(args: argparse.Namespace) -> Any:
    who = args.como or READER
    path = f"/cases/{args.expediente}/questions"
    found = ok(api(who, "POST", path, json={"text": args.pregunta}, timeout=300))
    return {
        "pregunta": found["question"],
        "resultado": found["outcome"],
        "aviso": found["message"] or None,
        "respuesta": [
            {"frase": x["text"], "citas": [{"fuente": q["title"], "cita": q["quote"]} for q in x["quotes"]]}
            for x in found["statements"]
        ],
        "frases_retiradas": found["dropped"],
        "sin_leer": found["unread"],
        "modelo": found["step"]["model"],
        "ia_simulada": found["simulated"],
    }


def cmd_traza(args: argparse.Namespace) -> Any:
    """Sin número de llamada, las lista; con él, lo enviado al modelo y lo que contestó."""
    if args.llamada is None:
        calls = case(args.expediente)["llm_calls"]
        return [{k: c[k] for k in ("id", "at", "provider", "model", "error", "trace_sha256")} for c in calls]
    if args.repetir:
        return ok(api(args.como, "POST", f"/cases/{args.expediente}/llm/{args.llamada}/repeat"))
    return ok(api(args.como, "GET", f"/cases/{args.expediente}/llm/{args.llamada}"))


def cmd_auditoria(args: argparse.Namespace) -> Any:
    """Recalcula la cadena de hashes de la auditoría."""
    return ok(api("admin.arch", "GET", "/governance/audit/verify"))


def cmd_alertas(args: argparse.Namespace) -> Any:
    if args.evaluar:
        ok(api("admin.arch", "POST", "/alerts/evaluate"))
    if args.visto:
        ok(api(args.como, "POST", f"/alerts/{args.visto}/ack"))
    return ok(api(args.como, "GET", "/alerts"))


MODES = {"AUTOMATIC": "automatico", "MANUAL": "persona", "EXTERNAL": "tercero"}


def cmd_historial(args: argparse.Namespace) -> Any:
    kind = "policies" if args.referencia.startswith("POL-") else "cases"
    h = ok(api(args.como, "GET", f"/{kind}/{args.referencia}/history"))
    return {
        "referencia": args.referencia,
        "recuento": {MODES[m]: n for m, n in h["counts"].items()},
        "expedientes_ocultos_a_tu_rol": h["hidden_cases"],
        "pasos": [
            {
                "fecha": s["at"],
                "evento": s["event"],
                "modo": MODES[s["mode"]],
                "quien": s["actor"],
                "tras_decision_de": s["after"],
                "expediente": s["case_id"],
                "referencia": s["reference"],
                "detalle": s["detail"],
            }
            for s in h["steps"]
        ],
    }


def cmd_leer(args: argparse.Namespace) -> Any:
    path = Path(args.pdf)
    form = {"kind": args.tipo} if args.tipo else {}
    r = ok(
        api(
            READER,
            "POST",
            "/readings/preview",
            data=form,
            files={"file": (path.name, path.read_bytes())},
        )
    )
    ex = r["extraction"]
    return {
        "tipo": r["kind"],
        "formato": ex["reading"]["format"],
        "diferencias": ex["reading"]["differences"],
        "paginas_ocr": ex["reading"]["ocr_pages"],
        "paginas_sin_leer": ex["reading"]["unread_pages"],
        "leido_con": "código" if ex["provider"] == "none" else ex["model"],
        "pasos": steps(ex),
        "necesita_persona": r["needs_person"],
        "campos": {
            k: {
                "valor": f["value"],
                "confianza": f["confidence"],
                "pagina": f["page"],
                "cita": f["quote"],
            }
            for k, f in ex["fields"].items()
        },
    }


def cmd_lecturas(args: argparse.Namespace) -> Any:
    rows = ok(api(READER, "GET", "/readings"))
    return {
        "por_formato": ok(api(READER, "GET", "/readings/summary")),
        "por_revisar": [
            {
                "id": r["id"],
                "formato": r["reading"]["format"],
                "broker": r["broker_id"],
                "dudosos": r["doubts"],
            }
            for r in rows
            if not r["review"]
        ],
    }


def cmd_revisar_lectura(args: argparse.Namespace) -> Any:
    who = args.como or reviewer(case(args.expediente))
    wrong = {name: value for name, _, value in (f.partition("=") for f in args.mal)}
    return ok(api(who, "POST", f"/readings/{args.expediente}/review", json={"wrong": wrong}))


def cmd_versiones(args: argparse.Namespace) -> Any:
    return [
        {
            "version": v["version"],
            "cambio": v["change"],
            "actual": v["current"],
            "expedientes_abiertos": v["open_cases"],
        }
        for v in ok(api(READER, "GET", "/workflows/versions"))
    ]


def cmd_cola(args: argparse.Namespace) -> Any:
    rows = ok(api(READER, "GET", "/cases?status=PENDING_REVIEW&limit=500"))
    return [
        {
            "id": c["id"],
            "cola": c["queue"],
            "responsable": c["assigned_to"],
            "titulo": c["title"],
            "motivo": (c["reasons"] or [""])[0],
        }
        for c in rows
    ]


def cmd_decidir(args: argparse.Namespace) -> Any:
    before = case(args.expediente)
    who = args.como or reviewer(before)
    body = {
        "justification": args.motivo,
        "adjusted_premium": args.prima,
        "fields": args.datos,
    }
    seen = len(before["audit"])
    ack = ok(decide(who, args.expediente, ACTIONS[args.accion], **body))
    complete = (
        args.accion == "rechazar" or args.accion == "derivar-siu" or ack["approvals"] >= ack["required"]
    )
    if args.accion == "pedir-informacion":
        poll(
            lambda: any(e["event"] == "INFO_REQUESTED" for e in case(args.expediente)["audit"][seen:]),
            "petición",
            30,
        )
    elif complete:
        moving = ("PENDING_REVIEW", "WAITING_BROKER", "PROCESSING")
        poll(lambda: case(args.expediente)["status"] not in moving, "decisión", 30)
    return evidence(case(args.expediente))


def cmd_reasignar(args: argparse.Namespace) -> Any:
    body = {"to": args.a, "reason": args.motivo}
    ok(api(args.como, "POST", f"/cases/{args.expediente}/assignee", json=body))
    return evidence(case(args.expediente))


def cmd_equipo(args: argparse.Namespace) -> Any:
    """Quién puede decidir qué, hasta qué suma y cuánto lleva encima."""
    path = f"/team/{args.persona}"
    if args.operacion == "limite":
        body = {"limit": args.importe, "reason": args.motivo}
        ok(
            api(
                args.como or "admin.arch",
                "PUT",
                f"{path}/limits/{args.area}",
                json=body,
            )
        )
    elif args.operacion == "disponible":
        body = {"available": args.valor == "si"}
        ok(api(args.como or args.persona, "PUT", f"{path}/availability", json=body))
    team = ok(api("admin.arch", "GET", "/team"))
    return {
        "sin_asignar": team["unassigned"],
        "personas": [
            {
                "usuario": m["username"],
                "nombre": m["name"],
                "limites": m["limits"],
            }
            | (
                {
                    "senior": m["senior"],
                    "disponible": m["available"],
                    "carga": m["load"],
                    "expedientes": m["open_cases"],
                }
                if set(m["limits"]) - {"CLAIM", "PAYOUT", "PREMIUM"}  # el reparto es solo de suscripción
                else {}
            )
            for m in team["members"]
        ],
    }


SUMMARIES = {"suscripcion": "UNDERWRITING", "siniestros": "CLAIMS", "finanzas": "FINANCE"}


def cmd_resumen(args: argparse.Namespace) -> Any:
    """Lo mismo que «Resumen del área», sin los días en los que no pasó nada."""
    path = f"/dashboard?area={SUMMARIES[args.area]}&days={args.dias}"
    found = ok(api(args.como or READER, "GET", path))
    found["daily"] = [d for d in found["daily"] if d["received"] or d["automatic"] or d["people"]]
    return found


def cmd_renovaciones(args: argparse.Namespace) -> Any:
    """Las pólizas que vencen pronto, con lo que se propone para cada una."""
    out: dict[str, Any] = {}
    if args.buscar:
        out["abiertas"] = ok(api(args.como or REVIEWER["UNDERWRITING"], "POST", "/renewals/scan"))["opened"]
        for case_id in out["abiertas"]:
            settle(case_id, args)
    found = ok(api(args.como or READER, "GET", "/renewals"))
    out["se_buscan_con_dias"] = found["search_days"]
    out["renovaciones"] = [renewal_view(r) for r in found["renewals"]]
    return out


def renewal_view(r: dict[str, Any]) -> dict[str, Any]:
    now, p = r["case"] or {}, r["proposal"] or {}
    return {
        "poliza": r["policy_id"],
        "tomador": r["holder_name"],
        "vence": r["effective_to"],
        "ultimo_dia_para_no_renovar": r["notice_limit"],
        "expediente": now.get("id"),
        "estado": now.get("status", "SIN_REVISAR"),
        "propuesta": PROPOSALS.get(p.get("outcome", "")),
        "siniestros": p.get("claims"),
        "prima": {"actual": p["premium_before"], "propuesta": p["premium"]} if p else None,
        "franquicia": {"actual": p["deductible_before"], "propuesta": p["deductible"]} if p else None,
        "motivos": now.get("reasons", []),
    }


def cmd_usuarios(args: argparse.Namespace) -> Any:
    """Quién puede entrar y con qué perfil. Los límites se fijan con `equipo limite`."""
    if args.operacion == "crear":
        body = {"username": args.usuario, "name": args.nombre, "title": args.puesto, "profile": args.perfil}
        return ok(api(args.como, "POST", "/users", json=body))
    if args.operacion == "borrar":
        return ok(api(args.como, "DELETE", f"/users/{args.usuario}"))
    if args.operacion == "recuperar":
        return ok(api(args.como, "POST", f"/users/{args.usuario}/restore"))
    users = ok(api(args.como, "GET", "/users"))
    if args.operacion == "editar":
        now = next((u for u in users if u["username"] == args.usuario), None)
        if now is None:
            raise ApiError(404, "Usuario desconocido")
        body = {
            "name": args.nombre or now["name"],
            "title": args.puesto or now["title"],
            "profile": args.perfil or now["profile"],
        }
        return ok(api(args.como, "PUT", f"/users/{args.usuario}", json=body))
    return [
        {
            "usuario": u["username"],
            "nombre": u["name"],
            "puesto": u["title"],
            "perfil": u["profile"],
            "expedientes": u["open_cases"],
            "sin_limites": u["without_limits"],
            "borrado": u["deleted_at"],
        }
        for u in users
    ]


def cmd_corregir(args: argparse.Namespace) -> Any:
    before = case(args.expediente)
    who = args.como or reviewer(before)
    fields = dict(f.split("=", 1) for f in args.campo)
    seen = len(before["audit"])
    ok(
        api(
            who,
            "POST",
            f"/cases/{args.expediente}/corrections",
            json={"fields": fields} | ({"cause": CAUSES[args.motivo]} if args.motivo else {}),
        )
    )

    def recalculated() -> bool:
        return any(e["event"] == "FIELDS_CORRECTED" for e in case(args.expediente)["audit"][seen:])

    poll(recalculated, "recálculo", 30)
    return evidence(case(args.expediente))


CAUSES = {"leyo-mal": "MISREAD", "ha-cambiado": "CHANGED", "otro-documento": "WRONG_DOCUMENT"}
LEARNING_STEPS = {
    "proponer": "pide el cambio a la IA y lo guarda como borrador",
    "evaluar": "examina el borrador con documentos que la IA no ha visto y con el Golden Dataset",
    "aprobar": "lo pone en vigor; tiene que ser otra persona",
    "quitar": "prepara un borrador sin ese cambio",
    "descartar": "no es un fallo de la IA, o no compensa",
    "motivo": "dice por qué se hizo una corrección",
}


def learning_view(g: dict[str, Any]) -> dict[str, Any]:
    out = {
        "fallo": g["id"],
        "titulo": g["title"],
        "dato": f"{g['kind']} · {g['label']}",
        "estado": g["status"],
        "correcciones": len(g["corrections"]),
        "personas": len({c["by"] for c in g["corrections"]}),
        "falta": g["missing"],
        "cambio": {"donde": g["change"]["part"], "que": g["change"]["texts"], "por_que": g["change"]["why"]}
        if g["change"]
        else None,
        "problema": g["problem"],
    }
    if d := g["draft"]:
        out["borrador"] = {k: d[k] for k in ("where", "version", "status", "blocker")}
        if d["exam"]:
            out["examen"] = {
                "superado": d["exam"]["passed"],
                "documentos_que_no_habia_visto": d["exam"]["cases"],
                "aciertos_antes": d["exam"]["before"],
                "aciertos_despues": d["exam"]["after"],
                "por_que_no": d["exam"]["why"],
            }
    if g["effect"]:
        out["efecto"] = {"resultado": g["effect"], "antes": g["before"], "desde_el_cambio": g["after"]}
    return {k: v for k, v in out.items() if v is not None}


def cmd_aprendizaje(args: argparse.Namespace) -> Any:
    def overview(who: str = READER) -> dict[str, Any]:
        return ok(api(who, "GET", "/learning"))

    if args.operacion is None:
        found = overview()
        return {
            "fallos": [learning_view(g) for g in found["groups"]],
            "sin_agrupar": [
                {k: c.get(k) for k in ("id", "case_id", "label", "cause", "obstacle", "teaches")}
                for c in found["ungrouped"]
            ],
        }
    who = args.como or OWNER["PROPERTY"]
    if args.operacion == "agrupar":
        return [learning_view(g) for g in ok(api(who, "POST", "/learning/groups"))["groups"]]
    if args.operacion == "motivo":
        body = {"cause": CAUSES[args.motivo]}
        return ok(api(who, "POST", f"/learning/corrections/{args.numero}/cause", json=body))
    path = f"/learning/groups/{args.numero}"
    if args.operacion == "proponer":
        body = {"place": "agents"} if args.en_el_prompt else {}
        return learning_view(ok(api(who, "POST", f"{path}/propose", json=body)))
    if args.operacion == "quitar":
        return ok(api(who, "POST", f"{path}/revert"))
    if args.operacion == "descartar":
        return learning_view(ok(api(who, "POST", f"{path}/dismiss", json={"reason": args.motivo})))

    def group() -> dict[str, Any]:
        found = next((g for g in overview()["groups"] if g["id"] == args.numero), None)
        if found is None:
            raise ApiError(404, "Ese fallo no existe")
        return found

    draft, agent = group()["draft"], group()["agent_id"]
    if draft is None:
        raise ApiError(409, "Todavía no hay ninguna propuesta")
    in_rules, version = draft["where"] == "rules", draft["version"]
    where = f"/rules/versions/{version}" if in_rules else f"/governance/agents/{agent}/versions/{version}"
    if args.operacion == "evaluar":
        ok(api(args.como or (OWNER["PROPERTY"] if in_rules else "admin.arch"), "POST", f"{where}/evaluate"))
    elif in_rules:
        rules_approve(version, args.como, None)
    else:
        ok(api(args.como or "nuria.gov", "POST", f"{where}/promote"))
    return learning_view(group())


def cmd_pendiente(args: argparse.Namespace) -> Any:
    return ok(api(READER, "GET", "/sim/pending"))


def cmd_firmar(args: argparse.Namespace) -> Any:
    action = "REJECT" if args.rechazar else "SIGN"
    return ok(api(READER, "POST", f"/sim/sign/{args.referencia}", json={"action": action}))


def cmd_banco(args: argparse.Namespace) -> Any:
    if args.operacion == "perder-respuesta":
        return ok(api(READER, "POST", "/sim/lose-next-bank-response"))
    return ok(api(READER, "POST", f"/sim/confirm-transfer/{args.referencia}"))


def cmd_agente(args: argparse.Namespace) -> Any:
    if args.agente:
        body = {"engaged": args.operacion == "pausar"}
        who = "admin.arch" if body["engaged"] else "nuria.gov"  # 4 ojos: reactiva otra persona
        ok(api(who, "PUT", f"/governance/kill-switches/{args.agente}", json=body))
    return ok(api("admin.arch", "GET", "/governance/kill-switches"))


def cmd_modelos(args: argparse.Namespace) -> Any:
    """Qué modelo usa cada agente, y el modo de pruebas de la demo."""
    who, path = "admin.arch", "/governance/agents"
    agents = {a["agent_id"]: a for a in ok(api(who, "GET", path)) if a["step"]}
    asked = getattr(args, "agente", None) or "todos"
    if asked != "todos" and asked not in agents:
        raise ApiError(422, f"Agente desconocido. Los que usan IA son: {', '.join(agents)}")
    chosen = list(agents) if asked == "todos" else [asked]
    if args.operacion in ("probar", "evaluar"):
        # «ollama/qwen3.5:4b» es local; un nombre solo, simulado.
        local = args.modelo.startswith("ollama/")
        body = {
            "provider": "ollama" if local else "mock",
            "model": args.modelo.removeprefix("ollama/") if local else args.modelo,
        }
    if args.operacion == "evaluar":
        return {a: model_exam(who, f"{path}/{a}", agents[a], body) for a in chosen}
    if args.operacion == "probar":
        for a in chosen:
            ok(api(who, "POST", f"{path}/{a}/trial", json=body))
    if args.operacion == "parar":
        for a in chosen:
            if any(v["status"] == "trial" for v in agents[a]["versions"]):
                ok(api(who, "DELETE", f"{path}/{a}/trial"))
    trials = {
        t["agent_id"]: f"{t['provider']}/{t['model']}" for t in ok(api(who, "GET", "/governance/trials"))
    }
    runtime = ok(api(who, "GET", "/governance/runtime"))
    return {
        "modo_de_pruebas": runtime["playground"],
        "simulados": runtime["providers"]["mock"]["models"],
        "ollama": list(runtime["providers"]["ollama"]["models"])
        if runtime["providers"]["ollama"]["available"]
        else "no responde: arráncalo con make ollama",
        "agentes": {
            a: {
                "activo": next(
                    f"{v['provider']}/{v['model']}" for v in x["versions"] if v["status"] == "active"
                ),
                "en_pruebas": trials.get(a),
            }
            for a, x in agents.items()
        },
    }


def model_exam(who: str, path: str, agent: dict[str, Any], body: dict[str, str]) -> dict[str, Any]:
    """Un borrador con ese modelo y lo que saca en los Golden Datasets."""
    active = next(v for v in agent["versions"] if v["status"] == "active")
    same = {k: active[k] for k in ("thresholds", "prompt_template")}
    draft = ok(api(who, "POST", f"{path}/drafts", json=same | body | {"notes": "Examen desde el CLI"}))
    e = ok(api(who, "POST", f"{path}/versions/{draft['version']}/evaluate"))["evaluation"]
    return {
        "version": draft["version"],
        "supera_la_evaluacion": e["passed"],
        "campos": e["field_accuracy"],
        "decisiones": e["route_accuracy"],
        "aprobaciones_indebidas": e["unsafe_approvals"],
        "casos_fallados": [r["title"] for r in e["results"] if not r["ok"]],
        "lectura": e["reading"]["field_accuracy"] if e.get("reading") else None,
        "nota": e.get("note"),
    }


# Quién aprueba cada sección. Son personas distintas de quien escribe el borrador (4 ojos).
RULES_WRITER = "carlos.qa"
RULES_APPROVER = {
    "life": "lucia.vida",
    "suplementos": "marta.senior",
    "siniestros": "rosa.claims",
    "pagos": "pablo.finance",
    "primas": "pablo.finance",
    "herramientas": "nuria.gov",
    "integraciones": "nuria.gov",
}


def approver_of(section: str) -> str:
    """Un ramo lo aprueba suscripción sénior; sus siniestros, siniestros sénior."""
    line = "rosa.claims" if section.startswith("siniestros_") else "marta.senior"
    return RULES_APPROVER.get(section, line)


def rules_files(paths: list[str]) -> list[tuple[str, tuple[str, bytes]]]:
    """Una carpeta con YAML, un zip o los ficheros sueltos."""
    out = []
    for path in map(Path, paths):
        found = sorted(path.rglob("*.yaml")) if path.is_dir() else [path]
        root = path if path.is_dir() else path.parent
        out += [("file", (f.relative_to(root).as_posix(), f.read_bytes())) for f in found]
    if not out:
        raise ApiError(422, "No hay ningún fichero de reglas en esa ruta")
    return out


def rules_view(v: dict[str, Any]) -> dict[str, Any]:
    out = {
        "version": v["version"],
        "estado": v["status"],
        "notas": v["notes"],
        "origen": v["origin"]["type"],
        "autor": v["created_by"],
        "en_vigor_desde": v["effective_at"],
        "responsables": v["responsibles"],
    }
    if v["status"] == "draft":
        out |= {"cambia": v["changed"], "falta_aprobar": v["needs"]}
    if "open_cases" in v:
        out["expedientes_abiertos"] = v["open_cases"]
    if report := v.get("evaluation"):
        out["evaluacion"] = {
            "superada": report["passed"],
            "comparada_con": report["compared_with"],
            "casos_propios_que_fallan": [c for c in report["own"] if not c["ok"]],
            "herramientas": {
                t["tool"]: {c["check"]: c["problem"] or "bien" for c in t["checks"]}
                for t in report.get("tools", [])
            },
            "aprobaciones_indebidas": report["unsafe_approvals"],
            "documentos": [
                {
                    "caso": d["title"],
                    "correcto": d["ok"],
                    "decision": d["after"],
                    "prima_antes": d["premium_before"],
                    "prima_despues": d["premium_after"],
                }
                for d in report["documents"]
            ],
            "expedientes_que_cambiarian": report["impact"]["changed"],
        }
        if read := report.get("reading"):
            out["evaluacion"]["indicaciones_de_lectura"] = {
                "superada": read["passed"],
                "formatos_que_lee_peor": read["worse"],
                "valores_falsos": read["newly_invented"],
                "datos_que_lee_mal": read["regressions"],
                "campos": [
                    {
                        "campo": f["label"],
                        "documentos_que_lo_traen": f["cases"],
                        "sin_medir": f["parts"] if f["unmeasured"] else f["untested"],
                    }
                    for f in read["fields"]
                ],
            }
    if v.get("blocker"):
        out["bloqueo"] = v["blocker"]
    return out


def rules_approve(version: str, who: str | None, since: str | None) -> dict[str, Any]:
    """Sin `who`, aprueba cada sección quien le toca, hasta que no falte ninguna."""
    row = ok(api(READER, "GET", f"/rules/versions/{version}"))
    body = {"effective_at": since} if since else {}
    while True:
        section = (row.get("needs") or [""])[0]
        approver = who or approver_of(section)
        row = ok(api(approver, "POST", f"/rules/versions/{version}/approve", json=body))
        if row["status"] != "draft" or who:
            return row


def rules_read(who: str, line: str, pdf: Path, version: str | None) -> dict[str, Any]:
    """Qué se lee de un PDF con una versión, y qué se leía con las indicaciones en vigor."""
    version = version or ok(api(READER, "GET", "/rules"))["active"]
    content = ok(api(READER, "GET", f"/rules/versions/{version}"))["content"]
    form = {"section": line.lower(), "content": json.dumps(content)}
    r = ok(api(who, "POST", "/rules/read", data=form, files={"file": (pdf.name, pdf.read_bytes())}))
    return {
        "version": version,
        "formato": r["format"],
        "leido_con_ia": r["with_ai"],
        "simulado": r["simulated"],
        "campos": {
            f["name"]: {
                "valor": f["value"],
                "pagina": f["page"],
                "cita": f["quote"],
                "nota": f["note"],
                "indicaciones_que_no_se_han_probado": f["untested"],
            }
            | ({"antes": f["before"]["value"]} if f["before"] else {})
            for f in r["fields"]
        },
    }


TOOL_FILE = "herramienta.yaml"


def tool_check(path: Path, url: str | None) -> dict[str, Any]:
    """El fichero y, si está bien, el servicio de verdad. No necesita la plataforma arrancada."""
    from aip.rulebook_files import InvalidPackage, read_tool
    from aip.tools import probe

    try:
        tool = read_tool(path.name, path.read_text(encoding="utf-8"))
    except InvalidPackage as e:
        raise Mismatch({"fichero": str(path), "correcto": False, "corregir": e.problems}) from e
    # Desde el contenedor, tu máquina no es localhost.
    where = re.sub(r"//(localhost|127\.0\.0\.1)(?=[:/])", "//host.docker.internal", url or tool.url)
    found = asyncio.run(probe(tool, where))
    out = {
        "herramienta": tool.id,
        "url": url or tool.url,
        "correcto": found["ok"],
        "pruebas": {c["check"]: c["problem"] or "bien" for c in found["checks"]},
    }
    if not found["ok"]:
        raise Mismatch(out)
    return out


def tool_add(who: str, path: Path, line: str | None, given: list[str], notes: str) -> dict[str, Any]:
    """Un borrador con la herramienta y, con `line`, usada en ese ramo."""
    active = ok(api(READER, "GET", "/rules"))["active"]
    content = ok(api(READER, "GET", f"/rules/versions/{active}"))["content"]
    tool = ok(api(who, "POST", "/rules/tool", files={"file": (path.name, path.read_bytes())}))
    box = content.get("herramientas") or {"lista": []}
    box["lista"] = [*(t for t in box["lista"] if t["id"] != tool["id"]), tool]
    content["herramientas"] = box
    if line:
        ramo = next((x for x in content["ramos"] if x["id"] == line.lower()), None)
        if ramo is None:
            raise ApiError(422, f"No hay ningún ramo «{line}»")
        use = {"consulta": tool["id"], "con": given if len(given) > 1 else given[0]}
        ramo["consultas"] = [*(u for u in ramo["consultas"] if u["consulta"] != tool["id"]), use]
    body = {"content": content, "notes": notes or f"Herramienta {tool['nombre']}"}
    return rules_view(ok(api(who, "POST", "/rules/drafts", json=body)))


def cmd_herramientas(args: argparse.Namespace) -> Any:
    """Consultas que añade la Compañía, en un servicio suyo."""
    if args.operacion == "ver":
        version = args.version or ok(api(READER, "GET", "/rules"))["active"]
        content = ok(api(READER, "GET", f"/rules/versions/{version}"))["content"]
        return {
            "version": version,
            "herramientas": [
                {
                    "id": t["id"],
                    "nombre": t["nombre"],
                    "url": t["url"],
                    "recibe": {x["nombre"]: x["tipo"] for x in t["recibe"]},
                    "devuelve": {x["id"]: x["etiqueta"] for x in t["devuelve"]},
                    "la_usan": {
                        x["id"]: u["con"]
                        for x in content["ramos"]
                        for u in x["consultas"]
                        if u["consulta"] == t["id"]
                    },
                }
                for t in (content.get("herramientas") or {}).get("lista", [])
            ],
        }
    path = Path(args.ruta)
    path = path / TOOL_FILE if path.is_dir() else path
    if args.operacion == "comprobar":
        return tool_check(path, args.url)
    if bool(args.ramo) != bool(args.con):
        raise ApiError(422, "--ramo y --con van juntos: qué ramo la usa y con qué campos de la solicitud")
    return tool_add(args.como or RULES_WRITER, path, args.ramo, args.con or [], args.motivo)


# --- Interoperabilidad (ADR 030) -----------------------------------------------------------------------------------
LINK_FILE = "integracion.yaml"
EXPORTER = "marta.senior"
BLOCKS = {"polizas": "POLICIES", "recibos": "RECEIPTS", "siniestros": "CLAIMS"}


def link_check(path: Path, url: str | None) -> dict[str, Any]:
    """El fichero y, si está bien, el servicio de verdad contra el CDR. No necesita la plataforma arrancada."""
    from aip.interop.adapters.remote_http import probe
    from aip.rulebook_files import InvalidPackage, read_integration

    try:
        link = read_integration(path.name, path.read_text(encoding="utf-8"))
    except InvalidPackage as e:
        raise Mismatch({"fichero": str(path), "correcto": False, "corregir": e.problems}) from e
    # Desde el contenedor, tu máquina no es localhost.
    where = re.sub(r"//(localhost|127\.0\.0\.1)(?=[:/])", "//host.docker.internal", url or link.url)
    found = asyncio.run(probe(link, where))
    out = {
        "integracion": link.id,
        "url": url or link.url,
        "correcto": found["ok"],
        "pruebas": {c["check"]: c["problem"] or "bien" for c in found["checks"]},
    }
    if not found["ok"]:
        raise Mismatch(out)
    return out


def link_add(who: str, path: Path, notes: str) -> dict[str, Any]:
    """Un borrador de las reglas con la Integración. No la activa: la aprueba Gobierno IA."""
    active = ok(api(READER, "GET", "/rules"))["active"]
    content = ok(api(READER, "GET", f"/rules/versions/{active}"))["content"]
    link = ok(
        api(
            who,
            "POST",
            "/rules/integration",
            files={"file": (path.name, path.read_bytes())},
        )
    )
    box = content.get("integraciones") or {"lista": []}
    box["lista"] = [*(x for x in box["lista"] if x["id"] != link["id"]), link]
    content["integraciones"] = box
    body = {"content": content, "notes": notes or f"Integración {link['nombre']}"}
    return rules_view(ok(api(who, "POST", "/rules/drafts", json=body)))


def cmd_integraciones(args: argparse.Namespace) -> Any:
    """Traductores de la Compañía o de un bróker, en un servicio suyo."""
    if args.operacion == "ver":
        return ok(api(READER, "GET", "/interop/connectors"))
    if args.operacion == "enviar":
        payload = json.loads(Path(args.json).read_text(encoding="utf-8"))
        headers = {"Idempotency-Key": args.clave} if args.clave else {}
        url = f"/interop/inbound/{args.integracion}"
        return ok(
            api(
                "ana.underwriter",
                "POST",
                url,
                params={"broker_id": args.broker},
                json=payload,
                headers=headers,
            )
        )
    if args.operacion == "reintentar":
        return ok(api(EXPORTER, "POST", f"/interop/deliveries/{args.envio}/retry"))
    path = Path(args.ruta)
    path = path / LINK_FILE if path.is_dir() else path
    if args.operacion == "comprobar":
        return link_check(path, args.url)
    return link_add(args.como or RULES_WRITER, path, args.motivo)


def cmd_eiac(args: argparse.Namespace) -> Any:
    """Lotes de EIAC. El transporte es local: deja los ficheros en data/eiac."""
    if args.operacion == "ver":
        return ok(api(READER, "GET", f"/interop/eiac/batches/{args.lote}"))
    if args.operacion == "ejecutar":
        body = {"retry_rejected": args.reintentar} | ({"date": args.fecha} if args.fecha else {})
        made = ok(api(args.como or EXPORTER, "POST", "/interop/eiac/batches/run", json=body))
        ids = [b["id"] for b in made["batches"]]
        return made | {
            "errors": {
                i: ok(api(READER, "GET", f"/interop/eiac/batches/{i}"))["errors"]
                for i, b in zip(ids, made["batches"], strict=True)
                if b["status"] == "REJECTED"
            }
        }
    given = {
        "date": args.fecha,
        "broker": args.broker,
        "block": BLOCKS[args.bloque] if args.bloque else None,
        "status": "REJECTED" if args.rechazados else None,
    }
    return ok(
        api(
            READER,
            "GET",
            "/interop/eiac/batches",
            params={k: v for k, v in given.items() if v is not None},
        )
    )


def cmd_cdr(args: argparse.Namespace) -> Any:
    """Un Expediente o una póliza en CDR, o si un JSON lo cumple."""
    if args.validar:
        data = json.loads(Path(args.referencia).read_text(encoding="utf-8"))
        found = ok(
            api(
                EXPORTER,
                "POST",
                "/interop/cdr/validate",
                json={"entity": args.validar, "data": data},
            )
        )
        if not found["valid"]:
            raise Mismatch(found)
        return found
    return ok(api(READER, "GET", f"/interop/cdr/cases/{args.referencia}"))


def cmd_reglas(args: argparse.Namespace) -> Any:
    """Consulta, prueba, importa y aprueba las reglas de la Compañía."""
    writer = args.como or RULES_WRITER
    if args.operacion == "ver":
        if args.version:
            return ok(api(READER, "GET", f"/rules/versions/{args.version}/files"))
        found = ok(api(READER, "GET", "/rules"))
        versions = [rules_view(v) for v in found["versions"]]
        return {"compania": found["company"], "en_vigor": found["active"], "versiones": versions}
    if args.operacion == "comparar":
        return ok(api(READER, "GET", "/rules/compare", params={"a": args.a, "b": args.b}))["differences"]
    if args.operacion == "exportar":
        version = args.version or ok(api(READER, "GET", "/rules"))["active"]
        files = ok(api(READER, "GET", f"/rules/versions/{version}/files"))
        for name, content in files.items():
            path = Path(args.carpeta) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return {"version": version, "ficheros": [str(Path(args.carpeta) / n) for n in files]}
    if args.operacion == "comprobar":
        found = ok(api(writer, "POST", "/rules/check", files=rules_files(args.ruta)))
        if not found["ok"]:
            raise Mismatch(found)
        return {"compania": found["company"], "casos": len(found["own"]), "correcto": True}
    if args.operacion == "importar":
        form = {"notes": args.motivo}
        return rules_view(ok(api(writer, "POST", "/rules/import", files=rules_files(args.ruta), data=form)))
    if args.operacion == "leer":
        return rules_read(writer, args.ramo, Path(args.pdf), args.version)
    if args.operacion == "proponer":
        path = Path(args.manual)
        found = ok(api(writer, "POST", "/rules/proposals", files={"file": (path.name, path.read_bytes())}))
        if not args.elegir:
            return found
        body = {
            "file": path.name,
            "base": found["base"],
            "notes": args.motivo,
            "proposals": [found["proposals"][i - 1] for i in args.elegir if 0 < i <= len(found["proposals"])],
        }
        return rules_view(ok(api(writer, "POST", "/rules/proposals/draft", json=body)))
    if args.operacion == "expediente":
        kind = case(args.expediente)["kind"]
        who = args.como or ("rosa.claims" if kind == "CLAIM" else OWNER.get(kind, RULES_WRITER))
        return ok(api(who, "POST", f"/cases/{args.expediente}/rules", json={"reason": args.motivo}))
    path = f"/rules/versions/{args.version}"
    if args.operacion == "aprobar":
        return rules_view(rules_approve(args.version, args.como, args.desde))
    if args.operacion == "evaluar":
        row = rules_view(ok(api(writer, "POST", f"{path}/evaluate")))
        if not row["evaluacion"]["superada"]:
            raise Mismatch(row)
        return row
    if args.operacion == "cancelar":
        return rules_view(ok(api(writer, "POST", f"{path}/cancel", json={"reason": args.motivo})))
    return rules_view(ok(api(writer, "POST", f"{path}/restore", json={"notes": args.motivo})))


def cmd_verificar(args: argparse.Namespace) -> Any:
    """Lanza escenarios y compara el estado final con el que declara el catálogo."""
    catalogue = {s["id"]: s for s in ok(api(READER, "GET", "/sim/scenarios"))}
    wanted = args.escenario or list(catalogue)
    if unknown := set(wanted) - set(catalogue):
        raise ApiError(404, f"Escenarios desconocidos: {', '.join(sorted(unknown))}")
    results = []
    for name in wanted:
        expected = catalogue[name]["expected"]
        result: dict[str, Any] = {"escenario": name, "esperado": expected}
        try:
            c = wait(launch(name), *SETTLED, "PAYMENT_PENDING", timeout=args.espera)
            if c["status"] != expected:
                c = wait(c["id"], expected, timeout=args.espera)
            result |= {"id": c["id"], "estado": c["status"], "correcto": True}
        except (ApiError, TimeoutError) as e:
            result |= {"correcto": False, "error": str(e)}
        results.append(result)
    report = {"correcto": all(r["correcto"] for r in results), "resultados": results}
    if not report["correcto"]:
        raise Mismatch(report)
    return report


# Datos personales: un caso del Golden Dataset vive en el repositorio.
PERSONAL = {"tomador", "nif", "asegurado", "beneficiario", "iban", "ordenante"}
BASE = {"PROPERTY": "property_auto", "LIFE": "life_auto"}


def cmd_cosechar(args: argparse.Namespace) -> Any:
    """Convierte una discrepancia de QA en un borrador de caso para el Golden Dataset."""
    found = ok(api(READER, "GET", "/qa/golden-candidates"))
    candidate = next((g for g in found if g["case_id"] == args.expediente), None)
    if candidate is None:
        raise ApiError(404, "Ese expediente no es candidato: márcalo antes como discrepancia en QA")
    if candidate["kind"] not in BASE:
        raise ApiError(422, "Solo se cosechan expedientes de Property y Life")
    fields = (case(args.expediente)["data"].get("extraction") or {}).get("fields", {})
    data = {k: f["value"] for k, f in fields.items() if k not in PERSONAL and f["value"] is not None}
    return {
        "id": "G??",
        "agent": f"{candidate['kind'].lower()}-uw-agent",
        "kind": candidate["kind"],
        "title": candidate["comment"],
        "scenario": BASE[candidate["kind"]],
        "data": data,
        "expected": {"route": candidate["correct_route"], "fields": data},
    }


RIGHT_TYPES = [*KINDS, "MEDICAL", "REPORT", "INVOICE", "NO_DATA", "OTHER"]


def cmd_guardar_caso(args: argparse.Namespace) -> Any:
    """Sin `--visto` solo enseña el texto anonimizado. Guardar exige la huella de lo revisado."""
    c = case(args.expediente)
    if args.tipo:
        return right_type(c, args)
    read = (c["data"].get("extraction") or {}).get("fields", {})
    known = {s["name"]: read.get(s["name"], {}).get("value") for s in c["field_specs"] if s["critical"]}
    values = {k: _typed(v) for k, v in known.items() if v is not None}
    values |= dict(f.split("=", 1) for f in args.campo)
    body = {
        "title": args.titulo,
        "route": args.decision,
        "fields": values,
        "hide": args.ocultar,
    }
    path = f"/qa/cases/{args.expediente}/golden"
    if args.visto:
        row = ok(api(OWNER.get(c["kind"], RULES_WRITER), "POST", path, json=body | {"seen": args.visto}))
        return {"id": row["id"], "titulo": row["title"], "esperado": row["expected"]}
    shown = ok(api(OWNER.get(c["kind"], RULES_WRITER), "POST", f"{path}/preview", json=body))
    return {
        "titulo": shown["case"]["title"],
        "paginas": shown["case"]["pages"],
        "esperado": shown["case"]["expected"],
        "palabras_dudosas": shown["doubts"],
        "avisos": shown["warnings"],
        "la_version_activa_acierta": shown["today"]["ok"],
        "campos_mal_leidos_hoy": shown["today"]["wrong_fields"],
        "decision_de_hoy": shown["today"]["got"],
        "visto": shown["seen"],
    }


def right_type(c: dict[str, Any], args: argparse.Namespace) -> Any:
    """Qué es de verdad un documento, para evaluar la Clasificación."""
    path = f"/qa/cases/{c['id']}/golden-type"
    body = {"title": args.titulo, "label": args.tipo, "source": args.documento, "hide": args.ocultar}
    if args.visto:
        row = ok(api(OWNER.get(c["kind"], RULES_WRITER), "POST", path, json=body | {"seen": args.visto}))
        return {"id": row["id"], "titulo": row["title"], "esperado": row["expected"]}
    shown = ok(api(OWNER.get(c["kind"], RULES_WRITER), "POST", f"{path}/preview", json=body))
    return {
        "titulo": shown["case"]["title"],
        "paginas": shown["case"]["pages"],
        "esperado": shown["case"]["expected"],
        "palabras_dudosas": shown["doubts"],
        "avisos": shown["warnings"],
        "la_version_activa_acierta": shown["today"]["ok"],
        "tipo_de_hoy": shown["today"]["got"],
        "visto": shown["seen"],
    }


def _typed(value: Any) -> str:
    if isinstance(value, bool):
        return "Sí" if value else "No"
    return str(value).replace(".", ",") if isinstance(value, float) else str(value)


def cmd_casos_guardados(args: argparse.Namespace) -> Any:
    return ok(api(READER, "GET", "/qa/golden-cases"))


def cmd_retirar_caso(args: argparse.Namespace) -> Any:
    saved = next(
        (g for g in ok(api("admin.arch", "GET", "/qa/golden-cases")) if g["id"] == args.caso),
        None,
    )
    if saved is None:
        raise ApiError(404, "No hay ningún caso guardado con ese número")
    path = f"/qa/golden-cases/{args.caso}/withdraw"
    return ok(api(OWNER.get(saved["kind"], RULES_WRITER), "POST", path, json={"reason": args.motivo}))


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="./seguros",
        description=__doc__,
        formatter_class=argparse.RawTextHelpFormatter,
    )
    sub = p.add_subparsers(dest="comando", required=True, metavar="comando")

    def add(name: str, fn: Any, text: str) -> argparse.ArgumentParser:
        s = sub.add_parser(name, help=text, description=text)
        s.set_defaults(fn=fn)
        return s

    def waits(s: argparse.ArgumentParser) -> None:
        s.add_argument(
            "--no-esperar",
            action="store_true",
            help="no esperar a que el expediente se pare",
        )
        s.add_argument("--espera", type=float, default=60, metavar="SEGUNDOS")

    add(
        "escenarios",
        cmd_escenarios,
        "Casos preparados y el estado en el que deben acabar",
    )
    s = add("lanzar", cmd_lanzar, "Envía un caso preparado por cualquier canal")
    s.add_argument("escenario")
    s.add_argument("--canal", default="EMAIL", choices=["EMAIL", "SFTP", "API_DOC", "API_JSON"])
    s.add_argument("--qa", action="store_true", help="forzar que entre en la muestra de QA")
    waits(s)
    add("remitentes", cmd_remitentes, "Brókeres y PDF de ejemplo para simular un correo")
    s = add("correo", cmd_correo, "Envía un correo de un bróker, con PDF o solo con texto")
    s.add_argument("pdf", nargs="*", help="uno o varios; también PNG y JPEG")
    s.add_argument("--asunto", default="")
    s.add_argument("--texto", default="", help="sin PDF, es la solicitud entera; con PDF no se lee")
    s.add_argument(
        "--ejemplo",
        choices=["PROPERTY", "LIFE", "ENDORSEMENT", "CLAIM"],
        help="un correo ya escrito, sin PDF",
    )
    s.add_argument("--de", default="produccion@atlas-correduria.example", metavar="REMITENTE")
    s.add_argument("--suplantado", action="store_true", help="el correo no supera DMARC")
    s.add_argument("--message-id", help="repetirlo simula una entrega duplicada")
    waits(s)
    s = add("correos", cmd_correos, "Correos que no se sabe a qué expediente pertenecen")
    s.add_argument("--resueltos", action="store_true")
    s.add_argument("--como", metavar="USUARIO", default=READER)
    s = add(
        "ver-correo", cmd_ver_correo, "Texto y documentos de un correo sin asignar, con el reparto propuesto"
    )
    s.add_argument("correo", metavar="MAIL-n")
    s.add_argument("--como", metavar="USUARIO", default=READER)
    s = add(
        "asignar-correo", cmd_asignar_correo, "Une un correo a un expediente, abre otro con él o lo descarta"
    )
    s.add_argument("correo", metavar="MAIL-n")
    what = s.add_mutually_exclusive_group(required=True)
    what.add_argument("--a", metavar="EXPEDIENTE")
    what.add_argument(
        "--nuevo",
        type=str.upper,
        metavar="TIPO",
        help=f"{', '.join(KINDS)} o un ramo de la compañía, como CIBER",
    )
    what.add_argument("--descartar", metavar="MOTIVO")
    what.add_argument(
        "--repartir",
        nargs="*",
        metavar="DESTINO=n,n",
        help="varios expedientes: LIFE=0,2 SOL-2026-8800=1. Sin nada detrás, confirma el reparto propuesto",
    )
    s.add_argument("--como", metavar="USUARIO", default="ana.underwriter")
    waits(s)
    s = add(
        "responder",
        cmd_responder,
        "Contesta como bróker a la petición o a la oferta de un expediente",
    )
    s.add_argument("expediente")
    what = s.add_mutually_exclusive_group()
    what.add_argument("--pdf", nargs="+", help="documentos con los datos, o la solicitud entera")
    what.add_argument("--completa", action="store_true", help="reenvía la solicitud con todo relleno")
    s.add_argument("--texto", default="", help='por ejemplo "Fumador: No"')
    s.add_argument("--de", metavar="REMITENTE", help="por defecto, el bróker del expediente")
    s = add("oferta", cmd_oferta, "Registra lo que el bróker ha dicho por teléfono de su oferta, o la retira")
    s.add_argument("expediente")
    s.add_argument("respuesta", choices=RECORDED)
    s.add_argument("--motivo", required=True)
    s.add_argument("--como", metavar="USUARIO", help="por defecto, quien lleva el expediente")
    s = add("ver", cmd_ver, "Estado, motivos, citas y eventos de un expediente")
    s.add_argument("expediente")
    s = add(
        "preguntar", cmd_preguntar, "Pregunta a la IA sobre un expediente: contesta con citas y no decide"
    )
    s.add_argument("expediente")
    s.add_argument("pregunta", help="por ejemplo «¿Qué falta?»")
    s.add_argument("--como", metavar="USUARIO", help="por defecto, el usuario de consulta")
    s = add("traza", cmd_traza, "Lo que se envió al modelo en cada llamada de un expediente")
    s.add_argument("expediente")
    s.add_argument("llamada", nargs="?", type=int)
    s.add_argument("--repetir", action="store_true", help="reenviarla y comparar la respuesta")
    s.add_argument("--como", metavar="USUARIO", default="admin.arch")
    add("auditoria", cmd_auditoria, "Comprueba que nadie ha cambiado la auditoría")
    s = add("alertas", cmd_alertas, "Lo que necesita atención ahora mismo")
    s.add_argument(
        "--evaluar",
        action="store_true",
        help="medir ahora, sin esperar a la siguiente ronda",
    )
    s.add_argument("--visto", metavar="CLAVE", help="marcarla como vista: deja de recordarse")
    s.add_argument("--como", metavar="USUARIO", default="admin.arch")
    s = add(
        "historial",
        cmd_historial,
        "Pasos de una póliza o un expediente: automáticos, de personas o de terceros",
    )
    s.add_argument("referencia", metavar="poliza|expediente")
    s.add_argument(
        "--como",
        metavar="USUARIO",
        default=READER,
        help="cada rol ve solo sus expedientes",
    )
    s = add("leer", cmd_leer, "Qué se entiende de un PDF, sin abrir ningún expediente")
    s.add_argument("pdf")
    s.add_argument("--tipo", type=str.upper, help=f"{', '.join(KINDS)} o un ramo de la compañía, como CIBER")
    add(
        "lecturas",
        cmd_lecturas,
        "Aciertos por bróker y formato, y lecturas por revisar",
    )
    s = add(
        "revisar-lectura",
        cmd_revisar_lectura,
        "Da por buena una lectura o señala lo mal leído",
    )
    s.add_argument("expediente")
    s.add_argument(
        "--mal",
        nargs="+",
        default=[],
        metavar="campo[=valor]",
        help="sin nada, todo está bien",
    )
    s.add_argument("--como", metavar="USUARIO")
    add("cola", cmd_cola, "Expedientes que esperan a una persona")
    add(
        "versiones",
        cmd_versiones,
        "Versiones de workflow y Expedientes abiertos en cada una",
    )
    s = add("decidir", cmd_decidir, "Toma la decisión de una persona")
    s.add_argument("expediente")
    s.add_argument("accion", choices=ACTIONS)
    s.add_argument("--como", metavar="USUARIO", help="por defecto, su Responsable")
    s.add_argument("--motivo", default="")
    s.add_argument("--prima", type=float, help="ajuste de prima en EUR")
    s.add_argument(
        "--datos",
        nargs="+",
        default=[],
        metavar="CAMPO",
        help="qué se pide al bróker, con pedir-informacion",
    )
    s = add("reasignar", cmd_reasignar, "Un sénior pasa un expediente a otra persona")
    s.add_argument("expediente")
    s.add_argument("--a", metavar="USUARIO", help="por defecto, quien tenga menos carga")
    s.add_argument("--motivo", required=True)
    s.add_argument("--como", metavar="USUARIO", default="marta.senior")
    s = add("resumen", cmd_resumen, "Lo que ve el sénior de un área: pendientes, plazos, motivos y equipo")
    s.add_argument("area", choices=SUMMARIES)
    s.add_argument("--dias", choices=["7", "30"], default="30")
    s.add_argument("--como", metavar="USUARIO", help="por defecto, el superusuario")
    s = add("renovaciones", cmd_renovaciones, "Pólizas que vencen pronto y qué se propone para cada una")
    s.add_argument(
        "--buscar", action="store_true", help="busca ahora los vencimientos, sin esperar a la hora"
    )
    s.add_argument(
        "--como", metavar="USUARIO", help="por defecto, quien suscribe si busca, y si no el superusuario"
    )
    s.add_argument("--espera", type=float, default=60, help="segundos que espera a cada propuesta")
    s.set_defaults(no_esperar=False)
    s = add(
        "equipo",
        cmd_equipo,
        "Límite de cada persona por área y, en suscripción, carga y disponibilidad",
    )
    teamwork = s.add_subparsers(dest="operacion", metavar="limite|disponible")
    s.set_defaults(persona=None)
    t = teamwork.add_parser(
        "limite",
        help="fija hasta qué importe decide en un área; 0 le quita la autorización",
    )
    t.add_argument("persona")
    t.add_argument(
        "area",
        type=str.upper,
        help="PROPERTY, LIFE, CLAIM, PAYOUT, PREMIUM o un ramo de la compañía, como CIBER",
    )
    t.add_argument("importe", type=float, metavar="EUR")
    t.add_argument("--motivo", required=True)
    t.add_argument("--como", metavar="USUARIO", help="por defecto, admin.arch")
    t = teamwork.add_parser("disponible", help="entra o sale del reparto")
    t.add_argument("persona")
    t.add_argument("valor", choices=["si", "no"])
    t.add_argument("--como", metavar="USUARIO", help="por defecto, la propia persona")
    s = add("usuarios", cmd_usuarios, "Quién puede entrar: consulta, alta, edición y baja")
    s.add_argument("--como", metavar="USUARIO", default=READER)
    s.set_defaults(usuario=None)
    accounts = s.add_subparsers(dest="operacion", metavar="crear|editar|borrar|recuperar")
    for name, text in {
        "crear": "da de alta a una persona, todavía sin límites",
        "editar": "cambia el nombre, el puesto o el perfil",
        "borrar": "le quita el acceso; lo que hizo sigue a su nombre",
        "recuperar": "devuelve el acceso a una persona borrada",
    }.items():
        t = accounts.add_parser(name, help=text)
        t.add_argument("usuario")
        if name in ("crear", "editar"):
            t.add_argument("--nombre", required=name == "crear")
            t.add_argument("--puesto", required=name == "crear")
            t.add_argument("--perfil", required=name == "crear", choices=PROFILES)
    s = add("corregir", cmd_corregir, "Corrige datos extraídos y espera al recálculo")
    s.add_argument("expediente")
    s.add_argument("campo", nargs="+", metavar="campo=valor")
    s.add_argument("--motivo", choices=CAUSES, help="por qué: solo lo que la IA leyó mal sirve para aprender")
    s.add_argument("--como", metavar="USUARIO")
    s = add("aprendizaje", cmd_aprendizaje, "Lo que se corrige una y otra vez, y el cambio que lo evitaría")
    s.set_defaults(como=None)
    learned = s.add_subparsers(
        dest="operacion", metavar="agrupar|proponer|evaluar|aprobar|quitar|descartar|motivo"
    )
    learned.add_parser("agrupar", help="junta las correcciones del mismo fallo")
    for name, text in LEARNING_STEPS.items():
        t = learned.add_parser(name, help=text)
        t.add_argument("numero", type=int)
        if name == "descartar":
            t.add_argument("--motivo", required=True)
        if name == "motivo":
            t.add_argument("motivo", choices=CAUSES)
        if name == "proponer":
            t.add_argument(
                "--en-el-prompt",
                action="store_true",
                help="una frase para el prompt, si la indicación no basta",
            )
    for t in learned.choices.values():
        t.add_argument("--como", metavar="USUARIO")
    add("pendiente", cmd_pendiente, "Firmas y transferencias que esperan a un tercero")
    s = add("firmar", cmd_firmar, "Firma una póliza o un suplemento en el PAS")
    s.add_argument("referencia")
    s.add_argument("--rechazar", action="store_true")
    s = add("banco", cmd_banco, "Confirma un cobro o pierde la próxima respuesta del banco")
    s.add_argument("operacion", choices=["confirmar", "perder-respuesta"])
    s.add_argument("referencia", nargs="?")
    s = add("agente", cmd_agente, "Consulta, pausa o reactiva un agente (Kill Switch)")
    s.add_argument("operacion", choices=["estado", "pausar", "reactivar"])
    s.add_argument("agente", nargs="?")
    s = add("modelos", cmd_modelos, "Qué modelo de IA usa cada agente; probar uno simulado o local")
    s.set_defaults(operacion="ver")
    models = s.add_subparsers(dest="operacion", metavar="OPERACIÓN")
    for name, text in (
        ("ver", "modelos disponibles y el de cada agente"),
        ("probar", "los expedientes nuevos usan ese modelo (modo de pruebas)"),
        ("parar", "vuelve a la versión activa"),
        ("evaluar", "qué nota saca ese modelo en los Golden Datasets"),
    ):
        t = models.add_parser(name, help=text)
        if name != "ver":
            t.add_argument(
                "agente", nargs="?" if name == "parar" else None, help="por ejemplo claims-agent, o todos"
            )
        if name in ("probar", "evaluar"):
            t.add_argument("modelo", help="inventor, descuidado…, o ollama/<modelo>")
    s = add(
        "reglas", cmd_reglas, "Reglas de la Compañía: consultar, importar, probar, aprobar y volver atrás"
    )
    rules = s.add_subparsers(dest="operacion", required=True, metavar="OPERACIÓN")
    for name, text, options in (
        ("ver", "versiones o, con una, sus ficheros", ("version?",)),
        ("comparar", "qué cambia entre dos versiones", ("a", "b")),
        ("exportar", "escribe los YAML en una carpeta", ("carpeta", "version?")),
        ("comprobar", "valida ficheros de cualquier compañía sin guardar nada", ("ruta+",)),
        ("importar", "crea un borrador con los ficheros", ("ruta+", "--motivo")),
        ("evaluar", "prueba un borrador y dice qué expedientes cambiarían", ("version",)),
        ("aprobar", "lo aprueba quien responde de cada sección", ("version", "--desde")),
        ("cancelar", "devuelve a borrador una versión programada", ("version", "--motivo!")),
        ("volver", "crea un borrador con el contenido de otra versión", ("version", "--motivo!")),
        ("leer", "qué se lee de un PDF con una versión, sin guardar nada", ("ramo", "pdf", "version?")),
        ("proponer", "la IA propone reglas a partir de un manual", ("manual", "--elegir", "--motivo")),
        ("expediente", "pasa uno abierto a las reglas en vigor", ("expediente", "--motivo!")),
    ):
        t = rules.add_parser(name, help=text)
        t.add_argument("--como", metavar="USUARIO")
        for option in options:
            if option == "--elegir":
                t.add_argument(option, type=int, nargs="+", metavar="N", help="crea un borrador con esas")
            elif option == "--desde":
                t.add_argument(option, metavar="FECHA", help="por ejemplo 2027-01-01T00:00:00+01:00")
            elif option.startswith("--"):
                t.add_argument(option.rstrip("!"), required=option.endswith("!"), default="")
            elif option[-1] in "?+":
                t.add_argument(option[:-1], nargs=option[-1])
            else:
                t.add_argument(option)
    s = add(
        "herramientas", cmd_herramientas, "Consultas que añade la Compañía: verlas, comprobarlas y añadirlas"
    )
    more = s.add_subparsers(dest="operacion", required=True, metavar="OPERACIÓN")
    t = more.add_parser("ver", help="las que hay y qué ramos las usan")
    t.add_argument("version", nargs="?")
    t = more.add_parser("comprobar", help="prueba el fichero y el servicio, y dice qué corregir")
    t.add_argument("ruta", help="la carpeta de la herramienta o su herramienta.yaml")
    t.add_argument(
        "--url", help="dónde está el servicio mientras lo haces, por ejemplo http://localhost:8010/consulta"
    )
    t = more.add_parser("anadir", help="crea un borrador de las reglas con ella")
    t.add_argument("ruta", help="la carpeta de la herramienta o su herramienta.yaml")
    t.add_argument("--ramo", help="el ramo que la usa; sin él, se elige después en Reglas")
    t.add_argument(
        "--con", nargs="+", metavar="CAMPO", help="qué campos de la solicitud se le envían, en orden"
    )
    t.add_argument("--motivo", default="")
    t.add_argument("--como", metavar="USUARIO")
    s = add(
        "integraciones",
        cmd_integraciones,
        "Traductores HTTP de la Compañía o de un bróker",
    )
    more = s.add_subparsers(dest="operacion", required=True, metavar="OPERACIÓN")
    more.add_parser("ver", help="las que hay, los códigos de EIAC y los últimos envíos")
    t = more.add_parser(
        "comprobar",
        help="prueba el fichero y el servicio contra el CDR, y dice qué corregir",
    )
    t.add_argument("ruta", help="la carpeta de la integración o su integracion.yaml")
    t.add_argument(
        "--url",
        help="dónde está el servicio mientras lo haces, por ejemplo http://localhost:8021/traducir",
    )
    t = more.add_parser("anadir", help="crea un borrador de las reglas con ella")
    t.add_argument("ruta", help="la carpeta de la integración o su integracion.yaml")
    t.add_argument("--motivo", default="")
    t.add_argument("--como", metavar="USUARIO")
    t = more.add_parser("enviar", help="envía una solicitud en el formato del bróker")
    t.add_argument("integracion")
    t.add_argument("json", help="fichero con lo que mandaría el bróker")
    t.add_argument("--broker", default="BRK-ATLAS")
    t.add_argument("--clave", help="Clave de idempotencia")
    t = more.add_parser("reintentar", help="vuelve a enviar un evento rechazado")
    t.add_argument("envio", type=int, help="su número, en «integraciones ver»")
    s = add("eiac", cmd_eiac, "Lotes de EIAC: sacarlos ahora, listarlos y ver su XML")
    more = s.add_subparsers(dest="operacion", required=True, metavar="OPERACIÓN")
    t = more.add_parser("ejecutar", help="exporta lo pendiente, sin esperar a la noche")
    t.add_argument("--fecha", metavar="AAAA-MM-DD", help="hasta ese día; sin ella, hoy")
    t.add_argument("--reintentar", action="store_true", help="vuelve a mirar lo rechazado")
    t.add_argument("--como", metavar="USUARIO")
    t = more.add_parser("lotes", help="los lotes y lo que queda pendiente")
    t.add_argument("--fecha", metavar="AAAA-MM-DD")
    t.add_argument("--broker")
    t.add_argument("--bloque", choices=sorted(BLOCKS))
    t.add_argument("--rechazados", action="store_true")
    t = more.add_parser("ver", help="un lote, con sus errores y su XML")
    t.add_argument("lote")
    s = add("cdr", cmd_cdr, "Un expediente o una póliza en CDR, en JSON")
    s.add_argument("referencia", help="SOL-…, CLM-…, POL-…, o con --validar, un fichero JSON")
    s.add_argument(
        "--validar",
        metavar="ENTIDAD",
        help="Submission, Policy, Receipt…, o CloudEvent",
    )
    s = add("verificar", cmd_verificar, "Lanza escenarios y comprueba en qué estado acaban")
    s.add_argument("escenario", nargs="*")
    s.add_argument("--espera", type=float, default=30, metavar="SEGUNDOS")
    s = add(
        "cosechar",
        cmd_cosechar,
        "Borrador de caso de regresión a partir de una discrepancia de QA",
    )
    s.add_argument("expediente")
    s = add(
        "guardar-caso",
        cmd_guardar_caso,
        "Guarda un expediente, anonimizado, en el Golden Dataset",
    )
    s.add_argument("expediente")
    s.add_argument("--titulo", required=True, help="qué tiene de raro")
    what = s.add_mutually_exclusive_group(required=True)
    what.add_argument("--decision", choices=["AUTO_APPROVE", "HUMAN_REVIEW", "AUTO_REJECT"])
    what.add_argument(
        "--tipo",
        type=str.upper,
        help=f"qué es de verdad uno de sus documentos: {', '.join(RIGHT_TYPES)} o un ramo, como CIBER",
    )
    s.add_argument("--documento", type=int, default=0, help="con --tipo: 0, la solicitud; n, el n-ésimo")
    s.add_argument(
        "--campo",
        nargs="+",
        default=[],
        metavar="campo=valor",
        help="valor correcto; vacío, no se comprueba",
    )
    s.add_argument(
        "--ocultar",
        nargs="+",
        default=[],
        metavar="TEXTO",
        help="lo que todavía identifica a alguien",
    )
    s.add_argument(
        "--visto",
        metavar="HUELLA",
        help="la que devuelve la vista previa; sin ella no se guarda nada",
    )
    add(
        "casos-guardados",
        cmd_casos_guardados,
        "Casos guardados desde expedientes en el Golden Dataset",
    )
    s = add("retirar-caso", cmd_retirar_caso, "Borra un caso guardado")
    s.add_argument("caso", metavar="S1")
    s.add_argument("--motivo", required=True)
    return p


def main(argv: list[str] | None = None) -> int:
    p = parser()
    args = p.parse_args(argv)
    if args.comando in ("corregir", "guardar-caso") and any("=" not in f for f in args.campo):
        p.error("cada corrección se escribe como campo=valor")
    if args.comando == "responder" and not (args.texto or args.pdf or args.completa):
        p.error("la respuesta necesita --texto, --pdf o --completa")
    if args.comando == "correo" and not (args.pdf or args.texto or args.ejemplo):
        p.error("el correo necesita un PDF, --texto o --ejemplo")
    if args.comando == "correo" and args.ejemplo and (args.pdf or args.texto):
        p.error("--ejemplo ya trae el texto y va sin PDF")
    if args.comando == "banco" and args.operacion == "confirmar" and not args.referencia:
        p.error("indica la referencia del cobro: ./seguros pendiente")
    if args.comando == "agente" and (args.operacion != "estado") != bool(args.agente):
        p.error("pausar y reactivar necesitan un agente; estado no lleva ninguno")
    try:
        result, code = args.fn(args), 0
    except Mismatch as e:
        result, code = e.evidence, 1
    except (ApiError, TimeoutError, OSError) as e:
        error = {"error": e.detail, "http": e.status} if isinstance(e, ApiError) else {"error": str(e)}
        print(json.dumps(error, ensure_ascii=False), file=sys.stderr)
        return 1
    except httpx.HTTPError as e:
        hint = "¿Está arrancada la plataforma? Ejecuta make up"
        print(
            json.dumps({"error": f"{type(e).__name__}. {hint}"}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
