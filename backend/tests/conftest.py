"""Entorno de tests: Temporal real de desarrollo, sistemas externos en memoria."""

import asyncio
import contextlib
import os
import shutil
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest_asyncio
from hypothesis import settings
from temporalio import activity
from temporalio.exceptions import ApplicationError
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from aip import config, products, registry
from aip.contracts import (
    AgentConfig,
    AssignRequest,
    Authority,
    CaseInput,
    CasePatch,
    DocumentRef,
    Extraction,
    Fit,
    Identity,
    LookupChoice,
    LookupStep,
    Offer,
    OfferReading,
    PayoutInput,
    Person,
    ProductConfig,
    RulesConfig,
)
from aip.llm import matching, offers, research
from aip.llm.client import from_structured
from aip.lookups import CATALOGUE, LOOKUPS
from aip.reference import BENEFICIARIES, SEED_POLICIES
from aip.rulebook import Package, Tool
from aip.rulebook_files import check, read_folder
from aip.rules import authority
from aip.rules.finance import valid_iban
from aip.security.crypto import LocalKeys
from aip.security.identity import SYSTEM, current_identity
from aip.services import evaluation
from aip.temporal import SEARCH_ATTRIBUTES, IdentityPropagator, data_converter
from aip.worker import RUNNER, WORKFLOWS

# Sin base de ejemplos: los tests corren sobre el repositorio en solo lectura.
settings.register_profile("aip", database=None, deadline=None)
settings.load_profile("aip")

COMPANY_A, COMPANY_B = (read_folder(Path(config.COMPANIES_DIR) / f"compania-{x}") for x in "ab")

ANA = Identity(sub="ana.underwriter", name="Ana", roles=["underwriter"])
CARLOS = Identity(sub="carlos.qa", name="Carlos", roles=["underwriter", "senior_underwriter"])
MARTA = Identity(sub="marta.senior", name="Marta", roles=["underwriter", "senior_underwriter"])
LAURA = Identity(sub="laura.claims", name="Laura", roles=["claims_handler"])
DAVID = Identity(sub="david.finance1", name="David", roles=["finance"])
ELENA = Identity(sub="elena.finance2", name="Elena", roles=["finance"])


def part(raw: dict[str, Any], section: str) -> dict[str, Any]:
    """Una sección del paquete, sea fija o un Ramo, para cambiarla."""
    return raw[section] if section in raw else next(x for x in raw["ramos"] if x["id"] == section)


def policy(pid: str = "POL-2026-1001") -> dict[str, Any]:
    p = next(p for p in SEED_POLICIES if p["id"] == pid)
    start, end = (date.today() + timedelta(days=d) for d in p["days"])
    return {
        **p,
        "status": "SIGNED" if p["signed"] else "PENDING_SIGNATURE",
        "signed_at": start.isoformat() if p["signed"] else None,
        "effective_from": start.isoformat(),
        "effective_to": end.isoformat(),
        "in_force": p["signed"] and date.today() <= end,
        # Las demás son de antes de las reglas por compañía.
        **({"rules_version": "v1"} if p["lob"] not in products.INITIAL else {}),
    }


class World:
    """Sustituye a PostgreSQL, PAS, fraude y banco. Las activities conservan su nombre."""

    def __init__(self) -> None:
        self.keys = LocalKeys()
        self.patches: list[CasePatch] = []
        # Sin carga y con el mismo límite, el reparto va por orden: Ana y, para la segunda firma, Carlos.
        self.limits = {w.sub: {"PROPERTY": 5e7, "LIFE": 5e7, "CIBER": 5e7} for w in (ANA, CARLOS)}
        self.limits |= {LAURA.sub: {"CLAIM": 1e6}}
        self.limits |= {w.sub: {"PAYOUT": 1e6, "PREMIUM": 1e6} for w in (DAVID, ELENA)}
        self.names = {w.sub: w.name for w in (ANA, CARLOS, MARTA, LAURA, DAVID, ELENA)}
        self.away: set[str] = set()
        self.loads: Counter[str] = Counter()
        self.killed: set[str] = set()
        self.kill_on_transfer = False
        self.thresholds: dict[str, dict[str, float]] = {}
        self.products = {(p.lob, p.version): p for p in products.INITIAL.values()}
        self.active = dict.fromkeys(products.INITIAL, products.INITIAL_VERSION)
        # Las reglas de la Compañía A en vigor; `use_rules` publica otra versión.
        self.rules = {"v1": COMPANY_A}
        self.policies: dict[str, dict[str, Any]] = {}
        self.endorsements: list[dict[str, Any]] = []
        self.claims: list[dict[str, Any]] = []  # los siniestros que constan de la póliza que se renueva
        self.asked_on: list[str | None] = []  # el día por el que se pregunta al PAS
        self.fraud = {"score": 0.04, "level": "GREEN", "alerts": []}
        self.cap_available = True
        self.lose_responses = 0
        self.transfers: dict[str, dict[str, Any]] = {}
        self.pas: dict[str, dict[str, Any]] = {}
        self.ledger: dict[str, float] = {}
        self.receivable: dict[str, Any] = {}  # lo que cambia en la prima pendiente
        self.payouts: list[PayoutInput] = []
        self.incoming = [{"status": "CONFIRMED", "amount": 3200.0}]
        self.calls: Counter[str] = Counter()
        self.actors: dict[str, str] = {}
        self.allowlist = list(LOOKUPS)
        self.chooses: Callable[[list[LookupStep]], LookupChoice] | None = None  # sin él, el lector simulado
        self.lookups: list[tuple[str, str]] = []
        self.broken_lookup: str | None = None
        self.broken_tool: str | None = None
        self.choose_error: str | None = None
        self.llm_error: str | None = None
        # El agente de Encaje: falla, o contesta con otro modelo simulado. `matched` guarda los textos preguntados.
        self.match_error: str | None = None
        self.match_model = "perfecto"
        self.matched: list[str] = []
        # Lo que devuelve la lectura, igual para todo o por nombre de fichero; sin ello, falla.
        self.read: Extraction | dict[str, Extraction] | None = None
        self.opened: list[str] = []
        # Lo que escribe el bróker sobre una Oferta, por nombre de fichero, y cómo falla el agente que lo lee.
        self.said: dict[str, str] = {}
        self.offer_error: str | None = None
        self.offer_model = "perfecto"
        self.reading_offer = asyncio.Event()
        self.reading_offer.set()  # sin él, la lectura se queda a medias
        self.mails: dict[str, str] = {}

    def events(self) -> list[str]:
        return [p.event for p in self.patches]

    def reasons(self) -> list[str]:
        """Motivos de la última decisión proyectada."""
        found = [p.data["decision"]["reasons"] for p in self.patches if "decision" in p.data]
        return found[-1] if found else []

    def authority(self, sub: str, area: str | None) -> Authority:
        limit = authority.in_area(self.limits.get(sub, {}), area)
        return Authority(sub=sub, name=self.names.get(sub, sub), limit=limit, available=sub not in self.away)

    def activate(self, product: ProductConfig) -> None:
        self.products[product.lob, product.version] = product
        self.active[product.lob] = product.version

    def use_rules(self, section: str, **terms: Any) -> str:
        """Publica una versión con otras condiciones en una sección. Rige para los Expedientes nuevos."""
        raw = list(self.rules.values())[-1].model_dump(mode="json")
        part(raw, section)["condiciones"] |= terms
        return self.publish(check(raw))

    def publish(self, package: Package) -> str:
        version = f"v{len(self.rules) + 1}"
        self.rules[version] = package
        return version

    def activities(self) -> list[Any]:
        w = self

        def seen(name: str) -> None:
            w.calls[name] += 1
            w.actors[name] = current_identity.get().sub

        @activity.defn
        async def load_agent_config(agent_id: str) -> AgentConfig:
            base = next(a for a in registry.AGENTS if a["agent_id"] == agent_id)
            return AgentConfig(
                agent_id=agent_id,
                version="v1",
                prompt_version="p-1",
                provider="mock",
                model="mock",
                prompt_template="",
                tool_allowlist=w.allowlist if agent_id == registry.RESEARCH else base["tool_allowlist"],
                responsible=Person(sub="admin.arch", name="Alex"),
                thresholds={
                    **base["thresholds"],
                    "qa_sampling_rate": 0,
                    "poll_seconds": 0.2,
                    **w.thresholds.get(agent_id, {}),
                },
            )

        @activity.defn
        async def load_product(lob: str, version: str | None = None) -> ProductConfig:
            return w.products[lob, version or w.active[lob]]

        @activity.defn
        async def load_rules(version: str | None = None) -> RulesConfig:
            version = version or list(w.rules)[-1]
            return RulesConfig(
                version=version,
                package=w.rules[version],
                responsibles=dict.fromkeys(
                    w.rules[version].sections(), Person(sub=MARTA.sub, name=MARTA.name)
                ),
            )

        @activity.defn
        async def is_kill_switch_engaged(agent_id: str) -> bool:
            return agent_id in w.killed

        @activity.defn
        async def bind_customer(case_id: str, name: str, nif: str) -> str:
            return "CUS-TEST"

        @activity.defn
        async def load_authority(sub: str, area: str | None) -> Authority:
            return w.authority(sub, area)

        @activity.defn
        async def assign_case(req: AssignRequest) -> Authority | None:
            people = [authority.Candidate(w.authority(sub, req.area), w.loads[sub]) for sub in w.limits]
            if req.to:
                people = [c for c in people if c.authority.sub == req.to]
            return authority.choose(people, req.amount, req.exclude, req.keep)

        @activity.defn
        async def project_case(patch: CasePatch) -> None:
            w.patches.append(patch)

        @activity.defn
        async def notify_broker(case_id: str, step: str, subject: str, body: str) -> None:
            seen(f"notify:{step}")
            w.mails[step] = body

        @activity.defn
        async def start_payout(order: PayoutInput) -> str:
            w.payouts.append(order)
            return f"payout-{order.claim_id}"

        @activity.defn
        async def extract_document(
            kind: Any,
            doc: DocumentRef,
            cfg: AgentConfig,
            rules_version: str | None = None,
            contract: bool = False,
        ) -> Extraction:
            w.opened.append(doc.filename)
            read = w.read.get(doc.filename) if isinstance(w.read, dict) else w.read
            if read:
                return read
            raise ApplicationError("fallo", type=w.llm_error or "Otro", non_retryable=True)

        @activity.defn
        async def fetch_geo(address: str) -> dict[str, Any]:
            return evaluation.geo(address)

        @activity.defn
        async def fetch_building(address: str) -> dict[str, Any]:
            return evaluation.building(address)

        @activity.defn
        async def fetch_losses(nif: str) -> dict[str, Any]:
            return evaluation.losses(nif)

        @activity.defn
        async def fetch_mortality(age: int, smoker: bool) -> dict[str, Any]:
            return evaluation.mortality(age, smoker)

        @activity.defn
        async def choose_lookup(
            kind: str, about: dict[str, str], steps: list[LookupStep], cfg: AgentConfig, on_behalf: str
        ) -> LookupChoice:
            if w.killed & {cfg.agent_id, on_behalf}:
                raise ApplicationError("pausa", type="KillSwitchActive", non_retryable=True)
            if w.choose_error:
                raise ApplicationError("fallo", type=w.choose_error, non_retryable=True)
            if w.chooses:
                return w.chooses(steps)
            return await research.choose(cfg, kind, about["actividad"], steps, [])

        @activity.defn
        async def match_terms(
            kind: str,
            asked: dict[str, Fit],
            labels: dict[str, str],
            hide: list[str],
            health: bool,
            cfg: AgentConfig,
        ) -> dict[str, Fit]:
            w.matched += [f.text for f in asked.values()]
            if w.match_error or cfg.agent_id in w.killed:
                raise ApplicationError("fallo", type=w.match_error or "KillSwitchActive", non_retryable=True)
            cfg = cfg.model_copy(update={"model": w.match_model})
            return await matching.match(cfg, kind, asked, labels, hide, health)

        @activity.defn
        async def read_offer_reply(
            kind: str, docs: list[DocumentRef], offer: Offer, cfg: AgentConfig, on_behalf: str
        ) -> OfferReading:
            seen("read_offer_reply")
            await w.reading_offer.wait()
            if w.offer_error or w.killed & {cfg.agent_id, on_behalf}:
                raise ApplicationError("fallo", type=w.offer_error or "KillSwitchActive", non_retryable=True)
            pages = [w.said.get(d.filename, "Acepto la oferta.") for d in docs]
            return await offers.answer(cfg.model_copy(update={"model": w.offer_model}), kind, offer, pages)

        @activity.defn
        async def run_lookup(tool: str, value: Any) -> dict[str, Any]:
            if tool == w.broken_lookup:
                raise RuntimeError("la fuente no responde")
            w.lookups.append((tool, value))
            names = {"domain": "exposure", "actuarial/mortality": "mortality"}
            ask = getattr(evaluation, names.get(path := CATALOGUE[tool].path, path))
            return ask(*value) if isinstance(value, list | tuple) else ask(value)

        @activity.defn
        async def run_tool(tool: Tool, values: list[Any]) -> dict[str, Any]:
            if tool.id == w.broken_tool:
                raise ApplicationError("la herramienta no contesta", type="ToolFailed", non_retryable=True)
            w.lookups.append((tool.id, values[0]))
            named = {"label": tool.nombre, "labels": {x.key: x.etiqueta for x in tool.devuelve}}
            return evaluation.building(values[0]) | named

        @activity.defn
        async def score_fraud(check: dict[str, Any]) -> dict[str, Any]:
            seen("score_fraud")
            return w.fraud

        @activity.defn
        async def pas_get_policy(policy_id: str, on: str | None = None) -> dict[str, Any] | None:
            w.asked_on.append(on)
            if policy_id in w.policies:
                return w.policies[policy_id]
            return policy(policy_id) if any(p["id"] == policy_id for p in SEED_POLICIES) else None

        @activity.defn
        async def pas_get_receivable(reference: str) -> dict[str, Any] | None:
            p = policy("POL-2026-1004")
            if reference != p["id"]:
                return None
            return {
                "reference": reference,
                "expected": float(p["premium"]),
                "paid": False,
                "holder_name": p["holder_name"],
                "holder_nif": p["holder_nif"],
                **w.receivable,
            }

        @activity.defn
        async def pas_create_policy(body: dict[str, Any]) -> dict[str, Any]:
            seen("pas_create_policy")
            w.pas["policy"] = body
            return {"id": "POL-TEST-1", "status": "PENDING_SIGNATURE"}

        @activity.defn
        async def pas_create_endorsement(policy_id: str, body: dict[str, Any]) -> dict[str, Any]:
            w.pas["endorsement"] = body
            return {"id": "END-TEST-1", "status": "PENDING_SIGNATURE"}

        @activity.defn
        async def pas_get_endorsements(policy_id: str) -> list[dict[str, Any]]:
            return w.endorsements

        @activity.defn
        async def pas_create_renewal(policy_id: str, body: dict[str, Any]) -> dict[str, Any]:
            seen("pas_create_renewal")
            w.pas["renewal"] = body
            return {"id": "RNV-TEST-1", "status": "PENDING_SIGNATURE"}

        @activity.defn
        async def policy_claims(policy_id: str) -> list[dict[str, Any]]:
            return w.claims

        @activity.defn
        async def pas_register_premium(reference: str, body: dict[str, Any]) -> dict[str, Any]:
            seen("pas_register_premium")
            w.pas["premium"] = body
            return {"status": "PREMIUM_PAID"}

        @activity.defn
        async def validate_payout(order: PayoutInput) -> dict[str, Any]:
            return {
                "claim_status": "PAYMENT_PENDING",
                "iban_valid": valid_iban(order.iban),
                "holder_match": (order.beneficiary, order.iban) in BENEFICIARIES,
                "sanctioned": False,
            }

        @activity.defn
        async def reserve_daily_cap(day: str, amount: float, cap: float) -> bool:
            return w.cap_available

        @activity.defn
        async def release_daily_cap() -> None:
            seen("release_daily_cap")

        @activity.defn
        async def execute_transfer(order: PayoutInput, automatic: bool, agent_id: str) -> dict[str, Any]:
            seen("execute_transfer")
            if automatic and w.kill_on_transfer:
                raise ApplicationError("pausa", type="KillSwitchActive", non_retryable=True)
            key = f"payout-{order.claim_id}-v1"
            replay = key in w.transfers
            w.transfers.setdefault(key, {"id": f"TRX-{len(w.transfers)}", "amount": order.amount})
            if w.lose_responses:
                w.lose_responses -= 1
                raise TimeoutError("respuesta perdida")
            return {**w.transfers[key], "status": "SETTLED", "at": "2026-01-01", "replayed": replay}

        @activity.defn
        async def post_erp_entry(
            account: str, reference: str, amount: float, step: str = "erp"
        ) -> dict[str, Any]:
            seen("post_erp_entry")
            w.ledger[account] = amount
            return {}

        @activity.defn
        async def get_incoming_transfer(reference: str) -> dict[str, Any]:
            seen("get_incoming_transfer")
            return w.incoming.pop(0) if len(w.incoming) > 1 else w.incoming[0]

        return [v for v in locals().values() if hasattr(v, "__temporal_activity_definition")]


QUEUES = [
    config.TQ_INGESTION,
    config.TQ_LLM,
    config.TQ_INTERNAL,
    config.TQ_FRAUD,
    config.TQ_PAS,
    config.TQ_FINANCE,
]


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def temporal():
    cli = os.environ.get("TEMPORAL_CLI") or shutil.which("temporal")
    env = await WorkflowEnvironment.start_local(
        dev_server_existing_path=cli, search_attributes=SEARCH_ATTRIBUTES
    )
    async with env:
        yield env


class Harness:
    def __init__(self, client: Any, world: World) -> None:
        self.client = client
        self.world = world

    async def start(self, workflow: str, arg: Any, wid: str) -> Any:
        current_identity.set(SYSTEM)
        return await self.client.start_workflow(workflow, arg, id=wid, task_queue=config.TQ_WORKFLOWS)

    async def update(self, handle: Any, who: Identity, name: str, arg: Any) -> Any:
        current_identity.set(who)
        return await handle.execute_update(name, arg)


@contextlib.asynccontextmanager
async def running(
    env: WorkflowEnvironment, world: World, identity: str | None = None
) -> AsyncIterator[Harness]:
    """Cliente y workers de producción sobre `env`, con los sistemas externos de `world`."""
    client_config = env.client.config()
    client_config["data_converter"] = data_converter(world.keys)
    client_config["interceptors"] = [IdentityPropagator()]
    client = type(env.client)(**client_config)
    workflows = list({w for ws in WORKFLOWS.values() for w in ws})
    activities = world.activities()
    workers = [
        Worker(
            client,
            task_queue=config.TQ_WORKFLOWS,
            workflows=workflows,
            workflow_runner=RUNNER,
            identity=identity,
        )
    ] + [Worker(client, task_queue=q, activities=activities, identity=identity) for q in QUEUES]
    async with contextlib.AsyncExitStack() as stack:
        for w in workers:
            await stack.enter_async_context(w)
        yield Harness(client, world)


@pytest_asyncio.fixture(loop_scope="session")
async def harness(temporal):
    async with running(temporal, World()) as h:
        yield h


def case_input(kind: str, prefix: str, data: dict[str, Any], **kw: Any) -> CaseInput:
    assert from_structured(kind, data).fields
    return CaseInput(
        case_id=f"{prefix}-{uuid.uuid4().hex[:8]}",
        kind=kind,
        channel="API_JSON",
        broker_id="BRK-ATLAS",
        structured=data,
        **kw,
    )
