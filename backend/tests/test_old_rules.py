"""Property y Life son Ramos (ADR 016): lo guardado antes sigue valiendo, y lo que hacían se escribe en su definición.

`old_rules/` es el contenido y los ficheros de las dos Compañías tal como eran en el formato 1. No se edita."""

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import COMPANY_A, COMPANY_B, case_input, part, policy
from test_workflows import result, reviewing, scenario

from aip.contracts import Evidence, Extraction, Route
from aip.llm.client import from_structured
from aip.registry import AGENT_BY_KIND, LINE_AGENT, agent_for
from aip.rulebook_files import InvalidPackage, check, parse
from aip.rulebook_store import package_of
from aip.rulebook_v1 import OLD, upgrade
from aip.rules import company
from aip.rules.engine import untried
from aip.rules.form import fields
from aip.services import evaluation

live = pytest.mark.asyncio(loop_scope="session")
SAVED = {
    p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (Path(__file__).parent / "old_rules").iterdir()
}
OLD_RULES = {name: saved["content"] for name, saved in SAVED.items()}
NOW = {"compania-a": COMPANY_A, "compania-b": COMPANY_B}


def without_cases(raw: dict) -> dict:
    raw = copy.deepcopy(raw)
    for name in OLD:
        part(raw, name)["pruebas"]["casos"] = []
    for line in raw["ramos"]:
        for later in ("otras_franquicias", "validez_oferta_dias"):  # son de la Oferta (ADR 023)
            line["condiciones"].pop(later)
        for later in ("duracion_meses", "formas_de_pago", "impuestos"):  # son del contrato (ADR 027)
            line["condiciones"].pop(later, None)
        line["condiciones"].pop("cambios_del_broker", None)  # es de la Oferta (ADR 028)
    # El siniestro de una cobertura que solo tiene quien la pide en su Oferta.
    types = raw["siniestros"]["condiciones"]["cobertura_por_tipo"]
    types[:] = [t for t in types if t["cobertura"] != "Daños eléctricos"]
    raw.pop("renovaciones")  # es una sección nueva (ADR 024)
    raw.pop("herramientas", None)  # Catastro sigue contestando lo mismo, desde fuera (ADR 029)
    raw.pop("integraciones", None)  # lo de fuera no cambia ninguna decisión (ADR 030)
    return raw | {"ramos": sorted(raw["ramos"], key=lambda x: x["id"])}


def changed(base=COMPANY_A, line: str = "property", **over) -> dict:
    raw = base.model_dump(mode="json")
    part(raw, line).update(over)
    return raw


# --- Lo guardado con el formato anterior ---------------------------------------------------------------
@pytest.mark.parametrize("name", sorted(NOW))
def test_the_old_rules_say_the_same_as_the_new_ones(name):
    """Solo se han añadido casos de prueba, las condiciones de la Oferta y las renovaciones: criterios, condiciones, campos y prima son los mismos."""
    old, new = check(OLD_RULES[name]).model_dump(mode="json"), NOW[name].model_dump(mode="json")
    assert OLD_RULES[name]["formato"] == 1 and old["formato"] == 2
    assert without_cases(old) == without_cases(new)
    for line in OLD:
        was, now = (part(x, line)["pruebas"]["casos"] for x in (old, new))
        assert now[: len(was)] == was


@pytest.mark.parametrize("name", sorted(NOW))
def test_a_published_version_is_read_without_touching_it(name):
    stored = copy.deepcopy(OLD_RULES[name])
    row = SimpleNamespace(digest=f"huella-antigua-{name}", content=stored)
    assert {"property", "life"} <= set(package_of(row).sections())
    assert stored == OLD_RULES[name]
    now = NOW[name].model_dump(mode="json")
    assert upgrade(now) is now


@pytest.mark.parametrize("name", sorted(NOW))
def test_old_files_can_still_be_imported(name):
    files = SAVED[name]["files"]
    assert "property/prima.yaml" in files and "ramos/property/prima.yaml" not in files
    assert parse(files) == check(OLD_RULES[name])


# --- Lo que ahora se escribe en la definición --------------------------------------------------------------
def test_each_line_keeps_its_agent():
    assert {k: agent_for(k) for k in ("PROPERTY", "LIFE")} == {
        "PROPERTY": "property-uw-agent",
        "LIFE": "life-uw-agent",
    }
    assert agent_for("CIBER") == LINE_AGENT and "CIBER" not in AGENT_BY_KIND


def test_insurance_on_people_is_never_rejected_automatically():
    """Ni en Life ni en otro ramo que use la tabla de mortalidad, lo escriba como lo escriba la Compañía."""
    with pytest.raises(InvalidPackage, match="seguro de personas"):
        check(changed(line="life", rechazo="automatico"))
    raw = COMPANY_A.model_dump(mode="json")
    copy_ = copy.deepcopy(part(raw, "life")) | {"id": "decesos", "nombre": "Decesos"}
    raw["ramos"].append(copy_)
    check(raw)
    copy_["rechazo"] = "automatico"
    with pytest.raises(InvalidPackage, match="seguro de personas"):
        check(raw)


def test_any_line_can_choose_to_propose_its_rejections():
    data = scenario("property_reject")
    ex = from_structured("PROPERTY", data, fields("PROPERTY", COMPANY_A))
    found = {
        "ubicacion": evaluation.geo(data["direccion"]),
        "catastro": evaluation.building(data["direccion"]),
        "siniestralidad": evaluation.losses(data["nif"]),
    }
    routes = [
        company.underwrite("PROPERTY", ex, {"lookups": found}, p, 0.9)[1]
        for p in (COMPANY_A, check(changed(rechazo="propuesta")))
    ]
    assert [d.route for d in routes] == [Route.AUTO_REJECT, Route.HUMAN_REVIEW]
    assert routes[1].reasons[0].startswith("Propuesta de rechazo. ")


def test_a_field_is_asked_only_while_a_rule_uses_it():
    def asked(package):
        return {f.name for f in fields("LIFE", package) if f.critical}

    assert "imc" in asked(COMPANY_A) and "imc" not in asked(COMPANY_B)
    # La mortalidad sale de la edad y del tabaco: hacen falta aunque ningún criterio los nombre.
    raw = changed(line="life", criterios=[], pruebas={})
    assert {"edad", "fumador"} <= asked(check(raw))


def test_a_lookup_with_two_facts_needs_both_with_their_type():
    for wrong in ("edad", ["fumador", "edad"], ["edad", "imc"]):
        with pytest.raises(InvalidPackage, match="mortalidad"):
            check(changed(line="life", consultas=[{"consulta": "mortalidad", "con": wrong}]))


def test_only_a_text_field_is_researched():
    with pytest.raises(InvalidPackage, match="Investigación"):
        check(changed(investigacion={"actividad": "superficie", "direccion": "direccion"}))


@pytest.mark.parametrize(
    ("written", "factor"),
    [("Rociadores", 0.85), ("Sin rociadores", 1.1), ("BIEs, sin rociadores", 0.95), ("Nada", 1.1)],
)
def test_a_text_is_reduced_to_the_options_of_the_tariff(written, factor):
    ex = from_structured("PROPERTY", scenario("property_auto") | {"proteccion": written})
    found = {"lookups": {"ubicacion": evaluation.geo(ex.val("direccion")), "siniestralidad": {"count": 0}}}
    rating = company.underwrite("PROPERTY", ex, found, COMPANY_A, 0.9)[0]
    assert next(s["factor"] for s in rating.breakdown if s["label"].startswith("Protección")) == factor


def test_what_catastro_does_not_know_is_not_a_doubt():
    data = scenario("property_auto") | {"suma_asegurada": 900_000}
    ex = from_structured("PROPERTY", data, fields("PROPERTY", COMPANY_A))
    found = {"ubicacion": evaluation.geo(data["direccion"]), "siniestralidad": {"count": 0}}
    for catastro in ({"found": False}, {"found": True, "year": data["anio_construccion"]}):
        lookups = {"lookups": found | {"catastro": catastro}}
        assert company.underwrite("PROPERTY", ex, lookups, COMPANY_A, 0.9)[1].route == Route.AUTO_APPROVE


def test_a_rule_already_in_force_without_a_case_does_not_block_other_changes():
    active = check(OLD_RULES["compania-a"])
    assert "Property: criterio «prima-alta»" in untried(active)
    raw = active.model_dump(mode="json")
    raw["pagos"]["condiciones"]["tope_diario"] = 40_000
    assert untried(check(raw), active) == []
    # Si se cambia ese criterio, ya hay que probarlo.
    rule = next(r for r in part(raw, "property")["criterios"] if r["id"] == "prima-alta")
    rule["si"][0]["valor"] = 90_000
    assert untried(check(raw), active) == ["Property: criterio «prima-alta»"]


# --- Workflow ----------------------------------------------------------------------------------------------
@live
async def test_property_and_life_ask_the_lookups_of_their_definition(harness):
    for kind, name in (("PROPERTY", "property_auto"), ("LIFE", "life_auto")):
        inp = case_input(kind, "SOL", scenario(name))
        done = await result(await harness.start("LineUnderwritingWorkflow", inp, inp.case_id))
        assert done.status == "PENDING_SIGNATURE"
    asked = [tool for tool, _ in harness.world.lookups]
    assert sorted(asked[:3]) == ["catastro", "evaluation.geo", "evaluation.losses"]
    assert asked[3:] == ["evaluation.actuarial"]
    assert "sublimites" not in harness.world.pas["policy"]["terms"]


@live
@pytest.mark.parametrize("old", [True, False], ids=["formato-1", "formato-2"])
async def test_a_policy_with_old_rules_can_still_be_changed(harness, old):
    """Una póliza emitida con el formato anterior cambia de prima igual que una de ahora."""
    harness.world.rules = {"v1": check(OLD_RULES["compania-a"]) if old else COMPANY_A}
    mine = policy("POL-2026-1002") | {"rules_version": "v1"}
    mine["terms"] = mine["terms"] | {"nif": mine["holder_nif"]}
    harness.world.policies[mine["id"]] = mine
    data = scenario("endorsement_auto")
    inp = case_input("ENDORSEMENT", "SUP", data)
    await result(await harness.start("EndorsementWorkflow", inp, inp.case_id))
    sent = harness.world.pas["endorsement"]
    total = data["suma_asegurada"] / mine["terms"]["suma_asegurada"]
    assert sent["premium_delta"] == pytest.approx(mine["premium"] * (total * 1.06 - 1), abs=0.02)
    # La siniestralidad no cambia con el Suplemento: no se vuelve a mirar.
    assert "evaluation.losses" not in [tool for tool, _ in harness.world.lookups]


@live
async def test_moving_a_property_policy_compares_both_addresses(harness):
    mine = policy("POL-2026-1002") | {"rules_version": "v1"}
    harness.world.policies[mine["id"]] = mine
    data = scenario("endorsement_auto") | {"suma_asegurada": None, "direccion": "Calle Inventada 1"}
    inp = case_input("ENDORSEMENT", "SUP", data)
    await reviewing(harness, await harness.start("EndorsementWorkflow", inp, inp.case_id))
    assert [t for t, _ in harness.world.lookups].count("evaluation.geo") == 2
    assert any("nueva ubicación" in r for r in harness.world.reasons()), harness.world.reasons()


def test_the_old_answers_of_an_open_case_are_understood():
    values = scenario("life_auto")
    ex = Extraction(fields={k: Evidence(value=v, confidence=1, verified=True) for k, v in values.items()})
    table = evaluation.mortality(values["edad"], values["fumador"])
    old, new = (
        company.underwrite("LIFE", ex, e, COMPANY_A, 0.9)
        for e in ({"actuarial": table}, {"lookups": {"mortalidad": table}})
    )
    assert old == new and old[0].premium == 218.7
    assert company.answers({"geo": {"found": False}}) == {
        "ubicacion": {"found": False},
        "siniestralidad": {"count": 0},
    }
