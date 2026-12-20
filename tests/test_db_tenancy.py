import hashlib
import hmac
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import DEFAULT_TENANT, Database
from app.main import State, create_app
from app.tenancy import Registry, config_from_dict
from app.webhook import parse_comments, parse_postbacks

KEY = "chave-mestra"
OLD_SCHEMA = """
CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, comment_id TEXT NOT NULL UNIQUE,
 media_id TEXT NOT NULL, user_id TEXT NOT NULL, username TEXT, text TEXT, status TEXT NOT NULL,
 error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, stage TEXT);
CREATE UNIQUE INDEX idx_media_user ON events (media_id, user_id);
"""


def old_hash(uid):
    return hmac.new(KEY.encode(), uid.encode(), hashlib.sha256).hexdigest()[:32]


def test_migration_keeps_old_rows_as_own(tmp_path):
    path = str(tmp_path / "old.db")
    raw = sqlite3.connect(path)
    raw.executescript(OLD_SCHEMA)
    raw.execute("INSERT INTO events VALUES (1,'c1','M1',?, NULL,NULL,'sent',NULL,'2026-12-01T00:00:00+00:00',"
                "'2026-12-01T00:00:00+00:00','delivered')", (old_hash("u1"),))
    raw.commit()
    raw.close()
    for _ in range(2):  # idempotente
        db = Database(path, KEY)
        assert db.lookup("M1", "u1") == ("c1", "sent", "delivered")  # hash de "own" == o de antes
        assert db.claim("c2", "M1", "u1") is False  # dedupe antigo segue valendo
    assert db.stats() == [("M1", 1, 1, 1, 0)]
    idx = [r[1] for r in db._conn.execute("PRAGMA index_list(events)")]
    assert "idx_media_user" not in idx and "idx_tenant_media_user" in idx


def test_own_hash_is_master_key_and_tenants_differ():
    db = Database(":memory:", KEY)
    assert db._hash("u1") == old_hash("u1")
    assert db._hash("u1", "t_a") != db._hash("u1", "t_b") != db._hash("u1")
    assert db.tag("u1", "t_a") != db.tag("u1")


def test_same_user_and_post_in_two_tenants_are_independent():
    db = Database(":memory:", KEY)
    a, b = db.create_tenant("A"), db.create_tenant("B")
    assert db.claim("c1", "M1", "u1", a) and db.claim("c2", "M1", "u1", b) and db.claim("c3", "M1", "u1")
    assert not db.claim("c4", "M1", "u1", a)  # unicidade dentro do cliente
    db.set_stage("c1", "delivered")
    assert db.lookup("M1", "u1", a)[2] == "delivered" and db.lookup("M1", "u1", b)[2] is None
    assert db.stats(a) == [("M1", 1, 1, 1, 0)]
    assert db.stats(b) == [("M1", 1, 0, 0, 0)]
    assert db.stats()[0][1] == 3  # None soma todos
    db.mark("c2", "error", "x")
    assert db.claim("c5", "M1", "u1", b)  # retentativa após erro só no cliente B


def test_tenant_crud_and_own_exists():
    db = Database(":memory:", KEY)
    tid = db.create_tenant("Loja")
    assert tid.startswith("t_") and len(tid) == 10
    assert db.get_tenant(tid).status == "active"
    db.set_tenant_status(tid, "paused")
    assert db.get_tenant(tid).status == "paused"
    assert {t.id for t in db.list_tenants()} == {DEFAULT_TENANT, tid}
    with pytest.raises(ValueError):
        db.set_tenant_status(tid, "x")


def test_ig_id_is_unique_across_tenants():
    db = Database(":memory:", KEY)
    a, b = db.create_tenant("A"), db.create_tenant("B")
    db.upsert_account(a, "111", "loja", "blob", "2027-01-01T00:00:00+00:00")
    with pytest.raises(sqlite3.IntegrityError):
        db.upsert_account(b, "111", "outra", "blob", "2027-01-01T00:00:00+00:00")
    db.upsert_account(a, "111", "loja2", "blob2", "2027-02-01T00:00:00+00:00")  # reconectar o mesmo cliente
    assert db.get_account(a).username == "loja2" and db.get_account_by_ig("111").tenant_id == a
    assert db.get_account(b) is None


def test_account_status_token_and_refresh_query():
    db = Database(":memory:", KEY)
    a, b = db.create_tenant("A"), db.create_tenant("B")
    db.upsert_account(a, "1", "a", "x", "2027-01-01T00:00:00+00:00")
    db.upsert_account(b, "2", "b", "y", "2027-06-01T00:00:00+00:00")
    assert [x.tenant_id for x in db.accounts_to_refresh("2027-02-01T00:00:00+00:00")] == [a]
    db.update_token(a, "z", "2027-12-01T00:00:00+00:00")
    assert db.get_account(a).token_enc == "z" and db.accounts_to_refresh("2027-02-01T00:00:00+00:00") == []
    db.set_account_status(b, "reconnect")
    assert db.accounts_to_refresh("2030-01-01T00:00:00+00:00") == [db.get_account(a)]


def test_connect_nonce_single_use():
    db = Database(":memory:", KEY)
    assert db.consume_connect_nonce("n1", "t_a") is True
    assert db.consume_connect_nonce("n1", "t_a") is False
    assert db.consume_connect_nonce("n2", "t_a") is True


def test_campaigns_roundtrip_and_isolation():
    db = Database(":memory:", KEY)
    a, b = db.create_tenant("A"), db.create_tenant("B")
    db.save_campaign(a, "M1", {"keyword": "oi", "links": ["x: https://x.com"], "dm_text": "{links}", "lixo": 1})
    cfg = db.campaigns(a)["M1"]
    assert cfg.keyword == "oi" and cfg.media_id == "M1" and cfg.name == "M1"
    assert db.campaigns(b) == {}
    db.save_campaign(a, "M1", {"keyword": "novo"})
    assert db.campaigns(a)["M1"].keyword == "novo"
    with pytest.raises(ValueError):
        db.save_campaign(a, "M2", {"keyword": ""})
    with pytest.raises(ValueError):
        db.save_campaign(a, "M2", {"keyword": "k", "links": ["x: http://inseguro.com"]})
    db.delete_campaign(a, "M1")
    assert db.campaigns(a) == {}


def test_delete_tenant_data_only_that_tenant_and_refuses_own():
    db = Database(":memory:", KEY)
    a, b = db.create_tenant("A"), db.create_tenant("B")
    for t, ig in ((a, "1"), (b, "2")):
        db.upsert_account(t, ig, "u", "x", "2027-01-01T00:00:00+00:00")
        db.save_campaign(t, "M1", {"keyword": "k"})
        db.claim(f"c{t}", "M1", "u1", t)
    db.claim("cown", "M1", "u1")
    with pytest.raises(ValueError):
        db.delete_tenant_data(DEFAULT_TENANT)
    db.delete_tenant_data(a)
    assert db.get_tenant(a) is None and db.get_account(a) is None and db.campaigns(a) == {}
    assert db.stats(a) == []
    assert db.get_account(b) and db.campaigns(b) and db.stats(b) and db.stats(DEFAULT_TENANT)


def test_retention_purges_all_tenants(monkeypatch):
    db = Database(":memory:", KEY, retention_days=1)
    a = db.create_tenant("A")
    db.claim("c1", "M1", "u1", a)
    db.claim("c2", "M1", "u1")
    db._conn.execute("UPDATE events SET created_at='2020-01-01T00:00:00+00:00'")
    db._last_purge = float("-inf")
    db.claim("c3", "M2", "u9")
    assert db.stats(a) == [] and [r[0] for r in db.stats()] == ["M2"]


def test_config_from_dict_ignores_unknown_keys():
    assert config_from_dict("M9", {"keyword": "k", "foo": 1}).name == "M9"


# --- webhook e roteamento ---

def test_parsers_fill_ig_id():
    c = {"entry": [{"id": "123", "changes": [{"field": "comments", "value": {
        "comment_id": "c", "from": {"id": "u"}, "media": {"id": "M"}, "text": "t"}}]}]}
    assert parse_comments(c)[0].ig_id == "123"
    p = {"entry": [{"id": "123", "messaging": [{"sender": {"id": "U"}, "postback": {"payload": "get:M"}}]}]}
    assert parse_postbacks(p)[0].ig_id == "123"
    assert parse_comments({"entry": [{"value": {"id": "c", "from": {"id": "u"}, "media": {"id": "M"}}}]})[0].ig_id == ""


class FakeMeta:
    def __init__(self, tag=""):
        self.tag, self.dms = tag, []

    def private_reply(self, cid, text):
        self.dms.append((cid, text))

    def reply_to_comment(self, cid, text):
        pass


def fake_vault(monkeypatch):
    import sys
    import types
    mod = types.ModuleType("app.vault")
    mod.load_key = lambda b64: b"k"
    mod.aad_for = lambda t, i: f"tenant:{t}:ig:{i}"
    mod.decrypt = lambda key, blob, aad: blob.removeprefix("enc:")
    monkeypatch.setitem(sys.modules, "app.vault", mod)


def multi_state(connect=True):
    s = Settings("IG", "tok", "sec", "vt", token_enc_key="a2tra2tra2tra2tra2tra2tra2tra2tra2tra2tra2s=" if connect else "",
                 ig_app_id="app" if connect else "", public_base_url="https://x.test" if connect else "")
    own_meta = FakeMeta("own")
    from app.posts import PostConfig
    own_post = PostConfig("p", "M1", "skills", "ok", dm_text="own dm")
    st = State(s, Database(":memory:", "sec"), own_meta, {"M1": own_post})
    made = []
    st.registry = Registry(st, lambda settings, ig, token: made.append((ig, token)) or FakeMeta(token))
    return st, made


def post(client, payload):
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(b"sec", raw, hashlib.sha256).hexdigest()
    return client.post("/webhook", content=raw, headers={"X-Hub-Signature-256": sig})


def payload(ig, cid="c1", user="u1", media="M1", text="skills"):
    return {"entry": [{"id": ig, "changes": [{"field": "comments", "value": {
        "comment_id": cid, "from": {"id": user}, "media": {"id": media}, "text": text}}]}]}


def test_registry_routes_by_ig_id(monkeypatch):
    fake_vault(monkeypatch)
    st, made = multi_state()
    t = st.db.create_tenant("A")
    st.db.upsert_account(t, "555", "a", "enc:TOKEN-A", "2027-01-01T00:00:00+00:00")
    st.db.save_campaign(t, "M1", {"keyword": "oi", "dm_text": "do cliente"})
    assert st.registry.for_ig_id("").tenant_id == "own" and st.registry.for_ig_id("IG").tenant_id == "own"
    ctx = st.registry.for_ig_id("555")
    assert ctx.tenant_id == t and ctx.posts["M1"].keyword == "oi" and made == [("555", "TOKEN-A")]
    assert st.registry.for_ig_id("555") is ctx and len(made) == 1  # cache
    st.registry.invalidate(t)
    st.registry.for_ig_id("555")
    assert len(made) == 2
    assert st.registry.for_ig_id("999") is None  # desconhecido
    st.db.set_account_status(t, "reconnect")
    assert st.registry.for_ig_id("555") is None
    st.db.set_account_status(t, "ok")
    st.db.set_tenant_status(t, "paused")
    assert st.registry.for_ig_id("555") is None


def test_registry_without_connect_treats_everything_as_own():
    st, _ = multi_state(connect=False)
    assert st.registry.for_ig_id("qualquer").tenant_id == "own"


def test_registry_unreadable_token_is_not_served(monkeypatch):
    st, _ = multi_state()  # sem fake_vault e sem app.vault utilizável com essa chave: não atende
    t = st.db.create_tenant("A")
    st.db.upsert_account(t, "555", "a", "lixo", "2027-01-01T00:00:00+00:00")
    assert st.registry.for_ig_id("555") is None


def test_webhook_routes_to_right_tenant_and_drops_unknown(monkeypatch):
    fake_vault(monkeypatch)
    st, _ = multi_state()
    t = st.db.create_tenant("A")
    st.db.upsert_account(t, "555", "a", "enc:TOKEN-A", "2027-01-01T00:00:00+00:00")
    st.db.save_campaign(t, "M1", {"keyword": "oi", "dm_text": "do cliente", "public_reply": "r"})
    c = TestClient(create_app(st))
    assert post(c, payload("555", "c1", "u1", text="oi")).status_code == 200
    assert post(c, payload("IG", "c2", "u1")).status_code == 200
    assert post(c, payload("999", "c3", "u1")).status_code == 200  # desconhecido: ignorado
    ctx = st.registry.for_ig_id("555")
    assert ctx.meta.dms == [("c1", "do cliente")]
    assert st.meta.dms == [("c2", "own dm")]
    assert st.db.lookup("M1", "u1", t) and st.db.lookup("M1", "u1")
    assert st.db.status_of("c3") is None


def test_rate_limit_and_brake_are_per_tenant():
    st, _ = multi_state()
    st.settings = Settings("IG", "tok", "sec", "vt", max_sends_per_hour=1)
    assert st.can_send("a") and not st.can_send("a") and st.can_send("b") and st.can_send()
    for _ in range(5):
        st.record(False, "a")
    assert st.can_send("c") and not st.can_send("a")
