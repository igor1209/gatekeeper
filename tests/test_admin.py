import time

import pytest
from fastapi.testclient import TestClient

from app.admin import COOKIE, _sign, hash_password, verify_password
from app.config import Settings
from app.db import Database
from app.main import State, create_app

SECRET = "segredo-teste"
GOOD = "uma-senha-bem-longa-123"
OK = {"origin": "http://testserver"}


def client(env="dev", user="", pw_hash="", host="127.0.0.1", base="http://testserver"):
    s = Settings("IG", "tok", SECRET, "vt", app_env=env, admin_user=user, admin_password_hash=pw_hash)
    st = State(s, Database(":memory:"), object(), {})
    return TestClient(create_app(st), base_url=base, client=(host, 5000), follow_redirects=False), st


def login(c, u="admin", p="admin", headers=OK):
    return c.post("/admin/login", content=f"username={u}&password={p}", headers=headers)


def test_hash_roundtrip_and_garbage():
    h = hash_password(GOOD)
    assert verify_password(GOOD, h) and not verify_password("outra", h)
    assert not verify_password(GOOD, "lixo") and not verify_password(GOOD, "a$b$c$d$e$f")


def test_dev_default_login_and_panel():
    c, _ = client()
    assert c.get("/admin").status_code == 303  # sem sessão
    r = login(c)
    assert r.status_code == 303 and "HttpOnly" in r.headers["set-cookie"] and "samesite=strict" in r.headers["set-cookie"].lower()
    page = c.get("/admin")
    assert page.status_code == 200 and "Operador" in page.text and page.headers["cache-control"] == "no-store"
    assert c.post("/admin/logout", headers=OK).status_code == 303


def test_dev_default_refuses_non_local_client():
    c, _ = client(host="10.0.0.9")
    assert login(c).status_code == 403


def test_wrong_credentials_and_rate_limit():
    c, _ = client()
    assert login(c, "admin", "errada").status_code == 401
    assert login(c, "outro", "admin").status_code == 401
    for _ in range(3):
        assert login(c, "admin", "errada").status_code == 401
    assert login(c).status_code == 429  # 5 falhas: nem a senha certa passa
    assert COOKIE not in c.cookies


def test_cross_origin_post_refused():
    c, _ = client()
    assert login(c, headers={"origin": "http://evil.example"}).status_code == 403
    assert login(c, headers={}).status_code == 403
    assert login(c, headers={"origin": "null"}).status_code == 403
    assert login(c, headers={"origin": "http://evil.example", "sec-fetch-site": "cross-site"}).status_code == 403
    assert login(c, headers={"origin": "null", "sec-fetch-site": "same-origin"}).status_code == 303


def test_production_without_credentials_has_no_admin():
    c, _ = client(env="production")
    assert c.get("/admin").status_code == 404 and c.get("/admin/login").status_code == 404


def test_production_refuses_weak_hash():
    with pytest.raises(RuntimeError):
        client(env="production", user="op", pw_hash=hash_password("admin"))


def test_production_strong_login_cookie_is_secure():
    c, _ = client(env="production", user="op", pw_hash=hash_password(GOOD), host="203.0.113.7", base="https://testserver")
    https = {"origin": "https://testserver"}  # cookie Secure só viaja por https
    assert login(c, "admin", "admin", https).status_code == 401  # admin/admin não vale em produção
    r = login(c, "op", GOOD, https)
    assert r.status_code == 303 and "secure" in r.headers["set-cookie"].lower()
    assert c.get("/admin").status_code == 200


def test_tampered_and_expired_cookie_rejected():
    c, _ = client()
    c.cookies.set(COOKIE, "admin|9999999999|assinatura-falsa", path="/admin")
    assert c.get("/admin").status_code == 303
    import hashlib
    import hmac
    key = hmac.new(SECRET.encode(), b"admin-session", hashlib.sha256).digest()
    c.cookies.set(COOKIE, _sign(key, "admin", int(time.time()) - 5), path="/admin")
    assert c.get("/admin").status_code == 303


def test_panel_escapes_post_id_and_counts():
    c, st = client()
    st.db.claim("c1", "<script>x</script>", "u1")
    login(c)
    page = c.get("/admin").text
    assert "&lt;script&gt;" in page and "<script>x" not in page


# Gestão de clientes (multi-cliente)

def tclient(**kw):
    s = Settings("IG", "tok", SECRET, "vt", app_env="dev", **kw)
    st = State(s, Database(":memory:"), object(), {})
    c = TestClient(create_app(st), base_url="http://testserver", client=("127.0.0.1", 5000), follow_redirects=False)
    login(c)
    return c, st


def post(c, path, headers=OK, **form):
    from urllib.parse import urlencode
    return c.post(path, content=urlencode(form), headers=headers)


ACTIONS = ["/admin/tenants", "/admin/tenants/link", "/admin/tenants/pause", "/admin/tenants/resume", "/admin/tenants/delete"]


@pytest.mark.parametrize("path", ACTIONS)
def test_tenant_actions_need_session_and_same_origin(path):
    c, st = tclient()
    tid = st.db.create_tenant("Loja")
    anon = TestClient(c.app, base_url="http://testserver", client=("127.0.0.1", 5000), follow_redirects=False)
    assert post(anon, path, name="x", tenant_id=tid).status_code == 303
    assert post(c, path, {"origin": "http://evil.example"}, name="x", tenant_id=tid, confirm="Loja").status_code == 403
    assert st.db.get_tenant(tid) is not None and [t.name for t in st.db.list_tenants()].count("x") == 0


def test_create_tenant_validates_and_escapes_name():
    c, st = tclient()
    assert post(c, "/admin/tenants", name="   ").status_code == 400
    assert post(c, "/admin/tenants", name="x" * 61).status_code == 400
    assert post(c, "/admin/tenants", name="<script>alert(1)</script>").status_code == 303
    page = c.get("/admin/clientes").text
    assert "&lt;script&gt;alert(1)" in page and "<script>alert" not in page
    assert any(t.name.startswith("<script>") for t in st.db.list_tenants())


def test_panel_shows_connection_state_and_counts():
    c, st = tclient()
    a, b = st.db.create_tenant("Sem conta"), st.db.create_tenant("Conectado")
    st.db.upsert_account(b, "IGB", "loja_b", "blob", "2999-01-01T00:00:00+00:00")
    st.db.claim("c1", "MX", "u1", b)
    page = c.get("/admin/clientes").text
    assert "Sem conta conectada" in page and "Conectado" in page and "@loja_b" in page and "<td class=num>1</td>" in page
    st.db.set_account_status(b, "reconnect")
    assert "Precisa reconectar" in c.get("/admin/clientes").text
    assert a in page


def test_unknown_or_own_tenant_is_not_actionable():
    c, st = tclient()
    for path in ACTIONS[1:]:
        for tid in ("t_naoexiste", "own", ""):
            assert post(c, path, tenant_id=tid, confirm="own").status_code == 404
    assert st.db.get_tenant("own") is not None


def test_pause_and_resume():
    c, st = tclient()
    tid = st.db.create_tenant("Loja")
    assert post(c, "/admin/tenants/pause", tenant_id=tid).status_code == 303
    assert st.db.get_tenant(tid).status == "paused" and "Reativar" in c.get("/admin/clientes").text
    post(c, "/admin/tenants/resume", tenant_id=tid)
    assert st.db.get_tenant(tid).status == "active"


def test_link_explains_config_when_disabled():
    c, st = tclient()
    tid = st.db.create_tenant("Loja")
    r = post(c, "/admin/tenants/link", tenant_id=tid)
    assert r.status_code == 409 and "PUBLIC_BASE_URL" in r.text and "/connect/start" not in r.text


def test_link_is_valid_for_24h_and_not_logged(caplog):
    from urllib.parse import parse_qs, urlparse

    from app import links
    c, st = tclient(token_enc_key="a2tra2tra2tra2tra2tra2tra2tra2tra2tra2tra2s=", ig_app_id="app", public_base_url="https://gk.example/")
    tid = st.db.create_tenant("Loja")
    with caplog.at_level("DEBUG"):
        r = post(c, "/admin/tenants/link", tenant_id=tid)
    assert r.status_code == 200 and "https://gk.example/connect/start?t=" in r.text
    import html as h
    url = h.unescape(r.text.split("<code>")[1].split("</code>")[0])
    token = parse_qs(urlparse(url).query)["t"][0]
    assert links.read_connect_token(links.derive_key(SECRET, "connect-link"), token)[0] == tid
    assert token not in caplog.text
    exp = links.make_connect_token(links.derive_key(SECRET, "connect-link"), tid, ttl_s=-1)
    assert links.read_connect_token(links.derive_key(SECRET, "connect-link"), exp) is None


def test_delete_needs_exact_name_confirmation():
    c, st = tclient()
    tid, other = st.db.create_tenant("Loja"), st.db.create_tenant("Outra")
    st.db.claim("c1", "MX", "u1", tid)
    for bad in ("", "loja", "Loja ", "Outra"):
        assert post(c, "/admin/tenants/delete", tenant_id=tid, confirm=bad).status_code == 400
    assert st.db.get_tenant(tid) is not None and st.db.stats(tid)
    assert post(c, "/admin/tenants/delete", tenant_id=tid, confirm="Loja").status_code == 303
    assert st.db.get_tenant(tid) is None and st.db.get_tenant(other) is not None


def test_login_body_limit_also_for_chunked_and_bad_length():
    c, _ = client()
    big = (b"x" * 3000 for _ in range(3))  # sem Content-Length: corpo chunked de 9 KB
    assert c.post("/admin/login", content=big, headers=OK).status_code == 413
    assert c.post("/admin/login", content=b"a=b", headers={**OK, "content-length": "abc"}).status_code == 413
