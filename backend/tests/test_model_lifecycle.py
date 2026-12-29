"""Test basado en modelo del ciclo de vida de versiones: borrador → shadow → activa → retirada.

Llama a las funciones reales del gateway (`governance` y `rules`), con sus evaluaciones sobre el
Golden Dataset, y lee lo que fijaría un Expediente nuevo con `load_agent_config` y `load_rules`.
"""

import asyncio
from datetime import UTC, datetime
from typing import Any
from unittest import mock

from conftest import COMPANY_A, part
from fastapi import HTTPException
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule
from sqlalchemy import select
from test_model_support import Database, with_rules

from aip import registry
from aip.activities import core
from aip.contracts import Identity
from aip.db import AgentVersion, AuthorityLimit, KillSwitch, RuleVersion, User
from aip.rulebook_store import status
from aip.services.gateway import governance, rules

AGENT = "property-uw-agent"
LOB = "PROPERTY"
WHO = Identity(sub="gov", name="Gobierno", roles=["ai_governance", "senior_underwriter"])
OTHER = WHO.model_copy(update={"sub": "gov2"})
BASE = next(a for a in registry.AGENTS if a["agent_id"] == AGENT)
HERS = {k: v for k, v in BASE["thresholds"].items() if k not in registry.GOVERNED_BY_RULES[AGENT]}
# Borradores que el Golden Dataset debe dejar pasar o bloquear.
THRESHOLDS = {
    "good": HERS,
    "bad": HERS | {"min_confidence": 0},
}
# Cambian solo Property, que es donde estas dos personas tienen Autorización.
RULES = {"good": {"franquicia": 200}, "bad": {"automatico_hasta": 1}}

pick = st.integers(min_value=0, max_value=30)
quality = st.sampled_from(["good", "good", "bad"])


class Model:
    """Estado esperado de las versiones de un agente o de las reglas."""

    def __init__(self) -> None:
        self.status = {"v1": "active"}
        self.quality = {"v1": "good"}
        self.passed: dict[str, bool] = {}
        self.against: dict[str, Any] = {}

    def holder(self, status: str) -> str | None:
        return next((v for v, s in self.status.items() if s == status), None)

    def add(self, q: str) -> str:
        version = f"v{len(self.status) + 1}"
        self.status[version], self.quality[version] = "draft", q
        return version

    def choose(self, n: int, preferred: list[str]) -> str:
        """Casi siempre una con la que se puede avanzar; a veces cualquiera, para probar los rechazos."""
        options = preferred if preferred and n % 4 else list(self.status)
        return options[-1 - n // 4 % len(options)]

    def open(self) -> list[str]:
        return [v for v, s in self.status.items() if s in ("draft", "shadow")]

    def ready(self) -> list[str]:
        return [v for v in self.open() if self.passed.get(v)]


class LifecycleMachine(RuleBasedStateMachine):
    db: Database | None = None

    @initialize()
    def seed(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.db = Database()
        common = {"status": "active", "created_by": "seed", "number": 1, "version": "v1"}
        others = [
            AgentVersion(
                **{k: a[k] for k in ("agent_id", "prompt_version", "prompt_template", "tool_allowlist", "thresholds")},
                provider=registry.MODEL[0], model=registry.MODEL[1], **common,
            )
            for a in registry.AGENTS if a["agent_id"] != AGENT
        ]  # fmt: skip
        with_rules(self.db, COMPANY_A)
        self.db.seed(
            KillSwitch(agent_id=AGENT, label="Property", engaged=False),
            AgentVersion(
                agent_id=AGENT,
                provider=registry.MODEL[0],
                model=registry.MODEL[1],
                prompt_version=BASE["prompt_version"],
                prompt_template=BASE["prompt_template"],
                tool_allowlist=BASE["tool_allowlist"],
                thresholds=BASE["thresholds"],
                **common,
            ),
            *others,
        )
        for who in (WHO, OTHER):
            self.db.seed(User(username=who.sub, name=who.name, title="", roles=[*who.roles, "underwriter"]))
            self.db.seed(AuthorityLimit(username=who.sub, area=LOB, amount=1, changed_by="seed"))
        self.patch = mock.patch.object(core, "Session", self.db.session)
        self.patch.start()
        self.agent, self.price = Model(), Model()

    def teardown(self) -> None:
        if self.db:
            self.patch.stop()
            self.loop.close()

    def call(self, fn: Any, *args: Any, who: Identity = WHO) -> int:
        """Ejecuta un endpoint con su propia sesión y devuelve el código HTTP."""

        async def go() -> int:
            async with self.db.session() as s:
                try:
                    await fn(*args, s, who)
                except HTTPException as e:
                    return e.status_code
            return 200

        return self.loop.run_until_complete(go())

    # --- Agente -----------------------------------------------------------------
    @rule(q=quality)
    def draft_agent(self, q: str) -> None:
        body = governance.Draft(thresholds=THRESHOLDS[q], prompt_template=BASE["prompt_template"])
        assert self.call(governance.create_draft, AGENT, body) == 200
        self.agent.add(q)

    def active_pair(self) -> tuple[str | None, str | None]:
        """Un agente se evalúa con las reglas en vigor: si cambian, hay que repetirlo."""
        return self.agent.holder("active"), self.price.holder("active")

    @rule(n=pick)
    def evaluate_agent(self, n: int) -> None:
        v = self.agent.choose(n, self.agent.open())
        assert self.call(governance.evaluate, AGENT, v) == 200
        self.agent.passed[v] = self.agent.quality[v] == "good"
        self.agent.against[v] = self.active_pair()

    @rule(n=pick, to=st.sampled_from(["shadow", "promote"]))
    def activate_agent(self, n: int, to: str) -> None:
        m, v = self.agent, self.agent.choose(n, self.agent.ready())
        ok = m.status[v] in ("draft", "shadow") and m.passed.get(v, False)
        ok = ok and m.against[v] == self.active_pair()
        fn = governance.shadow if to == "shadow" else governance.promote
        if to == "promote" and ok:
            assert self.call(fn, AGENT, v) == 409, "Quien crea la versión no puede promocionarla"
        assert self.call(fn, AGENT, v, who=OTHER) == (200 if ok else 409)
        if not ok:
            return
        status, demoted = ("shadow", "draft") if to == "shadow" else ("active", "retired")
        if old := m.holder(status):
            m.status[old] = demoted
        m.status[v] = status

    # --- Reglas -----------------------------------------------------------------
    @rule(q=quality)
    def draft_rules(self, q: str) -> None:
        # Cada borrador lleva una franquicia distinta: uno igual que el que rige no se admite.
        content = COMPANY_A.model_dump(mode="json")
        part(content, "property")["condiciones"] |= RULES[q] | {"franquicia": 200 + len(self.price.status)}
        assert self.call(rules.create_draft, rules.Draft(content=content)) == 200
        self.price.add(q)

    @rule(n=pick)
    def evaluate_rules(self, n: int) -> None:
        m, v = self.price, self.price.choose(n, self.price.open())
        ok = m.status[v] == "draft"
        assert self.call(rules.run_evaluation, v) == (200 if ok else 409)
        if ok:
            m.passed[v], m.against[v] = m.quality[v] == "good", m.holder("active")

    @rule(n=pick)
    def approve_rules(self, n: int) -> None:
        m, v = self.price, self.price.choose(n, self.price.ready())
        active = m.holder("active")
        ok = m.status[v] == "draft" and m.passed.get(v, False) and m.against[v] == active
        if ok:
            assert self.call(rules.approve, v, rules.Approval()) == 409, "Quien la escribe no puede aprobarla"
        assert self.call(rules.approve, v, rules.Approval(), who=OTHER) == (200 if ok else 409)
        if ok:
            m.status[active], m.status[v] = "retired", "active"

    @precondition(lambda self: self.db is not None)
    @invariant()
    def database_matches(self) -> None:
        rows = self.db.rows(select(AgentVersion).where(AgentVersion.agent_id == AGENT))
        assert {r.version: r.status for r in rows} == self.agent.status
        # Quien promociona responde de lo que la versión decida sola.
        assert all(r.responsible == OTHER.sub for r in rows if r.version != "v1" and r.status == "active")
        assert all(r.approved_by == OTHER.sub for r in rows if r.version != "v1" and r.status != "draft")
        versions = self.db.rows(select(RuleVersion))
        now = datetime.now(UTC)
        assert {r.version: status(r, versions, now) for r in versions} == self.price.status
        for r in versions:
            if r.version != "v1" and r.approved_at:
                assert r.responsibles["property"] == OTHER.sub != r.responsibles["life"]

    @precondition(lambda self: self.db is not None)
    @rule()
    def new_case_pins_what_the_model_says(self) -> None:
        cfg = self.loop.run_until_complete(core.load_agent_config(AGENT))
        assert (cfg.version, cfg.shadow_version) == (self.agent.holder("active"), self.agent.holder("shadow"))
        assert cfg.responsible is None if cfg.version == "v1" else cfg.responsible.sub == OTHER.sub
        # Los umbrales que ahora fija la Compañía siguen ahí, sin cambios, para los Expedientes anteriores.
        assert cfg.thresholds == BASE["thresholds"] | THRESHOLDS[self.agent.quality[cfg.version]]
        live = self.loop.run_until_complete(core.load_rules())
        assert live.version == self.price.holder("active")


TestLifecycle = LifecycleMachine.TestCase
TestLifecycle.settings = settings(max_examples=20, stateful_step_count=30, deadline=None, database=None)
