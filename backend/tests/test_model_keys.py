"""Test basado en modelo de las claves de cifrado: crear, asociar a un cliente y Crypto-shredding.

Cifra con el `EncryptionCodec` real pidiendo las claves por HTTP al KMS real (`codec_server`), sin caché;
la asociación la hace la activity `bind_customer` y el borrado, el endpoint de Gobierno IA.
"""

import asyncio
import tempfile
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest import mock

from fastapi import HTTPException
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule
from sqlalchemy import select
from temporalio.api.common.v1 import Payload
from temporalio.converter import WorkflowSerializationContext
from temporalio.testing import ActivityEnvironment
from test_model_support import Database, http_to

from aip import config
from aip.activities import core
from aip.contracts import Identity
from aip.db import Case, Customer, DataKey
from aip.security.codec import EncryptionCodec
from aip.security.crypto import KeyDestroyed, KmsKeys, customer_ref
from aip.services import common
from aip.services.gateway import governance

# Al importarse, el Codec Server crea su clave maestra: que no sea en /keys.
with mock.patch.object(config, "KEYS_DIR", tempfile.mkdtemp()):
    from aip.services import codec_server

TOKEN = "token-kms-de-pruebas"
GOVERNOR = Identity(sub="gov", name="Gobierno", roles=["ai_governance"])
CASES = ["CLM-1", "CLM-2", "SOL-3", "SOL-4"]
NIFS = ["B29660062", "23456789D"]

case_ids = st.sampled_from(CASES)
nifs = st.sampled_from(NIFS)


class KeysMachine(RuleBasedStateMachine):
    db: Database | None = None

    @initialize()
    def start(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.db = Database()
        self.db.seed(
            *[
                Case(id=c, kind="CLAIM", namespace=config.NS_CLAIMS, channel="API_JSON", broker_id="B")
                for c in CASES
            ]
        )

        async def shred_in_kms(method: str, url: str, **_: Any) -> Any:
            async with self.db.session() as s:
                return await codec_server.shred(url.split("/")[-2], s, GOVERNOR)

        self.patches = [
            mock.patch.object(config, "KMS_TOKEN", TOKEN),
            mock.patch.object(common, "Session", self.db.session),
            mock.patch.object(core, "Session", self.db.session),
            mock.patch.object(governance, "http", shred_in_kms),
            http_to({config.CODEC_URL: codec_server.app}),
        ]
        for p in self.patches:
            p.__enter__()
        self.kms = KmsKeys(ttl=0)
        self.keys: dict[str, bool] = {}  # Expediente → ¿la clave sigue viva?
        self.owner: dict[str, str] = {}  # Expediente → cliente de su clave
        self.case_owner: dict[str, str] = {}
        self.closed: set[str] = set()
        self.shredded: set[str] = set()
        self.sealed: list[tuple[str, bytes, Payload]] = []
        for case, nif in zip(CASES[::2], NIFS, strict=True):
            self.encrypt(case, False, b"dato personal")
            self.bind(case, nif)

    def teardown(self) -> None:
        if self.db:
            for p in reversed(self.patches):
                p.__exit__(None, None, None)
            self.loop.close()

    def codec(self, workflow_id: str) -> Any:
        context = WorkflowSerializationContext(namespace="claims", workflow_id=workflow_id)
        return EncryptionCodec(self.kms).with_context(context)

    @rule(case=case_ids, payout=st.booleans(), secret=st.binary(min_size=1, max_size=16))
    def encrypt(self, case: str, payout: bool, secret: bytes) -> None:
        """El pago de un siniestro cifra con la clave del siniestro."""
        wid = f"payout-{case}" if payout else case
        try:
            [sealed] = self.loop.run_until_complete(self.codec(wid).encode([Payload(data=secret)]))
        except KeyDestroyed:
            assert self.keys.get(case) is False
            return
        assert self.keys.setdefault(case, True), "Se cifró con una clave destruida"
        assert sealed.metadata["encryption-key-id"] == case.encode()
        assert secret not in sealed.data or len(secret) < 4
        self.sealed.append((case, secret, sealed))

    @rule(case=case_ids, nif=nifs)
    def bind(self, case: str, nif: str) -> None:
        env = ActivityEnvironment()
        try:
            ref = self.loop.run_until_complete(env.run(core.bind_customer, case, "Cliente", nif))
        except Exception as e:
            assert case not in self.keys and "404" in str(e)
            return
        assert case in self.keys and ref == customer_ref(nif)
        self.owner[case] = self.case_owner[case] = ref
        self.shredded.discard(ref)

    @rule(nif=nifs)
    def close_all(self, nif: str) -> None:
        for case, owner in list(self.case_owner.items()):
            if owner == customer_ref(nif):
                self.close(case)

    @rule(case=case_ids)
    def close(self, case: str) -> None:
        async def go() -> None:
            async with self.db.session() as s:
                (await s.get(Case, case)).closed_at = datetime.now(UTC)
                await s.commit()

        self.loop.run_until_complete(go())
        self.closed.add(case)

    @rule(nif=nifs)
    def shred(self, nif: str) -> None:
        ref = customer_ref(nif)
        mine = [c for c, r in self.case_owner.items() if r == ref]
        known = ref in {r.ref for r in self.db.rows(select(Customer))}
        expected = 404 if not known else 409 if ref in self.shredded or set(mine) - self.closed else 200

        async def go() -> int:
            request = SimpleNamespace(headers={"authorization": "Bearer x"})
            async with self.db.session() as s:
                try:
                    await governance.shred(ref, request, s, GOVERNOR)
                except HTTPException as e:
                    return e.status_code
            return 200

        assert self.loop.run_until_complete(go()) == expected
        if expected == 200:
            self.shredded.add(ref)
            for case, owner in self.owner.items():
                if owner == ref:
                    self.keys[case] = False

    @precondition(lambda self: self.db is not None)
    @invariant()
    def readable_only_while_the_key_lives(self) -> None:
        async def read(case: str, sealed: Payload) -> bytes | None:
            try:
                [plain] = await self.codec(case).decode([sealed])
            except KeyDestroyed:
                return None
            return plain.data

        for case, secret, sealed in self.sealed[-6:]:
            got = self.loop.run_until_complete(read(case, sealed))
            assert got == (secret if self.keys[case] else None)

    @precondition(lambda self: self.db is not None)
    @invariant()
    def destroyed_keys_keep_no_material(self) -> None:
        rows = {r.key_id: r for r in self.db.rows(select(DataKey))}
        assert set(rows) == set(self.keys)
        for case, alive in self.keys.items():
            assert (rows[case].wrapped is not None) == alive == (rows[case].destroyed_at is None)


TestKeys = KeysMachine.TestCase
TestKeys.settings = settings(max_examples=25, stateful_step_count=25, deadline=None, database=None)
