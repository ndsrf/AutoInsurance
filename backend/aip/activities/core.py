"""Activities de tq-ingestion: registro de agentes, proyección para el portal y avisos."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from temporalio import activity
from temporalio.common import WorkflowIDConflictPolicy, WorkflowIDReusePolicy

from .. import config, rulebook_store, staffing
from ..contracts import (
    AgentConfig,
    AssignRequest,
    Authority,
    CasePatch,
    PayoutInput,
    ProductConfig,
    RulesConfig,
)
from ..db import (
    AgentVersion,
    AuditEvent,
    Case,
    Customer,
    KillSwitch,
    Notification,
    ProductVersion,
    RuleVersion,
    Session,
)
from ..interop import outbox
from ..registry import helpers_of
from ..security.crypto import customer_ref, key_id_for
from ..security.identity import current_identity
from ..temporal import connect
from .http import call


@activity.defn
async def load_agent_config(agent_id: str) -> AgentConfig:
    """Fija la versión con la que se trabaja. El workflow la conserva aunque después se promocione otra.

    Es la activa, salvo en el modo de pruebas de la demo, donde puede haber otro modelo en su lugar.
    """
    return await _config(agent_id, ("active", "shadow", *(["trial"] if config.MODEL_PLAYGROUND else [])))


async def active_agent_config(agent_id: str) -> AgentConfig:
    """La activa, aunque haya otra en pruebas: con ella se compara lo que se quiere aprobar."""
    return await _config(agent_id, ("active", "shadow"))


async def _config(agent_id: str, statuses: tuple[str, ...]) -> AgentConfig:
    helpers = helpers_of(agent_id)
    wanted = [agent_id, *helpers.values()]
    async with Session() as s:
        found = list(
            await s.scalars(
                select(AgentVersion).where(
                    AgentVersion.agent_id.in_(wanted), AgentVersion.status.in_(statuses)
                )
            )
        )
        by = {(r.agent_id, r.status): r for r in found}
        active, trial = by[agent_id, "active"], by.get((agent_id, "trial"))
        responsible = await staffing.person(s, (trial or active).responsible)
    shadow = by.get((agent_id, "shadow"))
    used = {name: by.get((a, "trial")) or by.get((a, "active")) for name, a in helpers.items()}
    return config_of(
        trial or active,
        # Una prueba cambia el modelo y el prompt, nunca los límites ni las Consultas permitidas.
        thresholds=active.thresholds,
        tool_allowlist=active.tool_allowlist,
        shadow_version=shadow.version if shadow else None,
        shadow_thresholds=shadow.thresholds if shadow else None,
        responsible=responsible,
        **{name: config_of(row) for name, row in used.items() if row},
    )


def config_of(row: AgentVersion, **over: Any) -> AgentConfig:
    own = {
        "agent_id": row.agent_id,
        "version": row.version,
        "prompt_version": row.prompt_version,
        "provider": row.provider,
        "model": row.model,
        "fallback_provider": row.fallback_provider,
        "fallback_model": row.fallback_model,
        "prompt_template": row.prompt_template,
        "tool_allowlist": row.tool_allowlist,
        "thresholds": row.thresholds,
    }
    return AgentConfig(**own | over)


@activity.defn
async def load_product(lob: str, version: str | None = None) -> ProductConfig:
    """La versión pedida o, sin ella, la activa. El workflow la conserva aunque se promocione otra."""
    wanted = ProductVersion.version == version if version else ProductVersion.status == "active"
    async with Session() as s:
        row = (await s.scalars(select(ProductVersion).where(ProductVersion.lob == lob, wanted))).one()
        responsible = await staffing.person(s, row.responsible)
    return ProductConfig(lob=lob, version=row.version, terms=row.terms, responsible=responsible)


@activity.defn
async def load_rules(version: str | None = None) -> RulesConfig:
    """Las reglas de esa versión o, sin ella, las que rigen ahora. El workflow las conserva."""
    async with Session() as s:
        row = await s.get_one(RuleVersion, version) if version else await rulebook_store.active(s)
        owners = {section: await staffing.person(s, sub) for section, sub in row.responsibles.items()}
    return RulesConfig(
        version=row.version,
        package=rulebook_store.package_of(row),
        responsibles={section: p for section, p in owners.items() if p},
    )


async def kill_switch_engaged(agent_id: str) -> bool:
    async with Session() as s:
        return bool(await s.scalar(select(KillSwitch.engaged).where(KillSwitch.agent_id == agent_id)))


@activity.defn
async def is_kill_switch_engaged(agent_id: str) -> bool:
    return await kill_switch_engaged(agent_id)


@activity.defn
async def bind_customer(case_id: str, name: str, nif: str) -> str:
    """Asocia el expediente y su clave de cifrado al cliente (seudónimo del NIF)."""
    ref = customer_ref(nif)
    await call(
        "POST",
        f"{config.CODEC_URL}/kms/keys/{key_id_for(case_id)}/bind",
        json={"customer_ref": ref},
        headers={"x-kms-token": config.KMS_TOKEN},
    )
    async with Session() as s:
        stmt = insert(Customer).values(ref=ref, display_name=name)
        await s.execute(
            stmt.on_conflict_do_update(
                index_elements=[Customer.ref],
                set_={"display_name": name, "shredded_at": None, "shredded_by": None},
            )
        )
        if case := await s.get(Case, case_id, with_for_update=True):
            case.customer_ref = ref
        await s.commit()
    return ref


@activity.defn
async def load_authority(sub: str, area: str | None) -> Authority:
    """La que tiene ahora, no la que tenía al entrar en el portal."""
    async with Session() as s:
        return await staffing.authority_of(s, sub, area)


@activity.defn
async def assign_case(req: AssignRequest) -> Authority | None:
    async with Session() as s:
        return await staffing.assign(s, req)


@activity.defn
async def project_case(patch: CasePatch) -> None:
    """Aplica un cambio a la vista del portal y lo anota en auditoría, una sola vez."""
    info = activity.info()
    actor = current_identity.get()
    async with Session() as s:
        # El registro de auditoría hace de guarda: un reintento no se aplica dos veces.
        fresh = await s.scalar(
            insert(AuditEvent)
            .values(
                case_id=patch.case_id,
                workflow_id=info.workflow_id,
                actor=actor.sub,
                event=patch.event,
                details=patch.details,
                dedupe_key=f"{info.workflow_run_id}:{info.activity_id}",
            )
            .on_conflict_do_nothing()
            .returning(AuditEvent.id)
        )
        if fresh is None:
            return
        case = await s.get(Case, patch.case_id, with_for_update=True)
        if case is None:
            raise RuntimeError(f"Expediente {patch.case_id} inexistente")
        for name in (
            "status",
            "route",
            "policy_id",
            "config_version",
            "workflow_version",
            "rules_version",
            "title",
        ):
            if (v := getattr(patch, name)) is not None:
                setattr(case, name, v)
        for name in ("amount", "premium"):
            if (v := getattr(patch, name)) is not None:
                setattr(case, name, Decimal(str(v)))
        if patch.qa_sampled is not None:
            case.qa_sampled = patch.qa_sampled
        if patch.clear_queue:
            case.queue, case.sla_due_at = None, None
        if patch.queue:
            case.queue = patch.queue
        if patch.sla_due_at:
            case.sla_due_at = datetime.fromisoformat(patch.sla_due_at)
        if patch.data:
            case.data = {**case.data, **patch.data}
        if patch.closed:
            case.closed_at = datetime.now(UTC)
        await outbox.projected(s, case, patch)
        await s.commit()


@activity.defn
async def notify_broker(case_id: str, step: str, subject: str, body: str) -> None:
    """Respuesta al bróker. La clave liga el aviso al workflow y al paso."""
    async with Session() as s:
        case = await s.get(Case, case_id)
        await s.execute(
            insert(Notification)
            .values(
                idempotency_key=f"{activity.info().workflow_id}:notify:{step}",
                case_id=case_id,
                broker_id=case.broker_id,
                channel="API" if case.channel.startswith("API") else "EMAIL",
                subject=subject,
                body=body,
            )
            .on_conflict_do_nothing()
        )
        await s.commit()


@activity.defn
async def policy_claims(policy_id: str) -> list[dict[str, Any]]:
    """Los siniestros de una póliza, solo con lo que hace falta para sumarlos."""
    async with Session() as s:
        rows = await s.scalars(select(Case).where(Case.kind == "CLAIM", Case.policy_id == policy_id))
        return [found for case in rows if (found := claim_figures(case))]


def claim_figures(case: Case) -> dict[str, Any] | None:
    """Sin la fecha leída, cuenta el día en que llegó: un siniestro sin fecha no se pierde."""
    read = ((case.data or {}).get("extraction") or {}).get("fields", {})
    occurred = (read.get("fecha") or {}).get("value") or case.created_at.date().isoformat()
    claimed = (read.get("importe") or {}).get("value")
    amount = case.amount if case.amount is not None else claimed or 0
    return {"status": case.status, "amount": float(amount), "occurred": str(occurred)[:10]}


@activity.defn
async def start_payout(order: PayoutInput) -> str:
    """Cruza al namespace de Finanzas. El workflow_id determinista evita duplicados."""
    workflow_id = f"payout-{order.claim_id}"
    async with Session() as s:
        claim = await s.get(Case, order.claim_id)
        await s.execute(
            insert(Case)
            .values(
                id=workflow_id,
                kind="PAYOUT",
                namespace=config.NS_FINANCE,
                channel="INTERNAL",
                broker_id=order.broker_id,
                customer_ref=claim.customer_ref,
                policy_id=order.policy_id,
                amount=Decimal(str(order.amount)),
                title=f"Pago a {order.beneficiary}",
                status="RECEIVED",
                data={},
                qa_sampled=False,
                seeded=False,
            )
            .on_conflict_do_nothing()
        )
        await s.commit()
    client = await connect(config.NS_FINANCE)
    await client.start_workflow(
        "LowValuePayoutWorkflow",
        order,
        id=workflow_id,
        task_queue=config.TQ_WORKFLOWS,
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE_FAILED_ONLY,
    )
    return workflow_id


ACTIVITIES = [
    load_agent_config,
    load_product,
    load_rules,
    is_kill_switch_engaged,
    bind_customer,
    load_authority,
    assign_case,
    project_case,
    notify_broker,
    policy_claims,
]
