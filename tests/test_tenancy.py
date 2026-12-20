"""Isolamento entre clientes: A nunca enxerga nem afeta B (contrato em docs/tenancy-contracts.md).

Os módulos dos contratos são importados dentro das funções para a coleta não quebrar enquanto eles não existem.
"""
import base64
import dataclasses
import hashlib
import hmac

import pytest

from app.config import Settings
from app.db import Database
from app.main import State, handle_comment
from app.posts import PostConfig
from app.webhook import Comment
from tests.test_bot import POST, FakeMeta

SECRET = "segredo-teste"
KEY_B64 = base64.b64encode(bytes(range(32))).decode()
PII = "chave-mestra-teste"


def _settings(**kw):
    base = {"token_enc_key": KEY_B64, "ig_app_id": "app", "public_base_url": "https://gk.example", "pii_key": PII}
    return Settings("IG", "tok", SECRET, "vt", **{**base, **kw})


def _cfg(name, keyword="skills"):
    return dataclasses.asdict(PostConfig(name, "MX", keyword, "ok ✓", links=["a: https://a"], dm_text="Oi\n{links}"))


class World:
    """Dois clientes (A e B) no mesmo banco, cada um com conta, token e campanha próprios."""

    def __init__(self, **settings_kw):
        from app import vault
        from app.db import DEFAULT_TENANT
        from app.tenancy import Registry
        self.vault, self.own = vault, DEFAULT_TENANT
        self.s = _settings(**settings_kw)
        self.db = Database(":memory:", PII)
        self.st = State(self.s, self.db, FakeMeta(), {"M1": POST})
        self.key = vault.load_key(self.s.token_enc_key) if self.s.token_enc_key else b""
        self.a, self.b = self._tenant("Cliente A", "IGA", "tokA"), self._tenant("Cliente B", "IGB", "tokB")
        self.db.save_campaign(self.a, "MX", _cfg("campanha A"))
        self.reg = Registry(self.st)

    def _tenant(self, name, ig_id, token):
        tid = self.db.create_tenant(name)
        blob = self.vault.encrypt(self.vault.load_key(KEY_B64), token, self.vault.aad_for(tid, ig_id))
        self.db.upsert_account(tid, ig_id, name.lower().replace(" ", "_"), blob, "2999-01-01T00:00:00+00:00")
        return tid

    def ctx(self, tid):
        """Contexto do cliente, com a Meta trocada por um fake (nada sai pela rede)."""
        ig = self.db.get_account(tid).ig_id
        ctx = self.reg.for_ig_id(ig)
        assert ctx is not None and ctx.tenant_id == tid
        ctx.meta = FakeMeta()
        return ctx


@pytest.fixture
def w():
    return World()


def _c(cid, user="u1", media="MX", text="SKILLS"):
    return Comment(cid, media, user, "fulano", text, False)


def test_same_user_same_post_gets_one_dm_per_client(w):
    w.db.save_campaign(w.b, "MX", _cfg("campanha B"))
    w.reg.invalidate(w.b)
    ca, cb = w.ctx(w.a), w.ctx(w.b)
    handle_comment(_c("c1"), w.st, ca)
    handle_comment(_c("c2"), w.st, cb)
    assert len(ca.meta.dms) == 1 and len(cb.meta.dms) == 1
    handle_comment(_c("c3"), w.st, ca)  # repetido no mesmo cliente continua barrado
    assert len(ca.meta.dms) == 1


def test_ig_id_routes_to_own_token_and_campaign(w):
    w.db.save_campaign(w.b, "MX", _cfg("campanha B", keyword="outra"))
    w.reg.invalidate(w.b)
    ca, cb = w.reg.for_ig_id("IGA"), w.reg.for_ig_id("IGB")
    assert ca.tenant_id == w.a and cb.tenant_id == w.b
    assert ca.ig_id == "IGA" and cb.ig_id == "IGB"
    assert "tokA" in vars(ca.meta).values() and "tokB" not in vars(ca.meta).values()
    assert "tokB" in vars(cb.meta).values() and "tokA" not in vars(cb.meta).values()
    assert ca.posts["MX"].keyword == "skills" and cb.posts["MX"].keyword == "outra"


def test_unrouted_cases_send_nothing(w):
    assert w.reg.for_ig_id("DESCONHECIDO") is None
    w.db.set_tenant_status(w.a, "paused")
    w.reg.invalidate(w.a)
    assert w.reg.for_ig_id("IGA") is None
    w.db.set_tenant_status(w.a, "active")
    w.db.set_account_status(w.b, "reconnect")
    w.reg.invalidate(w.a)
    w.reg.invalidate(w.b)
    assert w.reg.for_ig_id("IGB") is None
    assert w.reg.for_ig_id("IGA") is not None  # só o B ficou de fora


def test_missing_encryption_key_serves_no_client():
    from app.tenancy import Registry
    w = World()
    reg = Registry(State(_settings(token_enc_key=""), w.db, FakeMeta(), {"M1": POST}))
    # nunca o contexto de A ou B; o registro devolve "own" para ig_id desconhecido quando o modo multi-cliente está desligado
    for ig in ("IGA", "IGB"):
        ctx = reg.for_ig_id(ig)
        assert ctx is None or ctx.tenant_id == w.own
    assert reg.for_ig_id("IG") is not None  # o "own" não depende do cofre


def test_send_cap_and_failure_brake_are_per_client():
    w = World(max_sends_per_hour=2)
    assert w.st.can_send(w.a) and w.st.can_send(w.a) and not w.st.can_send(w.a)
    assert w.st.can_send(w.b)  # o teto do A não toca o B
    w2 = World()
    for _ in range(5):
        w2.st.record(False, w2.a)
    assert not w2.st.can_send(w2.a) and w2.st.can_send(w2.b) and w2.st.can_send()


def test_hashes_differ_per_client_and_own_is_legacy(w):
    tags = {w.db.tag("u1", t) for t in (w.a, w.b, w.own)}
    assert len(tags) == 3
    legacy = hmac.new(PII.encode(), b"u1", hashlib.sha256).hexdigest()[:32][:8]
    assert w.db.tag("u1", w.own) == w.db.tag("u1") == legacy
    w.db.claim("c1", "MX", "u1", w.a)
    assert w.db.lookup("MX", "u1", w.a) is not None and w.db.lookup("MX", "u1", w.b) is None


def test_stats_count_only_the_requested_client(w):
    w.db.claim("c1", "MX", "u1", w.a)
    w.db.claim("c2", "MX", "u2", w.a)
    w.db.claim("c3", "MX", "u1", w.b)
    w.db.claim("c4", "M1", "u1", w.own)
    total = lambda rows: sum(r[1] for r in rows)
    assert total(w.db.stats(w.a)) == 2 and total(w.db.stats(w.b)) == 1 and total(w.db.stats(w.own)) == 1
    assert total(w.db.stats(None)) == 4


def test_delete_tenant_data_spares_others_and_refuses_own(w):
    w.db.claim("c1", "MX", "u1", w.a)
    w.db.claim("c3", "MX", "u1", w.b)
    w.db.claim("c4", "M1", "u1", w.own)
    w.db.save_campaign(w.b, "MX", _cfg("campanha B"))
    w.db.delete_tenant_data(w.a)
    assert w.db.get_tenant(w.a) is None and w.db.get_account(w.a) is None
    assert w.db.stats(w.a) == [] and w.db.campaigns(w.a) == {}
    assert w.db.get_tenant(w.b) and w.db.get_account(w.b) and "MX" in w.db.campaigns(w.b)
    assert len(w.db.stats(w.b)) == 1 and len(w.db.stats(w.own)) == 1
    with pytest.raises(Exception):  # noqa: B017 - o contrato só diz "recusa"
        w.db.delete_tenant_data(w.own)
    assert len(w.db.stats(w.own)) == 1


def test_token_copied_to_another_client_does_not_decrypt(w):
    blob_a = w.db.get_account(w.a).token_enc
    with pytest.raises(w.vault.VaultError):
        w.vault.decrypt(w.key, blob_a, w.vault.aad_for(w.b, "IGB"))
    acc_b = w.db.get_account(w.b)
    w.db.upsert_account(w.b, "IGB", acc_b.username, blob_a, acc_b.expires_at)
    w.reg.invalidate(w.b)
    try:
        ctx = w.reg.for_ig_id("IGB")
    except w.vault.VaultError:
        ctx = None
    assert ctx is None


def test_campaign_of_a_does_not_answer_on_b(w):
    cb = w.ctx(w.b)  # o B não tem campanha para "MX"
    assert "MX" not in cb.posts
    handle_comment(_c("c1"), w.st, cb)
    assert cb.meta.dms == [] and w.st.meta.dms == []
    ca = w.ctx(w.a)
    handle_comment(_c("c2"), w.st, ca)
    assert len(ca.meta.dms) == 1


def test_own_client_keeps_posts_yaml_behavior(w):
    ctx = w.reg.for_ig_id("IG")
    assert ctx is not None and ctx.tenant_id == w.own and ctx.posts == w.st.posts
    assert w.reg.for_ig_id("") is not None
    handle_comment(_c("c1", media="M1"), w.st)
    handle_comment(_c("c2", media="M1"), w.st)
    assert len(w.st.meta.dms) == 1
    handle_comment(_c("c3", user="u9"), w.st)  # "MX" é campanha do A, não do own
    assert len(w.st.meta.dms) == 1
