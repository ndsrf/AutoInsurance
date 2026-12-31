"""Recorrido de extremo a extremo sobre la plataforma arrancada.

Inyecta casos por todos los canales, toma las decisiones humanas y comprueba el
resultado de cada flujo. Se puede repetir: cada ejecución crea expedientes nuevos.
Sale con código 1 si algo no cuadra.
"""

import copy
import os
import random
import re
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from client import (
    AUTH,
    CODEC,
    GATEWAY,
    PAS,
    READER,
    api,
    assignee,
    broker_request,
    case,
    complete_application,
    decide,
    http,
    issued,
    launch,
    ok,
    opened,
    poll,
    reply,
    send_email,
    tokens,
    wait,
)

SERVICES = {
    "Gateway": f"{GATEWAY}/health",
    "Auth": f"{AUTH}/.well-known/jwks.json",
    "Codec + KMS": f"{CODEC}/health",
    "PAS": f"{PAS}/health",
    "Evaluación": os.environ.get("EVALUATION_URL", "http://localhost:8004") + "/health",
    "Fraude": os.environ.get("FRAUD_URL", "http://localhost:8005") + "/health",
    "Banco + ERP": os.environ.get("BANK_URL", "http://localhost:8006") + "/health",
    "Temporal UI": os.environ.get("TEMPORAL_UI_URL", "http://localhost:8233"),
    "Portal": os.environ.get("PORTAL_URL", "http://localhost:3000") + "/health",
}
passed = 0
failures: list[str] = []


def check(name: str, ok: bool, detail: Any = "") -> None:
    global passed
    if ok:
        passed += 1
        print(f"  \033[32m✓\033[0m {name}")
    else:
        failures.append(name)
        print(f"  \033[31m✗\033[0m {name}  {detail}")


def section(title: str) -> None:
    print(f"\n\033[1m{title}\033[0m")


def line_of(content: dict[str, Any], name: str) -> dict[str, Any]:
    return next(x for x in content["ramos"] if x["id"] == name)


def reasons(c: dict[str, Any]) -> str:
    return " | ".join(c["data"].get("decision", {}).get("reasons", []))


def agents_used(c: dict[str, Any]) -> list[str]:
    """Quién ha leído o investigado. El Encaje se mira aparte: pregunta en casi todos los expedientes."""
    return [x["agent_id"] for x in c["llm_calls"] if x["agent_id"] != "matching-agent"]


def switch(agent: str, engaged: bool) -> None:
    who = "admin.arch" if engaged else "nuria.gov"  # 4 ojos: reactiva otra persona
    ok(api(who, "PUT", f"/governance/kill-switches/{agent}", json={"engaged": engaged}))


# --- Flujos ---------------------------------------------------------------------
def services() -> None:
    section("1. Servicios")
    for name, url in SERVICES.items():
        try:
            r = http.get(url)
            check(f"{name} responde", r.is_success, r.status_code)
        except httpx.HTTPError as e:
            check(f"{name} responde", False, type(e).__name__)
    r = http.get(f"{GATEWAY}/cases")
    check("La API exige sesión", r.status_code == 401, r.status_code)


def underwriting() -> str:
    section("2. Underwriting multirramo por cuatro canales")
    offered = wait(launch("property_auto", "EMAIL", force_qa=True), "OFFER_SENT")
    check("Formato conocido: leído sin llamar al modelo", agents_used(offered) == [], agents_used(offered))
    c = issued(offered["id"])
    check(
        "Email: Property auto-aprobada y, aceptada la oferta, volcada al PAS",
        c["route"] == "AUTO_APPROVE" and bool(c["policy_id"]),
        c["route"],
    )
    check("Marcada para QA Sampling", c["qa_sampled"])
    cited = [f for f in c["data"]["extraction"]["fields"].values() if f["verified"]]
    check("Cada dato lleva página y cita literal", all(f["page"] and f["quote"] for f in cited), cited)
    signed_policy = c["policy_id"]
    qa_case = c["id"]

    c = wait(launch("property_reject", "SFTP"), "REJECTED")
    check("SFTP: actividad excluida auto-rechazada", c["route"] == "AUTO_REJECT", reasons(c))
    c = wait(launch("life_auto", "API_JSON"), "OFFER_SENT")
    check("API JSON: Life aprobada sin leer nada con IA", agents_used(c) == [], agents_used(c))

    c = wait(launch("property_low_confidence", "API_DOC"), "PENDING_REVIEW")
    check("API PDF: confianza baja a cola humana", "confianza 78%" in reasons(c), reasons(c))
    check("PII ocultada al agente", c["data"]["extraction"]["redacted"].get("NIF", 0) >= 1)
    r = decide("laura.claims", c["id"])
    check("Un rol ajeno no puede decidir", r.status_code == 403, r.text)
    r = decide(assignee(c["id"]), c["id"], adjusted_premium=15_500)
    check("Ajustar la prima exige justificación", r.status_code == 409, r.text)
    ok(decide(assignee(c["id"]), c["id"], adjusted_premium=15_500, justification="Recargo por panel PUR"))
    c = issued(c["id"])
    check("Aprobada por la suscriptora con prima ajustada", c["premium"] == 15_500, c["premium"])

    c = wait(launch("property_rare_activity"), "OFFER_SENT")
    found = c["data"]["enrichment"]
    check(
        "Actividad fuera de la tarifa: el agente consulta y las reglas la clasifican",
        found["research"]["end"] == "DONE" and found["activity"]["tariff_class"] == "oficina",
        found.get("research"),
    )
    calls = agents_used(c)
    check("...y cada elección del agente queda anotada", set(calls) == {"research-agent"}, calls)
    c = wait(launch("property_rare_hazard"), "PENDING_REVIEW")
    check("Actividad peligrosa: decide una persona", "Inspección desfavorable" in reasons(c), reasons(c))
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Sin sala separada para baterías"))
    switch("research-agent", True)
    c = wait(launch("property_rare_activity"), "PENDING_REVIEW")
    switch("research-agent", False)
    check("Investigación en pausa: decide una persona", "Kill Switch" in reasons(c), reasons(c))
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de la pausa"))

    c = wait(launch("property_injection"), "PENDING_REVIEW")
    check("Un prompt injection nunca se auto-aprueba", "prompt injection" in reasons(c), reasons(c))
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Documento manipulado"))

    c = wait(launch("property_high_sum"), "PENDING_REVIEW")
    first = assignee(c["id"])
    ok(decide(first, c["id"]))
    second = assignee(c["id"], after=first)
    r = decide(first, c["id"])
    check("Alta suma: la misma persona no firma dos veces", r.status_code == 409, r.text)
    ok(decide(second, c["id"]))
    issued(c["id"])
    check("Alta suma: ofrecida y emitida con dos firmas distintas", True)

    r = api(
        "carlos.qa",
        "POST",
        f"/qa/samples/{qa_case}/review",
        json={
            "verdict": "DISAGREE",
            "category": "RATING",
            "correct_route": "HUMAN_REVIEW",
            "comment": "Comprobación automática de la demo",
        },
    )
    golden = ok(api("carlos.qa", "GET", "/qa/golden-candidates"))
    check(
        "Una discrepancia de QA pasa a candidata del Golden Dataset",
        r.is_success and any(g["case_id"] == qa_case for g in golden),
        r.text,
    )
    return signed_policy


def readings() -> None:
    section("3. Lectura de documentos")
    c = wait(launch("claim_other_format"), "PENDING_REVIEW")
    check("Otro formato: leído con IA y a una persona", "no estándar" in reasons(c), reasons(c))
    used = [s["agent_id"] for s in c["data"]["extraction"]["steps"]]
    check(
        "...clasificado, leído y comprobado, cada paso con su versión anotada",
        [a for a in agents_used(c) if a not in ("privacy-agent", "mail-agent")]
        == ["classification-agent", *used]
        and used == ["ingestion-agent", "claims-agent", "verification-agent"],
        used,
    )
    path = f"/readings/{c['id']}/review"
    r = api("ana.underwriter", "POST", path, json={})
    check("Un rol ajeno no revisa la lectura", r.status_code == 403, r.text)
    r = api("laura.claims", "POST", path, json={"wrong": {"importe": "no es un importe"}})
    check("Una corrección no válida no se anota", r.status_code == 409, r.text)
    ok(api("laura.claims", "POST", path, json={"wrong": {"importe": "400,00 EUR"}}))
    c = poll(
        lambda: (x := case(c["id"]))["data"]["extraction"]["fields"]["importe"]["value"] == 400 and x,
        "recálculo tras revisar la lectura",
    )
    check("Revisar la lectura corrige el Expediente", c["amount"] == 250, c["amount"])
    r = api("laura.claims", "POST", path, json={})
    check("Una lectura se revisa una sola vez", r.status_code == 409, r.text)
    stored = next(x for x in ok(api("laura.claims", "GET", "/readings?limit=500")) if x["id"] == c["id"])
    check("Se guarda qué campo falló, no su valor", stored["review"]["wrong"] == ["importe"], stored)
    groups = ok(api("laura.claims", "GET", "/readings/summary"))
    mine = [g for g in groups if g["broker_id"] == c["broker_id"] and g["format"] == "OTHER"]
    check("El acierto sale por bróker y formato", mine and mine[0]["accuracy"] < 1, groups)
    ok(decide("laura.claims", c["id"], "REJECT", justification="Prueba de lectura"))

    c = wait(launch("property_changed"), "PENDING_REVIEW")
    check(
        "Formato cambiado: el motivo nombra la etiqueta", "Falta «Suma asegurada»" in reasons(c), reasons(c)
    )
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de lectura"))
    c = wait(launch("property_scanned"), "PENDING_REVIEW")
    check("Escaneado: leído con OCR", c["data"]["extraction"]["reading"]["ocr_pages"] == [1, 2, 3, 4])
    page = api("ana.underwriter", "GET", f"/cases/{c['id']}/pages/4.png?quote=Suma asegurada")
    check("...y se puede ver la página", page.is_success and page.content[:4] == b"\x89PNG", page.status_code)
    before = len(ok(api(READER, "GET", "/cases?limit=500")))
    pdf = api("ana.underwriter", "GET", f"/cases/{c['id']}/document.pdf").content
    r = ok(api("ana.underwriter", "POST", "/readings/preview", files={"file": ("a.pdf", pdf)}))
    after = len(ok(api(READER, "GET", "/cases?limit=500")))
    check("Probar un PDF no abre ningún Expediente", r["kind"] == "PROPERTY" and before == after, r["kind"])
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de lectura"))


def emails() -> None:
    section("3b. Solicitudes sin PDF")
    sender = "produccion@nortebrokers.example"
    for mail in ok(api(READER, "GET", "/sim/mailbox"))["emails"]:
        sent = send_email(sender, uuid.uuid4().hex, subject=mail["subject"], body=mail["body"])
        c = wait(opened(ok(sent)), "PENDING_REVIEW")
        check(
            f"Solo con el texto del correo: {mail['kind']} a una persona",
            c["kind"] == mail["kind"] and "sin PDF" in reasons(c),
            reasons(c),
        )
        ex = c["data"]["extraction"]
        cited = [f for f in ex["fields"].values() if f["value"] is not None]
        check("...cada dato con su cita", bool(cited) and all(f["verified"] for f in cited), cited)
        who = "laura.claims" if c["kind"] == "CLAIM" else assignee(c["id"])
        ok(decide(who, c["id"], "REJECT", justification="Prueba de correo sin PDF"))
    mail = next(m for m in ok(api(READER, "GET", "/sim/mailbox"))["emails"] if m["kind"] == "PROPERTY")
    body = re.sub(r"se dedica a [\w ]+", "se dedica a venta de petardos", mail["body"])
    c = wait(
        opened(ok(send_email(sender, uuid.uuid4().hex, subject=mail["subject"], body=body))), "PENDING_REVIEW"
    )
    check(
        "Una exclusión con otras palabras: la IA la entiende y se propone el rechazo",
        "petardos» como «pirotecnia»" in reasons(c) and "Propuesta de rechazo" in reasons(c),
        reasons(c),
    )
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Actividad excluida"))
    r = send_email(sender, uuid.uuid4().hex, subject="Hola", body="¿Comemos el jueves?")
    check("Un correo que no pide nada espera a una persona", ok(r)["status"] == "UNASSIGNED", r.text)
    mail = ok(r)["mail_id"]
    ok(api("ana.underwriter", "POST", f"/mails/{mail}/discard", json={"reason": "No es de un seguro"}))


def sample(name: str) -> tuple[str, bytes]:
    r = api(READER, "GET", f"/sim/samples/{name}")
    return name, r.content if r.is_success else ok(r)


def envelopes() -> None:
    section("3d. Varios documentos en un envío")
    c = wait(launch("claim_with_invoice", "SFTP"), "PAYMENT_PENDING", "PAID")
    types = [r["document"]["type"] for r in c["data"]["replies"]]
    check("SFTP: una carpeta es un solo Expediente", types == ["INVOICE", "NO_DATA"], types)
    check("...y la factura que coincide no frena el pago", c["route"] == "AUTO_APPROVE", reasons(c))
    c = wait(launch("life_medical_form", "API_DOC"), "PENDING_REVIEW")
    imc = c["data"]["extraction"]["fields"]["imc"]
    check("API: el dato que falta sale del cuestionario médico", imc["source"] == 1 and imc["verified"], imc)
    check("...y lo confirma una persona", "Confirma" in reasons(c) and "míralo" in reasons(c), reasons(c))
    who = assignee(c["id"])
    page = api(who, "GET", f"/cases/{c['id']}/pages/1.png", params={"source": 1, "quote": imc["quote"]})
    check("...con su página", page.content[:4] == b"\x89PNG", page.status_code)
    ok(decide(who, c["id"], "REJECT", justification="Prueba de varios documentos"))

    def with_form() -> tuple[dict[str, Any], dict[str, Any]]:
        files = [sample("04_life_auto_aprobable.pdf"), sample("92_health_questionnaire.pdf")]
        sent = ok(send_email("produccion@nortebrokers.example", uuid.uuid4().hex, files))
        c = wait(opened(sent), "PENDING_REVIEW")
        return c, c["data"]["replies"][0]["document"]

    c, form = with_form()
    how = form["sorting"]
    check(
        "Un cuestionario médico en inglés lo reconoce la IA",
        form["type"] == "MEDICAL" and how["by"] == "AI" and how["step"]["version"] == "v1",
        form,
    )
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de la Clasificación"))
    try:
        switch("classification-agent", True)
        c, form = with_form()
    finally:
        switch("classification-agent", False)
    check(
        "Clasificación en pausa: nadie lo adivina y lo mira una persona",
        form["type"] == "OTHER" and form["sorting"]["by"] == "NOBODY",
        form,
    )
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de la Clasificación"))

    names = (
        "19_life_con_cuestionario.pdf",
        "19b_cuestionario_medico.pdf",
        "06_claim_normal.pdf",
        "91_logo.png",
    )
    sender = "produccion@nortebrokers.example"
    r = ok(send_email(sender, uuid.uuid4().hex, [sample(n) for n in names]))
    check("Dos solicitudes en un correo: no se abre nada", r["status"] == "UNASSIGNED", r)
    path = f"/mails/{r['mail_id']}"
    ana, laura = ok(api("ana.underwriter", "GET", path)), ok(api("laura.claims", "GET", path))
    seen = [f["filename"] for f in laura["files"]]
    check("Siniestros no ve el cuestionario médico", seen == ["06_claim_normal.pdf"], seen)
    medical = next(f["number"] for f in ana["files"] if f["type"] == "MEDICAL")
    denied = api("laura.claims", "GET", f"{path}/files/{medical}.pdf")
    check("...ni lo puede abrir", denied.status_code == 403, denied.status_code)
    opened_by = {}
    for who, mail in (("ana.underwriter", ana), ("laura.claims", laura)):
        files = [f["number"] for f in mail["files"] if f["part"] is not None]
        body = {"parts": [{"files": files, "kind": next(f["kind"] for f in mail["files"])}]}
        ((opened_by[who]),) = ok(api(who, "POST", f"{path}/split", json=body))["cases"]
    kinds = [c["kind"] for c in opened_by.values()]
    check("Cada área confirma lo suyo y abre su Expediente", kinds == ["LIFE", "CLAIM"], kinds)
    left = ok(api("super.lectura", "GET", path))
    check("...y el correo sale de la bandeja", left["status"] == "ASSIGNED" and left["text"] is None, left)
    c = wait(opened_by["ana.underwriter"]["case_id"], "PENDING_REVIEW")
    check(
        "El Expediente de Life lleva sus documentos", len(c["data"]["replies"]) >= 1, c["data"].get("replies")
    )
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de varios documentos"))


def unreferenced() -> None:
    section("3c. Correos sin nuestra referencia")
    sender, nif = "produccion@nortebrokers.example", f"{random.randrange(10**8):08d}K"
    reference = f"NB-{random.randrange(10**6)}"
    text = (
        f"Seguro de vida\nNuestra referencia: {reference}\nTomador: Persona De Prueba\nNIF/CIF: {nif}\nEdad: 40\n"
        "Persona asegurada: Persona De Prueba\n"
        "Profesión: Docente\nÍndice de masa corporal: 22\nAntecedentes médicos: Ninguno\nCapital asegurado: 100.000 EUR"
    )

    def mail(body: str) -> dict[str, Any]:
        return ok(send_email(sender, uuid.uuid4().hex, subject="Datos de mi cliente", body=body))

    first = mail(text)["case_id"]
    c = wait(first, "PENDING_REVIEW", "WAITING_BROKER")
    check("Se guarda la referencia del bróker", c["broker_reference"] == reference, c["broker_reference"])
    r = mail(f"DNI {nif}, no fuma")
    check("Solo con el DNI, si no se había pedido el dato, elige una persona", r["status"] == "UNASSIGNED", r)
    seen = [m["id"] for m in ok(api("ana.underwriter", "GET", "/mails"))]
    others = [m["id"] for m in ok(api("laura.claims", "GET", "/mails"))]
    check("...en la bandeja de suscripción y no en la de siniestros", r["mail_id"] in seen, seen)
    check("...que no lo ve", r["mail_id"] not in others, others)
    hidden = api("admin.arch", "GET", f"/mails/{r['mail_id']}")
    check("...ni Gobierno IA", hidden.status_code == 403, hidden.text)
    if c["status"] == "PENDING_REVIEW":
        ok(decide(assignee(first), first, "REQUEST_INFO", justification="Falta un dato", fields=["fumador"]))
        wait(first, "WAITING_BROKER")
    joined = mail(f"Hola, sobre el cliente con DNI {nif}, fumador: No")
    check("Con el DNI y el dato pedido, se une solo", joined["case_id"] == first, joined)
    c = poll(
        lambda: (x := case(first))["status"] == "PENDING_REVIEW" and x["data"].get("replies") and x,
        "respuesta",
    )
    check("...y lo confirma una persona", "Respuesta del bróker" in reasons(c), reasons(c))
    why = next((e["details"]["reason"] for e in c["audit"] if e["event"] == "MAIL_MATCHED"), "")
    check("...con el motivo anotado", "mismo DNI o NIF" in why, why)
    ok(api("ana.underwriter", "POST", f"/mails/{r['mail_id']}/assign", json={"case_id": first}))
    c = poll(
        lambda: (x := case(first))["status"] == "PENDING_REVIEW" and len(x["data"]["replies"]) == 2 and x,
        "asignación",
    )
    check("El que esperaba se une a mano", any(e["event"] == "MAIL_ASSIGNED" for e in c["audit"]))
    again = mail(text + "\nFumador: No")
    check("La solicitud repetida no abre otro Expediente", again["status"] == "UNASSIGNED", again)
    ok(api("ana.underwriter", "POST", f"/mails/{again['mail_id']}/discard", json={"reason": "Repetida"}))
    ok(decide(assignee(first), first))
    c = issued(first)
    policy = next(p for p in ok(api("ana.underwriter", "GET", "/pas/policies")) if p["id"] == c["policy_id"])
    internal = policy["internal_ref"]
    check("La póliza lleva también su referencia interna", internal.startswith("PAS-"), policy)
    sent = " ".join(n["subject"] + n["body"] for n in c["notifications"])
    check("...que no sale en los avisos al bróker", policy["id"] in sent and internal not in sent, sent)


def endorsements() -> None:
    section("4. Suplementos")
    c = wait(launch("endorsement_auto"), "PENDING_SIGNATURE")
    end = c["data"]["endorsement_id"]
    check(
        "Suplemento auto-aprobado con diff contra el PAS", len(c["data"]["diff"]) >= 1, c["data"].get("diff")
    )
    before = http.get(f"{PAS}/policies/POL-2026-1002").json()["terms"]["suma_asegurada"]
    ok(api("ana.underwriter", "POST", f"/sim/sign/{end}", json={}))
    after = http.get(f"{PAS}/policies/POL-2026-1002").json()["terms"]["suma_asegurada"]
    check("La firma externa aplica el cambio a la póliza", after > before, (before, after))
    c = wait(launch("endorsement_review"), "PENDING_REVIEW")
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Falta informe de tasación"))
    wait(c["id"], "REJECTED")
    check("Aumento del 90 % escalado y rechazado por la suscriptora", True)
    text = "Póliza: POL-2026-1002\nCobertura adicional: Terremoto"
    sent = send_email("produccion@nortebrokers.example", uuid.uuid4().hex, subject="Suplemento", body=text)
    c = wait(opened(ok(sent)), "PENDING_REVIEW")
    check("Una cobertura que el ramo no ofrece la ve una persona", "Terremoto" in reasons(c), reasons(c))
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="El ramo no la ofrece"))


def claims() -> None:
    section("5. Siniestros, fraude y pagos")
    c = wait(launch("claim_unsigned"), "REJECTED")
    check("Póliza sin firmar: siniestro detenido", "sin firmar" in reasons(c), reasons(c))
    check("...sin llegar al motor de fraude", "fraud" not in c["data"])

    ok(api("david.finance1", "POST", "/sim/lose-next-bank-response"))
    c = wait(launch("claim_normal"), "PAID")
    pay = wait(f"payout-{c['id']}", "PAID")
    transfers = [
        t
        for t in ok(api("david.finance1", "GET", "/finance/transfers"))
        if t["idempotency_key"] == f"payout-{c['id']}-v1"
    ]
    check(
        "Respuesta bancaria perdida: se reintenta y hay una sola transferencia",
        len(transfers) == 1 and transfers[0]["replays"] >= 1 and pay["route"] == "AUTO_APPROVE",
        transfers,
    )
    c = wait(launch("claim_fraud", "SFTP"), "SIU")
    check(
        "Factura duplicada: semáforo rojo y derivación a SIU",
        c["data"]["fraud"]["level"] == "RED",
        c["data"].get("fraud"),
    )
    r = api(READER, "GET", f"/cases/payout-{c['id']}")
    check("...sin orden de pago", r.status_code == 404, r.status_code)

    c = launch("claim_four_eyes")
    pay = wait(f"payout-{c}", "PENDING_REVIEW")["id"]
    ok(decide("david.finance1", pay))
    r = decide("david.finance1", pay)
    check("4 ojos: approver_2 != approver_1", r.status_code == 409 and "otra persona" in r.text, r.text)
    ok(decide("elena.finance2", pay))
    wait(c, "PAID")
    check("4 ojos: pagado con dos firmantes", True)
    r = api("elena.finance2", "GET", "/finance/summary")
    check("Finanzas ve el tope diario y lo pagado hoy", r.status_code == 200 and r.json()["used"] > 0, r.text)

    c = wait(launch("claim_review"), "PENDING_REVIEW")
    ok(decide("laura.claims", c["id"], "REJECT", justification="Daño excluido en la póliza"))
    wait(c["id"], "REJECTED")
    check("Importe alto: rechazar no necesita límite para esa suma", True)


def premiums(policy: str) -> None:
    section("6. Conciliación de primas")
    ok(api("ana.underwriter", "POST", f"/sim/sign/{policy}", json={}))
    h = ok(api(READER, "GET", f"/policies/{policy}/history"))
    modes = {s["event"]: s["mode"] for s in h["steps"]}
    check(
        "Historial de la póliza: emisión automática, revisión de una persona y firma de un tercero",
        (modes.get("POLICY_SENT_TO_PAS"), modes.get("QA_DISAGREE"), modes.get("SIGNED"))
        == ("AUTOMATIC", "MANUAL", "EXTERNAL"),
        modes,
    )
    c = wait(launch("premium_confirmed"), "PREMIUM_PAID")
    row = http.get(f"{PAS}/policies/{c['policy_id']}").json()
    check("Cobro confirmado y PAS actualizado", row["premium_paid_at"] is not None, row["status"])

    c = wait(launch("premium_in_transit", "API_JSON"), "IN_TRANSIT")
    ok(api("david.finance1", "POST", f"/sim/confirm-transfer/{c['policy_id']}"))
    wait(c["id"], "PREMIUM_PAID")
    check("En tránsito: el workflow espera y despierta al confirmar el banco", True)

    # Garantiza una prima con importe suficiente para simular el descuadre.
    big = wait(launch("property_low_confidence"), "PENDING_REVIEW")
    ok(decide(assignee(big["id"]), big["id"]))
    big = issued(big["id"])
    ok(api("ana.underwriter", "POST", f"/sim/sign/{big['policy_id']}", json={}))
    c = wait(launch("premium_mismatch"), "PENDING_REVIEW")
    check("Descuadre de -150 EUR a la cola de Finanzas", "-150,00" in reasons(c), reasons(c))
    ok(decide("elena.finance2", c["id"], "REJECT", justification="Se reclama la diferencia al bróker"))
    wait(c["id"], "REJECTED")


def kill_switches() -> None:
    section("7. Kill Switch en tiempo real")
    try:
        switch("matching-agent", True)
        c = wait(launch("property_auto"), "PENDING_REVIEW")
        check("Encaje en pausa: decide una persona", "la IA no ha podido decir" in reasons(c), reasons(c))
        ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de la pausa"))
        switch("property-uw-agent", True)
        c = wait(launch("property_auto"), "PENDING_REVIEW")
        check("Property en pausa: a cola manual y sin llamar al agente", c["llm_calls"] == [], c["llm_calls"])
        fields = {"tomador": "Carga Manual SL", "suma_asegurada": "500.000 EUR"}
        ok(api(assignee(c["id"]), "POST", f"/cases/{c['id']}/corrections", json={"fields": fields}))
        c = poll(lambda: (x := case(c["id"]))["title"] == "Carga Manual SL" and x, "recálculo tras corregir")
        r = decide(assignee(c["id"]), c["id"])
        check("No se aprueba con datos críticos vacíos", r.status_code == 409, r.text)
        ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de Kill Switch"))
    finally:
        switch("matching-agent", False)
        switch("property-uw-agent", False)
    try:
        switch("finance-payout-agent", True)
        pay = wait(f"payout-{launch('claim_normal')}", "PENDING_REVIEW")
        check("Pagos en pausa: hasta el importe bajo pasa por 4 ojos", "Kill Switch" in reasons(pay))
        ok(decide("david.finance1", pay["id"], "REJECT", justification="Prueba de Kill Switch"))
    finally:
        switch("finance-payout-agent", False)


def security() -> None:
    section("8. Seguridad y RGPD")
    pdf = b"%PDF-1.4 falso"
    form = {"sender": "ventas@desconocido.example", "message_id": "x", "spf": "pass", "dkim": "pass"}
    r = api("ana.underwriter", "POST", "/ingest/email", data=form, files={"file": ("a.pdf", pdf)})
    check("Correo sin DMARC rechazado", r.status_code == 403 and "DMARC" in r.text, r.text)
    r = api(
        "ana.underwriter",
        "POST",
        "/ingest/email",
        data=form | {"dmarc": "pass"},
        files={"file": ("a.pdf", pdf)},
    )
    check("Remitente no registrado rechazado", r.status_code == 403, r.text)
    r = api(
        "ana.underwriter",
        "POST",
        "/ingest/documents",
        data={"broker_id": "BRK-ATLAS"},
        files={"file": ("a.pdf", pdf)},
    )
    check("PDF dañado rechazado", r.status_code == 422, r.text)

    nif = f"{random.randrange(10**8):08d}K"
    body = {
        "kind": "LIFE",
        "broker_id": "BRK-ATLAS",
        "data": {
            "tomador": "Persona De Prueba", "nif": nif, "edad": 40, "profesion": "Docente",
            "fumador": False, "imc": 22.0, "antecedentes": "Ninguno", "capital": 100000,
            "persona_asegurada": "Persona De Prueba",
        },
    }  # fmt: skip
    key = {"Idempotency-Key": f"demo-{nif}"}
    headers = {"Authorization": f"Bearer {tokens['ana.underwriter']}"} | key
    first = ok(http.post(f"{GATEWAY}/ingest/submissions", json=body, headers=headers))
    again = ok(http.post(f"{GATEWAY}/ingest/submissions", json=body, headers=headers))
    check("Reenvío con la misma Idempotency-Key: un solo expediente", first["case_id"] == again["case_id"])
    c = issued(first["case_id"])
    proof = ok(api(READER, "GET", f"/governance/encryption/{c['id']}"))
    check("Event History cifrado y legible con clave", proof["readable"] and nif in proof["plaintext"], proof)
    proof = ok(api("admin.arch", "GET", f"/governance/encryption/{c['id']}"))
    check("...pero Gobierno IA no ve el contenido", proof["readable"] and not proof["plaintext"], proof)
    r = api("laura.claims", "POST", f"/governance/customers/{c['customer_ref']}/shred")
    check("Solo Gobierno puede borrar un cliente", r.status_code == 403, r.status_code)
    poll(lambda: case(c["id"])["archived_at"], "archivo WORM")
    check("Historial archivado en el bucket WORM", True)
    ok(api("admin.arch", "POST", f"/governance/customers/{c['customer_ref']}/shred"))
    proof = ok(api(READER, "GET", f"/governance/encryption/{c['id']}"))
    check("Crypto-shredding: el historial queda ilegible", not proof["readable"], proof)


def visibility() -> None:
    section("9. Qué ve cada persona")
    c = wait(launch("property_low_confidence"), "PENDING_REVIEW")
    policy = "POL-2026-1001"
    for path in (f"/cases/{c['id']}", "/cases", "/pas/policies", f"/policies/{policy}/history", "/readings",
                 "/finance/transfers", "/qa/samples", "/sim/pending"):  # fmt: skip
        hidden, seen = api("admin.arch", "GET", path), api(READER, "GET", path)
        check(
            f"{path}: Gobierno IA no, el superusuario sí",
            (hidden.status_code, seen.status_code) == (403, 200),
            (hidden.status_code, seen.status_code),
        )
    for path in ("/governance/agents", "/governance/audit", "/rules", "/qa/kpis"):
        check(f"{path}: el superusuario también lo ve", api(READER, "GET", path).is_success)
    r = decide(READER, c["id"])
    check("El superusuario no puede aprobar", r.status_code == 403 and "gestiona usuarios" in r.text, r.text)
    r = api(READER, "PUT", "/governance/kill-switches/property-uw-agent", json={"engaged": True})
    check("...ni pausar un agente", r.status_code == 403, r.text)
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de permisos"))


def governance() -> None:
    section("10. Gobierno IA")
    agent = next(
        a for a in ok(api("admin.arch", "GET", "/governance/agents")) if a["agent_id"] == "property-uw-agent"
    )
    active = next(v for v in agent["versions"] if v["status"] == "active")
    risky = {**active["thresholds"], "min_confidence": 0.5}
    path = "/governance/agents/property-uw-agent"
    draft = ok(
        api(
            "admin.arch",
            "POST",
            f"{path}/drafts",
            json={
                "thresholds": risky,
                "prompt_template": active["prompt_template"],
                "notes": "Borrador peligroso creado por make demo",
            },
        )
    )
    report = ok(api("admin.arch", "POST", f"{path}/versions/{draft['version']}/evaluate"))["evaluation"]
    check("El Golden Dataset detecta un borrador que relaja umbrales", not report["passed"], report)
    r = api("admin.arch", "POST", f"{path}/versions/{draft['version']}/promote")
    check("...y bloquea su promoción", r.status_code == 409, r.text)
    path = "/governance/agents/endorsement-agent"
    agent = next(
        a for a in ok(api("admin.arch", "GET", "/governance/agents")) if a["agent_id"] == "endorsement-agent"
    )
    active = next(v for v in agent["versions"] if v["status"] == "active")
    body = {k: active[k] for k in ("thresholds", "prompt_template")} | {"notes": "Borrador sin casos propios"}
    draft = ok(api("admin.arch", "POST", f"{path}/drafts", json=body))
    report = ok(api("admin.arch", "POST", f"{path}/versions/{draft['version']}/evaluate"))["evaluation"]
    path = "/governance/agents/research-agent"
    agent = next(
        a for a in ok(api("admin.arch", "GET", "/governance/agents")) if a["agent_id"] == "research-agent"
    )
    active = next(v for v in agent["versions"] if v["status"] == "active")
    body = {k: active[k] for k in ("thresholds", "prompt_template")}
    for limit, passes in ((8, True), (2, False)):
        limits = body["thresholds"] | {"max_lookups": limit}
        draft = ok(api("admin.arch", "POST", f"{path}/drafts", json=body | {"thresholds": limits}))
        found = ok(api("admin.arch", "POST", f"{path}/versions/{draft['version']}/evaluate"))["evaluation"]
        check(
            f"Investigación con {limit} consultas: {'apta' if passes else 'bloqueada'}",
            found["passed"] == passes,
            found,
        )
    check("Un agente sin casos en el Golden Dataset no se puede promocionar", not report["passed"], report)


def model_trials() -> None:
    """El modo de pruebas: apagado no deja pasar nada; encendido, no toca la versión activa."""
    path = "/governance/agents/claims-agent/trial"
    on = ok(api("admin.arch", "GET", "/governance/runtime"))["playground"]
    r = api("admin.arch", "POST", path, json={"provider": "mock", "model": "inventor"})
    if not on:
        check(
            "Sin el modo de pruebas, nadie usa un modelo simulado con defectos", r.status_code == 409, r.text
        )
        return
    ok(r)
    seen = ok(api("ana.underwriter", "GET", "/governance/trials"))
    check("El modelo en pruebas se avisa a todo el mundo", seen[0]["model"] == "inventor", seen)
    agent = next(
        a for a in ok(api("admin.arch", "GET", "/governance/agents")) if a["agent_id"] == "claims-agent"
    )
    active = next(v for v in agent["versions"] if v["status"] == "active")
    check("...y la versión activa sigue siendo la misma", active["model"] != "inventor", active)
    ok(api("admin.arch", "DELETE", path))
    check("Al terminar, no queda ninguno en pruebas", ok(api(READER, "GET", "/governance/trials")) == [])


def golden_cases() -> None:
    section("11. Casos guardados en el Golden Dataset")
    agent = next(
        a for a in ok(api("admin.arch", "GET", "/governance/agents")) if a["agent_id"] == "property-uw-agent"
    )
    active = next(v for v in agent["versions"] if v["status"] == "active")
    body = {k: active[k] for k in ("thresholds", "prompt_template")} | {"notes": "Igual que la activa"}
    versions = "/governance/agents/property-uw-agent"
    draft = ok(api("admin.arch", "POST", f"{versions}/drafts", json=body))["version"]

    def evaluate() -> dict[str, Any]:
        return ok(api("admin.arch", "POST", f"{versions}/versions/{draft}/evaluate"))["evaluation"]

    check("Un borrador igual que la versión activa supera la evaluación", evaluate()["passed"])
    c = issued(launch("property_auto"))
    read = {k: f["value"] for k, f in c["data"]["extraction"]["fields"].items()}
    critical = [s["name"] for s in c["field_specs"] if s["critical"]]
    case_ = {
        "title": f"{read['tomador']} pedía una inspección previa",
        "route": "HUMAN_REVIEW",
        "fields": {k: str(read[k]) for k in critical},
    }
    path = f"/qa/cases/{c['id']}/golden"
    r = api("ana.underwriter", "POST", f"{path}/preview", json=case_)
    check("Solo suscripción sénior guarda casos", r.status_code == 403, r.text)
    shown = ok(api("carlos.qa", "POST", f"{path}/preview", json=case_))
    check("La vista previa avisa de que la versión activa lo falla", not shown["today"]["ok"], shown["today"])
    r = api("carlos.qa", "POST", path, json=case_ | {"seen": "otra"})
    check("No se guarda un texto que nadie ha revisado", r.status_code == 409, r.text)
    saved = ok(api("carlos.qa", "POST", path, json=case_ | {"seen": shown["seen"]}))
    try:
        listed = ok(api("admin.arch", "GET", "/qa/golden-cases"))
        text = str(next(g for g in listed if g["id"] == saved["id"]))
        personal = [read["tomador"], read["nif"], read["direccion"], c["id"], "600 123 456"]
        check("El caso guardado no identifica al cliente", not [p for p in personal if p in text], text)
        r = api("admin.arch", "POST", f"{versions}/versions/{draft}/promote")
        check(
            "Una evaluación anterior al caso ya no vale",
            r.status_code == 409 and saved["id"] in r.text,
            r.text,
        )
        report = evaluate()
        check(
            "El caso guardado bloquea la versión que lo falla",
            saved["id"] in report["unsafe_approvals"],
            report,
        )
        r = api("admin.arch", "POST", f"/qa/golden-cases/{saved['id']}/withdraw", json={"reason": "Estorba"})
        check("Gobierno IA no puede quitar el caso que le bloquea", r.status_code == 403, r.text)
    finally:
        body = {"reason": "Creado por make demo"}
        ok(api("carlos.qa", "POST", f"/qa/golden-cases/{saved['id']}/withdraw", json=body))
    check("Al retirarlo, el borrador vuelve a superar la evaluación", evaluate()["passed"])


def company_rules() -> None:
    section("12. Reglas de la Compañía")

    def version(name: str) -> dict[str, Any]:
        return ok(api("carlos.qa", "GET", f"/rules/versions/{name}"))

    def draft(content: dict[str, Any], notes: str, who: str = "carlos.qa") -> str:
        body = {"content": content, "notes": notes}
        return ok(api(who, "POST", "/rules/drafts", json=body))["version"]

    def evaluate(name: str) -> dict[str, Any]:
        return ok(api("carlos.qa", "POST", f"/rules/versions/{name}/evaluate"))["evaluation"]

    def approve(who: str, name: str, **body: Any) -> httpx.Response:
        return api(who, "POST", f"/rules/versions/{name}/approve", json=body)

    def publish(name: str, **body: Any) -> None:
        """Cambian dos áreas: hace falta el sénior de cada una."""
        ok(approve("marta.senior", name, **body))
        ok(approve("pablo.finance", name, **body))

    def policy_of(case_id: str) -> tuple[str, float]:
        c = issued(case_id)
        row = http.get(f"{PAS}/policies/{c['policy_id']}").json()
        return row["rules_version"], row["deductible"]

    before = ok(api("carlos.qa", "GET", "/rules"))["active"]
    content = version(before)["content"]
    old = line_of(content, "property")["condiciones"]["franquicia"]
    changed = copy.deepcopy(content)
    line_of(changed, "property")["condiciones"]["franquicia"] = old + 50
    changed["pagos"]["condiciones"]["tope_diario"] -= 1000
    r = api("ana.underwriter", "POST", "/rules/drafts", json={"content": changed})
    check("Una suscriptora no cambia las reglas", r.status_code == 403, r.text)
    bad = copy.deepcopy(changed)
    line_of(bad, "property")["criterios"][0]["si"][0]["dato"] = "color"
    r = api("carlos.qa", "POST", "/rules/drafts", json={"content": bad})
    check(
        "Una regla sobre un dato que no existe se rechaza", r.status_code == 422 and "color" in r.text, r.text
    )
    waiting = wait(launch("property_low_confidence"), "PENDING_REVIEW")
    moved = wait(launch("property_low_confidence"), "PENDING_REVIEW")
    new = draft(changed, "Franquicia +50 EUR y menos tope diario, creado por make demo")
    check("Un borrador no toca las reglas en vigor", version(before)["status"] == "active")
    check("Sin evaluar no se aprueba", approve("marta.senior", new).status_code == 409)
    report = evaluate(new)
    check(
        "La evaluación dice qué Expedientes cambiarían",
        report["passed"] and report["impact"]["kinds"],
        report,
    )
    check("Quien las escribe no las aprueba", approve("carlos.qa", new).status_code == 409)
    check("Gobierno IA no aprueba las reglas de un ramo", approve("nuria.gov", new).status_code == 403)
    check("El sénior de siniestros no aprueba las de pagos", approve("rosa.claims", new).status_code == 403)
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    ok(approve("marta.senior", new, effective_at=tomorrow))
    check("Faltan las de pagos: no rigen", version(new)["needs"] == ["pagos"])
    ok(approve("pablo.finance", new))
    check("Con fecha, quedan programadas", version(new)["status"] == "scheduled")
    ok(api("carlos.qa", "POST", f"/rules/versions/{new}/cancel", json={"reason": "Creado por make demo"}))
    evaluate(new)
    publish(new)
    try:
        check("La póliza nueva guarda sus reglas", policy_of(launch("property_auto")) == (new, old + 50))
        ok(decide(assignee(waiting["id"]), waiting["id"]))
        check(
            "El Expediente que ya estaba abierto sigue con las suyas",
            policy_of(waiting["id"]) == (before, old),
        )
        body = {"reason": "Creado por make demo"}
        r = api("ana.underwriter", "POST", f"/cases/{moved['id']}/rules", json=body)
        check("Solo un sénior lo pasa a las nuevas", r.status_code == 403, r.text)
        ok(api("carlos.qa", "POST", f"/cases/{moved['id']}/rules", json=body))
        poll(
            lambda: ok(api("carlos.qa", "GET", f"/cases/{moved['id']}"))["rules_version"] == new,
            "reglas nuevas",
            30,
        )
        wait(moved["id"], "PENDING_REVIEW")
        ok(decide(assignee(moved["id"]), moved["id"]))
        check("...y entonces se emite con ellas", policy_of(moved["id"]) == (new, old + 50))
    finally:
        body = {"notes": "Vuelta a las reglas anteriores, creado por make demo"}
        back = ok(api("carlos.qa", "POST", f"/rules/versions/{before}/restore", json=body))["version"]
        evaluate(back)
        publish(back)
    check("Volver atrás es una versión nueva con el contenido anterior", version(back)["content"] == content)
    manual = ("manual.md", b"1. Multirriesgo Property\n\nLa franquicia general es de 180 euros.\n")
    found = ok(api("carlos.qa", "POST", "/rules/proposals", files={"file": manual}))
    quoted = [p for p in found["proposals"] if "180 euros" in p["quote"]]
    check("La IA propone reglas de un manual, con su cita", bool(quoted), found)
    check("...y no cambia nada por su cuenta", version(back)["status"] == "active")
    company_tool(content)


def company_tool(content: dict[str, Any]) -> None:
    """Catastro es una Herramienta: un servicio aparte que se prueba de verdad antes de aprobarlo."""

    def with_tool(**over: Any) -> dict[str, Any]:
        body = copy.deepcopy(content)
        body["herramientas"]["lista"][0] |= over
        body = {"content": body, "notes": "Herramienta cambiada, creado por make demo"}
        row = ok(api("carlos.qa", "POST", "/rules/drafts", json=body))
        return ok(api("carlos.qa", "POST", f"/rules/versions/{row['version']}/evaluate"))

    tool = content["herramientas"]["lista"][0]
    broken = with_tool(url="http://nadie:8010/consulta")
    check("Una herramienta que no contesta no se puede aprobar", not broken["evaluation"]["passed"], broken)
    good = with_tool(segundos=tool["segundos"] + 1)
    check("Al evaluar se llama a la herramienta", good["evaluation"]["tools"][0]["ok"], good["evaluation"])
    path = f"/rules/versions/{good['version']}/approve"
    needs = ok(api("marta.senior", "POST", path, json={}))["needs"]
    check("La aprueba el sénior del ramo que la usa, y falta Gobierno IA", needs == ["herramientas"], needs)
    done = ok(api("nuria.gov", "POST", path, json={}))
    check("...y con Gobierno IA entra en vigor", done["status"] == "active", done["status"])


def learning() -> None:
    section("Aprender de las correcciones")
    senior, other = "carlos.qa", "marta.senior"
    c = wait(launch("property_two_sums"), "PENDING_REVIEW")
    right = c["data"]["extraction"]["fields"]["suma_asegurada"]["value"]
    right = right if right > 500_000 else right * 4  # si la indicación ya está en vigor, la IA acierta
    body = {"fields": {"suma_asegurada": str(right)}, "cause": "MISREAD"}
    ok(api(assignee(c["id"]), "POST", f"/cases/{c['id']}/corrections", json=body))
    found = ok(api(senior, "POST", "/learning/groups"))
    mine = [g for g in found["groups"] if any(x.get("case_id") == c["id"] for x in g["corrections"])]
    loose = [x for x in found["ungrouped"] if x.get("case_id") == c["id"]]
    # En la segunda vuelta la indicación ya está en vigor, y la IA lee bien.
    check("Una corrección con su motivo queda anotada", bool(mine or loose), found["ungrouped"][:2])
    few = next((g for g in found["groups"] if g["status"] == "COLLECTING"), None)
    if few:
        check("Con pocas no se aprende",
              api(senior, "POST", f"/learning/groups/{few['id']}/propose", json={}).status_code == 409)  # fmt: skip
    # Repetido el recorrido, es un fallo cuyo cambio se quitó.
    enough = [
        g for g in found["groups"] if g["field"] == "suma_asegurada" and g["status"] in ("READY", "REVERTED")
    ]
    ready = max(enough, key=lambda g: len(g["corrections"]), default=None)
    if ready is None:
        return
    group = ok(api(senior, "POST", f"/learning/groups/{ready['id']}/propose", json={}))
    version = group["draft"]["version"]
    check(
        "La IA propone un cambio, y queda como borrador", group["draft"]["status"] == "draft", group["change"]
    )
    row = ok(api(senior, "POST", f"/rules/versions/{version}/evaluate"))
    exam = row["evaluation"]["learning"]
    check("Acierta los documentos que no había visto", exam["passed"] and row["evaluation"]["passed"], exam)
    check("No lo aprueba quien lo ha pedido",
          api(senior, "POST", f"/rules/versions/{version}/approve", json={}).status_code == 409)  # fmt: skip
    ok(api(other, "POST", f"/rules/versions/{version}/approve", json={}))
    again = wait(launch("property_two_sums"), "PENDING_REVIEW")
    value = again["data"]["extraction"]["fields"]["suma_asegurada"]["value"]
    check("La siguiente solicitud como esa ya se lee bien", value == right, value)
    back = ok(api(senior, "POST", f"/learning/groups/{group['id']}/revert"))["version"]
    ok(api(senior, "POST", f"/rules/versions/{back}/evaluate"))
    ok(api(other, "POST", f"/rules/versions/{back}/approve", json={}))
    now = next(g for g in ok(api(senior, "GET", "/learning"))["groups"] if g["id"] == group["id"])
    check("El cambio se puede quitar", now["status"] == "REVERTED", now["status"])


def configurable_lines() -> None:
    """Todo lo de aquí se hace con datos: ni la plataforma ni sus workflows saben qué es un dron."""
    section("13. Ramos")
    c = issued(launch("ciber_auto"))
    asked = c["data"]["enrichment"]["lookups"]
    check(
        "Ciber: se consulta el dominio y la siniestralidad",
        set(asked) == {"dominio", "siniestralidad"},
        asked,
    )
    check("...y se aprueba solo, con la prima de sus reglas", c["route"] == "AUTO_APPROVE", c["route"])
    c = wait(launch("ciber_unanswered"), "WAITING_BROKER")
    check(
        "Se pide al bróker el dato propio que falta",
        c["data"]["review"]["gaps"]["ask"] == ["copias"],
        c["data"],
    )
    c = wait(launch("ciber_claim"), "PAID")
    cover = c["data"]["coverage"]
    check("Siniestro de Ciber pagado sin la franquicia", cover["payable"] == cover["claimed"] - 500, cover)
    c = wait(launch("ciber_claim_no_invoice"), "PENDING_REVIEW")
    check("Sin la factura que exige el ramo, lo ve una persona", "actura" in reasons(c), reasons(c))

    def content_of(version: str) -> dict[str, Any]:
        return ok(api("carlos.qa", "GET", f"/rules/versions/{version}"))["content"]

    def publish(content: dict[str, Any], notes: str) -> dict[str, Any]:
        body = {"content": content, "notes": notes}
        name = ok(api("carlos.qa", "POST", "/rules/drafts", json=body))["version"]
        row = ok(api("carlos.qa", "POST", f"/rules/versions/{name}/evaluate"))
        check(f"{notes}: supera la evaluación", row["evaluation"]["passed"], row["evaluation"])
        ok(api("marta.senior", "POST", f"/rules/versions/{name}/approve", json={}))
        return ok(api("rosa.claims", "POST", f"/rules/versions/{name}/approve", json={}))

    def submit(kind: str) -> httpx.Response:
        nif = f"B{random.randrange(10**8):08d}"
        data = {
            "tomador": "Vuelos De Prueba SL", "nif": nif, "suma_asegurada": 200000, "sector": "Comercio",
            "facturacion": 900000, "web": "vuelos.example", "doble_factor": True, "copias": "diarias",
        }  # fmt: skip
        headers = {"Authorization": f"Bearer {tokens['ana.underwriter']}", "Idempotency-Key": f"demo-{nif}"}
        body = {"kind": kind, "broker_id": "BRK-ATLAS", "data": data}
        return http.post(f"{GATEWAY}/ingest/submissions", json=body, headers=headers)

    before = content_of(ok(api("carlos.qa", "GET", "/rules"))["active"])
    check("Un ramo que no existe se rechaza", submit("DRONES").status_code == 422)
    drones = copy.deepcopy(line_of(before, "ciber"))
    drones |= {
        "id": "drones",
        "nombre": "Drones",
        "descripcion": "Seguro de vuelo de drones de uso profesional",
        "titulos": ["seguro para mis drones"],
        "palabras": ["aeronave no tripulada", "licencia de vuelo"],
    }
    drones["condiciones"]["automatico_hasta"] = 100000
    # Las reglas exigen al menos un caso que acabe aprobado.
    drones["pruebas"]["casos"][0]["datos"]["suma_asegurada"] = 90000
    # Con otro límite automático, los casos de Ciber que salían solos los ve una persona.
    trial = {**before, "ramos": [*before["ramos"], drones]}
    tried = ok(api("carlos.qa", "POST", "/rules/try", json={"content": trial}))["own"]
    got = {t["id"]: t for t in tried if t["section"] == "drones"}
    for example in drones["pruebas"]["casos"]:
        example["esperado"] = {"decision": got[example["id"]]["got"], "prima": got[example["id"]]["premium"]}
    row = publish(trial, "Ramo «Drones», creado por make demo")
    check("Un ramo nuevo entra en vigor sin desplegar nada", row["status"] == "active", row["status"])
    try:
        c = wait(ok(submit("DRONES"))["case_id"], "PENDING_REVIEW")
        check("Nadie lo tiene autorizado: queda sin asignar", c["assigned_to"] is None, c["assigned_to"])
        r = decide("marta.senior", c["id"])
        check("...y nadie lo decide", r.status_code == 403, r.text)
        limit = {"limit": 500000, "reason": "Creado por make demo"}
        ok(api("admin.arch", "PUT", "/team/marta.senior/limits/DRONES", json=limit))
        c = wait(ok(submit("DRONES"))["case_id"], "PENDING_REVIEW")
        check("Con límite, le llega a esa persona", assignee(c["id"]) == "marta.senior", c["assigned_to"])
        ok(decide("marta.senior", c["id"]))
        check("...y se emite", issued(c["id"])["policy_id"] is not None)
    finally:
        publish(before, "Retirada de «Drones», creada por make demo")
    check("Retirado, ya no se acepta", submit("DRONES").status_code == 422)


def team() -> None:
    section("14. Reparto y autorizaciones")

    def members() -> dict[str, dict[str, Any]]:
        return {m["username"]: m for m in ok(api("admin.arch", "GET", "/team"))["members"]}

    c = wait(launch("life_review"), "PENDING_REVIEW")
    who, people = c["assigned_to"], members()
    check("Life solo llega a quien tiene límite en Life", people[who]["limits"]["LIFE"] >= c["amount"], who)
    r = decide("carlos.qa", c["id"], "REJECT", justification="Prueba")
    check(
        "Un sénior con límite 0 en Life no decide", r.status_code == 403 and "autorización" in r.text, r.text
    )
    r = api("carlos.qa", "POST", f"/cases/{c['id']}/assignee", json={"reason": "Prueba"})
    check("...ni reasigna un expediente de Life", r.status_code == 403, r.text)
    other = next(u for u, m in people.items() if m["limits"].get("LIFE", 0) >= c["amount"] and u != who)
    r = decide(other, c["id"], "REJECT", justification="Prueba")
    check("Quien no es su Responsable no decide", r.status_code == 409 and "asignado a" in r.text, r.text)
    r = api("ana.underwriter", "POST", f"/cases/{c['id']}/assignee", json={"to": other, "reason": "Prueba"})
    check("Solo un sénior reasigna", r.status_code == 403, r.text)
    boss = "lucia.vida"
    ok(api(boss, "POST", f"/cases/{c['id']}/assignee", json={"to": other, "reason": "Reparto de prueba"}))
    check("Un sénior autorizado lo reasigna", assignee(c["id"], after=who) == other)

    before = people[other]["limits"]["LIFE"]
    path = f"/team/{other}/limits/LIFE"
    r = api(boss, "PUT", path, json={"limit": 1, "reason": "Prueba"})
    check("Suscripción no fija límites", r.status_code == 403, r.text)
    ok(api("admin.arch", "PUT", path, json={"limit": 0, "reason": "Creado por make demo"}))
    try:
        r = decide(other, c["id"], "REJECT", justification="Prueba")
        check("Quitarle el límite vale para lo que ya tenía asignado", r.status_code == 403, r.text)
    finally:
        ok(api("admin.arch", "PUT", path, json={"limit": before, "reason": "Vuelta al límite anterior"}))
    ok(decide(other, c["id"], "REJECT", justification="Prueba de reparto"))
    done = wait(c["id"], "REJECTED")
    signed = [e["actor"] for e in done["audit"] if e["event"] == "HUMAN_REJECT"]
    check("La decisión queda a nombre de la persona", signed == [other], signed)

    c = wait(launch("claim_review"), "PENDING_REVIEW")
    limits, amount = members(), c["data"]["review"]["amount"]
    r = decide("laura.claims", c["id"])
    check(
        "Siniestros: no se aprueba por encima del límite", r.status_code == 403 and "hasta" in r.text, r.text
    )
    check("...y la demo lo comprueba de verdad", limits["laura.claims"]["limits"]["CLAIM"] < amount, amount)
    r = decide("sergio.finance3", c["id"], "REJECT", justification="Prueba")
    check("Finanzas no decide un siniestro", r.status_code == 403, r.text)
    ok(decide("hugo.claims", c["id"]))
    pay = wait(f"payout-{c['id']}", "PENDING_REVIEW")
    path = "/team/david.finance1/limits/PAYOUT"
    before = limits["david.finance1"]["limits"]["PAYOUT"]
    ok(decide("elena.finance2", pay["id"]))
    ok(api("admin.arch", "PUT", path, json={"limit": 1, "reason": "Creado por make demo"}))
    try:
        r = decide("david.finance1", pay["id"])
        check("Pagos: la segunda firma también cubre el importe entero", r.status_code == 403, r.text)
    finally:
        ok(api("admin.arch", "PUT", path, json={"limit": before, "reason": "Vuelta al límite anterior"}))
    ok(decide("sergio.finance3", pay["id"]))
    paid = wait(c["id"], "PAID")
    check("...y se paga con dos firmas con límite", paid["status"] == "PAID")
    c = wait(launch("premium_mismatch"), "PENDING_REVIEW")
    r = decide("sergio.finance3", c["id"], "REJECT", justification="Prueba")
    check(
        "Primas: con límite 0 tampoco se rechaza", r.status_code == 403 and "autorización" in r.text, r.text
    )
    ok(decide("david.finance1", c["id"], "REJECT", justification="Prueba de límites"))

    c = wait(launch("life_excluded"), "PENDING_REVIEW")
    check(
        "Life: una exclusión propone rechazar, no rechaza", "Propuesta de rechazo" in reasons(c), reasons(c)
    )
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Edad fuera de la suscripción"))
    wait(c["id"], "REJECTED")
    c = issued(launch("property_auto"))
    rules = c["data"]["automatic"]["rules"]
    check(
        "Una aprobación automática nombra al responsable de sus reglas",
        all(r["responsible"] for r in rules),
        rules,
    )


def accounts() -> None:
    section("15. Usuarios")
    who = f"irene.gil{uuid.uuid4().hex[:6]}"  # un usuario borrado no libera su nombre
    new = {"username": who, "name": "Irene Gil", "title": "Suscriptora", "profile": "underwriter"}
    r = api("admin.arch", "POST", "/users", json=new)
    check("Solo el superusuario crea usuarios", r.status_code == 403, r.text)
    ok(api(READER, "POST", "/users", json=new))
    try:
        r = api(who, "GET", "/cases?limit=1")
        check("La persona nueva entra", r.is_success, r.text)
        c = wait(launch("property_low_confidence"), "PENDING_REVIEW")
        r = decide(who, c["id"])
        check("...sin límite no decide nada", r.status_code == 403 and "autorización" in r.text, r.text)
        boss = c["assigned_to"]
        r = api(READER, "DELETE", f"/users/{boss}")
        check("No se borra a quien tiene expedientes pendientes", r.status_code == 409, r.text)
        ok(decide(boss, c["id"], "REJECT", justification="Prueba de usuarios"))
        r = api(READER, "DELETE", f"/users/{READER}")
        check("El superusuario no se borra a sí mismo", r.status_code == 403, r.text)
    finally:
        ok(api(READER, "DELETE", f"/users/{who}"))
    r = api(who, "GET", "/cases?limit=1")
    check("Borrada, su sesión abierta deja de valer", r.status_code == 401, r.text)


def missing_data() -> None:
    section("16. Datos que faltan")
    c = wait(launch("life_unanswered"), "WAITING_BROKER")
    asked = c["data"]["request"]
    check("Falta un dato: se pide solo y sin pasar por la cola", asked["automatic"] and not c["queue"], asked)
    check("...con la referencia y sin prima", c["id"] in asked["text"] and c["premium"] is None, asked)
    r = decide(assignee(c["id"]), c["id"])
    check("...y no se puede aprobar mientras tanto", r.status_code == 409, r.text)
    before = case(c["id"])
    path = f"/cases/{c['id']}/questions"
    told = ok(api(assignee(c["id"]), "POST", path, json={"text": "¿Qué falta?"}))
    cited = [q["quote"] for x in told["statements"] for q in x["quotes"]]
    check("Se pregunta «¿Qué falta?» y contesta con citas", any("Fumador" in q for q in cited), told)
    told = ok(api(assignee(c["id"]), "POST", path, json={"text": "¿Debería aprobarlo?"}))
    check("...a «¿Debería aprobarlo?» no recomienda nada", told["outcome"] == "DECISION", told)
    after = case(c["id"])
    same = ("status", "data", "amount", "premium", "assigned_to")
    check("...y el expediente sigue igual", all(before[k] == after[k] for k in same), after["status"])
    r = api("laura.claims", "POST", path, json={"text": "¿Qué falta?"})
    check("...ni le contesta a quien no puede abrirlo", r.status_code == 403, r.text)
    mine = broker_request(c["id"])["sender"]
    other = next(
        s["address"]
        for s in ok(api(READER, "GET", "/sim/mailbox"))["senders"]
        if s["address"] != mine
        and s["address"].startswith("produccion@")
        and s["name"] in ("Norte Brokers", "Atlas Correduría")
    )
    r = reply(c["id"], "Fumador: No", sender=other)
    check("La referencia de otro bróker no sirve", r.status_code == 404, r.text)
    before = len(ok(api(READER, "GET", "/cases?limit=500")))
    ok(reply(c["id"], "Fumador: No"))
    c = wait(c["id"], "PENDING_REVIEW")
    smoker = c["data"]["extraction"]["fields"]["fumador"]
    check("Respuesta en el texto del correo: dato con su cita", smoker["value"] is False, smoker)
    check("...en el mismo expediente", len(ok(api(READER, "GET", "/cases?limit=500"))) == before)
    check("...con prima, a la espera de que alguien confirme", bool(c["premium"]), reasons(c))
    ok(decide(assignee(c["id"]), c["id"]))
    issued(c["id"])

    c = wait(launch("life_unanswered"), "WAITING_BROKER")
    ok(reply(c["id"], files=[("solicitud_completa.pdf", complete_application(c["id"]))]))
    c = wait(c["id"], "PENDING_REVIEW")
    check("Respuesta con la solicitud completa: se une al mismo", len(c["data"]["replies"]) == 1, reasons(c))
    page = api("ana.underwriter", "GET", f"/cases/{c['id']}/pages/1.png?source=1")
    check("...y se puede ver junto a la primera", page.is_success, page.status_code)
    check("...sin nada que elegir ni que falte", c["data"]["review"]["blocker"] is None, c["data"]["review"])
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de respuesta del bróker"))

    c = wait(launch("life_hidden_answer"), "PENDING_REVIEW")
    look = c["data"]["review"]["gaps"]["look"]
    check("El dato está con otras palabras: no se pide, lo mira una persona", look == ["fumador"], reasons(c))
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de dato sin entender"))


def offers() -> None:
    section("17. Oferta antes de emitir")
    c = wait(launch("property_auto"), "OFFER_SENT")
    first = c["data"]["offers"][-1]
    check(
        "Lo aprobado sale como oferta, sin póliza",
        c["policy_id"] is None and not c["closed_at"],
        c["policy_id"],
    )
    check("...con otras franquicias para elegir", len(first["options"]) >= 1, first)
    r = decide(READER, c["id"])
    check("...y nadie la emite desde la cola", r.status_code in (403, 409), r.text)
    other = first["options"][0]
    ok(reply(c["id"], f"Aceptamos con la franquicia de {other['deductible']:.0f} €."))
    c = poll(
        lambda: (x := case(c["id"]))["status"] == "OFFER_SENT" and len(x["data"]["offers"]) == 2 and x,
        "oferta 2",
    )
    second = c["data"]["offers"][-1]
    check(
        "Pide otra franquicia: sale otra oferta con su precio",
        (second["deductible"], second["premium"]) == (other["deductible"], other["premium"]),
        second,
    )
    c = issued(c["id"])
    row = http.get(f"{PAS}/policies/{c['policy_id']}").json()
    check(
        "Se emite justo lo que ha aceptado",
        (row["deductible"], float(row["premium"])) == (second["deductible"], second["premium"]),
        row,
    )

    c = wait(launch("property_auto"), "OFFER_SENT")
    first = c["data"]["offers"][-1]
    ok(reply(c["id"], "Aceptamos con pago semestral. Hay que quitar la cobertura de robo."))
    c = poll(
        lambda: (x := case(c["id"]))["status"] == "OFFER_SENT" and len(x["data"]["offers"]) == 2 and x,
        "oferta con cambios",
    )
    second = c["data"]["offers"][-1]
    check(
        "Pide dos cambios de la lista: otra oferta sin una persona",
        "Robo" not in second["coverages"]
        and second["billing"]["frequency"] == "semestral"
        and second["premium"] < first["premium"],
        second["text"],
    )
    ok(reply(c["id"], "Aceptamos la oferta 2, siempre que nos hagáis un descuento."))
    c = wait(c["id"], "PENDING_REVIEW")
    check("Un descuento lo decide una persona", "condición" in reasons(c), reasons(c))
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de los cambios del bróker"))

    c = wait(launch("ciber_auto"), "OFFER_SENT")
    ok(reply(c["id"], "No aceptamos la oferta, gracias."))
    c = wait(c["id"], "OFFER_DECLINED")
    check(
        "Si la rechaza, se cierra sin póliza", c["policy_id"] is None and bool(c["closed_at"]), c["policy_id"]
    )

    c = wait(launch("property_auto"), "OFFER_SENT")
    ok(reply(c["id"], "Aceptamos, siempre que cubra el robo."))
    c = wait(c["id"], "PENDING_REVIEW")
    check("Un sí con condiciones lo ve una persona", "condición" in reasons(c), reasons(c))
    said = {"offer": 1, "answer": "ACCEPTED", "justification": "Llamada: retira la condición"}
    r = api("laura.claims", "POST", f"/cases/{c['id']}/offer", json=said)
    check("Un rol ajeno no registra la respuesta", r.status_code == 403, r.text)
    ok(api(assignee(c["id"]), "POST", f"/cases/{c['id']}/offer", json=said))
    c = wait(c["id"], "PENDING_SIGNATURE")
    recorded = next(e for e in c["audit"] if e["event"] == "OFFER_ANSWER_RECORDED")
    check("...que registra su respuesta y consta quién", recorded["actor"] != "sistema", recorded)

    try:
        switch("offer-agent", True)
        c = wait(launch("property_auto"), "OFFER_SENT")
        ok(reply(c["id"], "Aceptamos la oferta."))
        c = wait(c["id"], "PENDING_REVIEW")
        check(
            "Con el agente en pausa, la respuesta la lee una persona", "Kill Switch" in reasons(c), reasons(c)
        )
    finally:
        switch("offer-agent", False)
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de la pausa"))


def contract() -> None:
    section("18. Vencimiento, recibos e impuestos")
    c = wait(launch("property_quarterly"), "OFFER_SENT")
    offer = c["data"]["offers"][-1]
    bill = offer["billing"]
    check(
        "La oferta trae cuatro recibos con sus impuestos", len(bill["receipts"]) == 4 and bill["taxes"], bill
    )
    policy = issued(c["id"])["policy_id"]
    ok(api("ana.underwriter", "POST", f"/sim/sign/{policy}", json={}))
    row = http.get(f"{PAS}/policies/{policy}").json()
    due = [r["total"] for r in row["billing"]["receipts"]]
    check("El PAS guarda los mismos recibos", due == [r["total"] for r in bill["receipts"]], due)
    check("...y no enseña la cuenta entera", len(row["iban"]) < 16, row["iban"])
    second = http.get(f"{PAS}/receivables/{policy}-R2").json()
    check("Cada recibo se cobra por separado", second["receipt"] == 2 and not second["paid"], second)

    c = wait(launch("property_temporary"), "PENDING_REVIEW")
    check("Una póliza de dos meses la ve una persona", "2 meses" in reasons(c), reasons(c))
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de póliza temporal"))
    c = wait(launch("life_other_insured"), "PENDING_REVIEW")
    check(
        "Otra persona asegurada: se comprueba su consentimiento", "consentimiento" in reasons(c), reasons(c)
    )
    ok(decide(assignee(c["id"]), c["id"], "REJECT", justification="Prueba de otra persona asegurada"))


def main() -> int:
    started = time.monotonic()
    try:
        services()
        policy = underwriting()
        readings()
        emails()
        envelopes()
        unreferenced()
        endorsements()
        claims()
        premiums(policy)
        kill_switches()
        security()
        visibility()
        governance()
        model_trials()
        golden_cases()
        company_rules()
        learning()
        configurable_lines()
        team()
        accounts()
        missing_data()
        offers()
        contract()
    except (RuntimeError, TimeoutError, httpx.HTTPError) as e:
        failures.append(str(e))
        print(f"\n\033[31mDemo interrumpida:\033[0m {e}")
    print(
        f"\n{passed} comprobaciones correctas, {len(failures)} fallidas, {time.monotonic() - started:.0f} s"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
