import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Database
from app.main import State, create_app

SECRET = "segredo-teste"
OK = {"origin": "http://testserver"}
MUST = ("strict-transport-security", "x-content-type-options", "x-frame-options", "permissions-policy",
        "cross-origin-opener-policy", "cross-origin-resource-policy", "x-robots-tag", "cache-control", "content-security-policy")


def make(**kw):
    s = Settings("IG", "tok", SECRET, "vt", app_env="dev", **kw)
    app = create_app(State(s, Database(":memory:"), object(), {}))
    return app, TestClient(app, client=("127.0.0.1", 5000), raise_server_exceptions=False)


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_docs_are_closed(path):
    _, c = make()
    r = c.get(path)
    assert r.status_code == 404 and r.json() == {"error": "não encontrado"}


@pytest.mark.parametrize("path", ["/health", "/nada", "/webhook", "/admin/login", "/robots.txt"])
def test_every_response_carries_security_headers(path):
    _, c = make()
    r = c.get(path)
    assert all(h in r.headers for h in MUST), [h for h in MUST if h not in r.headers]
    assert "noindex" in r.headers["x-robots-tag"] and r.headers["x-frame-options"] == "DENY"


def test_errors_are_generic_and_do_not_echo_input():
    app, c = make()

    @app.get("/t/{n}")
    def typed(n: int):
        return {"n": n}

    @app.get("/boom")
    def boom():
        raise RuntimeError("segredo-no-erro")

    r = c.get("/t/valor-secreto")
    assert r.status_code == 400 and r.json() == {"error": "pedido inválido"} and "valor-secreto" not in r.text
    r = c.get("/boom")
    assert r.status_code == 500 and r.json() == {"error": "erro interno"} and "segredo" not in r.text
    assert "x-frame-options" in r.headers
    assert c.get("/webhook").json() == {"error": "negado"}  # sem dizer se foi o token ou a rota
    assert c.post("/health").json() == {"error": "método não permitido"}


def test_robots_blocks_crawlers():
    _, c = make()
    assert "Disallow: /" in c.get("/robots.txt").text


def test_scanner_gets_blocked_but_health_and_webhook_keep_working():
    _, c = make()
    codes = [c.get(f"/wp-admin/{i}").status_code for i in range(30)]
    assert codes[0] == 404 and codes[-1] == 429
    assert c.get("/health").status_code == 200
    assert c.get("/webhook").status_code == 403  # a Meta nunca é barrada pelo limite de IP
    assert c.get("/admin/login").status_code == 429  # mas o IP varredor perde o acesso ao painel


def test_sensitive_routes_are_rate_limited_per_ip():
    _, c = make()
    codes = [c.get("/admin/login", headers={"fly-client-ip": "9.9.9.9"}).status_code for _ in range(62)]
    assert codes[0] == 200 and codes[-1] == 429
    assert c.get("/admin/login", headers={"fly-client-ip": "8.8.8.8"}).status_code == 200  # outro IP segue livre


def test_allowed_hosts():
    _, c = make(allowed_hosts="ok.example")
    assert c.get("/admin/login").status_code == 404  # Host testserver não está na lista
    assert c.get("/health").status_code == 200
    assert c.get("/admin/login", headers={"host": "ok.example"}).status_code == 200
    assert c.get("/admin/login", headers={"host": "ok.example:8000"}).status_code == 200


def test_page_specific_policy_is_not_overwritten():
    _, c = make()
    r = c.get("/admin/login")
    assert r.headers["referrer-policy"] == "same-origin" and "form-action 'self'" in r.headers["content-security-policy"]
