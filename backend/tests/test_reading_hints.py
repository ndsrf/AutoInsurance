"""Indicaciones de lectura: cómo afina cada Compañía la lectura de un campo (ADR 017)."""

import json

import pytest
from conftest import CARLOS, COMPANY_A, MARTA, part
from sqlalchemy import select
from test_rules_lifecycle import ANA, SUPER, api, content, report  # noqa: F401

from aip import registry
from aip.contracts import Gap
from aip.db import AgentVersion, Case, LlmCall
from aip.documents.generator import mail_pdf
from aip.evals import reading
from aip.evals.runner import agent_config
from aip.llm import client
from aip.llm.client import build_prompt, extract
from aip.rulebook import with_hints_of
from aip.rulebook_files import InvalidPackage, check, dump, parse
from aip.rules.form import fields

ALIAS = {"tambien_aparece_como": ["Cifra de negocio"]}
TOLD = {
    "como_leerlo": "La del último ejercicio cerrado, sin IVA.",
    "no_confundir_con": ["Facturación prevista"],
    "ejemplo": "Ventas netas 2025: 1,2 M€ son 1200000",
}
CFG = agent_config(registry.LINE_AGENT, {})
MAIL = (
    "Tomador: Talleres Ficticios SL\nNIF/CIF: B12345674\nSuma asegurada: 300.000 EUR\nSector de actividad: Comercio\n"
    "Cifra de negocio: 1.200.000 EUR\nDominio web: ficticia.example\nDoble factor de autenticación: Sí\nCopias de seguridad: diarias"
)


def hinted(name: str = "facturacion", section: str = "ciber", **hints) -> dict:
    raw = content()
    line = part(raw, section)
    next(f for f in [line["suma"] | {"id": "suma"}, *line["campos"]] if f["id"] == name).update(hints)
    if name == "suma":
        line["suma"] |= hints
    return raw


def test_hints_are_written_in_files_and_only_change_the_fingerprint_when_used():
    package = check(hinted(**ALIAS, **TOLD))
    assert parse(dump(package)) == package
    text = dump(package)["ramos/ciber/campos.yaml"]
    assert "como_leerlo: La del último ejercicio cerrado, sin IVA." in text
    assert text.count("tambien_aparece_como") == 1  # las vacías no se escriben
    assert package.digest() != COMPANY_A.digest()
    assert with_hints_of(package, COMPANY_A).digest() == COMPANY_A.digest()
    old = COMPANY_A.model_dump(mode="json")
    for line in old["ramos"]:
        for f in (line["suma"], *line["campos"]):
            for k in ("como_leerlo", "tambien_aparece_como", "no_confundir_con", "ejemplo"):
                del f[k]
    assert check(old).digest() == COMPANY_A.digest()


@pytest.mark.parametrize(
    ("hints", "why"),
    [
        ({"tambien_aparece_como": ["Suma asegurada"]}, "ya es el nombre de «suma_asegurada»"),
        ({"tambien_aparece_como": ["dominio web"]}, "ya es el nombre de «web»"),
        ({"tambien_aparece_como": ["Ventas"], "no_confundir_con": ["ventas"]}, "a la vez"),
        ({"no_confundir_con": ["Facturación anual"]}, "a la vez"),
        ({"tambien_aparece_como": ["Ventas: netas"]}, "formato"),
        ({"como_leerlo": "x" * 301}, "demasiado largo"),
    ],
)
def test_hints_that_would_mislead_are_rejected(hints, why):
    with pytest.raises(InvalidPackage, match=why):
        check(hinted(**hints))


def test_each_step_receives_the_hints_of_its_fields():
    specs = fields("CIBER", check(hinted(**ALIAS, **TOLD)))
    told = (
        "- facturacion: Facturación anual (money)\n  Cómo leerlo: La del último ejercicio cerrado, sin IVA.\n"
        "  También aparece como: Cifra de negocio\n  No confundir con: Facturación prevista\n"
        "  Ejemplo: Ventas netas 2025: 1,2 M€ son 1200000\n"
    )
    page = "Cifra de negocio: 1.200.000 EUR"
    assert told in build_prompt(CFG.ingestion, "CIBER", [page], specs)[0]
    found = [client.mock.Passage("facturacion", 1, page)]
    assert told in client.interpretation_prompt(CFG, specs, found)[0]
    # Sin indicaciones, el prompt es el de siempre.
    plain = build_prompt(CFG, "CIBER", [page], fields("CIBER", COMPANY_A))[0]
    assert "- facturacion: Facturación anual (money)\n- web:" in plain
    total = fields("CIBER", check(hinted("suma", como_leerlo="Por siniestro y año.")))
    assert "Por siniestro y año." in build_prompt(CFG, "CIBER", [page], total)[0]


async def test_another_name_finds_the_field_and_the_quote_is_still_checked():
    async def read(package, page):
        return (await extract(CFG, "CIBER", [page], specs=fields("CIBER", package)))[0].fields["facturacion"]

    named = check(hinted(**ALIAS))
    assert (await read(COMPANY_A, MAIL)).value is None
    found = await read(named, MAIL)
    assert (found.value, found.quote, found.verified) == (1_200_000, "Cifra de negocio: 1.200.000 EUR", True)
    lower = check(hinted(tambien_aparece_como=["cifra de negocio"]))
    assert (await read(lower, MAIL)).value == 1_200_000
    # Lo que no se entiende no se pide al bróker: lo mira una persona.
    vague = "La cifra de negocio ronda el millón y medio."
    assert (await read(COMPANY_A, vague)).gap == Gap.ABSENT
    assert (await read(named, vague)).gap == Gap.UNCLEAR


async def test_new_hints_go_through_the_golden_datasets():
    assert (await report(content(ciber={"franquicia": 1234})))["reading"] is None
    found = (await report(hinted(**ALIAS)))["reading"]
    assert found["passed"] and found["cases"] == 5 and found["decision_cases"] == 5
    assert set(found["layouts"]) == {"Formato conocido", "Logo y tabla", "Escaneado", "Correo sin PDF"}
    assert set(found["readers"]) == {registry.LINE_AGENT, *registry.READING_HELPERS}
    (field,) = found["fields"]
    # Cuatro de lectura y tres de decisión: el Formato conocido lo lee el código y no prueba nada.
    assert (field["field"], field["cases"], field["untested"]) == ("facturacion", 7, [])


async def test_hints_that_read_worse_are_not_approved(monkeypatch):
    """Un lector que obedece una mala indicación: deja de encontrar el dato."""
    real = client.INTERPRET.mock

    def obedient(kind, material, specs=None):
        out = real(kind, material, specs=specs)
        bad = {s.name for s in specs or () if "ignóralo" in s.how}
        return out | {"fields": [f | ({"value": ""} if f["name"] in bad else {}) for f in out["fields"]]}

    monkeypatch.setattr(client, "INTERPRET", client.Step(client.OUTPUT_SCHEMA, obedient))
    found = await report(hinted(como_leerlo="Si no está auditada, ignóralo."))
    assert not found["passed"] and not found["reading"]["passed"]
    assert "Logo y tabla" in found["reading"]["worse"]
    assert {"facturacion"} <= {r["field"] for r in found["reading"]["regressions"]}


async def save(api, raw: dict) -> dict:  # noqa: F811
    version = (await api.call(CARLOS, "POST", "/drafts", 201, json={"content": raw}))["version"]
    return await api.call(CARLOS, "POST", f"/versions/{version}/evaluate")


async def test_what_the_simulated_reader_ignores_is_not_taken_as_proven(api, monkeypatch):  # noqa: F811
    found = await save(api, hinted(**TOLD))
    assert "simulado no lee las indicaciones de Facturación anual" in found["blocker"]
    why = await api.approve(MARTA, found["version"], 409)
    assert "MOCK_LLM=false" in why["detail"]
    assert set(found["evaluation"]["reading"]["fields"][0]["untested"]) == set(TOLD)
    # Otro nombre sí lo busca, así que esa parte se puede aprobar.
    ready = await save(api, hinted(**ALIAS))
    assert ready["blocker"] is None


async def test_a_field_without_cases_is_not_approved(api):  # noqa: F811
    raw = content()
    own = {"id": "empleados", "etiqueta": "Número de empleados", "tipo": "entero", "si_falta": "revisar"}
    part(raw, "ciber")["campos"].append(own)
    plain = await save(api, raw)
    assert plain["evaluation"]["passed"] and plain["evaluation"]["reading"] is None
    part(raw, "ciber")["campos"][-1] = own | {"tambien_aparece_como": ["Plantilla media"]}
    found = await save(api, raw)
    assert not found["evaluation"]["passed"]
    assert "ningún caso del Golden Dataset trae Número de empleados" in found["blocker"]


async def test_another_reader_needs_another_evaluation(api):  # noqa: F811
    found = await save(api, hinted(**ALIAS))
    with api.db.session().s as s:
        for row in s.scalars(select(AgentVersion).where(AgentVersion.agent_id == registry.INGESTION)):
            row.version = "v2"
        s.commit()
    why = await api.approve(MARTA, found["version"], 409)
    assert "Ha cambiado la versión de quien lee" in why["detail"]


async def test_a_reading_can_be_tried_before_saving_it(api):  # noqa: F811
    def sent(raw: dict, pdf: bytes = b"", section: str = "ciber") -> dict:
        file = pdf or mail_pdf("Seguro de ciberriesgo", MAIL)
        return {
            "data": {"content": json.dumps(raw), "section": section},
            "files": {"file": ("solicitud.pdf", file, "application/pdf")},
        }

    found = await api.call(CARLOS, "POST", "/read", **sent(hinted(**ALIAS, como_leerlo="La última.")))
    field = {f["name"]: f for f in found["fields"]}["facturacion"]
    assert (field["value"], field["page"], field["quote"]) == (
        1_200_000,
        1,
        "Cifra de negocio: 1.200.000 EUR",
    )
    assert field["before"]["value"] is None and field["untested"] == ["como_leerlo"]
    assert found["compared"] and found["with_ai"] and found["simulated"]
    # Sin cambios no hay nada que comparar, y un Formato conocido lo lee el código.
    assert not (await api.call(CARLOS, "POST", "/read", **sent(content())))["compared"]
    known = (reading.FOLDER / "L20.pdf").read_bytes()
    assert not (await api.call(CARLOS, "POST", "/read", **sent(hinted(**ALIAS), known)))["with_ai"]
    # No guarda nada, salvo el consumo.
    assert await api.statuses() == {"v1": "active"} and not api.db.rows(select(Case))
    assert {c.agent_id for c in api.db.rows(select(LlmCall))} == {
        registry.LINE_AGENT,
        *registry.READING_HELPERS,
    }
    await api.call(CARLOS, "POST", "/read", 422, **sent(content(), section="siniestros"))
    await api.call(CARLOS, "POST", "/read", 422, **sent(content(), b"no es un PDF"))
    for who in (ANA, SUPER):
        await api.call(who, "POST", "/read", 403, **sent(content()))
