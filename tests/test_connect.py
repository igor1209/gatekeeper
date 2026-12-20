import base64
import logging
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import connect, links, meta, vault

KEY_B64 = base64.b64encode(bytes(range(32))).decode()
SHORT, LONG = "TOK-CURTO-ZZ", "TOK-LONGO-ZZ"


class FakeDb:
    """Só o que o contrato de db promete; guarda em dicionários."""

    def __init__(self):
        self.tenants = {"t_a": SimpleNamespace(id="t_a", status="active"), "t_b": SimpleNamespace(id="t_b", status="active"),
                        "t_p": SimpleNamespace(id="t_p", status="paused")}
        self.accounts, self.used = {}, set()

    def get_tenant(self, tid):
        return self.tenants.get(tid)

    def consume_connect_nonce(self, nonce, tid):
        if nonce in self.used:
            return False
        self.used.add(nonce)
        return True

    def get_account_by_ig(self, ig):
        return next((a for a in self.accounts.values() if a.ig_id == ig), None)

    def upsert_account(self, tid, ig, username, token_enc, expires_at, status="ok"):
        self.accounts[tid] = SimpleNamespace(tenant_id=tid, ig_id=ig, username=username, token_enc=token_enc,
                                             expires_at=expires_at, status=status)


class Reg:
    def __init__(self):
        self.dropped = []

    def invalidate(self, tid):
        self.dropped.append(tid)


def settings(**kw):
    base = {"connect_enabled": True, "app_secret": "seg", "ig_app_id": "APP", "ig_app_secret": "",
            "public_base_url": "https://x.example", "token_enc_key": KEY_B64, "graph_version": "v27.0"}
    return SimpleNamespace(**{**base, **kw})


class Meta:
    """Roteia as chamadas da Meta por host/caminho; `fail` nomeia a etapa que dá erro."""

    def __init__(self, fail=None, account_type="BUSINESS", ig="1784"):
        self.fail, self.account_type, self.ig, self.calls = fail, account_type, ig, []

    def __call__(self, req):
        step = {"/oauth/access_token": "code", "/access_token": "long", "/v27.0/me": "profile"}.get(req.url.path, "sub")
        self.calls.append(step)
        if step == self.fail:
            return httpx.Response(400, json={"error": {"message": f"{SHORT} {LONG}"}})
        return httpx.Response(200, json={
            "code": {"data": [{"access_token": SHORT, "user_id": self.ig}]},
            "long": {"access_token": LONG, "expires_in": 5183944},
            "profile": {"user_id": self.ig, "username": "fulano", "account_type": self.account_type},
            "sub": {"success": True}}[step])


@pytest.fixture
def env(monkeypatch):
    m = Meta()

    def build(**kw):
        s = settings(**kw)
        st = SimpleNamespace(settings=s, db=FakeDb(), registry=Reg())
        app = FastAPI()
        connect.add_connect_routes(app, st)
        tc = TestClient(app, base_url="https://testserver", follow_redirects=False)
        tc.cookies.set(connect.COOKIE, BIND, path="/connect")  # o navegador que abriu o link
        return st, tc

    # as funções de meta recebem client=None no código de produção: injeta o transporte falso
    real = httpx.Client
    monkeypatch.setattr(meta.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(lambda r: env.meta(r))))
    env.meta = m
    env.build = build
    return env


def bot_log(caplog):  # só o log do app: o cliente de teste loga a própria URL
    return "\n".join(r.getMessage() for r in caplog.records if r.name == "bot")


def link(st, tid="t_a", ttl=86400):
    k = links.derive_key(st.settings.app_secret, "connect-link")
    return links.make_connect_token(k, tid, ttl)


BIND = "navegador-de-teste"


def state_for(st, tid="t_a", nonce="n1", ttl=600, bind=BIND):
    bound = f"{nonce}-{connect._tag(bind)}"  # o state leva a marca do navegador, como em /connect/start
    return links.make_oauth_state(links.derive_key(st.settings.app_secret, "oauth-state"), tid, bound, ttl)


def test_disabled_registers_nothing():
    app = FastAPI()
    connect.add_connect_routes(app, SimpleNamespace(settings=settings(connect_enabled=False)))
    assert TestClient(app).get("/connect/start").status_code == 404


def test_happy_path(env, caplog):
    caplog.set_level(logging.DEBUG)
    st, tc = env.build()
    r = tc.get("/connect/start", params={"t": link(st)})
    assert r.status_code == 302
    loc = httpx.URL(r.headers["location"])
    assert loc.host == "www.instagram.com"
    state = loc.params["state"]
    r = tc.get("/connect/callback", params={"code": "COD", "state": state})
    assert r.status_code == 200 and "Conectado" in r.text and "@fulano" in r.text
    assert env.meta.calls == ["code", "long", "profile", "sub"]
    acc = st.db.accounts["t_a"]
    assert acc.ig_id == "1784" and acc.status == "ok" and LONG not in acc.token_enc
    assert vault.decrypt(vault.load_key(KEY_B64), acc.token_enc, vault.aad_for("t_a", "1784")) == LONG
    assert st.registry.dropped == ["t_a"]
    for secret in (SHORT, LONG, "COD", state):
        assert secret not in r.text and secret not in bot_log(caplog)
    for h in ("content-security-policy", "x-frame-options", "x-content-type-options"):
        assert h in r.headers


@pytest.mark.parametrize("t", ["lixo", ""])
def test_bad_link(env, t):
    _st, tc = env.build()
    r = tc.get("/connect/start", params={"t": t})
    assert r.status_code == 400 and "novo link" in r.text and "location" not in r.headers


def test_expired_link_and_paused_tenant(env):
    st, tc = env.build()
    assert tc.get("/connect/start", params={"t": link(st, ttl=-5)}).status_code == 400
    assert tc.get("/connect/start", params={"t": link(st, "t_p")}).status_code == 400
    assert tc.get("/connect/start", params={"t": link(st, "t_zz")}).status_code == 400


def test_tampered_and_expired_state(env):
    st, tc = env.build()
    s = state_for(st)
    assert tc.get("/connect/callback", params={"code": "c", "state": s[:-3] + "AAA"}).status_code == 400
    assert tc.get("/connect/callback", params={"code": "c", "state": state_for(st, ttl=-5)}).status_code == 400
    assert tc.get("/connect/callback", params={"code": "c", "state": "x"}).status_code == 400
    assert tc.get("/connect/callback", params={"state": s}).status_code == 400  # sem code
    assert env.meta.calls == [] and not st.db.accounts


def test_nonce_reuse(env):
    st, tc = env.build()
    s = state_for(st)
    assert tc.get("/connect/callback", params={"code": "c", "state": s}).status_code == 200
    r = tc.get("/connect/callback", params={"code": "c", "state": s})
    assert r.status_code == 400 and "já foi usado" in r.text
    assert len(st.db.accounts) == 1  # o nonce agora é consumido só no fim; o reuso é recusado antes de gravar


def test_user_cancels(env):
    st, tc = env.build()
    r = tc.get("/connect/callback", params={"error": "access_denied", "state": state_for(st)})
    assert r.status_code == 200 and "cancelada" in r.text
    assert env.meta.calls == [] and not st.db.accounts and not st.db.used  # o link continua valendo


def test_personal_account_rejected(env):
    env.meta.account_type = "PERSONAL"
    st, tc = env.build()
    r = tc.get("/connect/callback", params={"code": "c", "state": state_for(st)})
    assert r.status_code == 400 and "profissional" in r.text and "sub" not in env.meta.calls
    assert not st.db.accounts


def test_account_of_another_tenant(env):
    st, tc = env.build()
    st.db.upsert_account("t_b", "1784", "zzdono", "blob", "2030-01-01T00:00:00+00:00")
    r = tc.get("/connect/callback", params={"code": "c", "state": state_for(st)})
    assert r.status_code == 400 and "t_b" not in r.text and "zzdono" not in r.text
    assert "sub" not in env.meta.calls and "t_a" not in st.db.accounts and st.registry.dropped == []


def test_same_tenant_reconnect_ok(env):
    st, tc = env.build()
    st.db.upsert_account("t_a", "1784", "fulano", "velho", "2020-01-01T00:00:00+00:00", "reconnect")
    assert tc.get("/connect/callback", params={"code": "c", "state": state_for(st)}).status_code == 200
    assert st.db.accounts["t_a"].status == "ok" and st.db.accounts["t_a"].token_enc != "velho"


@pytest.mark.parametrize("step", ["code", "long", "profile", "sub"])
def test_meta_failure_each_step(env, step, caplog):
    caplog.set_level(logging.DEBUG)
    env.meta.fail = step
    st, tc = env.build()
    r = tc.get("/connect/callback", params={"code": "COD", "state": state_for(st)})
    assert r.status_code == 400 and "Não deu certo" in r.text
    assert not st.db.accounts and st.registry.dropped == []
    for secret in (SHORT, LONG, "COD"):
        assert secret not in r.text and secret not in bot_log(caplog)
