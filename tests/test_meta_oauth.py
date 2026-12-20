import httpx
import pytest

from app import meta
from app.config import Settings
from app.meta import MetaClient, MetaError

S = Settings("IG", "tok", "segredo", "vt")


class Cfg:
    ig_app_id = "APPID1"
    ig_app_secret = ""
    app_secret = "segredo-app"
    public_base_url = "https://x.example"
    graph_version = "v27.0"


def mk(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_authorize_url():
    u = httpx.URL(meta.authorize_url(Cfg, "ST"))
    q = dict(u.params)
    assert (u.host, u.path) == ("www.instagram.com", "/oauth/authorize")
    assert q["client_id"] == "APPID1" and q["state"] == "ST" and q["response_type"] == "code"
    assert q["redirect_uri"] == "https://x.example/connect/callback"
    assert set(q["scope"].split(",")) == set(meta.SCOPES)


def test_exchange_code_data_array_and_secret_fallback():
    seen = {}

    def h(req):
        seen["body"] = dict(httpx.QueryParams(req.content.decode()))
        return httpx.Response(200, json={"data": [{"access_token": "SHORT", "user_id": 123, "permissions": "x"}]})

    t = meta.exchange_code(Cfg, "CODE", mk(h))
    assert (t.access_token, t.user_id) == ("SHORT", "123")
    assert seen["body"]["client_secret"] == "segredo-app" and seen["body"]["grant_type"] == "authorization_code"


def test_long_lived_and_refresh():
    def h(req):
        assert req.url.host == "graph.instagram.com"
        kind = req.url.params["grant_type"]
        assert kind in ("ig_exchange_token", "ig_refresh_token")
        return httpx.Response(200, json={"access_token": "LONG", "token_type": "bearer", "expires_in": 5183944})

    assert meta.long_lived(Cfg, "S", mk(h)).expires_in == 5183944
    assert meta.refresh_token(Cfg, "L", mk(h)).access_token == "LONG"


def test_profile():
    def h(req):
        assert req.url.path == "/v27.0/me" and req.url.params["fields"] == "user_id,username,account_type"
        return httpx.Response(200, json={"user_id": "17841", "username": "fulano", "account_type": "BUSINESS"})

    assert meta.profile(Cfg, "T", mk(h)) == meta.Profile("17841", "fulano", "BUSINESS")


def test_subscribe_webhooks():
    def h(req):
        assert req.method == "POST" and req.url.path == "/v27.0/17841/subscribed_apps"
        assert req.url.params["subscribed_fields"] == "comments,messages,messaging_postbacks"
        return httpx.Response(200, json={"success": True})

    meta.subscribe_webhooks(Cfg, "17841", "T", client=mk(h))
    with pytest.raises(MetaError):
        meta.subscribe_webhooks(Cfg, "17841", "T", client=mk(lambda r: httpx.Response(200, json={"success": False})))


@pytest.mark.parametrize("call", [
    lambda c: meta.exchange_code(Cfg, "CODE-SECRETO", c),
    lambda c: meta.long_lived(Cfg, "TOKEN-SECRETO", c),
    lambda c: meta.refresh_token(Cfg, "TOKEN-SECRETO", c),
    lambda c: meta.profile(Cfg, "TOKEN-SECRETO", c),
    lambda c: meta.subscribe_webhooks(Cfg, "1", "TOKEN-SECRETO", client=c),
])
def test_errors_never_leak(call):
    # corpo do erro ecoa o segredo; rede quebrada leva a URL na mensagem do httpx
    with pytest.raises(MetaError) as e:
        call(mk(lambda r: httpx.Response(400, json={"error": {"message": "TOKEN-SECRETO CODE-SECRETO", "code": 190}})))
    assert "SECRETO" not in str(e.value) and e.value.code == 190

    def boom(req):
        raise httpx.ConnectError("falhou em " + str(req.url))

    with pytest.raises(MetaError) as e:
        call(mk(boom))
    assert "SECRETO" not in str(e.value) and "http" not in str(e.value) and e.value.code is None

    with pytest.raises(MetaError):
        call(mk(lambda r: httpx.Response(200, text="<html>")))


def test_client_uses_account_token_for_proof():
    seen = {}

    def h(req):
        seen["auth"] = req.headers["authorization"]
        seen["proof"] = req.url.params["appsecret_proof"]
        seen["path"] = req.url.path
        return httpx.Response(200, json={})

    MetaClient(S, mk(h), ig_id="999", token="TCLIENTE").send_text("u", "oi")
    assert seen["auth"] == "Bearer TCLIENTE" and seen["path"].endswith("/999/messages")
    assert seen["proof"] == meta.app_secret_proof("TCLIENTE", "segredo")
    MetaClient(S, mk(h)).send_text("u", "oi")  # sem extras: conta própria
    assert seen["auth"] == "Bearer tok" and seen["path"].endswith("/IG/messages")
