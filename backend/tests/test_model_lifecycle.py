"""Test basado en modelo del ciclo de vida de versiones: borrador → shadow → activa → retirada.

Llama a las funciones reales del gateway (`governance` y `product`), con sus evaluaciones sobre el
Golden Dataset, y lee lo que fijaría un Expediente nuevo con `load_agent_config` y `load_product`.
"""

import asyncio
from typing import Any
from unittest import mock

from fastapi import HTTPException
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule
from sqlalchemy import select
from test_model_support import Database

from aip import products, registry
from aip.activities import core
from aip.contracts import Identity, ProductTerms
from aip.db import AgentVersion, AuthorityLimit, KillSwitch, ProductVersion, User
from aip.services.gateway import governance, product

AGENT = "property-uw-agent"
LOB = "PROPERTY"
WHO = Identity(sub="gov", name="Gobierno", roles=["ai_governance", "senior_underwriter"])
OTHER = WHO.model_copy(update={"sub": "gov2"})
BASE = next(a for a in registry.AGENTS if a["agent_id"] == AGENT)
TERMS = products.INITIAL[LOB].terms
# Borradores que el Golden Dataset debe dejar pasar o bloquear.
THRESHOLDS = {
    "good": BASE["thresholds"],
    "bad": BASE["thresholds"] | {"min_confidence": 0, "max_sum_auto": 1e12, "max_premium_auto": 1e12},
}
PRICES = {
    "good": TERMS.model_dump(),
    "bad": TERMS.model_dump() | {"factors": TERMS.factors | {"min_premium": 1e7}},
}

pick = st.integers(min_value=0, max_value=30)
quality = st.sampled_from(["good", "good", "bad"])


class Model:
    """Estado esperado de las versiones de un agente o de un producto."""

    def __init__(self) -> None:
        self.status = {"v1": "active"}
        self.quality = {"v1": "good"}
        self.passed: dict[str, bool] = {}
        self.against: dict[str, str] = {}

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
            ProductVersion(lob=LOB, terms=TERMS.model_dump(), **common),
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

    @rule(n=pick)
    def evaluate_agent(self, n: int) -> None:
        v = self.agent.choose(n, self.agent.open())
        assert self.call(governance.evaluate, AGENT, v) == 200
        self.agent.passed[v] = self.agent.quality[v] == "good"
        self.agent.against[v] = self.agent.holder("active")

    @rule(n=pick, to=st.sampled_from(["shadow", "promote"]))
    def activate_agent(self, n: int, to: str) -> None:
        m, v = self.agent, self.agent.choose(n, self.agent.ready())
        ok = m.status[v] in ("draft", "shadow") and m.passed.get(v, False)
        ok = ok and m.against[v] == m.holder("active")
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

    # --- Producto ---------------------------------------------------------------
    @rule(q=quality)
    def draft_product(self, q: str) -> None:
        body = product.Draft(terms=ProductTerms(**PRICES[q]))
        assert self.call(product.create_draft, LOB, body) == 200
        self.price.add(q)

    @rule(n=pick)
    def evaluate_product(self, n: int) -> None:
        m, v = self.price, self.price.choose(n, self.price.open())
        ok = m.status[v] == "draft"
        assert self.call(product.evaluate, LOB, v) == (200 if ok else 409)
        if ok:
            m.passed[v], m.against[v] = m.quality[v] == "good", m.holder("active")

    @rule(n=pick)
    def promote_product(self, n: int) -> None:
        m, v = self.price, self.price.choose(n, self.price.ready())
        active = m.holder("active")
        ok = m.status[v] == "draft" and m.passed.get(v, False) and m.against[v] == active
        if ok:
            assert self.call(product.promote, LOB, v) == 409, "Quien crea la versión no puede promocionarla"
        assert self.call(product.promote, LOB, v, who=OTHER) == (200 if ok else 409)
        if ok:
            m.status[active], m.status[v] = "retired", "active"

    @precondition(lambda self: self.db is not None)
    @invariant()
    def database_matches(self) -> None:
        for table, model in ((AgentVersion, self.agent), (ProductVersion, self.price)):
            rows = self.db.rows(select(table))
            assert {r.version: r.status for r in rows} == model.status
            # Quien promociona responde de lo que la versión decida sola.
            assert all(r.responsible == OTHER.sub for r in rows if r.version != "v1" and r.status == "active")
            assert all(r.approved_by == OTHER.sub for r in rows if r.version != "v1" and r.status != "draft")

    @precondition(lambda self: self.db is not None)
    @rule()
    def new_case_pins_what_the_model_says(self) -> None:
        cfg = self.loop.run_until_complete(core.load_agent_config(AGENT))
        assert (cfg.version, cfg.shadow_version) == (self.agent.holder("active"), self.agent.holder("shadow"))
        assert cfg.responsible is None if cfg.version == "v1" else cfg.responsible.sub == OTHER.sub
        assert cfg.thresholds == THRESHOLDS[self.agent.quality[cfg.version]]
        live = self.loop.run_until_complete(core.load_product(LOB))
        assert live.version == self.price.holder("active")


TestLifecycle = LifecycleMachine.TestCase
TestLifecycle.settings = settings(max_examples=20, stateful_step_count=30, deadline=None, database=None)
