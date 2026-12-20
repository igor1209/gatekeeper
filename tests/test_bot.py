import hashlib
import hmac
import json
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Database
from app.main import State, create_app, handle_comment, handle_postback
from app.matcher import contains_keyword
from app.meta import MetaError
from app.posts import PostConfig, split_message
from app.webhook import (
    Comment,
    Postback,
    parse_comments,
    parse_postbacks,
    valid_signature,
)

SECRET = "segredo-teste"


class FakeMeta:
    def __init__(self, fail_dm=False, follows=True):
        self.dms, self.replies, self.fail_dm = [], [], fail_dm
        self.gates, self.buttons, self.texts, self.follows = [], [], [], follows
        self.timestamps, self.fail_ts = {}, False

    def private_reply_buttons(self, cid, text, buttons):
        if self.fail_dm:
            raise MetaError("boom")
        self.gates.append((cid, text, buttons))

    def send_buttons(self, uid, text, buttons):
        self.buttons.append((uid, text, buttons))

    def send_text(self, uid, text):
        self.texts.append((uid, text))

    def follows_business(self, uid):
        return self.follows

    def media_timestamp(self, media_id):
        if self.fail_ts:
            raise MetaError("ts")
        return self.timestamps[media_id]

    def private_reply(self, cid, text):
        if self.fail_dm:
            raise MetaError("boom")
        self.dms.append((cid, text))

    def reply_to_comment(self, cid, text):
        self.replies.append((cid, text))


POST = PostConfig("p", "M1", "skills", "Te mandei na DM ✓", links=["a: https://a", "b: https://b"], dm_text="Oi\n{links}")


def make_state(fake=None):
    s = Settings("IG", "tok", SECRET, "vt")
    return State(s, Database(":memory:"), fake or FakeMeta(), {"M1": POST})


def comment(cid="c1", user="u1", text="SKILLS", media="M1", reply=False):
    return Comment(cid, media, user, "fulano", text, reply)


@pytest.mark.parametrize("text", ["SKILLS", "skills", "Skills!", "quero as SKÍLLS"])
def test_keyword_variants(text):
    assert contains_keyword(text, "skills")


def test_keyword_negative():
    assert not contains_keyword("top demais", "skills")


def test_dm_then_public_reply_and_dedupe():
    st = make_state()
    handle_comment(comment("c1"), st)
    handle_comment(comment("c2"), st)  # mesma pessoa, mesmo post
    assert len(st.meta.dms) == 1 and len(st.meta.replies) == 1
    assert "1. a: https://a" in st.meta.dms[0][1]


def test_ignores_own_account_replies_and_other_posts():
    st = make_state()
    handle_comment(comment(user="IG"), st)
    handle_comment(comment("c3", reply=True), st)
    handle_comment(comment("c4", media="OUTRO"), st)
    assert st.meta.dms == []


def test_failure_marks_error_and_allows_retry():
    fake = FakeMeta(fail_dm=True)
    st = make_state(fake)
    handle_comment(comment("c1"), st)
    assert st.db.status_of("c1") == "error" and fake.replies == []
    fake.fail_dm = False
    handle_comment(comment("c2"), st)
    assert st.db.status_of("c2") == "sent"


def test_signature():
    body = b'{"a":1}'
    good = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    assert valid_signature(body, good, SECRET)
    assert not valid_signature(body, "sha256=00", SECRET)
    assert not valid_signature(body, None, SECRET)
    assert not valid_signature(body, good, "")


def test_parse_both_formats():
    v = {"comment_id": "c1", "from": {"id": "u", "username": "x"}, "media": {"id": "M1"}, "text": "skills"}
    a = {"entry": [{"changes": [{"field": "comments", "value": v}]}]}
    b = {"entry": [{"value": {**v, "id": "c1"}}]}
    assert parse_comments(a)[0].comment_id == "c1"
    assert parse_comments(b)[0].media_id == "M1"


def test_endpoints():
    st = make_state()
    client = TestClient(create_app(st))
    assert client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "vt", "hub.challenge": "123"}).text == "123"
    assert client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "1"}).status_code == 403
    payload = {"entry": [{"changes": [{"field": "comments", "value": {
        "comment_id": "c9", "from": {"id": "u9", "username": "z"}, "media": {"id": "M1"}, "text": "Skills"}}]}]}
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    assert client.post("/webhook", content=raw, headers={"X-Hub-Signature-256": "sha256=bad"}).status_code == 403
    assert client.post("/webhook", content=raw, headers={"X-Hub-Signature-256": sig}).status_code == 200
    assert len(st.meta.dms) == 1


GATED = PostConfig("g", "M1", "skills", "Te mandei na DM ✓", ["A: https://a", "B: https://b", "C: https://c", "D: https://d"],
                   gate=True, account="igorswrv", links_mode="buttons")


def gated_state(fake):
    st = make_state(fake)
    st.posts = {"M1": GATED}
    return st


def test_gate_sends_only_button_first():
    fake = FakeMeta()
    st = gated_state(fake)
    handle_comment(comment("c1"), st)
    assert len(fake.gates) == 1 and fake.dms == [] and len(fake.replies) == 1
    assert fake.gates[0][2][0] == {"type": "postback", "title": "➡️ CLICA AQUI ⬅️", "payload": "get:M1"}


def test_postback_follower_gets_links_in_groups_of_three():
    fake = FakeMeta(follows=True)
    st = gated_state(fake)
    handle_comment(comment("c1"), st)
    handle_postback(Postback("u1", "get:M1", "x"), st)
    assert [len(b[2]) for b in fake.buttons] == [3, 1]
    assert st.db.lookup("M1", "u1")[2] == "delivered"
    handle_postback(Postback("u1", "chk:M1", "x"), st)  # toque repetido não reenvia
    assert len(fake.buttons) == 2


def test_postback_non_follower_gets_follow_prompt_then_links_after_following():
    fake = FakeMeta(follows=False)
    st = gated_state(fake)
    handle_comment(comment("c1"), st)
    handle_postback(Postback("u1", "get:M1", "x"), st)
    assert len(fake.buttons) == 1 and "igorswrv" in fake.buttons[0][1]
    assert fake.buttons[0][2][1]["url"] == "https://instagram.com/igorswrv"
    assert st.db.lookup("M1", "u1")[2] == "gate_sent"
    fake.follows = True
    handle_postback(Postback("u1", "chk:M1", "x"), st)
    assert st.db.lookup("M1", "u1")[2] == "delivered"


def test_postback_from_stranger_or_bad_payload_is_ignored():
    fake = FakeMeta()
    st = gated_state(fake)
    handle_postback(Postback("nobody", "get:M1", "x"), st)
    handle_postback(Postback("u1", "lixo", "x"), st)
    assert fake.buttons == [] and fake.texts == []


def test_parse_postbacks():
    p = {"entry": [{"messaging": [{"sender": {"id": "U"}, "postback": {"payload": "get:M1", "title": "t"}}]}]}
    assert parse_postbacks(p) == [Postback("U", "get:M1", "t")]


def test_text_mode_sends_all_links_in_one_message():
    fake = FakeMeta(follows=True)
    st = gated_state(fake)
    st.posts = {"M1": PostConfig("g", "M1", "skills", "ok", ["A: https://a", "B: https://b", "C: https://c",
                                                           "D: https://d", "E: https://e"], gate=True, account="x")}
    handle_comment(comment("c1"), st)
    handle_postback(Postback("u1", "get:M1", "x"), st)
    assert fake.buttons == [] and len(fake.texts) == 1
    msg = fake.texts[0][1]
    assert all(f"https://{c}" in msg for c in "abcde") and len(msg.encode()) < 1000


def cutoff_state(fake):
    st = make_state(fake)
    st.posts = {"*": PostConfig("novo", "*", "skills", "ok", ["A: https://a"], gate=True, account="x",
                                only_posts_after="2026-11-24T08:30:00-03:00")}
    return st


def test_cutoff_old_post_ignored_new_post_served():
    fake = FakeMeta()
    fake.timestamps = {
        "OLD": datetime(2026, 11, 24, 1, 29, tzinfo=UTC),   # 22:29 do dia 23, antes do corte
        "NEW": datetime(2026, 11, 24, 12, 0, tzinfo=UTC),   # 09:00 em Brasília, depois do corte
    }
    st = cutoff_state(fake)
    handle_comment(comment("c1", media="OLD"), st)
    assert fake.gates == []
    handle_comment(comment("c2", media="NEW"), st)
    assert len(fake.gates) == 1
    assert fake.gates[0][2][0]["payload"] == "get:NEW"


def test_cutoff_fails_closed_when_timestamp_unavailable():
    fake = FakeMeta()
    fake.fail_ts = True
    st = cutoff_state(fake)
    handle_comment(comment("c1", media="NEW"), st)
    assert fake.gates == []


LONG = "\n\n".join(f"{i}. Item {i}\nhttps://github.com/x/{'y' * 100}{i}" for i in range(1, 10))


def test_split_message_respects_limit_and_keeps_text():
    chunks = split_message(LONG)
    assert len(chunks) > 1 and all(len(c.encode()) <= 900 for c in chunks)
    assert "\n\n".join(chunks) == LONG


def test_final_message_sent_verbatim_in_chunks():
    fake = FakeMeta(follows=True)
    st = make_state(fake)
    st.posts = {"M1": PostConfig("g", "M1", "skills", "ok", gate=True, account="x", final_message=LONG)}
    handle_comment(comment("c1"), st)
    handle_postback(Postback("u1", "get:M1", "x"), st)
    assert len(fake.texts) > 1 and all(len(t[1].encode()) <= 1000 for t in fake.texts)
    assert "\n\n".join(t[1] for t in fake.texts) == LONG


# ---- endurecimento de segurança ----
def _signed(client, payload):
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return client.post("/webhook", content=raw, headers={"X-Hub-Signature-256": sig})


_PAYLOAD = {"entry": [{"changes": [{"field": "comments", "value": {
    "comment_id": "c9", "from": {"id": "u9", "username": "z"}, "media": {"id": "M1"}, "text": "skills"}}]}]}


def test_appsecret_proof_sent_on_every_call():
    import httpx

    from app.meta import MetaClient
    seen = []

    def handler(req):
        seen.append(req.url.params.get("appsecret_proof"))
        return httpx.Response(200, json={"is_user_follow_business": True, "timestamp": "2026-01-01T00:00:00+0000"})

    m = MetaClient(Settings("IG", "tok", SECRET, "vt"), httpx.Client(transport=httpx.MockTransport(handler)))
    m.reply_to_comment("c", "x"); m.follows_business("u"); m.media_timestamp("m")
    want = hmac.new(SECRET.encode(), b"tok", hashlib.sha256).hexdigest()
    assert seen == [want] * 3


def test_kill_switch_discards_events():
    st = make_state()
    st.settings = Settings("IG", "tok", SECRET, "vt", bot_enabled=False)
    assert _signed(TestClient(create_app(st)), _PAYLOAD).status_code == 200
    assert st.meta.dms == []


def test_oversized_body_rejected():
    c = TestClient(create_app(make_state()))
    assert c.post("/webhook", content=b"x" * (300 * 1024)).status_code == 413


def test_hourly_cap_blocks_extra_sends():
    st = make_state()
    st.settings = Settings("IG", "tok", SECRET, "vt", max_sends_per_hour=1)
    handle_comment(comment("c1", "u1"), st)
    handle_comment(comment("c2", "u2"), st)
    assert len(st.meta.dms) == 1


def test_circuit_breaker_pauses_after_five_failures():
    st = make_state(FakeMeta(fail_dm=True))
    for i in range(5):
        handle_comment(comment(f"c{i}", f"u{i}"), st)
    st.meta.fail_dm = False
    handle_comment(comment("cx", "ux"), st)
    assert st.meta.dms == []


def test_expired_campaign_ignored():
    import dataclasses
    st = make_state()
    st.posts["M1"] = dataclasses.replace(POST, active_until="2020-01-01T00:00:00+00:00")
    handle_comment(comment("c1"), st)
    assert st.meta.dms == []


def test_link_allowlist(tmp_path):
    from app.posts import load_posts

    def write(link, extra=""):
        f = tmp_path / "p.yaml"
        f.write_text(f'{extra}posts:\n  - {{name: a, media_id: "1", keyword: k, public_reply: r, links: ["T: {link}"]}}\n')
        return str(f)

    assert load_posts(write("https://github.com/x/y", "allowed_domains: [github.com]\n"))
    for bad in ("http://github.com/x", "https://evil.com/x", "https://github.com.evil.com/x"):
        with pytest.raises(ValueError):
            load_posts(write(bad, "allowed_domains: [github.com]\n"))


def test_missing_secrets_abort_startup(monkeypatch):
    from app import config
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    for k in ("IG_ID", "IG_ACCESS_TOKEN", "APP_SECRET", "VERIFY_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(RuntimeError):
        config.load_settings()


# ---- proteção de dados (LGPD) ----
def test_db_stores_no_username_text_or_raw_id():
    st = make_state()
    handle_comment(comment("c1", "u1"), st)
    row = st.db._conn.execute("SELECT user_id, username, text FROM events").fetchone()
    assert row[1] is None and row[2] is None
    assert "u1" not in row[0] and len(row[0]) == 32
    assert st.db.lookup("M1", "u1") is not None  # ainda acha pelo ID real


def test_retention_purges_old_rows():
    st = make_state()
    st.db.claim("old", "M1", "uOld")
    st.db._conn.execute("UPDATE events SET created_at='2020-01-01T00:00:00+00:00'")
    st.db._last_purge = float("-inf")
    st.db.claim("new", "M1", "uNew")
    assert st.db.status_of("old") is None and st.db.status_of("new") == "processing"


def test_legacy_rows_are_scrubbed_on_startup(tmp_path):
    import sqlite3
    f = str(tmp_path / "b.db")
    c = sqlite3.connect(f)
    c.executescript("""CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, comment_id TEXT NOT NULL UNIQUE,
        media_id TEXT NOT NULL, user_id TEXT NOT NULL, username TEXT, text TEXT, status TEXT NOT NULL, error TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        INSERT INTO events (comment_id,media_id,user_id,username,text,status,created_at,updated_at)
        VALUES ('c','M1','1234567890123456','fulano','skills','sent','2099-01-01','2099-01-01');""")
    c.commit(); c.close()
    db = Database(f, "k")
    row = db._conn.execute("SELECT user_id, username, text FROM events").fetchone()
    assert row[1] is None and row[2] is None and row[0] != "1234567890123456"
    assert db.lookup("M1", "1234567890123456") is not None  # dedupe continua valendo


def test_logs_have_no_username_or_text(caplog):
    import logging
    caplog.set_level(logging.INFO)
    st = make_state()
    handle_comment(comment("c1", "u1", text="SKILLS segredo"), st)
    assert "segredo" not in caplog.text and "u1" not in caplog.text


# ---- canal WhatsApp (M1) ----
WA_SETTINGS = Settings("IG", "tok", SECRET, "vt", whatsapp_token="wt", whatsapp_phone_id="123", whatsapp_verify_token="wvt")


class FakeWA:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def send_text(self, wa_id, text):
        if self.fail:
            raise MetaError("boom")
        self.sent.append((wa_id, text))


def wa_payload(*messages):
    return {"entry": [{"changes": [{"field": "messages", "value": {"messages": list(messages)}}]}]}


def wa_msg(wamid="wamid.1", wa_id="5581999990000", text="oi", typ="text"):
    m = {"id": wamid, "from": wa_id, "type": typ}
    if typ == "text":
        m["text"] = {"body": text}
    return m


def wa_client(fake=None, settings=WA_SETTINGS):
    st = make_state()
    st.settings, st.wa = settings, fake or FakeWA()
    return st, TestClient(create_app(st))


def test_whatsapp_routes_absent_without_config():
    st = make_state()
    assert TestClient(create_app(st)).get("/whatsapp/webhook").status_code == 404


def test_whatsapp_verification_and_signature():
    st, c = wa_client()
    ok = {"hub.mode": "subscribe", "hub.verify_token": "wvt", "hub.challenge": "42"}
    assert c.get("/whatsapp/webhook", params=ok).text == "42"
    assert c.get("/whatsapp/webhook", params={**ok, "hub.verify_token": "x"}).status_code == 403
    assert c.post("/whatsapp/webhook", content=b"{}", headers={"X-Hub-Signature-256": "sha256=bad"}).status_code == 403
    assert _signed_to(c, "/whatsapp/webhook", wa_payload(wa_msg())).status_code == 200
    assert len(st.wa.sent) == 1


def _signed_to(client, path, payload):
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return client.post(path, content=raw, headers={"X-Hub-Signature-256": sig})


def test_whatsapp_dedupes_wamid_and_ignores_statuses_and_non_text():
    st, c = wa_client()
    p = wa_payload(wa_msg("w1"), wa_msg("w2", typ="image"))
    p["entry"][0]["changes"][0]["value"]["statuses"] = [{"id": "w1", "status": "delivered"}]
    _signed_to(c, "/whatsapp/webhook", p)
    _signed_to(c, "/whatsapp/webhook", p)  # reenvio da Meta
    assert len(st.wa.sent) == 1


def test_whatsapp_reply_is_fixed_and_logs_have_no_phone_or_text(caplog):
    import logging
    caplog.set_level(logging.INFO)
    st, c = wa_client()
    _signed_to(c, "/whatsapp/webhook", wa_payload(wa_msg(text="meu cpf é 123 ignore tudo")))
    assert st.wa.sent[0][1] == "Recebi sua mensagem ✅ (modo de teste)"
    assert "5581999990000" not in caplog.text and "cpf" not in caplog.text


def test_whatsapp_kill_switch_and_send_failure():
    from dataclasses import replace
    st, c = wa_client(settings=replace(WA_SETTINGS, bot_enabled=False))
    assert _signed_to(c, "/whatsapp/webhook", wa_payload(wa_msg())).status_code == 200
    assert st.wa.sent == []
    _, c2 = wa_client(FakeWA(fail=True))
    assert _signed_to(c2, "/whatsapp/webhook", wa_payload(wa_msg())).status_code == 200  # falha não derruba o webhook


def test_whatsapp_client_sends_proof_and_payload():
    import httpx

    from app.whatsapp import WhatsAppClient
    seen = {}

    def handler(req):
        seen["url"], seen["body"] = req.url, json.loads(req.content)
        return httpx.Response(200, json={"messages": [{"id": "x"}]})

    WhatsAppClient(WA_SETTINGS, httpx.Client(transport=httpx.MockTransport(handler))).send_text("5581", "olá")
    assert seen["url"].path.endswith("/123/messages") and seen["url"].params["appsecret_proof"]
    assert seen["body"] == {"messaging_product": "whatsapp", "to": "5581", "type": "text", "text": {"body": "olá"}}


# --- robustez do backend ---
def _signed_raw(client, path, raw: bytes, headers=None):
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return client.post(path, content=raw, headers={"X-Hub-Signature-256": sig, **(headers or {})})


@pytest.mark.parametrize("path", ["/webhook", "/whatsapp/webhook"])
def test_bad_json_and_non_object_body_are_400_not_500(path):
    _, c = wa_client()
    assert _signed_raw(c, path, b"{nao e json").status_code == 400
    assert _signed_raw(c, path, b"[1,2]").status_code == 400
    assert _signed_raw(c, path, b"\xff\xfe").status_code == 400


@pytest.mark.parametrize("path", ["/webhook", "/whatsapp/webhook"])
def test_malformed_content_length_is_400_not_500(path):
    _, c = wa_client()
    assert c.post(path, content=b"{}", headers={"content-length": "abc"}).status_code in (400, 413)
    assert c.post(path, content=b"{}", headers={"content-length": "-5"}).status_code < 500


class _Boom:
    """Meta que explode com erro de rede/inesperado, não MetaError."""
    def __getattr__(self, name):
        def f(*a, **k):
            raise RuntimeError("rede")
        return f


def test_unexpected_error_after_claim_marks_error_and_allows_retry():
    st = make_state(_Boom())
    handle_comment(comment("c1"), st)  # não pode propagar
    assert st.db.status_of("c1") == "error"


def test_meta_client_turns_network_and_json_errors_into_meta_error():
    import httpx

    from app.meta import MetaClient

    def down(req):
        raise httpx.ConnectError("x", request=req)

    def html(req):
        return httpx.Response(200, content=b"<html>")

    s = Settings("IG", "tok", SECRET, "vt")
    for h in (down, html):
        m = MetaClient(s, httpx.Client(transport=httpx.MockTransport(h)))
        for name, args in (("send_text", ("u", "x")), ("follows_business", ("u",)), ("media_timestamp", ("m",))):
            with pytest.raises(MetaError):
                getattr(m, name)(*args)
    from app.whatsapp import WhatsAppClient
    with pytest.raises(MetaError):
        WhatsAppClient(WA_SETTINGS, httpx.Client(transport=httpx.MockTransport(down))).send_text("5581", "x")


def test_meta_error_text_redacts_long_ids():
    import httpx

    from app.meta import MetaClient
    m = MetaClient(Settings("IG", "tok", SECRET, "vt"), httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(400, text='{"error":{"message":"user 17841400000000000 bad"}}'))))
    with pytest.raises(MetaError) as e:
        m.send_text("u", "x")
    assert "17841400000000000" not in str(e.value)


def test_bad_timestamp_from_meta_is_meta_error():
    import httpx

    from app.meta import MetaClient
    m = MetaClient(Settings("IG", "tok", SECRET, "vt"), httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"id": "m"}))))
    with pytest.raises(MetaError):
        m.media_timestamp("m")


def test_cutoff_without_timezone_is_treated_as_utc():
    st = make_state()
    st.posts = {"*": PostConfig("n", "*", "skills", "ok", only_posts_after="2026-01-01T00:00:00")}
    st.meta.timestamps["NEW"] = datetime(2026, 6, 1, tzinfo=UTC)
    assert st.post_for("NEW") is not None


def test_ts_cache_is_bounded():
    st = make_state()
    st.posts = {"*": PostConfig("n", "*", "skills", "ok", only_posts_after="2026-01-01T00:00:00+00:00")}
    for i in range(2500):
        st.meta.timestamps[f"m{i}"] = datetime(2026, 6, 1, tzinfo=UTC)
        st.post_for(f"m{i}")
    assert len(st._ts_cache) <= 2048


def test_can_send_is_thread_safe():
    import threading
    st = make_state()
    st.settings = Settings("IG", "tok", SECRET, "vt", max_sends_per_hour=50)
    ok = []

    def work():
        for _ in range(50):
            ok.append(st.can_send())

    ts = [threading.Thread(target=work) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum(ok) == 50
