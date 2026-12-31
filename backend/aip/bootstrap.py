"""Preparación idempotente del entorno. Se ejecuta en cada arranque."""

import asyncio
import json
import logging
import random
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from alembic import command
from alembic.config import Config
from google.protobuf.duration_pb2 import Duration
from minio.commonconfig import COMPLIANCE
from minio.objectlockconfig import DAYS, ObjectLockConfig
from sqlalchemy import create_engine, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from temporalio.api.enums.v1 import IndexedValueType
from temporalio.api.operatorservice.v1 import AddSearchAttributesRequest, ListSearchAttributesRequest
from temporalio.api.workflowservice.v1 import DescribeNamespaceRequest, RegisterNamespaceRequest
from temporalio.client import Client
from temporalio.service import RPCError, RPCStatusCode

from . import config, products, registry, rulebook_store
from .db import (
    SCHEMAS,
    AgentVersion,
    AuthorityLimit,
    BankAccount,
    Broker,
    Case,
    IncomingTransfer,
    KillSwitch,
    Policy,
    ProductVersion,
    QaReview,
    RuleVersion,
    Session,
    User,
)
from .documents.variants import sample_pdf
from .reference import (
    AGENT_RESPONSIBLE,
    AUTHORITY_LIMITS,
    BENEFICIARIES,
    BLOCKED_BROKER,
    BROKERS,
    FRAUD_BENEFICIARY,
    LINE_LIMITS,
    PRODUCT_RESPONSIBLE,
    RULES_RESPONSIBLE,
    SEED_POLICIES,
    USERS,
)
from .rulebook import Package, section_of
from .rulebook_files import read_folder
from .rules.form import fields
from .samples import EXTRA_FILES, SAMPLE_FILES, SCENARIOS
from .storage import client as minio_client
from .temporal import SEARCH_ATTRIBUTES

log = logging.getLogger("aip.bootstrap")
RETENTION_DAYS = 30
APP_DB_USER = "aip_app"


async def until_ready(what: str, fn: Callable[[], Awaitable[object]], attempts: int = 90) -> None:
    for n in range(attempts):
        try:
            await fn()
            return
        except Exception as e:  # el servicio puede fallar de cualquier forma mientras arranca
            if n == attempts - 1:
                raise
            if n % 10 == 0:
                log.info("Esperando a %s (%s)", what, type(e).__name__)
            await asyncio.sleep(1)


# --- PostgreSQL ---------------------------------------------------------------
def migrate() -> None:
    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(cfg, "head")
    restrict_app_user()


def restrict_app_user() -> None:
    """Los servicios entran con un usuario que no es dueño de las tablas: no puede quitar los disparadores
    de la auditoría, ni modificar o borrar sus filas."""
    if not (password := config.env("APP_DB_PASSWORD")):
        return
    schemas = ", ".join(SCHEMAS)
    engine = create_engine(config.DATABASE_URL)
    with engine.begin() as c:
        if not c.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_DB_USER}):
            c.execute(text(f"CREATE ROLE {APP_DB_USER} LOGIN"))
        quoted = c.scalar(text("SELECT quote_literal(:p)"), {"p": password})
        c.exec_driver_sql(f"ALTER ROLE {APP_DB_USER} PASSWORD {quoted}".replace("%", "%%"))
        c.execute(text(f"GRANT USAGE ON SCHEMA {schemas} TO {APP_DB_USER}"))
        c.execute(
            text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {schemas} TO {APP_DB_USER}")
        )
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {schemas} TO {APP_DB_USER}"))
        c.execute(text(f"REVOKE UPDATE, DELETE ON core.audit_log FROM {APP_DB_USER}"))
    engine.dispose()


async def seed_rules(s: AsyncSession) -> tuple[Package, bool]:
    """La primera versión sale de los ficheros de la Compañía. Las siguientes, del portal. Dice si la acaba de crear."""
    package = read_folder(Path(config.COMPANIES_DIR) / config.COMPANY)
    if first := await s.get(RuleVersion, "v1"):
        if first.company != package.compania:
            raise RuntimeError(
                f"Esta base de datos es de «{first.company}» y COMPANY dice «{package.compania}»: "
                "cada Compañía tiene su instalación"
            )
        return rulebook_store.package_of(first), False
    notes = "Versión inicial, de los ficheros de la Compañía"
    if left := await _customised(s):
        notes += f". No se han traído {left}: revísalo y pásalo a un borrador"
        log.warning("Las reglas de la Compañía no incluyen %s, cambiados antes desde el portal", left)
    row = await rulebook_store.add_draft(
        s, package, notes=notes, origin={"type": "inicial"}, created_by="bootstrap"
    )
    row.approved_at = row.effective_at = datetime.now(UTC)
    row.responsibles = {k: v for k, v in RULES_RESPONSIBLE.items() if k in package.sections()}
    await s.flush()
    return package, True


async def _customised(s: AsyncSession) -> str:
    """Tarifas y umbrales que alguien cambió antes de que hubiera reglas por Compañía."""
    found = [
        f"las tarifas {p.version} de {products.LABELS[p.lob]}"
        for p in await s.scalars(
            select(ProductVersion).where(ProductVersion.status == "active", ProductVersion.number > 1)
        )
    ]
    initial = {a["agent_id"]: a["thresholds"] for a in registry.AGENTS}
    for a in await s.scalars(select(AgentVersion).where(AgentVersion.status == "active")):
        theirs = registry.GOVERNED_BY_RULES.get(a.agent_id, set())
        if any(a.thresholds.get(k) != initial[a.agent_id][k] for k in theirs):
            found.append(f"los límites de {a.agent_id} {a.version}")
    return ", ".join(sorted(found))


async def seed() -> None:
    today = date.today()
    async with Session() as s:

        async def put(table: type, rows: list[dict]) -> None:
            if rows:
                await s.execute(insert(table).values(rows).on_conflict_do_nothing())

        await put(
            Broker,
            [
                {"id": i, "name": n, "email_domain": d, "authorized": (i, n, d) != BLOCKED_BROKER}
                for i, n, d in [*BROKERS, BLOCKED_BROKER]
            ],
        )
        await put(User, [{"username": u, "name": n, "title": t, "roles": r} for u, n, t, r in USERS])
        await put(
            AuthorityLimit,
            [
                {"username": u, "area": area, "amount": amount, "changed_by": "bootstrap"}
                for u, limits in AUTHORITY_LIMITS.items()
                for area, amount in limits.items()
            ],
        )
        await put(
            AgentVersion,
            [
                {
                    "agent_id": a["agent_id"],
                    "version": "v1",
                    "number": 1,
                    "status": "active",
                    "provider": registry.MODEL[0],
                    "model": registry.MODEL[1],
                    "fallback_provider": registry.FALLBACK[0],
                    "fallback_model": registry.FALLBACK[1],
                    "prompt_version": a["prompt_version"],
                    "prompt_template": a["prompt_template"],
                    "tool_allowlist": a["tool_allowlist"],
                    "thresholds": a["thresholds"],
                    "notes": "Versión inicial",
                    "created_by": "bootstrap",
                    "approved_by": "bootstrap",
                    "responsible": AGENT_RESPONSIBLE,
                }
                for a in registry.AGENTS
            ],
        )
        await put(
            ProductVersion,
            [
                {
                    "lob": p.lob,
                    "version": p.version,
                    "number": 1,
                    "status": "active",
                    "terms": p.terms.model_dump(),
                    "notes": "Versión inicial",
                    "created_by": "bootstrap",
                    "approved_by": "bootstrap",
                    "responsible": PRODUCT_RESPONSIBLE[p.lob],
                }
                for p in products.INITIAL.values()
            ],
        )
        rules, created = await seed_rules(s)
        policies = [p for p in SEED_POLICIES if section_of(p["lob"]) in rules.sections()]
        if created:
            await put(
                AuthorityLimit,
                [
                    {"username": u, "area": area, "amount": amount, "changed_by": "bootstrap"}
                    for area, limits in LINE_LIMITS.items()
                    if section_of(area) in rules.sections()
                    for u, amount in limits.items()
                ],
            )
        # Cobro que espera al justificante de ejemplo `09_justificante_prima.pdf`.
        await put(IncomingTransfer, [{"reference": "POL-2026-1004", "amount": 3200, "status": "CONFIRMED"}])
        await put(
            KillSwitch,
            [{"agent_id": a["agent_id"], "label": a["label"], "engaged": False} for a in registry.AGENTS],
        )
        await put(
            Policy,
            [
                {
                    **{k: p[k] for k in ("id", "lob", "broker_id", "holder_name", "holder_nif", "terms")},
                    **{k: p.get(k) for k in ("insured_name", "beneficiaries")},
                    "rules_version": "v1",
                    "premium": Decimal(p["premium"]),
                    "deductible": Decimal(p["deductible"]),
                    "effective_from": today + timedelta(days=p["days"][0]),
                    "effective_to": today + timedelta(days=p["days"][1]),
                    "signed_at": _ago(-p["days"][0]) if p["signed"] else None,
                    "premium_paid_at": _ago(-p["days"][0]) if p["paid"] else None,
                    "status": "PREMIUM_PAID"
                    if p["signed"] and p["paid"]
                    else "SIGNED"
                    if p["signed"]
                    else "PENDING_SIGNATURE",
                }
                for p in policies
            ],
        )
        await put(BankAccount, [{"holder": h, "iban": i} for h, i in [*BENEFICIARIES, FRAUD_BENEFICIARY]])
        cases, reviews = _history()
        await put(Case, cases)
        await put(Case, _past_claims(policies))
        await put(QaReview, reviews)
        await s.commit()


def _ago(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


def _past_claims(policies: list[dict]) -> list[dict]:
    """Los siniestros ya pagados de las pólizas que vencen pronto."""
    return [
        {
            "id": f"HIS-2026-{p['id'][-4:]}{n}",
            "kind": "CLAIM",
            "namespace": config.NS_CLAIMS,
            "channel": "EMAIL",
            "broker_id": p["broker_id"],
            "policy_id": p["id"],
            "title": p["holder_name"],
            "status": "PAID",
            "route": "AUTO_APPROVE",
            "amount": Decimal(amount),
            "config_version": "v1",
            "qa_sampled": False,
            "data": {},
            "created_at": _ago(-day),
            "updated_at": _ago(-day),
            "closed_at": _ago(-day),
            "seeded": True,
        }
        for p in policies
        for n, (day, amount) in enumerate(p.get("claims", ()), 1)
    ]


def _history() -> tuple[list[dict], list[dict]]:
    """Actividad ficticia del último mes, para que los KPIs no empiecen a cero."""
    rng = random.Random(2026)
    cases, reviews = [], []
    for n in range(60):
        route = rng.choices(["AUTO_APPROVE", "AUTO_REJECT", "HUMAN_REVIEW"], [50, 14, 36])[0]
        kind = rng.choice(["PROPERTY", "PROPERTY", "LIFE"])
        at = _ago(rng.randrange(2, 28))
        total = rng.randrange(20, 250) * 10_000 if kind == "PROPERTY" else rng.randrange(5, 30) * 10_000
        sampled = route != "HUMAN_REVIEW" and rng.random() < 0.5
        case_id = f"HIS-2026-{7000 + n}"
        cases.append(
            {
                "id": case_id,
                "kind": kind,
                "namespace": config.NS_PROPERTY if kind == "PROPERTY" else config.NS_LIFE,
                "channel": rng.choice(["EMAIL", "SFTP", "API_DOC", "API_JSON"]),
                "broker_id": rng.choice(BROKERS)[0],
                "title": f"Cliente histórico {n + 1}",
                "status": "REJECTED" if route == "AUTO_REJECT" else "PENDING_SIGNATURE",
                "route": route,
                "amount": Decimal(total),
                "premium": None if route == "AUTO_REJECT" else Decimal(total * 12 // 10_000),
                "config_version": "v1",
                "qa_sampled": sampled,
                "data": {},
                "created_at": at,
                "updated_at": at,
                "closed_at": at + timedelta(minutes=2),
                "seeded": True,
            }
        )
        if sampled and len(reviews) < 18:
            bad = len(reviews) == 7
            reviews.append(
                {
                    "case_id": case_id,
                    "verdict": "DISAGREE" if bad else "AGREE",
                    "category": "RATING" if bad else None,
                    "correct_route": "HUMAN_REVIEW" if bad else None,
                    "comment": "La prima no refleja la siniestralidad de la zona." if bad else "",
                    "reviewer": "carlos.qa",
                    "at": at + timedelta(days=1),
                }
            )
    return cases, reviews


# --- Temporal -----------------------------------------------------------------
def search_attribute_types() -> dict[str, IndexedValueType.ValueType]:
    types = {
        "keyword": IndexedValueType.INDEXED_VALUE_TYPE_KEYWORD,
        "float": IndexedValueType.INDEXED_VALUE_TYPE_DOUBLE,
        "bool": IndexedValueType.INDEXED_VALUE_TYPE_BOOL,
        "int": IndexedValueType.INDEXED_VALUE_TYPE_INT,
    }
    return {
        k.name: types[k.indexed_value_type.name.lower().replace("double", "float")] for k in SEARCH_ATTRIBUTES
    }


async def setup_temporal() -> None:
    client = await Client.connect(config.TEMPORAL_ADDRESS)
    wanted = search_attribute_types()
    for ns in config.NAMESPACES:
        try:
            await client.workflow_service.register_namespace(
                RegisterNamespaceRequest(
                    namespace=ns,
                    description="Creado por bootstrap",
                    workflow_execution_retention_period=Duration(seconds=RETENTION_DAYS * 86400),
                )
            )
            log.info("Namespace %s creado", ns)
        except RPCError as e:
            if e.status != RPCStatusCode.ALREADY_EXISTS:
                raise

        async def configure(ns: str = ns) -> None:
            await client.workflow_service.describe_namespace(DescribeNamespaceRequest(namespace=ns))
            op = client.operator_service
            have = await op.list_search_attributes(ListSearchAttributesRequest(namespace=ns))
            missing = {k: v for k, v in wanted.items() if k not in have.custom_attributes}
            if missing:
                await op.add_search_attributes(
                    AddSearchAttributesRequest(namespace=ns, search_attributes=missing)
                )
                have = await op.list_search_attributes(ListSearchAttributesRequest(namespace=ns))
                if not set(wanted) <= set(have.custom_attributes):
                    raise RuntimeError("Search attributes todavía sin propagar")

        await until_ready(f"namespace {ns}", configure)


# --- MinIO --------------------------------------------------------------------
def setup_buckets() -> None:
    c = minio_client()
    if not c.bucket_exists(config.BUCKET_DOCUMENTS):
        c.make_bucket(config.BUCKET_DOCUMENTS)
    if not c.bucket_exists(config.BUCKET_AUDIT):
        c.make_bucket(config.BUCKET_AUDIT, object_lock=True)
    c.set_object_lock_config(
        config.BUCKET_AUDIT, ObjectLockConfig(COMPLIANCE, config.WORM_RETENTION_DAYS, DAYS)
    )


# --- PDFs ---------------------------------------------------------------------
def write_samples(package: Package) -> None:
    folder = Path(config.SAMPLES_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    for name in [*SAMPLE_FILES, *EXTRA_FILES]:
        path = folder / name
        scenario = SCENARIOS[SAMPLE_FILES[EXTRA_FILES.get(name, (name, ""))[0]]]
        if path.exists() or (scenario.line and scenario.line not in package.sections()):
            continue
        path.write_bytes(sample_pdf(name, fields(scenario.kind, package)))
        path.chmod(0o666)
    example = folder / "api_property.json"
    if not example.exists():
        data = SCENARIOS["property_auto"].build(random.Random(1))
        body = {"kind": "PROPERTY", "broker_id": "BRK-ATLAS", "data": data}
        example.write_text(json.dumps(body, ensure_ascii=False, indent=2))
        example.chmod(0o666)


async def main() -> None:
    async def ping() -> None:
        async with Session() as s:
            await s.execute(text("SELECT 1"))

    async def buckets() -> None:
        await asyncio.to_thread(setup_buckets)

    await until_ready("PostgreSQL", ping)
    await asyncio.to_thread(migrate)
    await seed()
    log.info("Base de datos lista")
    await asyncio.gather(until_ready("Temporal", setup_temporal), until_ready("MinIO", buckets))
    log.info("Namespaces, search attributes y buckets listos")
    write_samples(read_folder(Path(config.COMPANIES_DIR) / config.COMPANY))
    log.info("Bootstrap completado")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(main())
