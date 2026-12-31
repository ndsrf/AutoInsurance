"""Graba historiales reales de cada workflow para repetirlos en `test_versions.py`.

    make histories        # escribe tests/histories/vN, la versión actual

Los datos son ficticios y el cifrado usa una clave de prueba fija, escrita aquí a propósito.
Un historial grabado no se regenera: representa ejecuciones que ya existen, y por eso la
carpeta de una versión ya grabada no se sobrescribe.
"""

import asyncio
import json
import os
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from conftest import ANA, CARLOS, COMPANY_B, DAVID, LAURA, MARTA, Harness, World, case_input, policy, running
from temporalio.testing import WorkflowEnvironment
from test_workflows import APPROVE, letter, payout, premium, result, reviewing, scenario, start_payout, status

from aip.contracts import (
    Action,
    BrokerReply,
    ChangeRules,
    DocType,
    DocumentRef,
    OfferRecord,
    ReadFormat,
    Reading,
    ReassignRequest,
    RenewalInput,
    ReviewRequest,
)
from aip.llm.client import from_structured
from aip.temporal import SEARCH_ATTRIBUTES
from aip.workflow_versions import CURRENT

TEST_KEY = b"aip-clave-fija-solo-para-pruebas"


class FixedKeys:
    """La misma clave de prueba para todos, para poder leer lo grabado."""

    async def get(self, key_id: str, create: bool) -> bytes:
        return TEST_KEY


def fresh_world() -> World:
    world = World()
    world.keys = FixedKeys()
    return world


async def start_case(h: Harness, workflow: str, kind: str, prefix: str, name: str, **kw: Any) -> Any:
    inp = case_input(kind, prefix, scenario(name), **kw)
    return await h.start(workflow, inp, inp.case_id)


async def start_premium(h: Harness) -> Any:
    inp = premium()
    return await h.start("PremiumReconciliationWorkflow", inp, inp.case_id)


async def event(h: Harness, name: str) -> None:
    while name not in h.world.events():
        await asyncio.sleep(0.05)


# Cada función deja un Expediente en la situación que nombra y devuelve su handle.
async def property_auto(h):
    handle = await start_case(h, "LineUnderwritingWorkflow", "PROPERTY", "SOL", "property_auto")
    await result(handle)
    return handle


async def property_one_signature_open(h):
    handle = await start_case(h, "LineUnderwritingWorkflow", "PROPERTY", "SOL", "property_high_sum")
    await reviewing(h, handle)
    await h.update(handle, ANA, "submit_decision", APPROVE)
    return handle


async def property_reassigned_open(h):
    """La lleva Ana, un sénior se la pasa a Carlos, que firma, y vuelve a Ana para la segunda firma."""
    h.world.limits[MARTA.sub] = {"PROPERTY": 6e7}
    handle = await start_case(h, "LineUnderwritingWorkflow", "PROPERTY", "SOL", "property_high_sum")
    await reviewing(h, handle)
    await h.update(handle, MARTA, "reassign", ReassignRequest(reason="Ana está de visita"))
    await h.update(handle, CARLOS, "submit_decision", APPROVE)
    return handle


async def property_rules_changed_open(h):
    """Se activan otras reglas con una firma puesta y un sénior le pasa el Expediente: se recalcula sin firmas."""
    handle = await start_case(h, "LineUnderwritingWorkflow", "PROPERTY", "SOL", "property_high_sum")
    await reviewing(h, handle)
    await h.update(handle, ANA, "submit_decision", APPROVE)
    h.world.use_rules("property", franquicia=300)
    h.world.limits[MARTA.sub] = {"PROPERTY": 1}
    await h.update(handle, MARTA, "change_rules", ChangeRules(reason="El cliente pide la franquicia nueva"))
    await event(h, "RULES_CHANGED")
    return handle


async def restaurant_waiting_open(h):
    """Otra Compañía, con campos propios: pide solo el que le falta."""
    h.world.rules = {"v1": COMPANY_B}
    data = scenario("property_auto") | {"actividad": "Restaurante", "suma_asegurada": 300_000}
    handle = await h.start("LineUnderwritingWorkflow", case_input("PROPERTY", "SOL", data), "SOL-restaurante")
    await status(handle, "WAITING_BROKER")
    return handle


async def property_corrected(h):
    """Fallo del agente, datos a mano y aprobación."""
    inp = case_input("PROPERTY", "SOL", {})
    inp.structured = None
    inp.document = DocumentRef(uri="s3://pruebas/a.pdf", sha256="0", filename="a.pdf")
    handle = await h.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await reviewing(h, handle)
    manual = {k: str(v) for k, v in scenario("property_auto").items()}
    await h.update(handle, ANA, "correct_fields", manual)
    while "FIELDS_CORRECTED" not in h.world.events():
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.5)
    await h.update(handle, ANA, "submit_decision", APPROVE)
    await result(handle)
    return handle


async def property_other_words_open(h):
    """Una exclusión dicha con otras palabras: la entiende el agente de Encaje y decide una persona."""
    data = scenario("property_auto") | {"actividad": "Venta de petardos"}
    handle = await h.start("LineUnderwritingWorkflow", case_input("PROPERTY", "SOL", data), "SOL-petardos")
    await reviewing(h, handle)
    return handle


async def endorsement_other_words_open(h):
    mine = policy("POL-2026-1002") | {"rules_version": "v1"}
    h.world.policies[mine["id"]] = mine
    data = scenario("endorsement_auto") | {"cobertura": "Rotura de lunas"}
    inp = case_input("ENDORSEMENT", "SUP", data)
    handle = await h.start("EndorsementWorkflow", inp, inp.case_id)
    await reviewing(h, handle)
    return handle


async def property_researched(h):
    """La tarifa no reconoce la actividad: el agente consulta y se aprueba con la clase confirmada."""
    handle = await start_case(h, "LineUnderwritingWorkflow", "PROPERTY", "SOL", "property_rare_activity")
    await result(handle)
    return handle


async def property_researched_again_open(h):
    """Peligrosa y a una persona, que corrige la actividad: se vuelve a investigar."""
    handle = await start_case(h, "LineUnderwritingWorkflow", "PROPERTY", "SOL", "property_rare_hazard")
    await reviewing(h, handle)
    await h.update(handle, ANA, "correct_fields", {"actividad": "Obrador de churros"})
    await event(h, "FIELDS_CORRECTED")
    return handle


async def property_other_format_open(h):
    """Todo en regla, pero leído con IA de un formato que no es el conocido."""
    h.world.read = from_structured("PROPERTY", scenario("property_auto"))
    h.world.read.reading = Reading(format=ReadFormat.OTHER)
    inp = case_input("PROPERTY", "SOL", {})
    inp.structured = None
    inp.document = DocumentRef(uri="s3://pruebas/a.pdf", sha256="0", filename="a.pdf")
    handle = await h.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await reviewing(h, handle)
    return handle


async def claim_with_enclosures_open(h):
    """El parte con una factura de otro importe, un logotipo y un informe que no se lee."""
    h.world.read = {
        "parte.pdf": from_structured("CLAIM", scenario("claim_normal")),
        "factura.pdf": from_structured("CLAIM", scenario("claim_normal") | {"importe": 9_000.0}),
    }

    def ref(name: str, type_: DocType) -> DocumentRef:
        return DocumentRef(uri=f"s3://pruebas/{name}", sha256="0", filename=name, type=type_)

    inp = case_input("CLAIM", "CLM", {})
    inp.structured = None
    inp.document = ref("parte.pdf", DocType.APPLICATION)
    inp.attachments = [
        ref("factura.pdf", DocType.INVOICE),
        ref("logo.png", DocType.NO_DATA),
        ref("informe.pdf", DocType.REPORT),
    ]
    handle = await h.start("ClaimsProcessingWorkflow", inp, inp.case_id)
    await reviewing(h, handle)
    return handle


async def life_waiting_broker_open(h):
    """Falta un dato: la petición sale sola."""
    data = {k: v for k, v in scenario("life_auto").items() if k != "fumador"}
    inp = case_input("LIFE", "SOL", data)
    handle = await h.start("LineUnderwritingWorkflow", inp, inp.case_id)
    await event(h, "INFO_REQUESTED_AUTOMATICALLY")
    return handle


async def life_broker_replied(h):
    """El bróker contesta, una persona elige entre dos capitales y aprueba."""
    handle = await life_waiting_broker_open(h)
    h.world.read = from_structured("LIFE", scenario("life_auto") | {"capital": 200_000})
    doc = DocumentRef(uri="s3://pruebas/b.pdf", sha256="0", filename="b.pdf")
    await h.update(handle, ANA, "broker_reply", BrokerReply(broker_id="BRK-ATLAS", documents=[doc]))
    await event(h, "BROKER_REPLIED")
    await asyncio.sleep(0.5)
    await h.update(handle, ANA, "correct_fields", {"capital": "200000"})
    await event(h, "FIELDS_CORRECTED")
    await asyncio.sleep(0.5)
    await h.update(handle, ANA, "submit_decision", APPROVE)
    await result(handle)
    return handle


async def life_broker_silent_open(h):
    h.world.thresholds["life-uw-agent"] = {"broker_wait_seconds": 1}
    handle = await life_waiting_broker_open(h)
    await event(h, "BROKER_DEADLINE_PASSED")
    return handle


async def claim_info_requested_open(h):
    handle = await claim_review_open(h)
    ask = ReviewRequest(action=Action.REQUEST_INFO, justification="Falta el informe", fields=["factura"])
    await h.update(handle, LAURA, "submit_decision", ask)
    return handle


async def life_auto(h):
    handle = await start_case(h, "LineUnderwritingWorkflow", "LIFE", "SOL", "life_auto")
    await result(handle)
    return handle


async def life_sla_breached_open(h):
    handle = await start_case(h, "LineUnderwritingWorkflow", "LIFE", "SOL", "life_review", sla_seconds=1)
    await reviewing(h, handle)
    while "SLA_BREACHED" not in h.world.events():
        await asyncio.sleep(0.05)
    return handle


async def endorsement_moved_open(h):
    """Cambia de dirección una póliza de Property con reglas fijadas: el antes y el después salen de su Ramo."""
    mine = policy("POL-2026-1002") | {"rules_version": "v1"}
    h.world.policies[mine["id"]] = mine
    data = scenario("endorsement_auto") | {"suma_asegurada": None, "direccion": "Calle Inventada 1"}
    inp = case_input("ENDORSEMENT", "SUP", data)
    handle = await h.start("EndorsementWorkflow", inp, inp.case_id)
    await reviewing(h, handle)
    return handle


async def endorsement_unknown_cover_open(h):
    data = scenario("endorsement_auto") | {"cobertura": "Terremoto"}
    inp = case_input("ENDORSEMENT", "SUP", data)
    handle = await h.start("EndorsementWorkflow", inp, inp.case_id)
    await reviewing(h, handle)
    return handle


async def endorsement_auto(h):
    handle = await start_case(h, "EndorsementWorkflow", "ENDORSEMENT", "SUP", "endorsement_auto")
    await result(handle)
    return handle


async def endorsement_review_open(h):
    handle = await start_case(h, "EndorsementWorkflow", "ENDORSEMENT", "SUP", "endorsement_review")
    await reviewing(h, handle)
    return handle


async def claim_paid(h):
    handle = await start_case(h, "ClaimsProcessingWorkflow", "CLAIM", "CLM", "claim_normal")
    await result(handle)
    return handle


async def claim_review_open(h):
    handle = await start_case(h, "ClaimsProcessingWorkflow", "CLAIM", "CLM", "claim_review")
    await reviewing(h, handle)
    return handle


async def payout_auto(h):
    handle = await start_payout(h, payout(480))
    await result(handle)
    return handle


async def payout_one_signature_open(h):
    handle = await start_payout(h, payout(2450))
    await reviewing(h, handle)
    await h.update(handle, DAVID, "submit_decision", APPROVE)
    return handle


async def premium_paid_after_signal(h):
    h.world.thresholds["premium-recon-agent"] = {"poll_seconds": 3600}
    h.world.incoming = [{"status": "IN_TRANSIT", "amount": 3200.0}, {"status": "CONFIRMED", "amount": 3200.0}]
    handle = await start_premium(h)
    await status(handle, "IN_TRANSIT")
    await handle.signal("bank_movement")
    await result(handle)
    return handle


async def premium_funds_open(h):
    h.world.thresholds["premium-recon-agent"] = {"poll_seconds": 3600}
    h.world.incoming = [{"status": "IN_TRANSIT", "amount": 3200.0}]
    handle = await start_premium(h)
    await status(handle, "IN_TRANSIT")
    return handle


async def premium_mismatch_open(h):
    h.world.incoming = [{"status": "CONFIRMED", "amount": 3050.0}]
    handle = await start_premium(h)
    await reviewing(h, handle)
    return handle


async def ciber_auto(h):
    """Un Ramo que solo existe en las reglas de la Compañía."""
    handle = await start_case(h, "LineUnderwritingWorkflow", "CIBER", "SOL", "ciber_auto")
    await result(handle)
    return handle


async def ciber_waiting_open(h):
    data = {k: v for k, v in scenario("ciber_auto").items() if k != "copias"}
    handle = await h.start("LineUnderwritingWorkflow", case_input("CIBER", "SOL", data), "SOL-ciber")
    await event(h, "INFO_REQUESTED_AUTOMATICALLY")
    return handle


async def ciber_claim_open(h):
    """Decide con las reglas de siniestros de su Ramo: falta la factura."""
    handle = await start_case(h, "ClaimsProcessingWorkflow", "CLAIM", "CLM", "ciber_claim_no_invoice")
    await reviewing(h, handle)
    return handle


async def ciber_endorsement_open(h):
    data = scenario("endorsement_auto") | {
        "poliza": "POL-2026-1006", "tomador": "Clínica Dental Arenal SL", "nif": "B48330039",
        "suma_asegurada": 600_000, "cobertura": None,
    }  # fmt: skip
    handle = await h.start("EndorsementWorkflow", case_input("ENDORSEMENT", "SUP", data), "SUP-ciber")
    await reviewing(h, handle)
    return handle


async def offer_open(h):
    """Aprobada por las reglas, a la espera de lo que conteste el bróker."""
    handle = await start_case(h, "LineUnderwritingWorkflow", "PROPERTY", "SOL", "property_auto")
    await event(h, "OFFER_SENT")
    return handle


async def contract_accepted(h):
    """Pago trimestral con impuestos y cuenta de cobro: la póliza lleva los recibos de la Oferta."""
    handle = await start_case(h, "LineUnderwritingWorkflow", "PROPERTY", "SOL", "property_quarterly")
    await result(handle)
    return handle


async def contract_other_insured_open(h):
    handle = await start_case(h, "LineUnderwritingWorkflow", "LIFE", "SOL", "life_other_insured")
    await reviewing(h, handle)
    return handle


async def premium_with_taxes(h):
    """Los impuestos cobrados van en su propio asiento."""
    h.world.receivable = {"taxes": 200.0}
    handle = await start_premium(h)
    await result(handle)
    return handle


async def answer(h, handle, text: str) -> None:
    name = f"{len(h.world.said)}.pdf"
    h.world.said[name] = text
    await h.update(handle, ANA, "broker_reply", letter(name))


async def offer_other_deductible(h):
    """Pide otra Franquicia, recibe la segunda Oferta y la acepta."""
    handle = await offer_open(h)
    await answer(h, handle, "Aceptamos con la franquicia de 500 €.")
    while h.world.events().count("OFFER_SENT") < 2:
        await asyncio.sleep(0.05)
    await answer(h, handle, "Aceptamos la oferta 2.")
    await handle.result()
    return handle


async def offer_small_changes(h):
    """Pide cosas que admite la lista del Ramo: sale otra Oferta sin una persona, y la acepta."""
    handle = await offer_open(h)
    await answer(
        h,
        handle,
        "Aceptamos con pago semestral.\nHay que quitar la cobertura de robo.\nPreferimos la franquicia de 500 euros.",
    )
    while h.world.events().count("OFFER_SENT") < 2:
        await asyncio.sleep(0.05)
    await answer(h, handle, "Aceptamos la oferta 2.")
    await handle.result()
    return handle


async def offer_change_in_review_open(h):
    """El cambio de la lista llega cuando ya lo tiene una persona: queda aplicado y espera su aprobación."""
    handle = await offer_open(h)
    await answer(h, handle, "¿Cubre también el trastero?")
    await event(h, "ESCALATED_TO_HUMAN")
    await answer(h, handle, "Aceptamos, pero hay que quitar la cobertura de cristales.")
    while h.world.events().count("OFFER_ANSWERED") < 2:
        await asyncio.sleep(0.05)
    return handle


async def offer_declined(h):
    handle = await offer_open(h)
    await answer(h, handle, "No aceptamos la oferta, gracias.")
    await handle.result()
    return handle


async def offer_expired(h):
    h.world.thresholds["property-uw-agent"] = {"offer_valid_seconds": 1}
    handle = await start_case(h, "LineUnderwritingWorkflow", "PROPERTY", "SOL", "property_auto")
    await handle.result()
    return handle


async def offer_changed_open(h):
    """Quiere más suma: se leen sus datos, se recalcula y lo tiene una persona."""
    handle = await offer_open(h)
    before = scenario("property_auto")
    h.world.read = from_structured(
        "PROPERTY", before | {"suma_asegurada": before["suma_asegurada"] + 100_000}
    )
    await answer(h, handle, "Queremos subir la suma asegurada.")
    await event(h, "ESCALATED_TO_HUMAN")
    return handle


async def offer_recorded_in_review(h):
    """Pregunta algo, después acepta por correo y lo registra quien lleva el Expediente."""
    handle = await offer_open(h)
    await answer(h, handle, "¿Cubre también el trastero?")
    await event(h, "ESCALATED_TO_HUMAN")
    await answer(h, handle, "Aceptamos la oferta.")
    while h.world.events().count("OFFER_ANSWERED") < 2:
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.5)
    said = OfferRecord(offer=1, answer="ACCEPTED", justification="Lo confirma por correo")
    await h.update(handle, ANA, "record_answer", said)
    await handle.result()
    return handle


async def offer_withdrawn_open(h):
    handle = await offer_open(h)
    said = OfferRecord(offer=1, answer="WITHDRAWN", justification="Error en la tarifa")
    await h.update(handle, ANA, "record_answer", said)
    await event(h, "ESCALATED_TO_HUMAN")
    return handle


async def renewal_open(h, name: str, claims=()):
    """Una póliza que vence, revisada."""
    number = "POL-2026-1007"
    h.world.policies[number] = policy(number) | {"rules_version": "v1", "premium_paid_at": "2026-03-01"}
    h.world.claims = list(claims)
    inp = RenewalInput(
        case_id=f"REN-{name}",
        kind="PROPERTY",
        channel="INTERNAL",
        broker_id=h.world.policies[number]["broker_id"],
        policy_id=number,
    )
    return await h.start("RenewalWorkflow", inp, inp.case_id)


async def renewal_answer(h, handle, text: str) -> None:
    h.world.said["renovacion.pdf"] = text
    broker = h.world.policies["POL-2026-1007"]["broker_id"]
    reply = letter("renovacion.pdf").model_copy(update={"broker_id": broker})
    await h.update(handle, ANA, "broker_reply", reply)


async def renewal_accepted(h):
    handle = await renewal_open(h, "accepted")
    await event(h, "OFFER_SENT")
    await renewal_answer(h, handle, "Aceptamos la oferta 1.")
    await handle.result()
    return handle


async def renewal_silent_open(h):
    """El silencio la devuelve a una persona."""
    h.world.thresholds["property-uw-agent"] = {"offer_valid_seconds": 1}
    handle = await renewal_open(h, "silent")
    await reviewing(h, handle)
    return handle


async def renewal_policy_changed_open(h):
    """La póliza cambia entre la Oferta y el sí."""
    handle = await renewal_open(h, "policy")
    await event(h, "OFFER_SENT")
    mine = h.world.policies["POL-2026-1007"]
    h.world.policies[mine["id"]] = mine | {"premium": 900}
    await renewal_answer(h, handle, "Aceptamos la oferta 1.")
    await reviewing(h, handle)
    return handle


async def renewal_lapsed(h):
    day = (date.today() - timedelta(days=60)).isoformat()
    handle = await renewal_open(h, "lapsed", [{"status": "PAID", "amount": 900, "occurred": day}] * 3)
    await reviewing(h, handle)
    no = ReviewRequest(action=Action.REJECT, justification="Tres siniestros en un año")
    await h.update(handle, ANA, "submit_decision", no)
    await handle.result()
    return handle


SITUATIONS = [
    contract_accepted,
    contract_other_insured_open,
    premium_with_taxes,
    renewal_accepted,
    renewal_silent_open,
    renewal_policy_changed_open,
    renewal_lapsed,
    offer_open,
    offer_other_deductible,
    offer_small_changes,
    offer_change_in_review_open,
    offer_declined,
    offer_expired,
    offer_changed_open,
    offer_recorded_in_review,
    offer_withdrawn_open,
    ciber_auto,
    ciber_waiting_open,
    ciber_claim_open,
    property_other_words_open,
    endorsement_other_words_open,
    ciber_endorsement_open,
    property_auto,
    property_one_signature_open,
    property_reassigned_open,
    property_corrected,
    property_other_format_open,
    claim_with_enclosures_open,
    property_rules_changed_open,
    restaurant_waiting_open,
    property_researched,
    property_researched_again_open,
    life_waiting_broker_open,
    life_broker_replied,
    life_broker_silent_open,
    claim_info_requested_open,
    life_auto,
    life_sla_breached_open,
    endorsement_auto,
    endorsement_moved_open,
    endorsement_review_open,
    endorsement_unknown_cover_open,
    claim_paid,
    claim_review_open,
    payout_auto,
    payout_one_signature_open,
    premium_paid_after_signal,
    premium_funds_open,
    premium_mismatch_open,
]


def save(folder: Path, name: str, history: Any) -> None:
    body = {"workflowId": history.workflow_id, "history": json.loads(history.to_json())}
    (folder / f"{name}.json").write_text(json.dumps(body, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{name}: {len(history.events)} eventos")


async def main(folder: Path) -> None:
    folder.mkdir(parents=True)  # falla si ya existe: no se pisa lo grabado
    env = await WorkflowEnvironment.start_local(
        dev_server_existing_path=os.environ.get("TEMPORAL_CLI") or shutil.which("temporal"),
        search_attributes=SEARCH_ATTRIBUTES,
        # Temporal sugiere Continue-As-New enseguida, sin grabar cientos de consultas al banco.
        dev_server_extra_args=["--dynamic-config-value", "limit.historyCount.suggestContinueAsNew=30"],
    )
    async with env:
        for situation in SITUATIONS:
            async with running(env, fresh_world(), identity="grabador") as h:
                handle = await situation(h)
                await asyncio.sleep(0.5)  # que se cierre la última tarea del workflow
                save(folder, situation.__name__, await handle.fetch_history())
        async with running(env, fresh_world(), identity="grabador") as h:
            # Las dos mitades de un Continue-As-New: la que termina y la que sigue abierta.
            h.world.thresholds["premium-recon-agent"] = {"poll_seconds": 3600}
            h.world.incoming = [{"status": "IN_TRANSIT", "amount": 3200.0}]
            handle = await start_premium(h)
            await status(handle, "IN_TRANSIT")
            first = h.client.get_workflow_handle(handle.id, run_id=handle.first_execution_run_id)
            await handle.signal("bank_movement")
            latest = h.client.get_workflow_handle(handle.id)
            while (await latest.describe()).run_id == handle.first_execution_run_id:
                await asyncio.sleep(0.05)
            await status(latest, "IN_TRANSIT")  # ya espera de nuevo los fondos
            await asyncio.sleep(0.5)
            save(folder, "premium_continued", await first.fetch_history())
            save(folder, "premium_continuation_open", await latest.fetch_history())


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]) / f"v{CURRENT}"))
