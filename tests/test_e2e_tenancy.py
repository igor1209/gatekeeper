"""Ponta a ponta com os módulos reais (cofre, links, banco, Registry, rotas /connect, webhook).
Só a rede da Meta é falsa."""
import base64
import hashlib
import hmac
import json
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app import links, meta, vault
from app.config import Settings
from app.db import Database
from app.main import State, create_app
from app.tenancy import Registry

SECRET = "segredo-teste"
KEY = base64.b64encode(b"k" * 32).decode()


class FakeMeta:
    def __init__(self, token):
        self.token, self.dms, self.replies = token, [], []

    def private_reply(self, cid, text):
        self.dms.append(cid)

    def reply_to_comment(self, cid, text):
        self.replies.append(cid)

    def media_timestamp(self, media_id):
        return "2020-01-01T00:00:00+00:00"


@pytest.fixture
def env(monkeypatch):
    s = Settings("IGOWN", "own-token", SECRET, "vt", ig_app_id="app", public_base_url="https://gk.example",
                 token_enc_key=KEY, app_env="production")
    st = State(s, Database(":memory:", "pii"), FakeMeta("own-token"), {})
    made: dict[str, FakeMeta] = {}
    st.registry = Registry(st, meta_factory=lambda settings, ig, tok: made.setdefault(tok, FakeMeta(tok)))
    who = {}  # o que a "Meta" devolve em cada conexão
    monkeypatch.setattr(meta, "exchange_code", lambda s, code, client=None: meta.Token("CURTO", 3600, who["ig"]))
    monkeypatch.setattr(meta, "long_lived", lambda s, t, client=None: meta.Token(who["token"], 5184000))
    monkeypatch.setattr(meta, "profile", lambda s, t, client=None: meta.Profile(who["ig"], who["user"], "BUSINESS"))
    monkeypatch.setattr(meta, "subscribe_webhooks", lambda s, ig, t, fields=(), client=None: None)
    return st, TestClient(create_app(st), base_url="https://testserver", follow_redirects=False), made, who


def connect(st, c, who, tid, ig, user, token):
    who.update(ig=ig, user=user, token=token)
    link = links.make_connect_token(links.derive_key(SECRET, "connect-link"), tid)
    loc = c.get("/connect/start", params={"t": link}).headers["location"]
    assert urlparse(loc).netloc == "www.instagram.com"
    state = parse_qs(urlparse(loc).query)["state"][0]
    return c.get("/connect/callback", params={"code": "C", "state": state}), state


def comment(c, ig, media, cid):
    body = {"object": "instagram", "entry": [{"id": ig, "changes": [{"field": "comments", "value": {
        "id": cid, "text": "quero o guia", "from": {"id": "U1", "username": "fulano"}, "media": {"id": media}}}]}]}
    raw = json.dumps(body).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return c.post("/webhook", content=raw, headers={"X-Hub-Signature-256": sig})


def campaign(st, tid, media):
    st.db.save_campaign(tid, media, {"name": "c", "keyword": "guia", "public_reply": "ok",
                                     "links": ["a: https://a.example/x"], "dm_text": "Oi\n{links}"})


def test_connect_then_route_by_ig_id_and_isolate(env):
    st, c, made, who = env
    a, b = st.db.create_tenant("A"), st.db.create_tenant("B")
    campaign(st, a, "MEDIA_A")
    campaign(st, b, "MEDIA_B")

    r, _ = connect(st, c, who, a, "IGA", "conta_a", "TOK-A")
    assert r.status_code == 200 and "TOK-A" not in r.text
    r, _ = connect(st, c, who, b, "IGB", "conta_b", "TOK-B")
    assert r.status_code == 200

    acc = st.db.get_account(a)  # token cifrado, preso ao cliente e à conta
    assert "TOK-A" not in acc.token_enc
    assert vault.decrypt(vault.load_key(KEY), acc.token_enc, vault.aad_for(a, "IGA")) == "TOK-A"
    with pytest.raises(vault.VaultError):
        vault.decrypt(vault.load_key(KEY), acc.token_enc, vault.aad_for(b, "IGA"))

    assert comment(c, "IGA", "MEDIA_A", "cA1").status_code == 200
    assert made["TOK-A"].dms == ["cA1"] and "TOK-B" not in made and made.get("TOK-A").replies == ["cA1"]

    comment(c, "IGB", "MEDIA_A", "cB1")  # B comentando em post de A: B não tem essa campanha
    comment(c, "IGX", "MEDIA_A", "cX1")  # conta desconhecida
    assert made["TOK-A"].dms == ["cA1"] and not made["TOK-B"].dms and st.meta.dms == []

    comment(c, "IGB", "MEDIA_B", "cB2")
    assert made["TOK-B"].dms == ["cB2"] and made["TOK-A"].dms == ["cA1"]


def test_cannot_hijack_account_or_reuse_state(env):
    st, c, _made, who = env
    a, b = st.db.create_tenant("A"), st.db.create_tenant("B")
    r, state = connect(st, c, who, a, "IGA", "conta_a", "TOK-A")
    assert r.status_code == 200
    again = c.get("/connect/callback", params={"code": "C", "state": state})  # state de uso único
    assert again.status_code != 200
    r, _ = connect(st, c, who, b, "IGA", "outra", "TOK-ROUBADO")  # ig_id que já é de A
    assert r.status_code != 200 and st.db.get_account(b) is None
    assert vault.decrypt(vault.load_key(KEY), st.db.get_account(a).token_enc, vault.aad_for(a, "IGA")) == "TOK-A"


def test_paused_tenant_is_not_served(env):
    st, c, made, who = env
    a = st.db.create_tenant("A")
    campaign(st, a, "MEDIA_A")
    connect(st, c, who, a, "IGA", "conta_a", "TOK-A")
    st.db.set_tenant_status(a, "paused")
    st.registry.invalidate(a)
    comment(c, "IGA", "MEDIA_A", "cA1")
    assert not made.get("TOK-A") or made["TOK-A"].dms == []


def test_oauth_state_is_bound_to_the_browser(env):
    """Login CSRF: o state de quem abriu o link não vale em outro navegador."""
    st, c, _made, who = env
    a = st.db.create_tenant("A")
    who.update(ig="IGA", user="conta_a", token="TOK-A")
    link = links.make_connect_token(links.derive_key(SECRET, "connect-link"), a)
    loc = c.get("/connect/start", params={"t": link}).headers["location"]
    state = parse_qs(urlparse(loc).query)["state"][0]
    other = TestClient(c.app, base_url="https://testserver", follow_redirects=False)  # navegador da vítima, sem o cookie
    r = other.get("/connect/callback", params={"code": "C", "state": state})
    assert r.status_code == 400 and st.db.get_account(a) is None
    assert c.get("/connect/callback", params={"code": "C", "state": state}).status_code == 200  # o dono do link ainda conecta


def test_meta_failure_does_not_burn_the_link(env, monkeypatch):
    st, c, _made, who = env
    a = st.db.create_tenant("A")
    who.update(ig="IGA", user="conta_a", token="TOK-A")
    link = links.make_connect_token(links.derive_key(SECRET, "connect-link"), a)
    loc = c.get("/connect/start", params={"t": link}).headers["location"]
    state = parse_qs(urlparse(loc).query)["state"][0]
    good = meta.exchange_code

    def boom(s, code, client=None):
        raise meta.MetaError("rede")
    monkeypatch.setattr(meta, "exchange_code", boom)
    assert c.get("/connect/callback", params={"code": "C", "state": state}).status_code == 400
    monkeypatch.setattr(meta, "exchange_code", good)
    assert c.get("/connect/callback", params={"code": "C", "state": state}).status_code == 200
