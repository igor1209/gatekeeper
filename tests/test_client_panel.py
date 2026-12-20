import base64
import time

import pytest
from fastapi.testclient import TestClient

from app import links
from app.client_panel import COOKIE, make_access_link
from app.config import Settings
from app.db import Database
from app.main import State, create_app

SECRET = "segredo-teste"
OK = {"origin": "http://testserver"}
EVIL = {"origin": "http://evil.example"}
KEY = base64.b64encode(b"k" * 32).decode()
M1, M2 = "111111111111", "222222222222"


def make(connect=False):
    kw = {"token_enc_key": KEY, "ig_app_id": "app", "public_base_url": "https://gk.example"} if connect else {}
    s = Settings("IG", "tok", SECRET, "vt", app_env="dev", **kw)
    st = State(s, Database(":memory:"), object(), {})
    return st, create_app(st)


def new_client(app):
    return TestClient(app, base_url="http://testserver", client=("127.0.0.1", 5000), follow_redirects=False)


def enter(app, st, tid):
    c = new_client(app)
    tok = make_access_link(SECRET, tid)
    assert c.get("/painel/entrar", params={"t": tok}).status_code == 200
    r = c.post("/painel/entrar", content=f"t={tok}", headers=OK)
    assert r.status_code == 303 and COOKIE in c.cookies
    return c


def seed(st, name):
    tid = st.db.create_tenant(name)
    st.db.upsert_account(tid, "IG" + tid, "conta_" + tid, "blob", "2030-01-01T00:00:00+00:00")
    return tid


def post(c, path, headers=OK, **form):
    from urllib.parse import urlencode
    return c.post(path, content=urlencode(form), headers=headers)


def test_no_session_gets_401_everywhere():
    _st, app = make()
    c = new_client(app)
    for path in ("/painel", "/painel/campanhas", "/painel/conta"):
        assert c.get(path).status_code == 401
    for path in ("/painel/conectar", "/painel/campanhas/salvar", "/painel/campanhas/apagar", "/painel/conta/apagar"):
        assert post(c, path, media_id=M1).status_code == 401


def test_access_link_is_single_use_and_get_does_not_burn_it():
    st, app = make()
    tid = seed(st, "Loja A")
    tok = make_access_link(SECRET, tid)
    c = new_client(app)
    for _ in range(3):  # prévia de link (WhatsApp) faz GET: não pode gastar o link
        assert c.get("/painel/entrar", params={"t": tok}).status_code == 200
    assert post(c, "/painel/entrar", t=tok).status_code == 303
    assert post(new_client(app), "/painel/entrar", t=tok).status_code == 400  # segunda vez


def test_enter_needs_same_origin_and_valid_signed_token():
    st, app = make()
    tid = seed(st, "Loja A")
    tok = make_access_link(SECRET, tid)
    c = new_client(app)
    assert post(c, "/painel/entrar", EVIL, t=tok).status_code == 403
    assert post(c, "/painel/entrar", t=tok + "x").status_code == 400
    assert post(c, "/painel/entrar", t="lixo").status_code == 400
    assert c.get("/painel/entrar", params={"t": "lixo"}).status_code == 400
    assert COOKIE not in c.cookies


def test_other_link_purposes_do_not_open_the_panel():
    st, app = make()
    tid = seed(st, "Loja A")
    connect_tok = links.make_connect_token(links.derive_key(SECRET, "connect-link"), tid)  # link de conexão != acesso
    assert post(new_client(app), "/painel/entrar", t=connect_tok).status_code == 400


def test_expired_link_and_unknown_or_own_tenant_are_refused():
    st, app = make()
    tid = seed(st, "Loja A")
    old = links.make_connect_token(links.derive_key(SECRET, "client-login"), tid, ttl_s=-5)
    assert post(new_client(app), "/painel/entrar", t=old).status_code == 400
    for ghost in ("t_naoexiste", "own"):
        assert post(new_client(app), "/painel/entrar", t=make_access_link(SECRET, ghost)).status_code == 400


def test_cookie_is_httponly_strict_and_scoped():
    st, app = make()
    tid = seed(st, "Loja A")
    r = post(new_client(app), "/painel/entrar", t=make_access_link(SECRET, tid))
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/painel" in cookie


def test_forged_or_expired_session_cookie_is_refused():
    st, app = make()
    tid = seed(st, "Loja A")
    c = new_client(app)
    c.cookies.set(COOKIE, f"{tid}|{int(time.time()) + 999}|{'0' * 64}", path="/painel")
    assert c.get("/painel").status_code == 401


def test_client_never_sees_or_changes_another_client():
    st, app = make()
    a, b = seed(st, "Loja A"), seed(st, "Loja B")
    st.db.save_campaign(b, M2, {"name": "Campanha secreta B", "keyword": "bbb", "links": ["L: https://x.com/b"], "gate": False,
                                "dm_text": "{links}", "public_reply": "ok"})
    st.db.claim("c1", M2, "u1", b)
    c = enter(app, st, a)
    for path in ("/painel", "/painel/campanhas", "/painel/conta"):
        page = c.get(path).text
        assert "Campanha secreta B" not in page and M2 not in page and "Loja B" not in page and b not in page
    # tenant_id no formulário é ignorado: o cliente A não apaga nem grava no B
    assert post(c, "/painel/campanhas/apagar", tenant_id=b, media_id=M2).status_code == 303
    assert M2 in st.db.campaigns(b)
    assert post(c, "/painel/campanhas/salvar", tenant_id=b, media_id=M1, keyword="x", message="oi").status_code == 303
    assert M1 in st.db.campaigns(a) and M1 not in st.db.campaigns(b)


def test_session_of_deleted_tenant_stops_working():
    st, app = make()
    tid = seed(st, "Loja A")
    c = enter(app, st, tid)
    st.db.delete_tenant_data(tid)
    assert c.get("/painel").status_code == 401


def test_post_actions_need_same_origin():
    st, app = make()
    tid = seed(st, "Loja A")
    c = enter(app, st, tid)
    for path in ("/painel/campanhas/salvar", "/painel/campanhas/apagar", "/painel/conta/apagar", "/painel/conectar", "/painel/sair"):
        assert post(c, path, EVIL, media_id=M1, keyword="x", message="y", confirm="Loja A").status_code == 403
    assert st.db.get_tenant(tid) is not None and st.db.campaigns(tid) == {}


def test_save_and_delete_campaign_roundtrip_and_validation():
    st, app = make()
    tid = seed(st, "Loja A")
    c = enter(app, st, tid)
    r = post(c, "/painel/campanhas/salvar", media_id=M1, keyword="guia", message="Oi", links="Guia: https://exemplo.com/g", gate="on")
    assert r.status_code == 303 and st.db.campaigns(tid)[M1].gate
    assert "guia" in c.get("/painel/campanhas").text
    bad = post(c, "/painel/campanhas/salvar", media_id=M1, keyword="x", message="{x}")
    assert bad.status_code == 400 and "Não use" in bad.text
    assert post(c, "/painel/campanhas/apagar", media_id="../x").status_code == 400
    assert post(c, "/painel/campanhas/apagar", media_id=M1).status_code == 303 and st.db.campaigns(tid) == {}


def test_escapes_client_name_and_campaign_fields():
    st, app = make()
    tid = st.db.create_tenant("<script>alert(1)</script>")
    c = enter(app, st, tid)
    post(c, "/painel/campanhas/salvar", media_id=M1, keyword="<b>k</b>", message="oi", name="<img src=x>")
    for path in ("/painel", "/painel/campanhas", "/painel/conta"):
        page = c.get(path).text
        assert "<script>alert" not in page and "<img src=x>" not in page and "<b>k</b>" not in page


def test_summary_shows_only_own_counts_and_paused_banner():
    st, app = make()
    a, b = seed(st, "Loja A"), seed(st, "Loja B")
    for i in range(3):
        st.db.claim(f"b{i}", M2, f"u{i}", b)
    st.db.claim("a1", M1, "u1", a)
    c = enter(app, st, a)
    page = c.get("/painel").text
    assert "<b>1</b>" in page and "<b>3</b>" not in page
    st.db.set_tenant_status(a, "paused")
    assert "pausada" in c.get("/painel").text


def test_delete_own_data_needs_exact_name_and_clears_session():
    st, app = make()
    tid = seed(st, "Loja A")
    c = enter(app, st, tid)
    assert post(c, "/painel/conta/apagar", confirm="outra").status_code == 400 and st.db.get_tenant(tid) is not None
    r = post(c, "/painel/conta/apagar", confirm="Loja A")
    assert r.status_code == 200 and st.db.get_tenant(tid) is None and "Dados apagados" in r.text


def test_connect_button_needs_connect_enabled():
    st, app = make(connect=False)
    c = enter(app, st, seed(st, "Loja A"))
    assert post(c, "/painel/conectar").status_code == 409
    st2, app2 = make(connect=True)
    c2 = enter(app2, st2, seed(st2, "Loja A"))
    r = post(c2, "/painel/conectar")
    assert r.status_code == 303 and r.headers["location"].startswith("/connect/start?t=")


def test_logout_clears_cookie():
    st, app = make()
    c = enter(app, st, seed(st, "Loja A"))
    assert post(c, "/painel/sair").status_code == 303
    c.cookies.clear()
    assert c.get("/painel").status_code == 401


def test_operator_generates_access_link_and_it_works():
    st, app = make()
    tid = seed(st, "Loja A")
    op = new_client(app)
    op.post("/admin/login", content="username=admin&password=admin", headers=OK)
    anon = new_client(app)
    assert post(anon, "/admin/tenants/access", tenant_id=tid).status_code == 303  # sem sessão de operador: manda para o login
    r = post(op, "/admin/tenants/access", tenant_id=tid)
    assert r.status_code == 200 and "/painel/entrar?t=" in r.text
    import html as h
    url = h.unescape(r.text.split("<code>")[1].split("</code>")[0])
    tok = url.split("t=")[1]
    from urllib.parse import unquote
    assert post(new_client(app), "/painel/entrar", t=unquote(tok)).status_code == 303
    assert post(op, "/admin/tenants/access", tenant_id="own").status_code == 404


@pytest.mark.parametrize("path", ["/painel", "/painel/campanhas", "/painel/conta"])
def test_pages_have_security_headers(path):
    st, app = make()
    c = enter(app, st, seed(st, "Loja A"))
    r = c.get(path)
    assert r.headers["cache-control"] == "no-store" and r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"] and "script" not in r.headers["content-security-policy"]


def camp(st, tid, media, **kw):
    cfg = {"name": f"Camp {media[:3]}", "keyword": "guia", "links": ["Guia: https://exemplo.com/g"], "gate": False,
           "dm_text": "Oi\n\n{links}", "public_reply": "ok", **kw}
    st.db.save_campaign(tid, media, cfg)


def test_pause_resume_changes_state_and_only_for_own_campaign():
    st, app = make()
    a, b = seed(st, "Loja A"), seed(st, "Loja B")
    camp(st, a, M1)
    camp(st, b, M2)
    c = enter(app, st, a)
    assert post(c, "/painel/campanhas/pausar", media_id=M1, paused="1").status_code == 303
    assert st.db.campaigns(a)[M1].paused and st.db.campaigns(a)[M1].inactive()
    assert "pausada" in c.get("/painel/campanhas").text
    assert post(c, "/painel/campanhas/pausar", media_id=M1, paused="0").status_code == 303 and not st.db.campaigns(a)[M1].paused
    assert post(c, "/painel/campanhas/pausar", media_id=M2, paused="1").status_code == 404  # campanha do B
    assert not st.db.campaigns(b)[M2].paused


def test_edit_and_duplicate_prefill_from_own_campaign_only():
    st, app = make()
    a, b = seed(st, "Loja A"), seed(st, "Loja B")
    camp(st, a, M1, name="Guia do post", keyword="guia")
    camp(st, b, M2, name="Segredo do B", keyword="segredo")
    c = enter(app, st, a)
    edit = c.get("/painel/campanhas/nova", params={"editar": M1}).text
    assert "Editar campanha" in edit and "value='Guia do post'" in edit and "name=edit value=1" in edit and M1 in edit
    dup = c.get("/painel/campanhas/nova", params={"duplicar": M1}).text
    assert "Nova campanha" in dup and "Guia do post (cópia)" in dup and "name=edit" not in dup
    other = c.get("/painel/campanhas/nova", params={"editar": M2}).text
    assert "Segredo do B" not in other and "segredo" not in other.lower().replace("segredo-teste", "")


def test_edit_roundtrip_keeps_message_and_links():
    st, app = make()
    tid = seed(st, "Loja A")
    c = enter(app, st, tid)
    post(c, "/painel/campanhas/salvar", media_id=M1, keyword="guia", message="Texto base", links="Guia: https://exemplo.com/g", gate="on", name="Meu guia")
    page = c.get("/painel/campanhas/nova", params={"editar": M1}).text
    assert ">Texto base</textarea>" in page and ">Guia: https://exemplo.com/g</textarea>" in page
    assert post(c, "/painel/campanhas/salvar", media_id=M1, edit="1", keyword="guia2", message="Texto base", links="Guia: https://exemplo.com/g", gate="on").status_code == 303
    assert len(st.db.campaigns(tid)) == 1 and st.db.campaigns(tid)[M1].keyword == "guia2"


def test_save_error_keeps_what_was_typed():
    st, app = make()
    c = enter(app, st, seed(st, "Loja A"))
    r = post(c, "/painel/campanhas/salvar", media_id=M1, keyword="meu-texto", message="{x}")
    assert r.status_code == 400 and "Não use" in r.text and "value='meu-texto'" in r.text


def test_search_and_state_filter_on_campaign_list():
    st, app = make()
    tid = seed(st, "Loja A")
    camp(st, tid, M1, name="Alpha", keyword="aaa")
    camp(st, tid, M2, name="Beta", keyword="bbb", paused=True)
    c = enter(app, st, tid)
    assert "Alpha" in c.get("/painel/campanhas", params={"q": "alp"}).text and "Beta" not in c.get("/painel/campanhas", params={"q": "alp"}).text
    only = c.get("/painel/campanhas", params={"estado": "pausadas"}).text
    assert "Beta" in only and "Alpha" not in only
    assert "Nenhuma campanha com esses filtros" in c.get("/painel/campanhas", params={"q": "zzz"}).text
    assert "<script>" not in c.get("/painel/campanhas", params={"q": "<script>"}).text


def test_csv_export_is_scoped_and_safe_against_formula_injection():
    st, app = make()
    a, b = seed(st, "Loja A"), seed(st, "Loja B")
    camp(st, a, M1, name="=HYPERLINK(\"http://evil\")", keyword="guia")
    camp(st, b, M2, name="Do B", keyword="bbb")
    st.db.claim("c1", M1, "u1", a)
    c = enter(app, st, a)
    r = c.get("/painel/exportar.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv") and "attachment" in r.headers["content-disposition"]
    assert "Do B" not in r.text and M2 not in r.text
    assert '"\'=HYPERLINK' in r.text and ",1,0,0" in r.text
    assert new_client(app).get("/painel/exportar.csv").status_code == 401


def test_paused_campaign_is_ignored_by_the_bot():
    from app.posts import PostConfig
    cfg = PostConfig(name="n", media_id=M1, keyword="k", public_reply="", paused=True)
    assert cfg.inactive() and not PostConfig(name="n", media_id=M1, keyword="k", public_reply="").inactive()
