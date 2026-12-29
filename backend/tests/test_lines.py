"""Ramos configurables: un producto entero escrito con datos (ADR 015).

«Mascotas» solo existe aquí. Todo lo que hace pasa por el mismo código que Ciber: si un ramo nuevo necesitara
programar algo, estas pruebas lo dirían.
"""

import copy
from unittest import mock

import pytest
from conftest import COMPANY_A, COMPANY_B, MARTA, case_input, policy
from sqlalchemy import select
from test_company_rules import until
from test_model_support import Database, with_rules
from test_product import correct_and_approve
from test_rules_lifecycle import ALEX, CARLOS, ROSA, api, report  # noqa: F401
from test_workflows import APPROVE, result, reviewing, scenario, start_payout, status  # noqa: F401

from aip import registry
from aip.contracts import DocType, DocumentRef
from aip.db import AuthorityLimit
from aip.documents.classify import classify, classify_document
from aip.documents.reader import pages_text
from aip.documents.variants import render
from aip.evals import classification, reading
from aip.evals.runner import agent_config
from aip.llm.classify import SORT, build_prompt, propose
from aip.llm.client import extract, from_structured
from aip.registry import CLASSIFICATION, LINE_AGENT
from aip.rulebook import Package
from aip.rulebook_files import InvalidPackage, check, dump, parse
from aip.rules import claims, company, requests, underwriting
from aip.rules.engine import try_example, untried
from aip.rules.form import fields
from aip.security.access import can_open
from aip.services.gateway import cases, team

live = pytest.mark.asyncio(loop_scope="session")

PETS = {
    "ramo.yaml": """
nombre: Mascotas
descripcion: Seguro de gastos veterinarios y responsabilidad civil de un animal de compañía
titulos: [seguro para mi mascota]
palabras: [microchip, raza, veterinario]
""",
    "campos.yaml": """
- {id: raza, etiqueta: Raza, tipo: texto}
- {id: edad_animal, etiqueta: Edad del animal, tipo: numero}
- {id: vacunas, etiqueta: Vacunas al día, tipo: si_no, pregunta: "¿Tiene todas las vacunas al día?"}
""",
    "condiciones.yaml": """
automatico_hasta: 10000
dos_firmas_por_encima_de: 30000
coberturas: [Veterinario, Daños a terceros]
franquicia: 50
sublimites: {Veterinario: 1200}
""",
    "criterios.yaml": """
- {id: muy-mayor, si: [edad_animal > 12], entonces: rechazar, motivo: Fuera de la edad de contratación}
- {id: sin-vacunas, si: [vacunas = no], entonces: revisar, motivo: No tiene las vacunas al día}
""",
    "prima.yaml": """
base: suma_asegurada
pasos:
  - {nombre: Raza, tasa_por_mil: raza, valores: {mestizo: 20, pastor: 28}, si_no_consta: 40}
  - {nombre: Edad, factor: edad_animal, tramos: [{menor_que: 8, vale: 1}], resto: 1.5}
prima_minima: 60
recargo_por_cobertura: 0.1
perfil: {medio_desde: 1.2, alto_desde: 1.6}
""",
    "casos.yaml": """
casos:
  - {id: joven, titulo: Perro joven, datos: {raza: Mestizo, edad_animal: 3, vacunas: sí, suma_asegurada: 5000}, esperado: {decision: aprobar, prima: 100}}
  - {id: mayor, titulo: Perro muy mayor, datos: {raza: Mestizo, edad_animal: 13, vacunas: sí, suma_asegurada: 5000}, esperado: {decision: rechazar}}
  - {id: sin-vacunas, titulo: Sin vacunas, datos: {raza: Mestizo, edad_animal: 3, vacunas: no, suma_asegurada: 5000}, esperado: {decision: revisar}}
""",
    "siniestros/condiciones.yaml": """
automatico_hasta: 600
tipos:
  - {tipo: veterinario, cobertura: Veterinario, documentos: [factura]}
  - {tipo: mordedura, cobertura: Daños a terceros}
""",
    "siniestros/criterios.yaml": "[]",
    "siniestros/casos.yaml": """
casos:
  - {id: consulta, titulo: Consulta veterinaria, datos: {tipo: Gastos de veterinario, cobertura: Veterinario, importe: 200, importe_a_pagar: 150, semaforo_fraude: verde, dias_desde_efecto: 90}, esperado: {decision: aprobar}}
""",
}  # fmt: skip


def with_pets(**files: str) -> Package:
    """La Compañía B, que no tiene ningún Ramo configurable, con «Mascotas»."""
    return parse(dump(COMPANY_B) | {f"ramos/mascotas/{n}": t for n, t in (PETS | files).items()})


PET_COMPANY = with_pets()
PET = {
    "tomador": "Lucía Vega Marín",
    "nif": "23456789D",
    "suma_asegurada": 5_000,
    "raza": "Mestizo",
    "edad_animal": 3,
    "vacunas": True,
}
PET_POLICY = "POL-2026-9001"


def pet_policy(**over) -> dict:
    terms = {**PET, "coberturas": ["Veterinario", "Daños a terceros"], "sublimites": {"Veterinario": 1200}}
    return policy("POL-2026-1006") | {
        "id": PET_POLICY, "lob": "MASCOTAS", "holder_name": PET["tomador"], "holder_nif": PET["nif"],
        "terms": terms, "premium": 100, "deductible": 50, "rules_version": "v1", **over,
    }  # fmt: skip


def last(h, key):
    return [p.data[key] for p in h.world.patches if key in (p.data or {})][-1]


# --- La definición -------------------------------------------------------------------------------
def test_a_line_is_written_in_files():
    assert parse(dump(PET_COMPANY)) == PET_COMPANY
    assert [x.id for x in PET_COMPANY.ramos] == ["mascotas"]
    assert PET_COMPANY.sections()["siniestros_mascotas"] == "Siniestros de Mascotas"
    for package in (COMPANY_A, PET_COMPANY):
        for section in package.sections():
            for case in package.section(section).pruebas.casos:
                assert try_example(section, package, case)["ok"], case.id


def test_a_company_without_lines_keeps_the_same_fingerprint():
    assert "ramos" not in COMPANY_B.model_dump()
    raw = COMPANY_A.model_dump(mode="json")
    raw.pop("ramos")
    plain = check(raw)
    assert plain.property == COMPANY_A.property and plain.life == COMPANY_A.life


@pytest.mark.parametrize(
    ("file", "old", "new", "why"),
    [
        ("condiciones.yaml", "{Veterinario: 1200}", "{Peluquería: 100}", "sublímite"),
        ("condiciones.yaml", "Veterinario: 1200", "Veterinario: -1", "sublímite de Veterinario"),
        ("condiciones.yaml", "franquicia: 50", "dos_firmas: 1", "franquicia"),
        ("siniestros/condiciones.yaml", "cobertura: Veterinario", "cobertura: Robo", "coberturas que no tiene"),
        ("siniestros/condiciones.yaml", "[factura]", "[radiografía]", "no es uno de los valores"),
        ("prima.yaml", "base: suma_asegurada", "base: edad_animal", "importe que siempre conste"),
        ("criterios.yaml", "edad_animal > 12", "peso > 12", "peso"),
        ("ramo.yaml", "titulos: [seguro para mi mascota]", "consultas: {hacienda: nif}", "Consultas que existen"),
        ("ramo.yaml", "titulos: [seguro para mi mascota]", "consultas: {dominio: vacunas}", "campo de texto"),
        ("ramo.yaml", "nombre: Mascotas", "nombre: Life", "mismo nombre"),
        ("siniestros/criterios.yaml", "[]", "- {id: x, si: [importe > 1], entonces: rechazar, motivo: No se paga}",
         "rechazar"),
    ],
)  # fmt: skip
def test_a_line_that_makes_no_sense_is_rejected(file, old, new, why):
    assert old in PETS[file]
    with pytest.raises(InvalidPackage, match=why):
        with_pets(**{file: PETS[file].replace(old, new)})


@pytest.mark.parametrize("name", ["claim", "premium", "medical", "siniestros"])
def test_a_line_cannot_take_a_name_of_the_product(name):
    files = dump(COMPANY_B) | {f"ramos/{name}/{n}": t for n, t in PETS.items()}
    with pytest.raises(InvalidPackage, match="lo usa el producto"):
        parse(files)


def test_every_rule_of_a_line_needs_a_case():
    assert untried(PET_COMPANY) == []
    without = with_pets(**{"casos.yaml": PETS["casos.yaml"].rsplit("  - {id: sin-vacunas", 1)[0]})
    (missing,) = untried(without)
    assert "Mascotas" in missing and "sin-vacunas" in missing
    assert untried(with_pets(**{"siniestros/casos.yaml": "casos: []"}))


# --- Reconocer y leer --------------------------------------------------------------------------------
def pdf_text(kind="MASCOTAS", package=PET_COMPANY, **over) -> list[str]:
    return pages_text(render("standard", kind, PET | over, fields(kind, package)))


async def test_its_applications_are_recognised():
    note = ["Quiero un seguro para mi mascota. Tiene microchip y es de raza mestiza."]
    assert classify(pdf_text(), PET_COMPANY.ramos) == "MASCOTAS"
    # La reserva por palabras, y la IA, cada una con la lista de esta Compañía.
    assert classify_document(note, ramos=PET_COMPANY.ramos) == (DocType.APPLICATION, "MASCOTAS")
    cfg = agent_config(CLASSIFICATION, {})
    p = await propose(cfg, note, ramos=PET_COMPANY.ramos)
    assert (p.type, p.kind, p.cited) == (DocType.APPLICATION, "MASCOTAS", True)
    assert "gastos veterinarios" in build_prompt(cfg, note, PET_COMPANY.ramos)[0]
    # Quien no lo tiene no lo confunde con otro ramo.
    assert classify_document(note, ramos=COMPANY_A.ramos)[1] is None
    assert (await propose(cfg, note, ramos=COMPANY_A.ramos)).kind is None
    assert SORT.span == "llm.classify"


async def test_its_fields_are_read_with_their_quote():
    specs = fields("MASCOTAS", PET_COMPANY)
    ex, _ = await extract(agent_config(LINE_AGENT, {}), "MASCOTAS", pdf_text(), specs=specs)
    assert {k: ex.val(k) for k in PET} == PET
    assert all(f.verified and f.quote for k, f in ex.fields.items() if k in PET)
    blank = pdf_text(impreso={"Vacunas al día": "Pendiente de contestar"})
    ex, _ = await extract(agent_config(LINE_AGENT, {}), "MASCOTAS", blank, specs=specs)
    values = underwriting.risk_values(ex)
    assert requests.gaps(ex, requests.critical("MASCOTAS", fields("MASCOTAS", PET_COMPANY, values))) == {
        "ask": ["vacunas"],
        "look": [],
    }


# --- Suscripción ----------------------------------------------------------------------------------------
async def apply(h, kind: str, data: dict, **kw):
    inp = case_input(kind, "SOL", data, **kw)
    return await h.start("LineUnderwritingWorkflow", inp, inp.case_id)


@live
async def test_a_second_line_is_issued_without_new_code(harness):
    harness.world.rules = {"v1": PET_COMPANY}
    handle = await apply(harness, "MASCOTAS", PET)
    assert (await result(handle)).status == "PENDING_SIGNATURE"
    sent = harness.world.pas["policy"]
    assert (sent["lob"], sent["premium"], sent["deductible"]) == ("MASCOTAS", 100, 50)
    assert sent["terms"]["sublimites"] == {"Veterinario": 1200}
    assert sent["terms"]["raza"] == "Mestizo" and sent["rules_version"] == "v1"
    handle = await apply(harness, "MASCOTAS", PET | {"edad_animal": 14})
    assert (await result(handle)).status == "REJECTED"


@live
async def test_ciber_asks_its_lookups_and_a_person_decides_what_they_find(harness):
    assert (await result(await apply(harness, "CIBER", scenario("ciber_auto")))).status == "PENDING_SIGNATURE"
    assert ("evaluation.domain", "ferreteria-ebro.example") in harness.world.lookups
    assert ("evaluation.losses", "B50220028") in harness.world.lookups
    case = await apply(harness, "CIBER", scenario("ciber_review"))
    await reviewing(harness, case)
    assert any("servicios expuestos" in r for r in harness.world.reasons())


@live
async def test_a_lookup_that_fails_needs_a_person(harness):
    harness.world.broken_lookup = "evaluation.domain"
    await reviewing(harness, await apply(harness, "CIBER", scenario("ciber_auto")))
    assert any("Análisis externo del dominio" in r for r in harness.world.reasons())
    assert not harness.world.pas


@live
async def test_the_broker_is_asked_with_the_question_of_the_line(harness):
    data = {k: v for k, v in scenario("ciber_auto").items() if k != "copias"}
    await apply(harness, "CIBER", data)
    await until(harness, "INFO_REQUESTED_AUTOMATICALLY")
    request = last(harness, "request")
    assert request["fields"] == ["copias"]
    assert "¿Cada cuánto se hacen copias de seguridad fuera de la red?" in request["text"]


@live
async def test_an_open_case_keeps_the_definition_it_started_with(harness):
    data = {k: v for k, v in scenario("ciber_auto").items() if k != "copias"}
    handle = await apply(harness, "CIBER", data)
    await status(handle, "WAITING_BROKER")
    raw = COMPANY_A.model_dump(mode="json")
    raw["ramos"] = []
    harness.world.publish(check(raw))  # el ramo se retira con el Expediente a medias
    await correct_and_approve(harness, handle, {"copias": "diarias"})
    assert (await result(handle)).status == "PENDING_SIGNATURE"
    assert harness.world.pas["policy"]["rules_version"] == "v1"


@live
async def test_a_line_that_the_company_no_longer_has_is_not_issued(harness):
    harness.world.rules = {"v1": COMPANY_B}
    handle = await apply(harness, "CIBER", scenario("ciber_auto"))
    assert (await result(handle)).status == "REJECTED"
    assert not harness.world.pas


# --- Siniestros -----------------------------------------------------------------------------------------
def report_of(**over) -> dict:
    return scenario("ciber_claim") | over


def loaded(h, type_: DocType | None, data: dict):
    """El parte y, si se indica, otro documento del mismo envío."""

    def ref(name: str, t: DocType) -> DocumentRef:
        return DocumentRef(uri=f"s3://pruebas/{name}", sha256="0", filename=name, type=t)

    h.world.read = {"parte.pdf": from_structured("CLAIM", data), "otro.pdf": from_structured("CLAIM", data)}
    inp = case_input("CLAIM", "CLM", {})
    inp.structured = None
    inp.document = ref("parte.pdf", DocType.APPLICATION)
    inp.attachments = [ref("otro.pdf", type_)] if type_ else []
    return inp


@live
async def test_a_claim_follows_the_rules_of_the_line_of_its_policy(harness):
    inp = loaded(harness, DocType.INVOICE, report_of(importe=1900.0))
    r = await result(await harness.start("ClaimsProcessingWorkflow", inp, inp.case_id))
    assert r.status == "PAYMENT_PENDING" or r.status == "APPROVED"
    assert harness.world.payouts[0].amount == 1400.0  # sin la Franquicia de Ciber, que es de 500


@live
async def test_a_claim_without_a_required_document_needs_a_person(harness):
    inp = loaded(harness, None, report_of(importe=1900.0))
    await reviewing(harness, await harness.start("ClaimsProcessingWorkflow", inp, inp.case_id))
    assert any("Falta la factura" in r for r in harness.world.reasons())
    assert not harness.world.payouts


@live
async def test_a_claim_of_a_line_no_longer_sold_uses_the_rules_of_its_policy(harness):
    harness.world.rules = {"v1": PET_COMPANY, "v2": COMPANY_B}
    harness.world.policies[PET_POLICY] = pet_policy()
    data = report_of(
        poliza=PET_POLICY, asegurado=PET["tomador"], nif=PET["nif"], tipo="Gastos de veterinario"
    )
    inp = loaded(harness, DocType.INVOICE, data | {"importe": 350.0})
    await result(await harness.start("ClaimsProcessingWorkflow", inp, inp.case_id))
    assert harness.world.payouts[0].amount == 300.0


def decided(amount: float, kind: str, fraud: str = "GREEN", sent=(DocType.INVOICE, DocType.REPORT)):
    p = policy("POL-2026-1006")
    ex = from_structured("CLAIM", report_of(importe=amount, tipo=kind))
    cover = claims.coverage(underwriting.risk_values(ex), p, company.coverage_types(COMPANY_A, p["lob"]))
    found = {"level": fraud, "score": 0.9 if fraud == "RED" else 0.0, "alerts": ["Factura duplicada"]}
    return cover, company.decide_claim(ex, p, cover, found, COMPANY_A, 0.9, sent)


def test_a_sublimit_caps_what_is_paid():
    cover, decision = decided(200_000, "Extorsión informática")
    assert cover["payable"] == 49_500 and decision.route == "HUMAN_REVIEW"
    assert decided(200_000, "Fuga de datos")[0]["payable"] == 199_500


def test_no_line_removes_the_controls_of_the_product():
    """Fraude, vigencia, firma y coberturas los mira el producto antes que las reglas del ramo."""
    assert decided(900, "Fuga de datos")[1].route == "AUTO_APPROVE"
    assert decided(900, "Fuga de datos", "RED")[1].route == "SIU"
    assert decided(900, "Fuga de datos", "AMBER")[1].route != "AUTO_APPROVE"
    assert decided(900, "Incendio en la oficina")[1].route != "AUTO_APPROVE"
    unsigned = policy("POL-2026-1006") | {"signed_at": None}
    assert claims.verify_policy(unsigned, unsigned["id"], None).route == "AUTO_REJECT"


# --- Suplementos ----------------------------------------------------------------------------------------
async def change(h, **over):
    data = {
        "poliza": "POL-2026-1006", "tomador": "Clínica Dental Arenal SL", "nif": "B48330039",
        "efecto": scenario("endorsement_auto")["efecto"], "suma_asegurada": None, "cobertura": None, **over,
    }  # fmt: skip
    inp = case_input("ENDORSEMENT", "SUP", data)
    return await h.start("EndorsementWorkflow", inp, inp.case_id)


@live
async def test_the_sum_of_a_line_can_be_changed(harness):
    assert (await result(await change(harness, suma_asegurada=290_000))).status == "PENDING_SIGNATURE"
    sent = harness.world.pas["endorsement"]
    assert sent["changes"]["suma_asegurada"] == 290_000
    assert sent["premium_delta"] == 139.22  # pasa al tramo siguiente de la tarifa


@live
async def test_a_coverage_that_the_line_does_not_have_needs_a_person(harness):
    handle = await change(harness, cobertura="Robo")
    await reviewing(harness, handle)
    assert any("Robo" in r for r in harness.world.reasons()), harness.world.reasons()


# --- Personas y permisos ----------------------------------------------------------------------------
def test_who_opens_the_cases_of_a_line():
    assert can_open(["underwriter"], "MASCOTAS") and can_open(["superuser"], "MASCOTAS")
    assert not can_open(["claims_handler"], "MASCOTAS") and not can_open(["finance"], "MASCOTAS")


async def test_a_new_line_starts_without_limits_for_anyone():
    base = Database()
    with_rules(base, PET_COMPANY)
    async with base.session() as s:
        assert list(await team._areas(s))[:3] == ["PROPERTY", "LIFE", "MASCOTAS"]
    assert base.rows(select(AuthorityLimit).where(AuthorityLimit.area == "MASCOTAS")) == []


def package_with(line: dict) -> dict:
    raw = COMPANY_A.model_dump(mode="json")
    return raw | {"ramos": [*raw["ramos"], line]}


async def test_a_new_line_is_approved_by_two_areas_and_never_by_its_author(api):  # noqa: F811
    pets = PET_COMPANY.model_dump(mode="json")["ramos"][0]
    draft = await api.call(CARLOS, "POST", "/drafts", 201, json={"content": package_with(pets)})
    assert draft["changed"] == draft["needs"] == ["mascotas", "siniestros_mascotas"]
    version = draft["version"]
    found = await api.call(CARLOS, "POST", f"/versions/{version}/evaluate")
    assert found["evaluation"]["passed"], found["evaluation"]
    await api.approve(CARLOS, version, 409)  # la escribió
    await api.approve(ALEX, version, 403)  # Gobierno no aprueba reglas
    assert (await api.approve(MARTA, version))["needs"] == ["siniestros_mascotas"]
    assert (await api.approve(ROSA, version))["status"] == "active"


async def test_changing_a_line_needs_authority_in_it(api):  # noqa: F811
    raw = COMPANY_A.model_dump(mode="json")
    raw["ramos"][0]["condiciones"]["franquicia"] = 600
    version = (await api.call(CARLOS, "POST", "/drafts", 201, json={"content": raw}))["version"]
    await api.call(CARLOS, "POST", f"/versions/{version}/evaluate")
    refused = await api.approve(MARTA, version, 403)
    assert "Ciber" in refused["detail"]
    api.db.seed(AuthorityLimit(username=MARTA.sub, area="CIBER", amount=1e6, changed_by="seed"))
    assert (await api.approve(MARTA, version))["status"] == "active"


async def test_a_line_without_cases_is_not_approved():
    raw = copy.deepcopy(COMPANY_A.model_dump(mode="json"))
    raw["ramos"][0]["pruebas"]["casos"] = raw["ramos"][0]["pruebas"]["casos"][:3]
    found = await report(raw)
    assert not found["passed"]
    assert any("sin-doble-factor" in x for x in found["untried"])


async def test_the_screen_describes_each_line(api):  # noqa: F811
    sections = {s["key"]: s for s in (await api.call(ALEX, "GET", ""))["sections"]}
    assert sections["ciber"]["line"] == "ciber" and sections["ciber"]["approver"] == "senior_underwriter"
    assert sections["siniestros_ciber"]["approver"] == "senior_claims"
    assert {"servicios_expuestos", "prima"} <= {f["name"] for f in sections["ciber"]["facts"]}
    assert "rechazar" not in sections["siniestros_ciber"]["actions"]


async def test_the_screen_knows_how_to_describe_a_line_that_does_not_exist_yet(api):  # noqa: F811
    new = (await api.call(ALEX, "GET", ""))["new_line"]
    assert {f["name"] for f in new["facts"]} == {"suma_asegurada", "prima"}
    assert {x["id"] for x in new["lookups"]} == {"dominio", "siniestralidad", "ubicacion"}
    assert "rechazar" in new["actions"] and "rechazar" not in new["claim_actions"]


async def test_a_line_no_longer_sold_keeps_its_name():
    base = Database()
    with_rules(base, COMPANY_A)
    raw = COMPANY_A.model_dump(mode="json")
    raw.pop("ramos")
    with_rules(base, check(raw), "v2")
    async with base.session() as s:
        assert await cases.lines(s) == [{"kind": "CIBER", "label": "Ciber", "active": False}]


async def test_an_installation_is_not_examined_on_lines_it_does_not_have():
    """En la plataforma no están las carpetas de todas las Compañías: se usan las reglas en vigor."""
    with mock.patch("aip.evals.runner.company_package", side_effect=AssertionError("no hay carpetas")):
        for package, more in ((COMPANY_A, 0), (COMPANY_B, 3)):
            found = await classification.run_classification(
                agent_config(registry.CLASSIFICATION, {}), package=package
            )
            assert found["passed"] and found["cases"] == len(classification.dataset()) - more
            readers = {a: agent_config(a, {}) for a in registry.READERS}
            read = await reading.run_reading(readers, reading.dataset(), package)
            assert read["cases"] == len(reading.dataset()) - (5 if more else 0)
