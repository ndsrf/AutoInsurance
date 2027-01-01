"""EIAC: qué se anota en la bandeja de salida, qué lote sale de ello y qué no se entrega."""

import json
import random
import re
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from conftest import ANA, COMPANY_A, COMPANY_B, LAURA, MARTA
from sqlalchemy import select
from test_dashboard import ROSA
from test_model_support import with_rules
from test_renewals import database, pas_api, pay, renew, row, sign  # noqa: F401
from test_rules_lifecycle import NURIA

from aip.contracts import CasePatch, Identity
from aip.db import Case, EiacBatch, Endorsement, OutboxEvent, Policy
from aip.interop import batch, outbox, service
from aip.interop.adapters import eiac
from aip.interop.adapters.remote_http import demo_event
from aip.interop.canonical.catalogs import Block
from aip.interop.canonical.events import EVENTS, block_of
from aip.interop.transport import LocalFileTransport
from aip.rulebook_files import InvalidPackage, check
from aip.samples import SCENARIOS
from aip.security.identity import authenticated
from aip.services.common import db
from aip.services.gateway.app import app

TODAY = datetime.now(eiac.ZONE).date()
TERMS = COMPANY_A.integraciones.eiac
REAL_CLIENT = httpx.AsyncClient


@pytest.fixture
async def desk(database, pas_api, monkeypatch, tmp_path):  # noqa: F811
    """El PAS de verdad, el lote y la carpeta en la que queda."""
    with_rules(database, COMPANY_A)
    monkeypatch.setattr(batch, "Session", database.session)
    monkeypatch.setattr("aip.config.EIAC_DIR", str(tmp_path))
    return database


async def run(day: date = TODAY, **kw) -> list[EiacBatch]:
    return await batch.run_daily_eiac_batch(day, **kw)


def scenario(name: str) -> dict:
    return SCENARIOS[name].build(random.Random(1))


def case(kind: str, name: str, **over) -> Case:
    fields = {k: {"value": v} for k, v in scenario(name).items()}
    base = {
        "id": "CLM-1", "kind": kind, "namespace": "x", "channel": "EMAIL", "broker_id": "BRK-ATLAS", "title": "",
        "status": "PAID", "data": {"extraction": {"fields": fields}}, "created_at": datetime.now(UTC),
    }  # fmt: skip
    return Case(**base | over)


async def project(db_, c: Case, event: str, **details) -> None:
    patch = CasePatch(case_id=c.id, event=event, details=details)
    db_.seed(c)
    async with db_.session() as s:
        await outbox.projected(s, await s.get(Case, patch.case_id), patch)
        await s.commit()


def unsigned(seed: str = "POL-2026-1002", **over) -> Policy:
    return row(seed, signed_at=None, premium_paid_at=None, status="PENDING_SIGNATURE", **over)


def events(db_) -> list[OutboxEvent]:
    return db_.rows(select(OutboxEvent).order_by(OutboxEvent.id))


def xml_of(b: EiacBatch) -> ET.Element:
    """Sin el espacio de nombres, para buscar por el nombre de cada elemento."""
    return ET.fromstring(b.content["xml"].replace(f' xmlns="{eiac.NAMESPACE}"', "").encode())


# --- De los escenarios a los lotes -----------------------------------------------------------------------------------
async def test_a_new_policy_gives_a_lot_of_policies_and_one_of_receipts(desk, pas_api, tmp_path):  # noqa: F811
    """`property_auto`: al firmarse la póliza salen ella y su recibo, cada uno en su bloque."""
    data = scenario("property_auto")
    terms = {k: data[k] for k in ("actividad", "direccion", "suma_asegurada")} | {"coberturas": ["Incendio"]}
    desk.seed(unsigned(holder_name=data["tomador"], holder_nif=data["nif"], terms=terms))
    assert await run() == [], "sin firma no hay nada que contar"
    await sign(pas_api, "POL-2026-1002")
    made = await run()
    assert [(b.broker_id, b.block, b.status, b.movements) for b in made] == [
        ("BRK-NORTE", "POLICIES", "ACCEPTED", 1),
        ("BRK-NORTE", "RECEIPTS", "ACCEPTED", 1),
    ]
    policy, receipt = map(xml_of, made)
    assert policy.findtext(".//Tomador/PersonaJuridica/RazonSocial") == data["tomador"]
    assert policy.findtext(".//RamoDGS") == "2181" and policy.findtext(".//Poliza/ClasePoliza") == "NP"
    assert policy.findtext(".//CapitalAsegurado") == f"{data['suma_asegurada']:.2f}"
    assert receipt.findtext(".//IdRecibo") == "POL-2026-1002-R1"
    for b in made:
        assert eiac.structure(b.content["xml"].encode()) == []
        folder = (tmp_path / b.path).parent
        ack = json.loads((folder / "manifest.json").read_text())
        assert (ack["status"], ack["movements"], ack["simulated"]) == ("ACCEPTED", 1, True)
        assert (folder / ack["file"]).read_text() == b.content["xml"]


async def test_an_endorsement_goes_with_its_policy(desk, pas_api):  # noqa: F811
    """`endorsement_auto`: cambia la suma y añade una cobertura."""
    data = scenario("endorsement_auto")
    desk.seed(row("POL-2026-1002"))
    change = {"suma_asegurada": data["suma_asegurada"], "coberturas_anadidas": [data["cobertura"]]}
    desk.seed(
        Endorsement(
            id="END-1", policy_id=data["poliza"], status="PENDING_SIGNATURE", premium_delta=Decimal(230), changes=change,
        )
    )  # fmt: skip
    await sign(pas_api, "END-1")
    policies, receipts = await run()
    assert xml_of(policies).findtext(".//IdSuplemento") == "END-1"
    assert xml_of(policies).findtext(".//Poliza/ClasePoliza") == "SU"
    assert xml_of(receipts).findtext(".//PrimaTotal") == "230.00"


async def test_a_renewal_is_sent_as_portfolio(desk, pas_api):  # noqa: F811
    desk.seed(row())
    made = (await renew(pas_api, TODAY + timedelta(86))).json()
    await sign(pas_api, made["id"])
    policies, receipts = await run()
    assert xml_of(policies).findtext(".//Poliza/ClasePoliza") == "CA"
    assert xml_of(receipts).findtext(".//IdRecibo") == f"{made['id']}-R1"


async def test_the_first_effect_survives_a_renewal(desk, pas_api):  # noqa: F811
    """Al empezar el periodo nuevo, la póliza pasa a tener sus fechas: la del primer efecto sigue siendo la original."""
    first, start = TODAY - timedelta(366), TODAY
    desk.seed(row(effective_from=first, effective_to=TODAY - timedelta(1)))
    made = (await renew(pas_api, start)).json()
    await sign(pas_api, made["id"])
    assert (await pas_api.get("/policies/POL-2026-1007")).json()["effective_from"] == start.isoformat()
    assert (await pay(pas_api, made["id"], 700)).status_code == 200
    policies, receipts = map(xml_of, await run())
    for dates in (policies.find(".//Poliza/Fechas"), *receipts.iterfind(".//DatosRecibo/Fechas")):
        assert dates.findtext("FechaEfectoInicial") == f"{first}T00:00:00"
        assert dates.findtext("FechaEfectoActual") == f"{start}T00:00:00"


async def test_a_collected_premium_is_told_once(desk, pas_api):  # noqa: F811
    """`premium_confirmed`: el recibo sale emitido y, otro día, cobrado."""
    data = scenario("premium_confirmed")
    desk.seed(unsigned("POL-2026-1004", premium=Decimal(str(data["importe"]))))
    await sign(pas_api, data["referencia"])
    await run()
    assert (await pay(pas_api, data["referencia"], data["importe"])).status_code == 200
    (paid,) = await run()
    assert (paid.block, paid.sequence) == ("RECEIPTS", 2)
    assert [x.text for x in xml_of(paid).iter("ClaseMovimiento")] == ["EM", "CO"]
    assert await run() == []


async def test_a_collection_that_does_not_match_is_told(desk):
    """`premium_mismatch`: el banco confirma 150 EUR menos."""
    data, expected = scenario("premium_mismatch"), scenario("premium_confirmed")["importe"]
    desk.seed(row("POL-2026-1004", premium=Decimal(str(expected)), premium_paid_at=None, status="SIGNED"))
    seen = {
        "bank_status": "CONFIRMED", "expected": expected, "received": data["importe"],
        "difference": data["importe"] - expected,
    }  # fmt: skip
    c = case("PREMIUM", "premium_mismatch", id="PRI-1")
    c.data = c.data | {"reconciliation": seen}
    await project(desk, c, "ESCALATED_TO_HUMAN")
    (made,) = await run()
    assert made.status == "ACCEPTED" and f"recibido {data['importe']:.2f}" in xml_of(made).findtext(
        ".//ErrorDevolucion/DescripcionMotivo"
    )


async def test_a_paid_claim_says_what_was_paid(desk):
    """`claim_normal`: se abre y se paga."""
    data = scenario("claim_normal")
    desk.seed(row("POL-2026-1001"))
    cover = {"coverage": "Agua", "claimed": data["importe"], "payable": data["importe"] - 150}
    claim = case("CLAIM", "claim_normal", policy_id=data["poliza"])
    claim.data = claim.data | {"coverage": cover}
    await project(desk, claim, "CLAIM_APPROVED")
    payout = case(
        "PAYOUT",
        "claim_normal",
        id="payout-CLM-1",
        policy_id=data["poliza"],
        amount=Decimal(cover["payable"]),
    )
    await project(desk, payout, "PAYOUT_COMPLETED", transfer_id="TRF-1")
    assert [e.event_type for e in events(desk)] == ["claim.opened", "claim.paid"]
    (made,) = await run()
    assert (made.block, made.status, made.movements) == ("CLAIMS", "ACCEPTED", 2)
    assert xml_of(made).findtext(".//ImportePago") == f"{cover['payable']:.2f}"
    assert data["descripcion"] not in made.content["xml"], "lo que cuenta el asegurado no sale"


@pytest.mark.parametrize("kind", [e for e in EVENTS if block_of(e)])
def test_every_movement_has_a_valid_structure(kind):
    event, block = demo_event(kind), block_of(kind)
    terms = TERMS.model_copy(update={"mediadores": {"BRK-FICTICIO": "ZJ9999"}})
    writer = eiac.EiacTranslator(
        block, terms, company="a", broker="BRK-FICTICIO", lot="L", sequence=1, at=event.time
    )
    assert eiac.structure(writer.translate([event])) == []


# --- Agrupar, no repetir y no dejar ficheros vacíos --------------------------------------------------------------------
async def test_each_broker_gets_its_own_and_nobody_an_empty_file(desk, pas_api, tmp_path):  # noqa: F811
    desk.seed(unsigned("POL-2026-1001"))
    desk.seed(unsigned("POL-2026-1002"))
    for ref in ("POL-2026-1001", "POL-2026-1002"):
        await sign(pas_api, ref)
    made = await run()
    assert {(b.broker_id, b.block) for b in made} == {
        (b, k) for b in ("BRK-ATLAS", "BRK-NORTE") for k in ("POLICIES", "RECEIPTS")
    }
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert len({p.name for p in files if p.suffix == ".XML"}) == 4, "cada fichero se llama de una manera"
    assert len(files) == 8 and not any("BRK-SUR" in str(p) for p in files)


async def test_running_it_again_changes_nothing(desk, pas_api, tmp_path):  # noqa: F811
    desk.seed(unsigned())
    await sign(pas_api, "POL-2026-1002")
    first = await run()
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert len(first) == 2 and await run() == []
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    assert len(desk.rows(select(EiacBatch))) == 2


async def test_a_day_without_movements_leaves_no_file(desk, tmp_path):
    assert await run() == [] and list(tmp_path.iterdir()) == []


async def test_what_happens_later_waits_for_its_day(desk, pas_api):  # noqa: F811
    desk.seed(unsigned())
    await sign(pas_api, "POL-2026-1002")
    assert await run(TODAY - timedelta(1)) == []
    assert len(await run()) == 2


# --- Calidad --------------------------------------------------------------------------------------------------------
async def test_a_receipt_that_does_not_add_up_is_not_sent(desk, pas_api):  # noqa: F811
    """El descuadre de una no detiene a las demás."""
    bill = {
        "number": 1, "due": "2026-10-01", "net": 1000, "surcharge": 0, "taxes": 80, "total": 1100, "paid_at": None,
    }  # fmt: skip
    bad = {
        "frequency": "anual",
        "net": 1000,
        "fractioning": 0,
        "taxes": [["IPS", 80]],
        "total": 1100,
        "receipts": [bill],
    }
    desk.seed(unsigned("POL-2026-1001", billing=bad))
    desk.seed(unsigned("POL-2026-1007", broker_id="BRK-ATLAS"))
    await sign(pas_api, "POL-2026-1001")
    await sign(pas_api, "POL-2026-1007")
    made = await run()
    assert [(b.block, b.status, b.movements) for b in made] == [
        ("POLICIES", "ACCEPTED", 1), ("POLICIES", "REJECTED", 1), ("RECEIPTS", "ACCEPTED", 1), ("RECEIPTS", "REJECTED", 1),
    ]  # fmt: skip
    wrong = made[3].errors
    assert any("Descuadre de prima" in e["message"] and "20.00" in e["message"] for e in wrong)
    assert any("huérfano" in e["message"] for e in wrong), "su póliza tampoco ha salido"
    states = {e.subject: e.status for e in events(desk)}
    assert states["POL-2026-1001-R1"] == "REJECTED" and states["POL-2026-1007-R1"] == "EXPORTED"


async def test_an_orphan_claim_is_not_sent(desk):
    """La póliza existe, pero nadie la ha firmado: el bróker no la tiene."""
    desk.seed(unsigned("POL-2026-1001"))
    claim = case("CLAIM", "claim_normal", policy_id="POL-2026-1001")
    claim.data = claim.data | {"coverage": {"coverage": "Agua", "claimed": 800, "payable": 650}}
    await project(desk, claim, "CLAIM_APPROVED")
    (made,) = await run()
    assert made.status == "REJECTED" and "huérfano" in made.errors[0]["message"]
    assert await run() == [], "lo rechazado no se repite cada noche"


async def test_what_was_rejected_goes_out_when_it_is_fixed(desk):
    desk.seed(unsigned("POL-2026-1001"))
    claim = case("CLAIM", "claim_normal", policy_id="POL-2026-1001")
    claim.data = claim.data | {"coverage": {"coverage": "Agua", "claimed": 800, "payable": 650}}
    await project(desk, claim, "CLAIM_APPROVED")
    await run()
    async with desk.session() as s:
        p = await s.get(Policy, "POL-2026-1001")
        p.signed_at, p.status = datetime.now(UTC), "SIGNED"
        await s.commit()
    (made,) = await run(retry=True)
    assert (made.status, made.sequence) == ("ACCEPTED", 2)


async def test_a_missing_code_is_named(desk, pas_api):  # noqa: F811
    desk.seed(unsigned(broker_id="BRK-NUEVO"))
    await sign(pas_api, "POL-2026-1002")
    made = await run()
    assert {b.status for b in made} == {"REJECTED"}
    assert "código de mediador de BRK-NUEVO" in made[0].errors[0]["message"]


async def test_a_broker_without_eiac_gets_no_lots(desk, pas_api):  # noqa: F811
    """Trabaja solo por correo. Lo que se rechazó antes de apuntarlo también deja de esperar."""
    desk.seed(unsigned(broker_id="BRK-NUEVO"))
    await sign(pas_api, "POL-2026-1002")
    assert {b.status for b in await run()} == {"REJECTED"}
    company = COMPANY_A.model_copy(deep=True)
    company.integraciones.eiac.sin_eiac = ["BRK-NUEVO"]
    with_rules(desk, company, "v2")
    desk.seed(unsigned("POL-2026-1001", broker_id="BRK-NUEVO"))
    desk.seed(unsigned("POL-2026-1007", broker_id="BRK-ATLAS"))
    for ref in ("POL-2026-1001", "POL-2026-1007"):
        await sign(pas_api, ref)
    assert {b.broker_id for b in await run(retry=True)} == {"BRK-ATLAS"}
    assert {e.status for e in events(desk) if e.broker_id == "BRK-NUEVO"} == {"NOT_APPLICABLE"}


def test_a_broker_uses_eiac_or_not():
    raw = COMPANY_A.model_dump(mode="json")
    raw["integraciones"]["eiac"]["sin_eiac"] = ["BRK-ATLAS"]
    with pytest.raises(InvalidPackage, match="«mediadores» y en «sin_eiac»"):
        check(raw)


async def test_dates_must_make_sense(desk, pas_api):  # noqa: F811
    desk.seed(unsigned(effective_to=date(2020, 1, 1)))
    await sign(pas_api, "POL-2026-1002")
    policies, receipts = await run()
    assert {policies.status, receipts.status} == {"REJECTED"}
    assert "effective_to es anterior a effective_from" in policies.errors[0]["message"]
    assert "El vencimiento del recibo es anterior a su efecto" in [e["message"] for e in receipts.errors]


@pytest.mark.parametrize(
    ("was", "now", "why"),
    [
        ("<Version>7.1</Version>", "", "falta Version"),
        ("<Version>7.1</Version>", "<Version>7.1</Version><Otra>x</Otra>", "Otra: sobra"),
        ("<PrimaNeta>720.00", "<PrimaNeta>720,00", "Importes/PrimaNeta: formato"),
        ("<FechaEmision>2027-03-01", "<FechaEmision>2027-02-30", "FechaEmision: formato"),
        ("<IdPoliza>POL", f"<IdPoliza>{'X' * 50}", "IdPoliza: formato"),
        ("<ClaseFormaPago>IN", "<ClaseFormaPago>XX", "ClaseFormaPago: formato"),
        ("</ProcesosEIAC>", "", "bien formado"),
    ],
)
def test_the_structure_is_checked(was, now, why):
    event = demo_event("policy.bound")
    terms = TERMS.model_copy(update={"mediadores": {"BRK-FICTICIO": "ZJ9999"}})
    writer = eiac.EiacTranslator(
        Block.POLICIES, terms, company="a", broker="BRK-FICTICIO", lot="L", sequence=1, at=event.time
    )
    xml = writer.translate([event])
    assert was in xml
    assert any(why in p for p in eiac.structure(xml.replace(was, now, 1)))


def test_a_structure_error_does_not_repeat_the_value():
    """Lo que falla puede ser el nombre o el NIF de alguien, y los motivos se guardan y se ven."""
    event = demo_event("policy.bound")
    terms = TERMS.model_copy(update={"mediadores": {"BRK-FICTICIO": "ZJ9999"}})
    writer = eiac.EiacTranslator(
        Block.POLICIES, terms, company="a", broker="BRK-FICTICIO", lot="L", sequence=1, at=event.time
    )
    secret = "Nombre Secreto " * 10
    xml = re.sub("<RazonSocial>.*?<", f"<RazonSocial>{secret}<", writer.translate([event]))
    (why,) = eiac.structure(xml)
    assert "RazonSocial" in why and "Secreto" not in why


def test_a_claim_needs_the_code_of_its_coverage():
    event = demo_event("claim.paid")
    found = eiac.quality(event, TERMS.model_copy(update={"tipologias": {}}), {"POL-0000-0001"})
    assert any("tipología de siniestro de «Agua»" in x for x in found)


@pytest.mark.parametrize("company", [COMPANY_A, COMPANY_B])
def test_every_coverage_has_its_claim_code(company):
    covers = {c for line in company.ramos for c in line.condiciones.coberturas}
    assert covers <= set(company.integraciones.eiac.tipologias)


# --- La bandeja de salida ------------------------------------------------------------------------------------------------
async def test_a_fact_that_cannot_be_translated_does_not_stop_the_business(desk, pas_api):  # noqa: F811
    desk.seed(unsigned(holder_name=""))
    await sign(pas_api, "POL-2026-1002")
    found = {e.event_type: e for e in events(desk)}
    assert found["policy.bound"].status == "REJECTED" and found["policy.bound"].errors
    made = await run()
    assert made[0].status == "REJECTED" and "No se puede traducir" in made[0].errors[0]["message"]


async def test_an_exported_fact_is_not_rewritten(desk, pas_api):  # noqa: F811
    desk.seed(unsigned())
    await sign(pas_api, "POL-2026-1002")
    await run()
    was = [(e.status, e.payload) for e in events(desk)]
    async with desk.session() as s:
        p = await s.get(Policy, "POL-2026-1002")
        p.holder_name = "Otro nombre"
        await outbox.signed(s, p, p)
        await s.commit()
    assert [(e.status, e.payload) for e in events(desk)] == was


async def test_erasing_a_customer_empties_what_was_sent(desk, pas_api):  # noqa: F811
    desk.seed(unsigned(source_case="SOL-9"))
    await sign(pas_api, "POL-2026-1002")
    async with desk.session() as s:
        await outbox.erase(s, ["SOL-9"])
        await s.commit()
    assert all(e.payload for e in events(desk)), "lo que falta por salir, sale"
    await run()
    async with desk.session() as s:
        await outbox.erase(s, ["SOL-9"])
        await s.commit()
    assert not any(e.payload for e in events(desk))


async def test_the_local_transport_does_not_leave_its_folder(tmp_path):
    with pytest.raises(ValueError, match="fuera"):
        await LocalFileTransport(tmp_path).deliver("../otro", b"x", {"file": "a.XML"})


@pytest.mark.parametrize(("hour", "last", "due"), [(1, None, None), (3, None, 9), (3, 9, None), (3, 8, 9)])
def test_the_night_run_exports_yesterday_once(hour, last, due):
    now = datetime(2027, 3, 10, hour, tzinfo=eiac.ZONE)
    day = lambda n: n and date(2027, 3, n)  # noqa: E731
    assert service.due_day(now, day(last)) == day(due)


async def test_without_codes_there_is_no_lot(desk, monkeypatch):
    bare = COMPANY_B.model_copy(update={"integraciones": None})
    monkeypatch.setattr(batch.rulebook_store, "package_of", lambda _: bare)
    with pytest.raises(batch.NotConfigured):
        await run()


# --- API ----------------------------------------------------------------------------------------------------------------
@pytest.fixture
async def ask(desk):
    async def session():
        async with desk.session() as s:
            yield s

    app.dependency_overrides[db] = session

    async def call(who: Identity, method: str, path: str, expect: int = 200, **kw):
        app.dependency_overrides[authenticated] = lambda: who
        async with REAL_CLIENT(transport=httpx.ASGITransport(app=app), base_url="http://gw") as c:
            r = await c.request(method, f"/interop{path}", **kw)
        assert r.status_code == expect, r.text
        return r.json()

    yield call
    app.dependency_overrides.pop(db, None)
    app.dependency_overrides.pop(authenticated, None)


async def test_a_senior_runs_the_lot_and_reads_the_xml(desk, ask, pas_api):  # noqa: F811
    desk.seed(unsigned())
    await sign(pas_api, "POL-2026-1002")
    found = await ask(ANA, "GET", "/eiac/batches")
    assert found["pending"] == {"POLICIES": 1, "RECEIPTS": 1} and found["batches"] == []
    await ask(ANA, "POST", "/eiac/batches/run", 403, json={})
    made = (await ask(MARTA, "POST", "/eiac/batches/run", json={"date": TODAY.isoformat()}))["batches"]
    assert len(made) == 2 and (await ask(MARTA, "POST", "/eiac/batches/run", json={}))["batches"] == []
    only = await ask(
        ANA, "GET", "/eiac/batches?block=RECEIPTS&broker=BRK-NORTE&status=ACCEPTED&subject=POL-2026-1002"
    )
    assert [b["block"] for b in only["batches"]] == ["RECEIPTS"]
    assert (await ask(ANA, "GET", "/eiac/batches?subject=POL-X"))["batches"] == []
    one = await ask(ANA, "GET", f"/eiac/batches/{made[0]['id']}")
    assert (
        one["xml"].startswith("<?xml") and one["errors"] == [] and one["events"][0]["type"] == "policy.bound"
    )
    tomorrow = (TODAY + timedelta(1)).isoformat()
    await ask(MARTA, "POST", "/eiac/batches/run", 422, json={"date": tomorrow})


async def test_claims_are_only_for_who_handles_them(desk, ask):
    desk.seed(row("POL-2026-1001"))
    claim = case("CLAIM", "claim_normal", policy_id="POL-2026-1001")
    claim.data = claim.data | {"coverage": {"coverage": "Agua", "claimed": 800, "payable": 650}}
    await project(desk, claim, "CLAIM_APPROVED")
    (made,) = (await ask(ROSA, "POST", "/eiac/batches/run", json={}))["batches"]
    assert (await ask(LAURA, "GET", "/eiac/batches"))["batches"]
    assert (await ask(ANA, "GET", "/eiac/batches"))["batches"] == []
    await ask(ANA, "GET", f"/eiac/batches/{made['id']}", 403)
    assert [r["entity"] for r in (await ask(LAURA, "GET", "/cdr/cases/POL-2026-1001"))["records"]][
        -1
    ] == "Claim"
    assert "Claim" not in [
        r["entity"] for r in (await ask(ANA, "GET", "/cdr/cases/POL-2026-1001"))["records"]
    ]


async def test_governance_sees_the_connectors_and_no_customer(ask):
    found = await ask(NURIA, "GET", "/connectors")
    assert [c["id"] for c in found["connectors"]] == ["ejemplo_broker"] and found["connectors"][0][
        "state"
    ] == "UNUSED"
    await ask(NURIA, "GET", "/eiac/batches", 403)
    await ask(NURIA, "GET", "/cdr/cases/POL-2026-1001", 403)


async def test_a_case_and_a_policy_are_read_in_cdr(desk, ask):
    c = case("PROPERTY", "property_auto", id="SOL-1", policy_id=None, status="OFFER_SENT")
    desk.seed(c)
    desk.seed(row("POL-2026-1002"))
    (sub,) = (await ask(ANA, "GET", "/cdr/cases/SOL-1"))["records"]
    assert sub["entity"] == "Submission"
    assert (await ask(ANA, "POST", "/cdr/validate", json=sub)) == {"valid": True, "errors": []}
    found = await ask(ANA, "GET", "/cdr/cases/POL-2026-1002")
    assert [r["entity"] for r in found["records"]] == ["Policy", "Receipt"]
    await ask(ANA, "GET", "/cdr/cases/NADA", 404)


async def test_the_validator_says_what_to_correct(ask):
    found = await ask(ANA, "POST", "/cdr/validate", json={"entity": "Policy", "data": {"policy_id": "x"}})
    assert not found["valid"] and any("holder" in e for e in found["errors"])


async def test_the_contract_is_published_in_openapi():
    spec = app.openapi()
    assert spec["openapi"].startswith("3.1")
    assert {"/interop/eiac/batches", "/interop/cdr/validate", "/interop/connectors"} <= set(spec["paths"])
    assert {"Submission-Output", "Receipt", "ClaimPayment", "CloudEvent"} <= set(
        spec["components"]["schemas"]
    )
    assert "evento" in " ".join(spec["webhooks"])
