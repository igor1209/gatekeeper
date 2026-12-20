import base64

import pytest
from fastapi.testclient import TestClient

from app import vault
from app.config import Settings
from app.db import Database
from app.main import State, create_app
from app.posts import PostConfig, check_texts
from app.tenancy import Registry

SECRET = "segredo-teste"
OK = {"origin": "http://testserver"}
KEY = base64.b64encode(b"k" * 32).decode()
MEDIA = "123456789012"


def setup(connect=False, posts=None):
    kw = {"token_enc_key": KEY, "ig_app_id": "app", "public_base_url": "https://gk.example"} if connect else {}
    s = Settings("IG", "tok", SECRET, "vt", app_env="dev", **kw)
    st = State(s, Database(":memory:"), object(), {})
    if posts is not None:
        class Fake:
            def list_media(self, limit=12):
                return posts
        st.registry = Registry(st, meta_factory=lambda *_: Fake())
    c = TestClient(create_app(st), client=("127.0.0.1", 5000), follow_redirects=False)
    c.post("/admin/login", content="username=admin&password=admin", headers=OK)
    tid = st.db.create_tenant("Cliente A")
    st.db.upsert_account(tid, "IGA", "conta_a", "blob", "2030-01-01T00:00:00+00:00")
    return st, c, tid


def save(c, tid, **kw):
    form = {"tenant_id": tid, "media_id": MEDIA, "keyword": "guia", "message": "Aqui vai o guia",
            "links": "Guia: https://exemplo.com/g", **kw}
    return c.post("/admin/campaigns/save", content="&".join(f"{k}={v}" for k, v in form.items()), headers=OK)


def test_save_with_gate_builds_campaign_for_that_tenant_only():
    st, c, tid = setup()
    other = st.db.create_tenant("Cliente B")
    r = save(c, tid, gate="on", name="Guia+do+post")
    assert r.status_code == 303
    cfg = st.db.campaigns(tid)[MEDIA]
    assert cfg.gate and cfg.account == "conta_a" and cfg.keyword == "guia" and cfg.name == "Guia do post"
    assert "https://exemplo.com/g" in cfg.links_message() and cfg.public_reply.startswith("Te mandei")
    assert st.db.campaigns(other) == {}  # isolamento: a campanha é só deste cliente


def test_save_without_gate_uses_dm_text():
    st, c, tid = setup()
    assert save(c, tid).status_code == 303
    cfg = st.db.campaigns(tid)[MEDIA]
    assert not cfg.gate and "https://exemplo.com/g" in cfg.render_dm() and "Aqui vai o guia" in cfg.render_dm()


@pytest.mark.parametrize("kw,err", [
    ({"message": "oi+{x}"}, "Não use"),
    ({"message": "oi+{x}", "gate": "on"}, "Não use"),
    ({"links": "Guia: http://exemplo.com/g"}, "link não permitido"),
    ({"keyword": ""}, "palavra-chave"),
    ({"media_id": "abc"}, "post inválido"),
    ({"message": "", "links": ""}, "mensagem"),
    ({"message": "a" * 5000, "gate": "on"}, "passa de"),
    ({"links": "%0A".join(f"T{i}: https://e.com/{i}" for i in range(11))}, "No máximo 10"),
])
def test_invalid_campaigns_are_refused_with_a_message(kw, err):
    st, c, tid = setup()
    r = save(c, tid, **kw)
    assert r.status_code == 400 and err in r.text and st.db.campaigns(tid) == {}


def test_gate_needs_a_connected_account():
    st, c, _tid = setup()
    bare = st.db.create_tenant("Sem conta")
    r = save(c, bare, gate="on")
    assert r.status_code == 400 and "conecte o Instagram" in r.text


def test_routes_need_login_origin_and_a_real_tenant():
    st, c, tid = setup()
    anon = TestClient(c.app, client=("127.0.0.1", 5000), follow_redirects=False)
    assert anon.post("/admin/campaigns/save", content=f"tenant_id={tid}", headers=OK).status_code == 303
    assert anon.get(f"/admin/clientes/{tid}").status_code == 303
    assert c.post("/admin/campaigns/save", content=f"tenant_id={tid}", headers={"origin": "http://evil.example"}).status_code == 403
    for bad in ("nao-existe", "x" * 80, "a/b"):
        assert save(c, bad).status_code == 400
        assert c.get(f"/admin/clientes/{bad}").status_code == 404
    assert st.db.campaigns(tid) == {}


def test_delete_campaign():
    st, c, tid = setup()
    save(c, tid)
    assert MEDIA in st.db.campaigns(tid)
    r = c.post("/admin/campaigns/delete", content=f"tenant_id={tid}&media_id={MEDIA}", headers=OK)
    assert r.status_code == 303 and st.db.campaigns(tid) == {}
    assert c.post("/admin/campaigns/delete", content=f"tenant_id={tid}&media_id=../x", headers=OK).status_code == 400


def test_page_lists_posts_from_the_instagram_account_and_escapes_them():
    posts = [{"id": MEDIA, "caption": "<script>alert(1)</script>", "timestamp": "2026-12-20", "type": "IMAGE"}]
    st, c, tid = setup(connect=True, posts=posts)
    st.db.upsert_account(tid, "IGA", "conta_a", vault.encrypt(vault.load_key(KEY), "TOK", vault.aad_for(tid, "IGA")),
                         "2030-01-01T00:00:00+00:00")
    page = c.get(f"/admin/clientes/{tid}/campanhas/nova").text
    assert f"name=media_id value={MEDIA}" in page and "<script>" not in page and "&lt;script&gt;" in page


def test_page_falls_back_to_manual_number_when_meta_fails():
    st, c, tid = setup(connect=True, posts=[])
    st.db.upsert_account(tid, "IGA", "conta_a", vault.encrypt(vault.load_key(KEY), "TOK", vault.aad_for(tid, "IGA")),
                         "2030-01-01T00:00:00+00:00")
    page = c.get(f"/admin/clientes/{tid}/campanhas/nova").text
    assert "Número do post" in page and "Cole o número" in page


def test_text_rules():
    base = {"name": "n", "media_id": "1", "keyword": "k", "public_reply": ""}
    with pytest.raises(ValueError, match="@ da conta"):
        check_texts(PostConfig(**base, account="a/b"))
    with pytest.raises(ValueError, match="fuso"):
        check_texts(PostConfig(**base, active_until="2030-01-01T00:00:00"))
    with pytest.raises(ValueError, match="gate_button"):
        check_texts(PostConfig(**base, gate_button="x" * 21))
    check_texts(PostConfig(**base, account="conta", active_until="2030-01-01T00:00:00-03:00"))


def test_follow_button_falls_back_when_the_account_is_long():
    p = PostConfig(name="n", media_id="1", keyword="k", public_reply="", account="a" * 30)
    assert p.follow_title() == "➡️ Seguir a conta"
    assert PostConfig(name="n", media_id="1", keyword="k", public_reply="", account="igorswrv").follow_title() == "➡️ Seguir @igorswrv"


def test_operator_can_pause_and_open_edit_form_for_a_client():
    st, c, tid = setup()
    other = st.db.create_tenant("Cliente B")
    assert save(c, tid).status_code == 303
    assert c.post("/admin/campaigns/pause", content=f"tenant_id={tid}&media_id={MEDIA}&paused=1", headers=OK).status_code == 303
    assert st.db.campaigns(tid)[MEDIA].paused
    assert c.post("/admin/campaigns/pause", content=f"tenant_id={other}&media_id={MEDIA}&paused=1", headers=OK).status_code == 404
    assert c.post("/admin/campaigns/pause", content=f"tenant_id={tid}&media_id=../x&paused=1", headers=OK).status_code == 400
    page = c.get(f"/admin/clientes/{tid}/campanhas/nova?editar={MEDIA}").text
    assert "Editar campanha" in page and "value=guia" in page.replace("'", "")
    assert "pausada" in c.get(f"/admin/clientes/{tid}").text


def test_own_account_campaigns_are_managed_in_the_panel_and_reach_the_bot():
    st, c, _tid = setup()
    assert c.get("/admin/conta").status_code == 200
    assert "Nova campanha" in c.get("/admin/conta/campanhas/nova").text
    body = f"tenant_id=own&media_id={MEDIA}&keyword=guia&message=Oi&links=Guia: https://exemplo.com/g&gate=on&account=@igorswrv"
    assert c.post("/admin/campaigns/save", content=body, headers=OK).status_code == 303
    assert MEDIA in st.all_posts() and st.all_posts()[MEDIA].account == "igorswrv"
    assert st.registry.for_ig_id(st.settings.ig_id).posts[MEDIA].keyword == "guia"
    assert c.post("/admin/campaigns/save", content=body.replace("@igorswrv", "@@"), headers=OK).status_code == 400
    assert c.post("/admin/campaigns/pause", content=f"tenant_id=own&media_id={MEDIA}&paused=1", headers=OK).status_code == 303
    assert st.all_posts()[MEDIA].inactive()
    assert c.post("/admin/campaigns/delete", content=f"tenant_id=own&media_id={MEDIA}", headers=OK).status_code == 303
    assert MEDIA not in st.all_posts()
    assert c.post("/admin/tenants/pause", content="tenant_id=own", headers=OK).status_code == 404  # ações de cliente seguem recusando "own"


def test_conversation_texts_dates_and_preview():
    st, c, tid = setup()
    st.db.upsert_account(tid, "IGA", "loja_a", "x", "2030-01-01T00:00:00+00:00")
    base = f"tenant_id={tid}&media_id={MEDIA}&keyword=guia&message=Oi&links=Guia: https://exemplo.com/g&gate=on"
    body = base + "&gate_text=Fala! Toca aqui&gate_button=Quero&follow_text=Segue {account} antes&active_until=2030-05-01"
    assert c.post("/admin/campaigns/save", content=body, headers=OK).status_code == 303
    cfg = st.db.campaigns(tid)[MEDIA]
    assert cfg.gate_text == "Fala! Toca aqui" and cfg.gate_button == "Quero" and cfg.active_until.startswith("2030-05-01T23:59:59")
    page = c.get(f"/admin/clientes/{tid}/campanhas/nova?editar={MEDIA}").text
    assert "Prévia da conversa" in page and "Fala! Toca aqui" in page and "Segue loja_a antes" in page and "value='2030-05-01'" in page
    for bad in ("&gate_button=" + "x" * 21, "&follow_text={nome}", "&active_until=amanha", "&gate_text=" + "y" * 700):
        assert c.post("/admin/campaigns/save", content=base + bad, headers=OK).status_code == 400


CDN = "https://scontent.cdninstagram.com/v/t51/a.jpg?x=1"


def _connected(posts):
    st, c, tid = setup(connect=True, posts=posts)
    st.db.upsert_account(tid, "IGA", "conta_a", vault.encrypt(vault.load_key(KEY), "TOK", vault.aad_for(tid, "IGA")),
                         "2030-01-01T00:00:00+00:00")
    return st, c, tid


def test_picker_shows_thumbnail_and_opens_csp_only_on_that_page():
    posts = [{"id": MEDIA, "caption": "Meu carrossel", "timestamp": "2026-12-20", "type": "CAROUSEL_ALBUM", "thumb": CDN}]
    _st, c, tid = _connected(posts)
    r = c.get(f"/admin/clientes/{tid}/campanhas/nova")
    assert f"<img src='{CDN}'" in r.text and "referrerpolicy=no-referrer" in r.text and "Carrossel" in r.text
    assert "https://*.cdninstagram.com" in r.headers["content-security-policy"]
    other = c.get(f"/admin/clientes/{tid}")
    assert "cdninstagram" not in other.headers["content-security-policy"]


def test_picker_without_thumbnail_and_with_already_used_post():
    posts = [{"id": MEDIA, "caption": "", "timestamp": "2026-12-20", "type": "VIDEO", "thumb": ""},
             {"id": "999999999999", "caption": "Outro", "timestamp": "2026-12-19", "type": "IMAGE", "thumb": ""}]
    _st, c, tid = _connected(posts)
    assert save(c, tid).status_code == 303
    page = c.get(f"/admin/clientes/{tid}/campanhas/nova").text
    assert "Sem legenda" in page and "<img" not in page and "já tem campanha" in page
    assert f"value={MEDIA} required disabled" in page and "value=999999999999 required>" in page


def test_own_account_form_uses_the_operator_meta_client():
    st, c, _ = setup()

    class Own:
        def list_media(self, limit=24):
            return [{"id": MEDIA, "caption": "Minha legenda", "timestamp": "2026-12-20", "type": "IMAGE", "thumb": ""}]
    st.meta = Own()
    page = c.get("/admin/conta/campanhas/nova").text
    assert "Minha legenda" in page and f"name=media_id value={MEDIA}" in page and "Número do post" not in page


def test_safe_thumb_only_accepts_https_meta_cdn():
    from app.meta import safe_thumb
    assert safe_thumb(CDN) and safe_thumb("https://x.fbcdn.net/a.jpg")
    for bad in ("http://x.cdninstagram.com/a.jpg", "https://evil.com/a.jpg", "https://cdninstagram.com.evil.com/a.jpg",
                "https://u:p@x.cdninstagram.com/a.jpg", "javascript:alert(1)", "https://x.cdninstagram.com:8443/a.jpg", None, ""):
        assert safe_thumb(bad) == ""


def test_tables_carry_row_labels_and_a_more_menu_for_small_screens():
    _st, c, tid = setup()
    assert save(c, tid).status_code == 303
    camp = c.get(f"/admin/clientes/{tid}").text
    assert "<tr class=hd>" in camp and "data-l=Comentários" in camp and "<details class=more>" in camp
    assert "Duplicar" in camp and "Apagar" in camp
    clients = c.get("/admin/clientes").text
    assert "<tr class=hd>" in clients and "data-l=Instagram" in clients
