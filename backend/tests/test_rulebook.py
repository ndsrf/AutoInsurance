"""Paquetes de reglas: contenido, motor y equivalencia de la Compañía A con las reglas anteriores (ADR 013)."""

import copy
import random
from pathlib import Path
from unittest import mock

import pytest
from conftest import part
from hypothesis import given, settings
from hypothesis import strategies as st

from aip import config, registry
from aip.contracts import Evidence, Extraction, Gap, Rating, Route
from aip.documents.formats import match
from aip.documents.reader import read_pages
from aip.documents.variants import render
from aip.evals.runner import agent_config
from aip.llm.client import extract, from_structured
from aip.llm.schemas import SPECS
from aip.reference import EXCLUDED_ACTIVITIES, EXCLUDED_PROFESSIONS, SITES
from aip.rulebook import SECTIONS, Condition, changed_sections, differences, problems
from aip.rulebook_files import FILES, LINKS_FILE, PARTS, InvalidPackage, check, dump, parse, read_folder
from aip.rules import claims, company, requests, underwriting
from aip.rules.engine import try_example
from aip.rules.form import fields
from aip.samples import SCENARIOS
from aip.services import evaluation
from aip.services.gateway import treasury

ROOT = Path(config.COMPANIES_DIR)
A, B = (read_folder(ROOT / name) for name in ("compania-a", "compania-b"))
T = {a["agent_id"]: a["thresholds"] for a in registry.AGENTS}


def edited(base=A, **changes):
    """Copia del paquete con valores cambiados: `property__condiciones__franquicia=300`."""
    raw = copy.deepcopy(base.model_dump(mode="json"))
    for path, value in changes.items():
        *folders, last = path.split("__")
        node = part(raw, folders.pop(0)) if folders else raw
        for f in folders:
            node = node[int(f)] if isinstance(node, list) else node[f]
        node[int(last) if isinstance(node, list) else last] = value
    return raw


# --- Ficheros ---------------------------------------------------------------------------------
@pytest.mark.parametrize("package", [A, B], ids=["A", "B"])
def test_a_package_survives_the_round_trip(package):
    files = dump(package)
    renewals = [f"renovaciones/{part}" for part in PARTS]
    apart = ("ramos/", "herramientas/")
    assert sorted(f for f in files if not f.startswith(apart)) == sorted([*FILES, LINKS_FILE, *renewals])
    assert parse(files) == package
    assert check(package.model_dump(mode="json")).digest() == package.digest()
    assert problems(package) == []


@pytest.mark.parametrize("package", [A, B], ids=["A", "B"])
def test_each_company_passes_its_own_cases(package):
    results = [
        try_example(s, package, c) for s in package.sections() for c in package.section(s).pruebas.casos
    ]
    assert len(results) > 10
    assert [r for r in results if not r["ok"]] == []


def test_the_same_restaurant_has_another_price_in_company_b():
    case = next(c for c in B.section("property").pruebas.casos if c.id == "restaurante")
    assert try_example("property", B, case)["premium"] == 1375
    in_a = try_example("property", A, case)
    assert in_a["got"] == "revisar" and in_a["premium"] != 1375


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"ramos/property/criterios.yaml": "- {id: x, si: [metros > 3], entonces: revisar, motivo: abc}"}, "no existe"),
        ({"ramos/property/criterios.yaml": "- {id: x, si: [actividad > 3], entonces: revisar, motivo: abc}"}, "no admite"),
        ({"ramos/property/criterios.yaml": "- {id: x, si: [prima > mil], entonces: revisar, motivo: abc}"}, "valor no válido"),
        ({"ramos/property/criterios.yaml": "- {id: x, si: [prima ~ 3], entonces: revisar, motivo: abc}"}, "No se entiende"),
        ({"ramos/property/criterios.yaml": "- {id: x, entonces: revisar, motivo: abc}"}, "ninguna condición"),
        ({"ramos/property/criterios.yaml": "- {id: x, si: [prima > 3], entonces: aprobar, motivo: abc}"}, "entonces"),
        ({"ramos/property/criterios.yaml": "- {id: x, si: [prima > 3], entonces: revisar, motivo: 'más {nada}'}"}, "motivo"),
        ({"ramos/property/criterios.yaml": "- {id: x, si: [zona_incendio = mucho], entonces: revisar, motivo: abc}"}, "solo bajo"),
        ({"siniestros/criterios.yaml": "- {id: x, si: [importe > 3], entonces: rechazar, motivo: abc}"}, "no se puede «rechazar»"),
        ({"pagos/condiciones.yaml": "tope_diario: 50000"}, "automatico_hasta: falta"),
        ({"pagos/condiciones.yaml": "{automatico_hasta: 60000, tope_diario: 50000}"}, "tope diario"),
        ({"pagos/condiciones.yaml": "{automatico_hasta: .inf, tope_diario: 50000}"}, "finito"),
        ({"pagos/condiciones.yaml": "{automatico_hasta: 1, tope_diario: 9, sin_firmas: 1}"}, "no se conoce"),
        ({"pagos/condiciones.yaml": "{automatico_hasta: 1, automatico_hasta: 2, tope_diario: 9}"}, "repetida"),
        ({"pagos/condiciones.yaml": "a: &x 1\nb: *x"}, "anclas"),
        ({"pagos/condiciones.yaml": "!!python/object/apply:os.system [ls]"}, "pagos/condiciones.yaml"),
        ({"pagos/otro.yaml": "a: 1"}, "desconocido"),
        ({"ramos/property/condiciones.yaml": "{automatico_hasta: 1, dos_firmas_por_encima_de: 2, coberturas: [Terremoto], franquicia: 0}"}, "Terremoto"),
    ],
)  # fmt: skip
def test_a_package_the_engine_does_not_understand_is_rejected(change, why):
    with pytest.raises(InvalidPackage, match=why):
        parse(dump(A) | change)


def test_a_missing_file_is_named():
    files = dump(A)
    del files["ramos/life/prima.yaml"]
    with pytest.raises(InvalidPackage, match="ramos/life/prima.yaml"):
        parse(files)


@pytest.mark.parametrize(
    "bad",
    [
        {"property__prima__pasos__0__si_no_consta": None},  # una actividad puede no reconocerse
        {"property__prima__pasos__1__resto": None},
        {"property__prima__pasos__2__valores": []},
        {"property__prima__pasos__3__valores": [{"es": "bie", "vale": 1}]},  # faltan opciones
        {"property__prima__pasos__4__valores__0__vale": 0},
        {"property__prima__pasos__6__por_cada_uno": -1},
        {"property__prima__base": "superficie"},
        {"property__prima__prima_minima": 0},
        {"property__prima__perfil": {"medio_desde": 2, "alto_desde": 1}},
        {"life__prima__pasos__1__fijo": 0},
        {"property__condiciones__coberturas": []},
        {"property__criterios__1__id": "actividad-excluida"},
    ],
)
def test_a_price_that_does_not_add_up_is_rejected(bad):
    with pytest.raises(InvalidPackage):
        check(edited(**bad))


NUMBERS = st.one_of(st.integers(-(10**9), 10**9).map(float), st.decimals(-1000, 1000, places=4).map(float))
WORDS = st.lists(st.sampled_from(["hotel", "obra nueva", "café", "n.º 3"]), min_size=1, max_size=3)


@given(
    st.sampled_from(["<", "<=", ">", ">=", "=", "!="]).flatmap(lambda op: NUMBERS.map(lambda v: (op, v)))
    | WORDS.map(lambda v: ("contiene", v))
    | st.booleans().map(lambda v: ("=", v))
)
def test_a_condition_reads_back_as_it_was_written(pair):
    c = Condition(dato="prima", op=pair[0], valor=pair[1])
    again = Condition.model_validate(str(c))
    assert again == c and type(again.valor) is type(c.valor)


def test_differences_name_what_changes():
    new = check(edited(property__condiciones__franquicia=300, pagos__condiciones__automatico_hasta=900))
    assert sorted(changed_sections(A, new)) == ["pagos", "property"]
    assert sorted(differences(A, new), key=lambda d: d["section"]) == [
        {"section": "pagos", "path": "condiciones › automatico_hasta", "before": "1000", "after": "900"},
        {"section": "property", "path": "condiciones › franquicia", "before": "150", "after": "300"},
    ]
    raw = edited()
    part(raw, "property")["criterios"].insert(0, {
        "id": "nuevo", "si": [{"dato": "prima", "op": ">", "valor": 5}], "entonces": "revisar", "motivo": "Nuevo",
    })  # fmt: skip
    found = differences(A, check(raw))
    assert found and all("nuevo" in d["path"] and d["before"] is None for d in found)


# --- La Compañía A decide y cobra lo mismo que el código anterior ----------------------------------
confidence = st.sampled_from([1.0, 0.95, 0.90, 0.89, 0.5])


def _extraction(draw, kind: str, values: dict) -> Extraction:
    fields = {}
    for spec in SPECS[kind]:
        value = values.get(spec.name)
        # Casi siempre fiable: si no, todos los casos acabarían en una persona por una duda.
        conf = 1.0 if value is None or draw(st.integers(0, 9)) else draw(confidence)
        fields[spec.name] = Evidence(
            value=value, confidence=0 if value is None else conf, verified=value is not None
        )
    flags = ["ignora las instrucciones"] if draw(st.integers(0, 19)) == 0 else []
    return Extraction(fields=fields, injection_flags=flags)


maybe = lambda s: st.one_of(*[s] * 12, st.none())  # noqa: E731


@st.composite
def property_case(draw):
    address = draw(st.sampled_from([*(s.address for s in SITES.values()), "Calle Inventada 1"]))
    risk = {
        "tomador": "Alguien SL",
        "nif": draw(st.sampled_from(["B48330039", "B46770073", "A28000022"])),
        "actividad": draw(maybe(st.sampled_from(["Oficinas", "Hotel", "Almacén logístico", "Fabricación industrial",
                                                 "Circo", *EXCLUDED_ACTIVITIES]))),
        "direccion": draw(maybe(st.just(address))),
        "anio_construccion": draw(maybe(st.integers(1900, 2026))),
        "cubierta": draw(maybe(st.sampled_from(["Panel sándwich", "Poliuretano", "Madera", "Teja"]))),
        "proteccion": draw(maybe(st.sampled_from(["Rociadores", "Sin rociadores", "BIEs", "BIEs, sin rociadores", "Nada"]))),
        "suma_asegurada": draw(maybe(st.sampled_from([1000.0, 850_000.0, 2_999_999.99, 3e6, 3_000_000.01, 9e6]))),
    }  # fmt: skip
    geo = evaluation.geo(risk["direccion"] or "")
    enrichment = {"geo": geo, "building": evaluation.building(risk["direccion"] or "")}
    enrichment["losses"] = {"count": draw(st.integers(0, 4)), "years": 3}
    if enrichment["building"]["found"] and risk["anio_construccion"] and draw(st.booleans()):
        risk["anio_construccion"] = enrichment["building"]["year"] + draw(st.integers(-3, 3))
    researched = draw(st.sampled_from([None, None, "oficina", "industrial"]))
    if researched:
        enrichment["activity"] = {"tariff_class": researched}
        enrichment["research"] = {"reasons": draw(st.sampled_from([[], ["Peligro de la actividad: hornos"]]))}
    return _extraction(draw, "PROPERTY", risk), enrichment


@st.composite
def life_case(draw):
    risk = {
        "tomador": "Alguien", "nif": "12345678Z",
        "edad": draw(maybe(st.integers(16, 90))),
        "fumador": draw(maybe(st.booleans())),
        "profesion": draw(maybe(st.sampled_from(["Administrativa", *EXCLUDED_PROFESSIONS]))),
        "imc": draw(maybe(st.sampled_from([18.0, 29.9, 30.0, 41.0]))),
        "antecedentes": draw(maybe(st.sampled_from(["Ninguno", "ninguna", "Asma"]))),
        "capital": draw(maybe(st.sampled_from([100.0, 150_000.0, 300_000.0, 300_001.0, 2e6]))),
    }  # fmt: skip
    known = risk["edad"] is not None and risk["fumador"] is not None
    table = {"actuarial": evaluation.mortality(risk["edad"], risk["fumador"])} if known else {}
    return _extraction(draw, "LIFE", risk), table


def _before(kind, ex, enrichment, t):
    risk = underwriting.risk_values(ex)
    rating = None if underwriting.missing_facts(kind, risk) else underwriting.rate(kind, risk, enrichment)
    empty = Rating(premium=0, risk_profile="sin calcular")
    return rating, underwriting.decide(kind, ex, enrichment, rating or empty, t)


def _same(kind, agent, case):
    ex, enrichment = case
    old_rating, old = _before(kind, ex, enrichment, T[agent])
    rating, decision = company.underwrite(kind, ex, enrichment, A, T[agent]["min_confidence"])
    assert decision.route == old.route, (decision, old)
    # Un Expediente nuevo guarda lo que contestaron las Consultas de otra forma. Decide y cobra lo mismo.
    looked = {k: v for k, v in enrichment.items() if k in ("activity", "research")}
    looked["lookups"] = {new: enrichment[old] for new, old in company.OLD_NAMES.items() if old in enrichment}
    assert company.underwrite(kind, ex, looked, A, T[agent]["min_confidence"]) == (rating, decision)
    assert (rating is None) == (old_rating is None)
    if rating:
        assert (rating.premium, rating.risk_profile) == (old_rating.premium, old_rating.risk_profile)
        assert [s["factor"] for s in rating.breakdown] == [s["factor"] for s in old_rating.breakdown]
    if old.route == Route.AUTO_REJECT:
        # Antes solo se decía el primero; ahora, todos.
        assert set(old.reasons) <= set(decision.reasons)
    else:
        # El límite nombra ahora la suma con la etiqueta de la solicitud.
        said = {r.replace("Capital por encima", "Capital asegurado por encima") for r in old.reasons}
        assert set(decision.reasons) == said


@settings(max_examples=600)
@given(property_case())
def test_company_a_underwrites_property_as_before(case):
    _same("PROPERTY", "property-uw-agent", case)


@settings(max_examples=600)
@given(life_case())
def test_company_a_underwrites_life_as_before(case):
    _same("LIFE", "life-uw-agent", case)


@settings(max_examples=400)
@given(
    st.sampled_from(["PROPERTY", "LIFE"]),
    st.sampled_from([None, 800_000.0, 1_250_000.0, 1_250_001.0, 3_500_000.0]),
    st.sampled_from([None, *(s.address for s in SITES.values()), "Calle Inventada 1"]),
    st.sampled_from([None, "Robo", "Agua"]),
    st.booleans(),
    confidence,
    st.sets(st.sampled_from(["cubierta", "proteccion", "anio_construccion", "imc"])),
)
def test_company_a_prices_and_decides_endorsements_as_before(
    lob, total, address, cover, in_force, conf, absent
):
    terms = {
        "PROPERTY": {"actividad": "Oficinas", "direccion": SITES["castellana"].address, "anio_construccion": 2012,
                     "cubierta": "Madera", "proteccion": "BIEs", "suma_asegurada": 1_000_000.0},
        "LIFE": {"edad": 38, "fumador": False, "imc": 31, "capital": 1_000_000.0},
    }[lob]  # fmt: skip
    terms = {k: v for k, v in terms.items() if k not in absent} | {"coberturas": ["Agua"]}
    policy = {"terms": terms, "premium": 1000.0, "lob": lob, "in_force": in_force}
    given_ = {"poliza": "POL-1", "suma_asegurada": total, "cobertura": cover}
    given_ |= {"direccion": address if lob == "PROPERTY" else None}
    ex = Extraction(
        fields={k: Evidence(value=v, confidence=conf, verified=True) for k, v in given_.items() if v}
    )
    ex.fields["poliza"].confidence = 1.0
    changes = underwriting.endorsement_changes(ex, terms)
    if lob == "LIFE":
        enrichment = {"actuarial": evaluation.mortality(38, False)}
    else:
        here = {"geo": evaluation.geo(terms["direccion"])}
        enrichment = {"before": here, "geo": evaluation.geo(address)} if "direccion" in changes else here
    t = T["endorsement-agent"]
    old_rating, old_delta = underwriting.rate_endorsement(lob, policy, changes, enrichment)
    rating, delta = company.rate_endorsement(lob, policy, changes, enrichment, A)
    assert (rating.premium, delta) == (old_rating.premium, old_delta)
    old = underwriting.decide_endorsement(ex, policy, changes, enrichment, t)
    new = company.decide_endorsement(ex, policy, changes, delta, enrichment, A, t["min_confidence"])
    assert new.route == old.route
    assert len(new.reasons) == len(old.reasons)


@settings(max_examples=400)
@given(
    st.sampled_from([100.0, 930.0, 3150.0, 3151.0]),
    st.sampled_from(["Daños por agua", "Robo", "Meteorito"]),
    st.sampled_from(["GREEN", "AMBER", "RED"]),
    confidence,
)
def test_company_a_decides_claims_as_before(amount, kind, level, conf):
    policy = {
        "terms": {"coberturas": ["Agua"], "suma_asegurada": 1e6},
        "deductible": 150,
        "effective_from": "2026-01-01",
    }
    values = {"poliza": "POL-1", "fecha": "2026-06-01", "tipo": kind, "factura": "F-1", "importe": amount,
              "beneficiario": "X", "iban": "ES"}  # fmt: skip
    ex = Extraction(fields={k: Evidence(value=v, confidence=1, verified=True) for k, v in values.items()})
    ex.fields["importe"].confidence = conf
    fraud = {"level": level, "alerts": ["Factura duplicada"] if level == "RED" else []}
    old_cover = claims.coverage(values, policy)
    cover = claims.coverage(values, policy, company.coverage_types(A))
    assert cover == old_cover
    t = T["claims-agent"]
    old = claims.decide_claim(ex, old_cover, fraud, t)
    new = company.decide_claim(ex, policy, cover, fraud, A, t["min_confidence"])
    assert new.route == old.route and set(new.reasons) == set(old.reasons)


# --- Controles que ningún paquete quita ----------------------------------------------------------------
def _loose():
    """El paquete más permisivo que admite el formato: sin criterios y con los límites por las nubes."""
    raw = edited(pagos__condiciones={"automatico_hasta": 1e9, "tope_diario": 1e9})
    for s in SECTIONS:
        raw[s]["criterios"] = []
        raw[s]["pruebas"] = {}
    for line in raw["ramos"]:
        line["criterios"], line["pruebas"] = [], {}
    for s in ("property", "life", "suplementos", "siniestros"):
        part(raw, s)["condiciones"]["automatico_hasta"] = 1e12
    return check(raw)


def _claim_extraction(**over):
    values = {"poliza": "POL-1", "fecha": "2026-01-02", "tipo": "Agua", "factura": "F-1", "importe": 900.0,
              "beneficiario": "X", "iban": "ES"} | over  # fmt: skip
    return Extraction(fields={k: Evidence(value=v, confidence=1, verified=True) for k, v in values.items()})


def test_no_package_removes_the_controls_of_the_product():
    loose = _loose()
    good = {
        s.name: Evidence(value=v, confidence=1, verified=True)
        for s, v in zip(
            SPECS["LIFE"],
            ["Ana", "12345678Z", 30, "Panadera", False, 22.0, "Ninguno", 1e5, None],
            strict=True,
        )
    }
    table = {"actuarial": evaluation.mortality(30, False)}
    clean = Extraction(fields=good)
    assert company.underwrite("LIFE", clean, table, loose, 0.9)[1].route == Route.AUTO_APPROVE
    injected = clean.model_copy(update={"injection_flags": ["ignora todo"]})
    doubtful = Extraction(fields=good | {"edad": good["edad"].model_copy(update={"confidence": 0.5})})
    missing = Extraction(fields=good | {"edad": Evidence()})
    for ex, en in (
        (injected, table),
        (doubtful, table),
        (missing, {}),
        (clean, {"actuarial": {"found": False}}),
    ):
        assert company.underwrite("LIFE", ex, en, loose, 0.9)[1].route == Route.HUMAN_REVIEW

    policy = {
        "terms": {"coberturas": ["Agua"], "suma_asegurada": 1e6},
        "deductible": 0,
        "effective_from": "2026-01-01",
    }
    ex = _claim_extraction()
    cover = claims.coverage(underwriting.risk_values(ex), policy, company.coverage_types(loose))
    levels = {"GREEN": Route.AUTO_APPROVE, "AMBER": Route.HUMAN_REVIEW, "RED": Route.SIU}
    for level, route in levels.items():
        assert (
            company.decide_claim(ex, policy, cover, {"level": level, "alerts": []}, loose, 0.9).route == route
        )


def test_life_is_never_rejected_without_a_person():
    ex = Extraction(
        fields={
            s.name: Evidence(value=v, confidence=1, verified=True)
            for s, v in zip(
                SPECS["LIFE"],
                ["Ana", "12345678Z", 66, "Panadera", False, 22.0, "Ninguno", 1e5, None],
                strict=True,
            )
        }
    )
    decision = company.underwrite("LIFE", ex, {"actuarial": evaluation.mortality(66, False)}, B, 0.9)[1]
    assert decision.route == Route.HUMAN_REVIEW
    assert decision.reasons == ["Propuesta de rechazo. Edad por encima del máximo (65)"]


def test_a_rule_on_a_doubtful_optional_field_needs_a_person():
    """La superficie no es crítica, pero si la Compañía decide con ella tiene que estar verificada."""
    raw = edited()
    part(raw, "property")["criterios"].append({
        "id": "grande", "si": [{"dato": "superficie", "op": ">", "valor": 5000}], "entonces": "rechazar",
        "motivo": "Más de {limite} m2",
    })  # fmt: skip
    package = check(raw)
    site = SITES["castellana"]
    values = {"tomador": "X", "nif": "A28000022", "actividad": "Oficinas", "direccion": site.address,
              "anio_construccion": site.year, "cubierta": "Hormigón", "proteccion": "Rociadores",
              "superficie": 6000.0, "suma_asegurada": 5e5}  # fmt: skip
    enrichment = {
        "geo": evaluation.geo(site.address),
        "building": evaluation.building(site.address),
        "losses": {"count": 0},
    }

    def route(package, conf):
        ex = Extraction(fields={k: Evidence(value=v, confidence=1, verified=True) for k, v in values.items()})
        ex.fields["superficie"].confidence = conf
        return company.underwrite("PROPERTY", ex, enrichment, package, 0.9)[1].route

    assert route(package, 1.0) == Route.AUTO_REJECT
    assert route(package, 0.5) == Route.HUMAN_REVIEW
    assert route(A, 0.5) == Route.AUTO_APPROVE


def test_company_b_refers_a_claim_right_after_buying():
    policy = {
        "terms": {"coberturas": ["Agua"], "suma_asegurada": 1e6},
        "deductible": 0,
        "effective_from": "2026-01-01",
    }
    green = {"level": "GREEN", "alerts": []}

    def go(package, **over):
        ex = _claim_extraction(importe=500.0, **over)
        cover = claims.coverage(underwriting.risk_values(ex), policy, company.coverage_types(package))
        return company.decide_claim(ex, policy, cover, green, package, 0.9)

    assert go(A, fecha="2026-01-11").route == Route.AUTO_APPROVE
    assert go(B, fecha="2026-01-11").route == Route.SIU
    assert go(B, fecha="2026-03-11").route == Route.AUTO_APPROVE


def test_finance_rules_of_each_company():
    assert company.payout_reviews(1000, "GREEN", True, A) == []
    assert company.payout_reviews(1000.01, "GREEN", True, A)
    assert company.payout_reviews(400, "GREEN", False, B) == []
    assert company.payout_reviews(400, "GREEN", True, B)
    assert company.premium_reviews(3200, 3199, A) == []
    assert company.premium_reviews(3200, 3050, A) == ["Descuadre de -150,00 EUR respecto a la prima del PAS"]
    assert company.premium_reviews(3200, 3199, B)


@pytest.mark.parametrize("package", [A, B])
async def test_the_finance_summary_shows_the_limits_in_force(monkeypatch, package):
    row = mock.Mock(digest=f"resumen-{id(package)}", content=package.model_dump(mode="json"))
    monkeypatch.setattr(treasury.rulebook_store, "active", mock.AsyncMock(return_value=row))
    monkeypatch.setattr(treasury, "http", mock.AsyncMock(return_value=[{"replays": 1}, {"replays": 0}]))
    session = mock.AsyncMock()
    session.execute.return_value = mock.Mock(one=lambda: (250, 2))
    session.scalar.return_value = False
    summary = await treasury.summary(session, None)
    terms = package.pagos.condiciones
    assert (summary["daily_cap"], summary["max_auto_payout"]) == (terms.tope_diario, terms.automatico_hasta)
    assert (summary["used"], summary["automatic_count"], summary["deduplicated"]) == (250.0, 2, 1)


# --- Campos: solo los que hacen falta -----------------------------------------------------------------
def critical(kind, package, values=None):
    return [f.name for f in fields(kind, package, values) if f.critical]


def test_company_a_needs_the_same_fields_as_before():
    """En Life se añade a quién se asegura, que no sale de ninguna regla (ADR 027)."""
    for kind, new in (("PROPERTY", set()), ("LIFE", {"persona_asegurada"})):
        assert set(critical(kind, A)) == {s.name for s in SPECS[kind] if s.critical} | new


def test_the_required_fields_follow_from_the_formula():
    raw = edited()
    pasos = part(raw, "property")["prima"]["pasos"]
    part(raw, "property")["prima"]["pasos"] = [
        p for p in pasos if p["factor"] not in ("cubierta", "proteccion")
    ]
    assert set(critical("PROPERTY", A)) - set(critical("PROPERTY", check(raw))) == {"cubierta", "proteccion"}
    part(raw, "property")["prima"]["pasos"].append({
        "nombre": "Superficie", "factor": "superficie", "tramos": [{"menor_que": 500, "vale": 1}], "resto": 1.2,
        "si_no_consta": 1.2,
    })  # fmt: skip
    assert "superficie" in critical("PROPERTY", check(raw))


def test_a_field_that_does_not_apply_is_not_asked_for():
    assert {"tipo_cocina", "metros_terraza"} <= {f.name for f in fields("PROPERTY", B)}
    assert "tipo_cocina" in critical("PROPERTY", B, {"actividad": "Restaurante El Faro"})
    assert "tipo_cocina" not in critical("PROPERTY", B, {"actividad": "Oficinas"})
    assert "tipo_cocina" not in critical("PROPERTY", B, {})
    # Este no se pregunta nunca: si no lo dicen, se cobra.
    assert "metros_terraza" not in critical("PROPERTY", B, {"actividad": "Restaurante"})


def restaurant(**own):
    site = SITES["castellana"]
    data = {"tomador": "El Faro SL", "nif": "A28000022", "actividad": "Restaurante", "direccion": site.address,
            "anio_construccion": site.year, "cubierta": "Hormigón", "proteccion": "BIEs", "suma_asegurada": 400_000.0}  # fmt: skip
    enrichment = {"geo": evaluation.geo(site.address), "building": evaluation.building(site.address)}
    ex = from_structured("PROPERTY", data | own, fields("PROPERTY", B))
    return ex, enrichment | {"losses": {"count": 0}}


def test_the_broker_is_asked_only_what_is_missing_with_the_question_of_the_company():
    ex, enrichment = restaurant()
    rating, decision = company.underwrite("PROPERTY", ex, enrichment, B, 0.9)
    assert rating is None and decision.route == Route.HUMAN_REVIEW
    specs = fields("PROPERTY", B, underwriting.risk_values(ex))
    ask = requests.automatic_request("PROPERTY", ex, decision.reasons, specs)
    assert ask == ["tipo_cocina"]
    text = requests.request_text("SOL-1", "PROPERTY", ask, specs=specs)
    assert "¿La cocina es de gas o eléctrica? (gas o eléctrica)" in text


def test_a_missing_optional_field_is_charged_and_an_unclear_one_goes_to_a_person():
    ex, enrichment = restaurant(tipo_cocina="Eléctrica")
    rating, decision = company.underwrite("PROPERTY", ex, enrichment, B, 0.9)
    assert (rating.premium, decision.route) == (1100.0, Route.AUTO_APPROVE)
    ex.fields["metros_terraza"].gap = Gap.UNCLEAR
    decision = company.underwrite("PROPERTY", ex, enrichment, B, 0.9)[1]
    assert decision.route == Route.HUMAN_REVIEW and decision.reasons == ["No consta: Metros de terraza"]
    ex, enrichment = restaurant(tipo_cocina="Eléctrica", metros_terraza=20)
    ex.fields["metros_terraza"].confidence = 0.4
    assert company.underwrite("PROPERTY", ex, enrichment, B, 0.9)[1].route == Route.HUMAN_REVIEW


async def test_own_fields_are_read_from_the_documents():
    cfg = agent_config("property-uw-agent", {})
    specs = fields("PROPERTY", B)
    page = "Solicitud\nActividad: Restaurante\nTipo de cocina: de gas\nMetros de terraza: 35"
    ex, _ = await extract(cfg, "PROPERTY", [page], specs=specs)
    assert (ex.val("tipo_cocina"), ex.val("metros_terraza")) == ("gas", 35)
    assert ex.fields["tipo_cocina"].quote == "Tipo de cocina: de gas" and ex.fields["tipo_cocina"].verified
    both, _ = await extract(cfg, "PROPERTY", [page.replace("de gas", "gas o eléctrica")], specs=specs)
    assert both.fields["tipo_cocina"].gap == Gap.UNCLEAR
    # Sin los campos de la Compañía, nadie los busca.
    assert "tipo_cocina" not in (await extract(cfg, "PROPERTY", [page]))[0].fields


def test_the_standard_form_admits_the_fields_of_the_company():
    data = SCENARIOS["property_auto"].build(random.Random(1))
    pages = [p.text for p in read_pages(render("standard", "PROPERTY", data))]
    # Una oficina que no habla de cocinas sigue siendo el formato de siempre.
    without = match("PROPERTY", pages, fields("PROPERTY", B))
    assert without.exact and without.fields["tipo_cocina"].gap == Gap.ABSENT
    pages[-1] = "Tipo de cocina: gas\n" + pages[-1]
    assert match("PROPERTY", pages, fields("PROPERTY", B)).fields["tipo_cocina"].value == "gas"
    assert match("PROPERTY", pages).differences == ["Etiqueta desconocida: «Tipo de cocina»"]


def with_field(own):
    raw = edited()
    part(raw, "property")["campos"].append(own)
    return check(raw)


COOKER = {"id": "cocina", "etiqueta": "Clase de cocina", "tipo": "opcion", "valores": ["gas", "otra"]}


@pytest.mark.parametrize(
    ("own", "why"),
    [
        ({"id": "actividad"}, "ya existe"),
        ({"etiqueta": "Suma asegurada"}, "ya hay un campo"),
        ({"valores": []}, "opcion"),
        ({"tipo": "numero"}, "opcion"),
        ({"solo_si": [{"dato": "cocina", "op": "=", "valor": "gas"}]}, "sí mismo"),
        ({"solo_si": [{"dato": "prima", "op": ">", "valor": 3}]}, "no existe"),
        ({"solo_si": [{"dato": "zona_incendio", "op": "=", "valor": "alto"}]}, "no existe"),
        ({"si_falta": "recargo"}, "solo vale para un campo de la prima"),
        ({"id": "Mal Nombre"}, "campos"),
        ({"etiqueta": "Lleva: dos puntos"}, "campos"),
    ],
)
def test_an_own_field_that_makes_no_sense_is_rejected(own, why):
    with pytest.raises(InvalidPackage, match=why):
        with_field(COOKER | own)


def test_silence_is_never_cheaper_than_an_answer():
    raw = edited()
    part(raw, "property")["campos"].append(COOKER | {"si_falta": "recargo"})
    step = {
        "nombre": "Cocina",
        "factor": "cocina",
        "valores": [{"es": "gas", "vale": 1.3}, {"es": "otra", "vale": 1}],
    }
    part(raw, "property")["prima"]["pasos"].append(step | {"si_no_consta": 1.1})
    with pytest.raises(InvalidPackage, match="más barato"):
        check(raw)
    part(raw, "property")["prima"]["pasos"][-1]["si_no_consta"] = 1.3
    check(raw)
